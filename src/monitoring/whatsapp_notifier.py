"""WhatsApp alert delivery via Twilio (spec012 US2 — T013).

Non-blocking: all HTTP calls run in a background ThreadPoolExecutor(max_workers=1).
If whatsapp_enabled=false or any Twilio credential is missing, all send() calls
become silent no-ops after one startup WARNING.
"""
from __future__ import annotations

import argparse
import json
import os
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from loguru import logger

from src.monitoring.models import AlertError, AlertEvent, AlertEventType

_MAX_QUEUE_DEPTH = 10
_SHUTDOWN_TIMEOUT_SECONDS = 5
_ALERT_ERRORS_PATH = Path("logs/alert_errors.json")


class WhatsAppNotifier:
    """Delivers WhatsApp alerts via Twilio; never blocks the main trading loop."""

    def __init__(self, config: dict, _twilio_client=None) -> None:
        """Reads config and env vars; disables silently if credentials incomplete."""
        mon_cfg = config.get("monitoring", {})
        self._enabled: bool = bool(mon_cfg.get("whatsapp_enabled", False))
        self._from_number: str = os.getenv("TWILIO_FROM_WHATSAPP", "")
        self._to_number: str = os.getenv("ALERT_TO_WHATSAPP", "")
        self._client = _twilio_client
        self._futures: list[Future] = []
        self._executor: Optional[ThreadPoolExecutor] = None

        if not self._enabled:
            logger.warning("WhatsAppNotifier: whatsapp_enabled=false -- alerts disabled")
            return

        account_sid = os.getenv("TWILIO_ACCOUNT_SID", "")
        auth_token = os.getenv("TWILIO_AUTH_TOKEN", "")
        missing = [
            k
            for k, v in {
                "TWILIO_ACCOUNT_SID": account_sid,
                "TWILIO_AUTH_TOKEN": auth_token,
                "TWILIO_FROM_WHATSAPP": self._from_number,
                "ALERT_TO_WHATSAPP": self._to_number,
            }.items()
            if not v
        ]

        if missing:
            logger.warning(
                f"WhatsAppNotifier: missing env vars {missing} -- alerts disabled"
            )
            self._enabled = False
            return

        if self._client is None:
            from twilio.rest import Client  # deferred — twilio is an optional dep

            self._client = Client(account_sid, auth_token)

        self._executor = ThreadPoolExecutor(max_workers=1)
        logger.info("WhatsAppNotifier: ready -- WhatsApp alerts enabled")

    # ── Public API ────────────────────────────────────────────────────────────

    def send(self, event: AlertEvent) -> None:
        """Submit alert to background delivery queue. Returns immediately. Never raises."""
        if not self._enabled or self._executor is None:
            return

        # Prune completed futures then enforce queue depth limit
        self._futures = [f for f in self._futures if not f.done()]
        if len(self._futures) >= _MAX_QUEUE_DEPTH:
            oldest = self._futures.pop(0)
            oldest.cancel()
            logger.warning(
                f"WhatsAppNotifier: queue depth >{_MAX_QUEUE_DEPTH} -- dropped oldest pending alert"
            )

        future = self._executor.submit(self._deliver, event)
        self._futures.append(future)

    def shutdown(self) -> None:
        """Flush in-flight delivery (max 5 s), then shut down executor."""
        if self._executor is not None:
            t = threading.Thread(
                target=self._executor.shutdown,
                kwargs={"wait": True, "cancel_futures": False},
                daemon=True,
            )
            t.start()
            t.join(timeout=_SHUTDOWN_TIMEOUT_SECONDS)
            self._executor = None

    # ── Private ───────────────────────────────────────────────────────────────

    def _deliver(self, event: AlertEvent) -> None:
        """Execute Twilio HTTP call in background thread. Logs failure; never raises."""
        try:
            self._client.messages.create(
                body=event.message_body,
                from_=self._from_number,
                to=self._to_number,
            )
            logger.debug(f"WhatsApp alert sent: {event.event_type.value}")
        except Exception as exc:
            logger.error(
                f"WhatsApp delivery failed ({event.event_type.value}): {exc}"
            )
            self._log_error(event, str(exc))

    def _log_error(self, event: AlertEvent, error_message: str) -> None:
        """Append AlertError record to logs/alert_errors.json. Never raises."""
        try:
            _ALERT_ERRORS_PATH.parent.mkdir(parents=True, exist_ok=True)
            error = AlertError(
                timestamp=datetime.now(timezone.utc),
                event_type=event.event_type.value,
                error_message=error_message,
                retry_count=event.retry_count,
                message_body=event.message_body,
            )
            entry = {
                "timestamp": error.timestamp.isoformat(),
                "event_type": error.event_type,
                "error_message": error.error_message,
                "retry_count": error.retry_count,
                "message_body": error.message_body,
            }
            existing: list = []
            if _ALERT_ERRORS_PATH.exists():
                try:
                    existing = json.loads(
                        _ALERT_ERRORS_PATH.read_text(encoding="utf-8")
                    )
                except (json.JSONDecodeError, OSError):
                    existing = []
            existing.append(entry)
            _ALERT_ERRORS_PATH.write_text(
                json.dumps(existing, indent=2, default=str), encoding="utf-8"
            )
        except Exception as log_exc:
            logger.error(f"WhatsAppNotifier: failed to write alert_errors.json: {log_exc}")


# ── CLI smoke test ─────────────────────────────────────────────────────────────

if __name__ == "__main__":  # pragma: no cover
    import sys

    parser = argparse.ArgumentParser(description="WhatsAppNotifier smoke test")
    parser.add_argument(
        "--test", action="store_true", help="Send a test WhatsApp message and exit"
    )
    args = parser.parse_args()

    if not args.test:
        print("Usage: python -m src.monitoring.whatsapp_notifier --test")
        sys.exit(1)

    try:
        import yaml

        with open("config.yaml", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
    except OSError:
        cfg = {"monitoring": {"whatsapp_enabled": True}}

    notifier = WhatsAppNotifier(cfg)
    test_event = AlertEvent(
        event_type=AlertEventType.TRADE_OPENED,
        symbol="XAUUSD",
        timestamp=datetime.now(timezone.utc),
        message_body="[TEST] Shikra alert test -- system OK",
    )
    notifier.send(test_event)
    notifier.shutdown()
    print("Test message submitted. Check your phone.")
    sys.exit(0)
