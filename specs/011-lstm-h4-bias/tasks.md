
# Tasks: LSTM H4 Bias Predictor

**Input**: Design documents from `/specs/011-lstm-h4-bias/`  
**Branch**: `011-lstm-h4-bias`  
**Date**: 2026-07-09  
**Prerequisites**: plan.md ✅ spec.md ✅ research.md ✅ data-model.md ✅ contracts/ ✅

**Tests**: Included — SC-006 explicitly requires ≥ 80% unit coverage for `src/ml/lstm_h4_bias.py` and `src/ml/lstm_h4_trainer.py`.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story. US1 and US2 are both P1 (training then inference). US3 is P2 (augment mode). US4 is P3 (evaluation).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to
- Exact file paths included in all descriptions

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Add new dependencies and config keys; ensure new directories and module init files exist.

- [x] T001 Update `requirements.txt` — append `tensorflow>=2.16` after the `xgboost` line
- [x] T002 Update `config.yaml` — add 5 new keys under `analysis.h4_bias`: `lstm_enabled: false`, `lstm_mode: augment`, `lstm_lookback_bars: 64`, `lstm_confidence_threshold: 0.55`, `lstm_label_horizon: 4`
- [x] T003 [P] Ensure `backtest/models/` directory exists with a `.gitkeep` file; add `backtest/models/*.keras` and `backtest/models/*.json` to `.gitignore` so model artifacts are never committed
- [x] T004 [P] Create `src/ml/__init__.py` if the `src/ml/` package does not yet exist (empty file is fine — signals Python package root)

**Checkpoint**: Dependencies installed, config extended, directory structure ready — no user story work yet.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: `FeatureBuilder` is imported by **both** `src/ml/lstm_h4_trainer.py` (US1 — training) and `src/ml/lstm_h4_bias.py` (US2 — inference). It must be in place before either story can be fully implemented.

**⚠️ CRITICAL**: US1 and US2 both depend on this phase completing first.

- [x] T005 Implement `FeatureBuilder.build(df: pd.DataFrame) -> np.ndarray` in `src/ml/lstm_h4_trainer.py` — compute the 7 scale-invariant per-bar features (`returns`, `log_returns`, `hl_ratio`, `body_ratio`, `upper_wick`, `lower_wick`, `volume_delta`) as defined in `data-model.md`; first row may carry NaN for difference-based features (trainer drops it); NO TensorFlow import at module level (must be importable before TF is installed)

**Checkpoint**: `FeatureBuilder.build()` is importable and correct — US1 and US2 can now proceed in parallel.

---

## Phase 3: User Story 1 — Train LSTM Model on Historical H4 Data (Priority: P1) 🎯 MVP

**Goal**: `H4BiasTrainer.train()` reads `data/historical/XAUUSD_H4.csv`, labels each bar, trains a Keras LSTM, and writes `backtest/models/lstm_h4_bias.keras` + `backtest/models/lstm_h4_bias_columns.json`.

**Independent Test**: Run `python -m src.ml.lstm_h4_trainer --dataset data/historical/XAUUSD_H4.csv --out backtest/models`; verify both artifact files are created and `TrainResult.val_accuracy` is printed to stdout.

### Implementation for User Story 1

