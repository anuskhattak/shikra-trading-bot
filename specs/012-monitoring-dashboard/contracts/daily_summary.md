# Contract: DailySummaryService

**Module**: `src/monitoring/daily_summary.py`
**Spec**: spec012 FR-017 – FR-020

---

## Class: DailySummaryService

```python
class DailySummaryService:
    def __init__(
        self,
        config: dict,
        notifier: WhatsAppNotifier,
        trades_log_path: Path = Path("logs/trades.json"),
    ) -> None:
        """
        Reads monitoring config. Receives notifier for WhatsApp delivery.
        trades_log_path injected for testability.
        """

    def on_day_close(self, date: str) -> DailySummary:
        """
        Called by orchestrator's _on_d1_bar() hook.
        date: "YYYY-MM-DD" of the day that just closed.

        1. Reads logs/trades.json, filters to given date.
        2. Computes DailySummary fields.
        3. Writes logs/daily_summary_{date}.json (always — even if WhatsApp fails).
        4. If whatsapp_enabled: calls notifier.send() with DAILY_SUMMARY event.
        5. Returns DailySummary dataclass.

        Never raises — exceptions are caught and logged.
        """
```

---

## Daily Summary WhatsApp Message Format

```
📊 Shikra Daily Summary — 2026-07-10

Trades: 3  |  Wins: 2  |  Losses: 1
Win Rate: 66.7%
Daily PnL: +$142.50
Peak Drawdown: 1.8%

Sessions: LONDON, OVERLAP
Regime: NORMAL (16 bars), HIGH (4 bars)
```

If no trades:
```
📊 Shikra Daily Summary — 2026-07-10

No trades taken today — filters blocked all signals.
```

---

## Output File

`logs/daily_summary_YYYY-MM-DD.json` — schema defined in data-model.md.

---

## CLI

```bash
python -m src.monitoring.daily_summary --date 2026-07-10 --send
```
Generates summary for given date and optionally sends WhatsApp message. Useful for manual re-generation after restart.
