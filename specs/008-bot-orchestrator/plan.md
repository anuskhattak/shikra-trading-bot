# Implementation Plan: Bot Orchestrator

**Branch**: `008-bot-orchestrator` | **Date**: 2026-06-16 | **Spec**: [spec.md](./spec.md)  
**Input**: Feature specification from `/specs/008-bot-orchestrator/spec.md`

---

## Summary

Extend the existing `src/orchestrator/` layer (created in spec009) to complete the bot's lifecycle and multi-timeframe scheduling contract. The core H1 polling loop, reconnection, kill-switch, and 5-stage pipeline are already functional. Spec008 adds: explicit H4/D1 bar event detection and routing, dry-run mode (CLI flag that suppresses real orders), CLI argparse in `main.py`, startup config validation, enhanced startup banner, failed-order pause counter, and daily trade counter reset on D1 close. Five files are modified; one new file is created (`config_validator.py`); two test files are extended/created.

---

## Technical Context

**Language/Version**: Python 3.10+  
**Primary Dependencies**: loguru, PyYAML, python-dotenv, argparse (stdlib) — all in requirements.txt  
**Storage**: In-memory state only (`_consecutive_failures`, `_day_start_equity`, `_session_trades`); no new persistence  
**Testing**: pytest — mirrors existing `test_orchestrator_mocked.py` pattern  
**Target Platform**: Windows (MT5 runs on Windows); same process as existing orchestrator  
**Project Type**: Single Python project under `src/`  
**Performance Goals**: Multi-TF event detection adds < 5ms per polling cycle (3 timestamp comparisons)  
**Constraints**: No MT5 imports outside `bar_monitor.py` and `strategy_orchestrator.py`; dry-run must not change pipeline logic

---

## Constitution Check

*GATE: Must pass before Phase 0 research.*

| Gate | Status | Notes |
|------|--------|-------|
| Builds on existing `src/orchestrator/` — no new package | ✅ PASS | spec009 created the package; spec008 extends it |
| No MT5 import outside `bar_monitor.py` and `strategy_orchestrator.py` | ✅ PASS | `config_validator.py` and `main.py` are MT5-free |
| Dry-run flag passed through — does not fork pipeline logic | ✅ PASS | One `if dry_run` guard at order placement only |
| H4/D1 detection is timestamp-comparison only — no new data fetch | ✅ PASS | Bars already fetched by `poll_for_new_bar()` |
| No scope creep into monitoring/dashboard (spec010) | ✅ PASS | Startup banner uses loguru only |
| All new config keys have defaults — no breaking config changes | ✅ PASS | `orchestrator.dry_run`, `orchestrator.max_consecutive_failures` default gracefully |

---

## Project Structure

### Documentation (this feature)

```text
specs/008-bot-orchestrator/
├── plan.md              ← this file
├── research.md          ← Phase 0 output
├── data-model.md        ← Phase 1 output
├── contracts/
│   ├── multi_tf_monitor.md     ← MultiTimeframeMonitor API contract
│   └── config_validator.md     ← validate_config() API contract
├── quickstart.md        ← Phase 1 output
└── tasks.md             ← Phase 2 output (/sp.tasks command)
```

### Source Code Changes

```text
main.py                                   ← ENHANCE: argparse, --dry-run, --config, config validation

src/orchestrator/
├── bar_monitor.py                        ← ENHANCE: add poll_all_timeframe_events()
├── strategy_orchestrator.py              ← ENHANCE: H4/D1 handlers, dry-run, failed-order pause,
│                                                     daily reset, enhanced startup banner,
│                                                     unhandled exception catch in run loop
├── config_validator.py                   ← NEW: validate_config() — startup validation
├── models.py                             ← NO CHANGE (PipelineContext/BarEvent already complete)
└── pipeline.py                           ← NO CHANGE (5-stage pipeline already complete)

tests/
├── unit/
│   └── test_orchestrator_lifecycle.py    ← NEW: unit tests for spec008-specific behaviors
└── integration/
    └── test_orchestrator_mocked.py       ← ENHANCE: add dry-run, H4/D1, config-validation tests
```

**Structure Decision**: Single project; extend existing orchestrator package. Minimal footprint — 1 new file, 4 modified files, 1 enhanced + 1 new test file.

---

## Design Decisions (Phase 0 Research)

See [research.md](./research.md) for full rationale. Key decisions:

