---
id: PHR-0084
title: spec011 phase4 LSTMBiasPredictor T014-T020
stage: green
date: 2026-07-10
surface: agent
model: claude-sonnet-4-6
feature: 011-lstm-h4-bias
branch: 011-lstm-h4-bias
user: anaskhattak
command: /sp.phr
labels: [lstm, inference, LSTMBiasPredictor, from_config, refresh, fail-open, orchestrator, factory, T014, T015, T016, T017, T018, T019, T020]
links:
  spec: specs/011-lstm-h4-bias/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - src/ml/lstm_h4_bias.py (created)
  - src/orchestrator/strategy_orchestrator.py (modified — _build_bias_service factory)
  - specs/011-lstm-h4-bias/tasks.md (T014-T020 marked complete)
  - tests/unit/test_lstm_h4_bias.py (created)
tests:
  - tests/unit/test_lstm_h4_bias.py (14 passed, 2 skipped)
  - tests/unit/test_lstm_h4_trainer.py (17 passed, 7 skipped) — regression clean
---

## Prompt

spec011 Phase 4 (T014-T020) implementation: LSTMBiasPredictor inference class (src/ml/lstm_h4_bias.py), orchestrator factory wiring (T018), and test suite (tests/unit/test_lstm_h4_bias.py); 31 passed, 9 skipped

## Response snapshot

Implemented `LSTMBiasPredictor` in `src/ml/lstm_h4_bias.py` (T014–T017): lazy TF import, file-existence checks before TF import, MinMaxScaler reconstruction from JSON manifest params, fail-open `from_config()`, full inference `refresh()` with cold-start guard / NaN fill / confidence threshold / class-map / exception safety. Wired orchestrator factory `_build_bias_service()` (T018) routing `mode=replace` to predictor with H4BiasService fallback. Wrote 16 unit tests (T019–T020) using mock models — no TF dependency for core tests. Fixed two bugs found during testing: file-existence checks were after TF import (causing ImportError instead of FileNotFoundError), and `features[1:]` after `FeatureBuilder.build()` left one fewer row than lookback_bars (replaced with `np.nan_to_num`). Final: 31 passed, 9 skipped.

## Outcome

- ✅ Impact: Phase 4 (US2) complete — `LSTMBiasPredictor` inference layer live; orchestrator routes `mode=replace` to LSTM; all fail-open contracts verified
- 🧪 Tests: 31 passed, 9 skipped — `pytest tests/unit/test_lstm_h4_bias.py tests/unit/test_lstm_h4_trainer.py`
- 📁 Files: src/ml/lstm_h4_bias.py (new), src/orchestrator/strategy_orchestrator.py (_build_bias_service added), tests/unit/test_lstm_h4_bias.py (new), specs/011-lstm-h4-bias/tasks.md (T014–T020 checked)
- 🔁 Next prompts: Phase 5 (T021–T022) — `H4BiasEnsemble` for `lstm_mode=augment`; Phase 6 (T025) — evaluator CLI; Phase 7 (T026–T029) — full regression + coverage
- 🧠 Reflection: Always check file-existence before lazy imports — if TF raises ImportError first, `from_config()`'s FileNotFoundError catch never fires. Similarly, `FeatureBuilder.build()` row-0 NaN must be filled (not dropped) when the caller uses an exact `lookback_bars` window.

## Evaluation notes (flywheel)

- Failure modes observed: Two bugs surfaced immediately on test run — (1) TF import before file-check swallowed FileNotFoundError; (2) dropping row 0 reduced window by 1, making `len(features) < lookback_bars` always true for exact-window inputs. Both diagnosed from first test run output.
- Graders run and results (PASS/FAIL): pytest — 31 PASSED, 9 SKIPPED (PASS)
- Prompt variant (if applicable): none
- Next experiment (smallest change to try): Add a conftest.py note or docstring convention: "if you do a lazy import inside __init__, file-existence guards must come FIRST."
