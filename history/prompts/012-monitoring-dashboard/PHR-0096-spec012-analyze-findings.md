---
id: PHR-0096
title: spec012 Analyze — 2 Critical 3 High Findings
stage: misc
date: 2026-07-10
surface: agent
model: claude-sonnet-4-6
feature: 012-monitoring-dashboard
branch: 012-monitoring-dashboard
user: anaskhattak
command: /sp.analyze
labels: [spec012, analyze, critical, main-py-gap, full-close-ambiguity, summary-time-drift, last-signal-missing, check-drawdown-missing]
links:
  spec: specs/012-monitoring-dashboard/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - none (read-only analysis pass)
tests:
  - none
---

## Prompt

/sp.analyze (for spec012 monitoring-dashboard — post /sp.tasks)

## Response snapshot

Cross-artifact analysis of spec.md, plan.md, tasks.md, data-model.md, 3 contracts, and CLAUDE.md constitution. Found 2 CRITICAL + 3 HIGH + 4 MEDIUM + 3 LOW issues. Coverage: 20/20 FRs have tasks, 4 partial. CRITICAL issues block /sp.implement.

## Outcome

- ✅ Impact: Identified 2 blocking issues before implementation begins — prevents wasted implementation work
- 🧪 Tests: none (read-only analysis)
- 📁 Files: none modified
- 🔁 Next prompts: User must approve remediation → fix tasks.md (C1, C2, H3, M1, M4) and data-model.md (H2), then resolve H1 (summary time policy decision), then `/sp.implement`
- 🧠 Reflection: The most important discovery: `manage_open_positions()` already returns `list[TradeAuditEntry]` but the orchestrator discards the return value. T015 says "(or add close_events return from execution engine)" which is wrong — the return already exists. Also: main.py never passes monitoring services to orchestrator — without T006b, all monitoring code is unreachable. Always check the entrypoint.

## Evaluation notes (flywheel)

- Failure modes observed: `.specify/memory/constitution.md` not found — project uses CLAUDE.md directly. Fell back correctly.
- Graders run and results (PASS/FAIL): 2 CRITICAL confirmed by reading actual source (main.py:83-87, execution/models.py AuditAction enum)
- Prompt variant (if applicable): none
- Next experiment (smallest change to try): Check entrypoint (main.py) as first step in every future /sp.analyze run — it's the most common gap

## Key Findings Summary

| ID | Severity | Summary |
|----|----------|---------|
| C1 | CRITICAL | main.py never passes monitoring services to orchestrator — all monitoring is dead code |
| C2 | CRITICAL | AuditAction.FULL_CLOSE covers both SL_HIT and TP2_HIT; T015 can't distinguish without exit-price comparison |
| H1 | HIGH | summary_time_utc: spec says 21:00 UTC, plan config says 00:00 — 3-hour gap |
| H2 | HIGH | FR-001 needs "last_signal" field but DashboardState has no such field |
| H3 | HIGH | plan.md references non-existent _check_drawdown() method; T016 references run_preflight() incorrectly |
| M1 | MEDIUM | manage_open_positions() already returns data; T015 parenthetical "(or add...)" is wrong |
| M2 | MEDIUM | FR-013 lists 4 AlertError fields; data-model.md has 5 (missing message_body in spec) |
| M3 | MEDIUM | peak_drawdown_pct source unresolved — not in trades.json |
| M4 | MEDIUM | FR-016 English-only: no test task validates ASCII encoding of message_body |
| L1-L3 | LOW | Terminology drift, bounded-queue impl gap, sessions_active source in trades.json |
