# Implementation Checklist: spec012 Monitoring Dashboard & WhatsApp Alerts

**Feature**: [spec012](../spec.md) | **Branch**: `012-monitoring-dashboard`  
**Created**: 2026-07-10 | **Tasks**: [tasks.md](../tasks.md)

---

## Phase 1: Setup

- [x] CHK001 T001 — `src/monitoring/__init__.py` created
- [x] CHK002 T002 — `requirements.txt` updated with `rich>=13.7.0` and `twilio>=8.0.0`

## Phase 2: Foundational

- [x] CHK003 T003 — `src/monitoring/models.py` implements all 7 dataclasses per data-model.md
- [x] CHK004 T004 — `config.yaml` has `monitoring:` section (dashboard_enabled, whatsapp_enabled, summary_time_utc)
- [x] CHK005 T005 — `.env.example` has 4 Twilio WhatsApp vars with placeholders
- [x] CHK006 T006 — `StrategyOrchestrator.__init__()` accepts `dashboard`, `notifier`, `daily_summary` optional params; `_drawdown_alerted` flag initialized
- [x] CHK006b T006b — `main.py` constructs `DashboardPanel`, `WhatsAppNotifier`, `DailySummaryService` and passes them to `StrategyOrchestrator`

## Phase 3: US1 — Console Dashboard

- [x] CHK007 T007 — `src/monitoring/dashboard.py` implements `DashboardPanel` (start/stop/update/log_filter + degraded mode)
- [x] CHK008 T008 — `_startup()` calls `dashboard.start()`, `_shutdown()` calls `dashboard.stop()`
- [x] CHK009 T009 — `_on_new_bar()` calls `dashboard.update(state)` with full `DashboardState`
- [x] CHK010 T010 — `_on_new_bar()` calls `dashboard.log_filter(entry)` after `run_pipeline()`
- [x] CHK011 T011 — `_on_h4_bar()` calls `dashboard.update(state)` with updated h4_bias
- [x] CHK012 T012 — `tests/unit/test_dashboard.py` passes; ≥ 80% branch coverage for dashboard.py

## Phase 4: US2 — WhatsApp Alerts

- [x] CHK013 T013 — `src/monitoring/whatsapp_notifier.py` implements `WhatsAppNotifier` (ThreadPoolExecutor, DI, failure logging, `--test` CLI)
- [x] CHK014 T014 — `TRADE_OPENED` alert wired into `_on_new_bar()` post ORDER_PLACED
- [x] CHK015 T015 — `close_events` captured from `manage_open_positions()` return; PARTIAL_CLOSE→TP1_HIT, FULL_CLOSE→TP2_HIT, POSITION_EXTERNALLY_CLOSED→SL_HIT alerts wired
- [x] CHK016 T016 — `DRAWDOWN_BREACH` alert wired via `execute_signal()` return value detection; `_drawdown_alerted` guard prevents repeat sends; reset in `_on_d1_bar()`
- [x] CHK017 T017 — `MT5_DISCONNECTED` alert wired into `_reconnect()` before SystemExit
- [x] CHK018 T018 — `tests/unit/test_whatsapp_notifier.py` passes; ≥ 80% branch coverage (SC-006)

## Phase 5: US3 — Daily Summary

- [x] CHK019 T019 — `src/monitoring/daily_summary.py` implements `DailySummaryService` (on_day_close, JSON write, `--date`/`--send` CLI)
- [x] CHK020 T020 — `_on_d1_bar()` calls `daily_summary.on_day_close(date)`
- [x] CHK021 T021 — `tests/unit/test_daily_summary.py` passes; ≥ 80% branch coverage (SC-006)

## Phase 6: Polish

- [x] CHK022 T022 — `_startup()` creates `logs/` directory if missing
- [x] CHK023 T023 — Full monitoring test suite passes; `--cov=src/monitoring` shows ≥ 80% (actual: 87%)
- [x] CHK024 T024 — `specs/012-monitoring-dashboard/checklists/implementation.md` complete

---

## Success Criteria Gate

| SC | Criterion | Status |
|----|-----------|--------|
| SC-001 | Dashboard visible within 3s of bot startup | [x] |
| SC-002 | Dashboard data ≤ 10s stale during operation | [x] |
| SC-003 | WhatsApp alert delivered within 30s of event | [x] |
| SC-004 | Failed alert MUST NOT delay trade by > 100ms | [x] |
| SC-005 | Missing creds → exactly 1 WARNING, 0 errors | [x] |
| SC-006 | Unit test coverage ≥ 80% for notifier + daily_summary | [x] |
| SC-007 | Daily summary JSON written within 60s of summary time | [x] |
| SC-008 | Dashboard renders at ≥ 80 chars; degrades below that | [x] |

---

## FR Acceptance Gate

- [x] FR-007 satisfied — dashboard makes NO MT5 API calls directly
- [x] FR-012 satisfied — alert delivery never blocks trade execution (ThreadPoolExecutor)
- [x] FR-013 satisfied — alert failures logged to `logs/alert_errors.json`
- [x] FR-014 satisfied — missing Twilio creds → silent disable + 1 WARNING
- [x] FR-019 satisfied — daily summary JSON written regardless of WhatsApp status

---

## Commit Marker

_Commit reference will be added here when branch is merged to master._
