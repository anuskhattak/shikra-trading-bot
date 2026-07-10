"""DashboardPanel — rich.Live console dashboard for Shikra bot monitoring (spec012 US1).

Renders account state, open positions, and filter decisions in a live terminal panel.
Does NOT make any MT5 API calls (FR-007). All data pushed by orchestrator via update()/log_filter().
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Optional

from loguru import logger

from src.monitoring.models import DashboardState, FilterLogEntry

try:
    from rich.console import Console
    from rich.live import Live
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
    _RICH_AVAILABLE = True
except ImportError:
    _RICH_AVAILABLE = False
    logger.warning("rich not installed — dashboard disabled. Run: pip install rich>=13.7.0")

_MAX_FILTER_LOG = 5
_STATUS_COLOURS: dict[str, str] = {
    "RUNNING":      "green",
    "HALTED":       "bold red",
    "DISCONNECTED": "bold yellow",
}


class DashboardPanel:
    """Live terminal dashboard. All public methods are no-ops when disabled or rich absent."""

    def __init__(self, config: dict) -> None:
        """Read monitoring.dashboard_enabled from config. Does not start rendering until start()."""
        self._enabled: bool = (
            config.get("monitoring", {}).get("dashboard_enabled", True)
            and _RICH_AVAILABLE
        )
        self._state: Optional[DashboardState] = None
        self._filter_log: list[FilterLogEntry] = []
        self._lock = threading.Lock()
        self._live: Optional[object] = None       # rich.Live — typed as object to avoid NameError
        self._console: Optional[object] = Console() if _RICH_AVAILABLE else None

    def start(self) -> None:
        """Enter rich.Live context. Call once at bot startup after MT5 connect. No-op if disabled."""
        if not self._enabled:
            return
        try:
            self._live = Live(
                self._render(),
                console=self._console,
                refresh_per_second=0.2,   # 5-second refresh matches H1 bar poll interval
                screen=False,
            )
            self._live.start(refresh=True)
            logger.info("DashboardPanel started")
        except Exception as exc:
            logger.warning(f"DashboardPanel.start() failed — running without dashboard: {exc}")
            self._live = None
            self._enabled = False

    def stop(self) -> None:
        """Exit rich.Live context. Safe to call even if start() was never called."""
        if self._live is not None:
            try:
                self._live.stop()
            except Exception as exc:
                logger.debug(f"DashboardPanel.stop() error (non-fatal): {exc}")
            finally:
                self._live = None

    def update(self, state: DashboardState) -> None:
        """Replace snapshot and trigger panel refresh. Thread-safe. Never raises."""
        if not self._enabled:
            return
        with self._lock:
            self._state = state
        if self._live is not None:
            try:
                self._live.update(self._render())
            except Exception as exc:
                logger.debug(f"DashboardPanel.update() error (non-fatal): {exc}")

    def log_filter(self, entry: FilterLogEntry) -> None:
        """Append one filter decision to the rolling log (max 5). Thread-safe."""
        if not self._enabled:
            return
        with self._lock:
            self._filter_log.append(entry)
            if len(self._filter_log) > _MAX_FILTER_LOG:
                self._filter_log = self._filter_log[-_MAX_FILTER_LOG:]

    # ── Private rendering ────────────────────────────────────────────────────

    def _render(self) -> object:
        """Build renderable. Falls back to single-line text when terminal is < 80 chars."""
        try:
            width = self._console.width if self._console is not None else 80  # type: ignore[union-attr]
            if width < 80:
                return self._render_degraded()
            return self._render_full()
        except Exception:
            return Text("[Shikra] dashboard render error")  # type: ignore[return-value]

    def _render_degraded(self) -> object:
        """Single-line fallback for narrow terminals (< 80 chars). Matches FR-006."""
        with self._lock:
            state = self._state
        if state is None:
            return Text("[Shikra] starting up...")  # type: ignore[return-value]
        sign = "+" if state.daily_pnl_usd >= 0 else ""
        return Text(  # type: ignore[return-value]
            f"[{state.last_updated.strftime('%H:%M:%S')}] "
            f"{state.status} | "
            f"Bal ${state.balance_usd:,.0f} | "
            f"PnL {sign}${state.daily_pnl_usd:.2f} | "
            f"Pos: {len(state.open_positions)} | "
            f"{state.current_session} {state.volatility_regime}"
        )

    def _render_full(self) -> object:
        """Full three-section panel: header + open positions table + filter log."""
        with self._lock:
            state = self._state
            filter_log = list(self._filter_log)

        if state is None:
            return Panel(Text("Starting up — waiting for first bar..."), title="Shikra XAUUSD Bot")  # type: ignore[return-value]

        # ── Header ───────────────────────────────────────────────────────────
        header = Table.grid(expand=True, padding=(0, 1))
        header.add_column(ratio=1)
        header.add_column(ratio=1)
        header.add_column(ratio=1)

        status_style = _STATUS_COLOURS.get(state.status, "white")
        sign = "+" if state.daily_pnl_usd >= 0 else ""
        pnl_style = "green" if state.daily_pnl_usd >= 0 else "red"

        header.add_row(
            f"Status: [{status_style}]{state.status}[/{status_style}]",
            f"Session: {state.current_session}",
            f"Last Signal: {state.last_signal}",
        )
        header.add_row(
            f"Balance: ${state.balance_usd:,.2f}",
            f"Equity:  ${state.equity_usd:,.2f}",
            "",
        )
        header.add_row(
            f"[{pnl_style}]Daily PnL: {sign}${state.daily_pnl_usd:.2f} ({sign}{state.daily_pnl_pct:.1f}%)[/{pnl_style}]",
            f"Regime: {state.volatility_regime}",
            f"H4 Bias: {state.h4_bias}",
        )

        # ── Open positions table ─────────────────────────────────────────────
        pos_table = Table(
            "Ticket", "Dir", "Lots", "Entry", "Now", "PnL",
            title=f"Open Positions ({len(state.open_positions)})",
            show_header=True,
            header_style="bold",
            expand=True,
            show_edge=False,
        )
        for pos in state.open_positions:
            pnl_style_col = "green" if pos.pnl_usd >= 0 else "red"
            pnl_sign = "+" if pos.pnl_usd >= 0 else ""
            pos_table.add_row(
                str(pos.ticket),
                pos.direction,
                f"{pos.lot_size:.2f}",
                f"{pos.entry_price:.2f}",
                f"{pos.current_price:.2f}",
                f"[{pnl_style_col}]{pnl_sign}${pos.pnl_usd:.2f}[/{pnl_style_col}]",
            )

        # ── Filter log table ─────────────────────────────────────────────────
        filter_table = Table(
            "Time", "Decision", "Reason",
            title="Last 5 Filter Decisions",
            show_header=True,
            header_style="bold",
            expand=True,
            show_edge=False,
        )
        for entry in reversed(filter_log):   # newest first
            dec_style = "green" if entry.decision == "PASS" else "red"
            filter_table.add_row(
                entry.timestamp.strftime("%H:%M:%S"),
                f"[{dec_style}]{entry.decision}[/{dec_style}]",
                entry.reason,
            )

        # ── Compose into single panel ────────────────────────────────────────
        grid = Table.grid(expand=True)
        grid.add_column()
        grid.add_row(header)
        grid.add_row(pos_table)
        grid.add_row(filter_table)

        upd = state.last_updated.strftime("%H:%M:%S UTC")
        return Panel(grid, title="[bold]Shikra XAUUSD Bot[/bold]", subtitle=f"Updated {upd}")  # type: ignore[return-value]
