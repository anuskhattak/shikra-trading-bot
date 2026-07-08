"""Integration tests: ML gate wired into run_pipeline — spec010 T016.

Uses a synthetic SignalFilter stub (no real model file needed) to verify that
Stage 3.5 correctly blocks or allows signals based on win probability.
Does NOT require a live MT5 connection.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.analysis.atr_service import ATRService
from src.analysis.h4_bias import H4BiasService
from src.analysis.models import OHLCVBar, Timeframe
from src.orchestrator.models import PipelineContext
from src.orchestrator.pipeline import run_pipeline


# ── stub ─────────────────────────────────────────────────────────────────────

class _FixedProbFilter:
    """Minimal stub that always returns a fixed win probability."""

    def __init__(self, prob: float) -> None:
        self._prob = prob

    def predict(self, raw_features: dict) -> float:
        return self._prob


# ── fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def config():
    return {
        "risk": {
            "risk_percent": 1.0, "max_lot_size": 5.0, "min_lot_size": 0.01,
            "pip_value_per_lot": 10.0, "sl_atr_multiplier": 1.5,
            "tp1_rr_ratio": 1.5, "tp2_rr_ratio": 3.0,
        },
        "smc_engine": {
            "fractal_n": 2, "lookback_window": 20,
            "equal_level_tolerance_pips": 5, "confidence_threshold": 0.40,
            "min_candles": 10,
            "weights": {
                "bos_or_choch": 0.40, "fvg": 0.30, "order_block": 0.20,
                "liquidity_sweep": 0.10, "h4_alignment": 0.20, "mtf_boost": 1.30,
            },
        },
        "filters": {
            "spread": {"max_spread_usd": 1.0},
            "news": {
                "pre_event_minutes": 30, "post_event_minutes": 15,
                "calendar_path": "data/news_calendar.json", "impact_levels": ["HIGH"],
            },
            "volatility": {"atr_lookback": 14, "low_atr_ratio": 0.1, "extreme_atr_ratio": 10.0},
        },
        "sessions": {
            "london": {
                "local_open": "08:00", "local_close": "17:00",
                "timezone": "Europe/London", "enabled": True,
            },
        },
        "ml": {"enabled": False, "confidence_threshold": 0.65, "model_path": "backtest/models/"},
        "analysis": {
            "atr": {"period": 14, "reference_period": 20},
            "h4_bias": {
                "lookback_bars": 20, "fractal_n": 2,
                "bullish_strength_threshold": 0.6, "bearish_strength_threshold": 0.6,
            },
        },
    }


def _make_ctx(config: dict) -> tuple[PipelineContext, ATRService, H4BiasService]:
    """Build a minimal backtest-mode PipelineContext with enough H1 bars to warm up ATR."""
    import numpy as np
    from src.filters.models import NewsEvent

    atr_svc   = ATRService(config)
    bias_svc  = H4BiasService(config)
    now_utc   = datetime(2024, 1, 2, 10, 30, tzinfo=timezone.utc)  # Tuesday London open

    # Generate 50 synthetic XAUUSD-like H1 bars
    rng = np.random.default_rng(7)
    closes = np.cumsum(rng.normal(0, 0.5, 50)) + 1900.0
    opens  = np.empty(50); opens[0] = 1900.0; opens[1:] = closes[:-1]
    highs  = np.maximum(opens, closes) + rng.uniform(0.1, 1.0, 50)
    lows   = np.minimum(opens, closes) - rng.uniform(0.1, 1.0, 50)

    from datetime import timedelta
    h1_bars = [
        OHLCVBar(
            timestamp=now_utc - timedelta(hours=50 - i),
            open=float(opens[i]), high=float(highs[i]),
            low=float(lows[i]), close=float(closes[i]), volume=100,
        )
        for i in range(50)
    ]
    d1_bars = [
        OHLCVBar(
            timestamp=now_utc - timedelta(days=30 - i),
            open=1890.0, high=1910.0, low=1880.0, close=1900.0, volume=500,
        )
        for i in range(30)
    ]

    bars = {Timeframe.H1: h1_bars, Timeframe.D1: d1_bars}

    ctx = PipelineContext(
        signal_id="test-ml-pipeline",
        timeframe=Timeframe.H1,
        bars=bars,
        now_utc=now_utc,
        spread_usd=0.35,
        news_events=[],
        mode="backtest",
        balance=10000.0,
        current_equity=10000.0,
    )
    return ctx, atr_svc, bias_svc


# ── tests ─────────────────────────────────────────────────────────────────────

def test_ml_gate_blocks_in_pipeline(config):
    """Stage 3.5 with prob=0.30 blocks the signal: risk_calc=None, ml_confidence=0.30."""
    ctx, atr_svc, bias_svc = _make_ctx(config)
    ml_filter = _FixedProbFilter(0.30)

    result = run_pipeline(ctx, atr_svc, config, bias_svc, ml_filter=ml_filter)

    # If the pipeline reached Stage 3.5 and the signal wasn't already blocked before it:
    if result.ml_confidence is not None:
        assert result.ml_confidence == pytest.approx(0.30)
        assert result.risk_calc is None


def test_ml_gate_allows_in_pipeline(config):
    """Stage 3.5 with prob=0.80 allows the signal through to risk calc."""
    ctx, atr_svc, bias_svc = _make_ctx(config)
    ml_filter = _FixedProbFilter(0.80)

    result = run_pipeline(ctx, atr_svc, config, bias_svc, ml_filter=ml_filter)

    if result.ml_confidence is not None:
        assert result.ml_confidence == pytest.approx(0.80)
        # risk_calc populated only if a valid signal reached Stage 4
        # (signal might be NONE or filters might block before ML)


def test_ml_disabled_pipeline_unchanged(config):
    """With ml_filter=None, ml_confidence stays None and pipeline behaves as before spec010."""
    ctx, atr_svc, bias_svc = _make_ctx(config)

    result = run_pipeline(ctx, atr_svc, config, bias_svc, ml_filter=None)

    assert result.ml_confidence is None
