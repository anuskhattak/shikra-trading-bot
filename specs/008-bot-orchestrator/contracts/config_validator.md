# Contract: Config Validator

**Module**: `src/orchestrator/config_validator.py`  
**Function**: `validate_config()`  
**Spec**: spec008

---

## Signature

```python
def validate_config(config: dict) -> None:
```

---

## Inputs

| Parameter | Type | Description |
|-----------|------|-------------|
| `config` | `dict` | Parsed YAML config dict (output of `yaml.safe_load()`) |

---

## Outputs

Returns `None` on success. Raises `SystemExit(1)` with a `logger.critical()` message on any validation failure.

---

## Validation Rules

| Config key | Rule | Error message |
|-----------|------|---------------|
| `risk.risk_percent` | `0 < x ≤ 5.0` | `"risk.risk_percent must be between 0 and 5 (got {x})"` |
| `risk.max_lot_size` | `x > 0` | `"risk.max_lot_size must be > 0 (got {x})"` |
| `risk.min_lot_size` | `0 < x < max_lot_size` | `"risk.min_lot_size must be > 0 and < max_lot_size"` |
| `analysis.atr.period` | `int > 0` | `"analysis.atr.period must be a positive integer (got {x})"` |
| `orchestrator.max_reconnect_retries` | `int ≥ 1` | `"orchestrator.max_reconnect_retries must be >= 1 (got {x})"` |
| `smc_engine.confidence_threshold` | `0 < x ≤ 1.0` | `"smc_engine.confidence_threshold must be in (0, 1] (got {x})"` |

---

## Invariants

1. Missing optional keys are silently skipped — only present keys are validated.
2. All failures are reported before `sys.exit()` — but the function exits on the **first** failure (fail-fast).
3. The function is called once at startup, before any MT5 connection is established.

---

## Error Behaviour

| Condition | Behaviour |
|-----------|-----------|
| Any rule violation | `logger.critical(message)` then `sys.exit(1)` |
| Key missing from config | Skip validation for that key |
| Config is `None` or not a dict | `logger.critical("config.yaml is empty or invalid")` then `sys.exit(1)` |

---

## Example

```python
from src.orchestrator.config_validator import validate_config

config = yaml.safe_load(open("config.yaml"))
validate_config(config)  # raises SystemExit if invalid; returns None if valid
```
