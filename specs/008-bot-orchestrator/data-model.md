# Data Model: Bot Orchestrator (spec008)

**Branch**: `008-bot-orchestrator` | **Date**: 2026-06-16

---

## Existing Entities (no changes)

The following entities from earlier specs are used unchanged:

| Entity | Module | Role in spec008 |
|--------|--------|----------------|
| `PipelineContext` | `src/orchestrator/models.py` | State container per H1 bar evaluation |
| `BarEvent` | `src/orchestrator/models.py` | Used in type hints; already has `timeframe` field |
| `OHLCVBar` | `src/analysis/models.py` | Bars passed to H4/D1 handlers |
| `Timeframe` | `src/analysis/models.py` | H1, H4, D1, M5 enum |
| `TradeAuditEntry` | `src/execution/models.py` | Return type of `execute_signal()` |

---

## New Entity: `TimeframeEvent`

**Location**: `src/orchestrator/bar_monitor.py`

```python
@dataclass(frozen=True)
class TimeframeEvent:
    timeframe:  Timeframe    # H1 | H4 | D1
    bar_time:   datetime     # UTC timestamp of the closed bar
```

**Purpose**: Returned by `poll_all_timeframe_events()` to signal which timeframes have new closed bars. Immutable (frozen dataclass) because it is created once per poll and consumed by the dispatcher.

**Sorting key**: `_TF_PRIORITY = {Timeframe.D1: 0, Timeframe.H4: 1, Timeframe.H1: 2}` — ensures D1 → H4 → H1 processing order.

---

## New State Fields on `StrategyOrchestrator`

These are runtime state fields added to the existing orchestrator class. They are not persisted — they reset when the bot restarts.

| Field | Type | Initial value | Semantics |
|-------|------|---------------|-----------|
| `_dry_run` | `bool` | `False` | When True, suppress `execute_signal()` calls |
| `_consecutive_failures` | `int` | `0` | Count of consecutive non-`ORDER_PLACED` outcomes; reset on success or D1 close |
**Note**: `_last_h4_bar_time` and `_last_d1_bar_time` are **not** added as instance fields. Per the tasks design, all per-TF timestamps are held in a local `last_bar_times: dict[Timeframe, Optional[datetime]]` variable inside `run()` and updated after each dispatched event. This approach was chosen over instance fields because the state resets on reconnection anyway, and the dict is cheaper than three separate attributes.

**Note**: `_last_bar_time` (H1) already exists in spec009; the new multi-TF poll replaces it entirely with the `last_bar_times` dict inside `run()`.

---

## State Transitions: `_consecutive_failures`

```
Initial: 0
  │
  ├── execute_signal() → ORDER_PLACED          → reset to 0
  ├── execute_signal() → any other result      → increment by 1
  ├── _on_d1_bar() fires (daily reset)         → reset to 0
  └── >= max_consecutive_failures              → entry paused (flag checked each H1 bar)
```

---

## Config Schema Additions

New keys under `orchestrator:` in `config.yaml`:

```yaml
orchestrator:
  max_reconnect_retries: 5           # existing
  reconnect_backoff_base_seconds: 1  # existing
  max_consecutive_failures: 3        # NEW — pause entries after N consecutive failures
  dry_run: false                     # NEW — can be overridden by --dry-run CLI flag
```

**Validation rules** (enforced by `config_validator.py`):
- `max_consecutive_failures` must be an integer ≥ 1 (if present)
- `dry_run` must be a boolean (if present)
