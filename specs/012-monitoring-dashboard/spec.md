# Feature Specification: Monitoring Dashboard & WhatsApp Alerts

**Feature Branch**: `012-monitoring-dashboard`
**Created**: 2026-07-10
**Status**: Draft
**Spec**: spec012

---

## Overview

The bot currently runs silently — trades fire, filters reject, drawdown accumulates, but the operator has no real-time visibility while the bot is running and no push notifications when something critical happens. This spec adds two independent monitoring layers:

1. **Console Dashboard** — a live terminal panel showing bot state at a glance while running
2. **WhatsApp Alerts** — push notifications for critical trade events sent to the operator's WhatsApp
3. **Daily Summary Log** — an end-of-day structured summary written to disk and optionally sent via WhatsApp

All three layers are read-only observers — they consume existing event data from `logs/trades.json`, `logs/risk_events.json`, `logs/connection_events.json`, and `logs/filter_decisions.json` (written by spec008). No trade logic is modified.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 — Real-Time Console Dashboard (Priority: P1)

The operator starts the bot and can see a live terminal panel that auto-refreshes every few seconds showing: account balance, equity, daily PnL, open positions, current session, volatility regime, last signal, and filter decisions. Without this, the operator must dig into log files to know what the bot is doing.

**Why this priority**: Without any live view, the operator is blind while the bot is running. This is the most basic operational requirement for a live trading system.

**Independent Test**: Start the bot with `python main.py` — a dashboard panel appears in the terminal and updates live. It shows correct balance, session, and at least one open position entry. Can be tested without WhatsApp credentials.

**Acceptance Scenarios**:

1. **Given** the bot is running, **When** the operator looks at the terminal, **Then** a dashboard panel is visible showing balance, equity, daily PnL, open positions count, current session, and regime
2. **Given** a new H1 bar fires, **When** a signal is generated or rejected, **Then** the dashboard "Last Signal" row updates within the next refresh cycle (≤ 5 seconds)
3. **Given** a position is opened, **When** the dashboard refreshes, **Then** the open position appears with direction, entry price, and live PnL
4. **Given** daily drawdown limit is hit, **When** the dashboard refreshes, **Then** the status field shows "HALTED — DD LIMIT" in a distinct color
5. **Given** MT5 disconnects, **When** the dashboard refreshes, **Then** status shows "DISCONNECTED" and connection age

---

### User Story 2 — WhatsApp Push Alerts (Priority: P1)

The operator is away from the terminal (sleeping, at work) and receives a WhatsApp message on their phone when: a trade opens, a trade closes (with PnL), SL is hit, TP1 or TP2 is reached, daily drawdown limit is breached, or MT5 disconnects. Without this, the operator cannot respond to critical events in time.

**Why this priority**: Live trading without alerts is dangerous — a drawdown breach or MT5 disconnect can go unnoticed for hours. Alerts are as critical as the dashboard for production use.

**Independent Test**: Configure Twilio WhatsApp sandbox credentials in `.env` and trigger a mock trade event — a WhatsApp message arrives on the configured phone number within 30 seconds. Can be tested in isolation using `python -m src.monitoring.whatsapp_notifier --test`.

**Acceptance Scenarios**:

1. **Given** a trade entry order is placed, **When** the order is confirmed by the broker, **Then** a WhatsApp message is sent within 10 seconds: direction, entry price, lot size, SL, TP1, TP2
2. **Given** SL is hit, **When** the position closes at a loss, **Then** a WhatsApp message is sent: "SL HIT — SELL XAUUSD — Loss: -$45.20"
3. **Given** TP1 is reached and 50% position is closed, **When** partial close executes, **Then** a WhatsApp message is sent: "TP1 HIT — partial close — locked $62.50"
4. **Given** TP2 is reached, **When** remaining position closes, **Then** a WhatsApp message is sent with total trade PnL
5. **Given** daily drawdown limit is breached, **When** the guard halts trading, **Then** a WhatsApp message is sent immediately: "⚠️ DRAWDOWN LIMIT HIT — trading halted for today"
6. **Given** MT5 disconnects, **When** reconnection fails after 3 attempts, **Then** a WhatsApp message is sent: "🔴 MT5 DISCONNECTED — manual intervention required"
7. **Given** WhatsApp delivery fails (API error, quota exceeded), **When** the send attempt fails, **Then** the failure is logged to `logs/alert_errors.json` and the bot continues running without crashing

