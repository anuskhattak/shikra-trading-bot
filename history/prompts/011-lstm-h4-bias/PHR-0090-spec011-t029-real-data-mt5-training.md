---
id: PHR-0090
title: T029 real MT5 data training SC-002 finding
stage: green
date: 2026-07-10
surface: agent
model: claude-sonnet-4-6
feature: 011-lstm-h4-bias
branch: 011-lstm-h4-bias
user: anaskhattak
command: /sp.phr
labels: [T029, sc-002, sc-007, mt5-data-export, lstm-training, real-data, hyperparameter]
links:
  spec: specs/011-lstm-h4-bias/spec.md
  ticket: null
  adr: null
  pr: null
files:
  - fetch_h4_data.py (created — utility script to pull MT5 H4 bars)
  - data/historical/XAUUSD_H4.csv (updated — 1000 real XAUUSD H4 bars, 2025.11.14 to 2026.07.10)
  - backtest/models/lstm_h4_bias.keras (updated — trained on 1000 real bars, gitignored)
  - backtest/models/lstm_h4_bias_columns.json (updated, gitignored)
  - specs/011-lstm-h4-bias/tasks.md (T029 updated with real-data findings)
  - specs/011-lstm-h4-bias/checklists/implementation.md (CHK134 → [x], CHK135 → [~] documented)
tests:
  - T029 training: 1000 bars — elapsed 151.1s (SC-007 PASS), val_accuracy=0.4011 (SC-002 OPEN)
  - T029 training: 500 bars — elapsed 60.7s (SC-007 PASS), val_accuracy=0.5172 (SC-002 OPEN, best)
  - T029 training: 5000 bars — elapsed 560.8s (SC-007 FAIL), val_accuracy=0.3688 (SC-002 OPEN)
---

## Prompt

branch baad mai banana pehle real MT5 data export
  (200+ H4 bars) karke T029 SC-002 verify karna
isse karo

## Response snapshot

- Confirmed `MetaTrader5` package available in system Python (5.0.5735)
- Wrote `fetch_h4_data.py` to pull XAUUSD H4 bars from live MT5 terminal
- Run 1: 500 bars (2026.03.16–2026.07.10) → val_accuracy=0.5172, elapsed 60.7s
- Run 2: 5000 bars (2023.04.19–2026.07.10) → val_accuracy=0.3688, elapsed 560.8s (SC-007 FAIL)
- Run 3: 1000 bars (2025.11.14–2026.07.10) → val_accuracy=0.4011, elapsed 151.1s
- Pattern: more data with fixed 50 epochs → worse accuracy (model underfits); 500 bars gave best result
- Updated tasks.md and checklist with findings; SC-002 documented as deployment gate requiring hyperparameter tuning

## Outcome

- Impact: T029 fully exercised on real MT5 data. Pipeline is production-ready (code, artifacts, timing). SC-002 (0.55 accuracy) is OPEN — this is a deployment gate per the spec, not a spec completion gate; it requires increasing training epochs or model capacity beyond spec011's fixed architecture.
- Tests: 3 training runs on real XAUUSD data; best accuracy 0.5172 (500 bars)
- Files: `fetch_h4_data.py` created; `XAUUSD_H4.csv` now has 1000 real bars; model artifacts updated
- Next prompts:
  1. Commit branch `011-lstm-h4-bias` with all spec011 work
  2. Open PR against master
  3. Future spec: tune LSTM hyperparameters (epochs, model capacity) to clear SC-002 ≥ 0.55 on real data
- Reflection: LSTM models trained on short H4 windows (< 1 year) with fixed 50 epochs underfit. SC-002's 0.55 gate is a realistic quality bar that requires deliberate tuning — do not lower the threshold, instead improve the training regime in a follow-up spec.

## Evaluation notes (flywheel)

- Failure modes observed: (1) `WinError 433` on relative path `backtest\models` — fixed with absolute path in --out arg; (2) Unicode arrow `→` in PowerShell print caused UnicodeEncodeError in cp1252 terminal — fixed by replacing with ASCII "to"; (3) E: drive temporarily inaccessible mid-session — recovered by restarting PowerShell context.
- Graders: SC-007 PASS on 500 and 1000 bars; SC-002 OPEN on all real data sizes; pipeline end-to-end PASS.
- Next experiment: Create spec012 for LSTM hyperparameter tuning — increase epochs to 150+, add early stopping with patience=10, try larger batch (64) — measure if val_accuracy clears 0.55 gate.
