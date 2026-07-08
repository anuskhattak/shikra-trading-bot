# Feature Specification: ML Signal Quality Filter

**Feature Branch**: `010-ml-signal-filter`
**Created**: 2026-07-02
**Status**: Draft
**Input**: Phase 2 ML — XGBoost binary classifier to filter low-probability signals before risk calculation

---

## Overview

The ML Signal Quality Filter adds a machine-learning gate (Stage 3.5) to the shared pipeline, positioned between the rule-based filters (Stage 3) and risk calculation (Stage 4). It trains an XGBoost binary classifier on labeled backtest data (win=1 / loss=0) and uses the resulting win-probability score to block signals that the model predicts are likely to lose. The full system is off by default (`ml.enabled: false`) and activates only after a model has been trained on real backtest data.

The feature spans three concerns:
1. **Training data pipeline** — backtest now exports a labeled `ml_dataset.csv` (signal features joined with trade outcomes via `signal_id`)
2. **Model training** — standalone script reads the dataset, encodes categoricals, trains XGBoost, and saves artifacts (`signal_filter.joblib` + `feature_columns.json`)
3. **Live inference** — `SignalFilter.predict()` is called as Stage 3.5 in `run_pipeline()`; signals below `ml.confidence_threshold` are blocked before any risk calculation

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 — Backtest Generates Labeled ML Training Dataset (Priority: P1)

A quant runs the backtest after collecting historical data. The backtest engine not only produces the usual performance report and trades CSV but also automatically writes a labeled `ml_dataset_<ts>.csv` where each row is a completed trade with its SMC signal features and a binary win/loss label.

**Why this priority**: Without labeled training data there is nothing to train on. This is the prerequisite for all other user stories.

**Independent Test**: Run `BacktestEngine` on synthetic H1 data with at least 5 trades that close TP or SL. Verify that `ml_dataset_<ts>.csv` exists, has one row per closed trade, that `signal_id` links correctly to the trades CSV, and that `label` is 1 for TP1/TP2 exits and 0 for SL exits.

**Acceptance Scenarios**:

1. **Given** a completed backtest with 10 closed trades, **When** the engine finishes, **Then** `ml_dataset_<ts>.csv` is written to `backtest/results/` with exactly 10 rows — one per closed trade where both the signal JSONL row and trade CSV row share a `signal_id`.
2. **Given** a trade that exited at TP1 or TP2, **When** `ml_dataset_builder` processes it, **Then** `label = 1` in the CSV row.
3. **Given** a trade that exited at SL, **When** `ml_dataset_builder` processes it, **Then** `label = 0` in the CSV row.
4. **Given** a signal that was filtered out (trade_placed=False), **When** `ml_dataset_builder` processes it, **Then** that signal is excluded from the CSV (no label can be assigned without a trade outcome).
5. **Given** a position that was still open at backtest end (no TradeRecord exists), **When** `ml_dataset_builder` processes it, **Then** that signal is excluded from the CSV.

---

### User Story 2 — Model Training Script Produces Deployable Artifacts (Priority: P1)

A quant runs `python -m src.ml.model_trainer` after collecting at least one `ml_dataset_<ts>.csv`. The script loads the data, encodes categorical features, trains an XGBoost binary classifier, evaluates it on a held-out test split, and writes two files that the inference module can load.

**Why this priority**: Without the trained model artifacts there is no inference to perform in the live pipeline.

**Independent Test**: Generate a synthetic `ml_dataset.csv` with 200 rows (120 win, 80 loss). Run `model_trainer`. Verify `backtest/models/signal_filter.joblib` and `backtest/models/feature_columns.json` are created, that the model loads without error, and that precision/recall/F1 are printed to stdout.

**Acceptance Scenarios**:

1. **Given** one or more `ml_dataset_*.csv` files exist, **When** `python -m src.ml.model_trainer` is run, **Then** `backtest/models/signal_filter.joblib` and `backtest/models/feature_columns.json` are written.
2. **Given** the model is trained, **When** `feature_columns.json` is loaded, **Then** it contains the list of one-hot-encoded column names that the model expects at inference time.
3. **Given** the training data has imbalanced classes, **When** training completes, **Then** the script prints precision, recall, and F1 for both classes to stdout.
4. **Given** no CSV files match the provided glob pattern, **When** the trainer runs, **Then** it prints a clear error and exits with a non-zero status code.

---

### User Story 3 — Live Pipeline Blocks Low-Probability Signals (Priority: P1)

With `ml.enabled: true` in `config.yaml` and a trained model present, the pipeline's Stage 3.5 calls `SignalFilter.predict()` after filters pass. If the win probability is below `ml.confidence_threshold` (default 0.65), the signal is blocked and no risk calculation is performed.

**Why this priority**: This is the core purpose of the entire spec — improving live signal quality by rejecting signals the model considers low-probability wins.

**Independent Test**: Build a `SignalFilter` from a pre-saved `signal_filter.joblib`. Call `run_pipeline()` with `ml_filter=filter_instance` on a `PipelineContext` where filters ALLOWED. Verify that when the model returns probability < 0.65, `ctx.risk_calc` is None; when probability ≥ 0.65, `ctx.risk_calc` is populated.

