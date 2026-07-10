---
id: PHR-0097
title: spec012 Analyze Remediation — All Issues Fixed
stage: misc
date: 2026-07-10
surface: agent
model: claude-sonnet-4-6
feature: 012-monitoring-dashboard
branch: 012-monitoring-dashboard
user: anaskhattak
command: fix it (post /sp.analyze)
labels: [spec012, remediation, tasks-fixed, main-py-gap, audit-action-mapping, drawdown-detection, last-signal-field, summary-time-drift]
links:
  spec: specs/012-monitoring-dashboard/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - specs/012-monitoring-dashboard/tasks.md
  - specs/012-monitoring-dashboard/data-model.md
  - specs/012-monitoring-dashboard/checklists/implementation.md
tests:
  - none (spec artifact fixes)
---

## Prompt

fix it (user approved remediation of all C1+C2+H1+H2+H3+M1+M3+M4 issues from PHR-0096)

## Response snapshot

Applied 12 targeted edits across tasks.md, data-model.md, and checklists/implementation.md to resolve all critical and high issues found in /sp.analyze. Added T006b (main.py wiring), fixed AuditAction mapping in T015, corrected drawdown detection in T016, added last_signal field to DashboardState, clarified summary_time_utc, resolved peak_drawdown_pct source, added FR-016 ASCII test.

## Outcome

- ✅ Impact: All 2 CRITICAL + 3 HIGH + 3 MEDIUM issues resolved; tasks.md now fully implementable
- 🧪 Tests: none (spec artifact edits)
- 📁 Files: tasks.md, data-model.md, checklists/implementation.md
- 🔁 Next prompts: `/sp.implement` — all blocking issues cleared; start from T001
- 🧠 Reflection: Key discovery: AuditAction.FULL_CLOSE = TP2 only (position_manager.py uses POSITION_EXTERNALLY_CLOSED for SL hits). This made T015 mapping trivial — no price comparison needed, just check action_type. Also: manage_open_positions() already returned list[TradeAuditEntry] — the orchestrator was just discarding it.

## Changes Applied

| Finding | File | Change |
|---------|------|--------|
| C1 (main.py gap) | tasks.md | Added T006b — constructs and passes monitoring services to orchestrator |
| C2 (FULL_CLOSE ambiguity) | tasks.md | Rewrote T015: PARTIAL_CLOSE→TP1_HIT, FULL_CLOSE→TP2_HIT, POSITION_EXTERNALLY_CLOSED→SL_HIT |
| H1 (summary_time_utc 21:00 vs 00:00) | tasks.md | T004: set default "00:00", marked informational; T020: noted D1 bar is actual trigger |
| H2 (last_signal missing) | data-model.md + tasks.md | Added last_signal: str to DashboardState; updated T003, T007, T009 |
| H3 (_check_drawdown() non-existent) | tasks.md | Rewrote T016: use execute_signal() return value + rejection_reason contains "drawdown" |
| M1 (manage_open_positions return discarded) | tasks.md | Removed "(or add close_events return)" from T015; clarified capture pattern |
| M3 (peak_drawdown_pct source) | tasks.md | Added risk_log_path param to T019; specified risk_events.json as source |
| M4 (FR-016 no test) | tasks.md | Added ASCII encode test case to T018 |

## Evaluation notes (flywheel)

- Failure modes observed: none — all edits applied cleanly
- Graders run and results (PASS/FAIL): verified AuditAction enum values in models.py before writing T015 fix
- Prompt variant (if applicable): none
- Next experiment (smallest change to try): always read AuditAction enum early in /sp.analyze for any spec that involves event-driven alerts
