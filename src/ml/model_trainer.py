"""XGBoost signal quality classifier training script.

Usage:
    python -m src.ml.model_trainer
    python -m src.ml.model_trainer --dataset backtest/results/ml_dataset_*.csv --out backtest/models/

Reads one or more ml_dataset_<ts>.csv files, trains an XGBClassifier,
evaluates on a held-out 20% test split, and writes:
    backtest/models/signal_filter.joblib
    backtest/models/feature_columns.json

No MetaTrader5 import anywhere in this file (spec010 FR-009).
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from pathlib import Path

from loguru import logger

# Columns to drop before training (non-feature metadata)
_DROP_COLS = ["signal_id", "timestamp", "exit_type", "label"]

# Categoricals that need one-hot encoding — must match signal_filter.py
_CAT_FEATURES = ["h4_bias", "volatility_regime", "session_label", "direction"]


def load_datasets(paths: list[str]) -> "pd.DataFrame":
    """Load and concatenate all CSV files matched by the given path list."""
    import pandas as pd

    frames = []
    for p in paths:
        try:
            df = pd.read_csv(p)
            logger.info(f"Loaded {len(df)} rows from {p}")
            frames.append(df)
        except Exception as exc:
            logger.warning(f"Could not load {p}: {exc!r}")

    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def prepare_features(df: "pd.DataFrame") -> tuple["pd.DataFrame", "pd.Series", list[str]]:
    """One-hot encode categoricals, drop metadata columns, fill NaN with column median.

    Returns (X, y, feature_columns) where feature_columns is the ordered list saved
    to feature_columns.json so inference can reindex to the same shape.
    """
    import pandas as pd

    df = df.copy()
    y = df["label"].astype(int)

    # Drop metadata and target before encoding
    feature_df = df.drop(columns=[c for c in _DROP_COLS if c in df.columns], errors="ignore")

    # One-hot encode categoricals
    cats_present = [c for c in _CAT_FEATURES if c in feature_df.columns]
    feature_df = pd.get_dummies(feature_df, columns=cats_present)

    # Fill remaining NaN with column median (handles missing ATR values)
    for col in feature_df.columns:
        if feature_df[col].isna().any():
            feature_df[col] = feature_df[col].fillna(feature_df[col].median())

    feature_columns = list(feature_df.columns)
    return feature_df, y, feature_columns


def train(X_train: "pd.DataFrame", y_train: "pd.Series") -> "XGBClassifier":
    """Train XGBoost classifier with conservative hyperparameters for small datasets."""
    from xgboost import XGBClassifier

    # Conservative params suitable for < 5,000 rows; tune once more data is available
    model = XGBClassifier(
        n_estimators=200,
        max_depth=4,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        eval_metric="logloss",
        verbosity=0,
    )
    model.fit(X_train, y_train)
    return model


def evaluate(model: "XGBClassifier", X_test: "pd.DataFrame", y_test: "pd.Series") -> None:
    """Print precision, recall, F1 and full classification report to stdout."""
    from sklearn.metrics import classification_report

    y_pred = model.predict(X_test)
    report = classification_report(y_test, y_pred, target_names=["loss (0)", "win (1)"])
    print("\n── Classification Report ──────────────────────────")
    print(report)
    print("───────────────────────────────────────────────────\n")


def save_artifacts(
    model: "XGBClassifier",
    feature_columns: list[str],
    out_dir: str | Path,
) -> None:
    """Persist model and column list to out_dir."""
    import joblib

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    model_path = out_dir / "signal_filter.joblib"
    cols_path  = out_dir / "feature_columns.json"

    joblib.dump(model, model_path)
    cols_path.write_text(json.dumps(feature_columns), encoding="utf-8")

    logger.info(f"Model saved: {model_path}")
    logger.info(f"Feature columns saved: {cols_path}  ({len(feature_columns)} columns)")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train Shikra ML signal quality classifier")
    parser.add_argument(
        "--dataset",
        nargs="+",
        default=["backtest/results/ml_dataset_*.csv"],
        help="Glob pattern(s) for ML dataset CSV files",
    )
    parser.add_argument(
        "--out",
        default="backtest/models",
        help="Output directory for model artifacts",
    )
    return parser.parse_args()


def main() -> None:
    from sklearn.model_selection import train_test_split

    args = _parse_args()

    # Expand glob patterns
    paths: list[str] = []
    for pattern in args.dataset:
        matched = glob.glob(pattern)
        paths.extend(matched)

    if not paths:
        logger.error(f"No CSV files matched: {args.dataset}")
        sys.exit(1)

    df = load_datasets(paths)
    if df.empty:
        logger.error("All dataset files were empty or unreadable")
        sys.exit(1)

    logger.info(f"Total rows: {len(df)}  |  Class balance: {df['label'].value_counts().to_dict()}")

    X, y, feature_columns = prepare_features(df)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y if y.nunique() > 1 else None
    )
    logger.info(f"Train: {len(X_train)}  Test: {len(X_test)}")

    model = train(X_train, y_train)
    evaluate(model, X_test, y_test)
    save_artifacts(model, feature_columns, args.out)


if __name__ == "__main__":
    main()
