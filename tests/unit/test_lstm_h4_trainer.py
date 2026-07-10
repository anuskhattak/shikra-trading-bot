"""Unit tests for src/ml/lstm_h4_trainer.py — spec011, Phase 3 (T011–T013).

Covers:
    T011 — FeatureBuilder.build() shape, column order, NaN guard, epsilon safety
    T012 — LSTMLabeler.label() labeling logic, NaN tail, ValueError on short input
    T013 — H4BiasTrainer.train() artifact creation, accuracy floor, sample count
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.ml.lstm_h4_trainer import (
    FEATURE_COLUMNS,
    FeatureBuilder,
    LSTMLabeler,
    TrainResult,
    create_sequences,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_ohlcv(n: int, close_start: float = 2000.0, close_step: float = 0.0) -> pd.DataFrame:
    """Return a minimal OHLCV DataFrame with n rows."""
    close = close_start + np.arange(n) * close_step
    return pd.DataFrame({
        "open":   close - 0.5,
        "high":   close + 1.0,
        "low":    close - 1.0,
        "close":  close,
        "volume": np.full(n, 1000.0),
    })


def _make_ohlcv_zero_range(n: int) -> pd.DataFrame:
    """Return OHLCV where high == low (zero-range doji candles)."""
    close = np.full(n, 2000.0)
    return pd.DataFrame({
        "open":   close,
        "high":   close,
        "low":    close,
        "close":  close,
        "volume": np.full(n, 1000.0),
    })


# ---------------------------------------------------------------------------
# T011 — FeatureBuilder tests
# ---------------------------------------------------------------------------

class TestFeatureBuilder:

    def test_feature_builder_output_shape(self) -> None:
        df = _make_ohlcv(120)
        result = FeatureBuilder.build(df)
        assert result.shape == (120, 7), f"Expected (120, 7), got {result.shape}"

    def test_feature_builder_column_count_equals_feature_columns(self) -> None:
        df = _make_ohlcv(50)
        result = FeatureBuilder.build(df)
        assert result.shape[1] == len(FEATURE_COLUMNS)

    def test_feature_builder_no_nan_beyond_first_row(self) -> None:
        df = _make_ohlcv(100, close_step=1.0)
        result = FeatureBuilder.build(df)
        # Row 0 may have NaN; rows 1..n-1 must not
        assert not np.any(np.isnan(result[1:, :])), (
            "NaN values found in rows beyond the first row"
        )

    def test_feature_builder_first_row_has_nan_for_diff_features(self) -> None:
        df = _make_ohlcv(50, close_step=1.0)
        result = FeatureBuilder.build(df)
        # Columns 0 (returns), 1 (log_returns), 6 (volume_delta) should be NaN in row 0
        assert np.isnan(result[0, 0]), "returns[0] should be NaN"
        assert np.isnan(result[0, 1]), "log_returns[0] should be NaN"
        assert np.isnan(result[0, 6]), "volume_delta[0] should be NaN"

    def test_feature_builder_zero_range_candle_no_error(self) -> None:
        """Epsilon guard must prevent ZeroDivisionError on doji bars."""
        df = _make_ohlcv_zero_range(120)
        try:
            result = FeatureBuilder.build(df)
        except Exception as exc:
            pytest.fail(f"FeatureBuilder raised on zero-range candles: {exc}")
        assert result.shape == (120, 7)
        assert not np.any(np.isinf(result)), "Inf values present — epsilon guard failed"

    def test_feature_builder_single_row(self) -> None:
        df = _make_ohlcv(1)
        result = FeatureBuilder.build(df)
        assert result.shape == (1, 7)


# ---------------------------------------------------------------------------
# T012 — LSTMLabeler tests
# ---------------------------------------------------------------------------

class TestLSTMLabeler:

    def test_labeler_ascending_price_is_bullish(self) -> None:
        """Strong uptrend: each bar rises 10 pts → future_return >> ATR threshold → BULLISH."""
        df = _make_ohlcv(120, close_start=2000.0, close_step=10.0)
        labels = LSTMLabeler.label(df, horizon=4)
        # Bar 0 should be BULLISH (0) — close goes up 40 pts vs ~1.0 ATR threshold
        assert labels.iloc[0] == 0, f"Expected BULLISH (0), got {labels.iloc[0]}"

    def test_labeler_descending_price_is_bearish(self) -> None:
        """Strong downtrend: each bar falls 10 pts → future_return << -ATR → BEARISH."""
        df = _make_ohlcv(120, close_start=4000.0, close_step=-10.0)
        labels = LSTMLabeler.label(df, horizon=4)
        assert labels.iloc[0] == 1, f"Expected BEARISH (1), got {labels.iloc[0]}"

    def test_labeler_flat_price_is_neutral(self) -> None:
        """Flat price: future_return = 0, inside ATR band → NEUTRAL (class 2)."""
        df = _make_ohlcv(120, close_start=2000.0, close_step=0.0)
        labels = LSTMLabeler.label(df, horizon=4)
        # All labeled bars should be NEUTRAL (2)
        labeled = labels.dropna()
        assert (labeled == 2).all(), (
            f"Expected all NEUTRAL (2) for flat price; got {labeled.value_counts().to_dict()}"
        )

    def test_labeler_last_horizon_rows_are_nan(self) -> None:
        """Last `horizon` rows must be NaN — no future data available."""
        horizon = 4
        df = _make_ohlcv(120, close_step=1.0)
        labels = LSTMLabeler.label(df, horizon=horizon)
        tail = labels.iloc[-horizon:]
        assert tail.isna().all(), f"Expected NaN in last {horizon} rows; got {tail.values}"

    def test_labeler_raises_on_50_bars(self) -> None:
        """FR-009: fewer than 100 bars must raise ValueError."""
        df = _make_ohlcv(50)
        with pytest.raises(ValueError, match="100"):
            LSTMLabeler.label(df)

    def test_labeler_raises_on_99_bars(self) -> None:
        """Boundary check: 99 bars also raises ValueError."""
        df = _make_ohlcv(99)
        with pytest.raises(ValueError, match="100"):
            LSTMLabeler.label(df)

    def test_labeler_accepts_exactly_100_bars(self) -> None:
        """Boundary check: exactly 100 bars must not raise."""
        df = _make_ohlcv(100, close_step=1.0)
        labels = LSTMLabeler.label(df)
        assert len(labels) == 100

    def test_labeler_output_length_matches_input(self) -> None:
        df = _make_ohlcv(150, close_step=1.0)
        labels = LSTMLabeler.label(df)
        assert len(labels) == len(df)

    def test_labeler_label_values_are_0_1_2_or_nan(self) -> None:
        df = _make_ohlcv(120, close_start=2000.0, close_step=0.5)
        labels = LSTMLabeler.label(df)
        valid = labels.dropna()
        assert set(valid.unique()).issubset({0.0, 1.0, 2.0}), (
            f"Unexpected label values: {valid.unique()}"
        )


# ---------------------------------------------------------------------------
# create_sequences helper tests
# ---------------------------------------------------------------------------

class TestCreateSequences:

    def test_output_shape(self) -> None:
        n, window, n_feat = 100, 64, 7
        features = np.random.rand(n, n_feat).astype(np.float32)
        labels = np.zeros(n, dtype=np.int32)
        X, y = create_sequences(features, labels, window)
        assert X.shape == (n - window, window, n_feat)
        assert y.shape == (n - window,)

    def test_n_equals_len_minus_window(self) -> None:
        features = np.zeros((80, 7), dtype=np.float32)
        labels = np.zeros(80, dtype=np.int32)
        X, y = create_sequences(features, labels, window=64)
        assert len(X) == 80 - 64


# ---------------------------------------------------------------------------
# T013 — H4BiasTrainer tests (require TensorFlow)
# ---------------------------------------------------------------------------

from src.ml.lstm_h4_trainer import H4BiasTrainer  # noqa: E402


def _write_synthetic_csv(path: Path, n: int = 150) -> None:
    """Write a minimal synthetic OHLCV CSV for trainer smoke tests."""
    rng = np.random.default_rng(seed=42)
    close = 2000.0 + np.cumsum(rng.normal(0, 5, n))
    df = pd.DataFrame({
        "open":   close - rng.uniform(0.5, 2.0, n),
        "high":   close + rng.uniform(0.5, 3.0, n),
        "low":    close - rng.uniform(0.5, 3.0, n),
        "close":  close,
        "volume": rng.uniform(500, 2000, n),
    })
    df.to_csv(path, index=False)


class TestH4BiasTrainer:
    """Smoke tests for H4BiasTrainer.train() — use minimal epochs to stay fast."""

    @pytest.fixture(autouse=True)
    def _require_tf(self) -> None:
        pytest.importorskip("tensorflow", reason="TensorFlow not installed — skipping T013 tests")

    def test_trainer_writes_keras_model_file(self, tmp_path: Path) -> None:
        csv = tmp_path / "XAUUSD_H4.csv"
        _write_synthetic_csv(csv, n=150)
        trainer = H4BiasTrainer(lookback_bars=32, epochs=3)
        result = trainer.train(csv_path=csv, output_dir=tmp_path)
        assert result.model_path.exists(), f".keras file not found at {result.model_path}"
        assert result.model_path.suffix == ".keras"

    def test_trainer_writes_columns_json(self, tmp_path: Path) -> None:
        csv = tmp_path / "XAUUSD_H4.csv"
        _write_synthetic_csv(csv, n=150)
        trainer = H4BiasTrainer(lookback_bars=32, epochs=3)
        result = trainer.train(csv_path=csv, output_dir=tmp_path)
        assert result.columns_path.exists(), f".json file not found at {result.columns_path}"
        manifest = json.loads(result.columns_path.read_text())
        assert "feature_columns" in manifest
        assert "scaler_min" in manifest
        assert "scaler_scale" in manifest
        assert manifest["class_map"] == {"0": "BULLISH", "1": "BEARISH", "2": "NEUTRAL"}

    def test_trainer_val_accuracy_above_random_chance(self, tmp_path: Path) -> None:
        """val_accuracy must exceed 0.33 (above 3-class random baseline)."""
        csv = tmp_path / "XAUUSD_H4.csv"
        _write_synthetic_csv(csv, n=150)
        trainer = H4BiasTrainer(lookback_bars=32, epochs=3)
        result = trainer.train(csv_path=csv, output_dir=tmp_path)
        assert result.val_accuracy > 0.33, (
            f"val_accuracy {result.val_accuracy:.4f} must be > 0.33 (3-class random baseline)"
        )

    def test_trainer_n_training_samples_positive(self, tmp_path: Path) -> None:
        csv = tmp_path / "XAUUSD_H4.csv"
        _write_synthetic_csv(csv, n=150)
        trainer = H4BiasTrainer(lookback_bars=32, epochs=3)
        result = trainer.train(csv_path=csv, output_dir=tmp_path)
        assert result.n_training_samples > 0, "n_training_samples must be positive"

    def test_trainer_raises_on_short_csv(self, tmp_path: Path) -> None:
        """FR-009: CSV with < 100 rows must raise ValueError before any model work."""
        csv = tmp_path / "short.csv"
        _write_synthetic_csv(csv, n=50)
        trainer = H4BiasTrainer(lookback_bars=32, epochs=1)
        with pytest.raises(ValueError):
            trainer.train(csv_path=csv, output_dir=tmp_path)

    def test_trainer_train_result_fields(self, tmp_path: Path) -> None:
        """TrainResult must have all 7 fields populated."""
        csv = tmp_path / "XAUUSD_H4.csv"
        _write_synthetic_csv(csv, n=150)
        trainer = H4BiasTrainer(lookback_bars=32, epochs=3)
        result = trainer.train(csv_path=csv, output_dir=tmp_path)
        assert isinstance(result, TrainResult)
        assert isinstance(result.val_accuracy, float)
        assert isinstance(result.per_class_precision, dict)
        assert isinstance(result.per_class_recall, dict)
        assert result.elapsed_seconds >= 0.0
        assert set(result.per_class_precision.keys()) == {"BULLISH", "BEARISH", "NEUTRAL"}

    def test_build_model_returns_compiled_sequential(self) -> None:
        trainer = H4BiasTrainer(lookback_bars=64)
        model = trainer.build_model()
        assert model is not None
        # 4 layers: LSTM(64), LSTM(32), Dense(16), Dense(3)
        assert len(model.layers) == 4
        assert model.loss is not None  # compiled


# ---------------------------------------------------------------------------
# Non-TF tests — H4BiasTrainer.__init__, _print_result_table, main()
# These do not require TensorFlow and cover the CLI / dataclass surface.
# ---------------------------------------------------------------------------

from unittest.mock import patch  # noqa: E402

from src.ml.lstm_h4_trainer import _print_result_table, main  # noqa: E402


def _make_train_result(tmp_path: Path, val_accuracy: float = 0.70) -> TrainResult:
    return TrainResult(
        val_accuracy=val_accuracy,
        per_class_precision={"BULLISH": 0.71, "BEARISH": 0.69, "NEUTRAL": 0.70},
        per_class_recall={"BULLISH": 0.68, "BEARISH": 0.72, "NEUTRAL": 0.70},
        n_training_samples=500,
        model_path=tmp_path / "lstm_h4_bias.keras",
        columns_path=tmp_path / "lstm_h4_bias_columns.json",
        elapsed_seconds=15.3,
    )


class TestH4BiasTrainerInit:
    """H4BiasTrainer.__init__ stores params without requiring TensorFlow."""

    def test_default_params(self) -> None:
        trainer = H4BiasTrainer()
        assert trainer.lookback_bars == 64
        assert trainer.epochs == 50

    def test_custom_params(self) -> None:
        trainer = H4BiasTrainer(lookback_bars=32, epochs=5)
        assert trainer.lookback_bars == 32
        assert trainer.epochs == 5


class TestPrintResultTable:
    """_print_result_table() renders all metric fields — no TF required."""

    def test_prints_val_accuracy(self, tmp_path: Path, capsys) -> None:
        _print_result_table(_make_train_result(tmp_path, val_accuracy=0.72))
        out = capsys.readouterr().out
        assert "0.7200" in out

    def test_prints_all_class_names(self, tmp_path: Path, capsys) -> None:
        _print_result_table(_make_train_result(tmp_path))
        out = capsys.readouterr().out
        assert "BULLISH" in out
        assert "BEARISH" in out
        assert "NEUTRAL" in out

    def test_prints_elapsed_seconds(self, tmp_path: Path, capsys) -> None:
        _print_result_table(_make_train_result(tmp_path))
        out = capsys.readouterr().out
        assert "15.3" in out


class TestMainCLI:
    """main() CLI entry point — H4BiasTrainer.train() mocked to avoid TF."""

    def test_success_path_exits_normally(self, tmp_path: Path) -> None:
        """val_accuracy >= 0.55 → main() returns without raising SystemExit."""
        csv = tmp_path / "data.csv"
        csv.write_text("open,high,low,close,volume\n")
        result = _make_train_result(tmp_path, val_accuracy=0.70)

        with (
            patch("src.ml.lstm_h4_trainer.H4BiasTrainer.train", return_value=result),
            patch("sys.argv", ["lstm_h4_trainer", "--dataset", str(csv), "--out", str(tmp_path)]),
        ):
            main()  # must not raise

    def test_fail_path_exits_1_on_low_accuracy(self, tmp_path: Path) -> None:
        """val_accuracy < 0.55 (SC-002) → sys.exit(1) printed with FAIL banner."""
        csv = tmp_path / "data.csv"
        csv.write_text("open,high,low,close,volume\n")
        result = _make_train_result(tmp_path, val_accuracy=0.40)

        with (
            patch("src.ml.lstm_h4_trainer.H4BiasTrainer.train", return_value=result),
            patch("sys.argv", ["lstm_h4_trainer", "--dataset", str(csv), "--out", str(tmp_path)]),
            pytest.raises(SystemExit) as exc_info,
        ):
            main()

        assert exc_info.value.code == 1
