# Implementation Review Checklist: ML Signal Quality Filter (spec010)

**Purpose**: Verify each task is correctly implemented, tested, and meets quality gates before marking spec010 complete
**Created**: 2026-07-02
**Feature**: [spec.md](../spec.md) | [plan.md](../plan.md) | [tasks.md](../tasks.md)
**Branch**: `010-ml-signal-filter`

Mark items `[x]` as each task is completed. Each section maps to a phase in `tasks.md`.

---

## Phase 1: Setup (T001–T004)

- [x] CHK001 `requirements.txt` contains `xgboost`
- [x] CHK002 `requirements.txt` contains `scikit-learn`
- [x] CHK003 `requirements.txt` contains `joblib`
- [x] CHK004 `src/ml/__init__.py` exists
- [x] CHK005 `backtest/models/.gitkeep` exists (directory tracked)
- [x] CHK006 `config.yaml` `ml:` section has `enabled: false` above `confidence_threshold`

---

## Phase 2: Training Data Pipeline (T005–T008)

### signal_exporter.py (T005)

- [x] CHK007 `signal_id: ctx.signal_id` is the first field in `_build_row()` return dict
- [x] CHK008 `get_current_session` imported from `src.filters.session_filter`
- [x] CHK009 `h4_bias` field present (signal.h4_bias.value or "NEUTRAL")
- [x] CHK010 `h4_bias_strength` field present (signal.h4_bias_strength or 0.0)
- [x] CHK011 `session_label` field present (get_current_session result)
- [x] CHK012 `atr_d1` field present (d1.current_atr or None)
- [x] CHK013 `spread_ratio` field present (ctx.spread_usd / max_spread_usd)
- [x] CHK014 `fvg_present` field present (1 or 0)
- [x] CHK015 `ob_present` field present (1 or 0)
- [x] CHK016 `liq_sweep_present` field present (1 or 0)
- [x] CHK017 `hour_of_day` field present (ctx.now_utc.hour)
- [x] CHK018 `day_of_week` field present (ctx.now_utc.weekday())

### ml_dataset_builder.py (T006)

- [x] CHK019 `src/backtest/ml_dataset_builder.py` exists
- [x] CHK020 `build_ml_dataset(signals_path, trades_path, output_path) -> int` signature correct
- [x] CHK021 `_ML_COLUMNS` list has exactly 18 columns (signal_id through label)
- [x] CHK022 `label = 1` when `exit_type` is "TP1"
- [x] CHK023 `label = 1` when `exit_type` is "TP2"
- [x] CHK024 `label = 0` when `exit_type` is "SL"
- [x] CHK025 Rows with `trade_placed=False` are excluded
- [x] CHK026 Signals without a matching trade outcome (open at backtest end) are excluded
- [x] CHK027 Returns 0 and writes no file when there are no joinable rows
- [x] CHK028 Silently skips malformed JSONL lines (no crash)

### backtest_engine.py (T007)

- [x] CHK029 `from src.backtest.ml_dataset_builder import build_ml_dataset` import present
- [x] CHK030 `build_ml_dataset()` called after `_write_trades_csv()`
- [x] CHK031 Log line `f"ML dataset: {ml_rows} labeled rows → {ml_path}"` present
- [x] CHK032 `"ml_dataset": str(ml_path)` key present in `output_paths` dict

### Tests (T008)

- [x] CHK033 `tests/unit/test_ml_dataset_builder.py` exists with ≥ 7 tests
- [x] CHK034 TP1 exit → label=1 test passes
- [x] CHK035 TP2 exit → label=1 test passes
- [x] CHK036 SL exit → label=0 test passes
- [x] CHK037 trade_placed=False → row excluded test passes
- [x] CHK038 No matching trade outcome → row excluded test passes

---

## Phase 3: ML Inference Module (T009–T014)

### signal_filter.py (T009)