- [x] T006 [US1] Implement `TrainResult` dataclass and `LSTMLabeler.label()` in `src/ml/lstm_h4_trainer.py` — forward 4-bar ATR-threshold labeling (0=BULLISH, 1=BEARISH, 2=NEUTRAL); last `horizon` rows receive NaN (trainer must drop them); raise `ValueError` with clear message when input has < 100 bars (FR-009); **terminology note**: training labels use integer classes (0/1/2) and the `class_map` key `"2"` is `"NEUTRAL"` — at inference this maps to `Bias.RANGING` (the spec007 enum value); `NEUTRAL` and `RANGING` are the same concept; all Python runtime code must use `Bias.RANGING`, never a string `"neutral"`
- [x] T007 [US1] Implement `create_sequences()` helper in `src/ml/lstm_h4_trainer.py` — sliding-window over (n_bars, 7) feature array with window=64 produces (N, 64, 7) 3-D input tensor and matching (N,) label array; used by `H4BiasTrainer.train()`
- [x] T008 [US1] Implement `H4BiasTrainer.build_model()` in `src/ml/lstm_h4_trainer.py` — Keras Sequential: `LSTM(64, return_sequences=True, dropout=0.2, recurrent_dropout=0.1)` → `LSTM(32, dropout=0.2)` → `Dense(16, relu)` → `Dense(3, softmax)`; compiled with `adam` optimizer and `sparse_categorical_crossentropy` loss
- [x] T009 [US1] Implement `H4BiasTrainer.train()` end-to-end pipeline in `src/ml/lstm_h4_trainer.py` — CSV load → validate ≥ 100 bars → `LSTMLabeler.label()` → `FeatureBuilder.build()` → drop NaN rows → `MinMaxScaler.fit_transform()` → `create_sequences()` → stratified 80/20 split → `model.fit(epochs=50, batch_size=32, validation_data=...)` → per-class precision/recall → `model.save('lstm_h4_bias.keras')` → `json.dump(columns_manifest)` → return `TrainResult`
- [x] T010 [US1] Add `__main__` CLI block to `src/ml/lstm_h4_trainer.py` — `argparse` with `--dataset` (path to CSV) and `--out` (output directory) flags; print `TrainResult` summary table on completion

### Tests for User Story 1

- [x] T011 [P] [US1] Write unit tests for `FeatureBuilder.build()` in `tests/unit/test_lstm_h4_trainer.py` — verify output shape (n_bars, 7), all 7 feature columns present, no NaN contamination beyond first row, epsilon prevents divide-by-zero on zero-range candles
- [x] T012 [P] [US1] Write unit tests for `LSTMLabeler.label()` in `tests/unit/test_lstm_h4_trainer.py` — verify bullish/bearish/neutral assignment on synthetic ascending/descending/flat price sequences, last 4 rows are NaN, `ValueError` raised on input with 50 bars
- [x] T013 [US1] Write unit tests for `H4BiasTrainer.train()` in `tests/unit/test_lstm_h4_trainer.py` — use a synthetic 150-row CSV in `tmp_path`; assert `.keras` model file written, `columns.json` file written, `TrainResult.val_accuracy > 0.33` (above random chance for 3 classes — catches degenerate training pipelines), `TrainResult.n_training_samples > 0`; note: SC-002's 55% floor applies to real XAUUSD data and is a manual post-training quality gate, not a unit test assertion

**Checkpoint**: Running `python -m src.ml.lstm_h4_trainer` produces `lstm_h4_bias.keras` + `lstm_h4_bias_columns.json`; tests T011-T013 pass.

---

## Phase 4: User Story 2 — Predict H4 Bias During Live Pipeline (Priority: P1)

**Goal**: `LSTMBiasPredictor` exposes the identical `refresh()` / `get_bias()` / `is_ready()` interface as `H4BiasService` (spec007); drops in at Stage 0 with zero pipeline changes; fail-open on every error path.

**Independent Test**: Call `LSTMBiasPredictor.from_config(config)` with a test config pointing to a valid model; call `.refresh(synthetic_64_bars)`; assert return type is `H4BiasResult`, `bias` is a valid `Bias` enum value, `0.0 ≤ strength ≤ 1.0`, no exception raised.

### Implementation for User Story 2

