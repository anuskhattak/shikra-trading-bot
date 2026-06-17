---
id: PHR-0071
title: Implement Multi-Timeframe Bar Event Scheduler
stage: green
date: 2026-06-17
surface: agent
model: claude-sonnet-4-6
feature: 008-bot-orchestrator
branch: 008-bot-orchestrator
user: anaskhattak
command: "In spec008 task.md implement task phase4"
labels: [multi-timeframe, bar-monitor, orchestrator, dispatch, H4, D1, poll_all_timeframe_events, integration-tests, unit-tests]
links:
  spec: specs/008-bot-orchestrator/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - src/orchestrator/bar_monitor.py
  - src/orchestrator/strategy_orchestrator.py
  - tests/unit/test_orchestrator_lifecycle.py
  - tests/integration/test_orchestrator_mocked.py
  - specs/008-bot-orchestrator/tasks.md
tests:
  - tests/unit/test_orchestrator_lifecycle.py::test_on_h4_bar_calls_bias_refresh
  - tests/unit/test_orchestrator_lifecycle.py::test_on_d1_bar_resets_counters
  - tests/integration/test_orchestrator_mocked.py::TestH4D1Events::test_events_dispatched_in_d1_h4_h1_order
  - tests/integration/test_orchestrator_mocked.py::TestH4D1Events::test_cold_start_all_three_tfs_fire
  - tests/integration/test_orchestrator_mocked.py::TestH4D1Events::test_weekend_gap_h4_and_d1_both_fire
---

## Prompt

In spec008 task.md implement task phase4

## Response snapshot

Implemented all 6 tasks in Phase 4 (US2 — Multi-Timeframe Bar Event Scheduler): added `poll_all_timeframe_events()` to `bar_monitor.py` (T012), added `_on_h4_bar()` and `_on_d1_bar()` handlers to `StrategyOrchestrator` (T013–T014), replaced the single-TF `poll_for_new_bar()` loop in `run()` with a multi-TF dispatch loop sorted D1→H4→H1 (T015), and added 2 unit tests (T016) plus the `TestH4D1Events` integration class with 3 scenarios (T017). Also fixed a pre-existing `TestStartup` bug (`mock_account.balance` missing) and updated `TestReconnectionExhausted` to patch `poll_all_timeframe_events` after the import change. All 20 tests pass.

## Outcome

- ✅ Impact: Bot now detects H1, H4, and D1 bar closes simultaneously; multiple TF events on the same poll are dispatched in D1→H4→H1 priority order; H4 close refreshes bias and ATR; D1 close resets daily counters and equity snapshot. Phase 4 (T012–T017) is fully complete.
- 🧪 Tests: 20 passed (9 unit + 11 integration); 5 new tests added in T016/T017; 20 total pass with 0 failures.
- 📁 Files: bar_monitor.py (+44 lines), strategy_orchestrator.py (import updated, +23 lines for 2 new methods, run() loop replaced), test_orchestrator_lifecycle.py (+22 lines), test_orchestrator_mocked.py (+2 lines import, TestReconnectionExhausted patched, +80 lines TestH4D1Events), tasks.md (T012–T017 marked complete).
- 🔁 Next prompts: "implement spec008 phase5" (US3 — confirm manage_open_positions is unaffected by dry-run, T018/T018b); "implement spec008 phase6" (US5 — consecutive failure pause + exception recovery, T019–T022); "implement spec008 phase7" (Polish — run full test suite, verify quickstart).
- 🧠 Reflection: Replacing `poll_for_new_bar` in `run()` required updating `TestReconnectionExhausted` to patch the new function name — the patch target must match the import in the module under test, not the original definition location. Keeping `poll_for_new_bar` in `bar_monitor.py` (not in strategy_orchestrator) was correct per spec; the integration test update was the only coupling change needed.

## Evaluation notes (flywheel)

- Failure modes observed: (1) `test_on_h4_bar_calls_bias_refresh` initially failed because `_h4_bias_service` is constructed as a real `H4BiasService` inside `__init__` — not passed as a dependency — so calls are not tracked by mock. Fixed by swapping `orch._h4_bias_service = MagicMock()` after construction. (2) `TestStartup` had a pre-existing bug: `mock_account.balance` was never set, causing `:.2f` format to fail on MagicMock in Python 3.14; fixed by adding `mock_account.balance = 10000.0`.
- Graders run and results (PASS/FAIL): `pytest tests/unit/test_orchestrator_lifecycle.py tests/integration/test_orchestrator_mocked.py -v` → 20 passed, 0 failed — PASS.
- Prompt variant (if applicable): none
- Next experiment (smallest change to try): Extract `_h4_bias_service` as a constructor parameter (like `atr_service`) so test helpers can inject a mock directly, removing the need for post-construction attribute swapping.
