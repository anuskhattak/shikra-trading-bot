# Contract: LSTMBiasPredictor

**File**: `src/ml/lstm_h4_bias.py`  
**Purpose**: LSTM inference — drop-in replacement for `H4BiasService` at Stage 0

---

## Interface (identical to H4BiasService)

```python
class LSTMBiasPredictor:

    def __init__(self, config: dict) -> None:
        """Load model and scaler from backtest/models/.
        
        Reads config['analysis']['h4_bias'] for:
          - lstm_lookback_bars (int, default 64)
          - lstm_confidence_threshold (float, default 0.55)
        
        Raises FileNotFoundError if model or columns file missing.
        Call LSTMBiasPredictor.from_config() for fail-safe construction.
        """

    @classmethod
    def from_config(cls, config: dict) -> Optional["LSTMBiasPredictor"]:
        """Return None (not raise) if model absent, disabled, or load fails.
        
        Mirrors SignalFilter.from_config() pattern from spec010.
        Pipeline callers use this instead of __init__ for fail-open behavior.
        """

    def refresh(self, h4_bars: list[OHLCVBar]) -> H4BiasResult:
        """Run LSTM inference on the latest h4_bars window.
        
        Returns H4BiasResult with bias=RANGING/strength=0.0 if:
          - len(h4_bars) < lookback_bars (cold start)
          - inference raises any exception (fail-open, FR-004)
          - max softmax probability < confidence_threshold (FR-005)
        
        Logs at DEBUG: bias, strength, latency_ms, mode="lstm"
        Never raises.
        """

    def get_bias(self) -> H4BiasResult:
        """Return last cached result, or RANGING/0.0 before first refresh."""

    def is_ready(self) -> bool:
        """True only after at least one successful inference with enough bars."""
```

---

## Behaviour Contract

| Scenario | Return value |
|----------|-------------|
| First call, < 64 bars available | `H4BiasResult(RANGING, 0.0, 0, now)` |
| Model file missing | `from_config()` returns `None` |
| Inference exception | `H4BiasResult(RANGING, 0.0, 0, now)` + WARNING log |
| `max_prob < 0.55` | `H4BiasResult(RANGING, 0.0, 0, now)` |
| `max_prob ≥ 0.55`, class=0 | `H4BiasResult(BULLISH, max_prob, 0, now)` |
| `max_prob ≥ 0.55`, class=1 | `H4BiasResult(BEARISH, max_prob, 0, now)` |
| `max_prob ≥ 0.55`, class=2 | `H4BiasResult(RANGING, max_prob, 0, now)` |

---

## Internal Flow

```
refresh(h4_bars)
    1. len check → cold start guard
    2. FeatureBuilder.build(h4_bars[-lookback_bars:]) → (64, 7) features
    3. scaler.transform(features) → normalized (64, 7)
    4. model.predict(x[None, ...]) → softmax (1, 3)
    5. max_class = argmax; max_prob = max value
    6. if max_prob < threshold → RANGING
    7. map class index → Bias enum
    8. cache result; log DEBUG
    9. return H4BiasResult
```
