# Contract: H4BiasEnsemble

**File**: `src/analysis/h4_bias_ensemble.py`  
**Purpose**: Augment mode wrapper — combines rule-based H4BiasService + LSTMBiasPredictor

---

## Interface (identical to H4BiasService)

```python
class H4BiasEnsemble:

    def __init__(
        self,
        rule_engine: H4BiasService,
        lstm_predictor: LSTMBiasPredictor,
    ) -> None:
        """Wrap both engines. Neither may be None."""

    def refresh(self, h4_bars: list[OHLCVBar]) -> H4BiasResult:
        """Run both engines; return agreed bias or RANGING on disagreement.
        
        Agreement rule: both must return the same non-RANGING bias.
        When agreed: return LSTM result (strength = LSTM softmax max_prob).
        When disagreed: return H4BiasResult(RANGING, 0.0, ...).
        
        Logs at INFO when engines disagree: rule_bias vs lstm_bias.
        Never raises.
        """

    def get_bias(self) -> H4BiasResult:
        """Return last cached result."""

    def is_ready(self) -> bool:
        """True only after both engines have completed at least one refresh."""
```

---

## Agreement Logic

```
rule_result  = rule_engine.refresh(h4_bars)
lstm_result  = lstm_predictor.refresh(h4_bars)

if rule_result.bias == lstm_result.bias and rule_result.bias != Bias.RANGING:
    cache = lstm_result   # LSTM strength preferred (probability-calibrated)
else:
    cache = H4BiasResult(bias=Bias.RANGING, strength=0.0, swing_count=0, timestamp=now)
    logger.info("H4BiasEnsemble: disagreement rule={} lstm={} → RANGING", ...)

return cache
```

---

## Rationale

- Rule engine provides SMC-validated structure confirmation
- LSTM provides learned pattern recognition
- Disagreement → conservative RANGING (Risk First principle)
- `swing_count` from rule engine is preserved when agreed (for audit/logging)
