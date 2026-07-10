"""Unit tests for DailySummaryService (spec012 US3 — T021)."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.monitoring.daily_summary import DailySummaryService, _format_message
from src.monitoring.models import AlertEventType, DailySummary


# ── Helpers ───────────────────────────────────────────────────────────────────

def _config(enabled: bool = True) -> dict:
    return {"monitoring": {"whatsapp_enabled": enabled}}


def _mock_notifier() -> MagicMock:
    n = MagicMock()
    n.send.return_value = None
    return n


def _trade(date: str, pnl: float, action: str = "full_close") -> dict:
    return {
        "audit_id": "test-audit-id",
        "timestamp_utc": f"{date}T14:00:00",
        "action_type": action,
        "realised_pnl": pnl,
        "signal_id": "sig-001",
    }


def _write_trades(path: Path, entries: list) -> None:
    path.write_text(json.dumps(entries), encoding="utf-8")


# ── Test 1: JSON written even when notifier.send raises ──────────────────────

def test_json_written_when_notifier_fails(tmp_path, monkeypatch):
    """FR-019: daily_summary JSON must be written even if WhatsApp send fails."""
    monkeypatch.setattr("src.monitoring.daily_summary._SUMMARY_DIR", tmp_path)

    trades_file = tmp_path / "trades.json"
    _write_trades(trades_file, [_trade("2026-07-10", 50.0)])

    notifier = _mock_notifier()
    notifier.send.side_effect = RuntimeError("Twilio down")

    service = DailySummaryService(_config(enabled=True), notifier, trades_log_path=trades_file)
    summary = service.on_day_close("2026-07-10")

    out_file = tmp_path / "daily_summary_2026-07-10.json"
    assert out_file.exists(), "JSON must be written regardless of WhatsApp failure"
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["date"] == "2026-07-10"
    assert data["trades_taken"] == 1
    assert summary.trades_taken == 1


# ── Test 2: no-trades case → correct WhatsApp body ───────────────────────────

def test_no_trades_whatsapp_body(tmp_path, monkeypatch):
    """No trades today → WhatsApp message says 'No trades taken today'."""
    monkeypatch.setattr("src.monitoring.daily_summary._SUMMARY_DIR", tmp_path)

    trades_file = tmp_path / "trades.json"
    _write_trades(trades_file, [])

    notifier = _mock_notifier()
    service = DailySummaryService(_config(enabled=True), notifier, trades_log_path=trades_file)
    summary = service.on_day_close("2026-07-10")

    assert summary.trades_taken == 0
    notifier.send.assert_called_once()
    event = notifier.send.call_args[0][0]
    assert "No trades" in event.message_body


# ── Test 3: win_rate_pct correct for 2 wins + 1 loss ─────────────────────────

def test_win_rate_calculation(tmp_path, monkeypatch):
    """2 wins, 1 loss → win_rate_pct == 66.7%; entries from other dates are excluded."""
    monkeypatch.setattr("src.monitoring.daily_summary._SUMMARY_DIR", tmp_path)

    trades_file = tmp_path / "trades.json"
    _write_trades(trades_file, [
        _trade("2026-07-10", 50.0, "full_close"),     # win
        _trade("2026-07-10", 30.0, "partial_close"),  # win
        _trade("2026-07-10", -20.0, "full_close"),    # loss
        _trade("2026-07-09", 100.0, "full_close"),    # different date — excluded
    ])

    service = DailySummaryService(_config(enabled=False), None, trades_log_path=trades_file)
    summary = service.on_day_close("2026-07-10")

    assert summary.trades_taken == 3
    assert summary.wins == 2
    assert summary.losses == 1
    assert summary.win_rate_pct == pytest.approx(66.7, abs=0.1)
    assert summary.daily_pnl_usd == pytest.approx(60.0, abs=0.01)


# ── Test 4: trades_log_path injected with fixture file ───────────────────────

def test_trades_log_path_injection(tmp_path, monkeypatch):
    """trades_log_path is fully injectable — no reliance on process working directory."""
    monkeypatch.setattr("src.monitoring.daily_summary._SUMMARY_DIR", tmp_path)

    trades_file = tmp_path / "custom_trades.json"
    _write_trades(trades_file, [_trade("2026-07-11", 75.0)])

    service = DailySummaryService(_config(enabled=False), None, trades_log_path=trades_file)
    summary = service.on_day_close("2026-07-11")

    assert summary.trades_taken == 1
    assert summary.wins == 1
    assert summary.losses == 0


# ── Test 5: AlertEventType.DAILY_SUMMARY sent to notifier ────────────────────

def test_daily_summary_alert_event_type(tmp_path, monkeypatch):
    """on_day_close() passes AlertEvent with DAILY_SUMMARY type to notifier.send()."""
    monkeypatch.setattr("src.monitoring.daily_summary._SUMMARY_DIR", tmp_path)

    trades_file = tmp_path / "trades.json"
    _write_trades(trades_file, [_trade("2026-07-10", 40.0)])

    notifier = _mock_notifier()
    service = DailySummaryService(_config(enabled=True), notifier, trades_log_path=trades_file)
    service.on_day_close("2026-07-10")

    notifier.send.assert_called_once()
    event = notifier.send.call_args[0][0]
    assert event.event_type == AlertEventType.DAILY_SUMMARY
    assert event.symbol == "XAUUSD"


# ── Test 6: whatsapp_enabled=false → notifier never called ───────────────────

def test_disabled_config_no_whatsapp_send(tmp_path, monkeypatch):
    """whatsapp_enabled=false → JSON is written but notifier.send() is never called."""
    monkeypatch.setattr("src.monitoring.daily_summary._SUMMARY_DIR", tmp_path)

    trades_file = tmp_path / "trades.json"
    _write_trades(trades_file, [_trade("2026-07-10", 20.0)])

    notifier = _mock_notifier()
    service = DailySummaryService(_config(enabled=False), notifier, trades_log_path=trades_file)
    service.on_day_close("2026-07-10")

    notifier.send.assert_not_called()
    assert (tmp_path / "daily_summary_2026-07-10.json").exists()


# ── Test 7: missing trades file → zero-trade summary written ─────────────────

def test_missing_trades_file_produces_empty_summary(tmp_path, monkeypatch):
    """If trades.json does not exist, a zero-trade summary is written without raising."""
    monkeypatch.setattr("src.monitoring.daily_summary._SUMMARY_DIR", tmp_path)

    service = DailySummaryService(
        _config(enabled=False),
        None,
        trades_log_path=tmp_path / "nonexistent.json",
    )
    summary = service.on_day_close("2026-07-10")

    assert summary.trades_taken == 0
    assert (tmp_path / "daily_summary_2026-07-10.json").exists()


# ── Test 8: FR-016 — message body is ASCII-only ───────────────────────────────

@pytest.mark.parametrize("trades_taken,expected_no_trades", [
    (0, True),
    (1, False),
])
def test_message_body_is_ascii_only(trades_taken, expected_no_trades):
    """FR-016: all daily summary message templates must be ASCII-encodable."""
    from datetime import datetime, timezone
    summary = DailySummary(
        date="2026-07-10",
        trades_taken=trades_taken,
        wins=trades_taken,
        losses=0,
        win_rate_pct=100.0 if trades_taken else 0.0,
        daily_pnl_usd=50.0 if trades_taken else 0.0,
        peak_drawdown_pct=1.5,
        sessions_active=[],
        regime_breakdown={},
        generated_at=datetime(2026, 7, 10, 21, 0, 0, tzinfo=timezone.utc),
    )
    body = _format_message(summary)
    try:
        body.encode("ascii")
    except UnicodeEncodeError as exc:
        pytest.fail(f"Non-ASCII character in daily summary message: {exc}\nBody: {body!r}")
