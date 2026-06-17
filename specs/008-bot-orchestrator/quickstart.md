# Quickstart: Bot Orchestrator (spec008)

**Branch**: `008-bot-orchestrator` | **Date**: 2026-06-16

---

## What spec008 adds to the existing bot

The core live trading loop already exists from spec009. Spec008 makes it production-ready by adding:

| Feature | File(s) |
|---------|---------|
| H4 and D1 bar event detection | `src/orchestrator/bar_monitor.py` |
| H4/D1 event handlers in orchestrator | `src/orchestrator/strategy_orchestrator.py` |
| Dry-run mode (`--dry-run`) | `main.py`, `strategy_orchestrator.py` |
| CLI argument parsing | `main.py` |
| Startup config validation | `src/orchestrator/config_validator.py` |
| Enhanced startup banner | `strategy_orchestrator.py` |
| Failed-order pause after N consecutive failures | `strategy_orchestrator.py` |
| Daily reset on D1 bar close | `strategy_orchestrator.py` |

---

## Running the bot

### Live mode (real orders)
```bash
python main.py
```
MT5 credentials must be set in the environment:
```bash
set MT5_ACCOUNT=12345678
set MT5_PASSWORD=your_password
set MT5_SERVER=MetaQuotes-Demo
```

### Dry-run mode (no real orders placed)
```bash
python main.py --dry-run
```
All pipeline stages run identically; order submission is suppressed and logged as `DRY-RUN`.

### Custom config file
```bash
python main.py --config path/to/my_config.yaml --dry-run
```

---

## How multi-timeframe events work

The polling loop fires every 10 seconds. On each tick:

1. Probe latest bar timestamps for H1, H4, and D1
2. If any TF has a new closed bar → fetch 150 bars for all TFs (one shared fetch)
3. Dispatch events in order: **D1 → H4 → H1**

| Event | Handler | What it does |
|-------|---------|-------------|
| D1 close | `_on_d1_bar()` | Reset daily counters, update day-start equity |
| H4 close | `_on_h4_bar()` | Refresh H4 ATR, refresh H4 bias |
| H1 close | `_on_new_bar()` | Run full 5-stage pipeline → entry decision |

On startup (first poll), all three TFs fire simultaneously — D1 first, H4 second, H1 last.

---

## Dry-run mode notes

- Pipeline runs completely (ATR, SMC, filters, risk)
- `execute_signal()` is never called
- Position management (`manage_open_positions()`) still runs — dry-run does not affect open positions from previous sessions
- Log output includes `DRY-RUN` prefix on suppressed orders

---

## Config validation

Config is validated at startup before any MT5 connection. Bad config exits immediately:

```
CRITICAL | risk.risk_percent must be between 0 and 5 (got -1.0)
```

To check config validity without starting the bot, run:
```bash
python -c "
import yaml
from src.orchestrator.config_validator import validate_config
validate_config(yaml.safe_load(open('config.yaml')))
print('Config OK')
"
```

---

## Failed-order pause

After `orchestrator.max_consecutive_failures` (default 3) consecutive non-`ORDER_PLACED` results:
- New entries are paused (same effect as kill-switch, but temporary)
- Position management continues
- Counter resets at the next D1 close (daily reset)
- Can be manually reset by deploying the kill-switch file, waiting one D1 bar, or restarting the bot

---

## Kill switch

Write `logs/kill_switch.json` (any content) to pause entries immediately without stopping the bot:
```bash
echo "{}" > logs/kill_switch.json
```
Delete the file to resume:
```bash
del logs\kill_switch.json
```
