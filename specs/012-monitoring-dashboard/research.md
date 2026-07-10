# Research: spec012 Monitoring Dashboard & WhatsApp Alerts

**Date**: 2026-07-10
**Branch**: `012-monitoring-dashboard`

---

## Decision 1 — Rich Live Display Approach

**Decision**: Use `rich.live.Live` context manager wrapping a `rich.layout.Layout` with two panels — a stats table on top, open positions table below, filter log on the right.

**Rationale**: `rich.Live` handles terminal refresh in-place without clearing the screen. It runs in the same thread as the main loop using a background refresh thread (interval-based). No separate process or subprocess needed. Works in Windows terminal, PowerShell, and cmd.

**Alternatives considered**:
- `curses` — cross-platform issues on Windows; much harder to style
- Separate monitoring process — adds IPC complexity; overkill for single-user terminal
- `blessed` — less active library; `rich` is the de-facto standard

**Integration**: `rich.Live` is started as a context manager in `StrategyOrchestrator.run()`. The dashboard object holds a `DashboardState` dataclass that the orchestrator updates on each bar event. `Live.update()` is called after each state mutation.

---

## Decision 2 — WhatsApp Delivery: Twilio SDK + Background Thread

**Decision**: Use `twilio` Python SDK (`twilio>=8.0`). Delivery happens in a `concurrent.futures.ThreadPoolExecutor` with `max_workers=1` (single sender thread, FIFO queue). This guarantees non-blocking delivery with at most 1 in-flight HTTP call at a time.

**Rationale**: Twilio WhatsApp sandbox is the fastest path to a working WhatsApp integration without Meta Business Manager approval. `ThreadPoolExecutor` gives us a future-based pattern that's easy to unit-test with mocks. `max_workers=1` prevents flood of concurrent Twilio calls.

**Alternatives considered**:
- `asyncio` + `httpx` — would require making the entire orchestrator async; too large a refactor
- WhatsApp Business Cloud API directly — requires Meta Business account, app review; too slow to set up
- `threading.Thread(daemon=True)` per alert — no queue limit; could pile up on slow network

**Twilio setup**:
- Credentials: `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` in `.env`
- From number: `TWILIO_FROM_WHATSAPP` (e.g., `whatsapp:+14155238886`)
- To number: `ALERT_TO_WHATSAPP` (e.g., `whatsapp:+923001234567`)
- Sandbox opt-in: recipient must text "join <sandbox-keyword>" once to Twilio number

**Failure handling**: If `ThreadPoolExecutor` future raises, exception is caught in done-callback, logged to `logs/alert_errors.json`, bot continues.

---

## Decision 3 — Daily Summary Trigger

**Decision**: The daily summary is triggered by the `_on_d1_bar()` hook already present in `StrategyOrchestrator`. D1 bar closes at 00:00 broker time (close of MT5 trading day). The summary is generated for the *previous* calendar date.

**Rationale**: Re-using the existing D1 bar event avoids adding a separate scheduler thread. D1 bar close at 00:00 naturally marks the trading day boundary — all NY session trades have closed by then.

**Alternatives considered**:
- Wall-clock scheduler (`schedule` lib) — adds thread; 21:00 UTC hardcoded; fragile if bot restarts near that time
- `APScheduler` — heavyweight dependency for one daily job

---

## Decision 4 — Dashboard Data Source

**Decision**: Dashboard reads from in-memory `DashboardState` object (updated by orchestrator hooks). It does NOT read from log files or make MT5 API calls.

**Rationale**: Log file reads on every refresh (every 5s) would add I/O latency and potential file-locking conflicts with concurrent writes. MT5 API calls from the dashboard thread would violate the spec's FR-007. In-memory state is always consistent and fast.

---

## Decision 5 — New `src/monitoring/` Module

**Decision**: All monitoring code lives in `src/monitoring/` — a new top-level module parallel to `src/analysis/`, `src/ml/`, etc. The orchestrator imports from it; monitoring never imports from orchestrator (one-way dependency).

**New dependencies to add to `requirements.txt`**:
- `rich>=13.7.0` — console dashboard
- `twilio>=8.0.0` — WhatsApp delivery
