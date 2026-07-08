# Tasks: ML Signal Quality Filter (spec010)

**Input**: `specs/010-ml-signal-filter/` (plan.md, spec.md)
**Branch**: `010-ml-signal-filter`
**Date**: 2026-07-02
**Prerequisites**: plan.md ✅ | spec.md ✅

---

## Format: `[ID] [P?] [Story] Description with file path`

- **[P]**: Parallelizable — different files, no dependency on incomplete tasks
- **[Story]**: User story label (US1–US4)
- Tests are **required** per spec SC-003 (≥ 80% coverage for `src/ml/`)

---

## Phase 1: Setup (Dependencies + Config + Directories)

**Purpose**: Add new dependencies, create package directory, update config. Non-breaking — all changes have fallbacks.

- [x] T001 Add `xgboost`, `scikit-learn`, and `joblib` to `requirements.txt`
- [x] T002 Create `src/ml/__init__.py` as empty package marker
- [x] T003 Create `backtest/models/` directory with `.gitkeep` (model artifacts stored here)
- [x] T004 Add `enabled: false` to the existing `ml:` section in `config.yaml` (above `confidence_threshold`)

---

## Phase 2: Training Data Pipeline — User Story 1 (Priority: P1) 🎯

**Purpose**: Backtest must export `signal_id` and ML features in JSONL, and auto-build the labeled dataset.

**⚠️ CRITICAL**: T006 (`ml_dataset_builder`) depends on T005 (`signal_exporter` changes). T007 (`backtest_engine`) depends on T006.

- [x] T005 [US1] Modify `src/backtest/signal_exporter.py`:
  - Add `signal_id: ctx.signal_id` as first field in `_build_row()` return dict (join key — FR-001)
  - Import `get_current_session` from `src.filters.session_filter`
  - Add 10 new fields: `h4_bias` (signal.h4_bias.value), `h4_bias_strength` (signal.h4_bias_strength), `session_label` (get_current_session(ctx.now_utc, config).value), `atr_d1` (d1.current_atr), `spread_ratio` (ctx.spread_usd / max_spread_usd), `fvg_present` (1 if "FVG" in components), `ob_present` (1 if "OB" in components), `liq_sweep_present` (1 if "Liquidity Sweep" in components), `hour_of_day` (ctx.now_utc.hour), `day_of_week` (ctx.now_utc.weekday())
  - Update docstring to reflect 24-field schema

- [x] T006 [US1] Create `src/backtest/ml_dataset_builder.py`:
  - `_ML_COLUMNS` list: `signal_id, timestamp, signal_score, h4_bias_strength, h4_bias, volatility_regime, session_label, atr_h1, atr_d1, spread_ratio, fvg_present, ob_present, liq_sweep_present, hour_of_day, day_of_week, direction, exit_type, label`
  - `build_ml_dataset(signals_path, trades_path, output_path) -> int` — main entry point; returns rows written
  - `_load_outcomes(trades_path) -> dict[str, str]` — reads trades CSV; returns `{signal_id: exit_type}`
  - `_join_signals_with_outcomes(signals_path, outcomes) -> list[dict]` — reads JSONL; skips `trade_placed=False`; skips signals without matching trade outcome; label = 1 if exit_type in ("TP1", "TP2") else 0

- [x] T007 [US1] Modify `src/backtest/backtest_engine.py`:
  - Add `from src.backtest.ml_dataset_builder import build_ml_dataset`
  - After `_write_trades_csv()`: call `build_ml_dataset(signals_path, trades_path, ml_path)`; log `f"ML dataset: {ml_rows} labeled rows → {ml_path}"`
  - Add `"ml_dataset": str(ml_path)` to `output_paths` dict in `BacktestResult`

- [x] T008 [P] [US1] Write `tests/unit/test_ml_dataset_builder.py`:
  - `test_label_win_for_tp1_exit`: row with exit_type="TP1" → label=1
  - `test_label_win_for_tp2_exit`: row with exit_type="TP2" → label=1
  - `test_label_loss_for_sl_exit`: row with exit_type="SL" → label=0
  - `test_excludes_trade_not_placed`: signal with trade_placed=False → excluded from output
  - `test_excludes_signal_without_trade_record`: signal with no matching trade outcome → excluded
  - `test_returns_row_count`: function returns number of rows written
  - `test_creates_output_file`: output CSV file exists after call with valid inputs

---

## Phase 3: ML Inference Module — User Story 2 & 3 (Priority: P1) 🎯

**Purpose**: SignalFilter loads model and predicts; model_trainer produces the model.

**⚠️ CRITICAL**: T009 and T010 are independent (different files). T011 (pipeline changes) depends on T009.