| Decision | Choice | Why |
|----------|--------|-----|
| H4/D1 detection mechanism | Add `poll_all_timeframe_events()` to `bar_monitor.py` — compare stored timestamps for each TF | Bars already fetched by existing `poll_for_new_bar()`; re-using same fetch, no extra MT5 calls |
| Event ordering | Return events sorted D1 → H4 → H1 | D1 ATR must update before H4 bias; H4 bias before H1 SMC pipeline |
| Dry-run mode activation | `--dry-run` CLI flag → `StrategyOrchestrator(dry_run=True)` | Single parameter propagated inward; no fork in pipeline logic |
| Dry-run enforcement point | Single `if self._dry_run` guard before `execute_signal()` | Pipeline runs fully (observation mode); only order submission suppressed |
| CLI argument parser | `argparse` in `main.py`, `--config PATH`, `--dry-run` | Standard Python stdlib; no extra dependency |
| Config validation | New `config_validator.py` with `validate_config(config) -> None` | Separates concern; raises `SystemExit` with descriptive message on invalid values |
| Validated keys | `risk.risk_percent` (0 < x ≤ 5), `risk.max_lot_size` (> 0), `analysis.atr.period` (> 0), `orchestrator.max_reconnect_retries` (> 0) | Only parameters whose invalid values cause silent incorrect behaviour |
| Startup banner | `_startup()` emits a structured log block: name, version, account, server, symbol, balance | Uses existing loguru; no rich/monitoring scope creep |
| Failed-order pause | `_consecutive_failures: int` counter in `StrategyOrchestrator`; pause entries (not positions) after `max_consecutive_failures` (config, default 3); reset on successful order | FR-023; prevents runaway retry on broker-side issue |
| Daily reset trigger | `_on_d1_bar()` handler resets `_day_start_equity`, `_session_trades`, `_consecutive_failures` | D1 close is the natural day boundary; aligns with drawdown guard day-start semantics |
| Unhandled exception handling | Wrap `while True` body in `except Exception as exc` after known error types | Prevents silent freeze; logs traceback and re-enters loop rather than crashing |

---

## Implementation Phases

### Phase A — `main.py` Enhancement

**Add CLI argument parsing:**
```python
import argparse

def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Shikra XAUUSD trading bot")
    p.add_argument("--config",   default="config.yaml", help="Path to config YAML")
    p.add_argument("--dry-run",  action="store_true",   help="Run pipeline without placing real orders")
    return p.parse_args()
```

**Call config validation before constructing services:**
```python
from src.orchestrator.config_validator import validate_config
...
config = _load_config(args.config)
validate_config(config)
```

**Pass `dry_run` to orchestrator:**
```python
orchestrator = StrategyOrchestrator(
    broker, order_manager, atr_service, exec_engine, config,
    kill_switch_path=kill_switch_path,
    dry_run=args.dry_run,
)
```

---

### Phase B — `config_validator.py` — NEW FILE

**`validate_config(config: dict) -> None`:**

| Validation | Rule | Error message |
|------------|------|---------------|
| `risk.risk_percent` | 0 < x ≤ 5.0 | "risk.risk_percent must be between 0 and 5 (got {x})" |
| `risk.max_lot_size` | > 0 | "risk.max_lot_size must be > 0 (got {x})" |
| `risk.min_lot_size` | > 0 and < max_lot_size | "risk.min_lot_size must be > 0 and < max_lot_size" |
| `analysis.atr.period` | int > 0 | "analysis.atr.period must be a positive integer (got {x})" |
| `orchestrator.max_reconnect_retries` | int ≥ 1 | "orchestrator.max_reconnect_retries must be >= 1 (got {x})" |
| `smc_engine.confidence_threshold` | 0 < x ≤ 1.0 | "smc_engine.confidence_threshold must be in (0, 1] (got {x})" |

Raises `SystemExit(1)` (with `logger.critical()` message) on any violation. Returns `None` on success.

---

### Phase C — `bar_monitor.py` Enhancement

**Add `poll_all_timeframe_events()` alongside existing `poll_for_new_bar()`:**

```python
@dataclass
class TimeframeEvent:
    timeframe: Timeframe
    bar_time:  datetime

def poll_all_timeframe_events(
    last_bar_times: dict[Timeframe, Optional[datetime]],
    symbol: str = SYMBOL,
    fetch_count: int = 150,
) -> tuple[list[TimeframeEvent], dict[Timeframe, list[OHLCVBar]]]:
    """Detect new bar closes across H1, H4, D1 in a single polling cycle.

    Returns:
        (events, new_h1_time_or_last, bars_dict)
        events are sorted D1 → H4 → H1 (dependency order).
        bars_dict is populated only when at least one new bar is detected.
    """
```

