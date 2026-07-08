"""Unit tests for ml_dataset_builder — spec010 T008."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from src.backtest.ml_dataset_builder import build_ml_dataset


# ── helpers ──────────────────────────────────────────────────────────────────

def _write_signals_jsonl(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")


def _write_trades_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("signal_id,exit_type\n", encoding="utf-8")
        return
    fields = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _base_signal(signal_id: str, trade_placed: bool = True) -> dict:
    return {
        "signal_id": signal_id,
        "timestamp": "2024-01-01T10:00:00",
        "confidence": 0.75,
        "h4_bias_strength": 0.6,
        "h4_bias": "BULLISH",
        "volatility_regime": "NORMAL",
        "session_label": "LONDON",
        "atr_h1_current": 1.5,
        "atr_d1": 3.0,
        "spread_ratio": 0.4,
        "fvg_present": 1,
        "ob_present": 1,
        "liq_sweep_present": 0,
        "hour_of_day": 10,
        "day_of_week": 0,
        "direction": "LONG",
        "trade_placed": trade_placed,
    }


# ── tests ────────────────────────────────────────────────────────────────────

def test_label_win_for_tp1_exit(tmp_path):
    sig_path  = tmp_path / "signals.jsonl"
    trd_path  = tmp_path / "trades.csv"
    out_path  = tmp_path / "ml_dataset.csv"

    _write_signals_jsonl(sig_path, [_base_signal("sid-001")])
    _write_trades_csv(trd_path, [{"signal_id": "sid-001", "exit_type": "TP1"}])

    build_ml_dataset(sig_path, trd_path, out_path)

    rows = list(csv.DictReader(out_path.open(encoding="utf-8")))
    assert len(rows) == 1
    assert int(rows[0]["label"]) == 1


def test_label_win_for_tp2_exit(tmp_path):
    sig_path  = tmp_path / "signals.jsonl"
    trd_path  = tmp_path / "trades.csv"
    out_path  = tmp_path / "ml_dataset.csv"

    _write_signals_jsonl(sig_path, [_base_signal("sid-002")])
    _write_trades_csv(trd_path, [{"signal_id": "sid-002", "exit_type": "TP2"}])

    build_ml_dataset(sig_path, trd_path, out_path)

    rows = list(csv.DictReader(out_path.open(encoding="utf-8")))
    assert int(rows[0]["label"]) == 1


def test_label_loss_for_sl_exit(tmp_path):
    sig_path  = tmp_path / "signals.jsonl"
    trd_path  = tmp_path / "trades.csv"
    out_path  = tmp_path / "ml_dataset.csv"

    _write_signals_jsonl(sig_path, [_base_signal("sid-003")])
    _write_trades_csv(trd_path, [{"signal_id": "sid-003", "exit_type": "SL"}])

    build_ml_dataset(sig_path, trd_path, out_path)

    rows = list(csv.DictReader(out_path.open(encoding="utf-8")))
    assert int(rows[0]["label"]) == 0


def test_excludes_trade_not_placed(tmp_path):
    sig_path  = tmp_path / "signals.jsonl"
    trd_path  = tmp_path / "trades.csv"
    out_path  = tmp_path / "ml_dataset.csv"

    # Signal has trade_placed=False — should be excluded even if outcome exists
    _write_signals_jsonl(sig_path, [_base_signal("sid-004", trade_placed=False)])
    _write_trades_csv(trd_path, [{"signal_id": "sid-004", "exit_type": "TP1"}])

    count = build_ml_dataset(sig_path, trd_path, out_path)

    assert count == 0
    assert not out_path.exists()


def test_excludes_signal_without_trade_record(tmp_path):
    sig_path  = tmp_path / "signals.jsonl"
    trd_path  = tmp_path / "trades.csv"
    out_path  = tmp_path / "ml_dataset.csv"

    # Signal placed a trade but position still open at backtest end — no trade record
    _write_signals_jsonl(sig_path, [_base_signal("sid-005")])
    _write_trades_csv(trd_path, [])  # empty trades

    count = build_ml_dataset(sig_path, trd_path, out_path)

    assert count == 0
    assert not out_path.exists()


def test_returns_row_count(tmp_path):
    sig_path  = tmp_path / "signals.jsonl"
    trd_path  = tmp_path / "trades.csv"
    out_path  = tmp_path / "ml_dataset.csv"

    signals = [_base_signal(f"sid-{i:03d}") for i in range(5)]
    trades  = [{"signal_id": f"sid-{i:03d}", "exit_type": "TP1"} for i in range(5)]

    _write_signals_jsonl(sig_path, signals)
    _write_trades_csv(trd_path, trades)

    count = build_ml_dataset(sig_path, trd_path, out_path)

    assert count == 5


def test_creates_output_file(tmp_path):
    sig_path  = tmp_path / "signals.jsonl"
    trd_path  = tmp_path / "trades.csv"
    out_path  = tmp_path / "ml_dataset.csv"

    _write_signals_jsonl(sig_path, [_base_signal("sid-006")])
    _write_trades_csv(trd_path, [{"signal_id": "sid-006", "exit_type": "SL"}])

    build_ml_dataset(sig_path, trd_path, out_path)

    assert out_path.exists()
    assert out_path.stat().st_size > 0
