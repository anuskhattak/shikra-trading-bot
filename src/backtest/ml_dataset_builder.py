"""ML dataset builder — joins signals JSONL with trades CSV to produce labeled training data.

No MetaTrader5 import anywhere in this file (spec010 FR-009).
Only signals where trade_placed=True AND a matching TradeRecord exists get a label.
Signals filtered out before trade placement are excluded — no outcome to label.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from loguru import logger

# Output CSV schema — 18 columns
_ML_COLUMNS = [
    "signal_id", "timestamp", "signal_score", "h4_bias_strength", "h4_bias",
    "volatility_regime", "session_label", "atr_h1", "atr_d1", "spread_ratio",
    "fvg_present", "ob_present", "liq_sweep_present", "hour_of_day", "day_of_week",
    "direction", "exit_type", "label",
]

# Exit types that count as a win
_WIN_EXITS = {"TP1", "TP2"}


def build_ml_dataset(
    signals_path: str | Path,
    trades_path: str | Path,
    output_path: str | Path,
) -> int:
    """Join signals JSONL with trades CSV and write a labeled ML dataset CSV.

    Returns the number of rows written. Returns 0 and writes no file when there
    are no joinable rows (signal_id present in both files with trade_placed=True).

    Args:
        signals_path: Path to signals_<ts>.jsonl produced by export_signals().
        trades_path:  Path to trades_<ts>.csv produced by _write_trades_csv().
        output_path:  Destination CSV path for the labeled dataset.
    """
    outcomes = _load_outcomes(trades_path)
    if not outcomes:
        logger.warning(f"No trade outcomes found in {trades_path} — skipping ML dataset build")
        return 0

    rows = _join_signals_with_outcomes(signals_path, outcomes)
    if not rows:
        logger.warning(f"No joinable signal+outcome rows found — skipping ML dataset build")
        return 0

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=_ML_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    logger.info(f"ML dataset: {len(rows)} labeled rows → {output_path}")
    return len(rows)


def _load_outcomes(trades_path: str | Path) -> dict[str, str]:
    """Read trades CSV and return {signal_id: exit_type} mapping."""
    outcomes: dict[str, str] = {}
    trades_path = Path(trades_path)
    if not trades_path.exists():
        logger.warning(f"Trades CSV not found: {trades_path}")
        return outcomes

    with trades_path.open(encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            sid = row.get("signal_id", "").strip()
            exit_type = row.get("exit_type", "").strip()
            if sid and exit_type:
                outcomes[sid] = exit_type

    return outcomes


def _join_signals_with_outcomes(
    signals_path: str | Path,
    outcomes: dict[str, str],
) -> list[dict]:
    """Read signals JSONL, filter to trade_placed=True rows, join with outcomes.

    Skips signals where trade_placed=False (no outcome to label).
    Skips signals with no matching entry in outcomes (position still open at backtest end).
    Silently skips malformed JSONL lines.
    """
    rows: list[dict] = []
    signals_path = Path(signals_path)
    if not signals_path.exists():
        logger.warning(f"Signals JSONL not found: {signals_path}")
        return rows

    with signals_path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                sig = json.loads(line)
            except json.JSONDecodeError:
                continue  # silently skip malformed lines

            # Only label signals that resulted in a placed trade
            if not sig.get("trade_placed", False):
                continue

            sid = sig.get("signal_id", "")
            exit_type = outcomes.get(sid)
            if exit_type is None:
                continue  # no matching trade outcome (position open at backtest end)

            label = 1 if exit_type in _WIN_EXITS else 0
            rows.append({
                "signal_id":         sid,
                "timestamp":         sig.get("timestamp"),
                # JSONL uses "confidence"; dataset uses "signal_score"
                "signal_score":      sig.get("confidence"),
                "h4_bias_strength":  sig.get("h4_bias_strength"),
                "h4_bias":           sig.get("h4_bias"),
                "volatility_regime": sig.get("volatility_regime"),
                "session_label":     sig.get("session_label"),
                # JSONL uses "atr_h1_current"; dataset uses "atr_h1"
                "atr_h1":            sig.get("atr_h1_current"),
                "atr_d1":            sig.get("atr_d1"),
                "spread_ratio":      sig.get("spread_ratio"),
                "fvg_present":       sig.get("fvg_present"),
                "ob_present":        sig.get("ob_present"),
                "liq_sweep_present": sig.get("liq_sweep_present"),
                "hour_of_day":       sig.get("hour_of_day"),
                "day_of_week":       sig.get("day_of_week"),
                "direction":         sig.get("direction"),
                "exit_type":         exit_type,
                "label":             label,
            })

    return rows