- [x] T014 [US2] Implement `LSTMBiasPredictor.__init__()` in `src/ml/lstm_h4_bias.py` — load `.keras` model via `keras.models.load_model()`, load `lstm_h4_bias_columns.json`, reconstruct `MinMaxScaler` from `scaler_min` / `scaler_scale` fields, validate that feature columns in manifest exactly match the 7 expected columns (FR-007: mismatch → raise descriptive `ValueError`), store lookback_bars and confidence_threshold from config
- [x] T015 [US2] Implement `LSTMBiasPredictor.from_config()` classmethod in `src/ml/lstm_h4_bias.py` — two-branch exception handling (FR-004 vs FR-007): catch `FileNotFoundError` → return `None` + log WARNING (model absent, fail-open); catch `ValueError` from column-mismatch → **re-raise** with the descriptive message (FR-007: pipeline must not start silently with a mismatched model); return `None` when `lstm_enabled=false`; any other unexpected exception → re-raise (do not swallow unknown errors)
- [x] T016 [US2] Implement `LSTMBiasPredictor.refresh()` in `src/ml/lstm_h4_bias.py` — cold-start guard (< lookback_bars → return `H4BiasResult(RANGING, 0.0, 0, now)`), forward-fill NaN OHLCV values (max 3 consecutive; >3 → treat as error → RANGING), convert `h4_bars[-lookback_bars:]` from `list[OHLCVBar]` → `pd.DataFrame` (columns: open, high, low, close, volume), call `FeatureBuilder.build(df)` → `scaler.transform()` → `model.predict(x[None, ...])` → `argmax` / `max` → confidence threshold check (< 0.55 → `Bias.RANGING`, FR-005); **terminology**: when argmax returns class index 2, map to `Bias.RANGING` (not string `"neutral"`) — use `{0: Bias.BULLISH, 1: Bias.BEARISH, 2: Bias.RANGING}` as the index-to-enum mapping → cache result → DEBUG log (bias, strength, latency_ms, mode="lstm"); wrap entire body in try/except → RANGING on any exception (never raises, FR-004)
- [x] T017 [US2] Implement `LSTMBiasPredictor.get_bias()` and `is_ready()` in `src/ml/lstm_h4_bias.py` — `get_bias()` returns cached `H4BiasResult` or `RANGING/0.0` before first refresh; `is_ready()` returns `True` only after at least one successful inference with ≥ lookback_bars input
- [x] T018 [US2] Modify `src/orchestrator/strategy_orchestrator.py` — add factory logic at startup: when `lstm_enabled=true` and `lstm_mode=replace`, call `LSTMBiasPredictor.from_config(config)`; if it returns `None` log WARNING and fall back to `H4BiasService(config)`; when `lstm_enabled=false`, use `H4BiasService(config)` unchanged (FR-010)

### Tests for User Story 2

- [x] T019 [P] [US2] Write unit tests for `LSTMBiasPredictor.from_config()` in `tests/unit/test_lstm_h4_bias.py` — assert returns `None` (not raise) when `lstm_enabled=false`, when model file path is absent, when `columns.json` is missing; assert returns `LSTMBiasPredictor` instance when valid model path provided in config
- [x] T020 [P] [US2] Write unit tests for `LSTMBiasPredictor.refresh()` in `tests/unit/test_lstm_h4_bias.py` — cold start (< 64 bars) → `RANGING`; synthetic tiny model (1×1 weights) predicts valid `H4BiasResult`; softmax max_prob < 0.55 → `RANGING`; `model.predict` side-effect throws → `RANGING` (no exception propagated); latency measured < 100 ms on synthetic weights (SC-001)

**Checkpoint**: `LSTMBiasPredictor` works in isolation; orchestrator selects it when `mode=replace`; T019-T020 pass; `is_ready()` returns `False` before first refresh and `True` after.

---

## Phase 5: User Story 3 — Augment Mode: Ensemble with Rule-Based Engine (Priority: P2)

**Goal**: `H4BiasEnsemble` runs both `H4BiasService` (rule engine) and `LSTMBiasPredictor` on every tick; only passes a non-RANGING bias downstream when both engines agree; disagreement → `Bias.RANGING`.

**Independent Test**: Configure `lstm_mode: augment`; construct `H4BiasEnsemble` with mock rule engine (returns BEARISH) and mock LSTM (returns BULLISH); call `refresh()`; assert result is `RANGING`.

### Implementation for User Story 3

- [x] T021 [US3] Implement `H4BiasEnsemble` class in `src/analysis/h4_bias_ensemble.py` — `__init__(rule_engine: H4BiasService, lstm_predictor: LSTMBiasPredictor)`; `refresh()` runs both engines, applies strict agreement logic (both must return same non-RANGING bias → return LSTM result; else → return `H4BiasResult(RANGING, 0.0, 0, now)`), logs INFO on disagreement with both biases; `get_bias()` returns cached result; `is_ready()` is `True` only when both engines have completed at least one refresh
- [x] T022 [US3] Extend factory logic in `src/orchestrator/strategy_orchestrator.py` — when `lstm_enabled=true` and `lstm_mode=augment`, instantiate `H4BiasEnsemble(rule_engine=H4BiasService(config), lstm_predictor=LSTMBiasPredictor.from_config(config))`; if `from_config()` returns `None`, fall back to `H4BiasService` only (not the ensemble) and log WARNING

