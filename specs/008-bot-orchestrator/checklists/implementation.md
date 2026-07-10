# Implementation Review Checklist: Bot Orchestrator (spec008)

**Purpose**: Verify each task is correctly implemented, tested, and meets quality gates before marking spec008 complete
**Created**: 2026-06-16
**Feature**: [spec.md](../spec.md) | [plan.md](../plan.md) | [tasks.md](../tasks.md)
**Branch**: `008-bot-orchestrator`

Mark items `[x]` as each task is completed. Each section maps to a phase in `tasks.md`.

---

## Phase 1 & 2: Setup + Foundational (T001–T002)

- [x] CHK001 `config.yaml` has `max_consecutive_failures: 3` under `orchestrator:` section
- [x] CHK002 `config.yaml` has `dry_run: false` under `orchestrator:` section
- [x] CHK003 `TimeframeEvent` frozen dataclass exists in `src/orchestrator/bar_monitor.py` with `timeframe: Timeframe` and `bar_time: datetime` fields
- [x] CHK004 `_TF_PRIORITY = {Timeframe.D1: 0, Timeframe.H4: 1, Timeframe.H1: 2}` constant defined in `src/orchestrator/bar_monitor.py`
- [x] CHK005 `TimeframeEvent` is importable: `from src.orchestrator.bar_monitor import TimeframeEvent` succeeds

---

## Phase 3: User Story 1 — Bot Lifecycle, Dry-Run, Config Validation (T003–T011)

### config_validator.py (T003)

- [x] CHK006 `src/orchestrator/config_validator.py` file exists
- [x] CHK007 `validate_config(config: dict) -> None` function signature is correct
- [x] CHK008 Module-level docstring present in `config_validator.py`
- [x] CHK009 Function docstring lists all 6 validated keys and states fail-fast behaviour
- [x] CHK010 Missing keys are silently skipped (no KeyError on partial config)
- [x] CHK011 `config = None` → `logger.critical(...)` + `sys.exit(1)`
- [x] CHK012 `config` is not a dict → `logger.critical(...)` + `sys.exit(1)`
- [x] CHK013 `risk.risk_percent = -1` → exits with message containing `"risk.risk_percent"`
- [x] CHK014 `risk.risk_percent = 6` → exits (> 5 not allowed)
- [x] CHK015 `risk.max_lot_size = 0` → exits with message containing `"max_lot_size"`
- [x] CHK016 `risk.min_lot_size >= max_lot_size` → exits with message containing `"min_lot_size"`
- [x] CHK017 `analysis.atr.period = 0` → exits with message containing `"atr.period"`
- [x] CHK018 `orchestrator.max_reconnect_retries = 0` → exits (must be ≥ 1)
- [x] CHK019 `smc_engine.confidence_threshold = 0` → exits (must be > 0)
- [x] CHK020 `smc_engine.confidence_threshold = 1.5` → exits (must be ≤ 1.0)
- [x] CHK021 Valid config dict → returns `None`, no exception

### main.py (T004–T005)

- [x] CHK022 `_parse_args()` function exists in `main.py` and returns `argparse.Namespace`
- [x] CHK023 `python main.py --help` shows `--config` and `--dry-run` options
- [x] CHK024 `--config` defaults to `"config.yaml"` when not supplied
- [x] CHK025 `--dry-run` is a boolean flag (store_true), not a value argument
- [x] CHK026 `_load_config()` accepts a `path` argument (or `path: str = "config.yaml"` default)
- [x] CHK027 `validate_config()` is called in `main()` after config is loaded, before MT5 connection
- [x] CHK028 Final `dry_run` value merges CLI and config: `args.dry_run or config.get("orchestrator", {}).get("dry_run", False)`
- [x] CHK029 `StrategyOrchestrator` receives `dry_run=dry_run` keyword argument
- [x] CHK030 Invalid config causes `sys.exit(1)` before any MT5 call is made

### strategy_orchestrator.py constructor + startup (T006–T007)

