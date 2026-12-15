# XCOM Bench — preregistered evaluation harness

[![verify-pack](https://github.com/jedi-xcom-dev/gh-xcom-bench/actions/workflows/verify-protocol.yml/badge.svg)](https://github.com/jedi-xcom-dev/gh-xcom-bench/actions/workflows/verify-protocol.yml)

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
