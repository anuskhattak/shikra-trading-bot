# Tasks: Bot Orchestrator (spec008)

**Input**: `specs/008-bot-orchestrator/` (plan.md, spec.md, data-model.md, contracts/)
**Branch**: `008-bot-orchestrator`
**Date**: 2026-06-16

---

## Format: `[ID] [P?] [Story] Description with file path`

- **[P]**: Parallelizable — different files, no dependency on incomplete tasks
- **[Story]**: User story label (US1–US5) — required in all user-story phases
- Tests are **required** per plan.md Phase F (12 unit tests + 3 integration test classes)

---

## Phase 1: Setup (Config Prerequisites)

**Purpose**: Add new `config.yaml` keys that code uses for defaults. Non-breaking — both keys have code-level fallbacks.

- [x] T001 Add `max_consecutive_failures: 3` and `dry_run: false` to the `orchestrator` section in `config.yaml`

---

## Phase 2: Foundational (Blocking Prerequisite)

**Purpose**: `TimeframeEvent` dataclass must exist in `bar_monitor.py` before any multi-TF dispatcher code can reference it. T002 is independent of T001 (different files — `bar_monitor.py` vs `config.yaml`) and can start in parallel with T001. Phase 4 (US2) cannot import `TimeframeEvent` until T002 completes.

⚠️ **CRITICAL**: T012 (Phase 4) cannot begin until T002 is complete.

- [x] T002 Add `TimeframeEvent` frozen dataclass (`timeframe: Timeframe`, `bar_time: datetime`) and `_TF_PRIORITY = {Timeframe.D1: 0, Timeframe.H4: 1, Timeframe.H1: 2}` constant to `src/orchestrator/bar_monitor.py`

**Checkpoint**: `TimeframeEvent` importable from `src/orchestrator/bar_monitor.py` — Phase 4 US2 can now begin.

---

## Phase 3: User Story 1 — Bot Lifecycle, Dry-Run, Config Validation (Priority: P1) 🎯 MVP

**Goal**: `python main.py [--dry-run] [--config PATH]` starts the bot. Config is validated before any MT5 connection. Dry-run suppresses real orders while running the full H1 pipeline. Startup banner shows account info and mode.

**Independent Test**: Run `python main.py --dry-run`; confirm startup banner shows "DRY-RUN", config validates cleanly, H1 bars trigger the full pipeline, and `execute_signal()` is never called.

### Implementation for User Story 1

- [x] T003 [P] [US1] Create `src/orchestrator/config_validator.py` with `validate_config(config: dict) -> None` — implement all 6 validation rules from `specs/008-bot-orchestrator/contracts/config_validator.md`; call `logger.critical(message)` then `sys.exit(1)` on first violation; return `None` on success; skip missing keys silently; include module-level docstring and function docstring listing the 6 validated keys and the fail-fast behaviour
- [x] T004 [P] [US1] Add `_parse_args() -> argparse.Namespace` to `main.py` — `--config PATH` (default `"config.yaml"`) and `--dry-run` (store_true) using stdlib `argparse`; call `_parse_args()` at the top of `main()` before config load; if the existing `_load_config()` does not already accept a path argument, update its signature to `_load_config(path: str = "config.yaml") -> dict:` so T005 can call `_load_config(args.config)`
- [x] T005 [US1] Wire `validate_config()` call in `main.py` after `_load_config(args.config)`; derive final dry_run as `dry_run = args.dry_run or config.get("orchestrator", {}).get("dry_run", False)` (CLI `--dry-run` flag takes precedence over `config.yaml`); pass `dry_run=dry_run` to `StrategyOrchestrator()` constructor (depends on T003, T004)
- [x] T006 [P] [US1] Add `dry_run: bool = False` parameter to `StrategyOrchestrator.__init__()` in `src/orchestrator/strategy_orchestrator.py`; store as `self._dry_run`; initialize `self._consecutive_failures: int = 0` in the constructor body
- [x] T007 [US1] Enhance `_startup()` in `src/orchestrator/strategy_orchestrator.py` to emit a structured loguru banner: bot name, version, symbol, account login, server, balance, equity, and mode label `"DRY-RUN"` or `"LIVE"` (read account info via `mt5.account_info()`); if `_startup()` does not yet exist in the spec009 `StrategyOrchestrator`, create it as a new method called from the top of `run()`
- [x] T008 [US1] Add dry-run guard in `_on_new_bar()` in `src/orchestrator/strategy_orchestrator.py` — at the order-entry decision point, if `self._dry_run` is True, log `DRY-RUN — order suppressed` and skip `execute_signal()`; `manage_open_positions()` must remain outside this guard and continue to run unconditionally

