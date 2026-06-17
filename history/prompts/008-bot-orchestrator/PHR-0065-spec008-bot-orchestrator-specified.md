---
id: PHR-0065
title: spec008-bot-orchestrator-specified
stage: spec
date: 2026-06-16
surface: claude-code
model: claude-sonnet-4-6
feature: 008-bot-orchestrator
branch: 008-bot-orchestrator
user: anaskhattak
command: /sp.specify
labels: [spec, bot-orchestrator, main-loop, scheduler, module-integration]
links:
  spec: specs/008-bot-orchestrator/spec.md
  ticket: ""
  adr: ""
  pr: ""
files:
  - specs/008-bot-orchestrator/spec.md
  - specs/008-bot-orchestrator/checklists/requirements.md
tests:
  - n/a (spec stage — no tests yet)
---

## Prompt

Run /sp.specify for spec008 bot-orchestrator — main.py entry point, H1/H4/D1 bar scheduler, tick loop, full module integration for the Shikra XAUUSD trading bot.

Context: specs 001–007 and 009 are all complete and merged to master. spec008 is the missing glue — the main entry point and orchestration layer that wires all existing modules (MT5 connector, SMC engine, ATR calibration, H4 bias, filters, risk, execution, backtest) into a single running bot.

## Response snapshot

Created branch `008-bot-orchestrator` and wrote `specs/008-bot-orchestrator/spec.md` covering:

- **5 User Stories**: Bot lifecycle (P1), multi-timeframe bar scheduler (P1), tick loop for position management (P1), module integration pipeline (P2), emergency shutdown and error recovery (P2).
- **26 Functional Requirements** across: lifecycle, bar event scheduler (H1/H4/D1), tick loop, module integration, error handling/safety, configuration.
- **8 Success Criteria**: startup time <5s, clean stop <10s, pipeline step ordering, tick lag <1s, reconnection recovery, dry-run 100-bar test, no NaN in EntrySignal, 80% test coverage.
- **5 Key Entities**: BotState, BarEvent, PipelineResult, TickEvent, ModuleRegistry.
- **6 Edge Cases** identified.
- **Assumptions** section clarifying module dependencies and dry-run behaviour.

Checklist `specs/008-bot-orchestrator/checklists/requirements.md` — all items pass, no [NEEDS CLARIFICATION] markers.

## Outcome

- ✅ Impact: spec008 fully specified; ready to proceed to /sp.plan
- 🧪 Tests: n/a at spec stage
- 📁 Files: specs/008-bot-orchestrator/spec.md, specs/008-bot-orchestrator/checklists/requirements.md
- 🔁 Next prompts: /sp.plan → /sp.tasks → /sp.implement
- 🧠 Reflection: spec008 is the most integration-heavy spec in the project — carefully covered the pipeline step ordering (D1→H4→H1), tick loop safety invariants, and emergency shutdown as first-class requirements rather than afterthoughts.

## Evaluation notes (flywheel)

- Failure modes observed: create-new-feature.ps1 had a parameter parsing issue with the em-dash in the feature description but the branch and spec file were created successfully.
- Graders run and results (PASS/FAIL): checklist validation PASS (all 16 items)
- Prompt variant (if applicable): n/a
- Next experiment (smallest change to try): quote the feature description more carefully when calling the PowerShell script to avoid em-dash parsing issues