**Internal logic:**
- Probe latest bar for H1, H4, D1 with `mt5.copy_rates_from_pos(symbol, tf.value, 0, 2)`
- Compare each TF timestamp against `last_bar_times[tf]`
- If any TF has a new bar → fetch full `fetch_count` bars for all TFs (one shared fetch)
- Build `TimeframeEvent` list for all changed TFs; sort by timeframe priority (D1=0, H4=1, H1=2)
- Return events + bars_dict

**Key invariant**: bars_dict is fetched once regardless of how many TFs fire — no extra MT5 calls.

---

### Phase D — `strategy_orchestrator.py` Enhancement

**Constructor change:**
```python
def __init__(self, ..., dry_run: bool = False) -> None:
    ...
    self._dry_run = dry_run
    self._consecutive_failures: int = 0
    self._last_h4_bar_time: Optional[datetime] = None
    self._last_d1_bar_time: Optional[datetime] = None
```

**`_startup()` enhanced banner:**
```python
account = mt5.account_info()
cfg_proj = self._config.get("project", {})
logger.info(
    f"\n{'='*55}\n"
    f"  {cfg_proj.get('name','Shikra')} v{cfg_proj.get('version','?')}  |  {cfg_proj.get('asset','XAUUSD')}\n"
    f"  Account : {account.login if account else 'N/A'}\n"
    f"  Server  : {account.server if account else 'N/A'}\n"
    f"  Balance : {account.balance:.2f}  Equity: {account.equity:.2f}\n"
    f"  Mode    : {'DRY-RUN' if self._dry_run else 'LIVE'}\n"
    f"{'='*55}"
)
```

**`run()` loop — add H4/D1 event dispatch and unhandled exception catch:**
```python
def run(self) -> None:
    self._startup()
    last_bar_times = {tf: None for tf in Timeframe}

    while True:
        try:
            time.sleep(POLL_INTERVAL_SECONDS)
            events, bars_dict = poll_all_timeframe_events(last_bar_times)

            for event in events:                    # sorted D1 → H4 → H1
                last_bar_times[event.timeframe] = event.bar_time
                if event.timeframe == Timeframe.D1:
                    self._on_d1_bar(event.bar_time)
                elif event.timeframe == Timeframe.H4:
                    self._on_h4_bar(bars_dict, event.bar_time)
                else:                               # H1
                    self._on_new_bar(bars_dict, event.bar_time)

        except KeyboardInterrupt:
            break
        except MT5ConnectionError as exc:
            logger.warning(f"MT5 disconnected: {exc}")
            self._reconnect()
        except Exception as exc:
            logger.error(f"Unhandled exception in main loop: {exc!r}", exc_info=True)
            # Continue loop — do not crash; operator can kill-switch if needed

    self._shutdown()
```

**New `_on_h4_bar()` handler:**
```python
def _on_h4_bar(self, bars_dict: dict, bar_time: datetime) -> None:
    """H4 close: refresh H4 bias and recalibrate ATR for H4 timeframe."""
    h4_bars = bars_dict.get(Timeframe.H4, [])
    if h4_bars:
        self._h4_bias_service.refresh(h4_bars)
        self._atr_service.refresh(Timeframe.H4, h4_bars)
    logger.debug(f"H4 bar processed: {bar_time.isoformat()}")
```

**New `_on_d1_bar()` handler:**
```python
def _on_d1_bar(self, bar_time: datetime) -> None:
    """D1 close: reset daily counters and update day-start equity."""
    account = mt5.account_info()
    if account is not None:
        self._day_start_equity = float(account.equity)
        self._current_equity   = float(account.equity)
    self._session_trades       = 0
    self._consecutive_failures = 0
    logger.info(f"Daily reset: day_start_equity={self._day_start_equity:.2f}, date={bar_time.date()}")
```

**`_on_new_bar()` — add dry-run guard and failed-order tracking:**
```python
# In the order entry block:
if not kill_active and signal_allowed:
    if self._dry_run:
        logger.info(f"[{signal_id[:8]}] DRY-RUN — order suppressed (would be {ctx.entry_signal.direction.value})")
    else:
        result = self._execution_engine.execute_signal(exec_signal, ...)
        if result.action_type.value == "ORDER_PLACED":
            self._session_trades += 1
            self._consecutive_failures = 0
        else:
            self._consecutive_failures += 1
            max_fails = self._config.get("orchestrator", {}).get("max_consecutive_failures", 3)
            if self._consecutive_failures >= max_fails:
                logger.warning(
                    f"[{signal_id[:8]}] {self._consecutive_failures} consecutive order failures "
                    f"— pausing new entries"
                )
```

