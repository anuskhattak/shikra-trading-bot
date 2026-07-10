# Implementation Plan: LSTM H4 Bias Predictor

**Branch**: `011-lstm-h4-bias` | **Date**: 2026-07-09 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/specs/011-lstm-h4-bias/spec.md`

---

## Summary

Replace/augment the rule-based `H4BiasService` (spec007) at Stage 0 with a trained LSTM sequence model. Three new concerns are introduced: (1) a labeler that generates directional training labels from raw H4 OHLCV data; (2) a standalone training script that produces a deployable `lstm_h4_bias.keras` model; (3) an inference class `LSTMBiasPredictor` that exposes the **identical** `refresh()` / `get_bias()` / `is_ready()` interface as `H4BiasService` — zero pipeline changes required. An optional `H4BiasEnsemble` wraps both engines for the `augment` mode transition path.

---

## Technical Context

**Language/Version**: Python 3.10+
**New Dependencies**: `tensorflow>=2.16` (Keras 3 bundled) — add to `requirements.txt`
**Existing Dependencies Used**: `pandas`, `numpy`, `scikit-learn` (MinMaxScaler), `loguru`, `PyYAML`
**Storage**: `backtest/models/lstm_h4_bias.keras` + `backtest/models/lstm_h4_bias_columns.json`
**Testing**: pytest with synthetic in-memory weights; no GPU or live MT5 required
**Target Platform**: Windows (same as rest of project); CPU-only inference
**Project Type**: Single Python project under `src/`
**Performance Goals**: SC-001 (< 100 ms per inference on CPU), SC-007 (< 5 min training on full H4 CSV)
**Constraints**: No MT5 imports in `src/ml/`; fail-open on inference error (FR-004); same `H4BiasResult` output type as spec007

---

## Constitution Check

| Guarantee | Requirement | Status |
|-----------|-------------|--------|
| Signal Integrity | LSTM trained on past H4 data only — no look-ahead bias | ✅ PASS — labels derived from future-closed bars in training set; inference uses only past candles |
| Risk First | Fail-open: model missing or inference error → fall back to spec007 rule engine | ✅ PASS — FR-004; `LSTMBiasPredictor.refresh()` catches all exceptions |
| Risk First | Low-confidence predictions forced to `RANGING` (neutral) | ✅ PASS — FR-005; confidence < 0.55 → `Bias.RANGING` |
| Auditability | Every prediction logged at DEBUG: timestamp, bias, strength, mode, latency | ✅ PASS — FR-008 |
| Quality Gates | Unit test coverage ≥ 80% for `src/ml/lstm_h4_bias.py` and `src/ml/lstm_h4_trainer.py` | ✅ PLANNED — SC-006 |
| Quality Gates | All 485 existing tests continue to pass — zero regression | ✅ PLANNED — SC-005; no existing source files deleted or broken |
| Quality Gates | `lstm_enabled: false` by default; rule engine runs unchanged when disabled | ✅ PASS — FR-010 |

**Constitution result: PASS — all guarantees satisfied.**

---

## Architecture

```
TRAINING
──────────────────────────────────────────────────────────────────
python -m src.ml.lstm_h4_trainer
    └─► load data/historical/XAUUSD_H4.csv
    └─► LSTMLabeler.label(df, horizon=4)     → labels: bullish/bearish/neutral per bar
    └─► FeatureBuilder.build(df)             → (n_bars, 7) normalized features
    └─► create_sequences(features, window=64) → (n_samples, 64, 7) 3-D input array
    └─► train_test_split(80/20)
    └─► Keras LSTM model.fit()
    └─► evaluate (accuracy, per-class precision/recall)
    └─► model.save → backtest/models/lstm_h4_bias.keras
    └─► json.dump  → backtest/models/lstm_h4_bias_columns.json

INFERENCE (Stage 0 — every pipeline tick)
──────────────────────────────────────────────────────────────────
run_pipeline()
    Stage 0: bias resolution
        if lstm_enabled=false → H4BiasService.refresh(h4_bars)       [EXISTING]
        if mode=replace       → LSTMBiasPredictor.refresh(h4_bars)   [NEW]
        if mode=augment       → H4BiasEnsemble.refresh(h4_bars)       [NEW]
            ├─► H4BiasService.refresh()   → rule_result
            ├─► LSTMBiasPredictor.refresh() → lstm_result
            └─► if agree → pass shared bias downstream
                else     → force Bias.RANGING

    Stage 1–3.5: unchanged (receive h4_bias_result exactly as before)
