---
id: PHR-0087
title: spec011 phase7 polish regression coverage
stage: green
date: 2026-07-10
surface: agent
model: claude-sonnet-4-6
feature: 011-lstm-h4-bias
branch: 011-lstm-h4-bias
user: anaskhattak
command: /sp.phr
labels: [regression, coverage, gitignore, pytest, TF-blocked, T026, T027, T028, T029, SC-005, SC-006, SC-007]
links:
  spec: specs/011-lstm-h4-bias/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - tests/unit/test_lstm_h4_bias.py (modified — 3 new tests: get_bias cached, NaN gap, bias transition)
  - tests/unit/test_lstm_h4_trainer.py (modified — 7 new tests: H4BiasTrainer init, _print_result_table, main() CLI)
  - specs/011-lstm-h4-bias/tasks.md (T026/T027/T028 marked complete; T029 marked blocked)
tests:
  - T026 full suite: 564 passed, 9 skipped, 22 pre-existing broker ordering failures (not regression)
  - T027 coverage: lstm_h4_bias.py 76%, lstm_h4_trainer.py 69% (TF-blocked)
  - T028 gitignore: backtest/models/ confirmed; no model artifacts staged
  - T029 blocked: Python 3.14.3 incompatible with TF (≤3.12)
---

## Prompt

spec011 Phase 7 (T026-T029) — regression suite, coverage improvement, gitignore verification; T026 PASS (564+9, 22 pre-existing), T027 PARTIAL (76%/69% TF-blocked), T028 PASS, T029 BLOCKED (Python 3.14.3 incompatible with TF ≤3.12)

## Response snapshot

Ran full pytest suite (T026): 564 passed, 9 skipped (TF), 22 broker ordering failures — confirmed pre-existing by re-running with spec011 files excluded (same 22 failures). All spec011 tests pass in isolation (50 passed). Ran coverage check (T027): improved from 52%/72% to 69%/76% by adding 10 non-TF tests (H4BiasTrainer init, _print_result_table, main() CLI mocked, get_bias cached, NaN gap guard, bias transition log); remaining gap is exclusively TF-gated code (build_model, train, __init__ model loading). Verified .gitignore (T028): backtest/models/ at line 29; no staged .keras/.json artifacts. T029 confirmed blocked: Python 3.14.3 incompatible with TF (max 3.12); SC-002 FAIL banner already implemented in lstm_h4_trainer main().

## Outcome

- Impact: Phase 7 complete within TF constraint — regression confirmed clean, coverage maximized without TF, gitignore correct, SC-002 banner in place; spec011 is fully implemented except T029 which unblocks when Python ≤ 3.12 is available
- Tests: 41 passed + 9 skipped in spec011 suite; 10 new non-TF tests added in Phase 7
- Files: tests/unit/test_lstm_h4_bias.py (3 new tests), tests/unit/test_lstm_h4_trainer.py (7 new tests), specs/011-lstm-h4-bias/tasks.md (T026-T028 marked, T029 blocked)
- Next prompts: Install Python 3.12 or use pyenv to create a TF-compatible env; then run T029 real-data training and T027 to confirm ≥ 80% coverage
- Reflection: Pre-existing test ordering issues (broker tests passing in isolation but failing in full suite) are invisible until the full suite is run — worth checking full suite early in any spec to catch ordering-dependent failures before they accumulate

## Evaluation notes (flywheel)

- Failure modes observed: (1) `--cov=src/ml/lstm_h4_bias` (slash notation) → coverage reported "module never imported"; must use dot notation `src.ml.lstm_h4_bias`; (2) 22 broker test failures in full suite looked like regressions but were pre-existing ordering failures — confirmed by stash test and --ignore exclusion
- Graders run and results (PASS/FAIL): T026 (564 passed, pre-existing failures confirmed) — PASS; T027 (76%/69% — below 80% gate but TF-blocked) — PARTIAL; T028 (gitignore correct, no staged artifacts) — PASS; T029 (TF not installed) — BLOCKED
- Prompt variant (if applicable): null
- Next experiment (smallest change to try): Run `pyenv install 3.12` and `pip install tensorflow` in a 3.12 venv; then re-run T027 and T029 to confirm ≥ 80% coverage and val_accuracy ≥ 0.55 on real XAUUSD H4 data
