---
id: PHR-0086
title: spec011 phase6 lstm_h4_evaluator CLI T025
stage: green
date: 2026-07-10
surface: agent
model: claude-sonnet-4-6
feature: 011-lstm-h4-bias
branch: 011-lstm-h4-bias
user: anaskhattak
command: /sp.phr
labels: [lstm, evaluator, CLI, rolling-window, comparison, T025, US4]
links:
  spec: specs/011-lstm-h4-bias/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - src/ml/lstm_h4_evaluator.py (created)
  - specs/011-lstm-h4-bias/tasks.md (T025 marked complete)
tests:
  - Smoke-tested with 300-bar synthetic CSV (rule engine only, lstm_enabled=false)
  - Markdown table printed, exit 0
---

## Prompt

implement phase 6

## Response snapshot

Implemented `src/ml/lstm_h4_evaluator.py` (T025): CLI script (`argparse --dataset`, `--model-dir`) that loads a OHLCV CSV, computes `LSTMLabeler.label()` ground-truth, runs both `LSTMBiasPredictor` and `H4BiasService` on a fixed-size sliding window (max of both lookbacks × 2), compares predictions against ground truth, computes accuracy + per-class precision/recall via sklearn, and prints a side-by-side Markdown table. If LSTM accuracy < rule-based: prints "WARNING: LSTM underperforms rule engine — do not switch to replace mode". Handles missing LSTM model gracefully (fail-open: prints WARNING, continues with rule-only report). Fixed two bugs during smoke test: (1) `itertuples()` renames columns with leading underscores — renamed `_ts` to `bar_ts`; (2) emoji characters in print statements caused `UnicodeEncodeError` on Windows console (cp1252) — replaced with ASCII prefixes. Exit 0 always.

## Outcome

- Impact: Phase 6 (US4) complete — evaluator CLI operational; run `python -m src.ml.lstm_h4_evaluator --dataset <csv>` to get side-by-side comparison
- Tests: Smoke-tested with 300-bar synthetic dataset; exit 0, table printed correctly
- Files: src/ml/lstm_h4_evaluator.py (new), specs/011-lstm-h4-bias/tasks.md (T025 checked)
- Next prompts: Phase 7 (T026-T029) — full pytest regression suite, coverage >= 80%, gitignore verification, real-data training validation
- Reflection: pandas `itertuples()` silently renames columns starting with `_` — always use non-underscore names for synthetic DataFrame columns accessed via itertuples.

## Evaluation notes (flywheel)

- Failure modes observed: (1) `_ts` column renamed by itertuples causing AttributeError; (2) emoji print caused UnicodeEncodeError on Windows cp1252 console. Both caught on first smoke test.
- Graders run and results (PASS/FAIL): Smoke test with synthetic CSV — PASS (exit 0, table output correct)
- Next experiment: Add `--eval-fraction` flag so users can restrict to last N% of dataset for faster evaluation on large history files.