```

```
CONFIG (config.yaml additions)
──────────────────────────────────────────────────────────────────
analysis:
  h4_bias:
    lstm_enabled: false          # FR-010 — false by default
    lstm_mode: augment           # "replace" or "augment"
    lstm_lookback_bars: 64       # sequence window fed to model
    lstm_confidence_threshold: 0.55  # below this → RANGING
    lstm_label_horizon: 4        # H4 bars forward for training labels
```

---

## Project Structure

### Documentation (this feature)

```text
specs/011-lstm-h4-bias/
├── plan.md              ← this file
├── research.md          ← Phase 0 output
├── data-model.md        ← Phase 1 output
├── contracts/
│   ├── lstm_bias_predictor.md   ← LSTMBiasPredictor API
│   ├── h4_bias_ensemble.md      ← H4BiasEnsemble API
│   └── lstm_h4_trainer.md       ← H4BiasTrainer API
└── tasks.md             ← Phase 2 output (/sp.tasks command)
```

### Source Code Changes

```text
src/
├── ml/
│   ├── lstm_h4_bias.py         NEW — LSTMBiasPredictor (inference)
│   └── lstm_h4_trainer.py      NEW — H4BiasTrainer + LSTMLabeler + FeatureBuilder
├── analysis/
│   └── h4_bias_ensemble.py     NEW — H4BiasEnsemble (augment mode wrapper)
└── orchestrator/
    └── strategy_orchestrator.py  MODIFY — instantiate LSTM or ensemble from config

tests/
└── unit/
    ├── test_lstm_h4_bias.py     NEW — LSTMBiasPredictor unit tests
    ├── test_lstm_h4_trainer.py  NEW — H4BiasTrainer unit tests
    └── test_h4_bias_ensemble.py NEW — H4BiasEnsemble unit tests

config.yaml                      MODIFY — 4 new keys under analysis.h4_bias
requirements.txt                 MODIFY — add tensorflow>=2.16
```

**Unchanged files (pipeline contract holds):**
- `src/orchestrator/pipeline.py` — zero changes; accepts any object with `refresh/get_bias/is_ready`
- `src/analysis/h4_bias.py` — zero changes; spec007 rule engine untouched
- All of Stage 1–4 and execution/risk modules

---

## Complexity Tracking

> No constitution violations. No complexity exceptions required.

---

## Implementation Phases

### Phase 0 — Feature Engineering & Training (foundation)

**Goal:** Trained model artifact on disk; training script runs end-to-end.

Files:
- `src/ml/lstm_h4_trainer.py` — `LSTMLabeler`, `FeatureBuilder`, `H4BiasTrainer`

Key decisions (see research.md):
- Label horizon = 4 H4 bars; threshold = 0.5 × average true range
- 7 input features per bar (see data-model.md)
- Sequence window = 64 bars
- Keras LSTM(64) → LSTM(32) → Dense(3, softmax)

### Phase 1 — Inference Module

**Goal:** `LSTMBiasPredictor` exposes identical interface to `H4BiasService`; fail-open tested.

Files:
- `src/ml/lstm_h4_bias.py` — `LSTMBiasPredictor` class

### Phase 2 — Augment Mode Ensemble

**Goal:** `H4BiasEnsemble` wraps rule-based + LSTM; agreement logic tested.

Files:
- `src/analysis/h4_bias_ensemble.py` — `H4BiasEnsemble` class

### Phase 3 — Orchestrator Wiring

**Goal:** `StrategyOrchestrator` reads config at startup and instantiates the correct bias service.

Files:
- `src/orchestrator/strategy_orchestrator.py` — factory logic

### Phase 4 — Tests & Regression Guard

**Goal:** ≥ 80% unit coverage on new ML modules; all 485 existing tests still pass.

Files:
- `tests/unit/test_lstm_h4_bias.py`
- `tests/unit/test_lstm_h4_trainer.py`
- `tests/unit/test_h4_bias_ensemble.py`
