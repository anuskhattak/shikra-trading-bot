# Feature Specification: LSTM H4 Bias Predictor

**Feature Branch**: `011-lstm-h4-bias`  
**Created**: 2026-07-09  
**Status**: Draft  
**Input**: LSTM-based H4 Bias predictor that replaces or augments the rule-based H4 Bias Engine (spec007) with a trained LSTM model. The model takes H4 OHLCV candles as input and outputs bias direction (bullish/bearish/neutral) with a confidence score. Integrates into the existing pipeline at Stage 0 (H4 bias), feeding h4_bias and h4_bias_strength into downstream SMC engine and ML signal filter.

---

## Background

The existing H4 Bias Engine (spec007) uses rule-based SMC logic (BOS/CHoCH structure breaks) to classify the higher-timeframe market direction as bullish, bearish, or neutral. This feature replaces the static rule engine at Stage 0 with a trained LSTM (Long Short-Term Memory) sequence model that learns temporal H4 patterns from historical data and outputs a bias direction with a calibrated confidence score.

The LSTM predictor must slot into the identical pipeline contract: it receives a window of recent H4 OHLCV candles and returns `(h4_bias: str, h4_bias_strength: float)`, allowing all downstream stages (Stage 1–Stage 3.5) to remain unchanged.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 — Train LSTM Model on Historical H4 Data (Priority: P1)

The quant/developer runs a one-time training command that reads historical XAUUSD H4 OHLCV candles, labels each row with its actual directional outcome, trains an LSTM sequence model, and saves the trained model artifact to disk.

**Why this priority**: Without a trained model artifact, no inference is possible. All other stories depend on this.

**Independent Test**: Run the training script on `data/historical/XAUUSD_H4.csv`; verify a model file is written to `backtest/models/lstm_h4_bias.keras` (or `.pt`) and a `feature_columns.json` is co-located.

**Acceptance Scenarios**:

1. **Given** at least 500 rows of H4 OHLCV data exist, **When** the training command runs, **Then** a model artifact and feature-columns manifest are saved to `backtest/models/`.
2. **Given** fewer than 100 rows of data, **When** training runs, **Then** the process aborts with a clear error: "Insufficient data: need ≥ 100 H4 bars."
3. **Given** a completed training run, **When** the trainer reports metrics, **Then** validation accuracy ≥ 55% and directional accuracy ≥ 55% are logged to stdout.

---

### User Story 2 — Predict H4 Bias During Live Pipeline (Priority: P1)

At the start of every pipeline tick, the orchestrator calls the LSTM predictor with the latest N H4 candles and receives `h4_bias` (bullish/bearish/neutral) and `h4_bias_strength` (0.0–1.0) which flow into Stage 1 and the ML Signal Filter exactly as the rule-based engine did.

**Why this priority**: This is the runtime contract that keeps downstream stages unchanged. P1 together with training because both must exist for end-to-end function.

**Independent Test**: Call `LSTMBiasPredictor.predict(candles)` with a synthetic 64-candle window; assert return type is `BiasResult(bias: str, strength: float)` with `bias` in `{"bullish", "bearish", "neutral"}` and `0.0 ≤ strength ≤ 1.0`.

**Acceptance Scenarios**:

1. **Given** a loaded model and 64 recent H4 candles, **When** `predict()` is called, **Then** it returns a valid `BiasResult` in < 100 ms.
2. **Given** model file is missing or corrupt, **When** `predict()` is called, **Then** the predictor falls back to the rule-based engine (spec007) and logs a WARNING — pipeline never blocks.
3. **Given** confidence < configured threshold (default 0.55), **When** `predict()` returns, **Then** `h4_bias` is set to `"neutral"` regardless of raw model output, preventing low-confidence directional trades.

---

### User Story 3 — Augment Mode: Ensemble with Rule-Based Engine (Priority: P2)

In augment mode (configurable), the pipeline runs both the LSTM predictor and the existing rule-based H4 engine. Only when both agree on direction is the bias passed downstream; disagreement yields `"neutral"`.

**Why this priority**: Provides a safer transition path — operators can compare LSTM vs rule-based output before fully replacing the rule engine.

**Independent Test**: Configure `h4_bias.mode: augment`; feed candles where LSTM says bullish and rule engine says bearish; verify pipeline receives `bias="neutral"`.

**Acceptance Scenarios**:

1. **Given** `mode: augment` and LSTM=bullish, rule=bullish, **When** pipeline runs, **Then** downstream receives `bias="bullish"`.
2. **Given** `mode: augment` and LSTM=bullish, rule=bearish, **When** pipeline runs, **Then** downstream receives `bias="neutral"`.
3. **Given** `mode: replace`, **When** pipeline runs, **Then** only LSTM output is used; rule-based engine is not called.

---

### User Story 4 — Evaluate LSTM vs Rule-Based on Backtest Data (Priority: P3)

The developer runs an evaluation script that compares LSTM predictor accuracy against the spec007 rule-based engine on the same historical H4 window, reporting directional accuracy, precision per class, and a confusion matrix.

**Why this priority**: Allows data-driven go/no-go decision before switching `mode` from `augment` to `replace` in production.

**Independent Test**: Run evaluation script; it must produce a side-by-side comparison report and exit without error on any 200+ bar dataset.

