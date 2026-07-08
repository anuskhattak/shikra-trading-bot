# Implementation Plan: ML Signal Quality Filter

**Branch**: `010-ml-signal-filter` | **Date**: 2026-07-02 | **Spec**: [spec.md](spec.md)
**Input**: Feature specification from `/specs/010-ml-signal-filter/spec.md`

---

## Summary

Add a Phase 2 XGBoost ML gate (Stage 3.5) to the Shikra pipeline. The gate sits between the rule-based filter evaluation (Stage 3) and risk calculation (Stage 4). Three new concerns are introduced: (1) a training data pipeline that labels backtest trade outcomes and joins them with signal features via `signal_id`; (2) a standalone training script that produces a deployable `signal_filter.joblib`; (3) an inference module that loads the model and calls `predict()` inside `run_pipeline()`. The entire ML gate is disabled by default and activates only when `ml.enabled: true` and the model file exists.

---

## Technical Context

**Language/Version**: Python 3.10+
**New Dependencies**: `xgboost`, `scikit-learn`, `joblib` (add to `requirements.txt`)
**Existing Dependencies Used**: `pandas` (already present), `loguru` (already present)
**Storage**: `backtest/models/signal_filter.joblib` + `backtest/models/feature_columns.json`
**Testing**: pytest — ML tests use pre-built synthetic joblib model; no live MT5 required
**Target Platform**: Windows (same as rest of project)
**Performance Goals**: SC-001 (< 10ms per inference), SC-002 (< 60s training on 1k rows)
**Constraints**: No MT5 imports in `src/ml/`; fail-open on inference error (FR-007); feature set must be identical between training and inference (FR-003)

---

## Constitution Check

| Guarantee | Requirement | Status |
|-----------|-------------|--------|
| Signal Integrity | ML gate uses same features in training and inference — no look-ahead bias | ✅ PASS — FR-003; features extracted at decision time from PipelineContext, not future data |
| Risk First | ML gate is placed BEFORE risk calculation — blocked signals never get SL/TP/lot | ✅ PASS — Stage 3.5 short-circuits before Stage 4 |
| Risk First | ML is fail-open — a missing model or inference error never blocks valid signals | ✅ PASS — FR-007; `SignalFilter.from_config()` returns None if model missing |
| Auditability | `ml_confidence` stored in PipelineContext and exported to signal JSONL | ✅ PASS — FR-008 |
| Quality Gates | Unit test coverage ≥ 80% for `src/ml/` | ✅ PLANNED — SC-003 |
| Quality Gates | ML enabled: false by default — no accidental live blocking without trained model | ✅ PASS — FR-006 |

**Constitution result: PASS — all gates satisfied.**

---

## Architecture

```
BACKTEST MODE
─────────────────────────────────────────────────────────────────
BacktestEngine.run()
    └─► run_pipeline() × N bars
    └─► export_signals()   → signals_<ts>.jsonl  (24 fields incl. signal_id)
    └─► _write_trades_csv() → trades_<ts>.csv    (signal_id + exit_type)
    └─► build_ml_dataset() → ml_dataset_<ts>.csv (13 features + label)

TRAINING
─────────────────────────────────────────────────────────────────
python -m src.ml.model_trainer
    └─► load ml_dataset_*.csv
    └─► pd.get_dummies (categorical encoding)
    └─► train_test_split (80/20)
    └─► XGBClassifier.fit()
    └─► evaluate (precision / recall / F1)
    └─► joblib.dump → backtest/models/signal_filter.joblib
    └─► json.dump  → backtest/models/feature_columns.json

LIVE INFERENCE (after ml.enabled: true)
─────────────────────────────────────────────────────────────────
run_pipeline()
    Stage 0: H4 bias
    Stage 1: ATR
    Stage 2: SMC detection
    Stage 3: Filters (session / spread / volatility)
        └─► if BLOCKED → return ctx
    Stage 3.5: ML gate  ← NEW
        └─► extract_features(ctx) → 14-key dict
        └─► SignalFilter.predict() → win_probability (0.0–1.0)
        └─► ctx.ml_confidence = probability
        └─► if prob < threshold (0.65) → return ctx (risk_calc = None)
    Stage 4: Risk calculation (SL / TP / lot)
```

