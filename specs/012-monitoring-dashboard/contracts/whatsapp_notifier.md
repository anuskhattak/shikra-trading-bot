# Contract: WhatsAppNotifier

**Module**: `src/monitoring/whatsapp_notifier.py`
**Spec**: spec012 FR-009 – FR-016

---

## Class: WhatsAppNotifier

```python
class WhatsAppNotifier:
    def __init__(self, config: dict) -> None:
        """
        Reads monitoring.whatsapp_enabled from config.
        Reads TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_WHATSAPP,
        ALERT_TO_WHATSAPP from environment (.env).

        If whatsapp_enabled=false OR any credential is missing:
            → logs one WARNING at startup
            → all send() calls become silent no-ops
            → no exception raised

        Initialises a ThreadPoolExecutor(max_workers=1) for non-blocking delivery.
        """

    def send(self, event: AlertEvent) -> None:
        """
        Submit event to delivery queue. Returns immediately (non-blocking).
        Actual HTTP call happens in background thread.

        If the executor queue is full (> 10 pending), the oldest pending item
        is dropped and a WARNING is logged.

        Never raises — all exceptions are caught internally.

        Args:
            event: AlertEvent with pre-formatted message_body.
        """

    def shutdown(self) -> None:
        """
        Wait for in-flight delivery to complete (max 5s), then shutdown executor.
        Call on bot shutdown.
        """
```

---

## Message Templates (pre-formatted by caller)

| Event | Message format |
|-------|---------------|
| `TRADE_OPENED` | `📈 TRADE OPENED — BUY XAUUSD\nEntry: 2345.50 \| Lots: 0.02\nSL: 2335.00 \| TP1: 2358.25 \| TP2: 2371.00\n2026-07-10 14:32:10 UTC` |
| `SL_HIT` | `🔴 SL HIT — SELL XAUUSD\nLoss: -$45.20 \| Exit: 2342.80\n2026-07-10 15:10:05 UTC` |
| `TP1_HIT` | `✅ TP1 HIT — BUY XAUUSD\nLocked: +$62.50 (50% closed)\n2026-07-10 16:22:30 UTC` |
| `TP2_HIT` | `✅✅ TP2 HIT — BUY XAUUSD\nTotal PnL: +$145.00\n2026-07-10 17:45:00 UTC` |
| `DRAWDOWN_BREACH` | `⚠️ DRAWDOWN LIMIT HIT\nDaily DD: 5.1% — trading halted\n2026-07-10 18:01:00 UTC` |
| `MT5_DISCONNECTED` | `🔴 MT5 DISCONNECTED\nAll retries exhausted — manual intervention required\n2026-07-10 19:00:00 UTC` |
| `DAILY_SUMMARY` | see DailySummaryService contract |

---

## Failure Logging

On delivery failure, append to `logs/alert_errors.json`:
```json
{
  "timestamp": "ISO-8601",
  "event_type": "sl_hit",
  "error_message": "HTTPError 429",
  "retry_count": 0,
  "message_body": "..."
}
```

No retry is attempted. One failure → one log entry → move on.

---

## Testability

`WhatsAppNotifier` MUST accept an optional `_twilio_client` constructor argument (dependency injection) so unit tests can inject a mock without env credentials:

```python
notifier = WhatsAppNotifier(config, _twilio_client=MockTwilioClient())
```

CLI smoke test:
```bash
python -m src.monitoring.whatsapp_notifier --test
```
Sends a "✅ Shikra alert test — system OK" message and exits 0.
