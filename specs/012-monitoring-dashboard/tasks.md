# Tasks: Monitoring Dashboard & WhatsApp Alerts (spec012)

**Branch**: `012-monitoring-dashboard`  
**Feature**: [spec012](spec.md) | **Plan**: [plan.md](plan.md) | **Model**: [data-model.md](data-model.md)  
**Date**: 2026-07-10

**Total Tasks**: 25 | **US1**: 6 | **US2**: 6 | **US3**: 3 | **Setup/Foundation/Polish**: 10

## Format: `[ID] [P?] [Story?] Description`

- **[P]**: Parallelizable — different files, no incomplete-task dependencies
- **[US1/US2/US3]**: Which user story this task belongs to
- Include exact file paths in descriptions

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Module skeleton and dependency additions before any implementation.

- [x] T001 Create `src/monitoring/__init__.py` (empty module init)
- [x] T002 Update `requirements.txt` — add `rich>=13.7.0` and `twilio>=8.0.0`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared data contracts and configuration keys required by all 3 user stories. No story work can start until this phase is complete.

**⚠️ CRITICAL**: All 4 tasks here block Phase 3–5 work.

- [x] T003 Implement `src/monitoring/models.py` — 7 dataclasses: `DashboardState` (include `last_signal: str` field added in data-model.md), `PositionRow`, `FilterLogEntry`, `AlertEvent`, `AlertEventType` (enum), `AlertError`, `DailySummary` — exactly matching `data-model.md` field names and types; include `__all__`
- [x] T004 [P] Add `monitoring:` section to `config.yaml` — keys: `dashboard_enabled: true`, `whatsapp_enabled: false`, `summary_time_utc: "00:00"` (note: this key is currently informational — daily summary fires at the D1 bar close event, not a wall-clock timer; update when a wall-clock scheduler is added)
- [x] T005 [P] Add 4 Twilio WhatsApp vars to `.env.example` — `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_WHATSAPP`, `ALERT_TO_WHATSAPP` with placeholder values and comment
- [x] T006 Extend `StrategyOrchestrator.__init__()` in `src/orchestrator/strategy_orchestrator.py` — add optional constructor params `dashboard=None`, `notifier=None`, `daily_summary=None`; store as `self._dashboard`, `self._notifier`, `self._daily_summary`; call `self._notifier.shutdown()` and `self._dashboard.stop()` at the end of `_shutdown()`; also add `self._drawdown_alerted: bool = False` attribute (used by T016 to send drawdown alert once per day)
- [x] T006b Update `main.py` — after constructing `exec_engine`, instantiate monitoring services from config and pass to orchestrator: `DashboardPanel(config)`, `WhatsAppNotifier(config)`, `DailySummaryService(config, notifier)`; add `from src.monitoring.dashboard import DashboardPanel`, `from src.monitoring.whatsapp_notifier import WhatsAppNotifier`, `from src.monitoring.daily_summary import DailySummaryService` imports; pass all three as kwargs to `StrategyOrchestrator(...)` — without this task all monitoring code is unreachable at runtime

**Checkpoint**: All downstream hook tasks depend on T006 and T006b being complete.

---

## Phase 3: User Story 1 — Console Dashboard (Priority: P1) 🎯 MVP

**Goal**: Operator sees a live terminal panel auto-refreshing every 5 seconds with account state, open positions, and filter log.

**Independent Test**: `python main.py` with `monitoring.dashboard_enabled: true` — a dashboard panel appears in the terminal showing balance, session, and last filter decision. Works with no Twilio credentials.

