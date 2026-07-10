"""Daily trading summary — writes JSON and optionally sends WhatsApp alert (spec012 US3).

Triggered by the orchestrator's _on_d1_bar() hook once per trading day.

KNOWN LIMITATION: sessions_active and regime_breakdown default to empty because
these fields require live orchestrator state that is not persisted to disk per-bar.
They will populate once a state-snapshot mechanism is added (future spec).
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from loguru import logger

from src.monitoring.models import AlertEvent, AlertEventType, DailySummary

_SUMMARY_DIR = Path("logs")
_CLOSE_ACTIONS = {"full_close", "partial_close", "position_externally_closed"}


class DailySummaryService:
    """Computes end-of-day summary from audit logs, writes JSON, and optionally sends WhatsApp."""

    def __init__(
        self,
        config: dict,
        notifier: Any,
        trades_log_path: Path = Path("logs/trades.json"),
        risk_log_path: Path = Path("logs/risk_events.json"),
    ) -> None:
        self._enabled = config.get("monitoring", {}).get("whatsapp_enabled", False)
        self._notifier = notifier
        self._trades_log_path = trades_log_path
        self._risk_log_path = risk_log_path

    def on_day_close(self, date: str) -> DailySummary:
        """Generate and persist the daily summary for the given date.

        Called by orchestrator's _on_d1_bar(). Never raises.
        JSON write happens before WhatsApp send to satisfy FR-019.
        """
        summary = self._compute(date)
        self._write_json(summary)
        if self._enabled and self._notifier is not None:
            self._send(summary)
        return summary

    # ── Private ───────────────────────────────────────────────────────────────

    def _compute(self, date: str) -> DailySummary:
        try:
            trades = self._read_trades(date)
            closed = [t for t in trades if t.get("action_type", "").lower() in _CLOSE_ACTIONS]
            wins = [t for t in closed if (t.get("realised_pnl") or 0.0) > 0]
            losses = [t for t in closed if (t.get("realised_pnl") or 0.0) < 0]
            total_wl = len(wins) + len(losses)
            win_rate = round(len(wins) / total_wl * 100, 1) if total_wl else 0.0
            pnl = round(sum((t.get("realised_pnl") or 0.0) for t in closed), 2)
            peak_dd = self._read_peak_drawdown(date)
        except Exception as exc:
            logger.error(
                f"DailySummaryService: error computing summary for {date}: {exc}", exc_info=True
            )
            return self._empty_summary(date)

        return DailySummary(
            date=date,
            trades_taken=len(closed),
            wins=len(wins),
            losses=len(losses),
            win_rate_pct=win_rate,
            daily_pnl_usd=pnl,
            peak_drawdown_pct=peak_dd,
            sessions_active=[],
            regime_breakdown={},
            generated_at=datetime.now(timezone.utc),
        )

    def _read_trades(self, date: str) -> List[Dict[str, Any]]:
        if not self._trades_log_path.exists():
            return []
        raw = json.loads(self._trades_log_path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return []
        return [
            t for t in raw
            if isinstance(t, dict) and (t.get("timestamp_utc") or "").startswith(date)
        ]

    def _read_peak_drawdown(self, date: str) -> float:
        if not self._risk_log_path.exists():
            return 0.0
        try:
            peak = 0.0
            for line in self._risk_log_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or not line.startswith("{"):
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if (
                    entry.get("event") == "drawdown_blocked"
                    and (entry.get("timestamp") or "").startswith(date)
                ):
                    peak = max(peak, float(entry.get("drawdown_pct", 0.0)))
            return round(peak, 2)
        except Exception:
            return 0.0

    def _write_json(self, summary: DailySummary) -> None:
        try:
            _SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
            out_path = _SUMMARY_DIR / f"daily_summary_{summary.date}.json"
            payload = {
                "date": summary.date,
                "trades_taken": summary.trades_taken,
                "wins": summary.wins,
                "losses": summary.losses,
                "win_rate_pct": summary.win_rate_pct,
                "daily_pnl_usd": summary.daily_pnl_usd,
                "peak_drawdown_pct": summary.peak_drawdown_pct,
                "sessions_active": summary.sessions_active,
                "regime_breakdown": summary.regime_breakdown,
                "generated_at": summary.generated_at.isoformat(),
            }
            out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            logger.info(f"DailySummaryService: wrote {out_path}")
        except Exception as exc:
            logger.error(f"DailySummaryService: failed to write JSON for {summary.date}: {exc}")

    def _send(self, summary: DailySummary) -> None:
        try:
            body = _format_message(summary)
            self._notifier.send(AlertEvent(
                event_type=AlertEventType.DAILY_SUMMARY,
                symbol="XAUUSD",
                timestamp=summary.generated_at,
                message_body=body,
            ))
        except Exception as exc:
            logger.error(
                f"DailySummaryService: failed to send WhatsApp for {summary.date}: {exc}"
            )

    @staticmethod
    def _empty_summary(date: str) -> DailySummary:
        return DailySummary(
            date=date, trades_taken=0, wins=0, losses=0, win_rate_pct=0.0,
            daily_pnl_usd=0.0, peak_drawdown_pct=0.0, sessions_active=[],
            regime_breakdown={}, generated_at=datetime.now(timezone.utc),
        )


def _format_message(summary: DailySummary) -> str:
    """Build ASCII-only WhatsApp message. FR-016: no emojis or non-ASCII chars."""
    if summary.trades_taken == 0:
        return (
            f"[DAILY SUMMARY] Shikra -- {summary.date}\n\n"
            f"No trades taken today -- filters blocked all signals."
        )
    pnl_sign = "+" if summary.daily_pnl_usd >= 0 else ""
    lines = [
        f"[DAILY SUMMARY] Shikra -- {summary.date}",
        "",
        f"Trades: {summary.trades_taken}  |  Wins: {summary.wins}  |  Losses: {summary.losses}",
        f"Win Rate: {summary.win_rate_pct:.1f}%",
        f"Daily PnL: {pnl_sign}${summary.daily_pnl_usd:.2f}",
        f"Peak Drawdown: {summary.peak_drawdown_pct:.1f}%",
    ]
    if summary.sessions_active:
        lines.append(f"\nSessions: {', '.join(summary.sessions_active)}")
    if summary.regime_breakdown:
        regime_str = ", ".join(
            f"{r} ({c} bars)" for r, c in summary.regime_breakdown.items()
        )
        lines.append(f"Regime: {regime_str}")
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover
    import sys

    import yaml
    from dotenv import load_dotenv

    load_dotenv()
    with open("config.yaml", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)

    parser = argparse.ArgumentParser(description="Generate Shikra daily trading summary")
    parser.add_argument(
        "--date",
        default=datetime.now(timezone.utc).date().isoformat(),
        help="Date to summarize (YYYY-MM-DD, default: today UTC)",
    )
    parser.add_argument("--send", action="store_true", help="Send WhatsApp alert if configured")
    args = parser.parse_args()

    if args.send:
        from src.monitoring.whatsapp_notifier import WhatsAppNotifier
        notifier = WhatsAppNotifier(cfg)
    else:
        notifier = None  # type: ignore[assignment]

    service = DailySummaryService(cfg, notifier)
    result = service.on_day_close(args.date)
    print(f"Generated: logs/daily_summary_{result.date}.json")
    print(
        f"Trades: {result.trades_taken}  |  Wins: {result.wins}  |  Losses: {result.losses}  "
        f"|  Win Rate: {result.win_rate_pct:.1f}%"
    )
    print(f"Daily PnL: ${result.daily_pnl_usd:.2f}  |  Peak DD: {result.peak_drawdown_pct:.1f}%")
    sys.exit(0)
