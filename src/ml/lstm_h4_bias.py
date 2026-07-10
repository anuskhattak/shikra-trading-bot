"""LSTM H4 Bias Predictor — inference layer for the trained LSTM model (spec011 US2).

Loads a trained .keras model and its manifest JSON, reconstructs the MinMaxScaler
from stored params, and exposes the same refresh() / get_bias() / is_ready() interface
as H4BiasService so it can drop in at Stage 0 with no pipeline changes.

Fail-open contract: every error path returns Bias.RANGING; nothing ever raises.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
from loguru import logger

from src.analysis.h4_bias import H4BiasResult
from src.analysis.models import OHLCVBar
from src.engine.models import Bias
from src.ml.lstm_h4_trainer import FEATURE_COLUMNS, FeatureBuilder

_CLASS_MAP: dict[int, Bias] = {
    0: Bias.BULLISH,
    1: Bias.BEARISH,
    2: Bias.RANGING,
}

_RANGING_RESULT = H4BiasResult(
    bias=Bias.RANGING,
    strength=0.0,
    swing_count=0,
    timestamp=datetime.now(timezone.utc),
)


def _ranging_now() -> H4BiasResult:
    return H4BiasResult(bias=Bias.RANGING, strength=0.0, swing_count=0, timestamp=datetime.now(timezone.utc))


# ---------------------------------------------------------------------------
# Predictor
# ---------------------------------------------------------------------------

class LSTMBiasPredictor:
    """Inference wrapper for a trained LSTM H4 bias model.

    Exposes refresh() / get_bias() / is_ready() — identical signature to H4BiasService.
    Use from_config() as the safe construction path; __init__ is for direct/test use.
    """

    def __init__(
        self,
        model_path: Path,
        columns_path: Path,
        lookback_bars: int,
        confidence_threshold: float,
    ) -> None:
        """Load model + manifest; raise FileNotFoundError or ValueError on bad state.

        FR-007: if the manifest's feature columns do not exactly match FEATURE_COLUMNS,
        raise ValueError with a descriptive message — mismatched models must not run silently.
        """
        # File checks before TF import so FileNotFoundError fires even when TF is absent.
        if not model_path.exists():
            raise FileNotFoundError(f"LSTM model file not found: {model_path}")
        if not columns_path.exists():
            raise FileNotFoundError(f"LSTM columns manifest not found: {columns_path}")

        # Lazy TF import so this module is importable without TensorFlow installed.
        try:
            from tensorflow import keras  # type: ignore
        except ImportError as exc:
            raise ImportError("TensorFlow is required for LSTMBiasPredictor") from exc

        self._model = keras.models.load_model(str(model_path))

        manifest: dict = json.loads(columns_path.read_text(encoding="utf-8"))

        manifest_cols: list[str] = manifest["feature_columns"]
        if manifest_cols != FEATURE_COLUMNS:
            raise ValueError(
                f"Model feature columns mismatch.\n"
                f"  Manifest : {manifest_cols}\n"
                f"  Expected : {FEATURE_COLUMNS}\n"
                "Retrain the model or update FEATURE_COLUMNS."
            )

        # Reconstruct MinMaxScaler from serialized params (no pickle dependency).
        from sklearn.preprocessing import MinMaxScaler
        scaler = MinMaxScaler()
        scaler.min_ = np.array(manifest["scaler_min"], dtype=np.float32)
        scaler.scale_ = np.array(manifest["scaler_scale"], dtype=np.float32)
        scaler.data_min_ = scaler.min_
        scaler.data_max_ = scaler.min_ + 1.0 / scaler.scale_
        scaler.data_range_ = scaler.data_max_ - scaler.data_min_
        scaler.feature_range = (0.0, 1.0)
        scaler.n_features_in_ = len(FEATURE_COLUMNS)
        scaler.n_samples_seen_ = 1
        self._scaler = scaler

        self._lookback_bars = lookback_bars
        self._confidence_threshold = confidence_threshold
        self._last_result: Optional[H4BiasResult] = None

    # ── Construction ────────────────────────────────────────────────────────

    @classmethod
    def from_config(cls, config: dict) -> Optional["LSTMBiasPredictor"]:
        """Factory: return None (fail-open) when model absent or lstm_enabled=false.

        FR-004: FileNotFoundError → log WARNING, return None (pipeline continues with fallback).
        FR-007: ValueError (column mismatch) → re-raise (must not run with wrong features).
        lstm_enabled=false → return None immediately (feature flag, no log needed).
        Any other unexpected exception → re-raise (do not swallow unknown errors).
        """
        cfg = config.get("analysis", {}).get("h4_bias", {})

        if not cfg.get("lstm_enabled", False):
            return None

        model_dir = Path(config.get("ml", {}).get("model_path", "backtest/models"))
        model_path = model_dir / "lstm_h4_bias.keras"
        columns_path = model_dir / "lstm_h4_bias_columns.json"
        lookback_bars = int(cfg.get("lstm_lookback_bars", 64))
        confidence_threshold = float(cfg.get("lstm_confidence_threshold", 0.55))

        try:
            return cls(
                model_path=model_path,
                columns_path=columns_path,
                lookback_bars=lookback_bars,
                confidence_threshold=confidence_threshold,
            )
        except FileNotFoundError as exc:
            logger.warning("LSTMBiasPredictor: model file absent — fail-open: {}", exc)
            return None
        except ValueError:
            # Column mismatch is a hard error — re-raise so orchestrator fails fast.
            raise

    # ── Inference ────────────────────────────────────────────────────────────

    def refresh(self, h4_bars: list[OHLCVBar]) -> H4BiasResult:
        """Run LSTM inference; cache and return result.

        Cold start (< lookback_bars) → RANGING.
        NaN forward-fill applied (max 3 consecutive); more than 3 consecutive NaN → RANGING.
        Confidence < threshold → RANGING (FR-005).
        Any exception → RANGING; never raises (FR-004).
        """
        t_start = time.perf_counter()
        try:
            if len(h4_bars) < self._lookback_bars:
                return _ranging_now()

            window = h4_bars[-self._lookback_bars:]
            df = pd.DataFrame([
                {"open": b.open, "high": b.high, "low": b.low, "close": b.close, "volume": b.volume}
                for b in window
            ])

            # Forward-fill NaN OHLCV; reject if gap is too wide (>3 consecutive missing values).
            nan_runs = df.isnull().sum(axis=1)
            max_consecutive = nan_runs.groupby((nan_runs == 0).cumsum()).transform("max").max()
            if max_consecutive > 3:
                logger.warning("LSTMBiasPredictor.refresh(): >3 consecutive NaN bars — RANGING")
                return _ranging_now()
            df = df.ffill()

            features: np.ndarray = FeatureBuilder.build(df)

            # Row 0 has NaN for diff-based features (no previous bar); fill with 0.0
            # so the full lookback window is usable — 0 return is the neutral baseline.
            features = np.nan_to_num(features, nan=0.0)
            x = features[-self._lookback_bars:]

            x_scaled = self._scaler.transform(x)
            x_tensor = x_scaled[np.newaxis, ...]  # (1, lookback_bars, 7)

            probs = self._model.predict(x_tensor, verbose=0)[0]  # (3,)
            class_idx = int(np.argmax(probs))
            confidence = float(np.max(probs))

            if confidence < self._confidence_threshold:
                bias = Bias.RANGING
                strength = 0.0
            else:
                bias = _CLASS_MAP[class_idx]
                strength = confidence

            latency_ms = (time.perf_counter() - t_start) * 1000.0
            result = H4BiasResult(
                bias=bias,
                strength=strength,
                swing_count=0,
                timestamp=datetime.now(timezone.utc),
            )

            if self._last_result is not None and result.bias != self._last_result.bias:
                logger.info(
                    "LSTM H4 bias transition: {} → {} | strength={:.2f}",
                    self._last_result.bias.value, result.bias.value, strength,
                )

            logger.debug(
                "LSTM H4 bias: {} | strength={:.3f} | confidence={:.3f} | latency={:.1f}ms | mode=lstm",
                bias.value, strength, confidence, latency_ms,
            )

            self._last_result = result
            return result

        except Exception as exc:
            logger.warning("LSTMBiasPredictor.refresh() failed: {} — returning RANGING", exc)
            return _ranging_now()

    # ── State accessors ──────────────────────────────────────────────────────

    def get_bias(self) -> H4BiasResult:
        """Return last cached result, or RANGING before first successful refresh."""
        if self._last_result is None:
            return _ranging_now()
        return self._last_result

    def is_ready(self) -> bool:
        """True only after at least one successful inference with >= lookback_bars input."""
        return self._last_result is not None