- [x] T007 [US1] Implement `src/monitoring/dashboard.py` — `DashboardPanel` class with `__init__` (read config, disabled no-op guard), `start()` (enter `rich.Live` context), `stop()` (exit gracefully even if not started), `update(state: DashboardState)` (replace snapshot, trigger refresh — thread-safe), `log_filter(entry: FilterLogEntry)` (append to rolling list max 5 — thread-safe); panel layout per `contracts/dashboard_panel.md` (3 sections: header row, open-positions table, filter log); header row MUST include `last_signal` field from `state.last_signal` (display as `"—"` if empty); degraded mode: if terminal width < 80 chars fall back to single-line plain-text print each refresh
- [x] T008 [US1] Wire dashboard lifecycle into `src/orchestrator/strategy_orchestrator.py` — call `self._dashboard.start()` at end of `_startup()` (after logger banner); call `self._dashboard.stop()` at start of `_shutdown()` (before broker disconnect)
- [x] T009 [US1] Wire `self._dashboard.update(state)` into `_on_new_bar()` in `src/orchestrator/strategy_orchestrator.py` — after `run_pipeline()` returns, build `DashboardState` from: `account_info()` (balance, equity), `ctx.filter_result`, `_day_start_equity` (for daily_pnl), `_current_equity`, open positions from `self._execution_engine._positions` (convert `PositionState` → `PositionRow`), current session and regime from `ctx`; set `status="RUNNING"` unless drawdown halted; set `last_signal` from `ctx.entry_signal` — format as `"BOS {direction.value} @ {price:.2f}"` if entry_signal is not None else `"—"`
- [x] T010 [US1] Wire `self._dashboard.log_filter(entry)` into `_on_new_bar()` in `src/orchestrator/strategy_orchestrator.py` — after `run_pipeline()`, build `FilterLogEntry` from `ctx.filter_result.final_result` and reason string; call immediately before the order-entry block
- [x] T011 [P] [US1] Wire `self._dashboard.update(state)` into `_on_h4_bar()` in `src/orchestrator/strategy_orchestrator.py` — after `self._h4_bias_service.refresh(h4_bars)`, rebuild state snapshot with updated `h4_bias` value from bias service result
- [x] T012 [P] [US1] Write `tests/unit/test_dashboard.py` — cover: (1) disabled=true → all methods no-op, no exception; (2) `update()` stores latest state; (3) `log_filter()` appends entry, caps at 5; (4) `start()`/`stop()` lifecycle (mock rich.Live); (5) narrow terminal (< 80 chars) triggers degraded mode output; mock `rich.Live` via monkeypatch to avoid terminal dependency

**Checkpoint**: US1 complete — dashboard visible in terminal without WhatsApp credentials.

---

## Phase 4: User Story 2 — WhatsApp Push Alerts (Priority: P1)

**Goal**: Operator receives WhatsApp messages on phone for 6 critical events: trade open, SL hit, TP1 hit, TP2 hit, drawdown breach, MT5 disconnect.

**Independent Test**: `python -m src.monitoring.whatsapp_notifier --test` sends a test WhatsApp to the configured number and exits 0. Works without bot running.

- [x] T013 [US2] Implement `src/monitoring/whatsapp_notifier.py` — `WhatsAppNotifier` class: `__init__(config, _twilio_client=None)` reads `monitoring.whatsapp_enabled` from config and 4 env vars (`TWILIO_*`); if disabled or any cred missing → logs one `WARNING`, all `send()` calls become no-ops; init `ThreadPoolExecutor(max_workers=1)`; `send(event: AlertEvent)` submits HTTP call to executor thread (non-blocking, never raises); if > 10 futures pending drop oldest with WARNING; on delivery failure append to `logs/alert_errors.json` with `AlertError` schema; `shutdown()` calls `executor.shutdown(wait=True, cancel_futures=False)` with 5s timeout; add `if __name__ == "__main__"` block supporting `--test` flag that sends "✅ Shikra alert test — system OK" message
- [x] T014 [US2] Wire `TRADE_OPENED` alert into `_on_new_bar()` in `src/orchestrator/strategy_orchestrator.py` — after `execute_signal()` returns `ORDER_PLACED`, build `AlertEvent(event_type=AlertEventType.TRADE_OPENED, symbol="XAUUSD", timestamp=now_utc, message_body=...)` with entry price, lot size, SL, TP1, TP2 from `result`; call `self._notifier.send(event)` (non-blocking, no await)
- [x] T015 [US2] Wire `SL_HIT`, `TP1_HIT`, `TP2_HIT` alerts into `_on_new_bar()` in `src/orchestrator/strategy_orchestrator.py` — capture the already-returned value: `close_events = self._execution_engine.manage_open_positions(current_price)` (currently discarded; just capture it); iterate entries and map by `action_type`: `AuditAction.PARTIAL_CLOSE` → `AlertEventType.TP1_HIT`, `AuditAction.FULL_CLOSE` → `AlertEventType.TP2_HIT`, `AuditAction.POSITION_EXTERNALLY_CLOSED` → `AlertEventType.SL_HIT`; skip `TRAILING_STOP_UPDATED`, `BREAKEVEN_SET`, `SL_MODIFICATION_FAILED`; for each matched entry build `AlertEvent` with `realised_pnl` and `exit_price` from the `TradeAuditEntry`; call `self._notifier.send(event)`
- [x] T016 [US2] Wire `DRAWDOWN_BREACH` alert into `_on_new_bar()` in `src/orchestrator/strategy_orchestrator.py` — drawdown check is inside `ExecutionEngine.execute_signal()` (no `_check_drawdown()` method exists); detect breach by inspecting `result.action_type == AuditAction.ORDER_REJECTED` AND `result.rejection_reason` contains `"drawdown"` (case-insensitive) after `execute_signal()` returns; compute daily DD pct as `(self._day_start_equity - self._current_equity) / self._day_start_equity * 100`; build `AlertEvent(DRAWDOWN_BREACH, ...)` with DD pct in message body; guard send with `self._drawdown_alerted` flag (set to `True` after first send; reset to `False` in `_on_d1_bar()` alongside other daily counters); call `self._notifier.send(event)` only when `not self._drawdown_alerted`
- [x] T017 [US2] Wire `MT5_DISCONNECTED` alert into `_reconnect()` in `src/orchestrator/strategy_orchestrator.py` — after the `for` loop exhausts all retries (just before `raise SystemExit(1)`), build `AlertEvent(MT5_DISCONNECTED, ...)` and call `self._notifier.send(event)`; also call `self._notifier.shutdown()` to flush in-flight message before process exits
- [x] T018 [P] [US2] Write `tests/unit/test_whatsapp_notifier.py` — cover: (1) `whatsapp_enabled=false` → `send()` no-op, no Twilio call; (2) missing env var → `send()` no-op, one WARNING logged; (3) `send()` with mock client → Twilio `messages.create()` called with correct body; (4) delivery failure → `logs/alert_errors.json` receives `AlertError` entry with all 5 fields including `message_body`; (5) `shutdown()` with pending future completes gracefully; (6) FR-016 English-only: assert `event.message_body.encode("ascii")` does not raise for every message template — verifies no non-ASCII characters slip through; inject mock via `_twilio_client` constructor arg

