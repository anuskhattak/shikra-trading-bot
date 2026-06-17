# Contract: MultiTimeframe Bar Monitor

**Module**: `src/orchestrator/bar_monitor.py`  
**Function**: `poll_all_timeframe_events()`  
**Spec**: spec008

---

## Signature

```python
def poll_all_timeframe_events(
    last_bar_times: dict[Timeframe, Optional[datetime]],
    symbol: str = "XAUUSD",
    fetch_count: int = 150,
) -> tuple[list[TimeframeEvent], dict[Timeframe, list[OHLCVBar]]]:
```

---

## Inputs

| Parameter | Type | Description |
|-----------|------|-------------|
| `last_bar_times` | `dict[Timeframe, Optional[datetime]]` | Last known bar timestamp per TF; `None` = first call (always fires event) |
| `symbol` | `str` | MT5 symbol to query; default `"XAUUSD"` |
| `fetch_count` | `int` | Full bar history size to fetch when any new bar detected; default `150` |

---

## Outputs

| Return value | Type | Description |
|-------------|------|-------------|
| `events` | `list[TimeframeEvent]` | Empty if no new bars; sorted D1→H4→H1 if multiple fire |
| `bars_dict` | `dict[Timeframe, list[OHLCVBar]]` | Full bar history for all TFs; empty dict if no new bars |

---

## Invariants

1. `bars_dict` is populated with **one shared MT5 fetch** regardless of how many TFs fire events.
2. `bars_dict` is always empty `{}` when `events` is empty — caller should not access bars on a no-event return.
3. Events are always sorted by priority: D1 (0) → H4 (1) → H1 (2).
4. When `last_bar_times[tf]` is `None`, the TF always produces a `TimeframeEvent` (cold-start behaviour).
5. Raises `MT5ConnectionError` if any probe returns `None` from MT5.

---

## Error Behaviour

| Condition | Behaviour |
|-----------|-----------|
| MT5 returns `None` for any probe | Raises `MT5ConnectionError` (same as `poll_for_new_bar`) |
| MT5 returns `None` for full fetch | Raises `MT5ConnectionError` |
| `last_bar_times` is missing a key | Treated as `None` (first call) for that TF |

---

## Example

```python
last_times = {Timeframe.H1: None, Timeframe.H4: None, Timeframe.D1: None}

# Cold start — all three TFs fire
events, bars = poll_all_timeframe_events(last_times)
# events = [TimeframeEvent(D1, t_d1), TimeframeEvent(H4, t_h4), TimeframeEvent(H1, t_h1)]

# Update last_times from events
for e in events:
    last_times[e.timeframe] = e.bar_time

# Next poll — only H1 advanced
events, bars = poll_all_timeframe_events(last_times)
# events = [TimeframeEvent(H1, t_h1_new)]
```