- [x] CHK031 `StrategyOrchestrator.__init__()` accepts `dry_run: bool = False` parameter
- [x] CHK032 `self._dry_run = dry_run` stored in constructor
- [x] CHK033 `self._consecutive_failures: int = 0` initialized in constructor
- [x] CHK034 `_startup()` method exists (created or enhanced)
- [x] CHK035 `_startup()` emits log line containing bot name and version
- [x] CHK036 `_startup()` emits log line containing MT5 account login and server
- [x] CHK037 `_startup()` emits log line containing account balance and equity
- [x] CHK038 `_startup()` emits `"DRY-RUN"` when `self._dry_run is True`
- [x] CHK039 `_startup()` emits `"LIVE"` when `self._dry_run is False`
- [x] CHK040 `_startup()` is called at the start of `run()` (before the main loop)

### Dry-run guard in _on_new_bar() (T008)

- [x] CHK041 `_on_new_bar()` contains a dry-run guard checking `self._dry_run`
- [x] CHK042 When `dry_run=True`, a `"DRY-RUN"` message is logged at the order-entry point
- [x] CHK043 When `dry_run=True`, `execute_signal()` is NOT called
- [x] CHK044 `manage_open_positions()` is called BEFORE (or completely outside) the dry-run guard
- [x] CHK045 `manage_open_positions()` is called unconditionally in `_on_new_bar()` regardless of dry-run state

### Unit tests: User Story 1 (T009–T010)

- [x] CHK046 `tests/unit/test_orchestrator_lifecycle.py` file exists
- [x] CHK047 `test_config_validation_rejects_negative_risk` passes (uses `pytest.raises(SystemExit)`)
- [x] CHK048 `test_config_validation_rejects_zero_atr_period` passes
- [x] CHK049 `test_config_validation_passes_valid_config` passes (no exception raised)
- [x] CHK050 `test_dry_run_suppresses_execute_signal` passes (execute_signal call count = 0)
- [x] CHK051 `test_dry_run_pipeline_still_runs` passes (pipeline/run_pipeline call count > 0)
- [x] CHK052 `test_startup_banner_logs_dry_run_mode` passes ("DRY-RUN" in captured log output)
- [x] CHK053 `test_keyboard_interrupt_triggers_shutdown` passes (`_shutdown()` called after KeyboardInterrupt)

### Integration tests: User Story 1 (T011)

- [x] CHK054 `TestDryRun` class exists in `tests/integration/test_orchestrator_mocked.py`
- [x] CHK055 `TestConfigValidator` class exists in `tests/integration/test_orchestrator_mocked.py`
- [x] CHK056 `TestDryRun` tests: `dry_run=True` → execute_signal not called but pipeline runs
- [x] CHK057 `TestConfigValidator` tests: end-to-end validate_config with bad and good configs

---

## Phase 4: User Story 2 — Multi-Timeframe Bar Event Scheduler (T012–T017)

### bar_monitor.py — poll_all_timeframe_events() (T002 + T012)

- [x] CHK058 `poll_all_timeframe_events()` function exists in `src/orchestrator/bar_monitor.py`
- [x] CHK059 Function docstring present, citing invariants from contracts/multi_tf_monitor.md
- [x] CHK060 Signature: `(last_bar_times: dict, symbol: str = ..., fetch_count: int = 150) -> tuple[list[TimeframeEvent], dict]`
- [x] CHK061 Probes H1, H4, D1 via `mt5.copy_rates_from_pos(symbol, tf.value, 0, 2)`
- [x] CHK062 Only fetches full bars when at least one TF has a new bar (no fetch on no-event tick)
- [x] CHK063 Full fetch is one shared call for all TFs (not a separate MT5 call per TF)
- [x] CHK064 Events are sorted D1 → H4 → H1 (by `_TF_PRIORITY`)
- [x] CHK065 Returns `([], {})` when no new bars detected
- [x] CHK066 Returns non-empty events when any TF timestamp advances
- [x] CHK067 `last_bar_times[tf] = None` → TF always fires a `TimeframeEvent` (cold-start)
- [x] CHK068 `poll_for_new_bar()` still exists and its existing tests still pass (additive, not replaced)
- [x] CHK069 Raises `MT5ConnectionError` when any probe returns `None`

### strategy_orchestrator.py — new handlers (T013–T014)

