# XCOM Bench — preregistered evaluation harness

[![verify-pack](https://github.com/jedi-xcom-dev/gh-xcom-bench/actions/workflows/verify-protocol.yml/badge.svg)](https://github.com/jedi-xcom-dev/gh-xcom-bench/actions/workflows/verify-protocol.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25227796.svg)](https://doi.org/10.5281/zenodo.25227796)

Preregistered benchmark instrument for the AIX Juice ladder: models, task sets, scoring
and reasoning settings are IDENTICAL across arms; each arm changes exactly one thing.

- `protocols/longmemeval-protocol-v1.md` — LongMemEval A0–A5 preregistration, hash-locked
  (sha16 `d1f8449e41c64cf7`, receipt JSON included). Any run against a non-matching protocol
  is graded `UNPREREGISTERED` and is not flagship-eligible — enforced by the XHIB scoring
  ledger, not by prose.
- `harness/` — benchmark suite server (LongMemEval / LongBench / MCP bench suites).
- Arms: A0 base · A1 +memory · A2 +retrieval · A3 +graph · A4 full juice · A5 warm cache.

Isolation first: benchmark answers are excluded from all retrieval sources; canary-question
audit must return zero hits before any run. Negative results are published in the same
register as positives.

Proven · not claimed.
## Related work

We benchmark **against** — and cite — the upstream instruments our protocols build on, not
instead of them:

- [LongMemEval](https://github.com/xiaowu0162/LongMemEval) (Wu et al., ICLR 2025) — long-term
  memory instrument used by our preregistered protocol; all protocol credit belongs upstream.
- [MTEB](https://github.com/embeddings-benchmark/mteb) & [BEIR](https://github.com/beir-cellar/beir)
  — retrieval/multi-task evaluation methodology references.
- [Zenodo](https://zenodo.org/communities/xcom) — our evidence receipt standard (DOI 10.5281/zenodo.25227796).
