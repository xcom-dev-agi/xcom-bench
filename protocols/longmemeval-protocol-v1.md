---
title: 'LongMemEval Protocol — AIX Juice Augmented-vs-Baseline Evaluation'
version: 1.0.0-PROTOCOL-DRAFT
date: 2026-12-15
status: PREREGISTRATION-DRAFT (not yet executed)
category: benchmark-protocol
system: xcom-research
tags: [longmemeval, aix-juice, benchmark, preregistration]
---

<!-- © 2026 PW OLDENBURGER · XCOM · PROPRIETARY UNTIL RELEASE-AUTHORIZED -->

# LongMemEval Protocol — AIX Juice ladder (v1.0.0 draft)

**Research question.** Does a persistent, model-independent intelligence layer (AIX Juice)
improve an existing foundation model's long-term memory performance on LongMemEval without
changing the model, the task set, the scorer, or the reasoning settings?

**Status.** This is a preregistration draft. No LongMemEval result may be published by XCOM
until this protocol is version-locked, hash-registered, and executed. Illustrative numbers in
any companion material are explicitly hypothetical until this run completes.

## 1. Instrument

- Benchmark: LongMemEval (Wu et al., xiaowu0162/LongMemEval), 500 questions across five core
  long-term memory capabilities (information extraction, multi-session reasoning, temporal
  reasoning, knowledge updates, abstention).
- Variant: LongMemEval-S (session-scale) for first passes; LongMemEval-M as the registered
  target once compute budget allows.
- Access & license: verified before the first run; any access restriction is disclosed with the
  result.

## 2. Arms (condition ladder)

The model, decoding parameters, task set, scoring script and reasoning configuration are
IDENTICAL across all arms. Each arm adds exactly one layer:

| Arm | Configuration                                                            | Δ vs previous arm |
| --- | ------------------------------------------------------------------------ | ----------------- |
| A0  | Base model, benchmark-standard context                                   | —                 |
| A1  | A0 + selective memory (persistent session extraction)                    | +memory           |
| A2  | A0 + semantic retrieval (topically retrieved session evidence)           | +retrieval        |
| A3  | A0 + knowledge graph (entity/relation structure over stored sessions)    | +structure        |
| A4  | A0 + full AIX Juice (memory + retrieval + structure + context optimizer) | +integration      |
| A5  | A4 with warm cache (retrieval state primed before the run)               | +thermal state    |

A0 is the ONLY legitimate baseline for per-component attribution. The A0↔A4 delta is the
headline claim; intermediate arms decompose it.

## 3. Fixed variables (invariants)

- Model: one foundation model per campaign, pinned by exact model id + quantization; never
  swapped mid-campaign.
- Decoding: temperature, top-p, max-budget identical on every arm and question.
- Reasoning settings: identical across arms (no arm gets extra "thinking").
- Scoring: the official LongMemEval scoring functions only; scorer never sees the arm label.
- Budgets: identical per-question token budget across arms so efficiency ratios measure the
  system, not generosity.

## 4. Measures

| Metric             | Definition                                                                       |
| ------------------ | -------------------------------------------------------------------------------- |
| Accuracy (per arm) | fraction correct / 500 (or protocol-defined subset)                              |
| ΔQ                 | accuracy(A4) − accuracy(A0), with 95% CI via question-level bootstrap (n=10,000) |
| S_T                | 1 − tokens_in(A4)/tokens_in(A0), per-correct-task normalized                     |
| E                  | correct tasks per million input tokens                                           |
| J                  | E(A4)/E(A0) — the AIX Juice efficiency multiplier                                |
| Retrieval hit-rate | fraction of questions where ground-truth evidence was retrieved                  |
| Persistence        | cross-session retention measured on the knowledge-update capability class        |

Every metric is computed per capability class as well as overall; abstention is scored with the
official abstention metric, not folded into accuracy.

## 5. Isolation rules (anti-leakage)

1. All LongMemEval questions, answers, and benchmark-specific solutions are EXCLUDED from every
   retrieval source, memory store, and knowledge-graph corpus used by arms A1–A5.
2. Isolation audit runs before the campaign: a canary-question probe must return zero hits from
   the augmented layers.
3. The scorer and the arm-execution path are separate processes; no arm-condition leakage into
   prompts beyond the condition under test.
4. Historical third-party evaluation corpora remain excluded during the campaign.

## 6. Publication rules

- Results published only as a versioned receipt: protocol sha16 + raw per-question output +
  scoring output + environment manifest (model id, hardware class, timestamps), one row per arm.
- Negative results are published with the same rigor: if A4 ≤ A0, the null result ships with
  its confidence interval and an overhead accounting.
- PILOT grade (single-repeat) is disclosed; a registered CONFIRMED grade requires ≥3 repeats
  with the protocol hash fixed across repeats.
- SWE-bench Verified is explicitly NOT part of this campaign's evidence.

## 7. Known limitations at preregistration

- Cloud-lane models may change id between arms of different cohorts; cohorts are matched per
  run and disclosed per receipt.
- LongMemEval-S→M extrapolation is not claimed; M-scale is a separate preregistration.
- Persistence gains depend on session-crossing task density in the sampled subset; per-class
  reporting is mandatory precisely to expose this.

## Change log

- v1.0.0-PROTOCOL-DRAFT · 2026-12-15 · initial preregistration draft (XHIB X29 ladder
  instrumentation carried over as the matched-arm runner pattern).