- [x] CHK070 `_on_h4_bar(self, bars_dict: dict, bar_time: datetime) -> None` method exists
- [x] CHK071 `_on_h4_bar()` calls `self._h4_bias_service.refresh(...)` with H4 bars
- [x] CHK072 `_on_h4_bar()` calls `self._atr_service.refresh(Timeframe.H4, ...)` with H4 bars
- [x] CHK073 `_on_h4_bar()` logs a debug message with `bar_time`
- [x] CHK074 `_on_d1_bar(self, bar_time: datetime) -> None` method exists
- [x] CHK075 `_on_d1_bar()` updates `self._day_start_equity` from `mt5.account_info()`
- [x] CHK076 `_on_d1_bar()` resets `self._session_trades = 0`
- [x] CHK077 `_on_d1_bar()` resets `self._consecutive_failures = 0`
- [x] CHK078 `_on_d1_bar()` logs date and reset equity at INFO level

### strategy_orchestrator.py — run() loop update (T015)

- [x] CHK079 `run()` initializes `last_bar_times = {tf: None for tf in Timeframe}` before the loop
- [x] CHK080 `run()` calls `poll_all_timeframe_events(last_bar_times)` inside the loop
- [x] CHK081 `_on_new_bar()` signature now accepts `bars_dict: dict` as first parameter
- [x] CHK082 `last_bar_times[event.timeframe] = event.bar_time` updated after each dispatched event
- [x] CHK083 Events dispatched in D1 → H4 → H1 order within the same loop iteration
- [x] CHK084 `MT5ConnectionError` is still caught and triggers `_reconnect()`
- [x] CHK085 `KeyboardInterrupt` still caught and breaks the loop cleanly → `_shutdown()` called

### Unit + integration tests: User Story 2 (T016–T017)

- [x] CHK086 `test_on_h4_bar_calls_bias_refresh` passes (`H4BiasService.refresh` called)
- [x] CHK087 `test_on_d1_bar_resets_counters` passes (`_consecutive_failures` and `_session_trades` are 0)
- [x] CHK088 `TestH4D1Events` class exists in `tests/integration/test_orchestrator_mocked.py`
- [x] CHK089 `TestH4D1Events` verifies D1 handler runs before H4 before H1
- [x] CHK090 `TestH4D1Events` includes cold-start scenario (all `last_bar_times=None` → all three TFs fire)
- [x] CHK091 `TestH4D1Events` includes weekend-gap scenario (Friday → Monday timestamps, H4+D1 advance)

---

## Phase 5: User Story 3 — Tick Loop for Position Management (T018–T018b)

- [x] CHK092 `manage_open_positions()` call in `_on_new_bar()` is outside the dry-run guard
- [x] CHK093 `manage_open_positions()` call appears before the dry-run guard in code order
- [x] CHK094 `test_manage_positions_runs_in_dry_run` exists in `tests/unit/test_orchestrator_lifecycle.py`
- [x] CHK095 `test_manage_positions_runs_in_dry_run` passes: `dry_run=True` → `manage_open_positions()` called, `execute_signal()` not called

---

## Phase 6: User Story 5 — Failed-Order Pause & Error Recovery (T019–T022)

### Consecutive failures tracking (T019–T020)

- [x] CHK096 `_on_new_bar()` increments `self._consecutive_failures` when `execute_signal()` returns anything other than `ORDER_PLACED`
- [x] CHK097 `_on_new_bar()` resets `self._consecutive_failures = 0` when result is `ORDER_PLACED`
- [x] CHK098 A warning log is emitted when `_consecutive_failures` reaches `max_consecutive_failures`
- [x] CHK099 `max_consecutive_failures` is read from `self._config.get("orchestrator", {}).get("max_consecutive_failures", 3)` (not hardcoded)
- [x] CHK100 When `_consecutive_failures >= max_consecutive_failures`, `execute_signal()` is NOT called for that bar
- [x] CHK101 An info-level log is emitted when new entries are paused due to failures
- [x] CHK102 `manage_open_positions()` still runs normally when entries are paused

### Unhandled exception catch (T021)

