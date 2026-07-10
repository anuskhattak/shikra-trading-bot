"""
LSTM H4 Bias Trainer — feature engineering, labeling, and model training.

This module is intentionally free of TensorFlow imports at module level so that
FeatureBuilder and LSTMLabeler can be imported (e.g. by tests) without requiring
TensorFlow to be installed. TensorFlow is imported lazily inside H4BiasTrainer.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from loguru import logger
from sklearn.metrics import precision_score, recall_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import MinMaxScaler

_EPSILON = 1e-8

FEATURE_COLUMNS = [
    "returns",
    "log_returns",
    "hl_ratio",
    "body_ratio",
    "upper_wick",
    "lower_wick",
    "volume_delta",
]

_LABEL_HORIZON_DEFAULT = 4  # bars ahead used for forward-looking labeling


# ---------------------------------------------------------------------------
# TrainResult dataclass
# ---------------------------------------------------------------------------

@dataclass
class TrainResult:
    """Summary returned by H4BiasTrainer.train() after a completed training run."""
    val_accuracy: float
    per_class_precision: dict[str, float]
    per_class_recall: dict[str, float]
    n_training_samples: int
    model_path: Path
    columns_path: Path
    elapsed_seconds: float


# ---------------------------------------------------------------------------
# FeatureBuilder
# ---------------------------------------------------------------------------

class FeatureBuilder:
    """Converts a raw OHLCV DataFrame into a (n_bars, 7) scale-invariant feature matrix.

    All features are ratio-based so the matrix is price-scale-invariant — the model
    does not need retraining as gold price levels change over time.

    Expected input columns: open, high, low, close, volume (case-sensitive).
    The first row carries NaN for difference-based features (returns, log_returns,
    volume_delta); callers responsible for training must drop it before use.
    """

    @staticmethod
    def build(df: pd.DataFrame) -> np.ndarray:
        """Build the (n_bars, 7) feature matrix from an OHLCV DataFrame.

        Args:
            df: DataFrame with columns [open, high, low, close, volume],
                ordered oldest-first.

        Returns:
            np.ndarray of shape (n_bars, 7) with columns in FEATURE_COLUMNS order.
            Row 0 contains NaN for difference-based features.
        """
        o = df["open"].to_numpy(dtype=float)
        h = df["high"].to_numpy(dtype=float)
        l = df["low"].to_numpy(dtype=float)
        c = df["close"].to_numpy(dtype=float)
        v = df["volume"].to_numpy(dtype=float)

        hl_range = h - l  # (high - low) per bar

        # Bar-over-bar price return: (close[t] - close[t-1]) / close[t-1]
        returns = np.empty(len(c))
        returns[0] = np.nan
        returns[1:] = (c[1:] - c[:-1]) / (np.abs(c[:-1]) + _EPSILON)

        # Log return: log(close[t] / close[t-1])
        log_returns = np.empty(len(c))
        log_returns[0] = np.nan
        log_returns[1:] = np.log((c[1:] + _EPSILON) / (c[:-1] + _EPSILON))

        # High-low range relative to close — captures bar volatility
        hl_ratio = hl_range / (np.abs(c) + _EPSILON)

        # Candle body fraction of range — conviction of directional move
        body_ratio = np.abs(c - o) / (hl_range + _EPSILON)

        # Upper wick fraction — rejection above close/open
        upper_wick = (h - np.maximum(o, c)) / (hl_range + _EPSILON)

        # Lower wick fraction — rejection below close/open
        lower_wick = (np.minimum(o, c) - l) / (hl_range + _EPSILON)

        # Volume bar-over-bar change
        volume_delta = np.empty(len(v))
        volume_delta[0] = np.nan
        volume_delta[1:] = (v[1:] - v[:-1]) / (np.abs(v[:-1]) + _EPSILON)

        return np.column_stack([
            returns,
            log_returns,
            hl_ratio,
            body_ratio,
            upper_wick,
            lower_wick,
            volume_delta,
        ])


# ---------------------------------------------------------------------------
# LSTMLabeler
# ---------------------------------------------------------------------------

class LSTMLabeler:
    """Generates forward-looking directional labels for LSTM training.

    Labels each bar as BULLISH (0), BEARISH (1), or NEUTRAL (2) based on
    whether the close price moves by more than an ATR-derived threshold over
    the next `horizon` bars.

    Training class 2 = NEUTRAL; maps to Bias.RANGING at inference — do not
    use string 'neutral' in runtime code.
    """

    @staticmethod
    def label(
        df: pd.DataFrame,
        horizon: int = _LABEL_HORIZON_DEFAULT,
        atr_multiplier: float = 0.5,
    ) -> pd.Series:
        """Label each bar with its horizon-bar-ahead directional outcome.

        Args:
            df: OHLCV DataFrame with at least 100 rows, ordered oldest-first.
            horizon: Number of bars ahead to measure future return.
            atr_multiplier: Threshold = atr_multiplier × mean(high - low) over
                the trailing 20 bars. Default 0.5 adapts threshold to volatility.

        Returns:
            pd.Series of int (0=BULLISH, 1=BEARISH, 2=NEUTRAL), same index as df.
            Last `horizon` rows are NaN — no future data available for labeling.

        Raises:
            ValueError: When input DataFrame has fewer than 100 rows (FR-009).
        """
        if len(df) < 100:
            raise ValueError(
                f"LSTMLabeler requires at least 100 bars for reliable labeling; "
                f"got {len(df)}. Provide a longer history."
            )

        h = df["high"].to_numpy(dtype=float)
        l = df["low"].to_numpy(dtype=float)
        c = df["close"].to_numpy(dtype=float)
        n = len(c)

        labels = np.full(n, np.nan)

        for t in range(n - horizon):
            # ATR threshold: 0.5 × mean(high - low) over trailing 20 bars (adapts to volatility)
            start = max(0, t - 19)  # up to 20 bars including t
            atr = atr_multiplier * float(np.mean(h[start : t + 1] - l[start : t + 1]))

            future_return = c[t + horizon] - c[t]

            if future_return > atr:
                labels[t] = 0  # BULLISH
            elif future_return < -atr:
                labels[t] = 1  # BEARISH
            else:
                labels[t] = 2  # NEUTRAL
            # Training class 2 = NEUTRAL; maps to Bias.RANGING at inference — do not use string 'neutral' in runtime code

        return pd.Series(labels, index=df.index)


# ---------------------------------------------------------------------------
# create_sequences helper
# ---------------------------------------------------------------------------

def create_sequences(
    features: np.ndarray,
    labels: np.ndarray,
    window: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Create sliding-window sequences for LSTM training.

    Args:
        features: (n_bars, 7) feature matrix, NaN-free.
        labels: (n_bars,) integer label array, NaN-free and aligned with features.
        window: Number of consecutive bars per sequence.

    Returns:
        X: np.ndarray of shape (N, window, 7) — 3-D LSTM input tensor.
        y: np.ndarray of shape (N,) — integer class labels.
        N == len(features) - window (one valid sequence per starting position).
    """
    n = len(features)
    n_seq = n - window
    n_feat = features.shape[1]

    X = np.empty((n_seq, window, n_feat), dtype=np.float32)
    y = np.empty(n_seq, dtype=np.int32)

    for i in range(n_seq):
        X[i] = features[i : i + window]
        y[i] = labels[i + window]

    return X, y