**Checkpoint**: US2 complete — alerts fire on real events; verified via `--test` CLI.

---

## Phase 5: User Story 3 — Daily Summary via WhatsApp + Log (Priority: P2)

**Goal**: At D1 bar close, bot writes `logs/daily_summary_YYYY-MM-DD.json` and optionally sends a WhatsApp summary message.

**Independent Test**: `python -m src.monitoring.daily_summary --date 2026-07-10 --send` writes JSON to `logs/` and sends WhatsApp; works without bot running. JSON file verifiable independently even when WhatsApp disabled.

- [x] T019 [US3] Implement `src/monitoring/daily_summary.py` — `DailySummaryService` class: `__init__(config, notifier, trades_log_path=Path("logs/trades.json"), risk_log_path=Path("logs/risk_events.json"))` reads config; `on_day_close(date: str) -> DailySummary` — (1) reads `trades_log_path`, filters entries by `date` using `timestamp_utc` field; wins = entries where `realised_pnl > 0` AND `action_type in (FULL_CLOSE, PARTIAL_CLOSE, POSITION_EXTERNALLY_CLOSED)`, losses = negative pnl entries; (2) `peak_drawdown_pct` — read `risk_log_path` if it exists, filter to `date`, extract max drawdown pct field; if file absent or empty default to `0.0`; (3) `sessions_active` and `regime_breakdown` — these fields are NOT in trades.json; populate from DashboardState snapshot if available, else default to empty list/dict (document this limitation in a `# KNOWN LIMITATION` comment); (4) writes `logs/daily_summary_{date}.json` always; (5) if `whatsapp_enabled` calls `notifier.send(AlertEvent(DAILY_SUMMARY, ...))` per `contracts/daily_summary.md`; never raises — all exceptions caught and logged; add `if __name__ == "__main__"` block supporting `--date YYYY-MM-DD` and `--send` flags
- [x] T020 [US3] Wire `self._daily_summary.on_day_close(date)` into `_on_d1_bar()` in `src/orchestrator/strategy_orchestrator.py` — call after equity snapshot and counter reset, pass `bar_time.date().isoformat()` as date; wrap in `if self._daily_summary is not None`; also reset `self._drawdown_alerted = False` here (daily counter reset); note: the D1 bar event is the trigger — spec says "21:00 UTC" but actual fire time depends on broker's D1 close (typically midnight server time ~22:00–00:00 UTC); `summary_time_utc` config key is currently unused
- [x] T021 [P] [US3] Write `tests/unit/test_daily_summary.py` — cover: (1) JSON written even when notifier fails; (2) no-trades case produces correct "No trades" WhatsApp body; (3) `win_rate_pct` calculation correct for 2 wins + 1 loss; (4) `trades_log_path` injected with fixture file; (5) mock `notifier.send()` verifies `AlertEventType.DAILY_SUMMARY` event type

