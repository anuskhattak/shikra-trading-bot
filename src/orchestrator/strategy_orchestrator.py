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
    ) -> None:
        """Wire up all 5 service dependencies and optional kill-switch path."""
        self._broker = broker
        self._order_manager = order_manager
        self._atr_service = atr_service
        self._execution_engine = execution_engine
        self._config = config
        self._kill_switch_path = kill_switch_path
        self._dry_run = dry_run

        self._h4_bias_service = self._build_bias_service(config)
        self._last_bar_time: Optional[datetime] = None
        self._session_trades: int = 0
        self._session_start: Optional[datetime] = None
        self._consecutive_failures: int = 0
        self._day_start_equity: float = config.get("backtest", {}).get("initial_balance", 10000.0)
        self._current_equity: float = self._day_start_equity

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
        self._execution_engine.manage_open_positions(current_price)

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
            else:
                self._consecutive_failures += 1
                if self._consecutive_failures >= max_fails:
                    logger.warning(
                        f"[{signal_id[:8]}] {self._consecutive_failures} consecutive "
                        f"non-ORDER_PLACED outcomes — pausing new entries"
                    )
        elif kill_active:
            logger.warning(f"[{signal_id[:8]}] Kill switch active — entry skipped")

    def _on_h4_bar(self, bars_dict: dict, bar_time: datetime) -> None:
        """Refresh H4 bias and ATR cache on every H4 bar close."""
        h4_bars = bars_dict.get(Timeframe.H4, [])
        self._h4_bias_service.refresh(h4_bars)
        self._atr_service.refresh(Timeframe.H4, h4_bars)
        logger.debug(f"H4 bar close {bar_time.isoformat()} — bias and ATR refreshed")

    def _on_d1_bar(self, bar_time: datetime) -> None:
        """Reset daily counters and update equity snapshot on D1 bar close."""
        account = mt5.account_info()
        if account is not None:
            self._day_start_equity = float(account.equity)
            self._current_equity = self._day_start_equity
        self._session_trades = 0
        self._consecutive_failures = 0
        logger.info(
            f"D1 bar close {bar_time.date()} — equity={self._current_equity:.2f} "
            f"daily counters reset"
        )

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
        raise SystemExit(1)

    def _shutdown(self) -> None:
        """Disconnect from MT5 and log session summary."""
        self._broker.disconnect()
        duration = (
            (datetime.now(timezone.utc) - self._session_start).total_seconds() / 60
            if self._session_start else 0
        )
        logger.info(
            f"Session ended — trades={self._session_trades} "
            f"duration={duration:.1f}min"
        )