### Tests for User Story 1

- [x] T009 [P] [US1] Create `tests/unit/test_orchestrator_lifecycle.py` — add `test_config_validation_rejects_negative_risk`, `test_config_validation_rejects_zero_atr_period`, `test_config_validation_passes_valid_config` (calls `validate_config()` directly; uses `pytest.raises(SystemExit)` for failure cases)
- [x] T010 [US1] Add `test_dry_run_suppresses_execute_signal`, `test_dry_run_pipeline_still_runs`, `test_startup_banner_logs_dry_run_mode`, `test_keyboard_interrupt_triggers_shutdown` to `tests/unit/test_orchestrator_lifecycle.py` (mock `execute_signal` and `run_pipeline`; for keyboard interrupt: mock main loop body to raise `KeyboardInterrupt` and assert `_shutdown()` is called)
- [x] T011 [P] [US1] Add `TestDryRun` and `TestConfigValidator` test classes to `tests/integration/test_orchestrator_mocked.py` — `TestDryRun`: dry_run=True → execute_signal not called but pipeline runs; `TestConfigValidator`: end-to-end validate_config with bad and good configs

**Checkpoint**: US1 independently testable — `python main.py --dry-run` starts, validates config, runs full pipeline without real orders.

---

## Phase 4: User Story 2 — Multi-Timeframe Bar Event Scheduler (Priority: P1)

**Goal**: Bot detects H1, H4, and D1 bar closes automatically. When multiple TFs fire simultaneously, events are processed D1→H4→H1. H4 close triggers bias/ATR refresh; D1 close resets daily counters.

**Independent Test**: Mock `poll_all_timeframe_events()` to return a synthetic `[TimeframeEvent(D1,...), TimeframeEvent(H4,...), TimeframeEvent(H1,...)]`; verify `_on_d1_bar()` runs first, then `_on_h4_bar()`, then `_on_new_bar()`, and that daily counters reset to 0 after D1.

### Implementation for User Story 2