**Checkpoint**: US3 complete — daily JSON written and WhatsApp sent at D1 close.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Coverage validation, log directory safety, and checklist creation.

- [x] T022 [P] Ensure `logs/` directory exists on bot startup — add `Path("logs").mkdir(parents=True, exist_ok=True)` to `_startup()` in `src/orchestrator/strategy_orchestrator.py` (prevents `alert_errors.json` write failure on fresh install)
- [x] T023 [P] Run test suite and verify coverage ≥ 80% for monitoring module — `pytest tests/unit/test_dashboard.py tests/unit/test_whatsapp_notifier.py tests/unit/test_daily_summary.py --cov=src/monitoring --cov-report=term-missing`; must pass SC-006 (actual: 87%)
- [x] T024 Create `specs/012-monitoring-dashboard/checklists/implementation.md` — spec012 implementation checklist with one entry per task T001–T023 plus gates: FR acceptance checks, SC-001–SC-008 coverage summary

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1 (Setup)**: No dependencies — start immediately
- **Phase 2 (Foundational)**: Depends on Phase 1 — **BLOCKS all user story phases**
- **Phase 3 (US1)**: Depends on Phase 2 complete (T003, T006, T006b specifically)
- **Phase 4 (US2)**: Depends on Phase 2 complete (T003, T006, T006b specifically); does NOT depend on Phase 3
- **Phase 5 (US3)**: Depends on Phase 4 complete (T013 — needs WhatsAppNotifier); T020 depends on T006 and T006b
- **Phase 6 (Polish)**: Depends on Phases 3–5 complete

### User Story Dependencies

- **US1 (Dashboard)**: Depends on T003 (models) + T006 (constructor) only
- **US2 (Alerts)**: Depends on T003 (models) + T006 (constructor) only; can run in parallel with US1
- **US3 (Daily Summary)**: Depends on T013 (WhatsAppNotifier) — notifier is passed to DailySummaryService

### Critical Path

```
T001 → T002 → T003 → T006 → T006b → T007 → T008 → T009 → T010 → T013 → T014 → T015 → T016 → T019 → T020 → T023
```

### Within Each User Story

- Core class implementation before orchestrator wiring
- Orchestrator wiring before tests (need real interface to test against)
- Tests last within each story but before moving to next story

### Parallel Opportunities

- T004 ‖ T005 (both Phase 2, different files)
- T007 (dashboard.py) ‖ T013 (whatsapp_notifier.py) — different files, after Phase 2
- T011 ‖ T012 (both US1, different files)
- T018 (US2 tests) ‖ T021 (US3 tests)
- T022 ‖ T023 ‖ T024 (Phase 6, independent)

---

## Parallel Example: Phase 3 + Phase 4 (after Phase 2 complete)

```bash
# Once T003 and T006 are done, these can run simultaneously:

Agent A (US1 — Dashboard):
  T007 → T008 → T009 → T010 → T011 → T012

Agent B (US2 — Alerts):
  T013 → T014 → T015 → T016 → T017 → T018
```

---

## Implementation Strategy

### MVP (User Story 1 Only)

1. Complete Phase 1 + Phase 2 (T001–T006)
2. Complete Phase 3 US1 (T007–T012)
3. **STOP AND VALIDATE**: `python main.py` shows dashboard with no Twilio configured
4. Dashboard visible → bot unchanged → safe to ship US1 independently

### Incremental Delivery

1. Phase 1 + 2 → Module skeleton ready
2. Phase 3 (US1) → Terminal dashboard live → **validate independently**
3. Phase 4 (US2) → WhatsApp alerts → **validate with `--test` CLI**
4. Phase 5 (US3) → Daily summary → **validate with `--date` CLI**
5. Phase 6 → Coverage gate passed (SC-006) → branch ready for PR

### Wiring Pattern (all hooks follow same pattern)

```python
# In each orchestrator hook point:
if self._dashboard is not None:
    self._dashboard.update(state)

if self._notifier is not None:
    self._notifier.send(event)
```

No import-time dependency — monitoring services are optional and default to `None`.

---

## Notes

- **[P]** = different files, no dependency on incomplete tasks — safe to run in parallel
- **[USn]** maps task to user story for independent traceability
- T013 is the largest single task — allow 2–3 implementation iterations for executor + error logging
- T007 second largest — rich.Live + Layout rendering has Windows terminal edge cases; test degraded mode explicitly
- `_twilio_client` DI pattern in T013 is mandatory for T018 to work without real credentials
- Drawdown flag guard in T016 is important — without it, every H1 bar after breach sends a repeat alert
