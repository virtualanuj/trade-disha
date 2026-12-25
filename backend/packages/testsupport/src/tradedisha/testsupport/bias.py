"""A computed bias in tests, whichever market's engine made it."""

from __future__ import annotations

from tradedisha.core.engine.aggregator import Bias, Label
from tradedisha.core.engine.bias_common import BiasComputed, OverlayPoint
from tradedisha.core.indicators import EvidenceInfo


def info_of(b: BiasComputed, name: str) -> EvidenceInfo:
    """Where the evidence row `name` says its data came from."""
    info = next(c.result.info for c in b.bias.contributions if c.result.name == name)
    assert info is not None, name
    return info


def bias_of(value: float) -> Bias:
    """A bias of this value with no evidence, labelled as the engines would."""
    label: Label = "Bullish" if value >= 0.2 else "Bearish" if value <= -0.2 else "Neutral"
    return Bias(value, label, round(abs(value) * 100), {}, {}, [], False)


def computed(name: str, minute_ts: int, value: float) -> BiasComputed:
    """That bias, as the engine of the market `name` hands it on at a minute's close."""
    return BiasComputed(
        name, minute_ts, bias_of(value), OverlayPoint(minute_ts, None, None, None, None, 0)
    )
