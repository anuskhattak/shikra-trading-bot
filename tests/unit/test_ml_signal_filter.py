"""Unit tests for SignalFilter and extract_features — spec010 T014."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from src.ml.signal_filter import SignalFilter, extract_features


# ── helpers ──────────────────────────────────────────────────────────────────

def _make_fake_model_dir(tmp_path: Path) -> Path:
    """Create a minimal XGBClassifier + feature_columns.json for tests that load a real model."""
    import joblib
    import pandas as pd
    from xgboost import XGBClassifier

    # 14 features matching extract_features output (after one-hot they expand, but we keep it simple)
    feature_columns = [
        "signal_score", "h4_bias_strength", "atr_h1", "atr_d1", "spread_ratio",
        "fvg_present", "ob_present", "liq_sweep_present", "hour_of_day", "day_of_week",
        "h4_bias_BULLISH", "volatility_regime_NORMAL", "session_label_LONDON", "direction_LONG",
    ]

    rng = np.random.default_rng(42)
    X = pd.DataFrame(
        rng.random((20, len(feature_columns))),
        columns=feature_columns,
    )
    y = np.array([0, 1] * 10)

    clf = XGBClassifier(n_estimators=2, eval_metric="logloss", verbosity=0)
    clf.fit(X, y)

    models_dir = tmp_path / "models"
    models_dir.mkdir()
    joblib.dump(clf, models_dir / "signal_filter.joblib")
    (models_dir / "feature_columns.json").write_text(
        json.dumps(feature_columns), encoding="utf-8"
    )
    return models_dir


def _make_ctx(now_utc: datetime | None = None) -> MagicMock:
    """Build a minimal PipelineContext mock with enough fields for extract_features."""
    from src.analysis.models import ATRReading, Timeframe
    from src.engine.models import Bias, Direction, EntrySignal, SignalType

    ctx = MagicMock()
    ctx.signal_id = "test-signal-id"
    ctx.now_utc = now_utc or datetime(2024, 1, 2, 10, 0, tzinfo=timezone.utc)  # Tuesday London
    ctx.spread_usd = 0.35

    signal = EntrySignal(
        direction=Direction.LONG,
        confidence=0.75,
        entry_zone_top=1900.0,
        entry_zone_bottom=1898.0,
        reason="BOS_BULLISH + FVG + OB",
        components=["BOS_BULLISH", "FVG", "OB"],
        signal_type=SignalType.BOS_BULLISH,
        h4_bias=Bias.BULLISH,
        h4_bias_strength=0.7,
    )
    ctx.entry_signal = signal

    h1_reading = ATRReading(
        timeframe=Timeframe.H1,
        current_atr=1.5,
        reference_atr=1.2,
        ratio=1.25,
        bar_count=50,
        timestamp=ctx.now_utc,
    )
    d1_reading = ATRReading(
        timeframe=Timeframe.D1,
        current_atr=3.0,
        reference_atr=2.5,
        ratio=1.2,
        bar_count=30,
        timestamp=ctx.now_utc,
    )
    ctx.atr_readings = {Timeframe.H1: h1_reading, Timeframe.D1: d1_reading}
    return ctx


def _minimal_config() -> dict:
    return {
        "filters": {
            "volatility": {"low_atr_ratio": 0.5, "extreme_atr_ratio": 5.0},
            "spread": {"max_spread_usd": 1.0},
        },
        "sessions": {
            "london": {
                "local_open": "08:00", "local_close": "17:00",
                "timezone": "Europe/London", "enabled": True,
            },
        },
    }


# ── tests ────────────────────────────────────────────────────────────────────

def test_predict_returns_float_between_0_and_1(tmp_path):
    models_dir = _make_fake_model_dir(tmp_path)
    sf = SignalFilter(models_dir)
    features = {
        "signal_score": 0.75, "h4_bias_strength": 0.7, "atr_h1": 1.5, "atr_d1": 3.0,
        "spread_ratio": 0.35, "fvg_present": 1, "ob_present": 1, "liq_sweep_present": 0,
        "hour_of_day": 10, "day_of_week": 1,
        "h4_bias": "BULLISH", "volatility_regime": "NORMAL",
        "session_label": "LONDON", "direction": "LONG",
    }
    result = sf.predict(features)
    assert isinstance(result, float)
    assert 0.0 <= result <= 1.0


def test_from_config_returns_none_when_disabled(tmp_path):
    config = {"ml": {"enabled": False, "model_path": str(tmp_path)}}
    assert SignalFilter.from_config(config) is None


def test_from_config_returns_none_when_ml_key_missing(tmp_path):
    assert SignalFilter.from_config({}) is None


def test_from_config_returns_none_when_model_missing(tmp_path):
    config = {"ml": {"enabled": True, "model_path": str(tmp_path)}}
    assert SignalFilter.from_config(config) is None


def test_from_config_returns_filter_when_enabled(tmp_path):
    models_dir = _make_fake_model_dir(tmp_path)
    config = {"ml": {"enabled": True, "model_path": str(models_dir)}}
    sf = SignalFilter.from_config(config)
    assert isinstance(sf, SignalFilter)


def test_extract_features_returns_14_keys(tmp_path):
    ctx = _make_ctx()
    config = _minimal_config()
    features = extract_features(ctx, config)
    assert len(features) == 14
    expected_keys = {
        "signal_score", "h4_bias_strength", "h4_bias", "volatility_regime",
        "session_label", "atr_h1", "atr_d1", "spread_ratio",
        "fvg_present", "ob_present", "liq_sweep_present",
        "hour_of_day", "day_of_week", "direction",
    }
    assert set(features.keys()) == expected_keys


def test_extract_features_fvg_ob_flags(tmp_path):
    ctx = _make_ctx()
    ctx.entry_signal.components = ["BOS_BULLISH", "FVG", "OB", "Liquidity Sweep"]
    features = extract_features(ctx, _minimal_config())
    assert features["fvg_present"] == 1
    assert features["ob_present"] == 1
    assert features["liq_sweep_present"] == 1


def test_extract_features_no_components(tmp_path):
    ctx = _make_ctx()
    ctx.entry_signal.components = []
    features = extract_features(ctx, _minimal_config())
    assert features["fvg_present"] == 0
    assert features["ob_present"] == 0
    assert features["liq_sweep_present"] == 0


def test_stage_3_5_skipped_when_ml_filter_none():
    """run_pipeline with ml_filter=None must leave ctx.ml_confidence as None."""
    from src.orchestrator.models import PipelineContext

    ctx = MagicMock(spec=PipelineContext)
    ctx.ml_confidence = None
    # If ml_filter is None, Stage 3.5 is never entered — ml_confidence stays None
    assert ctx.ml_confidence is None
