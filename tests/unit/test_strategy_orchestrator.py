"""Unit tests for StrategyOrchestrator._build_bias_service() — spec011, Phase 5 (T024).

Tests the factory method that routes between H4BiasService, LSTMBiasPredictor,
and H4BiasEnsemble based on config flags.  Real MT5/broker dependencies are not
needed — factory is a static method tested in isolation.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Config helpers
# ---------------------------------------------------------------------------

def _config(
    lstm_enabled: bool = False,
    lstm_mode: str = "augment",
    model_path: str = "backtest/models",
) -> dict:
    return {
        "analysis": {
            "h4_bias": {
                "lstm_enabled": lstm_enabled,
                "lstm_mode": lstm_mode,
                "lstm_lookback_bars": 64,
                "lstm_confidence_threshold": 0.55,
                "lookback_bars": 20,
                "fractal_n": 2,
                "bullish_strength_threshold": 0.60,
                "bearish_strength_threshold": 0.60,
            }
        },
        "ml": {"model_path": model_path},
    }


# ---------------------------------------------------------------------------
# T024 — factory routing tests
# ---------------------------------------------------------------------------

class TestBuildBiasServiceFactory:
    """T024: _build_bias_service() routes correctly for all 5 config states."""

    @patch("src.orchestrator.strategy_orchestrator.H4BiasService")
    def test_lstm_disabled_returns_h4_bias_service(self, MockH4BiasService) -> None:
        from src.orchestrator.strategy_orchestrator import StrategyOrchestrator
        config = _config(lstm_enabled=False)
        result = StrategyOrchestrator._build_bias_service(config)
        MockH4BiasService.assert_called_once_with(config)
        assert result is MockH4BiasService.return_value

    @patch("src.orchestrator.strategy_orchestrator.LSTMBiasPredictor")
    @patch("src.orchestrator.strategy_orchestrator.H4BiasService")
    def test_mode_replace_valid_model_returns_predictor(
        self, MockH4BiasService, MockLSTMBiasPredictor
    ) -> None:
        from src.orchestrator.strategy_orchestrator import StrategyOrchestrator
        mock_predictor = MagicMock()
        MockLSTMBiasPredictor.from_config.return_value = mock_predictor

        config = _config(lstm_enabled=True, lstm_mode="replace")
        result = StrategyOrchestrator._build_bias_service(config)

        MockLSTMBiasPredictor.from_config.assert_called_once_with(config)
        assert result is mock_predictor
        MockH4BiasService.assert_not_called()

    @patch("src.orchestrator.strategy_orchestrator.LSTMBiasPredictor")
    @patch("src.orchestrator.strategy_orchestrator.H4BiasService")
    def test_mode_replace_missing_model_falls_back_to_h4_bias_service(
        self, MockH4BiasService, MockLSTMBiasPredictor
    ) -> None:
        from src.orchestrator.strategy_orchestrator import StrategyOrchestrator
        MockLSTMBiasPredictor.from_config.return_value = None  # model absent

        config = _config(lstm_enabled=True, lstm_mode="replace")
        result = StrategyOrchestrator._build_bias_service(config)

        assert result is MockH4BiasService.return_value
        MockH4BiasService.assert_called_once_with(config)

    @patch("src.orchestrator.strategy_orchestrator.H4BiasEnsemble")
    @patch("src.orchestrator.strategy_orchestrator.LSTMBiasPredictor")
    @patch("src.orchestrator.strategy_orchestrator.H4BiasService")
    def test_mode_augment_valid_model_returns_ensemble(
        self, MockH4BiasService, MockLSTMBiasPredictor, MockH4BiasEnsemble
    ) -> None:
        from src.orchestrator.strategy_orchestrator import StrategyOrchestrator
        mock_predictor = MagicMock()
        MockLSTMBiasPredictor.from_config.return_value = mock_predictor

        config = _config(lstm_enabled=True, lstm_mode="augment")
        result = StrategyOrchestrator._build_bias_service(config)

        MockLSTMBiasPredictor.from_config.assert_called_once_with(config)
        MockH4BiasEnsemble.assert_called_once_with(
            rule_engine=MockH4BiasService.return_value,
            lstm_predictor=mock_predictor,
        )
        assert result is MockH4BiasEnsemble.return_value

    @patch("src.orchestrator.strategy_orchestrator.H4BiasEnsemble")
    @patch("src.orchestrator.strategy_orchestrator.LSTMBiasPredictor")
    @patch("src.orchestrator.strategy_orchestrator.H4BiasService")
    def test_mode_augment_missing_model_falls_back_to_h4_bias_service(
        self, MockH4BiasService, MockLSTMBiasPredictor, MockH4BiasEnsemble
    ) -> None:
        from src.orchestrator.strategy_orchestrator import StrategyOrchestrator
        MockLSTMBiasPredictor.from_config.return_value = None  # model absent

        config = _config(lstm_enabled=True, lstm_mode="augment")
        result = StrategyOrchestrator._build_bias_service(config)

        MockH4BiasEnsemble.assert_not_called()
        # H4BiasService called once for fallback only (not for rule_engine inside ensemble)
        assert result is MockH4BiasService.return_value
