"""Shikra Trading Bot — live XAUUSD entry point (spec009 T012, spec008 US1).

Usage:
    python main.py [--config PATH] [--dry-run]

Credentials are loaded from environment variables (set via .env or system env):
    MT5_ACCOUNT   — broker account number (int)
    MT5_PASSWORD  — broker account password
    MT5_SERVER    — broker server name (e.g. "MetaQuotes-Demo")

Config is loaded from config.yaml in the working directory (override with --config).
Kill switch: write logs/kill_switch.json to halt new entries without stopping the bot.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv
from loguru import logger

from src.analysis.atr_service import ATRService
from src.broker.connection import BrokerConnection
from src.broker.order_manager import OrderManager
from src.execution.execution_engine import ExecutionEngine
from src.orchestrator.config_validator import validate_config
from src.orchestrator.strategy_orchestrator import StrategyOrchestrator

try:
    from src.monitoring.dashboard import DashboardPanel
    from src.monitoring.whatsapp_notifier import WhatsAppNotifier
    from src.monitoring.daily_summary import DailySummaryService
    _MONITORING_AVAILABLE = True
except ImportError:
    _MONITORING_AVAILABLE = False

load_dotenv()

_KILL_SWITCH_PATH = Path("logs/kill_switch.json")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Shikra XAUUSD trading bot")
    parser.add_argument("--config", default="config.yaml", metavar="PATH",
                        help="Path to config YAML (default: config.yaml)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Suppress live orders; run full pipeline in read-only mode")
    return parser.parse_args()


def _load_config(path: str = "config.yaml") -> dict:
    config_path = Path(path)
    if not config_path.exists():
        logger.critical(f"config.yaml not found at {config_path.resolve()}")
        sys.exit(1)
    with config_path.open() as f:
        return yaml.safe_load(f)


def main() -> None:
    args = _parse_args()
    config = _load_config(args.config)
    validate_config(config)

    # CLI --dry-run takes precedence over config.yaml dry_run key
    dry_run = args.dry_run or config.get("orchestrator", {}).get("dry_run", False)

    account  = int(os.getenv("MT5_ACCOUNT", "0"))
    password = os.getenv("MT5_PASSWORD", "")
    server   = os.getenv("MT5_SERVER", "")

    if not account or not password or not server:
        logger.critical(
            "MT5 credentials missing — set MT5_ACCOUNT, MT5_PASSWORD, MT5_SERVER "
            "in .env or environment variables"
        )
        sys.exit(1)

    magic = config.get("execution", {}).get("magic_number", 202605)
    kill_switch_path = Path(
        config.get("execution", {}).get("kill_switch_path", str(_KILL_SWITCH_PATH))
    )

    broker        = BrokerConnection(account, password, server)
    order_manager = OrderManager(magic_number=magic)
    atr_service   = ATRService(config)
    exec_engine   = ExecutionEngine(order_manager, config, kill_switch_path=kill_switch_path)

    if _MONITORING_AVAILABLE:
        notifier      = WhatsAppNotifier(config)
        dashboard     = DashboardPanel(config)
        daily_summary = DailySummaryService(config, notifier)
    else:
        dashboard = notifier = daily_summary = None
        logger.warning("Monitoring modules not yet installed — running without dashboard/alerts")

    orchestrator  = StrategyOrchestrator(
        broker, order_manager, atr_service, exec_engine, config,
        kill_switch_path=kill_switch_path,
        dry_run=dry_run,
        dashboard=dashboard,
        notifier=notifier,
        daily_summary=daily_summary,
    )

    try:
        orchestrator.run()
    except KeyboardInterrupt:
        logger.info("Shikra stopped by user")
    except SystemExit as exc:
        logger.critical(f"Shikra halted: {exc}")
        sys.exit(int(str(exc)) if str(exc).isdigit() else 1)


if __name__ == "__main__":
    main()