- [x] T012 [P] [US2] Implement `poll_all_timeframe_events(last_bar_times, symbol, fetch_count)` in `src/orchestrator/bar_monitor.py` — probe latest bar for H1/H4/D1 via `mt5.copy_rates_from_pos(symbol, tf.value, 0, 2)`; compare each timestamp against `last_bar_times[tf]`; if any TF is new, fetch full `fetch_count` bars for all TFs in one shared call; build sorted `list[TimeframeEvent]` (D1=0, H4=1, H1=2 priority); return `(events, bars_dict)` — `bars_dict` is `{}` when no events fire; raise `MT5ConnectionError` if any probe returns `None` (see `specs/008-bot-orchestrator/contracts/multi_tf_monitor.md`); include docstring citing the invariants from the contract (shared fetch, empty bars_dict on no-event, D1→H4→H1 ordering)
- [x] T013 [US2] Add `_on_h4_bar(self, bars_dict: dict, bar_time: datetime) -> None` to `StrategyOrchestrator` in `src/orchestrator/strategy_orchestrator.py` — verify `self._h4_bias_service` and `self._atr_service` attributes exist in `__init__` (use the attribute names as defined in spec009; if different, use the correct names); call `self._h4_bias_service.refresh(bars_dict.get(Timeframe.H4, []))` and `self._atr_service.refresh(Timeframe.H4, bars_dict.get(Timeframe.H4, []))`, log debug message
- [x] T014 [US2] Add `_on_d1_bar(self, bar_time: datetime) -> None` to `StrategyOrchestrator` in `src/orchestrator/strategy_orchestrator.py` — fetch `mt5.account_info()`, update `self._day_start_equity` and `self._current_equity`, reset `self._session_trades = 0` and `self._consecutive_failures = 0`, log info message with date and equity
- [x] T015 [US2] Update `run()` in `src/orchestrator/strategy_orchestrator.py` — before updating dispatch calls, confirm or update `_on_new_bar()` signature to accept `bars_dict: dict` as first parameter (spec009 signature may be `_on_new_bar(bar_time)` — if so, update to `_on_new_bar(self, bars_dict: dict, bar_time: datetime) -> None` and thread `bars_dict` to the downstream pipeline call); then replace existing `poll_for_new_bar()` call with: `last_bar_times = {tf: None for tf in Timeframe}`; inside loop call `events, bars_dict = poll_all_timeframe_events(last_bar_times)`; iterate events (already sorted D1→H4→H1); dispatch to `_on_d1_bar`, `_on_h4_bar`, or `_on_new_bar`; update `last_bar_times[event.timeframe] = event.bar_time` after each dispatch

### Tests for User Story 2

- [x] T016 [US2] Add `test_on_h4_bar_calls_bias_refresh` and `test_on_d1_bar_resets_counters` to `tests/unit/test_orchestrator_lifecycle.py` — mock `H4BiasService.refresh` and `ATRService.refresh`; assert both called on H4 event; assert `_consecutive_failures` and `_session_trades` are 0 after D1 event
- [x] T017 [P] [US2] Add `TestH4D1Events` test class to `tests/integration/test_orchestrator_mocked.py` — test that events returned from a mocked `poll_all_timeframe_events()` are dispatched in D1→H4→H1 order; test cold-start (all `last_bar_times` = None → all three TFs fire simultaneously); include a weekend-gap scenario: set `last_bar_times` to Friday timestamps, advance H4 and D1 by more than one period to simulate Monday open, and confirm both H4 and D1 events fire (addresses spec.md edge case: "large gap in bar data")

**Checkpoint**: Multi-TF events fire and dispatch correctly; H4 bias and D1 daily reset verified.

---

## Phase 5: User Story 3 — Tick Loop for Position Management (Priority: P1)

**Goal**: Position management (trailing stop, partial close, drawdown check) runs continuously in the tick loop, including when the bot is in dry-run mode.

**Note**: The core tick loop was fully implemented by spec009. Spec008 adds only one change: the dry-run guard (T008) must be scoped to `execute_signal()` only and must NOT wrap `manage_open_positions()`.

**Independent Test**: Run bot in dry-run mode with an externally opened position; verify trailing stop and partial close management still executes on each tick.

### Implementation for User Story 3

- [x] T018 [US3] Confirm in `src/orchestrator/strategy_orchestrator.py` that `manage_open_positions()` is called unconditionally in `_on_new_bar()` — outside and before the dry-run guard added in T008; if the placement is ambiguous after T008, add an inline comment clarifying that position management is intentionally not affected by dry-run

### Tests for User Story 3

- [x] T018b [US3] Add `test_manage_positions_runs_in_dry_run` to `tests/unit/test_orchestrator_lifecycle.py` — instantiate `StrategyOrchestrator` with `dry_run=True`; mock a bar event and confirm `manage_open_positions()` is called and `execute_signal()` is NOT called; this verifies FR-012/FR-013 tick-loop continuity in dry-run mode

**Checkpoint**: Dry-run does not affect open position management; US3 acceptance scenarios already satisfied by spec009.

---

## Phase 6: User Story 5 — Failed-Order Pause & Unhandled Exception Recovery (Priority: P2)