- [x] T009 [P] [US3] Create `src/ml/signal_filter.py`:
  - `_CAT_FEATURES = ["h4_bias", "volatility_regime", "session_label", "direction"]`
  - `SignalFilter.__init__(model_path: Path)` — `joblib.load(model_path / "signal_filter.joblib")`; `json.loads((model_path / "feature_columns.json").read_text())`
  - `SignalFilter.predict(raw_features: dict) -> float` — `pd.DataFrame([raw_features])` → `get_dummies` → `reindex(columns=self._columns, fill_value=0)` → `predict_proba()[0][1]`
  - `SignalFilter.from_config(config: dict) -> Optional[SignalFilter]` — returns None if `ml.enabled` is falsy or joblib file missing; wraps constructor in try/except → returns None on error
  - `extract_features(ctx: PipelineContext, config: dict) -> dict` — returns 14-key dict matching `_ML_COLUMNS` (minus signal_id, timestamp, exit_type, label): `signal_score, h4_bias_strength, h4_bias, volatility_regime, session_label, atr_h1, atr_d1, spread_ratio, fvg_present, ob_present, liq_sweep_present, hour_of_day, day_of_week, direction`

- [x] T010 [P] [US2] Create `src/ml/model_trainer.py`:
  - CLI: `python -m src.ml.model_trainer [--dataset GLOB [GLOB ...]] [--out DIR]`
  - `load_datasets(paths: list[str]) -> pd.DataFrame` — glob expand, concat, print row count per file
  - `prepare_features(df) -> tuple[pd.DataFrame, pd.Series, list[str]]` — drop `_DROP_COLS`, `pd.get_dummies` on `_CAT_FEATURES`, fill NaN with column median
  - `train(X_train, y_train) -> XGBClassifier` — `n_estimators=200, max_depth=4, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8, eval_metric="logloss"`
  - `evaluate(model, X_test, y_test)` — print precision, recall, F1 and `classification_report`
  - `save_artifacts(model, feature_columns, out_dir)` — `joblib.dump` + `json.dumps`
  - `main()` — orchestrates load → prepare → split → train → evaluate → save

- [x] T011 [US3] Modify `src/orchestrator/models.py`:
  - Add `ml_confidence: Optional[float] = None` to `PipelineContext` dataclass output fields section

- [x] T012 [US3] Modify `src/orchestrator/pipeline.py`:
  - Add import: `from src.ml.signal_filter import SignalFilter, extract_features`
  - Add `ml_filter: SignalFilter | None = None` parameter to `run_pipeline()` signature
  - After Stage 3 ALLOWED check, add Stage 3.5 block:
    ```python
    if ml_filter is not None:
        try:
            prob = ml_filter.predict(extract_features(ctx, config))
            ctx.ml_confidence = prob
            if prob < config.get("ml", {}).get("confidence_threshold", 0.65):
                return ctx
        except Exception as exc:
            logger.warning(f"ML filter error={exc!r} — skipping")
    ```
  - Update docstring to list Stage 3.5

- [x] T013 [US3] Modify `src/backtest/signal_exporter.py`:
  - Add `"ml_confidence": ctx.ml_confidence` field to `_build_row()` return dict (after `filter_reason`)

- [x] T014 [P] [US3] Write `tests/unit/test_ml_signal_filter.py`:
  - `test_predict_returns_float_between_0_and_1`: build SignalFilter from synthetic joblib; verify return type and range
  - `test_predict_blocked_below_threshold`: prob < 0.65 → pipeline should block (test via run_pipeline mock)
  - `test_predict_allowed_above_threshold`: prob ≥ 0.65 → pipeline continues to risk calc
  - `test_from_config_returns_none_when_disabled`: `ml.enabled: false` → None
  - `test_from_config_returns_none_when_model_missing`: `ml.enabled: true` but no joblib file → None
  - `test_from_config_returns_filter_when_enabled`: `ml.enabled: true` + valid model → SignalFilter instance
  - `test_extract_features_returns_14_keys`: verify all 14 feature keys present in output dict
  - `test_stage_3_5_skipped_when_ml_filter_none`: `run_pipeline(ml_filter=None)` → ml_confidence is None, risk_calc populated if filters pass

---

## Phase 4: Entry Point — User Story 4 (Priority: P2)

**Purpose**: `python run_backtest.py` convenience wrapper.

- [x] T015 [P] [US4] Create `run_backtest.py` at repo root:
  - `_parse_args()` — `--config PATH` (default `"config.yaml"`)
  - `_load_config(path)` — `yaml.safe_load`; `sys.exit(1)` if file missing
  - `main()` — instantiate `BacktestEngine(config)`, call `.run()`, log Win%/PF/MaxDD summary, log output paths

---

## Phase 5: Integration Test

- [x] T016 Write `tests/integration/test_ml_pipeline.py`:
  - `test_ml_gate_blocks_in_pipeline`: create synthetic SignalFilter that always returns 0.30; call `run_pipeline()` with `ml_filter=filter`; verify `ctx.risk_calc is None` and `ctx.ml_confidence == 0.30`
  - `test_ml_gate_allows_in_pipeline`: synthetic filter returns 0.80; verify `ctx.risk_calc is not None` and `ctx.ml_confidence == 0.80`
  - `test_ml_disabled_pipeline_unchanged`: `ml_filter=None`; verify `ctx.ml_confidence is None`; pipeline behaves as before spec010

---

## Phase 6: Verification

- [x] T017 Run full test suite — verify 0 new failures: `pytest tests/ -q --tb=short`
- [x] T018 Mark spec010 complete in `specs/010-ml-signal-filter/checklists/implementation.md`
