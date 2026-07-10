# Contract: DashboardPanel

**Module**: `src/monitoring/dashboard.py`
**Spec**: spec012 FR-001 – FR-008

---

## Class: DashboardPanel

```python
class DashboardPanel:
    def __init__(self, config: dict) -> None:
        """
        Reads monitoring.dashboard_enabled from config.
        If disabled, all methods are no-ops.
        Does NOT start rendering until start() is called.
        """

    def start(self) -> None:
        """
        Enter rich.Live context. Call once at bot startup (after MT5 connect).
        No-op if dashboard_enabled=false.
        """

    def stop(self) -> None:
        """
        Exit rich.Live context. Call on bot shutdown.
        Safe to call even if start() was never called.
        """

    def update(self, state: DashboardState) -> None:
        """
        Replace the internal DashboardState snapshot and trigger a panel refresh.
        Non-blocking — refresh is async via rich.Live's refresh thread.
        Thread-safe: may be called from orchestrator's polling thread.

        Args:
            state: Latest DashboardState snapshot from the orchestrator.
        """

    def log_filter(self, entry: FilterLogEntry) -> None:
        """
        Append one filter decision to the rolling log (max 5 shown).
        Thread-safe.
        """
```

---

## Panel Layout

```
┌─── Shikra XAUUSD Bot ──────────────────────────────────────────────┐
│ Status: RUNNING          Session: LONDON OVERLAP                    │
│ Balance: $10,245.00      Equity:  $10,312.50                        │
│ Daily PnL: +$142.50 (+1.4%)    Regime: NORMAL    H4 Bias: BULLISH  │
├──── Open Positions (2) ─────────────────────────────────────────────┤
│ #102341  BUY  0.02 lots  Entry: 2345.50  Now: 2349.20  PnL: +$7.40 │
│ #102367  BUY  0.01 lots  Entry: 2351.00  Now: 2349.20  PnL: -$1.80 │
├──── Last 5 Filter Decisions ────────────────────────────────────────┤
│ 14:32:10  PASS    Score 8.5 ≥ 6.0, session OVERLAP, spread ok      │
│ 13:15:04  REJECT  ML confidence 0.41 < 0.65                        │
│ 12:00:11  REJECT  RANGING H4 bias — no directional trade           │
└─────────────────────────────────────────────────────────────────────┘
```

Status color rules:
- `RUNNING` → green
- `HALTED` → bold red
- `DISCONNECTED` → bold yellow

---

## Degraded Mode (narrow terminal < 80 chars)

Falls back to a single printed status line every refresh cycle:
```
[14:32:15] RUNNING | Bal $10,245 | PnL +$142.50 | Pos: 2 | OVERLAP NORMAL
```
