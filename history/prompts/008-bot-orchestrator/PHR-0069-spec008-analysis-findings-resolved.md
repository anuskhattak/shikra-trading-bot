---
id: PHR-0069
title: spec008-analysis-findings-resolved
stage: misc
date: 2026-06-16
surface: claude-code
model: claude-sonnet-4-6
feature: 008-bot-orchestrator
branch: 008-bot-orchestrator
user: anaskhattak
command: resolve it (follow-up to /sp.analyze)
labels: [remediation, bot-orchestrator, spec-fix, plan-fix, tasks-fix]
links:
  spec: specs/008-bot-orchestrator/spec.md
  ticket: ""
  adr: ""
  pr: ""
files:
  - specs/008-bot-orchestrator/spec.md
  - specs/008-bot-orchestrator/plan.md
  - specs/008-bot-orchestrator/data-model.md
  - specs/008-bot-orchestrator/tasks.md
tests:
  - n/a (remediation stage)
---

## Prompt

resolve it (after /sp.analyze produced 13 findings: 3 HIGH, 6 MEDIUM, 4 LOW)

## Response snapshot

Applied all 13 findings as targeted edits across 4 files. No implementation code was written — only spec artifacts were updated.

**Changes made:**

H1 — plan.md Phase C: Fixed `poll_all_timeframe_events()` return type from 3-tuple to 2-tuple
H2 — spec.md FR-025: Fixed `config.py` → `config.yaml` (2 occurrences)
H3 — tasks.md Phase 5: Added `T018b` test task (`test_manage_positions_runs_in_dry_run`) for US3 coverage

M1 — tasks.md T015: Added explicit note to update `_on_new_bar()` signature to accept `bars_dict: dict` before updating dispatch
M2 — tasks.md T005: Added dry_run merge logic (`args.dry_run or config.get(...).get('dry_run', False)`)
M3 — tasks.md T004: Added `_load_config()` path parameter note
M4 — tasks.md T010: Added `test_keyboard_interrupt_triggers_shutdown` to unit test list
M5 — data-model.md: Replaced `_last_h4_bar_time`/`_last_d1_bar_time` instance field rows with design revision note explaining absorption into `last_bar_times` dict in `run()`
M6 — tasks.md Phase 7: Added T026 to run existing spec009 pipeline tests, verifying US4 module integration is unbroken

L1 — tasks.md Phase 2: Corrected dependency note — T002 can start in parallel with T001 (different files)
L2 — tasks.md T003, T012: Added docstring requirements to validate_config() and poll_all_timeframe_events()
L3 — tasks.md T007, T013: Added pre-check notes for _startup() existence and _h4_bias_service attribute name
L4 — tasks.md T017: Added weekend-gap scenario to TestH4D1Events test class

Final task count: 26 (was 25; +T018b, +T026)
Unit test count: 13 (was 12; +test_manage_positions_runs_in_dry_run)

## Outcome

- ✅ Impact: All 13 analysis findings resolved; artifacts are internally consistent and implementation-ready
- 🧪 Tests: 13 unit tests + 3 integration test classes (now documented in tasks.md notes)
- 📁 Files: spec.md, plan.md, data-model.md, tasks.md
- 🔁 Next prompts: /sp.implement
- 🧠 Reflection: Most impactful fix was M1 (_on_new_bar signature) — this would have caused a TypeError at T015 implementation time. H2 (config.py typo) was the most widespread confusion risk. T018b fills the only P1 user story with zero test coverage.

## Evaluation notes (flywheel)

- Failure modes observed: data-model.md required a Read before Edit (tool safety check triggered)
- Graders run and results (PASS/FAIL): all 13 findings addressed; no unresolved placeholders
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): n/a