---

## Project Structure

### Documentation (this feature)

```text
specs/010-ml-signal-filter/
├── spec.md              ← feature specification (user stories, FR, features)
├── plan.md              ← this file
├── tasks.md             ← task list with phases
└── checklists/
    └── implementation.md ← per-task verification checklist
```

### Source Code

```text
src/ml/
├── __init__.py           — package marker
├── signal_filter.py      — SignalFilter class + extract_features()
└── model_trainer.py      — training script (CLI: python -m src.ml.model_trainer)

src/backtest/
├── ml_dataset_builder.py — joins signals JSONL + trades CSV → labeled CSV (NEW)
└── signal_exporter.py    — MODIFIED: add signal_id + 10 ML feature fields

src/orchestrator/
├── models.py             — MODIFIED: add ml_confidence field to PipelineContext
└── pipeline.py           — MODIFIED: add Stage 3.5 + ml_filter parameter

config.yaml               — MODIFIED: add ml.enabled: false
run_backtest.py           — NEW: easy entry point (python run_backtest.py)

backtest/models/          — model artifact directory (gitignored, created at training time)
├── signal_filter.joblib
└── feature_columns.json

tests/unit/
├── test_ml_signal_filter.py    — SignalFilter.predict(), extract_features(), from_config()
└── test_ml_dataset_builder.py  — build_ml_dataset() join logic + label encoding
```

---

## Key Design Decisions

### D-001: Stage 3.5 Position (Post-Filter, Pre-Risk)
ML model is trained on signals where `trade_placed=True` (all filters passed). Placing inference at Stage 3.5 ensures the same distribution — the model was never exposed to filter-blocked signals during training, so it must not be called for them during inference. Moving to Stage 4.5 would add no value (risk calc outputs are not model features). See spec FR-003.

### D-002: Fail-Open on Missing Model / Inference Error
`SignalFilter.from_config()` returns `None` if `ml.enabled: false` or the joblib file does not exist. Stage 3.5 in `run_pipeline()` only runs when `ml_filter is not None`. An exception inside `predict()` is caught and logged as a warning — the pipeline continues to Stage 4. This ensures a corrupt model never shuts down live trading. See spec FR-007.

### D-003: `signal_id` as Join Key
Each `PipelineContext` already has a `signal_id` (UUID). `signal_exporter.py` writes it to JSONL; `BacktestEngine._write_trades_csv()` writes it to the trades CSV via `SimulatedPosition.signal_id`. `ml_dataset_builder.py` joins on this key. See spec FR-001.

### D-004: `pd.get_dummies` for Categorical Encoding (Both Training and Inference)
One-hot encoding via `pd.get_dummies` is applied identically in `model_trainer.py` and `SignalFilter.predict()`. `feature_columns.json` stores the exact column list from training; `df.reindex(columns=self._columns, fill_value=0)` aligns inference DataFrame to training shape, handling any unseen categories gracefully. See spec FR-004, FR-005.

### D-005: XGBoost Binary Classifier
`XGBClassifier` with `predict_proba()[:, 1]` returns win probability. Binary (not multi-class) because the label is win=1/loss=0. `n_estimators=200`, `max_depth=4`, `learning_rate=0.05` — conservative hyperparameters suitable for small datasets (< 5,000 rows). These can be tuned once more data is available.

### D-006: `ml.enabled: false` Default
The entire ML gate is disabled by default. This prevents accidental blocking before a model is trained. Activating ML requires: (1) run backtest to collect data, (2) run `model_trainer.py`, (3) set `ml.enabled: true` in `config.yaml`. See spec FR-006.

### D-007: New `run_backtest.py` Entry Point
`python run_backtest.py` is simpler than `python -m src.backtest.backtest_engine`. It matches the style of `main.py` (live trading entry point) already at the repo root.

---

## Module Breakdown

