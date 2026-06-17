---
id: PHR-0067
title: spec008-bot-orchestrator-tasks-generated
stage: tasks
date: 2026-06-16
surface: claude-code
model: claude-sonnet-4-6
feature: 008-bot-orchestrator
branch: 008-bot-orchestrator
user: anaskhattak
command: /sp.tasks
labels: [tasks, bot-orchestrator, multi-timeframe, dry-run, config-validation, scheduler]
links:
  spec: specs/008-bot-orchestrator/spec.md
  ticket: ""
  adr: ""
  pr: ""
files:
  - specs/008-bot-orchestrator/tasks.md
tests:
  - n/a (tasks stage)
---

## Prompt

Run /sp.tasks for spec008 bot-orchestrator.

## Response snapshot

Ran `check-prerequisites.ps1 -Json` → FEATURE_DIR = `specs/008-bot-orchestrator/`, AVAILABLE_DOCS = [research.md, data-model.md, contracts/, quickstart.md].

Loaded plan.md (5 implementation phases A–F) and spec.md (5 user stories, P1/P2 priorities).

**Task breakdown:**

| Phase | Story | Task count | Key deliverable |
|-------|-------|-----------|----------------|
| 1 Setup | — | 1 | config.yaml new keys |
| 2 Foundational | — | 1 | TimeframeEvent dataclass in bar_monitor.py |
| 3 US1 (P1) MVP | Bot Lifecycle/Dry-run/Config | 9 | config_validator.py (new), main.py argparse, strategy_orchestrator dry-run + startup banner, 3 test classes |
| 4 US2 (P1) | Multi-TF Scheduler | 6 | poll_all_timeframe_events(), _on_h4_bar(), _on_d1_bar(), run() loop update |
| 5 US3 (P1) | Tick Loop | 1 | Confirm dry-run guard placement (spec009 already complete) |
| 6 US5 (P2) | Error Recovery | 4 | _consecutive_failures pause, unhandled exception catch |
| 7 Polish | — | 3 | pytest runs + quickstart verification |

**Total: 25 tasks** across 2 new files (config_validator.py, test_orchestrator_lifecycle.py) and 6 modified files.

Key parallel groups identified:
- T003 (config_validator.py), T004 (main.py argparse), T006 (strategy_orchestrator init) — all different files, can start simultaneously
- T012 (poll_all_timeframe_events) — parallel with T007/T008 (different file)
- T011, T017 (integration test classes) — parallel with unit test work (different file)

MVP scope defined: Phases 1–3 only (T001–T011), delivering `python main.py --dry-run` with working config validation and dry-run mode.

## Outcome

- ✅ Impact: spec008 fully tasked; 25 atomic, dependency-ordered tasks across 7 phases; parallel execution opportunities documented
- 🧪 Tests: 12 unit tests in test_orchestrator_lifecycle.py (new) + 3 integration test classes in test_orchestrator_mocked.py (existing)
- 📁 Files: specs/008-bot-orchestrator/tasks.md
- 🔁 Next prompts: /sp.implement
- 🧠 Reflection: US3 (Tick Loop) and US4 (Module Integration) were already implemented by spec009 — correctly identified as verification-only tasks (T018) rather than full implementation. MVP scope (US1 only: config validation + dry-run) is a complete, independently shippable increment.

## Evaluation notes (flywheel)

- Failure modes observed: create-phr.sh missing (same as PHR-0065/0066) — fell back to manual PHR creation
- Graders run and results (PASS/FAIL): format check PASS (all 25 tasks have checkbox + ID + story label + file path)
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): n/a