---

### User Story 3 — Daily Summary via WhatsApp + Log (Priority: P2)

At the end of each trading day (configurable time, default 21:00 UTC — after NY session close), the bot sends a WhatsApp summary and writes a JSON file: trades taken, win/loss count, daily PnL, peak drawdown, and regime distribution for the day.

**Why this priority**: Useful for end-of-day review but not critical for real-time safety. Can be deferred without impacting live operation.

**Independent Test**: Trigger the daily summary manually via `python -m src.monitoring.daily_summary --send` — a WhatsApp message with today's stats arrives and `logs/daily_summary_YYYY-MM-DD.json` is written.

**Acceptance Scenarios**:

1. **Given** the daily summary time arrives, **When** the scheduler fires, **Then** `logs/daily_summary_YYYY-MM-DD.json` is written with: date, trades_taken, wins, losses, daily_pnl_usd, peak_drawdown_pct, sessions_active, regime_breakdown
2. **Given** at least one trade was taken today, **When** the summary is generated, **Then** a WhatsApp message is sent summarising the day in plain text
3. **Given** no trades were taken today, **When** the summary is generated, **Then** a WhatsApp message is sent: "No trades today — filters blocked all signals"
4. **Given** WhatsApp delivery fails, **When** the summary send fails, **Then** the JSON file is still written and the failure is logged

---

### Edge Cases

- What happens when WhatsApp API credentials are missing from `.env`? → Alerts silently disabled; bot runs normally; warning logged once at startup
- What happens when the dashboard terminal is too narrow to render the panel? → Dashboard degrades gracefully to a compact single-line status output
- What happens when `trades.json` is corrupted or missing? → Dashboard shows "No data" for affected rows; alert system continues from live events only
- What happens when two events fire simultaneously (TP1 hit + daily summary time)? → Both messages sent independently; no deduplication needed
- What happens when the bot restarts mid-day? → Daily summary counts are recomputed from `trades.json` for the current calendar day
- What happens when the Twilio free tier rate limit is hit? → Alert queued with 1-second delay between sends; queue drops oldest if > 10 messages backlogged

---

## Requirements *(mandatory)*

### Functional Requirements

**Dashboard (FR-001 – FR-008)**

- **FR-001**: The dashboard MUST display the following fields, refreshed every 5 seconds: bot status (RUNNING / HALTED / DISCONNECTED), account balance (USD), account equity (USD), daily PnL (USD and %), open positions count, current trading session, volatility regime, and last signal summary
- **FR-002**: The dashboard MUST display each open position as a row: symbol, direction (BUY/SELL), lot size, entry price, current price, and live PnL in USD
- **FR-003**: The dashboard MUST display the last 5 filter decisions (timestamp + reason signal was accepted or rejected)
- **FR-004**: When daily drawdown limit is active, the status field MUST display in a visually distinct style (e.g., red color) so the operator immediately notices the halt
- **FR-005**: The dashboard MUST render inside the same terminal process as the bot (no separate window required)
- **FR-006**: The dashboard MUST gracefully degrade if the terminal does not support rich rendering — falling back to plain-text periodic status lines
- **FR-007**: Dashboard data MUST be read from the in-memory bot state and existing log files — it MUST NOT make additional MT5 API calls
- **FR-008**: The dashboard MUST be togglable via config (`monitoring.dashboard_enabled: true/false`) without restarting the bot logic

**WhatsApp Alerts (FR-009 – FR-016)**