### Tests for User Story 3

- [x] T023 [P] [US3] Write unit tests for `H4BiasEnsemble.refresh()` in `tests/unit/test_h4_bias_ensemble.py` — LSTM=BULLISH + rule=BULLISH → `BULLISH` with LSTM strength; LSTM=BULLISH + rule=BEARISH → `RANGING 0.0`; LSTM=RANGING + rule=BULLISH → `RANGING 0.0`; LSTM=BEARISH + rule=BEARISH → `BEARISH`; never raises even if either engine raises
- [x] T024 [US3] Write unit tests for orchestrator factory logic in `tests/unit/test_strategy_orchestrator.py` — mock config with `lstm_enabled=false` → factory returns `H4BiasService`; `mode=replace` → returns `LSTMBiasPredictor`; `mode=augment` → returns `H4BiasEnsemble`; `mode=augment` with missing model → falls back to `H4BiasService` and logs WARNING; this file likely already exists from spec008 — add a new test class, do not overwrite existing tests

**Checkpoint**: `H4BiasEnsemble` enforces strict agreement; orchestrator routes correctly for all 3 config states; T023-T024 pass.

---

## Phase 6: User Story 4 — Evaluate LSTM vs Rule-Based on Backtest Data (Priority: P3)

**Goal**: Side-by-side comparison report showing which engine predicts H4 direction better on a held-out historical window; includes a recommendation if LSTM underperforms.

**Independent Test**: Run `python -m src.ml.lstm_h4_evaluator --dataset data/historical/XAUUSD_H4.csv`; verify a formatted report is printed showing both engines' accuracy and a recommendation message.

### Implementation for User Story 4

- [x] T025 [US4] Implement `src/ml/lstm_h4_evaluator.py` — CLI script (`argparse --dataset`): load held-out H4 CSV, run `LSTMBiasPredictor.refresh()` and `H4BiasService.refresh()` on rolling windows, compare predicted biases against `LSTMLabeler.label()` ground truth, compute accuracy + per-class precision/recall for each engine, print side-by-side Markdown table; if LSTM accuracy < rule-based accuracy print: "⚠️ LSTM underperforms rule engine — do not switch to replace mode"

**Checkpoint**: `python -m src.ml.lstm_h4_evaluator` runs without error on any ≥ 200-bar dataset and exits 0.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Regression guard, coverage verification, final quality checks.

- [x] T026 Run full pytest suite: `pytest tests/ -v` — 564 passed, 9 skipped (TF), 22 pre-existing broker ordering failures (confirmed pre-exist without spec011 files — not a regression); all spec011 tests pass (50 passed in isolation)
- [x] T029 [P] Pipeline PASS — trained on real XAUUSD H4 data (1000 bars from MT5, 2025.11.14–2026.07.10); artifacts: `backtest/models/lstm_h4_bias.keras` + `_columns.json`; SC-007 PASS (151.1s); SC-002 OPEN (best: 0.5172 @ 500 bars, 0.4011 @ 1000 bars — per spec note, SC-002 is a deployment gate requiring hyperparameter tuning, not a spec completion gate; spec011 baseline architecture needs epochs/capacity increase to reach 0.55)
- [x] T027 [P] lstm_h4_bias.py: 97%, lstm_h4_trainer.py: 97% — SC-006 (≥ 80%) PASS; 50 passed, 0 skipped using `C:\venv311tf` (Python 3.11 + TF 2.21.0)
- [x] T028 [P] `backtest/models/` in `.gitignore` (line 29); no .keras or .json model artifacts staged

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — start immediately; T003 and T004 can run in parallel
- **Foundational (Phase 2)**: Depends on Phase 1 — BLOCKS both US1 and US2
- **US1 (Phase 3)**: Depends on Phase 2 (needs `FeatureBuilder`)
- **US2 (Phase 4)**: Depends on Phase 2 (imports `FeatureBuilder`) AND logically on US1 (needs a trained `.keras` file for integration testing; unit tests use mocked weights and can run without a real model)
- **US3 (Phase 5)**: Depends on US2 complete (needs `LSTMBiasPredictor` implemented)
- **US4 (Phase 6)**: Depends on US1 and US2 complete (evaluation needs both engines working)
- **Polish (Phase 7)**: Depends on all user stories complete

### User Story Dependencies

