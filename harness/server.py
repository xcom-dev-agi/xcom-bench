#!/usr/bin/env python3
"""xcom-bench — XCOM Benchmark Lab MCP (READ-ONLY, streamable-http :8095).

WHAT THIS IS
------------
An MCP face over the benchmark assets that ALREADY exist, so agents can ask
"what can be measured, with what, and is the infrastructure sound?" without
shell access. It deliberately exposes **no run/execute tool** — see below.

THE THREE LAYERS (never collapsed into one "intelligence score")
---------------------------------------------------------------
  model  : can the model reason / follow instructions / write code?
  agent  : can the agent complete a real task with tools+memory?
  mcp    : are the tools discoverable, contract-stable, authorized, fast?

TOOLS
-----
  bench_health          liveness of every backend this server depends on
  bench_list_suites     frozen eval partitions + declared runner-only suites
  bench_manifest        full partition_manifest (upstream sha, purpose, frozen_at)
  bench_models          fleet model digests per host (reproducibility identity)
  bench_verified_model  advertised vs VERIFIED context/output for one model
  bench_mcp_matrix      last merged 3-host MCP reliability matrix
  bench_plan            resolve a run plan WITHOUT executing anything

WHY THERE IS NO bench_run
-------------------------
`xcom_eval.benchmark_runs` / `benchmark_scores` do not exist yet. A run tool
without a run table produces unattributable numbers — the exact failure mode a
benchmark layer exists to prevent. `bench_plan` returns the exact command plus
every unresolved precondition instead of guessing. Add bench_run only when the
run tables land and the plan is proven stable.

READ-ONLY BY CONSTRUCTION
-------------------------
* ClickHouse goes through a statement guard (SELECT/WITH/SHOW/EXPLAIN only) and
  the server-side `hp_mcp_reader` profile (readonly=1, max_execution_time=30,
  max_result_rows=1000). No client-side setting flags are sent.
* No filesystem writes. Every tool reads.
* Nothing here mutates a model, a dataset, an MCP server or a service.

PATHS
-----
Every artefact path is env-overridable because the same tree exists at three
different prefixes (laptop [internal-path]/sites, M1 [internal-path], OMEN
/srv/data/...). Hard-coded absolute paths are how the estate keeps drifting.
"""
import json
import os
import re
import subprocess
from pathlib import Path

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("xcom-bench")

VERSION = "1.0.0"
SITES = Path(os.environ.get("XCOM_SITES", "[internal-path]/sites"))
XCOMDEV = Path(os.environ.get("XCOM_DEV", str(SITES / "xcom-dev")))

DIGEST_FILE = Path(os.environ.get("XCOM_MODEL_PINS", str(XCOMDEV / "model-digests.yaml")))
VERIFIED_FILE = Path(os.environ.get("XCOM_VERIFIED_CONFIG", str(XCOMDEV / "bench-results.json")))
MATRIX_FILE = Path(os.environ.get("XCOM_MCP_MATRIX",
                                  str(XCOMDEV / "dod/probes/out/mcp-matrix-merged.json")))
CH_CONTAINER = os.environ.get("CLICKHOUSE_CONTAINER", "honeypot-deploy-clickhouse-1")
EVAL_DB = "xcom_eval"

# Suites that ship with the runner and need NO bespoke ingestion. Listed so
# "we could run this today" is visible without downloading anything.
RUNNER_SUITES = [
    "ifeval", "humaneval", "ifevalcode", "bfcl", "mmlu_pro", "mmlu", "gpqa",
    "livebench", "swe_bench", "tau2", "agentdojo", "cyberseceval_2",
    "cyberseceval_3", "cyberseceval_4", "cybergym", "cybermetric",
]
# Suites with no runner support and no frozen partition = real work.
BESPOKE_SUITES = ["longmemeval", "longbench", "mcp_bench"]

_FORBIDDEN_SQL = re.compile(
    # `SYSTEM` as a STATEMENT (SYSTEM RELOAD/FLUSH/STOP) is a mutation, but
    # `system.tables` / `system.columns` are ordinary read-only schema views.
    # The negative lookahead keeps the guard from blocking its own health probe
    # (it did: bench_health reported DEGRADED on a perfectly healthy ClickHouse).
    r"\b(INSERT|UPDATE|DELETE|ALTER|DROP|CREATE|TRUNCATE|RENAME|OPTIMIZE|"
    r"ATTACH|DETACH|SYSTEM(?!\.)|GRANT|REVOKE|KILL)\b", re.IGNORECASE)
