"""ML signal quality filter — XGBoost inference gate (Stage 3.5).

No MetaTrader5 import anywhere in this file (spec010 FR-009).
Fail-open: missing model or inference error never blocks live trading (FR-007).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Optional

import pandas as pd
from loguru import logger

from src.analysis.models import Timeframe
from src.filters.session_filter import get_current_session
from src.filters.volatility_filter import classify_regime

if TYPE_CHECKING:
    from src.orchestrator.models import PipelineContext

# Categorical features that need one-hot encoding — must match model_trainer.py
_CAT_FEATURES = ["h4_bias", "volatility_regime", "session_label", "direction"]


class SignalFilter:
    """Loads a trained XGBoost model and predicts win probability for one signal.

    Use from_config() as the factory — it returns None when ML is disabled or
    the model file is missing, so callers never need to guard against None models.
    """

    def __init__(self, model_path: Path) -> None:
        import joblib
        self._model = joblib.load(model_path / "signal_filter.joblib")
        self._columns: list[str] = json.loads(
            (model_path / "feature_columns.json").read_text(encoding="utf-8")
        )

    def predict(self, raw_features: dict) -> float:
        """Return win probability in [0.0, 1.0] for the given feature dict.

        Applies pd.get_dummies on categorical columns, then reindexes to the
        exact training column set (feature_columns.json) to handle unseen categories.
        """
        df = pd.DataFrame([raw_features])
        cats_present = [c for c in _CAT_FEATURES if c in df.columns]
        df = pd.get_dummies(df, columns=cats_present)
        df = df.reindex(columns=self._columns, fill_value=0)
        return float(self._model.predict_proba(df)[0][1])

    @classmethod
    def from_config(cls, config: dict) -> Optional["SignalFilter"]:
        """Return a SignalFilter when ML is enabled and the model file exists.

        Returns None (fail-open) when:
        - ml.enabled is falsy (default)
        - signal_filter.joblib does not exist at model_path
        - the constructor raises any exception
        """
        if not config.get("ml", {}).get("enabled", False):
            return None

        model_path = Path(config.get("ml", {}).get("model_path", "backtest/models/"))
        if not (model_path / "signal_filter.joblib").exists():
            logger.warning(
                f"ML enabled but model not found at {model_path / 'signal_filter.joblib'} "
                "— Stage 3.5 will be skipped (run model_trainer.py first)"
            )
            return None

        try:
            return cls(model_path)
        except Exception as exc:
            logger.error(f"SignalFilter load error={exc!r} — Stage 3.5 will be skipped")
            return None


def extract_features(ctx: "PipelineContext", config: dict) -> dict:
    """Extract the 14 ML features from a PipelineContext at Stage 3.5.

    Must be called after Stage 3 (filters ALLOWED) so that entry_signal,
    atr_readings, and spread_usd are all populated.
    Feature names exactly match the training schema in ml_dataset_builder._ML_COLUMNS.
    """
    signal = ctx.entry_signal
    h1 = ctx.atr_readings.get(Timeframe.H1)
    d1 = ctx.atr_readings.get(Timeframe.D1)
    components = signal.components if signal else []
    max_spread_usd = config.get("filters", {}).get("spread", {}).get("max_spread_usd", 1.0)

    try:
        session_label = get_current_session(ctx.now_utc, config).value
    except Exception:
        session_label = "CLOSED"

    vol_regime = "UNKNOWN"
    if h1 and h1.current_atr is not None and h1.reference_atr is not None:
        try:
            vol_regime = classify_regime(h1.current_atr, h1.reference_atr, config).regime.value
        except Exception:
            vol_regime = "UNKNOWN"

    return {
        "signal_score":      signal.confidence         if signal else 0.0,
        "h4_bias_strength":  signal.h4_bias_strength   if signal else 0.0,
        "h4_bias":           signal.h4_bias.value      if signal else "NEUTRAL",
        "volatility_regime": vol_regime,
        "session_label":     session_label,
        "atr_h1":            h1.current_atr            if h1 else None,
        "atr_d1":            d1.current_atr            if d1 else None,
        "spread_ratio":      ctx.spread_usd / max_spread_usd,
        "fvg_present":       1 if "FVG" in components else 0,
        "ob_present":        1 if "OB" in components else 0,
        "liq_sweep_present": 1 if "Liquidity Sweep" in components else 0,
        "hour_of_day":       ctx.now_utc.hour,
        "day_of_week":       ctx.now_utc.weekday(),
        "direction":         signal.direction.value    if signal else "NONE",
    }