**Goal**: After `max_consecutive_failures` consecutive order failures, new entries pause automatically (position management continues). Unhandled exceptions in the main loop are caught, logged, and the loop continues rather than crashing silently.

**Independent Test**: Mock `execute_signal()` to return `REJECTED` three consecutive times; confirm the 4th `_on_new_bar()` call skips `execute_signal()` and logs "pausing new entries"; confirm the counter resets to 0 on the next `ORDER_PLACED` result.

### Implementation for User Story 5

- [x] T019 [US5] Add order-outcome tracking to `_on_new_bar()` in `src/orchestrator/strategy_orchestrator.py` — after `execute_signal()` returns, check `result.action_type.value`; on `"ORDER_PLACED"` reset `self._consecutive_failures = 0`; on any other result increment `self._consecutive_failures` and emit a warning log when it reaches `max_consecutive_failures`
- [x] T020 [US5] Add entry-pause guard to the order-entry condition in `_on_new_bar()` in `src/orchestrator/strategy_orchestrator.py` — read `max_fails = self._config.get("orchestrator", {}).get("max_consecutive_failures", 3)` then check `self._consecutive_failures >= max_fails`; if paused, log info and skip `execute_signal()` for this bar (position management still runs)
- [x] T021 [US5] Add `except Exception as exc` catch-all to `run()` in `src/orchestrator/strategy_orchestrator.py` — place after the existing `except MT5ConnectionError` handler; log full traceback with `logger.error(..., exc_info=True)` and a "continuing loop" note; do NOT re-raise or break the loop

### Tests for User Story 5

- [x] T022 [US5] Add `test_consecutive_failure_counter_increments`, `test_consecutive_failure_pause_blocks_entry`, `test_consecutive_failure_counter_resets_on_success`, `test_unhandled_exception_does_not_crash_loop` to `tests/unit/test_orchestrator_lifecycle.py`

**Checkpoint**: Bot continues operating after consecutive order failures and after unexpected exceptions in the main loop.

---

## Phase 7: Polish & Final Validation

**Purpose**: Confirm all spec008 tests pass as a coherent suite; verify the quickstart scenario works end-to-end.

- [x] T023 [P] Run `pytest tests/unit/test_orchestrator_lifecycle.py -v` and confirm all 12 new unit tests pass
- [x] T024 [P] Run `pytest tests/integration/test_orchestrator_mocked.py -v` and confirm the 3 new test classes (TestDryRun, TestConfigValidator, TestH4D1Events) pass without breaking the 5 existing tests
- [x] T025 Verify the `python main.py --dry-run` quickstart scenario from `specs/008-bot-orchestrator/quickstart.md` executes without error (can be run against MT5 or with a mocked MT5 stub)
- [x] T026 [P] Run the existing spec009 pipeline integration tests (`pytest tests/integration/test_orchestrator_mocked.py -k "not TestDryRun and not TestConfigValidator and not TestH4D1Events" -v`) and confirm the 5 original tests still pass — this verifies US4 module integration (FR-016, FR-017, FR-018, FR-019) is unbroken by spec008 changes

---

## Dependencies & Execution Order

### Phase Dependencies

| Phase | Depends on | Blocks |
|-------|-----------|--------|
| Phase 1 (Setup) | None | Phase 2 |
| Phase 2 (Foundational) | None (parallel with Phase 1) | Phase 4 T012 |
| Phase 3 (US1) | Phase 1 only | Phase 5, Phase 6 |
| Phase 4 (US2) | Phase 2 (T002) | Phase 7 |
| Phase 5 (US3) | Phase 3 T008 | Phase 7 |
| Phase 6 (US5) | Phase 3 T006 | Phase 7 |
| Phase 7 (Polish) | All phases | — |

### User Story Dependencies

- **US1 (P1)**: After Phase 1 — no other story dependency; T003/T004/T006 can start in parallel
- **US2 (P1)**: After Phase 2 (T002) — can run in parallel with US1 after T002 completes
- **US3 (P1)**: After US1 T008 (dry-run guard placement must be confirmed)
- **US4 (P2)**: Already implemented by spec009; no new tasks
- **US5 (P2)**: After US1 T006 (`_consecutive_failures` state must be initialized first)

