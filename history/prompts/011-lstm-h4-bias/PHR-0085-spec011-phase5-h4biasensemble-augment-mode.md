---
id: PHR-0085
title: spec011 phase5 H4BiasEnsemble augment mode T021-T024
stage: green
date: 2026-07-10
surface: agent
model: claude-sonnet-4-6
feature: 011-lstm-h4-bias
branch: 011-lstm-h4-bias
user: anaskhattak
command: /sp.phr
labels: [lstm, ensemble, H4BiasEnsemble, augment-mode, strict-agreement, orchestrator, factory, T021, T022, T023, T024]
links:
  spec: specs/011-lstm-h4-bias/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - src/analysis/h4_bias_ensemble.py (created)
  - src/orchestrator/strategy_orchestrator.py (modified — augment-mode factory branch)
  - tests/unit/test_h4_bias_ensemble.py (created)
  - tests/unit/test_strategy_orchestrator.py (created)
  - specs/011-lstm-h4-bias/tasks.md (T021-T024 marked complete)
tests:
  - tests/unit/test_h4_bias_ensemble.py (14 tests — strict-agreement, fail-open, is_ready, get_bias)
  - tests/unit/test_strategy_orchestrator.py (5 tests — all factory routing branches)
  - 19 passed, 0 skipped
---

## Prompt

spec011 Phase 5 (T021-T024) implementation: H4BiasEnsemble strict-agreement class (src/analysis/h4_bias_ensemble.py), orchestrator augment-mode factory wiring (T022), ensemble tests (test_h4_bias_ensemble.py), orchestrator factory tests (test_strategy_orchestrator.py); 19 passed, 0 skipped

## Response snapshot

Implemented `H4BiasEnsemble` in `src/analysis/h4_bias_ensemble.py` (T021): strict-agreement combiner where both H4BiasService and LSTMBiasPredictor must return the same non-RANGING bias for a directional signal to pass; any mismatch or RANGING from either engine → RANGING output. Used `TYPE_CHECKING` guard for H4BiasService and LSTMBiasPredictor imports to avoid circular imports. Fail-open contract (FR-004): any exception from either engine returns RANGING without re-raising. `is_ready()` returns True once `_last_result` is set (even after disagreement). Extended `_build_bias_service()` factory (T022) with augment branch: builds H4BiasEnsemble when predictor available, falls back to H4BiasService if predictor is None. Wrote 14 ensemble tests (T023) covering all agreement/disagreement/exception scenarios. Wrote 5 factory tests (T024) using `@patch` at the module namespace level for clean isolation. All 19 tests passed.

## Outcome

- Impact: Phase 5 (US3) complete — `H4BiasEnsemble` enforces strict agreement in augment mode; orchestrator correctly routes all 3 config states (disabled/replace/augment)
- Tests: 19 passed, 0 skipped
- Files: src/analysis/h4_bias_ensemble.py (new), src/orchestrator/strategy_orchestrator.py (augment branch), tests/unit/test_h4_bias_ensemble.py (new), tests/unit/test_strategy_orchestrator.py (new), specs/011-lstm-h4-bias/tasks.md (T021-T024 checked)
- Next prompts: Phase 6 (T025) — lstm_h4_evaluator CLI; Phase 7 (T026-T029) — full regression + coverage
- Reflection: `is_ready()` semantics needed explicit testing — after disagreement `_last_result` is a RANGING result (not None), so `is_ready()` correctly returns True indicating a refresh has occurred.

## Evaluation notes (flywheel)

- Failure modes observed: None — PHR was interrupted by context compaction before it could be written; content reconstructed from session summary.
- Graders run and results (PASS/FAIL): pytest — 19 PASSED, 0 SKIPPED (PASS)
- Next experiment: Document `is_ready()` semantics explicitly in class docstring to prevent future ambiguity about whether disagreement counts as "ready".
