# Feature Specification: Bot Orchestrator

**Feature Branch**: `008-bot-orchestrator`  
**Created**: 2026-06-16  
**Status**: Draft  
**Input**: User description: "spec008 bot-orchestrator — main.py entry point, H1/H4/D1 bar scheduler, tick loop, full module integration for the Shikra XAUUSD trading bot"

---

## Overview

The Bot Orchestrator is the central coordination layer of the Shikra trading system. It owns the bot lifecycle (start → run → stop), drives the multi-timeframe bar event scheduler, runs the real-time tick loop, and wires every previously built module into a single coherent pipeline. Without the orchestrator, all individual modules (ATR calibration, H4 bias, SMC engine, filters, risk, execution) exist in isolation and cannot produce live trades.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 — Bot Start, Run, and Graceful Stop (Priority: P1)

A trader launches the bot from the command line. The bot connects to MT5, loads all configuration, initialises every module in dependency order, and begins processing market events. When the trader presses Ctrl+C or issues a stop command, the bot closes cleanly without leaving orphaned positions or corrupt state.

**Why this priority**: Without a working start/run/stop lifecycle, no other bot functionality is accessible. This is the minimal viable entry point for the whole system.

**Independent Test**: Start the bot in dry-run mode against historical data; verify all modules initialise, the main loop runs for at least 10 bar events, and a Ctrl+C exits cleanly with a logged shutdown message.

**Acceptance Scenarios**:

1. **Given** MT5 is running and credentials are configured, **When** the trader runs `python main.py`, **Then** the bot connects to MT5, logs a startup banner with version and account info, and begins the main loop within 5 seconds.
2. **Given** the bot is running, **When** the trader sends a stop signal (Ctrl+C or `stop` command), **Then** all open position management completes its current cycle, no new orders are placed, and the bot logs a clean shutdown message within 10 seconds.
3. **Given** MT5 credentials are invalid or MT5 is not running, **When** the trader runs `python main.py`, **Then** the bot logs a clear connection error, does not enter the main loop, and exits with a non-zero status code.

---

### User Story 2 — Multi-Timeframe Bar Event Scheduler (Priority: P1)

The bot automatically detects when a new H1, H4, or D1 bar has formed and triggers the correct module pipeline for each timeframe without the trader needing to do anything.

**Why this priority**: The entire trading logic is driven by bar events. Without the scheduler, the SMC engine, ATR calibration, and H4 bias have no trigger to execute.

**Independent Test**: Run the scheduler in simulation mode with synthetic bar timestamps; confirm that H1, H4, and D1 events each trigger their designated pipeline steps and do not overlap or skip events.

**Acceptance Scenarios**:

1. **Given** the bot is running, **When** a new H1 bar closes, **Then** the bot sequentially executes: daily reset check → drawdown guard → volatility regime update → session filter → spread filter → news filter → extreme volatility check → H4 ranging check → SMC signal analysis → lot sizing → order entry decision.
2. **Given** the bot is running, **When** a new H4 bar closes, **Then** the bot executes: ATR recalibration → H4 directional bias update → parameter sync to all dependent modules.
3. **Given** the bot is running, **When** a new D1 bar closes, **Then** the bot executes: D1 ATR update → SL distance recalculation → daily trade counter reset.
4. **Given** two timeframe events occur simultaneously (e.g., H4 and H1 close at the same time), **When** the scheduler processes them, **Then** D1 is processed first, then H4, then H1, maintaining correct dependency order.

---

### User Story 3 — Real-Time Tick Loop for Position Management (Priority: P1)

Between bar events, the bot continuously monitors open positions on every incoming price tick, updating trailing stops, triggering partial closes at TP1, and enforcing stop-loss levels without waiting for bar close.

**Why this priority**: Position management must be real-time — waiting for a bar close to move a trailing stop or execute a partial close would result in missed exits and larger drawdowns.

**Independent Test**: Open a simulated position; feed synthetic tick data through the tick loop; verify trailing stop activates after TP1, partial close fires at the correct price, and the basket PnL is tracked continuously.

**Acceptance Scenarios**:

1. **Given** an open position with TP1 not yet hit, **When** the tick price reaches TP1, **Then** the bot closes 50% of the position at TP1 and activates trailing stop logic on the remainder.
2. **Given** an open position with trailing stop active, **When** price moves favourably by 1× H1 ATR, **Then** the trailing stop level is updated to lock in the new floor.
3. **Given** an open position and the tick spread exceeds the configured maximum, **When** the next tick arrives, **Then** no new entries are triggered but existing position management continues uninterrupted.
4. **Given** the daily drawdown limit has been breached, **When** the tick loop runs, **Then** all open positions are closed and no new entries are allowed until the next daily reset.

---

### User Story 4 — Module Integration Pipeline (Priority: P2)

