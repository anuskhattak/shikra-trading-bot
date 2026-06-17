# Research: Bot Orchestrator (spec008)

**Branch**: `008-bot-orchestrator` | **Date**: 2026-06-16

---

## Context

The `src/orchestrator/` package was created in spec009 with a functioning H1 bar poll loop, 5-stage pipeline, reconnection logic, and kill-switch. Spec008 must close the remaining gaps: multi-timeframe bar detection, dry-run mode, CLI interface, config validation, and robustness improvements. All decisions below are informed by the existing code and the patterns established in specs 001–009.

---

## Decision 1: H4/D1 Bar Event Detection Strategy

**Question**: How to detect H4 and D1 bar closes without adding extra MT5 round-trips per poll cycle?

**Decision**: Add `poll_all_timeframe_events()` to `bar_monitor.py`. It probes the latest 2 bars for H1, H4, and D1 in a single polling cycle, compares timestamps against stored `last_bar_times`, and fetches full bar history once (shared across all TFs) only when at least one new bar is detected.

**Rationale**: The existing `poll_for_new_bar()` already fetches 150 bars for all 4 TFs on every H1 event. The new function re-uses this one-fetch pattern but fires per-TF events. The 3 extra 2-bar probes (H4, D1) add negligible MT5 overhead (~3ms round-trip each) compared to the 10-second poll interval.

**Alternatives considered**:
- Separate polling threads for H4 and D1 — rejected: adds thread synchronisation complexity; 10-second H1 poll covers all TFs since H4 = 4× H1 and D1 = 24× H1.
- Deriving H4/D1 events from H1 timestamps (every 4th H1 = H4 close) — rejected: fails after weekend gaps, data outages, and DST changes; direct timestamp comparison is more robust.

---

## Decision 2: Dry-Run Mode Design

**Question**: How should dry-run mode suppress orders without forking the pipeline?

**Decision**: Single boolean `dry_run` parameter on `StrategyOrchestrator.__init__()`, enforced with one `if self._dry_run` guard immediately before the `execute_signal()` call. The entire pipeline (ATR, SMC, filters, risk) runs normally; only the actual order submission is suppressed with a log entry.

**Rationale**: Dry-run must be transparent — it should observe all signal generation and filter decisions identically to live mode. Any earlier gate on the `dry_run` flag would hide bugs in the upstream pipeline.

**Alternatives considered**:
- Separate `DryRunExecutionEngine` class — rejected: over-engineered; the real execution engine already has a `preflight` guard; a flag is sufficient.
- Environment variable `SHIKRA_DRY_RUN=1` — rejected: CLI flag is more explicit and auditable in process lists; env vars are for secrets.

---

## Decision 3: CLI Interface

**Question**: What should `main.py`'s command-line interface look like?

**Decision**: Use stdlib `argparse` with two flags: `--config PATH` (default: `config.yaml`) and `--dry-run` (store_true). MT5 credentials remain as environment variables (security best practice; not logged).

**Rationale**: Argparse is zero-dependency, already available in Python 3.10+. Two flags cover the practical needs without scope creep into a full CLI framework (Click, Typer would be overkill).

**Alternatives considered**:
- Click / Typer — rejected: adds a dependency; argparse is sufficient for 2 flags.
- Config file only (`dry_run: true` in config.yaml) — rejected: CLI flags are more ergonomic for one-off test runs; a config-file flag would persist across restarts accidentally.

---

## Decision 4: Config Validation

**Question**: Which config keys should be validated at startup?

**Decision**: Validate only keys whose invalid values cause silent incorrect behaviour (wrong lot sizing, infinite loops, zero-division). Validated keys: `risk.risk_percent` (0 < x ≤ 5), `risk.max_lot_size` (> 0), `risk.min_lot_size` (> 0 and < max_lot_size), `analysis.atr.period` (int > 0), `orchestrator.max_reconnect_retries` (int ≥ 1), `smc_engine.confidence_threshold` (0 < x ≤ 1).

**Rationale**: Validating every possible config key is maintenance-heavy and rarely catches real bugs. The six selected keys are the ones that cause division-by-zero, silently incorrect lot sizes, or infinite reconnection loops when misconfigured.

**Alternatives considered**:
- JSON Schema / Pydantic validation of the entire config — rejected: adds a dependency (Pydantic not in requirements.txt); overkill for a YAML config with well-known structure.
- No validation (let errors surface at runtime) — rejected: misconfigurations in `risk_percent` or `atr.period` can cause the bot to trade with zero lots or infinite ATR periods before any error is visible.

---

## Decision 5: Failed-Order Pause

**Question**: How should the orchestrator respond to consecutive broker-side order failures?

**Decision**: Counter `_consecutive_failures` increments on each non-`ORDER_PLACED` result from `execute_signal()`. When it reaches `max_consecutive_failures` (config, default 3), new entries are blocked (same as kill-switch — position management continues). Counter resets on any successful order placement or on D1 daily reset.

**Rationale**: Consecutive failures typically indicate a broker-side issue (requote storm, margin call, server busy). Pausing entries prevents a runaway retry loop while keeping the bot running to manage existing positions.

**Alternatives considered**:
- Full emergency shutdown on 3 failures — rejected: too aggressive; positions would be orphaned; operator should decide whether to shut down.
- No pause (let each bar retry independently) — rejected: FR-023 explicitly requires a pause; retrying immediately on every bar amplifies the underlying broker issue.

---

## Decision 6: Unhandled Exception Handling in Run Loop

**Question**: Should an unexpected exception in the main loop crash the bot or be caught and logged?

**Decision**: Wrap the `while True` body in `except Exception as exc` after the specific `MT5ConnectionError` handler. Log the full traceback at ERROR level and re-enter the loop. Position management is not interrupted; the operator can deploy the kill-switch to pause entries if they see repeated errors.

**Rationale**: A live trading bot with open positions should not crash silently on an unexpected exception in the signal pipeline. The operator needs time to assess and manually close positions if needed.

**Alternatives considered**:
- Crash immediately and alert — rejected: correct for clean-exit scenarios but dangerous when positions are open; use the kill-switch + monitoring dashboard (spec010) for alerts.
- Suppress and continue silently — rejected: without logging, the operator cannot diagnose the root cause.
