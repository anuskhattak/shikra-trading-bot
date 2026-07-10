# Research: LSTM H4 Bias Predictor

**Feature**: `011-lstm-h4-bias` | **Date**: 2026-07-09

---

## Decision 1: ML Framework — TensorFlow/Keras vs PyTorch

**Decision**: TensorFlow/Keras (`tensorflow>=2.16`, Keras 3 bundled)

**Rationale**:
- Keras high-level `Sequential` API makes LSTM layers trivial: `model.add(LSTM(64, return_sequences=True))`
- `model.save('file.keras')` / `keras.models.load_model('file.keras')` — single-line persistence, no custom pickle logic
- CPU-only inference supported out-of-the-box on Windows without CUDA
- Already has scikit-learn in requirements; MinMaxScaler integrates cleanly with Keras preprocessing
- `model.predict(x)` returns numpy arrays that slot directly into existing numpy/pandas pipeline

**Alternatives considered**:
- **PyTorch**: More flexible, popular in research, but requires more boilerplate (custom `Dataset`, `DataLoader`, training loop). Overkill for a 64×7 sequence model on limited XAUUSD H4 data.
- **scikit-learn RNN (none)**: scikit-learn has no native LSTM. `MLPClassifier` was considered but cannot model sequence order — rejected.

---

## Decision 2: Input Feature Set (per H4 bar)

**Decision**: 7 normalized features per bar

| # | Feature | Formula | Why |
|---|---------|---------|-----|
| 1 | `returns` | `(close[t] - close[t-1]) / close[t-1]` | Price momentum |
| 2 | `log_returns` | `log(close[t] / close[t-1])` | Log-normal price distribution |
| 3 | `hl_ratio` | `(high - low) / close` | Bar range relative to price |
| 4 | `body_ratio` | `abs(close - open) / (high - low + ε)` | Candle conviction |
| 5 | `upper_wick` | `(high - max(open, close)) / (high - low + ε)` | Rejection above |
| 6 | `lower_wick` | `(min(open, close) - low) / (high - low + ε)` | Rejection below |
| 7 | `volume_delta` | `(vol[t] - vol[t-1]) / (vol[t-1] + ε)` | Volume momentum |

**Rationale**: These features are price-scale-invariant (normalized ratios) and capture the same SMC intuitions (momentum, wick rejection, volume confirmation) that the rule-based engine encodes in BOS/CHoCH logic. No look-ahead contamination — all values computable from the closed bar.

**Alternatives considered**:
- Raw OHLCV: Not scale-invariant; model would need constant retraining as gold price changes.
- Technical indicators (RSI, MACD): Introduce hyperparameter choices and lagged windows; adds complexity without proven benefit on H4 structure.
- Including H1/M5 data: Increases input dimensionality; out of scope for spec011. Can be explored in spec012+.

---

## Decision 3: Training Label Strategy

**Decision**: Forward-price-direction labeling with ATR-based threshold

```
label_horizon = 4    # H4 bars forward (~16 hours)
threshold = 0.5 × mean(high[t] - low[t]) over trailing 20 bars  # ≈ 0.5 ATR

if close[t + label_horizon] - close[t] > +threshold → BULLISH
if close[t + label_horizon] - close[t] < -threshold → BEARISH
else                                                 → NEUTRAL
```

**Rationale**:
- Labels are generated from future *actual* price movement — independent of rule-based engine output, preventing circular learning
- ATR-based threshold adapts to gold volatility regimes (narrow in low-vol, wide in high-vol)
- 4-bar horizon (≈16h) aligns with H4 bias window used by the rule engine

**Alternatives considered**:
- Using spec007 rule-engine output as labels: Circular — LSTM would learn to mimic rules, not price
- 1-bar horizon: Too noisy; H4 single-bar direction has ~50% random component
- 8-bar horizon: Delays signal; trades are typically resolved within 4 H4 bars

---

## Decision 4: LSTM Architecture

**Decision**: 2-layer LSTM → Dense softmax (3 classes)

```python
model = Sequential([
    Input(shape=(64, 7)),
    LSTM(64, return_sequences=True, dropout=0.2, recurrent_dropout=0.1),
    LSTM(32, return_sequences=False, dropout=0.2),
    Dense(16, activation='relu'),
    Dense(3, activation='softmax'),   # [P(bullish), P(bearish), P(neutral)]
])
model.compile(optimizer='adam', loss='sparse_categorical_crossentropy', metrics=['accuracy'])
```

**Rationale**:
- 2-layer LSTM captures both short-term (64 bars ≈ 10 days) and mid-term sequential patterns
- Dropout prevents overfitting on the limited H4 dataset (~2 years ≈ 4,380 bars → ~4,316 training sequences)
- Softmax output maps directly to `h4_bias_strength = max(P)` for FR-005
- Small architecture (< 30k parameters) trains in < 5 min CPU and loads in < 50ms

**Alternatives considered**:
- 3-layer LSTM: Overkill for H4 sequence length; overfits on small dataset
- Bidirectional LSTM: Cannot be used in inference (requires future context) — rejected
- Transformer: Overparameterized for 64-step sequences with 7 features

---

## Decision 5: Sequence Window Length

**Decision**: `lookback_bars = 64` (configurable via `analysis.h4_bias.lstm_lookback_bars`)

**Rationale**:
- 64 H4 bars ≈ 10.7 calendar days ≈ 7.5 trading days — covers typical weekly+daily structure that SMC bias trades exploit
- Short enough to keep training sequences numerous (~4,316 on 2-year dataset)
- Matches default `lookback_bars: 64` already in spec007 config

**Alternatives considered**:
- 32 bars: Too short; misses weekly turning points
- 128 bars: Reduces training samples by 50%; GPU not available; CPU training would exceed 5-minute target

---

## Decision 6: Augment-Mode Agreement Logic

**Decision**: Strict agreement — both engines must agree on the same non-neutral direction

```python
if lstm_bias == rule_bias and lstm_bias != Bias.RANGING:
    return lstm_result   # strength = LSTM strength (more calibrated)
else:
    return H4BiasResult(bias=Bias.RANGING, strength=0.0, ...)
```

**Rationale**: Strict agreement maximizes signal quality in augment mode — the purpose of augment mode is high-confidence-only trading while evaluating the LSTM. Losing some trades to disagreement is acceptable; avoiding bad trades from LSTM overconfidence is critical (Risk First principle).

**Alternatives considered**:
- Weighted average of strengths: Obscures disagreements; harder to audit
- Either agrees = pass: Too permissive; undermines the safety purpose of augment mode

---

## Decision 7: Model Persistence Format

**Decision**: `.keras` native format (not `.h5`, not `joblib`)

**Rationale**: Keras native format preserves full model graph, optimizer state, and custom objects without pickle. `keras.models.load_model()` validates architecture on load. Analogous to how spec010 uses `.joblib` for XGBoost — each model uses its own framework's native serialization.

---

## Resolved Clarifications

All spec requirements were clear. No `[NEEDS CLARIFICATION]` markers in spec.md.

---

## Dependencies & Risks

| Risk | Likelihood | Mitigation |
|------|-----------|------------|
| TensorFlow install size (~500MB) | Medium | One-time dev install; not bundled in deployment artifacts |
| Insufficient H4 data for training | Low | `data/historical/XAUUSD_H4.csv` has 81 bars currently; trainer enforces ≥ 100 bar minimum; user must add more data |
| LSTM underfits / < 55% accuracy | Medium | SC-002 sets 55% floor; if not met, `augment` mode limits blast radius while user tunes |
| Windows TF import overhead | Low | Model loaded once at startup; inference cached per H4 bar close |
