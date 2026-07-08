"""Convenience entry point — run Shikra backtest without knowing the module path.

Usage:
    python run_backtest.py
    python run_backtest.py --config config.yaml
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml
from loguru import logger

from src.backtest.backtest_engine import BacktestEngine


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Shikra historical backtest")
    parser.add_argument(
        "--config",
        default="config.yaml",
        metavar="PATH",
        help="Path to config YAML (default: config.yaml)",
    )
    return parser.parse_args()


def _load_config(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        logger.critical(f"Config file not found: {path}")
        sys.exit(1)
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def main() -> None:
    args = _parse_args()
    config = _load_config(args.config)

    engine = BacktestEngine(config)
    result = engine.run()

    metrics = result.metrics
    if metrics:
        pf = metrics.profit_factor
        pf_str = f"{pf:.2f}" if pf != float("inf") else "inf"
        logger.info(
            f"Backtest complete — "
            f"Win%: {metrics.win_rate_pct:.1f}%  "
            f"PF: {pf_str}  "
            f"MaxDD: {metrics.max_drawdown_pct:.2f}%  "
            f"Trades: {metrics.total_trades}"
        )

    for key, path in result.output_paths.items():
        logger.info(f"  {key}: {path}")


if __name__ == "__main__":
    main()