Every module (ATR calibration, H4 bias, SMC engine, session/spread filters, risk calculator, execution engine) works together as a single coordinated pipeline, with outputs from upstream modules automatically flowing as inputs to downstream modules.

**Why this priority**: The value of the individual modules is only realised when they are integrated. A trader should never need to manually wire module outputs together.

**Independent Test**: Run one full H1 pipeline cycle end-to-end with real XAUUSD data; confirm that ATR values from spec006, H4 bias from spec007, SMC signals from spec002, and lot sizes from spec003 all flow correctly into the execution decision.

**Acceptance Scenarios**:

1. **Given** a new H1 bar, **When** the orchestrator runs the pipeline, **Then** the SMC signal receives the current ATR calibration values and H4 bias from the modules built in specs 006 and 007 respectively.
2. **Given** the session filter rejects a signal, **When** the pipeline runs, **Then** the rejection is logged with reason, lot sizing and execution are skipped, and the pipeline moves to the next bar without error.
3. **Given** a valid SMC signal passes all filters, **When** the orchestrator calls the execution engine, **Then** the entry price, stop loss, TP1, TP2, and lot size are all derived from upstream module outputs — no hardcoded values.

---

### User Story 5 — Emergency Shutdown and Error Recovery (Priority: P2)

When critical failures occur (MT5 disconnection, repeated order failures, unhandled exceptions), the bot automatically protects open capital by closing positions and notifying the trader, rather than freezing silently.

**Why this priority**: Silent failures in a live trading bot can result in unmanaged positions and significant capital loss. Automated safe shutdown is a core safety guarantee.

**Independent Test**: Simulate an MT5 disconnection mid-cycle; verify the bot attempts reconnection with backoff, closes all positions if reconnection fails, logs the emergency, and exits cleanly.

**Acceptance Scenarios**:

1. **Given** the bot is running, **When** MT5 connection is lost for more than 5 minutes, **Then** the bot closes all open positions, sends an alert, and exits with an emergency shutdown log entry.
2. **Given** an order placement fails 3 consecutive times, **When** the execution engine reports the failures, **Then** the orchestrator pauses new entries, logs the failures, and continues position management on existing trades.
3. **Given** an unhandled exception occurs anywhere in the pipeline, **When** the exception propagates to the orchestrator, **Then** the bot catches it, logs the full traceback, closes all positions, and shuts down gracefully.

---

### Edge Cases

- What happens when a new bar event arrives while the previous bar's pipeline is still running (slow SMC analysis on long lookback)?
- How does the scheduler handle a large gap in bar data (e.g., weekend close → Monday open with missing bars)?
- What happens if ATR calibration returns zero or NaN values (data feed issue)?
- How does the orchestrator behave if the execution engine module is unavailable at startup (import error, dependency missing)?
- What happens when the bot is stopped mid-order — an order was submitted but confirmation not yet received?
- How is the daily trade counter reset handled if the bot restarts mid-day?

---

## Requirements *(mandatory)*

### Functional Requirements

**Lifecycle**

- **FR-001**: The orchestrator MUST provide a single command-line entry point (`main.py`) that starts the entire bot.
- **FR-002**: The orchestrator MUST initialise all modules in dependency order: MT5 connection → config → ATR calibration → H4 bias → SMC engine → filters → risk → execution.
- **FR-003**: The orchestrator MUST support a dry-run mode that processes all pipeline logic without placing real orders, for safe testing.
- **FR-004**: The orchestrator MUST shut down gracefully when a stop signal is received, completing any in-progress position management cycle before exiting.
- **FR-005**: The orchestrator MUST log a startup banner showing: bot version, connected account number, account balance, and active trading symbol.

**Bar Event Scheduler**

- **FR-006**: The orchestrator MUST detect new H1 bar closings and trigger the full H1 signal pipeline automatically.
- **FR-007**: The orchestrator MUST detect new H4 bar closings and trigger ATR recalibration and H4 bias update automatically.
- **FR-008**: The orchestrator MUST detect new D1 bar closings and trigger D1 ATR update and daily counter reset automatically.
- **FR-009**: When multiple timeframe events occur at the same bar timestamp, the orchestrator MUST process them in the order: D1 → H4 → H1.
- **FR-010**: The H1 pipeline MUST execute steps in this fixed order: daily reset → drawdown guard → volatility regime → session filter → spread filter → news filter → extreme volatility check → H4 ranging check → SMC analysis → lot calculation → order decision.
- **FR-011**: If any filter in the H1 pipeline rejects the signal, the orchestrator MUST skip all downstream steps for that bar and log the rejection reason.

**Tick Loop**

