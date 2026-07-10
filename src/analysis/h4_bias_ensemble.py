"""H4 Bias Ensemble — strict-agreement combiner for rule engine + LSTM predictor (spec011 US3).

Passes a directional bias downstream only when both H4BiasService (rule-based) and
LSTMBiasPredictor (learned) agree on the same non-RANGING direction.  Disagreement
or either engine returning RANGING → RANGING propagated — this is the conservative
"augment" mode designed to reduce false signals while the LSTM is validated.

Interface contract: refresh() / get_bias() / is_ready() — identical to H4BiasService.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from loguru import logger

from src.analysis.h4_bias import H4BiasResult
from src.analysis.models import OHLCVBar
from src.engine.models import Bias

if TYPE_CHECKING:
    from src.analysis.h4_bias import H4BiasService
    from src.ml.lstm_h4_bias import LSTMBiasPredictor


def _ranging_now() -> H4BiasResult:
    return H4BiasResult(bias=Bias.RANGING, strength=0.0, swing_count=0, timestamp=datetime.now(timezone.utc))


class H4BiasEnsemble:
    """Strict-agreement ensemble: both engines must agree for a directional signal to pass.

    BULLISH+BULLISH → BULLISH (using LSTM strength).
    BEARISH+BEARISH → BEARISH (using LSTM strength).
    Any mismatch or either engine returning RANGING → RANGING.
    Any exception from either engine → RANGING (fail-open, never raises).
    """

    def __init__(
        self,
        rule_engine: "H4BiasService",
        lstm_predictor: "LSTMBiasPredictor",
    ) -> None:
        self._rule_engine = rule_engine
        self._lstm_predictor = lstm_predictor
        self._last_result: Optional[H4BiasResult] = None

    def refresh(self, h4_bars: list[OHLCVBar]) -> H4BiasResult:
        """Run both engines; return directional result only when both agree."""
        try:
            rule_result = self._rule_engine.refresh(h4_bars)
        except Exception as exc:
            logger.warning("H4BiasEnsemble: rule engine raised — RANGING: {}", exc)
            self._last_result = _ranging_now()
            return self._last_result

        try:
            lstm_result = self._lstm_predictor.refresh(h4_bars)
        except Exception as exc:
            logger.warning("H4BiasEnsemble: LSTM predictor raised — RANGING: {}", exc)
            self._last_result = _ranging_now()
            return self._last_result

        rule_bias = rule_result.bias
        lstm_bias = lstm_result.bias

        if rule_bias == lstm_bias and rule_bias != Bias.RANGING:
            logger.debug(
                "H4BiasEnsemble: agreement on {} | rule_str={:.3f} lstm_str={:.3f}",
                lstm_bias.value, rule_result.strength, lstm_result.strength,
            )
            self._last_result = lstm_result
        else:
            logger.info(
                "H4BiasEnsemble: disagreement rule={} lstm={} → RANGING",
                rule_bias.value, lstm_bias.value,
            )
            self._last_result = _ranging_now()

        return self._last_result

    def get_bias(self) -> H4BiasResult:
        """Return last cached result, or RANGING before first refresh."""
        if self._last_result is None:
            return _ranging_now()
        return self._last_result

    def is_ready(self) -> bool:
        """True only after at least one successful refresh call."""
        return self._last_result is not None
