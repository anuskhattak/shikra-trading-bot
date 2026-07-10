"""LSTM H4 Bias Evaluator — side-by-side LSTM vs rule-based comparison (spec011 US4 T025).

CLI usage:
    python -m src.ml.lstm_h4_evaluator --dataset data/historical/XAUUSD_H4.csv

Loads H4 CSV, runs both LSTMBiasPredictor and H4BiasService on a rolling sliding window,
compares each engine's predictions against LSTMLabeler ground-truth labels, and prints a
Markdown comparison table.  If LSTM accuracy < rule-based accuracy the script prints a
"do not switch to replace mode" warning.

Exit code 0 always — this is an evaluation/reporting script, not a quality gate.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
from loguru import logger

from src.analysis.h4_bias import H4BiasService
from src.analysis.models import OHLCVBar
from src.engine.models import Bias
from src.ml.lstm_h4_trainer import LSTMLabeler

# Integer label mapping shared by LSTMLabeler (train) and Bias enum (inference)
_BIAS_TO_LABEL: dict[Bias, int] = {
    Bias.BULLISH: 0,
    Bias.BEARISH: 1,
    Bias.RANGING: 2,
}

_LABEL_NAMES: dict[int, str] = {0: "BULLISH", 1: "BEARISH", 2: "RANGING"}

_DEFAULT_CONFIG: dict = {
    "analysis": {
        "h4_bias": {
            "lstm_enabled": True,
            "lstm_mode": "replace",
            "lstm_lookback_bars": 64,
            "lstm_confidence_threshold": 0.55,
            "lookback_bars": 20,
            "fractal_n": 2,
            "bullish_strength_threshold": 0.60,
            "bearish_strength_threshold": 0.60,
        }
    },
    "ml": {"model_path": "backtest/models"},
}


# ---------------------------------------------------------------------------
# CSV loading
# ---------------------------------------------------------------------------

def _load_csv(path: Path) -> tuple[pd.DataFrame, list[OHLCVBar]]:
    """Read OHLCV CSV; return normalised DataFrame and OHLCVBar list.

    Accepts any case for column names. A timestamp column (any name containing
    "time" or "date") is parsed to UTC; synthetic timestamps are used if absent.
    """
    df = pd.read_csv(path)
    df.columns = [c.lower().strip() for c in df.columns]

    required = {"open", "high", "low", "close", "volume"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"CSV {path} is missing required columns: {missing}")

    time_col = next(
        (c for c in df.columns if "time" in c or "date" in c),
        None,
    )
    if time_col and time_col not in required:
        df["bar_ts"] = pd.to_datetime(df[time_col], utc=True, errors="coerce")
    else:
        df["bar_ts"] = pd.date_range(
            start="2020-01-01", periods=len(df), freq="4h", tz="UTC"
        )

    bars: list[OHLCVBar] = [
        OHLCVBar(
            open=float(r.open),
            high=float(r.high),
            low=float(r.low),
            close=float(r.close),
            volume=float(r.volume),
            timestamp=r.bar_ts,
        )
        for r in df.itertuples()
    ]
    return df, bars


# ---------------------------------------------------------------------------
# Metric computation
# ---------------------------------------------------------------------------

def _compute_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    """Return accuracy and per-class precision/recall dicts."""
    from sklearn.metrics import accuracy_score, precision_score, recall_score

    accuracy = float(accuracy_score(y_true, y_pred))
    prec = precision_score(
        y_true, y_pred, labels=[0, 1, 2], average=None, zero_division=0
    )
    rec = recall_score(
        y_true, y_pred, labels=[0, 1, 2], average=None, zero_division=0
    )
    return {
        "accuracy": accuracy,
        "precision": {_LABEL_NAMES[i]: float(prec[i]) for i in range(3)},
        "recall": {_LABEL_NAMES[i]: float(rec[i]) for i in range(3)},
    }


# ---------------------------------------------------------------------------
# Report printing
# ---------------------------------------------------------------------------

def _fmt(metrics: Optional[dict], key: str) -> str:
    if metrics is None:
        return "N/A      "
    val: object = metrics
    for part in key.split("."):
        val = val[part]  # type: ignore[index]
    return f"{val:.3f}"


def _print_report(
    lstm_metrics: Optional[dict],
    rule_metrics: dict,
    n_eval: int,
) -> None:
    lstm_col = "LSTM Predictor" if lstm_metrics else "LSTM (unavailable)"

    rows: list[tuple[str, str]] = [
        ("Accuracy",          "accuracy"),
        ("BULLISH Precision", "precision.BULLISH"),
        ("BULLISH Recall",    "recall.BULLISH"),
        ("BEARISH Precision", "precision.BEARISH"),
        ("BEARISH Recall",    "recall.BEARISH"),
        ("RANGING Precision", "precision.RANGING"),
        ("RANGING Recall",    "recall.RANGING"),
    ]

    print(f"\n## H4 Bias Engine Comparison — {n_eval} evaluation bars\n")
    print(f"| {'Metric':<20} | {lstm_col:<18} | {'Rule Engine (H4BiasService)':<28} |")
    print(f"|{'-' * 22}|{'-' * 20}|{'-' * 30}|")
    for label, key in rows:
        print(
            f"| {label:<20} | {_fmt(lstm_metrics, key):<18} | {_fmt(rule_metrics, key):<28} |"
        )
    print()


# ---------------------------------------------------------------------------
# Core evaluation loop
# ---------------------------------------------------------------------------

def evaluate(dataset: Path, config: dict) -> None:
    """Rolling-window evaluation of both H4 bias engines against ground truth."""
    df, bars = _load_csv(dataset)
    n_total = len(bars)

    if n_total < 100:
        print(
            f"ERROR: Dataset too small ({n_total} bars). Minimum 100 required.",
            file=sys.stderr,
        )
        sys.exit(1)

    print(f"Loaded {n_total} bars from {dataset}")

    # Ground-truth labels (last `horizon=4` rows are NaN — no forward return available)
    labels_series: pd.Series = LSTMLabeler.label(df)

    # Build engines — LSTM may be absent (model not trained yet or TF unavailable)
    from src.ml.lstm_h4_bias import LSTMBiasPredictor

    lstm_predictor: Optional[LSTMBiasPredictor] = None
    try:
        lstm_predictor = LSTMBiasPredictor.from_config(config)
        if lstm_predictor is None:
            print(
                "WARNING: LSTMBiasPredictor unavailable "
                "(lstm_enabled=false or model file absent)."
            )
    except Exception as exc:
        print(f"WARNING: LSTMBiasPredictor failed to load — {exc}")

    rule_engine = H4BiasService(config)

    h4_lookback = int(config["analysis"]["h4_bias"]["lookback_bars"])
    lstm_lookback = int(config["analysis"]["h4_bias"].get("lstm_lookback_bars", 64))
    # Sliding window must satisfy both engines' minimum bar requirement
    window_size = max(h4_lookback, lstm_lookback) * 2

    start_t = window_size
    if start_t >= n_total:
        print(
            f"ERROR: Dataset has only {n_total} bars; need at least {start_t + 1} "
            f"to satisfy both engine lookbacks.",
            file=sys.stderr,
        )
        sys.exit(1)

    print(f"Evaluating from bar {start_t} to {n_total - 1} "
          f"(window_size={window_size}) ...")

    lstm_preds: list[int] = []
    rule_preds: list[int] = []
    truths: list[int] = []

    for t in range(start_t, n_total):
        gt = labels_series.iloc[t]
        if pd.isna(gt):
            continue  # last `horizon` bars lack a forward label

        # Feed a fixed-size sliding window — both engines use only recent bars
        window = bars[max(0, t - window_size + 1) : t + 1]

        rule_result = rule_engine.refresh(window)
        rule_preds.append(_BIAS_TO_LABEL[rule_result.bias])

        if lstm_predictor is not None:
            lstm_result = lstm_predictor.refresh(window)
            lstm_preds.append(_BIAS_TO_LABEL[lstm_result.bias])

        truths.append(int(gt))

    n_eval = len(truths)
    if n_eval == 0:
        print("ERROR: No labelled evaluation samples found.", file=sys.stderr)
        sys.exit(1)

    y_true = np.array(truths)
    rule_metrics = _compute_metrics(y_true, np.array(rule_preds))
    lstm_metrics = (
        _compute_metrics(y_true, np.array(lstm_preds)) if lstm_preds else None
    )

    _print_report(lstm_metrics, rule_metrics, n_eval)

    # Recommendation
    if lstm_metrics is not None:
        if lstm_metrics["accuracy"] < rule_metrics["accuracy"]:
            print(
                "WARNING: LSTM underperforms rule engine — do not switch to replace mode"
            )
        else:
            delta = lstm_metrics["accuracy"] - rule_metrics["accuracy"]
            print(
                f"OK: LSTM outperforms rule engine by {delta:.3f} accuracy — "
                "replace mode may be appropriate after manual review"
            )
    else:
        print("WARNING: LSTM model not available — rule engine results shown only")


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Side-by-side evaluation of LSTM vs rule-based H4 bias engines "
            "on historical H4 data (spec011 US4)."
        )
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        required=True,
        help="Path to XAUUSD H4 CSV file (columns: open, high, low, close, volume).",
    )
    parser.add_argument(
        "--model-dir",
        type=Path,
        default=Path("backtest/models"),
        help="Directory containing lstm_h4_bias.keras and lstm_h4_bias_columns.json.",
    )
    args = parser.parse_args()

    config = {
        "analysis": _DEFAULT_CONFIG["analysis"],
        "ml": {"model_path": str(args.model_dir)},
    }

    evaluate(args.dataset, config)


if __name__ == "__main__":
    main()