### `src/backtest/ml_dataset_builder.py` (NEW)
- `build_ml_dataset(signals_path, trades_path, output_path) -> int`
  - `_load_outcomes(trades_path) -> dict[signal_id, exit_type]`
  - `_join_signals_with_outcomes(signals_path, outcomes) -> list[dict]`
  - Label: `1 if exit_type in ("TP1", "TP2") else 0`
  - Returns row count written

### `src/backtest/signal_exporter.py` (MODIFIED)
- Add `signal_id` field (join key — FR-001)
- Add 10 new ML feature fields: `h4_bias`, `h4_bias_strength`, `session_label`, `atr_d1`, `spread_ratio`, `fvg_present`, `ob_present`, `liq_sweep_present`, `hour_of_day`, `day_of_week`
- Import `get_current_session` from `src.filters.session_filter`

### `src/ml/signal_filter.py` (NEW)
- `SignalFilter.__init__(model_path: Path)` — loads joblib + feature_columns.json
- `SignalFilter.predict(raw_features: dict) -> float` — returns win probability
- `SignalFilter.from_config(config: dict) -> Optional[SignalFilter]` — returns None if disabled/missing
- `extract_features(ctx: PipelineContext, config: dict) -> dict` — extracts 14-feature dict

### `src/ml/model_trainer.py` (NEW)
- CLI entry point: `python -m src.ml.model_trainer [--dataset GLOB] [--out DIR]`
- `load_datasets(paths) -> pd.DataFrame`
- `prepare_features(df) -> (X, y, columns)`
- `train(X_train, y_train) -> XGBClassifier`
- `evaluate(model, X_test, y_test) -> None` — prints precision/recall/F1
- `save_artifacts(model, columns, out_dir) -> None`

### `src/orchestrator/models.py` (MODIFIED)
- Add `ml_confidence: Optional[float] = None` to `PipelineContext`

### `src/orchestrator/pipeline.py` (MODIFIED)
- Add `ml_filter: SignalFilter | None = None` parameter to `run_pipeline()`
- Add Stage 3.5 block between Stage 3 and Stage 4

### `src/backtest/backtest_engine.py` (MODIFIED)
- Import `build_ml_dataset`
- After `_write_trades_csv()`: call `build_ml_dataset()` and log row count
- Add `ml_dataset` key to `output_paths`

### `config.yaml` (MODIFIED)
- Add `enabled: false` to `ml:` section

### `run_backtest.py` (NEW)
- `main()`: parse `--config`, load YAML, instantiate `BacktestEngine`, call `.run()`, log summary

---

## Integration Points

| This module | Calls | Method | Purpose |
|-------------|-------|--------|---------|
| `signal_filter.py` | `src.filters.session_filter` | `get_current_session()` | Session label for features |
| `signal_filter.py` | `src.filters.volatility_filter` | `classify_regime()` | Volatility regime for features |
| `pipeline.py` | `src.ml.signal_filter` | `SignalFilter.predict()` | Stage 3.5 ML gate |
| `backtest_engine.py` | `src.backtest.ml_dataset_builder` | `build_ml_dataset()` | Auto-generate training data |
| `signal_exporter.py` | `src.filters.session_filter` | `get_current_session()` | Session label in JSONL |

---

## Config Changes

```yaml
ml:
  enabled: false                 # set true after training model
  confidence_threshold: 0.65     # minimum win probability to allow trade
  model_path: backtest/models/   # directory containing signal_filter.joblib
```

---

## Risks

1. **Small training dataset**: First backtest may produce < 100 labeled rows — too few for reliable XGBoost. Mitigation: document minimum ~300 rows recommendation; model_trainer prints row count before training.
2. **Feature drift**: If SMC engine changes after model is trained, feature distributions shift. Mitigation: retrain after any SMC or filter logic change; `feature_columns.json` version mismatch will cause shape error at inference (surfaced early via logging).
3. **Class imbalance**: Win rate may be < 50% (typical for untested strategies). Mitigation: model_trainer prints class balance before training; XGBoost handles moderate imbalance natively.