- [x] CHK039 `src/ml/signal_filter.py` exists
- [x] CHK040 `_CAT_FEATURES = ["h4_bias", "volatility_regime", "session_label", "direction"]`
- [x] CHK041 `SignalFilter.__init__` loads joblib model AND feature_columns.json
- [x] CHK042 `SignalFilter.predict(raw_features) -> float` returns value in [0.0, 1.0]
- [x] CHK043 `predict()` applies `pd.get_dummies` on `_CAT_FEATURES`
- [x] CHK044 `predict()` calls `df.reindex(columns=self._columns, fill_value=0)` before predict_proba
- [x] CHK045 `SignalFilter.from_config()` returns `None` when `ml.enabled` is False
- [x] CHK046 `SignalFilter.from_config()` returns `None` when joblib file does not exist
- [x] CHK047 `SignalFilter.from_config()` returns `SignalFilter` instance when enabled and file exists
- [x] CHK048 `extract_features()` returns dict with exactly 14 keys
- [x] CHK049 No MetaTrader5 import anywhere in `src/ml/`

### model_trainer.py (T010)

- [x] CHK050 `src/ml/model_trainer.py` exists
- [x] CHK051 CLI runs: `python -m src.ml.model_trainer --help` exits 0
- [x] CHK052 `--dataset` argument accepts glob patterns
- [x] CHK053 `--out` argument accepted (default `backtest/models`)
- [x] CHK054 Prints precision, recall, F1 to stdout after training
- [x] CHK055 `signal_filter.joblib` written to output dir
- [x] CHK056 `feature_columns.json` written to output dir and contains a list of strings
- [x] CHK057 No CSV files matched → error printed and exit code non-zero

### models.py (T011)

- [x] CHK058 `ml_confidence: Optional[float] = None` field present in `PipelineContext`
- [x] CHK059 Field is in the "Output fields" section (after existing output fields)

### pipeline.py (T012)

- [x] CHK060 `from src.ml.signal_filter import SignalFilter, extract_features` import present
- [x] CHK061 `ml_filter: SignalFilter | None = None` parameter in `run_pipeline()` signature
- [x] CHK062 Stage 3.5 block exists between Stage 3 ALLOWED check and Stage 4
- [x] CHK063 `ctx.ml_confidence` is set to the predicted probability
- [x] CHK064 `return ctx` (blocking) when `prob < threshold`
- [x] CHK065 Stage 3.5 exception is caught and logged as `logger.warning` (fail-open)
- [x] CHK066 When `ml_filter is None`, Stage 3.5 is entirely skipped

### signal_exporter.py (T013)

- [x] CHK067 `"ml_confidence": ctx.ml_confidence` field added to `_build_row()` return dict

### Tests (T014)

- [x] CHK068 `tests/unit/test_ml_signal_filter.py` exists with ≥ 8 tests
- [x] CHK069 `test_from_config_returns_none_when_disabled` passes
- [x] CHK070 `test_from_config_returns_none_when_model_missing` passes
- [x] CHK071 `test_extract_features_returns_14_keys` passes
- [x] CHK072 `test_stage_3_5_skipped_when_ml_filter_none` passes

---

## Phase 4: Entry Point (T015)

- [x] CHK073 `run_backtest.py` exists at repo root
- [x] CHK074 `python run_backtest.py --help` exits 0
- [x] CHK075 Missing config file → `logger.critical` + `sys.exit(1)`
- [x] CHK076 Logs Win%, PF, MaxDD after successful run

---

## Phase 5: Integration Tests (T016)

- [x] CHK077 `tests/integration/test_ml_pipeline.py` exists with ≥ 3 tests
- [x] CHK078 `test_ml_gate_blocks_in_pipeline` passes (synthetic filter prob=0.30 → risk_calc None)
- [x] CHK079 `test_ml_gate_allows_in_pipeline` passes (synthetic filter prob=0.80 → risk_calc populated)
- [x] CHK080 `test_ml_disabled_pipeline_unchanged` passes (ml_filter=None → ml_confidence None)

---

## Phase 6: Verification (T017–T018)

- [x] CHK081 `pytest tests/ -q --tb=short` — 0 new failures (pre-existing MT5 failures unchanged)
- [x] CHK082 All checklist items above are `[x]`
