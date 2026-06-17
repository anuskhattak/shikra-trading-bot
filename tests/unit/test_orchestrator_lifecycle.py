"""Unit tests for StrategyOrchestrator lifecycle — spec008 US1 (T009, T010)."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from loguru import logger

from src.analysis.models import OHLCVBar, Timeframe
from src.orchestrator.config_validator import validate_config
from src.orchestrator.strategy_orchestrator import StrategyOrchestrator

_TS = datetime(2026, 1, 15, 10, 0, tzinfo=timezone.utc)

_VALID_CONFIG = {
    "project": {"name": "Shikra", "version": "0.1.0", "asset": "XAUUSD"},
    "risk": {
        "risk_percent": 1.0,
        "max_lot_size": 5.0,
        "min_lot_size": 0.01,
    },
    "analysis": {
        "atr": {"period": 14, "reference_period": 20},
        "h4_bias": {
            "lookback_bars": 20, "fractal_n": 2,
            "bullish_strength_threshold": 0.60,
            "bearish_strength_threshold": 0.60,
        },
    },
    "orchestrator": {
        "max_reconnect_retries": 5,
        "reconnect_backoff_base_seconds": 0,
    },
    "smc_engine": {"confidence_threshold": 0.65},
    "backtest": {"initial_balance": 10000.0},
    "filters": {
        "spread": {"max_spread_usd": 0.50},
        "news": {"calendar_path": ""},
        "volatility": {"atr_lookback": 14, "low_atr_ratio": 0.5, "extreme_atr_ratio": 5.0},
    },
}


def _make_orchestrator(dry_run: bool = False) -> StrategyOrchestrator:
    broker    = MagicMock()
    order_mgr = MagicMock()
    atr_svc   = MagicMock()
    exec_eng  = MagicMock()
    exec_eng.manage_open_positions.return_value = []
    return StrategyOrchestrator(
        broker, order_mgr, atr_svc, exec_eng, _VALID_CONFIG,
        dry_run=dry_run,
    )


def _make_bars_dict() -> dict[Timeframe, list[OHLCVBar]]:
    bar = OHLCVBar(
        open=2000.0, high=2010.0, low=1990.0, close=2005.0,
        volume=100.0, timestamp=_TS,
    )
    return {tf: [bar] * 60 for tf in Timeframe}


def _make_allowed_ctx():
    from src.engine.models import Direction, EntrySignal, SignalType
    from src.filters.models import FilterResult, TradeGateResult
    from src.orchestrator.models import PipelineContext
    from src.risk.models import RiskCalculation

    ctx = PipelineContext(
        signal_id="unit-001", timeframe=Timeframe.H1,
        bars=_make_bars_dict(), now_utc=_TS,
        spread_usd=0.30, news_events=[], mode="live",
    )
    ctx.entry_signal = EntrySignal(
        direction=Direction.LONG, confidence=0.80,
        entry_zone_top=2005.0, entry_zone_bottom=2000.0,
        reason="BOS bullish", signal_type=SignalType.BOS_BULLISH, timestamp=_TS,
    )
    ctx.filter_result = TradeGateResult(
        signal_id="unit-001", final_result=FilterResult.ALLOWED,
        decisions=[], evaluated_at=_TS,
    )
    ctx.risk_calc = RiskCalculation(
        lot_size=0.10, sl_price=1975.0, tp1_price=2042.5, tp2_price=2080.0,
        sl_distance=25.0, risk_amount_usd=100.0, in_recovery=False, reason="test",
    )
    return ctx


@pytest.fixture
def log_sink():
    """Capture loguru output into a list for assertions."""
    messages: list[str] = []
    handler_id = logger.add(
        lambda msg: messages.append(msg),
        level="DEBUG",
        format="{message}",
    )
    yield messages
    logger.remove(handler_id)


# ── T009: config_validator unit tests ──────────────────────────────────────────

def test_config_validation_rejects_negative_risk():
    """risk_percent=-1 violates (0, 5] → sys.exit(1)."""
    with pytest.raises(SystemExit):
        validate_config({"risk": {"risk_percent": -1}})


def test_config_validation_rejects_zero_atr_period():
    """analysis.atr.period=0 violates int > 0 → sys.exit(1)."""
    with pytest.raises(SystemExit):
        validate_config({"analysis": {"atr": {"period": 0}}})


def test_config_validation_passes_valid_config():
    """A fully valid config dict returns None without raising."""
    result = validate_config(_VALID_CONFIG)
    assert result is None


# ── T010: dry-run behaviour, startup banner, keyboard interrupt ────────────────

def test_dry_run_suppresses_execute_signal():
    """dry_run=True → execute_signal must not be called even with ALLOWED signal."""
    orch = _make_orchestrator(dry_run=True)
    ctx = _make_allowed_ctx()

    mock_tick = MagicMock()
    mock_tick.ask, mock_tick.bid, mock_tick.last = 2005.35, 2005.00, 2005.00

    with patch("src.orchestrator.strategy_orchestrator.mt5") as mock_mt5, \
         patch("src.orchestrator.strategy_orchestrator.run_pipeline", return_value=ctx):
        mock_mt5.symbol_info_tick.return_value = mock_tick
        mock_mt5.account_info.return_value = None

        orch._on_new_bar(_make_bars_dict(), _TS)

    orch._execution_engine.execute_signal.assert_not_called()


def test_dry_run_pipeline_still_runs():
    """dry_run=True → run_pipeline is still called (full analysis executes)."""
    orch = _make_orchestrator(dry_run=True)
    from src.orchestrator.models import PipelineContext
    ctx = PipelineContext(
        signal_id="drtest", timeframe=Timeframe.H1,
        bars=_make_bars_dict(), now_utc=_TS,
        spread_usd=0.30, news_events=[], mode="live",
    )

    mock_tick = MagicMock()
    mock_tick.ask, mock_tick.bid, mock_tick.last = 2005.35, 2005.00, 2005.00

    with patch("src.orchestrator.strategy_orchestrator.mt5") as mock_mt5, \
         patch("src.orchestrator.strategy_orchestrator.run_pipeline", return_value=ctx) as mock_pipeline:
        mock_mt5.symbol_info_tick.return_value = mock_tick
        mock_mt5.account_info.return_value = None

        orch._on_new_bar(_make_bars_dict(), _TS)

    mock_pipeline.assert_called_once()


def test_startup_banner_logs_dry_run_mode(log_sink):
    """_startup() with dry_run=True must emit 'DRY-RUN' in log output."""
    orch = _make_orchestrator(dry_run=True)
    fake_rates = [
        {"time": 1_000_000, "open": 2000.0, "high": 2010.0,
         "low": 1990.0, "close": 2005.0, "tick_volume": 100.0}
    ] * 150
    mock_account = MagicMock()
    mock_account.equity   = 10000.0
    mock_account.balance  = 10000.0
    mock_account.login    = 12345
    mock_account.server   = "Demo"

    with patch("src.orchestrator.strategy_orchestrator.mt5") as mock_mt5:
        mock_mt5.copy_rates_from_pos.return_value = fake_rates
        mock_mt5.account_info.return_value = mock_account
        orch._startup()

    assert any("DRY-RUN" in msg for msg in log_sink)


def test_keyboard_interrupt_triggers_shutdown():
    """KeyboardInterrupt inside run() loop must cause _shutdown() to be called."""
    orch = _make_orchestrator()

    with patch.object(orch, "_startup"), \
         patch.object(orch, "_shutdown") as mock_shutdown, \
         patch("src.orchestrator.strategy_orchestrator.time.sleep",
               side_effect=KeyboardInterrupt), \
         patch("src.orchestrator.strategy_orchestrator.poll_all_timeframe_events",
               return_value=([], {})):
        orch.run()

    mock_shutdown.assert_called_once()


# ── T016: H4 and D1 bar handler unit tests ────────────────────────────────────

def test_on_h4_bar_calls_bias_refresh():
    """_on_h4_bar() must call H4BiasService.refresh and ATRService.refresh with H4 bars."""
    orch = _make_orchestrator()
    orch._h4_bias_service = MagicMock()  # swap real service for mock to track calls
    bars_dict = _make_bars_dict()

    orch._on_h4_bar(bars_dict, _TS)

    h4_bars = bars_dict[Timeframe.H4]
    orch._h4_bias_service.refresh.assert_called_once_with(h4_bars)
    orch._atr_service.refresh.assert_called_once_with(Timeframe.H4, h4_bars)


def test_on_d1_bar_resets_counters():
    """_on_d1_bar() must reset _consecutive_failures and _session_trades to 0."""
    orch = _make_orchestrator()
    orch._consecutive_failures = 3
    orch._session_trades = 5

    with patch("src.orchestrator.strategy_orchestrator.mt5") as mock_mt5:
        mock_mt5.account_info.return_value = None
        orch._on_d1_bar(_TS)

    assert orch._consecutive_failures == 0
    assert orch._session_trades == 0


# ── T022: consecutive failure counter, pause guard, exception recovery (US5) ───

def test_consecutive_failure_counter_increments():
    """Non-ORDER_PLACED result increments _consecutive_failures by 1."""
    orch = _make_orchestrator()
    ctx = _make_allowed_ctx()

    rejected = MagicMock()
    rejected.action_type.value = "ORDER_REJECTED"
    orch._execution_engine.execute_signal.return_value = rejected

    mock_tick = MagicMock()
    mock_tick.ask, mock_tick.bid, mock_tick.last = 2005.35, 2005.00, 2005.00

    with patch("src.orchestrator.strategy_orchestrator.mt5") as mock_mt5, \
         patch("src.orchestrator.strategy_orchestrator.run_pipeline", return_value=ctx):
        mock_mt5.symbol_info_tick.return_value = mock_tick
        mock_mt5.account_info.return_value = None

        orch._on_new_bar(_make_bars_dict(), _TS)

    assert orch._consecutive_failures == 1


def test_consecutive_failure_pause_blocks_entry():
    """_consecutive_failures >= max_consecutive_failures → execute_signal not called; positions still managed."""
    orch = _make_orchestrator()
    orch._consecutive_failures = 3  # equals default max_consecutive_failures of 3
    ctx = _make_allowed_ctx()

    mock_tick = MagicMock()
    mock_tick.ask, mock_tick.bid, mock_tick.last = 2005.35, 2005.00, 2005.00

    with patch("src.orchestrator.strategy_orchestrator.mt5") as mock_mt5, \
         patch("src.orchestrator.strategy_orchestrator.run_pipeline", return_value=ctx):
        mock_mt5.symbol_info_tick.return_value = mock_tick
        mock_mt5.account_info.return_value = None

        orch._on_new_bar(_make_bars_dict(), _TS)

    orch._execution_engine.execute_signal.assert_not_called()
    orch._execution_engine.manage_open_positions.assert_called_once()


def test_consecutive_failure_counter_resets_on_success():
    """ORDER_PLACED result resets _consecutive_failures to 0."""
    orch = _make_orchestrator()
    orch._consecutive_failures = 2
    ctx = _make_allowed_ctx()

    success = MagicMock()
    success.action_type.value = "ORDER_PLACED"
    orch._execution_engine.execute_signal.return_value = success

    mock_tick = MagicMock()
    mock_tick.ask, mock_tick.bid, mock_tick.last = 2005.35, 2005.00, 2005.00

    with patch("src.orchestrator.strategy_orchestrator.mt5") as mock_mt5, \
         patch("src.orchestrator.strategy_orchestrator.run_pipeline", return_value=ctx):
        mock_mt5.symbol_info_tick.return_value = mock_tick
        mock_mt5.account_info.return_value = None

        orch._on_new_bar(_make_bars_dict(), _TS)

    assert orch._consecutive_failures == 0


def test_unhandled_exception_does_not_crash_loop():
    """Generic Exception inside run() loop is caught; loop continues and _shutdown() is still called."""
    orch = _make_orchestrator()
    call_count = {"n": 0}

    def side_effect(*args, **kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise RuntimeError("unexpected error")
        raise KeyboardInterrupt

    with patch("src.orchestrator.strategy_orchestrator.poll_all_timeframe_events",
               side_effect=side_effect), \
         patch.object(orch, "_startup"), \
         patch.object(orch, "_shutdown") as mock_shutdown, \
         patch("src.orchestrator.strategy_orchestrator.time.sleep"):
        orch.run()

    mock_shutdown.assert_called_once()


# ── T018b: manage_open_positions runs unconditionally in dry-run (US3) ─────────

def test_manage_positions_runs_in_dry_run():
    """dry_run=True → manage_open_positions is called; execute_signal is NOT called (FR-012/FR-013)."""
    orch = _make_orchestrator(dry_run=True)

    from src.orchestrator.models import PipelineContext
    ctx = PipelineContext(
        signal_id="t018b", timeframe=Timeframe.H1,
        bars=_make_bars_dict(), now_utc=_TS,
        spread_usd=0.30, news_events=[], mode="live",
    )

    mock_tick = MagicMock()
    mock_tick.ask, mock_tick.bid, mock_tick.last = 2005.35, 2005.00, 2005.00

    with patch("src.orchestrator.strategy_orchestrator.mt5") as mock_mt5, \
         patch("src.orchestrator.strategy_orchestrator.run_pipeline", return_value=ctx):
        mock_mt5.symbol_info_tick.return_value = mock_tick
        mock_mt5.account_info.return_value = None

        orch._on_new_bar(_make_bars_dict(), _TS)

    orch._execution_engine.manage_open_positions.assert_called_once()
    orch._execution_engine.execute_signal.assert_not_called()