- **FR-009**: The alert system MUST support Twilio WhatsApp sandbox as the delivery provider, configured via `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_WHATSAPP`, `ALERT_TO_WHATSAPP` in `.env`
- **FR-010**: The following events MUST trigger a WhatsApp alert: trade entry confirmed, SL hit (with loss amount), TP1 hit (with locked PnL), TP2 hit (with total PnL), daily drawdown limit breached, MT5 disconnected after failed reconnection
- **FR-011**: Alert messages MUST include: event type, symbol (XAUUSD), timestamp, and the most relevant numeric value (price, PnL, drawdown %)
- **FR-012**: Alert delivery MUST be non-blocking — a failed or slow delivery MUST NOT delay the bot's trade execution or bar processing
- **FR-013**: Alert failures MUST be logged to `logs/alert_errors.json` with: timestamp, event type, error message, and retry count
- **FR-014**: If WhatsApp credentials are absent from `.env`, the alert system MUST disable itself silently and log one WARNING at startup — the bot MUST continue running normally
- **FR-015**: The alert system MUST be togglable via config (`monitoring.whatsapp_enabled: true/false`)
- **FR-016**: Alert messages MUST be sent in English only; no Urdu/Arabic characters to avoid encoding issues

**Daily Summary (FR-017 – FR-020)**

- **FR-017**: The daily summary MUST be generated once per day at a configurable time (default 21:00 UTC), triggered by the existing bar scheduler
- **FR-018**: The daily summary JSON MUST contain: `date`, `trades_taken`, `wins`, `losses`, `win_rate_pct`, `daily_pnl_usd`, `peak_drawdown_pct`, `sessions_active` (list), `regime_breakdown` (dict of regime → bar count)
- **FR-019**: The daily summary MUST be written to `logs/daily_summary_YYYY-MM-DD.json` regardless of whether WhatsApp delivery succeeds
- **FR-020**: If `monitoring.whatsapp_enabled` is true, the daily summary MUST also be sent as a WhatsApp message in a human-readable format

### Key Entities

- **DashboardState**: In-memory snapshot refreshed every 5s — balance, equity, daily_pnl, open_positions (list), session, regime, last_signal, filter_log (last 5), status
- **AlertEvent**: Represents a single push notification — event_type, symbol, timestamp, message_body, delivery_status, retry_count
- **DailySummary**: End-of-day aggregate — date, trades_taken, wins, losses, win_rate_pct, daily_pnl_usd, peak_drawdown_pct, sessions_active, regime_breakdown

---

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The console dashboard is visible and refreshing within 3 seconds of bot startup
- **SC-002**: Dashboard data is never more than 10 seconds stale during normal operation
- **SC-003**: WhatsApp alert is delivered within 30 seconds of a qualifying trade event under normal network conditions
- **SC-004**: A failed WhatsApp delivery MUST NOT cause the bot to crash or delay any trade by more than 100ms
- **SC-005**: Alert system startup with missing credentials produces exactly one WARNING log line and zero errors — bot continues normally
- **SC-006**: Unit test coverage ≥ 80% for `whatsapp_notifier.py` and `daily_summary.py`
- **SC-007**: Daily summary JSON is written within 60 seconds of the configured summary time
- **SC-008**: Dashboard renders correctly at terminal widths ≥ 80 characters; degrades gracefully below that

---

## Assumptions

- Twilio WhatsApp sandbox is acceptable for now; WhatsApp Business API (production) is a future upgrade
- The operator has one phone number for alerts (single recipient); multi-recipient is out of scope
- Dashboard refresh is terminal-only (no web UI, no REST endpoint)
- Alert queue is in-memory only (not persisted across restarts); alerts generated before startup are not replayed
- Daily summary time (21:00 UTC) aligns with NY session close; configurable via `monitoring.summary_time_utc` in config.yaml
- Email and equity chart visualisation are explicitly deferred to a future spec

---

## Out of Scope

- Email alerts
- Equity curve / matplotlib charts
- Web-based dashboard (browser UI)
- Multi-recipient alert routing
- Telegram integration
- Alert history replay on bot restart
- Alert deduplication (if same event fires twice, two messages are sent)