- [x] CHK103 `run()` has `except Exception as exc` catch after `except MT5ConnectionError`
- [x] CHK104 Caught exception is logged with `logger.error(..., exc_info=True)` (full traceback)
- [x] CHK105 Log message includes "continuing loop" or equivalent to signal non-fatal handling
- [x] CHK106 Loop does NOT break or re-raise after catching a generic `Exception`

### Unit tests: User Story 5 (T022)

- [x] CHK107 `test_consecutive_failure_counter_increments` passes
- [x] CHK108 `test_consecutive_failure_pause_blocks_entry` passes (execute_signal skipped after N failures)
- [x] CHK109 `test_consecutive_failure_counter_resets_on_success` passes
- [x] CHK110 `test_unhandled_exception_does_not_crash_loop` passes (loop continues after generic Exception)

---

## Phase 7: Polish & Final Validation (T023–T026)

### Test suite (T023–T024)

- [x] CHK111 `pytest tests/unit/test_orchestrator_lifecycle.py -v` → all 14 unit tests PASS
- [x] CHK112 `pytest tests/integration/test_orchestrator_mocked.py -v` → all 11 tests PASS (5 original + 6 new across 3 classes)
- [x] CHK113 No existing spec009 tests broken (original 5 tests in test_orchestrator_mocked.py still PASS)

### Quickstart verification (T025)

- [x] CHK114 Config validation snippet from quickstart.md executes without error (`Config OK`)
- [x] CHK115 Startup banner logs "DRY-RUN" — verified by `test_startup_banner_logs_dry_run_mode` unit test
- [x] CHK116 Config validates silently — no CRITICAL log for valid `config.yaml` (verified via snippet)
- [x] CHK117 H1 bar event processed without uncaught exception — verified by 11 integration tests passing

### US4 regression check (T026)

- [x] CHK118 `pytest tests/integration/test_orchestrator_mocked.py -k "not TestDryRun and not TestConfigValidator and not TestH4D1Events" -v` → all 5 original tests PASS
- [x] CHK119 No `NoneType` or `AttributeError` in the H1 pipeline for module data handoff (ATR → SMC → risk → execution)

---

## Code Quality Gates (CLAUDE.md)

- [x] CHK120 All new functions have type hints: `validate_config(config: dict) -> None`, `poll_all_timeframe_events(...) -> tuple[...]`, `_on_h4_bar(...)`, `_on_d1_bar(...)`
- [x] CHK121 All new public functions have docstrings (`validate_config`, `poll_all_timeframe_events`)
- [x] CHK122 No MT5 imports added outside `bar_monitor.py` and `strategy_orchestrator.py`
- [x] CHK123 No secrets or credentials hardcoded in any modified file
- [x] CHK124 `poll_for_new_bar()` still exists and is unchanged in `bar_monitor.py`
- [x] CHK125 `_last_h4_bar_time` and `_last_d1_bar_time` are NOT added as instance fields (they live in `last_bar_times` dict in `run()`)
- [x] CHK126 Unit test coverage for new orchestrator code is visually estimated ≥ 80% (14 unit tests covering all major branches)

---

## Pre-Merge Checklist

- [x] CHK127 All 26 tasks in `tasks.md` are marked `[x]` complete
- [x] CHK128 All CHK items above are marked `[x]`
- [x] CHK129 `git diff master` confirms spec008 files in diff: `main.py`, `config.yaml`, `src/orchestrator/bar_monitor.py`, `src/orchestrator/strategy_orchestrator.py`, `src/orchestrator/config_validator.py` (new), `tests/unit/test_orchestrator_lifecycle.py` (new), `tests/integration/test_orchestrator_mocked.py`
- [x] CHK130 Commit message follows project convention and references spec008

---

## Notes

- Check items off as completed: change `[ ]` → `[x]`
- If a check fails, note the failure inline and update the relevant task in `tasks.md`
- CHK001–CHK005: Setup/Foundational gates
- CHK006–CHK057: US1 (dry-run, config validation, lifecycle)
- CHK058–CHK091: US2 (multi-timeframe scheduler)
- CHK092–CHK095: US3 (tick loop verification)
- CHK096–CHK110: US5 (failed-order pause, exception recovery)
- CHK111–CHK119: Polish and regression checks
- CHK120–CHK130: Quality gates and pre-merge