**Acceptance Scenarios**:

1. **Given** evaluation script is run with a held-out H4 dataset, **When** complete, **Then** a report is printed showing LSTM accuracy, rule-based accuracy, and per-class precision/recall.
2. **Given** LSTM accuracy < rule-based accuracy, **When** report is generated, **Then** a recommendation message warns: "LSTM underperforms rule engine — do not switch to replace mode."

---

### Edge Cases

- What happens when fewer than `lookback_window` H4 candles are available at startup?  
  → Predictor returns `bias="neutral", strength=0.0` until enough history is buffered.
- What happens if the H4 feed returns a candle with NaN OHLCV values?  
  → Candle is forward-filled from the previous valid bar; if > 3 consecutive NaNs, predictor falls back to rule-based engine.
- What happens if the model file exists but was trained on a different feature set?  
  → Feature-columns manifest mismatch raises a startup error with clear message; pipeline does not start.
- What happens during a high-spread/news event when H4 closes with extreme wicks?  
  → Model sees the candle as-is; no special treatment — ATR filter (Stage 1) handles volatility gating downstream.

---

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST accept a configurable sliding window of H4 OHLCV candles (default: 64 bars) as the LSTM input sequence.
- **FR-002**: System MUST output `h4_bias` ∈ `{"bullish", "bearish", "neutral"}` and `h4_bias_strength` ∈ `[0.0, 1.0]` — identical contract to spec007.
- **FR-003**: System MUST support two operating modes: `replace` (LSTM only) and `augment` (LSTM + rule-based ensemble), configurable via `config.yaml`.
- **FR-004**: System MUST fall back to the spec007 rule-based engine when the LSTM model file is missing, corrupt, or inference fails — never blocking the pipeline.
- **FR-005**: System MUST map raw LSTM softmax probabilities to `h4_bias_strength`; when max probability < confidence threshold (default 0.55), output `"neutral"`.
- **FR-006**: System MUST provide a training script that labels H4 candles with directional outcomes and trains the LSTM model, saving the artifact to `backtest/models/`.
- **FR-007**: System MUST validate that loaded model features match the training feature-columns manifest at startup; mismatch raises a descriptive error.
- **FR-008**: System MUST log every prediction with: timestamp, bias, strength, mode, and inference latency at DEBUG level.
- **FR-009**: Training MUST require a minimum of 100 H4 bars; below this threshold the script aborts with a clear error message.
- **FR-010**: System MUST be disabled/enabled via `h4_bias.lstm_enabled` flag in `config.yaml`; when disabled, spec007 rule engine runs unchanged.

### Key Entities

- **H4CandleWindow**: Sequence of N H4 OHLCV bars (open, high, low, close, volume + derived features) used as LSTM input.
- **BiasResult**: Output value object `(bias: str, strength: float)` — the pipeline contract shared with spec007.
- **LSTMBiasPredictor**: Inference component that loads the trained model, preprocesses candle windows, and produces `BiasResult`.
- **H4BiasTrainer**: Training component that reads historical data, labels directional outcomes, trains and validates the LSTM model, and saves artifacts.
- **ModelArtifact**: Persisted trained model file + `feature_columns.json` manifest stored in `backtest/models/`.

---

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: LSTM predictor returns a valid `BiasResult` in under 100 ms on CPU for any valid 64-bar input window.
- **SC-002**: Trained model achieves ≥ 55% directional accuracy on a held-out validation set (20% of training data).
- **SC-003**: In `augment` mode, the ensemble never passes a contradictory bias signal downstream — agreement rate between LSTM and rule engine is measurable and logged.
- **SC-004**: When model file is absent or inference fails, the pipeline continues without interruption 100% of the time (zero pipeline-blocking failures).
- **SC-005**: All 485 existing unit tests continue to pass after integration — no regression in upstream or downstream pipeline stages.
- **SC-006**: Unit test coverage for LSTM predictor and trainer components ≥ 80%.
- **SC-007**: Training completes on the full `data/historical/XAUUSD_H4.csv` dataset in under 5 minutes on a standard developer machine (CPU-only).

---

## Assumptions

- LSTM input features are derived from raw OHLCV (returns, log-returns, HL-range ratio, body ratio, volume delta) — no external data feeds required.
- Lookback window default is 64 H4 bars (~10.7 days); this is configurable.
- Labels for training are generated from future N-bar price direction (e.g., next 4 H4 bars close higher → bullish), not from SMC rule output — keeping labels independent of the rule engine being replaced.
- Model framework is chosen by developer at implementation time (TensorFlow/Keras or PyTorch); spec is framework-agnostic.
- The `backtest/models/` directory is gitignored; model artifacts are not committed to the repository.
- `mode: replace` is the eventual production target; `mode: augment` is the validation/transition state.

---

## Dependencies

- **spec007** (H4 Bias Engine): Fallback engine used in augment mode and on LSTM failure; must remain importable.
- **spec009** (Backtest Orchestrator): Generates training data; `data/historical/XAUUSD_H4.csv` must exist.
- **spec010** (ML Signal Filter): Consumes `h4_bias` and `h4_bias_strength` at Stage 3.5; downstream contract must not change.
- **spec008** (Bot Orchestrator): Calls Stage 0 bias engine; must pass candle window to new predictor with no interface change.