### Parallel Opportunities

```
T001 (config.yaml)
  │
  └── T002 (TimeframeEvent in bar_monitor.py)
        │
        ├─────────────────────────────────────────────────────────────┐
        │                                                             │
  T003 (config_validator.py) ── T004 (main.py argparse)    T012 (poll_all_timeframe_events)
  T006 (strategy_orchestrator init)                           │
        │                                                     │
        ├─── T005 (wire validate_config + dry_run in main.py) │
        ├─── T007 (_startup banner)                     T013 (_on_h4_bar)
        └─── T008 (dry-run guard)                       T014 (_on_d1_bar)
               │                                              │
               ├─── T009 (unit tests: config validation)  T015 (run() loop update)
               │    T010 (unit tests: dry-run)            T016 (unit tests: H4/D1)
               └─── T011 (integration tests: DryRun/ConfigValidator)
                                                         T017 (integration test: TestH4D1Events)
```

---

## Implementation Strategy

### MVP Scope (US1 Only — Phases 1–3)

1. Complete Phase 1 (T001) → Phase 2 (T002) → Phase 3 (T003–T011)
2. **Test**: `python main.py --dry-run` starts cleanly, validates config, runs pipeline without orders
3. All 6 US1 unit tests + 2 integration test classes pass
4. **Stop and validate** before proceeding to US2

### Full Delivery (All Stories — 26 tasks)

1. Phase 1 + Phase 2 → Foundation ready
2. Phase 3 (US1) → Test: dry-run + config validation works
3. Phase 4 (US2) → Test: H4/D1 events fire and dispatch correctly
4. Phase 5 (US3) → Verify: position management unaffected by dry-run
5. Phase 6 (US5) → Test: failed-order pause + exception recovery
6. Phase 7 (Polish) → All 25 tasks complete, all tests green

---

## Task Summary

| Phase | Story | Tasks | Files |
|-------|-------|-------|-------|
| 1 Setup | — | T001 | config.yaml |
| 2 Foundational | — | T002 | bar_monitor.py |
| 3 US1 | US1 (P1) | T003–T011 | config_validator.py (new), main.py, strategy_orchestrator.py, test_orchestrator_lifecycle.py (new), test_orchestrator_mocked.py |
| 4 US2 | US2 (P1) | T012–T017 | bar_monitor.py, strategy_orchestrator.py, test_orchestrator_lifecycle.py, test_orchestrator_mocked.py |
| 5 US3 | US3 (P1) | T018, T018b | strategy_orchestrator.py, test_orchestrator_lifecycle.py |
| 6 US5 | US5 (P2) | T019–T022 | strategy_orchestrator.py, test_orchestrator_lifecycle.py |
| 7 Polish | — | T023–T026 | — |

**Total**: 26 tasks across 6 modified files, 2 new files (config_validator.py, test_orchestrator_lifecycle.py)

---

## Notes

- `[P]` tasks touch different files and have no incomplete dependencies — can be executed in parallel
- `[Story]` label maps directly to user story IDs in `specs/008-bot-orchestrator/spec.md`
- **Do not remove `poll_for_new_bar()`** from `bar_monitor.py` — existing spec009 tests depend on it; `poll_all_timeframe_events()` is additive
- MT5 imports must remain confined to `bar_monitor.py` and `strategy_orchestrator.py` only
- US4 (Module Integration) was fully implemented by spec009; T026 (Polish) verifies it remains unbroken
- Config validation fails fast on first violation (not aggregated) — matches contract in `contracts/config_validator.md`
- Unit test count: 13 (12 original + T018b `test_manage_positions_runs_in_dry_run`); 3 integration test classes unchanged
- `_last_h4_bar_time`/`_last_d1_bar_time` are NOT instance fields — held in local `last_bar_times` dict in `run()` (see data-model.md revision)
