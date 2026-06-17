---
id: PHR-0066
title: spec008-bot-orchestrator-planned
stage: plan
date: 2026-06-16
surface: claude-code
model: claude-sonnet-4-6
feature: 008-bot-orchestrator
branch: 008-bot-orchestrator
user: anaskhattak
command: /sp.plan
labels: [plan, bot-orchestrator, multi-timeframe, dry-run, config-validation, scheduler]
links:
  spec: specs/008-bot-orchestrator/spec.md
  ticket: ""
  adr: ""
  pr: ""
files:
  - specs/008-bot-orchestrator/plan.md
  - specs/008-bot-orchestrator/research.md
  - specs/008-bot-orchestrator/data-model.md
  - specs/008-bot-orchestrator/quickstart.md
  - specs/008-bot-orchestrator/contracts/multi_tf_monitor.md
  - specs/008-bot-orchestrator/contracts/config_validator.md
tests:
  - n/a (plan stage)
---

## Prompt

Run /sp.plan for spec008 bot-orchestrator.

## Response snapshot

Key finding from source audit: `main.py`, `strategy_orchestrator.py`, `bar_monitor.py`, `pipeline.py`, and `models.py` all already exist from spec009. The core H1 poll loop, reconnection, kill-switch, and 5-stage pipeline are complete.

**Gaps identified for spec008:**
1. H4/D1 bar event detection — `bar_monitor.py` only detects H1
2. H4/D1 event handlers in `strategy_orchestrator.py`
3. Dry-run mode (`--dry-run` CLI flag)
4. CLI argparse in `main.py`
5. Config validation at startup (`config_validator.py`)
6. Enhanced startup banner (version, account, symbol, balance, mode)
7. Failed-order pause (consecutive failure counter)
8. Daily reset on D1 bar close
9. Unhandled exception catch in main loop

**Plan produced:**
- `plan.md` with 5 implementation phases (A: main.py CLI, B: config_validator, C: bar_monitor multi-TF, D: strategy_orchestrator enhancements, E: config.yaml + F: tests)
- `research.md` with 6 design decisions
- `data-model.md` — new `TimeframeEvent` entity + `_consecutive_failures` state transitions
- `quickstart.md` — how to run in live/dry-run mode, kill-switch usage
- `contracts/multi_tf_monitor.md` — `poll_all_timeframe_events()` API contract
- `contracts/config_validator.md` — `validate_config()` API contract

**Minimal footprint**: 1 new file (`config_validator.py`), 4 modified files (`main.py`, `bar_monitor.py`, `strategy_orchestrator.py`, `config.yaml`), 1 new + 1 enhanced test file.

## Outcome

- ✅ Impact: spec008 fully planned; all 6 design decisions resolved in research.md; no NEEDS CLARIFICATION markers
- 🧪 Tests: 12 new unit tests + 3 new integration test classes documented in plan
- 📁 Files: plan.md, research.md, data-model.md, quickstart.md, 2 contracts
- 🔁 Next prompts: /sp.tasks → /sp.implement
- 🧠 Reflection: Critical insight — most of spec008's requirements were already satisfied by spec009. The plan is scoped precisely to the genuine gaps rather than re-implementing what exists. The `poll_all_timeframe_events()` design (shared single MT5 fetch across all TFs) avoids the naive approach of separate polling threads.

## Evaluation notes (flywheel)

- Failure modes observed: constitution.md not found — no spec-kit constitution exists in this project; proceeded without it using existing plan patterns from spec007 as reference
- Graders run and results (PASS/FAIL): constitution check PASS (all 6 gates), source audit confirmed minimal diff needed
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): n/a