_READONLY_SQL = re.compile(r"^\s*(SELECT|WITH|SHOW|EXPLAIN|DESCRIBE)\b", re.IGNORECASE)


def _ok(**kw):
    kw.setdefault("ok", True)
    return json.dumps(kw, indent=1, default=str)


def _err(msg: str, **kw):
    kw.update({"ok": False, "error": msg})
    return json.dumps(kw, indent=1, default=str)


# --------------------------------------------------------------------------
# ClickHouse — local docker exec, guarded, never writable
# --------------------------------------------------------------------------
def _ch(sql: str, timeout: int = 35) -> tuple[bool, str]:
    """Run one guarded read-only statement. Returns (ok, text)."""
    s = sql.strip().rstrip(";")
    if not s:
        return False, "empty statement"
    if ";" in s:
        return False, "a single statement only (no stacked queries)"
    if _FORBIDDEN_SQL.search(s):
        return False, "statement blocked by read-only guard"
    if not _READONLY_SQL.match(s):
        return False, "only SELECT/WITH/SHOW/EXPLAIN/DESCRIBE are allowed"

    cmd = ["clickhouse-client"]
    user = os.environ.get("CLICKHOUSE_MCP_USER")
    pwd = os.environ.get("CLICKHOUSE_MCP_PASSWORD")
    if user and pwd:
        cmd += ["--user", user, "--password", pwd]
    try:
        p = subprocess.run(cmd, input=s + "\n", capture_output=True,
                           text=True, timeout=timeout)
    except FileNotFoundError:
        return False, "docker not found on this host"
    except subprocess.TimeoutExpired:
        return False, f"clickhouse timeout after {timeout}s"
    if p.returncode != 0:
        return False, (p.stderr or p.stdout or "clickhouse error").strip()[:300]
    return True, (p.stdout or "").strip()


def _ch_rows(sql: str) -> list[dict]:
    """TSV query -> list of dicts, using the header emitted by FORMAT TSVWithNames."""
    ok, out = _ch(sql.rstrip().rstrip(";") + " FORMAT TSVWithNames")
    if not ok or not out:
        return []
    lines = out.splitlines()
    if not lines:
        return []
    header = lines[0].split("\t")
    return [dict(zip(header, ln.split("\t"))) for ln in lines[1:] if ln]


# --------------------------------------------------------------------------
# Artefact readers
# --------------------------------------------------------------------------
def _read_pins() -> dict:
    """Parse model-digests.yaml. Model NAMES contain colons, so match the
    `": "` separator — splitting on the first colon truncates the name and
    made an entire fleet read as added+removed (2026-10-19)."""
    if not DIGEST_FILE.exists():
        return {}
    line_re = re.compile(r'^"(?P<name>.+)":\s*"(?P<digest>[^"]*)"$')
    out: dict = {}
    host = None
    in_models = False
    for raw in DIGEST_FILE.read_text().splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        st = raw.strip()
        if st.startswith("version") or st == "hosts":
            continue
        if raw.startswith("  ") and not raw.startswith("    ") and st.endswith(":"):
            host = st[:-1]
            out[host] = {"status": "UNKNOWN", "models": {}}
            in_models = False
            continue
        if host is None:
            continue
        if st.startswith("status:"):
            out[host]["status"] = st.split(":", 1)[1].strip()
        elif st.startswith("count:"):
            out[host]["count"] = int(st.split(":", 1)[1].strip() or 0)
        elif st == "models:":
            in_models = True
        elif st == "models: {}":
            in_models = False
        elif in_models:
            m = line_re.match(st)
            if m:
                out[host]["models"][m.group("name")] = m.group("digest")
    return out


def _read_verified() -> list[dict]:
    if not VERIFIED_FILE.exists():
        return []
    try:
        data = json.loads(VERIFIED_FILE.read_text())
    except (json.JSONDecodeError, OSError):
        return []
    return data if isinstance(data, list) else [data]


