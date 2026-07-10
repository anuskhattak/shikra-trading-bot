"""Unit tests for src/analysis/h4_bias_ensemble.py — spec011, Phase 5 (T023)."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from src.analysis.h4_bias import H4BiasResult
from src.analysis.models import OHLCVBar
from src.engine.models import Bias


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _result(bias: Bias, strength: float = 0.80) -> H4BiasResult:
    return H4BiasResult(bias=bias, strength=strength, swing_count=2, timestamp=datetime.now(timezone.utc))


def _bars(n: int = 4) -> list[OHLCVBar]:
    return [
        OHLCVBar(open=2000.0, high=2005.0, low=1995.0, close=2003.0,
                 volume=1000.0, timestamp=datetime.now(timezone.utc))
        for _ in range(n)
    ]


def _mock_engine(return_value_or_exc) -> MagicMock:
    mock = MagicMock()
    if isinstance(return_value_or_exc, Exception):
        mock.refresh.side_effect = return_value_or_exc
    else:
        mock.refresh.return_value = return_value_or_exc
    return mock


def _ensemble(rule_rv, lstm_rv):
    from src.analysis.h4_bias_ensemble import H4BiasEnsemble
    return H4BiasEnsemble(
        rule_engine=_mock_engine(rule_rv),
        lstm_predictor=_mock_engine(lstm_rv),
    )


# ---------------------------------------------------------------------------
# T023 — H4BiasEnsemble.refresh() tests
# ---------------------------------------------------------------------------

class TestH4BiasEnsemble:
    """T023: H4BiasEnsemble strict-agreement logic and fail-open contracts."""

    def test_both_bullish_returns_bullish_with_lstm_strength(self) -> None:
        lstm_r = _result(Bias.BULLISH, strength=0.85)
        ens = _ensemble(_result(Bias.BULLISH, strength=0.70), lstm_r)
        result = ens.refresh(_bars())
        assert result.bias == Bias.BULLISH
        assert result.strength == pytest.approx(0.85)  # LSTM result used, not rule engine

    def test_both_bearish_returns_bearish(self) -> None:
        lstm_r = _result(Bias.BEARISH, strength=0.90)
        ens = _ensemble(_result(Bias.BEARISH, strength=0.60), lstm_r)
        result = ens.refresh(_bars())
        assert result.bias == Bias.BEARISH
        assert result.strength == pytest.approx(0.90)

    def test_lstm_bullish_rule_bearish_returns_ranging(self) -> None:
        ens = _ensemble(_result(Bias.BEARISH), _result(Bias.BULLISH))
        result = ens.refresh(_bars())
        assert result.bias == Bias.RANGING
        assert result.strength == 0.0

    def test_lstm_ranging_rule_bullish_returns_ranging(self) -> None:
        ens = _ensemble(_result(Bias.BULLISH), _result(Bias.RANGING, 0.0))
        result = ens.refresh(_bars())
        assert result.bias == Bias.RANGING
        assert result.strength == 0.0

    def test_rule_ranging_lstm_bullish_returns_ranging(self) -> None:
        ens = _ensemble(_result(Bias.RANGING, 0.0), _result(Bias.BULLISH))
        result = ens.refresh(_bars())
        assert result.bias == Bias.RANGING

    def test_both_ranging_returns_ranging(self) -> None:
        ens = _ensemble(_result(Bias.RANGING, 0.0), _result(Bias.RANGING, 0.0))
        result = ens.refresh(_bars())
        assert result.bias == Bias.RANGING
        assert result.strength == 0.0

    def test_rule_engine_exception_returns_ranging_no_raise(self) -> None:
        """FR-004: any exception in rule engine → RANGING, no re-raise."""
        ens = _ensemble(RuntimeError("rule broken"), _result(Bias.BULLISH))
        result = ens.refresh(_bars())
        assert result.bias == Bias.RANGING
        assert result.strength == 0.0

    def test_lstm_exception_returns_ranging_no_raise(self) -> None:
        """FR-004: any exception in LSTM predictor → RANGING, no re-raise."""
        ens = _ensemble(_result(Bias.BULLISH), RuntimeError("GPU OOM"))
        result = ens.refresh(_bars())
        assert result.bias == Bias.RANGING
        assert result.strength == 0.0

    def test_is_ready_false_before_refresh(self) -> None:
        ens = _ensemble(_result(Bias.BULLISH), _result(Bias.BULLISH))
        assert ens.is_ready() is False

    def test_is_ready_true_after_successful_refresh(self) -> None:
        ens = _ensemble(_result(Bias.BULLISH), _result(Bias.BULLISH))
        ens.refresh(_bars())
        assert ens.is_ready() is True

    def test_is_ready_true_even_after_disagreement(self) -> None:
        """is_ready reflects that a refresh happened, regardless of agreement outcome."""
        ens = _ensemble(_result(Bias.BULLISH), _result(Bias.BEARISH))
        ens.refresh(_bars())
        assert ens.is_ready() is True

    def test_get_bias_returns_ranging_before_first_refresh(self) -> None:
        ens = _ensemble(_result(Bias.BULLISH), _result(Bias.BULLISH))
        assert ens.get_bias().bias == Bias.RANGING

    def test_get_bias_returns_last_cached_result(self) -> None:
        lstm_r = _result(Bias.BEARISH, strength=0.75)
        ens = _ensemble(_result(Bias.BEARISH, 0.60), lstm_r)
        ens.refresh(_bars())
        assert ens.get_bias().bias == Bias.BEARISH
        assert ens.get_bias().strength == pytest.approx(0.75)

    def test_result_is_h4biasresult_instance(self) -> None:
        ens = _ensemble(_result(Bias.BULLISH), _result(Bias.BULLISH))
        result = ens.refresh(_bars())
        assert isinstance(result, H4BiasResult)
