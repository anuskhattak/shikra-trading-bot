---
id: PHR-0101
title: spec012 Phase 4 WhatsApp Push Alerts — T013-T018 Complete
stage: green
date: 2026-07-11
surface: agent
model: claude-sonnet-4-6
feature: 012-monitoring-dashboard
branch: 012-monitoring-dashboard
user: anaskhattak
command: implement phase4
labels: [spec012, phase4, us2, whatsapp, twilio, alerts, orchestrator-hooks, tests, ascii-only]
links:
  spec: specs/012-monitoring-dashboard/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - src/monitoring/whatsapp_notifier.py
  - src/orchestrator/strategy_orchestrator.py
  - tests/unit/test_whatsapp_notifier.py
  - specs/012-monitoring-dashboard/tasks.md
  - specs/012-monitoring-dashboard/checklists/implementation.md
tests:
  - tests/unit/test_whatsapp_notifier.py (12 passed)
  - tests/unit/test_dashboard.py (18 passed — regression)
---

## Prompt

implement phase4

## Response snapshot

Implemented WhatsAppNotifier (whatsapp_notifier.py) with ThreadPoolExecutor(max_workers=1), dependency-injected Twilio client, queue-depth guard (>10 pending → drop oldest), failure logging to alert_errors.json, 5s-timeout shutdown, and --test CLI. Wired 5 alert hooks into strategy_orchestrator.py: TRADE_OPENED (post ORDER_PLACED), SL_HIT/TP1_HIT/TP2_HIT (from manage_open_positions return), DRAWDOWN_BREACH (ORDER_REJECTED with "drawdown" in rejection_reason, guarded by _drawdown_alerted), MT5_DISCONNECTED (after all reconnect retries exhausted). Added _drawdown_alerted reset in _on_d1_bar(). All message bodies are ASCII-only (FR-016). Tests: 12/12 passed.

## Outcome

- ✅ Impact: US2 complete — 6 critical trade events trigger WhatsApp alerts; delivery is non-blocking; disabled gracefully when creds absent
- 🧪 Tests: 12/12 passed (disabled no-op, missing env vars + 1 WARNING, Twilio delivery, failure logging, shutdown flush, ASCII-only FR-016 parametrized × 7)
- 📁 Files: src/monitoring/whatsapp_notifier.py (new, ~155 lines), strategy_orchestrator.py (+55 lines hooks), tests/unit/test_whatsapp_notifier.py (new, 12 tests)
- 🔁 Next prompts: implement phase5 — T019-T021 (DailySummaryService + D1 bar hook + tests)
- 🧠 Reflection: caplog does not capture loguru output by default on Python 3.14 — fixed by injecting a temporary loguru sink via logger.add() in the test. Also: TradeAuditEntry for PARTIAL_CLOSE and FULL_CLOSE does not populate realised_pnl — message bodies for TP1/TP2 alerts use exit_price only.

## Failure modes observed

- caplog.at_level("WARNING", logger="loguru") captured 0 records because loguru bypasses stdlib logging. Fixed by using logger.add() with a lambda sink scoped to the test.

## Next experiment

- Wire TWILIO_FROM/TO env vars into DailySummaryService for the DAILY_SUMMARY event type; reuse the same ASCII-only template pattern.
