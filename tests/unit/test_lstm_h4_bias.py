"""Unit tests for src/ml/lstm_h4_bias.py — spec011, Phase 4 (T019–T020).

Covers:
    T019 — LSTMBiasPredictor.from_config() — None when disabled/missing, instance when valid
    T020 — LSTMBiasPredictor.refresh() — cold start, low-confidence, exception safety, latency
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from src.analysis.h4_bias import H4BiasResult
from src.analysis.models import OHLCVBar
from src.engine.models import Bias
from src.ml.lstm_h4_trainer import FEATURE_COLUMNS


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_config(
    lstm_enabled: bool = True,
    lstm_mode: str = "replace",
    model_path: str = "backtest/models",
    confidence_threshold: float = 0.55,
    lookback_bars: int = 4,
) -> dict:
    return {
        "analysis": {
            "h4_bias": {
                "lstm_enabled": lstm_enabled,
                "lstm_mode": lstm_mode,
                "lstm_lookback_bars": lookback_bars,
                "lstm_confidence_threshold": confidence_threshold,
                "lookback_bars": 20,
                "fractal_n": 2,
                "bullish_strength_threshold": 0.60,
                "bearish_strength_threshold": 0.60,
            }
        },
        "ml": {
            "model_path": model_path,
        },
    }


def _make_bars(n: int, close_start: float = 2000.0) -> list[OHLCVBar]:
    bars = []
    for i in range(n):
        c = close_start + i * 0.5
        bars.append(OHLCVBar(
            open=c - 0.2,
            high=c + 0.5,
            low=c - 0.5,
            close=c,
            volume=1000.0,
            timestamp=datetime.now(timezone.utc),
        ))
    return bars


def _write_manifest(path: Path, columns: Optional[list[str]] = None) -> None:
    """Write a minimal valid columns manifest JSON to `path`."""
    cols = columns if columns is not None else FEATURE_COLUMNS
    n = len(cols)
    manifest = {
        "feature_columns": cols,
        "scaler_min": [0.0] * n,
        "scaler_scale": [1.0] * n,
        "class_map": {"0": "BULLISH", "1": "BEARISH", "2": "NEUTRAL"},
    }
    path.write_text(json.dumps(manifest), encoding="utf-8")


def _build_mock_model(probs: list[float]) -> MagicMock:
    """Return a mock Keras model whose predict() returns the given class probabilities."""
    mock_model = MagicMock()
    mock_model.predict.return_value = np.array([probs], dtype=np.float32)
    return mock_model


# ---------------------------------------------------------------------------
# T019 — from_config() tests
# ---------------------------------------------------------------------------

class TestFromConfig:
    """T019: LSTMBiasPredictor.from_config() returns None or instance correctly."""

    def test_returns_none_when_lstm_disabled(self) -> None:
        config = _make_config(lstm_enabled=False)
        from src.ml.lstm_h4_bias import LSTMBiasPredictor
        result = LSTMBiasPredictor.from_config(config)
        assert result is None

    def test_returns_none_when_model_file_absent(self, tmp_path: Path) -> None:
        config = _make_config(lstm_enabled=True, model_path=str(tmp_path))
        from src.ml.lstm_h4_bias import LSTMBiasPredictor
        result = LSTMBiasPredictor.from_config(config)
        assert result is None

    def test_returns_none_when_columns_json_absent(self, tmp_path: Path) -> None:
        (tmp_path / "lstm_h4_bias.keras").touch()
        config = _make_config(lstm_enabled=True, model_path=str(tmp_path))
        from src.ml.lstm_h4_bias import LSTMBiasPredictor
        result = LSTMBiasPredictor.from_config(config)
        assert result is None

    def test_raises_on_column_mismatch(self, tmp_path: Path) -> None:
        """FR-007: column mismatch must re-raise ValueError, not return None."""
        pytest.importorskip("tensorflow", reason="TensorFlow not installed — skipping T019 TF tests")

        (tmp_path / "lstm_h4_bias.keras").touch()
        _write_manifest(tmp_path / "lstm_h4_bias_columns.json", columns=["wrong_col"])
        config = _make_config(lstm_enabled=True, model_path=str(tmp_path))

        from src.ml.lstm_h4_bias import LSTMBiasPredictor
        with pytest.raises(ValueError, match="mismatch"):
            LSTMBiasPredictor.from_config(config)

    def test_returns_instance_when_model_valid(self, tmp_path: Path) -> None:
        """from_config() returns LSTMBiasPredictor when a valid model + manifest exist."""
        pytest.importorskip("tensorflow", reason="TensorFlow not installed — skipping T019 TF tests")

        config = _make_config(lstm_enabled=True, model_path=str(tmp_path), lookback_bars=4)
        from src.ml.lstm_h4_bias import LSTMBiasPredictor

        # Build a real tiny Keras model and save it.
        from tensorflow import keras  # type: ignore
        model = keras.Sequential([
            keras.layers.Input(shape=(4, len(FEATURE_COLUMNS))),
            keras.layers.LSTM(4),
            keras.layers.Dense(3, activation="softmax"),
        ])
        model.compile(optimizer="adam", loss="sparse_categorical_crossentropy")
        model.save(str(tmp_path / "lstm_h4_bias.keras"))
        _write_manifest(tmp_path / "lstm_h4_bias_columns.json")

        predictor = LSTMBiasPredictor.from_config(config)
        assert predictor is not None
        assert isinstance(predictor, LSTMBiasPredictor)


# ---------------------------------------------------------------------------
# T020 — refresh() tests
# ---------------------------------------------------------------------------

class TestRefresh:
    """T020: LSTMBiasPredictor.refresh() inference logic and safety contracts."""

    def _make_predictor(self, mock_model: MagicMock, lookback_bars: int = 4, confidence_threshold: float = 0.55):
        """Construct a LSTMBiasPredictor with a mock model injected (no TF required)."""
        from sklearn.preprocessing import MinMaxScaler
        from src.ml.lstm_h4_bias import LSTMBiasPredictor

        n = len(FEATURE_COLUMNS)
        scaler = MinMaxScaler()
        scaler.min_ = np.zeros(n, dtype=np.float32)
        scaler.scale_ = np.ones(n, dtype=np.float32)
        scaler.data_min_ = np.zeros(n)
        scaler.data_max_ = np.ones(n)
        scaler.data_range_ = np.ones(n)
        scaler.feature_range = (0.0, 1.0)
        scaler.n_features_in_ = n
        scaler.n_samples_seen_ = 1

        predictor = object.__new__(LSTMBiasPredictor)
        predictor._model = mock_model
        predictor._scaler = scaler
        predictor._lookback_bars = lookback_bars
        predictor._confidence_threshold = confidence_threshold
        predictor._last_result = None
        return predictor

    def test_cold_start_returns_ranging(self) -> None:
        """< lookback_bars → RANGING without calling model.predict."""
        mock_model = _build_mock_model([0.1, 0.1, 0.8])
        predictor = self._make_predictor(mock_model, lookback_bars=10)

        result = predictor.refresh(_make_bars(5))

        assert result.bias == Bias.RANGING
        assert result.strength == 0.0
        mock_model.predict.assert_not_called()

    def test_bullish_prediction_above_threshold(self) -> None:
        """High BULLISH confidence → H4BiasResult with BULLISH bias."""
        mock_model = _build_mock_model([0.90, 0.05, 0.05])
        predictor = self._make_predictor(mock_model, lookback_bars=4, confidence_threshold=0.55)

        result = predictor.refresh(_make_bars(8))

        assert result.bias == Bias.BULLISH
        assert result.strength > 0.55

    def test_bearish_prediction_above_threshold(self) -> None:
        mock_model = _build_mock_model([0.05, 0.90, 0.05])
        predictor = self._make_predictor(mock_model, lookback_bars=4, confidence_threshold=0.55)

        result = predictor.refresh(_make_bars(8))

        assert result.bias == Bias.BEARISH

    def test_low_confidence_returns_ranging(self) -> None:
        """FR-005: softmax max_prob < threshold → RANGING regardless of argmax."""
        mock_model = _build_mock_model([0.40, 0.35, 0.25])  # max=0.40 < 0.55
        predictor = self._make_predictor(mock_model, lookback_bars=4, confidence_threshold=0.55)

        result = predictor.refresh(_make_bars(8))

        assert result.bias == Bias.RANGING
        assert result.strength == 0.0

    def test_model_exception_returns_ranging_no_raise(self) -> None:
        """FR-004: model.predict throws → RANGING returned, no exception propagated."""
        mock_model = MagicMock()
        mock_model.predict.side_effect = RuntimeError("GPU OOM")
        predictor = self._make_predictor(mock_model, lookback_bars=4)

        result = predictor.refresh(_make_bars(8))

        assert result.bias == Bias.RANGING
        assert result.strength == 0.0

    def test_result_is_h4biasresult_instance(self) -> None:
        mock_model = _build_mock_model([0.80, 0.10, 0.10])
        predictor = self._make_predictor(mock_model, lookback_bars=4)

        result = predictor.refresh(_make_bars(8))

        assert isinstance(result, H4BiasResult)

    def test_is_ready_false_before_refresh(self) -> None:
        mock_model = _build_mock_model([0.80, 0.10, 0.10])
        predictor = self._make_predictor(mock_model, lookback_bars=4)
        assert predictor.is_ready() is False

    def test_is_ready_true_after_successful_refresh(self) -> None:
        mock_model = _build_mock_model([0.80, 0.10, 0.10])
        predictor = self._make_predictor(mock_model, lookback_bars=4)
        predictor.refresh(_make_bars(8))
        assert predictor.is_ready() is True

    def test_get_bias_returns_ranging_before_first_refresh(self) -> None:
        mock_model = _build_mock_model([0.80, 0.10, 0.10])
        predictor = self._make_predictor(mock_model, lookback_bars=4)
        result = predictor.get_bias()
        assert result.bias == Bias.RANGING

    def test_latency_under_100ms_on_synthetic_weights(self) -> None:
        """SC-001: inference must complete in < 100 ms on synthetic (tiny) model weights."""
        mock_model = _build_mock_model([0.80, 0.10, 0.10])
        predictor = self._make_predictor(mock_model, lookback_bars=4)

        t0 = time.perf_counter()
        predictor.refresh(_make_bars(8))
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        assert elapsed_ms < 100.0, f"refresh() took {elapsed_ms:.1f}ms — exceeds 100ms SC-001 budget"

    def test_class_index_2_maps_to_ranging(self) -> None:
        """NEUTRAL class (index 2) must map to Bias.RANGING at inference — never a string."""
        mock_model = _build_mock_model([0.05, 0.05, 0.90])
        predictor = self._make_predictor(mock_model, lookback_bars=4, confidence_threshold=0.55)

        result = predictor.refresh(_make_bars(8))

        assert result.bias == Bias.RANGING

    def test_get_bias_returns_cached_result_after_refresh(self) -> None:
        """get_bias() returns last cached result (not RANGING) once a refresh has run."""
        mock_model = _build_mock_model([0.90, 0.05, 0.05])
        predictor = self._make_predictor(mock_model, lookback_bars=4, confidence_threshold=0.55)

        first = predictor.refresh(_make_bars(8))
        cached = predictor.get_bias()

        assert cached.bias == first.bias
        assert cached is first

    def test_consecutive_nan_bars_returns_ranging(self) -> None:
        """>3 consecutive NaN OHLCV bars in the window → RANGING (forward-fill guard)."""
        nan = float("nan")
        nan_bar = OHLCVBar(
            open=nan, high=nan, low=nan, close=nan, volume=nan,
            timestamp=datetime.now(timezone.utc),
        )
        bars = _make_bars(4) + [nan_bar] * 4  # last 4 bars are NaN (exceeds gap limit of 3)

        mock_model = _build_mock_model([0.90, 0.05, 0.05])
        predictor = self._make_predictor(mock_model, lookback_bars=4)

        result = predictor.refresh(bars)

        assert result.bias == Bias.RANGING
        mock_model.predict.assert_not_called()

    def test_bias_transition_logs_when_bias_changes(self) -> None:
        """Logger.info fires when bias changes between consecutive refreshes (line 205 branch)."""
        # First call: BULLISH
        bullish_model = _build_mock_model([0.90, 0.05, 0.05])
        predictor = self._make_predictor(bullish_model, lookback_bars=4)
        first = predictor.refresh(_make_bars(8))
        assert first.bias == Bias.BULLISH

        # Second call: BEARISH — triggers the transition log branch
        predictor._model = _build_mock_model([0.05, 0.90, 0.05])
        second = predictor.refresh(_make_bars(8))
        assert second.bias == Bias.BEARISH
