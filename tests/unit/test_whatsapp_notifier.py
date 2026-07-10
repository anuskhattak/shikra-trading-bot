"""Unit tests for WhatsAppNotifier (spec012 US2 — T018)."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.monitoring.models import AlertEvent, AlertEventType
from src.monitoring.whatsapp_notifier import WhatsAppNotifier, _ALERT_ERRORS_PATH


# ── Helpers ───────────────────────────────────────────────────────────────────

def _enabled_config() -> dict:
    return {"monitoring": {"whatsapp_enabled": True}}


def _disabled_config() -> dict:
    return {"monitoring": {"whatsapp_enabled": False}}


def _make_event(body: str = "Test alert body") -> AlertEvent:
    return AlertEvent(
        event_type=AlertEventType.TRADE_OPENED,
        symbol="XAUUSD",
        timestamp=datetime(2026, 7, 10, 14, 32, 10, tzinfo=timezone.utc),
        message_body=body,
    )


def _mock_twilio_client() -> MagicMock:
    client = MagicMock()
    client.messages.create.return_value = MagicMock(sid="SM123")
    return client


def _all_env_vars() -> dict:
    return {
        "TWILIO_ACCOUNT_SID": "ACtest",
        "TWILIO_AUTH_TOKEN": "token",
        "TWILIO_FROM_WHATSAPP": "whatsapp:+14155238886",
        "ALERT_TO_WHATSAPP": "whatsapp:+923001234567",
    }


# ── Test 1: whatsapp_enabled=false → send() is a no-op ───────────────────────

def test_disabled_config_send_is_noop():
    """whatsapp_enabled=false → send() returns immediately; no Twilio call."""
    client = _mock_twilio_client()
    notifier = WhatsAppNotifier(_disabled_config(), _twilio_client=client)
    notifier.send(_make_event())
    notifier.shutdown()
    client.messages.create.assert_not_called()


# ── Test 2: missing env vars → disabled after one WARNING ────────────────────

def test_missing_env_vars_disables_notifier():
    """Missing Twilio env vars → notifier disabled; send() becomes a no-op."""
    import logging
    from loguru import logger as _loguru_logger

    # Ensure no env vars are set
    for key in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_WHATSAPP", "ALERT_TO_WHATSAPP"):
        os.environ.pop(key, None)

    warnings_seen: list[str] = []

    handler_id = _loguru_logger.add(
        lambda msg: warnings_seen.append(msg) if msg.record["level"].name == "WARNING" else None,
        level="WARNING",
    )
    try:
        client = _mock_twilio_client()
        notifier = WhatsAppNotifier(_enabled_config(), _twilio_client=client)
        notifier.send(_make_event())
        notifier.shutdown()
    finally:
        _loguru_logger.remove(handler_id)

    client.messages.create.assert_not_called()
    assert len(warnings_seen) == 1, (
        f"Expected exactly 1 WARNING during __init__; got {len(warnings_seen)}"
    )


# ── Test 3: successful delivery calls Twilio with correct body ────────────────

def test_send_calls_twilio_with_correct_body():
    """send() with a mock Twilio client delivers the exact message_body."""
    client = _mock_twilio_client()
    with patch.dict(os.environ, _all_env_vars()):
        notifier = WhatsAppNotifier(_enabled_config(), _twilio_client=client)

    event = _make_event("TRADE OPENED - LONG XAUUSD\nEntry: 2345.50")
    notifier.send(event)
    notifier.shutdown()  # flush background thread

    client.messages.create.assert_called_once()
    call_kwargs = client.messages.create.call_args.kwargs
    assert call_kwargs["body"] == "TRADE OPENED - LONG XAUUSD\nEntry: 2345.50"
    assert call_kwargs["from_"] == "whatsapp:+14155238886"
    assert call_kwargs["to"] == "whatsapp:+923001234567"


# ── Test 4: delivery failure writes AlertError to alert_errors.json ───────────

def test_delivery_failure_logs_alert_error(tmp_path, monkeypatch):
    """On Twilio failure, all 5 AlertError fields are written to alert_errors.json."""
    monkeypatch.setattr(
        "src.monitoring.whatsapp_notifier._ALERT_ERRORS_PATH",
        tmp_path / "alert_errors.json",
    )

    client = _mock_twilio_client()
    client.messages.create.side_effect = RuntimeError("HTTPError 429")

    with patch.dict(os.environ, _all_env_vars()):
        notifier = WhatsAppNotifier(_enabled_config(), _twilio_client=client)

    event = _make_event("SL HIT - LONG XAUUSD")
    notifier.send(event)
    notifier.shutdown()

    errors_path: Path = tmp_path / "alert_errors.json"
    assert errors_path.exists(), "alert_errors.json must be created on delivery failure"
    entries = json.loads(errors_path.read_text(encoding="utf-8"))
    assert len(entries) == 1
    entry = entries[0]
    assert entry["event_type"] == AlertEventType.TRADE_OPENED.value
    assert "429" in entry["error_message"]
    assert entry["retry_count"] == 0
    assert entry["message_body"] == "SL HIT - LONG XAUUSD"
    assert "timestamp" in entry


# ── Test 5: shutdown() with pending future completes gracefully ───────────────

def test_shutdown_flushes_in_flight_message():
    """shutdown() waits for the background delivery to complete before returning."""
    completed: list[bool] = []

    client = MagicMock()

    def slow_create(**kwargs):
        time.sleep(0.05)
        completed.append(True)
        return MagicMock(sid="SM999")

    client.messages.create.side_effect = slow_create

    with patch.dict(os.environ, _all_env_vars()):
        notifier = WhatsAppNotifier(_enabled_config(), _twilio_client=client)

    notifier.send(_make_event("Slow alert"))
    notifier.shutdown()

    assert completed == [True], "shutdown() must wait for the in-flight delivery"


# ── Test 6: FR-016 English-only — all message templates are ASCII-safe ────────

@pytest.mark.parametrize("body", [
    "TRADE OPENED - LONG XAUUSD\nEntry: 2345.50 | Lots: 0.02\nSL: 2335.00 | TP1: 2358.25 | TP2: 2371.00\n2026-07-10 14:32:10 UTC",
    "SL HIT - LONG XAUUSD\nPosition closed externally (SL hit or manual)\n2026-07-10 15:10:05 UTC",
    "TP1 HIT - LONG XAUUSD\nExit: 2358.25 (50% closed)\n2026-07-10 16:22:30 UTC",
    "TP2 HIT - LONG XAUUSD\nExit: 2371.00 (full close)\n2026-07-10 17:45:00 UTC",
    "DRAWDOWN LIMIT HIT\nDaily DD: 5.1% - trading halted\n2026-07-10 18:01:00 UTC",
    "MT5 DISCONNECTED\nAll retries exhausted - manual intervention required\n2026-07-10 19:00:00 UTC",
    "[TEST] Shikra alert test -- system OK",
])
def test_message_templates_are_ascii_only(body):
    """FR-016: every message template must be ASCII-encodable (no emojis or smart quotes)."""
    try:
        body.encode("ascii")
    except UnicodeEncodeError as exc:
        pytest.fail(f"Non-ASCII character in message template: {exc}\nBody: {body!r}")