| Story | Priority | Depends on | Notes |
|-------|----------|-----------|-------|
| US1 — Train | P1 | Phase 2 | `FeatureBuilder` must exist; LSTMLabeler is US1-only |
| US2 — Inference | P1 | Phase 2 + US1 partially | Unit tests use mocked model; needs trained `.keras` for CLI smoke test |
| US3 — Augment | P2 | US2 complete | `H4BiasEnsemble` wraps `LSTMBiasPredictor` |
| US4 — Evaluate | P3 | US1 + US2 complete | Needs both engines running |

### Within Each User Story

- Implementation tasks before their test tasks (write to understand, test to verify)
- Core class implementation before CLI / orchestrator wiring
- Unit tests with synthetic/mocked weights avoid real model dependency

---

## Parallel Example: User Story 1

```bash
# After T005 (FeatureBuilder) is complete, work US1 tasks sequentially
# (all tasks modify the same file: src/ml/lstm_h4_trainer.py):

Task T006: Implement LSTMLabeler.label() + TrainResult
Task T007: Implement create_sequences()          # quick, no dependency on T006
Task T008: H4BiasTrainer.build_model()
Task T009: H4BiasTrainer.train()                 # calls T006, T007, T005 output
Task T010: CLI __main__ block

# Parallel tests (separate test functions, no conflicts):
Task T011: FeatureBuilder tests
Task T012: LSTMLabeler tests
Task T013: H4BiasTrainer integration test
```

## Parallel Example: User Story 2

```bash
# After T005 (FeatureBuilder) is complete, some tasks can run while US1 finishes:

# Sequential within US2:
Task T014: LSTMBiasPredictor.__init__() and feature-manifest validation
Task T015: from_config() classmethod (depends on __init__ shape)
Task T016: refresh() (depends on __init__ for scaler/model attrs)
Task T017: get_bias() / is_ready() (trivial; can run with T016)
Task T018: orchestrator factory logic (depends on T015 interface)

# Parallel tests:
Task T019: from_config() tests
Task T020: refresh() tests
```

---

## Implementation Strategy

### MVP First (US1 + US2 Only, mode=replace)

1. Complete Phase 1: Setup (T001-T004)
2. Complete Phase 2: Foundational (T005)
3. Complete Phase 3: US1 — Train model (T006-T013)
4. Train on `data/historical/XAUUSD_H4.csv` to produce `.keras` artifact
5. Complete Phase 4: US2 — Inference (T014-T020)
6. **STOP and VALIDATE**: Set `lstm_enabled: true`, `lstm_mode: replace` in config; run one pipeline tick; verify Stage 0 uses LSTM
7. Check SC-001 (< 100 ms), SC-004 (no pipeline blocks)

### Incremental Delivery

1. Setup + Foundational → structure ready
2. US1 (Train) → trained model artifact on disk ← **first deliverable**
3. US2 (Inference, replace mode) → LSTM runs in pipeline ← **MVP live**
4. US3 (Augment mode) → safer transition path ← **validation mode**
5. US4 (Evaluation) → data-driven go/no-go for replace mode
6. Polish → regression clean, coverage verified

### Task Count Summary

| Phase | Tasks | Parallelizable |
|-------|-------|---------------|
| Phase 1: Setup | T001-T004 | T003, T004 |
| Phase 2: Foundational | T005 | — |
| Phase 3: US1 Train | T006-T013 | T006+T007, T011+T012 |
| Phase 4: US2 Inference | T014-T020 | T017+T018 partial, T019+T020 |
| Phase 5: US3 Augment | T021-T024 | T023+T024 partial |
| Phase 6: US4 Evaluate | T025 | — |
| Phase 7: Polish | T026-T029 | T027+T028 |
| **Total** | **29 tasks** | **11 parallelizable** |

---

## Notes

- `[P]` tasks operate on different files or are stateless — safe to run concurrently
- `[USx]` label maps to the user story from `spec.md` for traceability
- All new source files are in `src/ml/` or `src/analysis/` — `src/orchestrator/pipeline.py` is NEVER modified
- Model artifacts (`*.keras`, `*.json`) must never be git-committed — verify via T028
- `from_config()` is the safe construction path for all callers — `__init__` is for direct/test use
- Commit after each phase checkpoint to enable clean rollback
