---
id: PHR-0088
title: spec011 python311 venv tensorflow setup
stage: green
date: 2026-07-10
surface: agent
model: claude-sonnet-4-6
feature: 011-lstm-h4-bias
branch: 011-lstm-h4-bias
user: anaskhattak
command: /sp.phr
labels: [venv, tensorflow, python311, T027, T029, unblock, setup]
links:
  spec: specs/011-lstm-h4-bias/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - C:\venv311tf\ (created — Python 3.11 venv with TF 2.21.0)
tests:
  - T027 coverage run: PENDING (venv ready, not yet executed)
  - T029 real data training: PENDING (venv ready, not yet executed)
---

## Prompt

yaha tak ka saara kaam savekaro and history banao

(Context: User confirmed Python 3.11 already installed on C drive. Goal was to unblock T027 (≥80% coverage) and T029 (real data training) which were blocked because Python 3.14.3 is incompatible with TensorFlow ≤3.12.)

## Response snapshot

- Confirmed Python 3.11 available via py launcher at `C:\Users\dell\AppData\Local\Programs\Python\Python311\python.exe` (3.11.0)
- First venv attempt at `E:\C_Drive_Moved_Safe\forex-trading-bot\.venv311` failed: TF install errored with `[WinError 3] The system cannot find the path specified` when trying to write `saved_model_cli.exe` — caused by long/special path
- Created venv at shorter path `C:\venv311tf` — success
- Installed: `tensorflow==2.21.0`, `scikit-learn`, `pandas`, `numpy`, `pytest`, `pytest-cov`, `pyyaml` — all installed cleanly
- T027 coverage run and T029 training run were PENDING when user interrupted to save progress

## Outcome

- Impact: TensorFlow blocker fully resolved — `C:\venv311tf` is a clean Python 3.11 env with TF 2.21.0 ready to run spec011 tests
- Tests: T027 (coverage ≥ 80%) and T029 (real data training SC-002/SC-007) are now unblocked
- Files: `C:\venv311tf\` (venv, not in repo — gitignored)
- Next prompts:
  1. Run T027: `C:\venv311tf\Scripts\python.exe -m pytest tests/unit/test_lstm_h4_bias.py tests/unit/test_lstm_h4_trainer.py --cov=src.ml.lstm_h4_bias --cov=src.ml.lstm_h4_trainer --cov-report=term-missing`
  2. Run T029: `C:\venv311tf\Scripts\python.exe -m src.ml.lstm_h4_trainer --dataset data/historical/XAUUSD_H4.csv --out backtest/models`
- Reflection: Long Windows paths with spaces break TF's `Scripts/` executable installation — always use a short root path (e.g. `C:\venvXYZ`) for ML venvs on Windows

## Evaluation notes (flywheel)

- Failure modes observed: (1) First venv at long path `E:\C_Drive_Moved_Safe\..\.venv311` → TF install fails with `[WinError 3]` on `saved_model_cli.exe` write; root cause is Windows MAX_PATH or path-with-spaces issue during binary installation; (2) `pip install ... 2>&1` redirect in PowerShell on native executables wraps stderr as ErrorRecord, causing spurious exit 1 — drop stderr redirect for native exe calls
- Graders run and results (PASS/FAIL): TF install at `C:\venv311tf` — PASS; T027/T029 runs — PENDING (interrupted by user)
- Prompt variant (if applicable): null
- Next experiment (smallest change to try): Run `C:\venv311tf\Scripts\python.exe -m pytest` from project root with PYTHONPATH set; confirm all 9 previously-skipped TF tests now run and coverage hits ≥ 80%