# ---------------------------------------------------------------------------
# H4BiasTrainer
# ---------------------------------------------------------------------------

class H4BiasTrainer:
    """Trains a 2-layer LSTM to predict H4 directional bias on XAUUSD.

    TensorFlow is imported lazily inside build_model() so the class is
    importable in environments where TF is not installed (e.g. CI for
    FeatureBuilder and LSTMLabeler unit tests).

    Usage:
        trainer = H4BiasTrainer()
        result = trainer.train(
            csv_path=Path("data/historical/XAUUSD_H4.csv"),
            output_dir=Path("backtest/models"),
        )
    """

    def __init__(self, lookback_bars: int = 64, epochs: int = 50) -> None:
        self.lookback_bars = lookback_bars
        self.epochs = epochs

    def build_model(self):
        """Build the 2-layer LSTM Keras model for H4 bias classification.

        Architecture from research.md Decision 4: two stacked LSTM layers with
        dropout reduce overfitting on the ~4000-bar XAUUSD training window; the
        Dense(16) bottleneck adds non-linear recombination before the 3-class
        softmax head. Dropout rates (0.2 outer, 0.1 recurrent) follow the
        research recommendation for financial time-series.
        """
        # Lazy import — module stays importable without TensorFlow installed
        import tensorflow as tf

        model = tf.keras.Sequential([
            tf.keras.layers.LSTM(
                64,
                return_sequences=True,
                dropout=0.2,
                recurrent_dropout=0.1,
                input_shape=(self.lookback_bars, len(FEATURE_COLUMNS)),
            ),
            tf.keras.layers.LSTM(32, return_sequences=False, dropout=0.2),
            tf.keras.layers.Dense(16, activation="relu"),
            tf.keras.layers.Dense(3, activation="softmax"),
        ])
        model.compile(
            optimizer="adam",
            loss="sparse_categorical_crossentropy",
            metrics=["accuracy"],
        )
        return model

    def train(self, csv_path: Path, output_dir: Path) -> TrainResult:
        """End-to-end pipeline: CSV → features → labels → model → saved artifacts.

        Steps:
            1. Load CSV and validate ≥ 100 rows.
            2. LSTMLabeler.label() → forward 4-bar ATR-threshold labels.
            3. FeatureBuilder.build() → 7-column feature matrix.
            4. Drop row 0 (NaN diff features) and last horizon rows (unlabeled).
            5. create_sequences(window=lookback_bars) → (N, 64, 7) tensor.
            6. Stratified 80/20 split (fallback to random if class count < 2).
            7. MinMaxScaler fit on training portion only — prevents data leakage.
            8. model.fit(epochs=50, batch_size=32, validation_data=...).
            9. Per-class precision/recall on validation set.
            10. Save .keras model and .json columns manifest.

        Args:
            csv_path: Path to OHLCV CSV (columns: open, high, low, close, volume).
            output_dir: Directory for lstm_h4_bias.keras + lstm_h4_bias_columns.json.

        Returns:
            TrainResult with validation metrics, artifact paths, elapsed_seconds.

        Raises:
            ValueError: When CSV has < 100 rows.
        """
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        df = pd.read_csv(csv_path)
        logger.info(f"Loaded {len(df)} bars from {csv_path}")

        if len(df) < 100:
            raise ValueError(
                f"Training requires at least 100 bars; got {len(df)} from {csv_path}."
            )

        # Step 2–3: label and feature generation
        horizon = _LABEL_HORIZON_DEFAULT
        labels_series = LSTMLabeler.label(df, horizon=horizon)
        features_matrix = FeatureBuilder.build(df)

        # Step 4: drop row 0 (NaN diff features) + last horizon rows (no future data)
        valid_start = 1
        valid_end = len(df) - horizon
        features_valid = features_matrix[valid_start:valid_end]
        labels_valid = labels_series.iloc[valid_start:valid_end].to_numpy(dtype=np.int32)

        if len(features_valid) <= self.lookback_bars:
            raise ValueError(
                f"Not enough valid bars for sequences: need > {self.lookback_bars} "
                f"after NaN drop; got {len(features_valid)}."
            )

        # Step 5: sliding-window sequences
        X_raw, y_raw = create_sequences(features_valid, labels_valid, self.lookback_bars)

        # Step 6: stratified 80/20 split — fallback to random if any class < 2 samples
        try:
            X_train_raw, X_val_raw, y_train, y_val = train_test_split(
                X_raw, y_raw, test_size=0.2, stratify=y_raw, random_state=42
            )
        except ValueError:
            logger.warning(
                "Stratified split failed (class with < 2 samples); "
                "falling back to random split."
            )
            X_train_raw, X_val_raw, y_train, y_val = train_test_split(
                X_raw, y_raw, test_size=0.2, random_state=42
            )

        # Step 7: fit scaler on training data only to prevent leakage
        n_train, seq_len, n_feat = X_train_raw.shape
        scaler = MinMaxScaler()
        scaler.fit(X_train_raw.reshape(-1, n_feat))

        X_train = scaler.transform(
            X_train_raw.reshape(-1, n_feat)
        ).reshape(n_train, seq_len, n_feat).astype(np.float32)

        n_val = X_val_raw.shape[0]
        X_val = scaler.transform(
            X_val_raw.reshape(-1, n_feat)
        ).reshape(n_val, seq_len, n_feat).astype(np.float32)

        # Step 8: build and fit model
        model = self.build_model()
        t0 = time.perf_counter()
        model.fit(
            X_train, y_train,
            epochs=self.epochs,
            batch_size=32,
            validation_data=(X_val, y_val),
            verbose=0,
        )
        elapsed_seconds = time.perf_counter() - t0
        logger.info(f"model.fit completed in {elapsed_seconds:.1f}s")

        # Step 9: per-class evaluation on validation set
        y_pred = np.argmax(model.predict(X_val, verbose=0), axis=1)
        val_accuracy = float(np.mean(y_pred == y_val))

        class_names = ["BULLISH", "BEARISH", "NEUTRAL"]
        labels_list = [0, 1, 2]
        per_class_precision = {
            class_names[i]: float(v)
            for i, v in enumerate(
                precision_score(y_val, y_pred, labels=labels_list, average=None, zero_division=0)
            )
        }
        per_class_recall = {
            class_names[i]: float(v)
            for i, v in enumerate(
                recall_score(y_val, y_pred, labels=labels_list, average=None, zero_division=0)
            )
        }

        # Step 10: save artifacts
        model_path = output_dir / "lstm_h4_bias.keras"
        columns_path = output_dir / "lstm_h4_bias_columns.json"

        model.save(str(model_path))
        logger.info(f"Model saved → {model_path}")

        manifest = {
            "feature_columns": FEATURE_COLUMNS,
            "lookback_bars": self.lookback_bars,
            "scaler_min": scaler.data_min_.tolist(),
            "scaler_scale": scaler.scale_.tolist(),
            "class_map": {"0": "BULLISH", "1": "BEARISH", "2": "NEUTRAL"},
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "n_training_bars": int(n_train),
            "val_accuracy": round(val_accuracy, 6),
        }
        with open(columns_path, "w") as fh:
            json.dump(manifest, fh, indent=2)
        logger.info(f"Columns manifest saved → {columns_path}")

        return TrainResult(
            val_accuracy=val_accuracy,
            per_class_precision=per_class_precision,
            per_class_recall=per_class_recall,
            n_training_samples=int(n_train),
            model_path=model_path,
            columns_path=columns_path,
            elapsed_seconds=elapsed_seconds,
        )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _print_result_table(result: TrainResult) -> None:
    print("\n" + "=" * 52)
    print("  LSTM H4 Bias Trainer — Results")
    print("=" * 52)
    print(f"  Val accuracy      : {result.val_accuracy:.4f}")
    print(f"  Training samples  : {result.n_training_samples}")
    print(f"  Elapsed (fit)     : {result.elapsed_seconds:.1f}s")
    print(f"  Model artifact    : {result.model_path}")
    print(f"  Columns manifest  : {result.columns_path}")
    print("\n  Per-class metrics:")
    print(f"  {'Class':<10} {'Precision':>10} {'Recall':>10}")
    print(f"  {'-'*10} {'-'*10} {'-'*10}")
    for cls in ["BULLISH", "BEARISH", "NEUTRAL"]:
        p = result.per_class_precision.get(cls, 0.0)
        r = result.per_class_recall.get(cls, 0.0)
        print(f"  {cls:<10} {p:>10.4f} {r:>10.4f}")
    print("=" * 52 + "\n")


def main() -> None:
    """CLI entry point — python -m src.ml.lstm_h4_trainer --dataset ... --out ..."""
    parser = argparse.ArgumentParser(
        description="Train LSTM H4 Bias Predictor on historical XAUUSD H4 OHLCV data."
    )
    parser.add_argument(
        "--dataset",
        required=True,
        type=Path,
        metavar="PATH",
        help="Path to OHLCV CSV (columns: open, high, low, close, volume).",
    )
    parser.add_argument(
        "--out",
        required=True,
        type=Path,
        metavar="DIR",
        help="Output directory for lstm_h4_bias.keras and lstm_h4_bias_columns.json.",
    )
    args = parser.parse_args()

    trainer = H4BiasTrainer()
    result = trainer.train(csv_path=args.dataset, output_dir=args.out)
    _print_result_table(result)

    # SC-002: val_accuracy must reach 0.55 before model is safe to deploy
    if result.val_accuracy < 0.55:
        print(
            f"FAIL: val_accuracy {result.val_accuracy:.4f} is below the 0.55 threshold "
            f"(SC-002). Do not deploy this model to live trading."
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