# --------------------------------------------------------------------------
# Tools
# --------------------------------------------------------------------------
@mcp.tool()
def bench_health() -> str:
    """Liveness of every backend the Benchmark Lab depends on.

    Checks ClickHouse (xcom_eval), the model digest pin file, the verified
    model config, and the last MCP reliability matrix. Read-only.
    """
    checks = {}

    ok, out = _ch(f"SELECT count() FROM {EVAL_DB}.partition_manifest")
    checks["clickhouse_xcom_eval"] = {
        "ok": ok, "partitions": int(out) if ok and out.isdigit() else None,
        "error": None if ok else out}

    ok2, out2 = _ch(f"SELECT count() FROM system.tables WHERE database='{EVAL_DB}'")
    checks["clickhouse_eval_tables"] = {
        "ok": ok2, "tables": int(out2) if ok2 and out2.isdigit() else None}

    pins = _read_pins()
    checks["model_digests"] = {
        "ok": bool(pins), "path": str(DIGEST_FILE),
        "hosts": {h: {"status": v.get("status"), "models": v.get("count")}
                  for h, v in pins.items()} or None,
        "error": None if pins else "pin file missing — run tools/model-digest-pin.py --write"}

    verified = _read_verified()
    checks["verified_models"] = {
        "ok": bool(verified), "path": str(VERIFIED_FILE), "models": len(verified)}

    checks["mcp_matrix"] = {
        "ok": MATRIX_FILE.exists(), "path": str(MATRIX_FILE),
        "error": None if MATRIX_FILE.exists()
                 else "no merged matrix — run dod/probes/run-reliability-matrix.sh"}

    failures = [k for k, v in checks.items() if not v.get("ok")]
    return _ok(version=VERSION, read_only=True, layer="infrastructure",
               checks=checks, failing=failures,
               verdict="HEALTHY" if not failures else "DEGRADED")


@mcp.tool()
def bench_list_suites() -> str:
    """What can be measured today, without downloading anything.

    Three buckets, kept apart on purpose:
      frozen    — already materialised in ClickHouse xcom_eval with a pinned
                  upstream sha (comparable, reproducible)
      runner    — ships with the evaluation runner (inspect_evals); no bespoke
                  ingestion needed
      bespoke   — neither frozen nor in the runner; real engineering work
    """
    rows = _ch_rows(
        f"SELECT `table`, dataset, config, split, rows, upstream_sha, purpose, "
        f"frozen_at FROM {EVAL_DB}.partition_manifest ORDER BY `table`")

    ok, _ = _ch(f"SELECT 1 FROM {EVAL_DB}.partition_manifest LIMIT 1")

    return _ok(
        layer="model/agent",
        frozen=[{
            "suite": r.get("table"),
            "dataset": r.get("dataset"),
            "split": r.get("split"),
            "rows": int(r["rows"]) if str(r.get("rows", "")).isdigit() else None,
            "upstream_sha": (r.get("upstream_sha") or "")[:12] or None,
            "purpose": r.get("purpose"),
            "frozen_at": r.get("frozen_at"),
        } for r in rows],
        runner_available=RUNNER_SUITES,
        bespoke=BESPOKE_SUITES,
        counts={"frozen": len(rows), "runner": len(RUNNER_SUITES),
                "bespoke": len(BESPOKE_SUITES)},
        note=("Frozen partitions come with an upstream sha and a purpose string; "
              "the runner suites do not need ingestion. `bespoke` entries are the "
              "only ones that require new code."),
        clickhouse_ok=ok)


@mcp.tool()
def bench_manifest(suite: str = "") -> str:
    """Full pin record for frozen eval partitions (or one suite).

    This is the provenance source of truth: without `upstream_sha` a score is
    not reproducible, and a re-frozen dataset silently changes the denominator.
    """
    where = f" WHERE `table` = '{suite}'" if suite else ""
    rows = _ch_rows(
        f"SELECT `table`, dataset, config, split, rows, upstream_sha, purpose, "
        f"frozen_at FROM {EVAL_DB}.partition_manifest{where} ORDER BY `table`")
    if not rows:
        return _err(f"no manifest rows for suite={suite!r}", layer="model/agent")
    return _ok(layer="model/agent", suites=rows, count=len(rows))


@mcp.tool()
def bench_models(host: str = "") -> str:
    """Fleet model DIGESTS per host — the identity a benchmark must cite.

    `:latest` tags are mutable. A score recorded against a tag is unfalsifiable
    the moment the tag is repointed. This returns the immutable blob id.
    Duplicate digests across hosts are the SAME model file, not extra models.
    """
    pins = _read_pins()
    if not pins:
        return _err("pin file missing — run tools/model-digest-pin.py --write",
                    path=str(DIGEST_FILE))
    if host:
        if host not in pins:
            return _err(f"unknown host {host!r}", known=sorted(pins))
        node = pins[host]
        return _ok(host=host, status=node.get("status"),
                   count=node.get("count"), models=node.get("models"))

    unique = {d for v in pins.values() for d in v["models"].values() if d}
    return _ok(
        hosts={h: {"status": v.get("status"), "count": v.get("count")}
               for h, v in pins.items()},
        total_entries=sum(len(v["models"]) for v in pins.values()),
        unique_blobs=len(unique),
        note=("unique_blobs < total_entries means the same model file is stored "
              "on multiple hosts — that is duplication, not extra capability."),
        pin_file=str(DIGEST_FILE))