**Add failure-pause guard to entry condition:**
```python
max_fails = self._config.get("orchestrator", {}).get("max_consecutive_failures", 3)
entry_paused = (self._consecutive_failures >= max_fails)

if not kill_active and not entry_paused and signal_allowed:
    ...
```

---

### Phase E — `config.yaml` Update

Add two new orchestrator keys (both have code-level defaults so no breaking change):
```yaml
orchestrator:
  max_reconnect_retries: 5
  reconnect_backoff_base_seconds: 1
  max_consecutive_failures: 3   # NEW: pause entries after N consecutive order failures
  dry_run: false                # NEW: can also be set via --dry-run CLI flag
```

---

### Phase F — Tests

**New file: `tests/unit/test_orchestrator_lifecycle.py`**

| Test | Coverage |
|------|---------|
| `test_dry_run_suppresses_execute_signal` | dry_run=True → execute_signal never called |
| `test_dry_run_pipeline_still_runs` | dry_run=True → run_pipeline called (pipeline not skipped) |
| `test_config_validation_rejects_negative_risk` | validate_config with risk_percent=-1 → SystemExit |
| `test_config_validation_rejects_zero_atr_period` | validate_config with atr.period=0 → SystemExit |
| `test_config_validation_passes_valid_config` | valid config → no exception |
| `test_consecutive_failure_counter_increments` | failed order → _consecutive_failures += 1 |
| `test_consecutive_failure_pause_blocks_entry` | 3 failures → next bar skips execute_signal |
| `test_consecutive_failure_counter_resets_on_success` | successful order → _consecutive_failures = 0 |
| `test_on_d1_bar_resets_counters` | _on_d1_bar() → session_trades=0, consecutive_failures=0 |
| `test_on_h4_bar_calls_bias_refresh` | _on_h4_bar() → H4BiasService.refresh called |
| `test_startup_banner_logs_dry_run_mode` | dry_run=True startup → "DRY-RUN" in logged output |
| `test_unhandled_exception_does_not_crash_loop` | generic Exception in loop body → loop continues |

**Enhance: `tests/integration/test_orchestrator_mocked.py`**

Add 3 new test classes:
- `TestDryRun` — dry_run=True → execute_signal not called but pipeline runs
- `TestH4D1Events` — multi-TF events → D1 handler then H4 handler then H1 handler in order
- `TestConfigValidator` — validate_config end-to-end with bad and good configs

---

## Dependency Map

```
spec001 (BrokerConnection) ──────────────────────┐
spec002 (SMC engine, EntrySignal) ───────────────┤
spec003 (RiskCalculation, lot_calculator) ───────┤
spec004 (filters, trade_gate) ───────────────────┤
spec005 (ExecutionEngine, KillSwitch) ───────────┤
spec006 (ATRService) ────────────────────────────┤
spec007 (H4BiasService) ─────────────────────────┤
spec009 (StrategyOrchestrator skeleton,           │
         pipeline.py, bar_monitor.py,             │
         models.py, main.py skeleton) ────────────┤
                                                   ▼
                            spec008 Bot Orchestrator (enhancements)
                             │  poll_all_timeframe_events()
                             │  _on_h4_bar() / _on_d1_bar()
                             │  dry_run mode
                             │  validate_config()
                             │  CLI argparse
                             │  failed-order pause
                             │  daily reset
                             ▼
                    spec010 Monitoring Dashboard (next)
                    spec011 ML Signal Filter (next)
```

---

## Risk Register

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|-----------|
| `poll_all_timeframe_events()` MT5 probe calls slow the 10-second poll cycle | Low | Low | Only 3 extra 2-bar fetches (H4, D1 probes alongside H1); negligible overhead |
| H4/D1 events fire simultaneously with H1 on first run (`last_bar_times` all None) | High | Low | Events sorted D1→H4→H1; cold-start fires all three in dependency order — expected behaviour |
| Existing `test_orchestrator_mocked.py` tests break if `run()` signature changes | Medium | Medium | Keep `poll_for_new_bar()` unchanged; new `poll_all_timeframe_events()` is additive |
| `main.py` argparse `--dry-run` conflicts with existing env-var credential pattern | Low | Low | argparse only covers `--config` and `--dry-run`; credentials stay as env vars |
| Config validation breaks existing test configs that omit some keys | Medium | Medium | Validator only checks keys that are present; missing optional keys get code-level defaults |
