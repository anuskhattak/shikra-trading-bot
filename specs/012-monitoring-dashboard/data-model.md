# Data Model: spec012 Monitoring Dashboard & WhatsApp Alerts

**Date**: 2026-07-10

---

## DashboardState

In-memory snapshot. Updated by orchestrator hooks. Read by dashboard renderer.

```python
@dataclass
class DashboardState:
    # Bot meta
    status: str                          # "RUNNING" | "HALTED" | "DISCONNECTED"
    started_at: datetime

    # Account
    balance_usd: float
    equity_usd: float
    daily_pnl_usd: float
    daily_pnl_pct: float

    # Session & market
    current_session: str                 # "LONDON" | "NEW_YORK" | "OVERLAP" | "CLOSED"
    volatility_regime: str               # "LOW" | "NORMAL" | "HIGH" | "EXTREME"
    h4_bias: str                         # "BULLISH" | "BEARISH" | "RANGING"

    # Positions
    open_positions: list[PositionRow]

    # Last signal (displayed in header row)
    last_signal: str                         # e.g. "BOS BUY @ 2345.50" | "—" if none yet

    # Signal log (last 5)
    filter_log: list[FilterLogEntry]

    # Last update
    last_updated: datetime
```

---

## PositionRow

Row in the dashboard open-positions table.

```python
@dataclass
class PositionRow:
    ticket: int
    direction: str          # "BUY" | "SELL"
    lot_size: float
    entry_price: float
    current_price: float
    pnl_usd: float
    open_since: datetime
```

---

## FilterLogEntry

One row in the dashboard filter log (last 5 decisions shown).

```python
@dataclass
class FilterLogEntry:
    timestamp: datetime
    decision: str           # "PASS" | "REJECT"
    reason: str             # e.g., "ML confidence 0.41 < 0.65" | "signal score 5.2 < 6.0"
```

---

## AlertEvent

Represents one outbound WhatsApp message. Created by orchestrator hooks, consumed by `WhatsAppNotifier`.

```python
@dataclass
class AlertEvent:
    event_type: AlertEventType   # enum (see below)
    symbol: str                  # always "XAUUSD"
    timestamp: datetime
    message_body: str            # pre-formatted plain text for WhatsApp
    retry_count: int = 0
```

```python
class AlertEventType(Enum):
    TRADE_OPENED    = "trade_opened"
    SL_HIT          = "sl_hit"
    TP1_HIT         = "tp1_hit"
    TP2_HIT         = "tp2_hit"
    DRAWDOWN_BREACH = "drawdown_breach"
    MT5_DISCONNECTED = "mt5_disconnected"
    DAILY_SUMMARY   = "daily_summary"
```

---

## AlertError

Written to `logs/alert_errors.json` on delivery failure.

```python
@dataclass
class AlertError:
    timestamp: datetime
    event_type: str
    error_message: str
    retry_count: int
    message_body: str
```

---

## DailySummary

Generated once per D1 bar close. Written to `logs/daily_summary_YYYY-MM-DD.json`.

```python
@dataclass
class DailySummary:
    date: str                           # "YYYY-MM-DD"
    trades_taken: int
    wins: int
    losses: int
    win_rate_pct: float
    daily_pnl_usd: float
    peak_drawdown_pct: float
    sessions_active: list[str]          # ["LONDON", "NEW_YORK"]
    regime_breakdown: dict[str, int]    # {"NORMAL": 14, "HIGH": 3}
    generated_at: datetime
```

---

## State Transitions — DashboardState.status

```
RUNNING  ──(drawdown limit hit)──▶  HALTED
RUNNING  ──(MT5 disconnect)──────▶  DISCONNECTED
HALTED   ──(day reset 00:00)────▶  RUNNING
DISCONNECTED ──(reconnect ok)───▶  RUNNING
DISCONNECTED ──(retries exhausted)▶  SystemExit (bot stops)
```

---

## Log File Schemas

### `logs/daily_summary_YYYY-MM-DD.json`

```json
{
  "date": "2026-07-10",
  "trades_taken": 3,
  "wins": 2,
  "losses": 1,
  "win_rate_pct": 66.7,
  "daily_pnl_usd": 142.50,
  "peak_drawdown_pct": 1.8,
  "sessions_active": ["LONDON", "OVERLAP"],
  "regime_breakdown": {"NORMAL": 16, "HIGH": 4},
  "generated_at": "2026-07-10T00:01:05Z"
}
```

### `logs/alert_errors.json` (append-only list)

```json
[
  {
    "timestamp": "2026-07-10T14:32:11Z",
    "event_type": "sl_hit",
    "error_message": "HTTPError 429 — Twilio rate limit",
    "retry_count": 1,
    "message_body": "SL HIT — SELL XAUUSD — Loss: -$45.20"
  }
]
```