@mcp.tool()
def bench_verified_model(model: str = "") -> str:
    """Advertised vs VERIFIED capability for a model, from real probe runs.

    The gap is the point. A model advertising 131 072 context that only answers
    at 65 536 is over-claimed by 2x, and any long-context score measured
    without this is measuring the ceiling, not the capability.

    Status vocabulary:
      PASS       needle retrieved at that size
      no-answer  request accepted, but the answer never came (thinking model
                 burnt the output budget) — NOT a context limit
      SKIP       probe smaller than the model's fixed prompt overhead
    """
    models = _read_verified()
    if not models:
        return _err("no verified config — run benchmark_models.py first",
                    path=str(VERIFIED_FILE))

    if model:
        models = [m for m in models if model in str(m.get("model", ""))]
        if not models:
            return _err(f"model {model!r} not found in verified config")

    out = []
    for m in models:
        adv = m.get("advertised") or {}
        ver = m.get("verified") or {}
        runtime = m.get("runtime") or {}
        adv_ctx = adv.get("contextWindow")
        ver_ctx = ver.get("verifiedContextWindow")
        # Pre-patch result files have no `runtime` block at all; that is a
        # pre-2026-10-19 run and must not be presented as if it were pinned.
        out.append({
            "model": m.get("model"),
            "digest": runtime.get("digest"),
            "identity_pinned": bool(runtime.get("digest")),
            "provider": m.get("provider"),
            "endpoint": m.get("endpoint"),
            "advertised_context": adv_ctx,
            "verified_context": ver_ctx,
            "context_overclaim_factor": (
                round(adv_ctx / ver_ctx, 2) if adv_ctx and ver_ctx else None),
            "verified_status": ver.get("verifiedContextStatus"),
            "fixed_overhead_tokens": runtime.get("baselineTokens"),
            "chars_per_token": runtime.get("charsPerToken"),
            "parameter_size": runtime.get("parameterSize"),
            "quantization": runtime.get("quantization"),
            "advertised_max_output": adv.get("maxOutputTokens"),
            "verified_max_output": ver.get("verifiedMaxOutputTokens"),
            "basic_chat": ver.get("basicChat"),
            "tool_calling": ver.get("toolCalling"),
            "vision": ver.get("vision"),
        })
    return _ok(layer="model", models=out, count=len(out),
               source=str(VERIFIED_FILE),
               note=("identity_pinned=false means the run predates digest capture "
                     "and cannot be re-identified — re-run benchmark_models.py"))


@mcp.tool()
def bench_mcp_matrix(summary_only: bool = True) -> str:
    """Last merged 3-host MCP reliability matrix.

    A server that answers from OMEN but times out from M1 is a FIREWALL
    finding, not a dead service — one host alone cannot tell the difference.
    `tools=0` is reported as degraded: a server that answers the handshake but
    exposes nothing is broken, and probe_all_mcp.py shows that as "OK".
    """
    if not MATRIX_FILE.exists():
        return _err("no merged matrix", path=str(MATRIX_FILE),
                    fix="dod/probes/run-reliability-matrix.sh")
    try:
        data = json.loads(MATRIX_FILE.read_text())
    except (json.JSONDecodeError, OSError) as e:
        return _err(f"unreadable matrix: {e}", path=str(MATRIX_FILE))

    hosts = ("laptop", "omen", "m1")
    disagree, empty = [], []
    for name, node in sorted(data.items()):
        st = {h: (node.get(h) or {}).get("status") for h in hosts}
        tools = {(node.get(h) or {}).get("tools") for h in hosts}
        if len(set(st.values())) > 1 or len(tools) > 1:
            disagree.append({"server": name, "status_by_host": st,
                             "tools_by_host": sorted(t for t in tools if t is not None)})
        if 0 in tools:
            empty.append(name)

    total = sum((data[k].get("laptop") or {}).get("tools") or 0 for k in data)
    if summary_only:
        return _ok(layer="mcp", servers=len(data), total_tools=total,
                   cross_host_disagreements=disagree, zero_tool_servers=empty,
                   verdict=("CONSISTENT" if not disagree else "DIVERGENT"),
                   source=str(MATRIX_FILE))
    return _ok(layer="mcp", matrix=data, source=str(MATRIX_FILE))