**Acceptance Scenarios**:

1. **Given** `ml.enabled: true` and model exists, **When** a signal passes all rule-based filters but ML returns probability < threshold, **Then** `ctx.risk_calc` is None and `ctx.ml_confidence` holds the probability value.
2. **Given** `ml.enabled: true` and model exists, **When** a signal passes all rule-based filters and ML returns probability ≥ threshold, **Then** `ctx.risk_calc` is populated and `ctx.ml_confidence` holds the probability value.
3. **Given** `ml.enabled: false` (default), **When** `run_pipeline()` is called, **Then** Stage 3.5 is skipped entirely — `ctx.ml_confidence` stays None and `ctx.risk_calc` is populated as before.
4. **Given** `ml.enabled: true` but `signal_filter.joblib` does not exist, **When** `run_pipeline()` is called, **Then** `SignalFilter.from_config()` returns None, Stage 3.5 is skipped, and the pipeline continues normally (fail-open, not fail-closed).
5. **Given** ML inference raises an unexpected exception, **When** Stage 3.5 runs, **Then** the exception is caught and logged as a warning, Stage 3.5 is skipped, and the pipeline continues to Stage 4.

---

### User Story 4 — Backtest Entry Point (Priority: P2)

A user runs `python run_backtest.py` from the repo root without needing to understand the internal module structure. The script loads `config.yaml`, runs `BacktestEngine`, and prints a summary of Win%, PF, and MaxDD.

**Why this priority**: Convenience — without this entry point users must know the internal Python module path. P2 because the engine works fine without it.

**Independent Test**: Run `python run_backtest.py --config config.yaml` with the backtest data directory missing. Verify it exits cleanly with a logged warning (no traceback).

**Acceptance Scenarios**:

1. **Given** `config.yaml` exists and `backtest.data_dir` points to valid CSV files, **When** `python run_backtest.py` is run, **Then** it prints Win%, PF, MaxDD and paths to all output files.
2. **Given** `--config PATH` is passed, **When** run, **Then** that config file is used instead of the default `config.yaml`.
3. **Given** `config.yaml` does not exist, **When** run, **Then** script exits with a clear error message and non-zero exit code.

---

## Functional Requirements

| ID | Requirement |
|----|-------------|
| FR-001 | `signal_id` (UUID) must be included in every JSONL signal row so it can be joined with `TradeRecord.signal_id` |
| FR-002 | `ml_dataset_builder` must only include rows where `trade_placed=True` AND a matching `TradeRecord` exists |
| FR-003 | XGBoost features must exactly match between training (ml_dataset_builder) and inference (extract_features) |
| FR-004 | Categorical features must be one-hot-encoded identically in training and inference using `pd.get_dummies` |
| FR-005 | `feature_columns.json` must be used at inference time to re-index the DataFrame to the training column set |
| FR-006 | `ml.enabled: false` must be the default — ML gate must be opt-in |
| FR-007 | Stage 3.5 must fail-open (skip, not block) if model file is missing or inference raises an exception |
| FR-008 | `ml_confidence` must be recorded in `PipelineContext` and exported in signal JSONL for post-hoc analysis |
| FR-009 | No MetaTrader5 imports anywhere in `src/ml/` |
| FR-010 | `model_trainer.py` must support glob patterns for loading multiple dataset CSVs |

---

## Non-Functional Requirements

| ID | Requirement |
|----|-------------|
| SC-001 | ML inference must add < 10ms per pipeline call (XGBoost single-row prediction is < 1ms) |
| SC-002 | Training on 1,000 rows must complete in < 60 seconds |
| SC-003 | Unit test coverage ≥ 80% for `src/ml/` and `src/backtest/ml_dataset_builder.py` |

---

## 13 XGBoost Features

| Feature | Source | Type |
|---------|--------|------|
| `signal_score` | `EntrySignal.confidence` | float |
| `h4_bias_strength` | `EntrySignal.h4_bias_strength` | float |
| `h4_bias` | `EntrySignal.h4_bias.value` | categorical |
| `volatility_regime` | ATR regime classification | categorical |
| `session_label` | `get_current_session()` | categorical |
| `atr_h1` | `ATRReading.current_atr` (H1) | float |
| `atr_d1` | `ATRReading.current_atr` (D1) | float |
| `spread_ratio` | `spread_usd / max_spread_usd` | float |
| `fvg_present` | `"FVG" in signal.components` | int (0/1) |
| `ob_present` | `"OB" in signal.components` | int (0/1) |
| `liq_sweep_present` | `"Liquidity Sweep" in signal.components` | int (0/1) |
| `hour_of_day` | `ctx.now_utc.hour` | int |
| `day_of_week` | `ctx.now_utc.weekday()` | int |
| `direction` | `EntrySignal.direction.value` | categorical |

---

## Assumptions & Out of Scope

- **Phase 3 LSTM** (H4 bias predictor) is a separate spec — not in scope here
- Historical news data is not available — news filter remains disabled in backtest (inherited from spec009)
- Minimum training data size is not enforced by code — operator responsibility
- Model retraining on a schedule is out of scope (manual retraining only)
