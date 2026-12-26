"""The re-weighted bias as a third signal engine in a replay.

The replayed day's bias engine computes every factor as the app does; at each minute
close this hook recombines the factor scores with the challenger's weights and feeds the
result to a signal engine of its own. That engine is the app's own `SignalEngine`, so
its signals have the real levels, lapse, reversal, signal hours and expiry-day cut-off,
and the replay's outcome tracker scores them like the live rule's. It runs as a shadow
(never tradable) on the minute-close rule: its parameters name `trigger` as the live
rule, so the shadow's "other rule" is the minute close. Its signals are told apart by
`shadow = 1` with `entry_mode = 'minute_close'` (a rebuild has no order flow, so the
usual trigger shadow never fires).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

from tradedisha.core.engine.aggregator import Bias, Label
from tradedisha.core.engine.bias_common import BiasComputed
from tradedisha.core.market.session import Session
from tradedisha.nse.engine.signals import SignalEngine
from tradedisha.nse.market.part import NseMarket
from tradedisha.nse.parameters import NseParams
from tradedisha.nse.research.stats import combine

# its signals, in `signals`: not those the app's own rule fired above the entry ceiling
CHALLENGER_SQL = "shadow = 1 AND entry_mode = 'minute_close' AND COALESCE(above_ceiling, 0) = 0"


@dataclass(frozen=True)
class Challenger:
    weights: Mapping[str, float]  # factor name -> weight, sum of sizes one
    entry_threshold: float
    neutral_band: float


def challenger_bias(b: Bias, c: Challenger) -> Bias:
    """`b` with its bias recombined from the factors that read `ok` under the weights."""
    scores = {x.result.name: x.result.score for x in b.contributions if x.result.quality == "ok"}
    value = combine(scores, c.weights) or 0.0
    band = c.neutral_band
    label: Label = "Bullish" if value >= band else "Bearish" if value <= -band else "Neutral"
    return replace(b, bias=value, label=label, strength=round(abs(value) * 100))


def challenger_params(p: NseParams, c: Challenger) -> NseParams:
    """The app's parameters with the challenger's thresholds, `trigger` named live so the
    shadow engine runs the minute close."""
    bias = p.bias.model_copy(
        update={"entry_threshold": c.entry_threshold, "neutral_band": c.neutral_band}
    )
    signal = p.signal.model_copy(update={"entry_mode": "trigger"})
    return p.model_copy(update={"bias": bias, "signal": signal})


class ChallengerHook:
    """Add to a session's bias listeners before it starts; the engine is built at the
    first minute close, once the session has resolved its instruments."""

    def __init__(self, session: Session, challenger: Challenger) -> None:
        self._session = session
        self._challenger = challenger
        self.engine: SignalEngine | None = None

    def _build(self) -> SignalEngine:
        """A shadow signal engine on the challenger's weights, beside the app's own."""
        s = self._session
        nse = NseMarket.of(s)
        assert nse is not None
        assert nse.chains is not None
        return SignalEngine(
            clock=s.clock,
            params=lambda: challenger_params(s.params().section(NseParams), self._challenger),
            resolved=nse.resolved,
            chains=nse.chains.chains,
            conn=s.conn,  # the replay's own database
            feed_live=nse.live,
            max_late_ms=nse.settings.feed_live_max_tick_age_ms,
            enforce_hours=s.enforce_hours,
            market_open=nse.settings.market_open,
            market_close=nse.settings.market_close,
            risk_free_rate=s.settings.risk_free_rate,
            on_signal=nse.on_signal,  # so the replay's outcome tracker scores it
            shadow=True,
            config_version=s.config_version,
            spot_candles=nse.spot_candles,
        )

    def __call__(self, b: BiasComputed) -> None:
        if self.engine is None:
            self.engine = self._build()
        # lapse is checked at each minute close (the app's own engines are also ticked
        # every half second): a signal ends up to a minute late, as nothing fills here
        self.engine.on_bias(replace(b, bias=challenger_bias(b.bias, self._challenger)))