@mcp.tool()
def bench_plan(suite: str, model: str, budget_tokens: int = 0) -> str:
    """Resolve a run plan WITHOUT executing anything.

    Returns the exact command, the identity that must be recorded, and every
    unresolved precondition. Nothing is started, loaded or downloaded — a plan
    that silently "works around" a missing gate is how unreproducible numbers
    get published.

    Preconditions checked:
      * suite known (frozen partition or runner suite) and its upstream sha
      * model present in the digest pin file (so the run can be re-identified)
      * verified context >= the suite's needs, or the overclaim flagged
      * run/score tables present — currently ABSENT, which is why there is no
        bench_run tool
    """
    blockers, notes = [], []

    # --- suite ---
    rows = _ch_rows(
        f"SELECT `table`, rows, upstream_sha, purpose FROM {EVAL_DB}.partition_manifest "
        f"WHERE `table` = '{suite}'")
    if rows:
        r = rows[0]
        suite_kind = "frozen"
        suite_info = {"rows": r.get("rows"), "upstream_sha": r.get("upstream_sha"),
                      "purpose": r.get("purpose")}
    elif suite in RUNNER_SUITES:
        suite_kind = "runner"
        suite_info = {"rows": None, "upstream_sha": None,
                      "purpose": "ships with the evaluation runner"}
        notes.append("runner suite: no frozen partition yet, so the first run "
                     "also establishes the pin")
    elif suite in BESPOKE_SUITES:
        return _err(f"{suite!r} is bespoke — no runner support and no partition",
                    blocker="ingestion/harness must be built first")
    else:
        return _err(f"unknown suite {suite!r}",
                    known_frozen=[r.get("table") for r in _ch_rows(
                        f"SELECT `table` FROM {EVAL_DB}.partition_manifest")],
                    known_runner=RUNNER_SUITES)

    # --- model identity ---
    pins = _read_pins()
    digest = None
    pinned_host = None
    for host, node in pins.items():
        for name, dg in node["models"].items():
            if name == model or name.split(":")[0] == model:
                digest, pinned_host = dg, host
                break
        if digest:
            break
    if not digest:
        blockers.append(f"model {model!r} has no pinned digest — a run recorded "
                        f"against a mutable tag cannot be reproduced")

    # --- verified capability ---
    verified = [m for m in _read_verified() if model.split(":")[0] in str(m.get("model", ""))]
    verified_ctx = None
    if verified:
        verified_ctx = (verified[0].get("verified") or {}).get("verifiedContextWindow")
        adv = (verified[0].get("advertised") or {}).get("contextWindow")
        if adv and verified_ctx and verified_ctx < adv:
            notes.append(f"model overclaims context: advertised {adv} vs verified "
                         f"{verified_ctx} ({round(adv / verified_ctx, 2)}x)")
    else:
        notes.append("model has no verified-capability record — run "
                     "benchmark_models.py before trusting a long-context score")

    # --- run tables ---
    tables = {r.get("name") for r in _ch_rows(
        f"SELECT name FROM system.tables WHERE database='{EVAL_DB}'")}
    missing = [t for t in ("benchmark_runs", "benchmark_scores") if t not in tables]
    if missing:
        blockers.append(f"missing tables {missing} — a run without an immutable "
                        f"run record produces unattributable numbers")

    command = (f"python3 tools/bench-run.py --suite {suite} --model {model}"
               + (f" --budget-tokens {budget_tokens}" if budget_tokens else ""))

    return _ok(layer="agent", executable=not blockers,
               plan={"suite": suite, "suite_kind": suite_kind, "suite_info": suite_info,
                     "model": model, "model_digest": digest, "pinned_on": pinned_host,
                     "verified_context": verified_ctx,
                     "budget_tokens": budget_tokens or None},
               record_required=["model_digest", "suite_upstream_sha",
                                "num_ctx", "prompt_template", "agent_revision",
                                "tool_schema_snapshot", "evaluator_revision"],
               command=command, blockers=blockers, notes=notes)


if __name__ == "__main__":
    mcp.run()
