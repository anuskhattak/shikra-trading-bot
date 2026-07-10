# Implementation Plan: Monitoring Dashboard & WhatsApp Alerts

**Branch**: `012-monitoring-dashboard` | **Date**: 2026-07-10 | **Spec**: [spec012](spec.md)

---

## Summary

Add a read-only monitoring layer to the Shikra bot: a `rich`-powered live console dashboard (5-second refresh) and a non-blocking WhatsApp alert system (via Twilio) for 6 critical trade events, plus an end-of-day daily summary. All components hook into the existing `StrategyOrchestrator` event points — no trade logic is modified. New module: `src/monitoring/`.

---

## Technical Context

**Language/Version**: Python 3.10+ (dashboard + alerts); same venv as core bot  
**Primary Dependencies**: `rich>=13.7.0` (dashboard), `twilio>=8.0.0` (WhatsApp) — both new to `requirements.txt`  
**Storage**: `logs/daily_summary_YYYY-MM-DD.json`, `logs/alert_errors.json` (append-only JSON)  
**Testing**: `pytest` + `pytest-cov`; Twilio mocked via dependency injection; `rich` output tested via string capture  
**Target Platform**: Windows 10+ terminal (primary); degrades gracefully on narrow terminals  
**Performance Goals**: Dashboard refresh ≤ 5s; alert delivery non-blocking (< 100ms impact on main loop)  
**Constraints**: Dashboard MUST NOT make MT5 API calls (FR-007); alerts MUST NOT block trade execution (FR-012)  
**Scale/Scope**: Single bot instance, single operator phone number, one terminal session

---

## Constitution Check

| Gate | Status | Notes |
|------|--------|-------|
| No hardcoded secrets | ✅ | All credentials via `.env` |
| Type hints on all public functions | ✅ | Required per CLAUDE.md |
| Docstrings on all modules/public classes | ✅ | Required |
| Unit test coverage ≥ 80% | ✅ | SC-006 |
| No trade logic modified | ✅ | Monitoring is read-only observer |
| Graceful degradation on missing config | ✅ | FR-014: missing creds → silent disable |
| Logging: INFO for key events, ERROR for failures | ✅ | Per CLAUDE.md |

---

## Project Structure

### Documentation (this feature)

```text
specs/012-monitoring-dashboard/
├── plan.md              ← this file
├── research.md          ← Phase 0 complete
├── data-model.md        ← Phase 1 complete
├── contracts/
│   ├── dashboard_panel.md
│   ├── whatsapp_notifier.md
│   └── daily_summary.md
├── checklists/
│   ├── requirements.md
│   └── implementation.md   ← created by /sp.tasks
└── tasks.md                ← created by /sp.tasks
```

### Source Code

```text
src/monitoring/
├── __init__.py
├── dashboard.py          # DashboardPanel — rich.Live renderer
├── whatsapp_notifier.py  # WhatsAppNotifier — Twilio delivery
├── daily_summary.py      # DailySummaryService — D1 close handler
└── models.py             # DashboardState, AlertEvent, AlertEventType, DailySummary, etc.

src/orchestrator/
└── strategy_orchestrator.py   # Modified: add MonitoringService hooks (5 hook points)

tests/unit/
├── test_dashboard.py
├── test_whatsapp_notifier.py
└── test_daily_summary.py

logs/
├── daily_summary_YYYY-MM-DD.json   # new output
└── alert_errors.json               # new output (append-only)
```

---

## Phase 0 — Research (Complete)

See [research.md](research.md).

| Unknown | Resolution |
|---------|-----------|
| Rich Live display approach | `rich.Live` + `Layout` in same process; background refresh thread |
| WhatsApp delivery non-blocking | `ThreadPoolExecutor(max_workers=1)` — FIFO, futures-based |
| Daily summary trigger | Re-use existing `_on_d1_bar()` hook |
| Dashboard data source | In-memory `DashboardState` — no log reads, no MT5 calls |
| New module placement | `src/monitoring/` — one-way dependency (orchestrator → monitoring) |

---

## Phase 1 — Design & Contracts (Complete)

### Artifacts Generated

| Artifact | Path |
|----------|------|
| Data model | [data-model.md](data-model.md) |
| DashboardPanel contract | [contracts/dashboard_panel.md](contracts/dashboard_panel.md) |
| WhatsAppNotifier contract | [contracts/whatsapp_notifier.md](contracts/whatsapp_notifier.md) |
| DailySummaryService contract | [contracts/daily_summary.md](contracts/daily_summary.md) |

### Orchestrator Hook Points (5 total)

| Hook | Location in orchestrator | Triggers |
|------|--------------------------|---------|
| `dashboard.update(state)` | Every bar event (`_on_new_bar`, `_on_h4_bar`) | Dashboard refresh |
| `dashboard.log_filter(entry)` | After filter evaluation in pipeline | Filter log row |
| `notifier.send(TRADE_OPENED)` | After `execution_engine.place_order()` confirms | WhatsApp alert |
| `notifier.send(SL_HIT / TP1 / TP2)` | After position close detected | WhatsApp alert |
| `notifier.send(DRAWDOWN_BREACH)` | In `_check_drawdown()` when limit hit | WhatsApp alert |
| `notifier.send(MT5_DISCONNECTED)` | In `_reconnect()` after all retries exhausted | WhatsApp alert |
| `daily_summary.on_day_close(date)` | In `_on_d1_bar()` | JSON write + optional WhatsApp |

### `config.yaml` additions

```yaml
monitoring:
  dashboard_enabled: true
  whatsapp_enabled: false        # set true after Twilio credentials configured
  summary_time_utc: "00:00"      # triggered by D1 bar close
```

### `.env` additions

```env
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=your_auth_token
TWILIO_FROM_WHATSAPP=whatsapp:+14155238886
ALERT_TO_WHATSAPP=whatsapp:+923001234567
```

### New `requirements.txt` entries

```
rich>=13.7.0
twilio>=8.0.0
```

---

## Implementation Order (for /sp.tasks)

| Phase | Component | Rationale |
|-------|-----------|-----------|
| 1 | `src/monitoring/models.py` | All dataclasses first — no deps |
| 2 | `src/monitoring/whatsapp_notifier.py` | Core alert delivery; testable in isolation |
| 3 | `src/monitoring/dashboard.py` | Dashboard panel; testable with mock state |
| 4 | `src/monitoring/daily_summary.py` | Depends on notifier + models |
| 5 | Orchestrator wiring | Hook all 7 points; toggle via config |
| 6 | Unit tests | ≥ 80% coverage (SC-006) |
| 7 | `config.yaml` + `.env.example` updates | Config keys + env template |
| 8 | `requirements.txt` updates | Add rich + twilio |

---

## Risks

- **Twilio sandbox opt-in**: Recipient must manually text the sandbox keyword once before alerts work. Must be documented in quickstart.
- **Windows terminal compatibility**: `rich.Live` works on Windows Terminal; may not render correctly in older `cmd.exe`. Graceful text-only fallback handles this (FR-006).
- **ThreadPoolExecutor on shutdown**: If bot is force-killed (Ctrl+C), in-flight Twilio HTTP call may be interrupted. `shutdown(wait=True, timeout=5)` mitigates this.
