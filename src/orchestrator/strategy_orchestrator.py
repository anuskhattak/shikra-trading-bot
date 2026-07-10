"""Strategy Orchestrator — live trading loop tying all 6 modules together (spec009 US1).

Coordinates: BrokerConnection → ATRService → SMC engine → filters → risk → ExecutionEngine.
Bar close detection via 10-second polling. MT5ConnectionError triggers exponential backoff
reconnection up to config['orchestrator']['max_reconnect_retries'] attempts.
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import MetaTrader5 as mt5
from loguru import logger

from src.analysis.atr_service import ATRService
from src.analysis.h4_bias import H4BiasService
from src.analysis.h4_bias_ensemble import H4BiasEnsemble
from src.analysis.models import OHLCVBar, Timeframe
from src.ml.lstm_h4_bias import LSTMBiasPredictor
from src.broker.connection import BrokerConnection
from src.broker.order_manager import OrderManager
from src.execution.execution_engine import ExecutionEngine
from src.execution.kill_switch import is_kill_switch_active
from src.execution.models import ExecutionSignal
from src.filters.models import FilterResult
from src.filters.news_filter import load_news_calendar
from src.orchestrator.bar_monitor import (
    MT5ConnectionError,
    TimeframeEvent,
    poll_all_timeframe_events,
)
from src.orchestrator.models import PipelineContext
from src.orchestrator.pipeline import run_pipeline
from src.filters.session_filter import get_current_session
from src.filters.volatility_filter import classify_regime
from src.monitoring.models import AlertEvent, AlertEventType, DashboardState, FilterLogEntry, PositionRow

SYMBOL = "XAUUSD"
POLL_INTERVAL_SECONDS = 10
WARMUP_BARS = 150


class StrategyOrchestrator:
    """Main controller for live XAUUSD trading on MetaTrader 5."""

    def __init__(
        self,
        broker: BrokerConnection,
        order_manager: OrderManager,
        atr_service: ATRService,
        execution_engine: ExecutionEngine,
        config: dict,
        kill_switch_path: Optional[Path] = None,
        dry_run: bool = False,
        dashboard=None,
        notifier=None,
        daily_summary=None,
    ) -> None:
        """Wire up all service dependencies. Monitoring params default to None (disabled)."""
        self._broker = broker
        self._order_manager = order_manager
        self._atr_service = atr_service
        self._execution_engine = execution_engine
        self._config = config
        self._kill_switch_path = kill_switch_path
        self._dry_run = dry_run

        # Monitoring services — injected from main.py; None means feature disabled
        self._dashboard = dashboard
        self._notifier = notifier
        self._daily_summary = daily_summary

        self._h4_bias_service = self._build_bias_service(config)
        self._last_bar_time: Optional[datetime] = None
        self._session_trades: int = 0
        self._session_start: Optional[datetime] = None
        self._consecutive_failures: int = 0
        self._day_start_equity: float = config.get("backtest", {}).get("initial_balance", 10000.0)
        self._current_equity: float = self._day_start_equity
        # Reset to False each D1 bar — prevents duplicate DRAWDOWN_BREACH alerts within one day
        self._drawdown_alerted: bool = False
        # Cached for h4 bar dashboard updates (refreshed every _on_new_bar and _on_h4_bar)
        self._last_h4_bias: str = "RANGING"
        self._last_regime_str: str = "NORMAL"
        # Persists last fired signal across quiet bars — "—" until first signal
        self._last_signal_str: str = "—"

        # Load news calendar once on startup (may be empty if file absent)
        calendar_path = config.get("filters", {}).get("news", {}).get("calendar_path", "")
        self._news_events = load_news_calendar(calendar_path) if calendar_path else []

    # ── Private helpers ──────────────────────────────────────────────────────

    @staticmethod
    def _build_bias_service(config: dict) -> H4BiasService | LSTMBiasPredictor | H4BiasEnsemble:
        """Factory: select bias engine based on config (FR-010, spec011 T018/T022).

        lstm_enabled=false → H4BiasService (unchanged baseline).
        lstm_enabled=true, mode=replace → LSTMBiasPredictor; falls back to H4BiasService if None.
        lstm_enabled=true, mode=augment → H4BiasEnsemble; falls back to H4BiasService if predictor None.
        """
        cfg = config.get("analysis", {}).get("h4_bias", {})
        if not cfg.get("lstm_enabled", False):
            return H4BiasService(config)

        mode = cfg.get("lstm_mode", "augment")
        if mode == "replace":
            predictor = LSTMBiasPredictor.from_config(config)
            if predictor is not None:
                logger.info("StrategyOrchestrator: Stage 0 using LSTMBiasPredictor (mode=replace)")
                return predictor
            logger.warning(
                "StrategyOrchestrator: LSTMBiasPredictor unavailable — falling back to H4BiasService"
            )
        elif mode == "augment":
            predictor = LSTMBiasPredictor.from_config(config)
            if predictor is not None:
                ensemble = H4BiasEnsemble(rule_engine=H4BiasService(config), lstm_predictor=predictor)
                logger.info("StrategyOrchestrator: Stage 0 using H4BiasEnsemble (mode=augment)")
                return ensemble
            logger.warning(
                "StrategyOrchestrator: LSTMBiasPredictor unavailable (augment) — falling back to H4BiasService"
            )

        return H4BiasService(config)

    # ── Public API ──────────────────────────────────────────────────────────

    def run(self) -> None:
        """Main polling loop. Blocks until KeyboardInterrupt or fatal reconnect failure."""
        self._startup()
        self._session_start = datetime.now(timezone.utc)

        last_bar_times: dict[Timeframe, Optional[datetime]] = {tf: None for tf in Timeframe}

        while True:
            try:
                time.sleep(POLL_INTERVAL_SECONDS)
                events, bars_dict = poll_all_timeframe_events(
                    last_bar_times, symbol=SYMBOL, fetch_count=WARMUP_BARS
                )
                for event in events:
                    if event.timeframe == Timeframe.D1:
                        self._on_d1_bar(event.bar_time)
                    elif event.timeframe == Timeframe.H4:
                        self._on_h4_bar(bars_dict, event.bar_time)
                    elif event.timeframe == Timeframe.H1:
                        self._on_new_bar(bars_dict, event.bar_time)
                    last_bar_times[event.timeframe] = event.bar_time

            except KeyboardInterrupt:
                logger.info("KeyboardInterrupt received — shutting down")
                break

            except MT5ConnectionError as exc:
                logger.warning(f"MT5 disconnected: {exc}")
                self._reconnect()   # raises SystemExit if all retries exhausted

            except Exception as exc:
                logger.error(
                    f"Unhandled exception in main loop — continuing loop: {exc}",
                    exc_info=True,
                )

        self._shutdown()

    # ── Internal lifecycle ───────────────────────────────────────────────────

    def _startup(self) -> None:
        """Connect to MT5, warm up ATR cache for all 4 timeframes, log startup banner."""
        Path("logs").mkdir(parents=True, exist_ok=True)
        self._broker.connect()

        for tf in Timeframe:
            rates = mt5.copy_rates_from_pos(SYMBOL, tf.value, 0, WARMUP_BARS)
            if rates is None:
                raise MT5ConnectionError(f"Warmup failed for {tf.name} — MT5 returned None")
            bars = [OHLCVBar(
                open=float(r["open"]), high=float(r["high"]), low=float(r["low"]),
                close=float(r["close"]), volume=float(r["tick_volume"]),
                timestamp=datetime.fromtimestamp(int(r["time"]), tz=timezone.utc),
            ) for r in rates]
            self._atr_service.refresh(tf, bars)

        account = mt5.account_info()
        if account is not None:
            self._day_start_equity = float(account.equity)
            self._current_equity = self._day_start_equity

        name    = self._config.get("project", {}).get("name", "Shikra")
        version = self._config.get("project", {}).get("version", "0.1.0")
        asset   = self._config.get("project", {}).get("asset", SYMBOL)
        mode    = "DRY-RUN" if self._dry_run else "LIVE"

        logger.info(f"{'─' * 52}")
        logger.info(f"  {name} v{version} | {asset} | mode={mode}")
        if account is not None:
            logger.info(f"  Account : {account.login} @ {account.server}")
            logger.info(f"  Balance : {account.balance:.2f} | Equity : {account.equity:.2f}")
        else:
            logger.warning("  Account info unavailable — MT5 not connected")
        logger.info(f"{'─' * 52}")
        if self._dashboard is not None:
            self._dashboard.start()

    def _on_new_bar(
        self,
        bars_dict: dict,
        new_bar_time: datetime,
    ) -> None:
        """Process one H1 bar close: run pipeline → execute if ALLOWED → manage positions."""
        signal_id = str(uuid.uuid4())

        # Update equity snapshot for this bar
        account = mt5.account_info()
        if account is not None:
            self._current_equity = float(account.equity)

        tick = mt5.symbol_info_tick(SYMBOL)
        spread_usd = (tick.ask - tick.bid) if tick is not None else 0.30

        ctx = PipelineContext(
            signal_id=signal_id,
            timeframe=Timeframe.H1,
            bars=bars_dict,
            now_utc=new_bar_time,   # bar close timestamp — not wall clock (FR-002, determinism)
            spread_usd=spread_usd,
            news_events=self._news_events,
            mode="live",
            balance=self._day_start_equity,
            current_equity=self._current_equity,
        )

        ctx = run_pipeline(ctx, self._atr_service, self._config, self._h4_bias_service)
        self._last_bar_time = new_bar_time

        logger.info(
            f"[{signal_id[:8]}] bar={new_bar_time.isoformat()} "
            f"signal={ctx.entry_signal.direction.value if ctx.entry_signal else 'NONE'} "
            f"filter={ctx.filter_result.final_result.value if ctx.filter_result else 'N/A'}"
        )

        # Always manage open positions — dry-run and kill switch must never block this
        current_price = mt5.symbol_info_tick(SYMBOL).last
        close_events = self._execution_engine.manage_open_positions(current_price)

        # T015: send SL/TP alerts for close events
        if self._notifier is not None and close_events:
            from src.execution.models import AuditAction as _AA
            for ce in close_events:
                if ce.action_type == _AA.PARTIAL_CLOSE:
                    alert_type = AlertEventType.TP1_HIT
                    dir_str = ce.direction or "XAUUSD"
                    body = (
                        f"TP1 HIT - {dir_str} XAUUSD\n"
                        f"Exit: {ce.exit_price:.2f} (50% closed)\n"
                        f"{new_bar_time.strftime('%Y-%m-%d %H:%M:%S')} UTC"
                    )
                elif ce.action_type == _AA.FULL_CLOSE:
                    alert_type = AlertEventType.TP2_HIT
                    dir_str = ce.direction or "XAUUSD"
                    body = (
                        f"TP2 HIT - {dir_str} XAUUSD\n"
                        f"Exit: {ce.exit_price:.2f} (full close)\n"
                        f"{new_bar_time.strftime('%Y-%m-%d %H:%M:%S')} UTC"
                    )
                elif ce.action_type == _AA.POSITION_EXTERNALLY_CLOSED:
                    alert_type = AlertEventType.SL_HIT
                    dir_str = ce.direction or "XAUUSD"
                    body = (
                        f"SL HIT - {dir_str} XAUUSD\n"
                        f"Position closed externally (SL hit or manual)\n"
                        f"{new_bar_time.strftime('%Y-%m-%d %H:%M:%S')} UTC"
                    )
                else:
                    continue
                self._notifier.send(AlertEvent(
                    event_type=alert_type,
                    symbol=SYMBOL,
                    timestamp=new_bar_time,
                    message_body=body,
                ))

        # T010: log filter decision to dashboard (immediately before order-entry block)
        if self._dashboard is not None and ctx.filter_result is not None:
            last_dec = ctx.filter_result.decisions[-1] if ctx.filter_result.decisions else None
            self._dashboard.log_filter(FilterLogEntry(
                timestamp=datetime.now(timezone.utc),
                decision="PASS" if ctx.filter_result.final_result.value == "ALLOWED" else "REJECT",
                reason=last_dec.reason if last_dec else "",
            ))

        # T009: push full state snapshot to dashboard
        if self._dashboard is not None:
            self._dashboard.update(self._build_dashboard_state(ctx, current_price, account))

        # Order entry — suppressed entirely in dry-run mode
        if self._dry_run:
            logger.info(f"[{signal_id[:8]}] DRY-RUN — order suppressed")
            return

        kill_active = (
            self._kill_switch_path is not None
            and is_kill_switch_active(self._kill_switch_path)
        )

        max_fails = self._config.get("orchestrator", {}).get("max_consecutive_failures", 3)

        if self._consecutive_failures >= max_fails:
            logger.info(
                f"[{signal_id[:8]}] new entries paused — "
                f"{self._consecutive_failures}/{max_fails} consecutive non-ORDER_PLACED outcomes"
            )
        elif not kill_active and (
            ctx.filter_result is not None
            and ctx.filter_result.final_result == FilterResult.ALLOWED
            and ctx.risk_calc is not None
        ):
            exec_signal = ExecutionSignal(
                entry_signal=ctx.entry_signal,
                risk_calc=ctx.risk_calc,
                signal_id=signal_id,
                received_at=datetime.now(timezone.utc),
            )
            # run_preflight() inside execute_signal enforces drawdown/limits (spec005)
            result = self._execution_engine.execute_signal(
                exec_signal,
                self._day_start_equity,
                self._current_equity,
            )
            if result.action_type.value == "ORDER_PLACED":
                self._session_trades += 1
                self._consecutive_failures = 0
                # T014: notify operator of trade open
                if self._notifier is not None:
                    dir_str = result.direction or "?"
                    body = (
                        f"TRADE OPENED - {dir_str} XAUUSD\n"
                        f"Entry: {result.actual_fill_price:.2f} | Lots: {result.lot_size:.2f}\n"
                        f"SL: {result.sl_price:.2f} | TP1: {result.tp1_price:.2f} | TP2: {result.tp2_price:.2f}\n"
                        f"{new_bar_time.strftime('%Y-%m-%d %H:%M:%S')} UTC"
                    )
                    self._notifier.send(AlertEvent(
                        event_type=AlertEventType.TRADE_OPENED,
                        symbol=SYMBOL,
                        timestamp=new_bar_time,
                        message_body=body,
                    ))
            else:
                self._consecutive_failures += 1
                if self._consecutive_failures >= max_fails:
                    logger.warning(
                        f"[{signal_id[:8]}] {self._consecutive_failures} consecutive "
                        f"non-ORDER_PLACED outcomes — pausing new entries"
                    )
                # T016: send DRAWDOWN_BREACH alert once per day
                if (
                    self._notifier is not None
                    and not self._drawdown_alerted
                    and "drawdown" in (result.rejection_reason or "").lower()
                ):
                    dd_pct = (
                        (self._day_start_equity - self._current_equity)
                        / self._day_start_equity * 100
                        if self._day_start_equity else 0.0
                    )
                    self._notifier.send(AlertEvent(
                        event_type=AlertEventType.DRAWDOWN_BREACH,
                        symbol=SYMBOL,
                        timestamp=new_bar_time,
                        message_body=(
                            f"DRAWDOWN LIMIT HIT\n"
                            f"Daily DD: {dd_pct:.1f}% - trading halted\n"
                            f"{new_bar_time.strftime('%Y-%m-%d %H:%M:%S')} UTC"
                        ),
                    ))
                    self._drawdown_alerted = True
        elif kill_active:
            logger.warning(f"[{signal_id[:8]}] Kill switch active — entry skipped")

    def _on_h4_bar(self, bars_dict: dict, bar_time: datetime) -> None:
        """Refresh H4 bias and ATR cache on every H4 bar close."""
        h4_bars = bars_dict.get(Timeframe.H4, [])
        bias_result = self._h4_bias_service.refresh(h4_bars)
        self._last_h4_bias = bias_result.bias.value
        self._atr_service.refresh(Timeframe.H4, h4_bars)
        logger.debug(f"H4 bar close {bar_time.isoformat()} — bias={self._last_h4_bias} ATR refreshed")

        if self._dashboard is not None:
            account = mt5.account_info()
            if account is not None:
                self._current_equity = float(account.equity)
            tick = mt5.symbol_info_tick(SYMBOL)
            current_price = tick.last if tick is not None else 0.0
            state = self._build_h4_dashboard_state(bar_time, current_price, account)
            self._dashboard.update(state)

    def _positions_to_rows(self, current_price: float) -> list[PositionRow]:
        """Convert execution engine's open positions to PositionRow list for the dashboard."""
        rows: list[PositionRow] = []
        for pos in self._execution_engine.open_positions.values():
            dir_str = "BUY" if pos.direction.value == "LONG" else "SELL"
            pnl = (
                (current_price - pos.entry_price) * pos.lot_size * 100
                if pos.direction.value == "LONG"
                else (pos.entry_price - current_price) * pos.lot_size * 100
            )
            rows.append(PositionRow(
                ticket=pos.ticket_id,
                direction=dir_str,
                lot_size=pos.lot_size,
                entry_price=pos.entry_price,
                current_price=current_price,
                pnl_usd=round(pnl, 2),
                open_since=pos.opened_at,
            ))
        return rows

    def _build_dashboard_state(
        self,
        ctx: PipelineContext,
        current_price: float,
        account: object,
    ) -> DashboardState:
        """Build a full DashboardState from pipeline context and live account data."""
        # Session
        try:
            session_label = get_current_session(ctx.now_utc, self._config)
            session_str = session_label.value.replace("_NY_OVERLAP", "_OVERLAP")
        except Exception:
            session_str = "UNKNOWN"

        # Volatility regime from H1 ATR readings in ctx
        try:
            h1_atr = ctx.atr_readings.get(Timeframe.H1)
            if h1_atr and h1_atr.current_atr and h1_atr.reference_atr:
                regime_str = classify_regime(
                    h1_atr.current_atr, h1_atr.reference_atr, self._config
                ).regime.value
            else:
                regime_str = self._last_regime_str
        except Exception:
            regime_str = self._last_regime_str
        self._last_regime_str = regime_str

        # H4 bias — map NEUTRAL→RANGING (NEUTRAL not in data-model expected set)
        if ctx.entry_signal is not None and ctx.entry_signal.direction.value != "NONE":
            raw_bias = ctx.entry_signal.h4_bias.value
            self._last_h4_bias = raw_bias if raw_bias != "NEUTRAL" else "RANGING"
        h4_bias_str = self._last_h4_bias

        # Last signal — persist across quiet bars; only update when a signal fires
        if ctx.entry_signal is not None and ctx.entry_signal.direction.value != "NONE":
            sig = ctx.entry_signal
            label = "BOS" if "BOS" in sig.signal_type.value else "CHoCH"
            dir_label = "BUY" if sig.direction.value == "LONG" else "SELL"
            self._last_signal_str = f"{label} {dir_label} @ {sig.entry_zone_top:.2f}"

        positions = self._positions_to_rows(current_price)

        # Account fields — fall back to stored equity if account is None
        balance = float(account.balance) if account is not None else self._day_start_equity  # type: ignore[union-attr]
        equity = self._current_equity
        daily_pnl = equity - self._day_start_equity
        daily_pnl_pct = (daily_pnl / self._day_start_equity * 100) if self._day_start_equity else 0.0

        return DashboardState(
            status="RUNNING",
            started_at=self._session_start or datetime.now(timezone.utc),
            balance_usd=balance,
            equity_usd=equity,
            daily_pnl_usd=round(daily_pnl, 2),
            daily_pnl_pct=round(daily_pnl_pct, 2),
            current_session=session_str,
            volatility_regime=regime_str,
            h4_bias=h4_bias_str,
            open_positions=positions,
            last_signal=self._last_signal_str,
            filter_log=[],    # managed internally by DashboardPanel.log_filter()
            last_updated=datetime.now(timezone.utc),
        )

    def _build_h4_dashboard_state(
        self,
        bar_time: datetime,
        current_price: float,
        account: object,
    ) -> DashboardState:
        """Lightweight DashboardState for H4 bar updates — uses cached regime/session."""
        try:
            session_label = get_current_session(bar_time, self._config)
            session_str = session_label.value.replace("_NY_OVERLAP", "_OVERLAP")
        except Exception:
            session_str = "UNKNOWN"

        balance = float(account.balance) if account is not None else self._day_start_equity  # type: ignore[union-attr]
        equity = self._current_equity
        daily_pnl = equity - self._day_start_equity
        daily_pnl_pct = (daily_pnl / self._day_start_equity * 100) if self._day_start_equity else 0.0

        return DashboardState(
            status="RUNNING",
            started_at=self._session_start or datetime.now(timezone.utc),
            balance_usd=balance,
            equity_usd=equity,
            daily_pnl_usd=round(daily_pnl, 2),
            daily_pnl_pct=round(daily_pnl_pct, 2),
            current_session=session_str,
            volatility_regime=self._last_regime_str,
            h4_bias=self._last_h4_bias,
            open_positions=self._positions_to_rows(current_price),
            last_signal=self._last_signal_str,
            filter_log=[],
            last_updated=datetime.now(timezone.utc),
        )

    def _on_d1_bar(self, bar_time: datetime) -> None:
        """Reset daily counters and update equity snapshot on D1 bar close."""
        account = mt5.account_info()
        if account is not None:
            self._day_start_equity = float(account.equity)
            self._current_equity = self._day_start_equity
        self._session_trades = 0
        self._consecutive_failures = 0
        self._drawdown_alerted = False  # reset so breach can alert again tomorrow
        logger.info(
            f"D1 bar close {bar_time.date()} — equity={self._current_equity:.2f} "
            f"daily counters reset"
        )
        if self._daily_summary is not None:
            self._daily_summary.on_day_close(bar_time.date().isoformat())

    def _reconnect(self) -> None:
        """Attempt broker reconnection with exponential backoff. Raises SystemExit on exhaustion."""
        orch_cfg = self._config.get("orchestrator", {})
        max_retries = int(orch_cfg.get("max_reconnect_retries", 5))
        base_seconds = float(orch_cfg.get("reconnect_backoff_base_seconds", 1))

        for attempt in range(max_retries):
            wait = base_seconds * (2 ** attempt)
            logger.warning(f"Reconnecting in {wait:.0f}s (attempt {attempt + 1}/{max_retries})")
            time.sleep(wait)
            try:
                if self._broker.connect():
                    logger.info("Reconnected to MT5 successfully — resuming")
                    return
            except Exception as exc:
                logger.error(f"Reconnect attempt {attempt + 1} failed: {exc}")

        logger.critical("Max reconnect retries exhausted — halting bot")
        # T017: alert operator before exit; flush in-flight messages
        if self._notifier is not None:
            self._notifier.send(AlertEvent(
                event_type=AlertEventType.MT5_DISCONNECTED,
                symbol=SYMBOL,
                timestamp=datetime.now(timezone.utc),
                message_body=(
                    "MT5 DISCONNECTED\n"
                    "All retries exhausted - manual intervention required\n"
                    f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC"
                ),
            ))
            self._notifier.shutdown()
        raise SystemExit(1)

    def _shutdown(self) -> None:
        """Disconnect from MT5 and log session summary."""
        if self._dashboard is not None:
            self._dashboard.stop()
        self._broker.disconnect()
        duration = (
            (datetime.now(timezone.utc) - self._session_start).total_seconds() / 60
            if self._session_start else 0
        )
        logger.info(
            f"Session ended — trades={self._session_trades} "
            f"duration={duration:.1f}min"
        )
        if self._notifier is not None:
            self._notifier.shutdown()
