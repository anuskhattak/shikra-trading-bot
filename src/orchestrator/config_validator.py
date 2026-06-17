"""Config validation for the Shikra trading bot — fail-fast checks before MT5 connection.

Validates 6 config keys: risk.risk_percent, risk.max_lot_size, risk.min_lot_size,
analysis.atr.period, orchestrator.max_reconnect_retries, smc_engine.confidence_threshold.
Missing keys are silently skipped. First violation calls logger.critical() then sys.exit(1).
"""
import sys

from loguru import logger


def validate_config(config: dict) -> None:
    """Validate critical config values before any MT5 connection is established.

    Checks 6 keys (fail-fast — exits on first violation):
      1. risk.risk_percent                  — must be in (0, 5]
      2. risk.max_lot_size                  — must be > 0
      3. risk.min_lot_size                  — must be > 0 and < max_lot_size
      4. analysis.atr.period                — must be a positive integer
      5. orchestrator.max_reconnect_retries — must be int >= 1
      6. smc_engine.confidence_threshold    — must be in (0, 1]

    Missing keys are silently skipped. Config=None or non-dict exits immediately.
    """
    if config is None or not isinstance(config, dict):
        logger.critical("config.yaml is empty or invalid")
        sys.exit(1)

    risk = config.get("risk", {})
    analysis = config.get("analysis", {})
    orch = config.get("orchestrator", {})
    smc = config.get("smc_engine", {})

    # rule 1: risk.risk_percent in (0, 5]
    if "risk_percent" in risk:
        x = risk["risk_percent"]
        if not (0 < x <= 5.0):
            logger.critical(f"risk.risk_percent must be between 0 and 5 (got {x})")
            sys.exit(1)

    # rule 2: risk.max_lot_size > 0
    if "max_lot_size" in risk:
        x = risk["max_lot_size"]
        if not (x > 0):
            logger.critical(f"risk.max_lot_size must be > 0 (got {x})")
            sys.exit(1)

    # rule 3: 0 < risk.min_lot_size < max_lot_size
    if "min_lot_size" in risk:
        x = risk["min_lot_size"]
        max_lot = risk.get("max_lot_size", float("inf"))
        if not (0 < x < max_lot):
            logger.critical("risk.min_lot_size must be > 0 and < max_lot_size")
            sys.exit(1)

    # rule 4: analysis.atr.period is positive integer
    atr = analysis.get("atr", {})
    if "period" in atr:
        x = atr["period"]
        if not (isinstance(x, int) and x > 0):
            logger.critical(f"analysis.atr.period must be a positive integer (got {x})")
            sys.exit(1)

    # rule 5: orchestrator.max_reconnect_retries is int >= 1
    if "max_reconnect_retries" in orch:
        x = orch["max_reconnect_retries"]
        if not (isinstance(x, int) and x >= 1):
            logger.critical(f"orchestrator.max_reconnect_retries must be >= 1 (got {x})")
            sys.exit(1)

    # rule 6: smc_engine.confidence_threshold in (0, 1]
    if "confidence_threshold" in smc:
        x = smc["confidence_threshold"]
        if not (0 < x <= 1.0):
            logger.critical(f"smc_engine.confidence_threshold must be in (0, 1] (got {x})")
            sys.exit(1)
