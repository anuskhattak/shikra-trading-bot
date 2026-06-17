---
id: PHR-0074
title: spec008 Phase 6 Failed-Order Pause Exception Recovery
stage: green
date: 2026-06-17
surface: agent
model: claude-sonnet-4-6
feature: 008-bot-orchestrator
branch: 008-bot-orchestrator
user: anaskhattak
command: "implement phase6"
labels: [consecutive-failures, pause-guard, exception-recovery, catch-all, unit-tests, spec008, US5]
links:
  spec: specs/008-bot-orchestrator/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - src/orchestrator/strategy_orchestrator.py
  - tests/unit/test_orchestrator_lifecycle.py
  - specs/008-bot-orchestrator/tasks.md
tests:
  - tests/unit/test_orchestrator_lifecycle.py::test_consecutive_failure_counter_increments
  - tests/unit/test_orchestrator_lifecycle.py::test_consecutive_failure_pause_blocks_entry
  - tests/unit/test_orchestrator_lifecycle.py::test_consecutive_failure_counter_resets_on_success
  - tests/unit/test_orchestrator_lifecycle.py::test_unhandled_exception_does_not_crash_loop
---

## Prompt

implement phase6

## Response snapshot

Implemented Phase 6 (US5 — Failed-Order Pause & Unhandled Exception Recovery). T019: added `_consecutive_failures` increment/reset logic after `execute_signal()` returns in `_on_new_bar()`. T020: added pause guard reading `max_consecutive_failures` from config (default 3); skips `execute_signal()` when counter >= max while `manage_open_positions()` continues unconditionally. T021: added `except Exception as exc` catch-all in `run()` after the MT5ConnectionError handler, logging full traceback with `exc_info=True`. T022: added 4 unit tests covering counter increment, pause block, reset on success, and loop survival after unhandled exception. All 25 tests pass (14 unit + 11 integration).

## Outcome

- ✅ Impact: Phase 6 (US5 — Failed-Order Pause & Exception Recovery) fully complete. Bot pauses new entries automatically after consecutive order failures and survives unhandled exceptions in the main loop without crashing. FR-014/FR-015 are now explicitly enforced and tested.
- 🧪 Tests: 25 passed (14 unit + 11 integration); 4 new unit tests added (T022); 0 failures.
- 📁 Files: `src/orchestrator/strategy_orchestrator.py` (+T019/T020 pause logic in `_on_new_bar()`, +T021 catch-all in `run()`), `tests/unit/test_orchestrator_lifecycle.py` (+4 tests), `specs/008-bot-orchestrator/tasks.md` (T019–T022 marked complete).
- 🔁 Next prompts: "implement phase7" (T023–T026: run all tests, verify quickstart config, check spec009 regression).
- 🧠 Reflection: The pause-guard threshold check (`>= max_fails`) appears in two places — the entry gate and the post-increment warning — both referencing the same `max_fails` variable, ensuring the warning fires exactly on the turn the limit is first reached and never silently before it.

## Evaluation notes (flywheel)

- Failure modes observed: None. All 4 T022 tests passed on first run without iteration.
- Graders run and results (PASS/FAIL): `pytest tests/unit/test_orchestrator_lifecycle.py -v` → 14 passed, 0 failed — PASS. `pytest tests/integration/test_orchestrator_mocked.py -v` → 11 passed, 0 failed — PASS.
- Prompt variant (if applicable): none
- Next experiment (smallest change to try): Phase 7 T023–T026 — run full suite and verify quickstart config-validation snippet from quickstart.md.
