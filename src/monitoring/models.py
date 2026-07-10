"""Monitoring data contracts — pure dataclasses, no IO or logic.

The orchestrator builds and pushes these; monitoring services consume them.
All field names and types match data-model.md exactly.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Dict, List

__all__ = [
    "DashboardState",
    "PositionRow",
    "FilterLogEntry",
    "AlertEvent",
    "AlertEventType",
    "AlertError",
    "DailySummary",
]


@dataclass
class PositionRow:
    ticket: int
    direction: str       # "BUY" | "SELL"
    lot_size: float
    entry_price: float
    current_price: float
    pnl_usd: float
    open_since: datetime


@dataclass
class FilterLogEntry:
    timestamp: datetime
    decision: str        # "PASS" | "REJECT"
    reason: str          # e.g. "ML confidence 0.41 < 0.65"


@dataclass
class DashboardState:
    status: str                    # "RUNNING" | "HALTED" | "DISCONNECTED"
    started_at: datetime
    balance_usd: float
    equity_usd: float
    daily_pnl_usd: float
    daily_pnl_pct: float
    current_session: str           # "LONDON" | "NEW_YORK" | "OVERLAP" | "CLOSED"
    volatility_regime: str         # "LOW" | "NORMAL" | "HIGH" | "EXTREME"
    h4_bias: str                   # "BULLISH" | "BEARISH" | "RANGING"
    open_positions: List[PositionRow]
    last_signal: str               # "BOS BUY @ 2345.50" | "—" if none yet
    filter_log: List[FilterLogEntry]
    last_updated: datetime


class AlertEventType(Enum):
    TRADE_OPENED     = "trade_opened"
    SL_HIT           = "sl_hit"
    TP1_HIT          = "tp1_hit"
    TP2_HIT          = "tp2_hit"
    DRAWDOWN_BREACH  = "drawdown_breach"
    MT5_DISCONNECTED = "mt5_disconnected"
    DAILY_SUMMARY    = "daily_summary"


@dataclass
class AlertEvent:
    event_type: AlertEventType
    symbol: str          # always "XAUUSD"
    timestamp: datetime
    message_body: str    # pre-formatted plain text for WhatsApp
    retry_count: int = 0


@dataclass
class AlertError:
    timestamp: datetime
    event_type: str
    error_message: str
    retry_count: int
    message_body: str


@dataclass
class DailySummary:
    date: str                      # "YYYY-MM-DD"
    trades_taken: int
    wins: int
    losses: int
    win_rate_pct: float
    daily_pnl_usd: float
    peak_drawdown_pct: float
    sessions_active: List[str]     # ["LONDON", "NEW_YORK"]
    regime_breakdown: Dict[str, int]  # {"NORMAL": 14, "HIGH": 3}
    generated_at: datetime
