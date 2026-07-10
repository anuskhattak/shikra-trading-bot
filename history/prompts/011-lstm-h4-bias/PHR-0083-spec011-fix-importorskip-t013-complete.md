---
id: PHR-0083
title: spec011 fix importorskip T013 complete
stage: red
date: 2026-07-10
surface: agent
model: claude-sonnet-4-6
feature: 011-lstm-h4-bias
branch: 011-lstm-h4-bias
user: anaskhattak
command: /sp.phr
labels: [pytest, importorskip, tensorflow, bug-fix, test-isolation, T011, T012, T013, val_accuracy]
links:
  spec: specs/011-lstm-h4-bias/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - tests/unit/test_lstm_h4_trainer.py
  - specs/011-lstm-h4-bias/tasks.md
tests:
  - tests/unit/test_lstm_h4_trainer.py (17 passed, 7 skipped)
---

## Prompt

spec011 bug fix: pytest.importorskip module-level placement causing T011/T012 to skip without TensorFlow; moved to class-level autouse fixture; fixed val_accuracy assertion from >0.0 to >0.33; marked T013 complete

## Response snapshot

Identified that `pytest.importorskip("tensorflow")` at module level was causing the entire test file to skip when TensorFlow is not installed — including T011 (FeatureBuilder) and T012 (LSTMLabeler) tests that have no TensorFlow dependency. Fixed by moving the guard into `TestH4BiasTrainer` as an `autouse` fixture, corrected `val_accuracy` assertion from `> 0.0` to `> 0.33` per spec, and marked T013 checkbox complete in tasks.md. Result: 17 tests now pass without TF; 7 T013 tests skip cleanly when TF absent.

## Outcome

- ✅ Impact: T011 and T012 (17 tests) now run correctly without TensorFlow installed; TestH4BiasTrainer (7 tests) skips gracefully when TF absent instead of blocking the entire file
- 🧪 Tests: 17 passed, 7 skipped — `pytest tests/unit/test_lstm_h4_trainer.py`
- 📁 Files: tests/unit/test_lstm_h4_trainer.py (importorskip moved + assertion fixed), specs/011-lstm-h4-bias/tasks.md (T013 checkbox)
- 🔁 Next prompts: Implement T014 (LSTMBiasPredictor.__init__) in src/ml/lstm_h4_bias.py — Phase 4 US2 inference layer
- 🧠 Reflection: `pytest.importorskip` at module level is a silent trap — it skips the entire file, not just the classes that follow it. Always scope it to the class or function that actually needs the optional dependency.

## Evaluation notes (flywheel)

- Failure modes observed: None — root cause was clear from test output ("0 items / 1 skipped" confirmed module-level skip); fix was unambiguous.
- Graders run and results (PASS/FAIL): pytest — 17 PASSED, 7 SKIPPED (PASS)
- Prompt variant (if applicable): none
- Next experiment (smallest change to try): Add a CI note in CLAUDE.md or conftest.py warning against module-level importorskip for optional heavy dependencies (TF, torch) to prevent recurrence.