- **FR-012**: The orchestrator MUST run a tick-level monitoring loop that processes every incoming price tick while the bot is active.
- **FR-013**: On each tick, the orchestrator MUST: check MT5 connection health, evaluate spread for new-entry eligibility, and pass the tick to the position manager for trailing stop and partial close updates.
- **FR-014**: The tick loop MUST check daily drawdown on every tick and close all positions immediately if the limit is breached.
- **FR-015**: The tick loop MUST evaluate basket PnL on every tick and trigger basket recovery logic when the basket drawdown threshold is crossed.

**Module Integration**

- **FR-016**: The orchestrator MUST pass ATR calibration outputs (H1 ATR, H4 ATR, D1 ATR, calibrated thresholds) to the SMC engine, H4 bias engine, and risk module before each H1 pipeline run.
- **FR-017**: The orchestrator MUST pass the current H4 directional bias to the SMC signal scorer so the MTF alignment boost is applied correctly.
- **FR-018**: The orchestrator MUST pass the validated EntrySignal (from the SMC engine) to the risk module for lot sizing before calling the execution engine.
- **FR-019**: All inter-module data transfers MUST use the shared data structures defined in earlier specs (EntrySignal, BarData, PositionState) with no ad-hoc dictionaries or loose variables.

**Error Handling and Safety**

- **FR-020**: The orchestrator MUST attempt MT5 reconnection with exponential backoff (up to 5 attempts) on any connection loss.
- **FR-021**: If reconnection fails after all attempts, the orchestrator MUST close all open positions and perform an emergency shutdown.
- **FR-022**: The orchestrator MUST catch and log all unhandled exceptions from any module without crashing silently.
- **FR-023**: After 3 consecutive failed order placements, the orchestrator MUST pause new entries and alert the operator without stopping existing position management.
- **FR-024**: The orchestrator MUST provide a kill-switch mechanism (callable from the command line or via a sentinel file) that immediately halts new entries and triggers a clean shutdown.

**Configuration**

- **FR-025**: All orchestrator behaviour (timeframes, pipeline step order, reconnect attempts, dry-run flag) MUST be configurable via `config.yaml` with no hardcoded values in `main.py`.
- **FR-026**: The orchestrator MUST load and validate configuration at startup, rejecting invalid values (e.g., negative risk percent, zero ATR period) with a descriptive error before the main loop starts.

### Key Entities

- **BotState**: Represents the current lifecycle state of the bot (INITIALISING, RUNNING, PAUSED, STOPPING, EMERGENCY_SHUTDOWN). Governs what actions are permitted at any point.
- **BarEvent**: A timestamped notification that a new bar has closed on a given timeframe (H1, H4, D1). Triggers the corresponding pipeline branch.
- **PipelineResult**: The outcome of one H1 bar pipeline execution — includes which step ran last, whether a signal was generated, rejection reason if filtered, and order outcome if entry was attempted.
- **TickEvent**: A single price update from MT5 containing bid, ask, spread, and timestamp. Drives the tick loop.
- **ModuleRegistry**: A central registry that holds references to all initialised module instances, ensuring a single source of truth for cross-module data sharing.

---

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The bot starts successfully and enters the main loop within 5 seconds of launch when MT5 is available and configuration is valid.
- **SC-002**: The bot responds to a stop signal and exits cleanly within 10 seconds under normal operating conditions.
- **SC-003**: All 10 H1 pipeline steps execute in the correct order on every H1 bar event, with no steps skipped unless a filter explicitly rejects the signal.
- **SC-004**: Position management (trailing stop, partial close, drawdown check) is evaluated on every price tick with a lag of no more than 1 second from tick arrival.
- **SC-005**: The orchestrator recovers from a simulated MT5 disconnection within 60 seconds and resumes normal operation, or performs a clean emergency shutdown if reconnection fails.
- **SC-006**: In dry-run mode, the full pipeline executes end-to-end on at least 100 consecutive H1 bars without errors, producing a pipeline result log for every bar.
- **SC-007**: All inter-module data flows are validated — running the bot on 1 week of historical H1 XAUUSD data produces no `None` or `NaN` values in any EntrySignal field passed to the execution engine.
- **SC-008**: Unit test coverage for the orchestrator's scheduling, pipeline dispatch, and error-handling logic is at or above 80%.

---

## Assumptions

- All modules from specs 001–007 and 009 are complete, tested, and importable as Python modules. The orchestrator does not reimplement any module logic.
- MT5 is installed and running on the same Windows machine as the bot.
- The `config.yaml` file is the single source of all runtime parameters; the orchestrator reads from it but does not modify it.
- Bar detection is based on polling MT5 for the latest bar timestamp on each timeframe; a new bar is confirmed when the timestamp advances.
- The news filter module is integrated as a passive check (returns allow/block for the current time); fetching the actual news calendar is handled inside the filter module, not the orchestrator.
- Dry-run mode uses the same execution engine code path but with a flag that suppresses actual order submission to MT5.
