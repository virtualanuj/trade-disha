"""A computed bias in tests, whichever market's engine made it."""

from __future__ import annotations

from tradedisha.core.engine.bias_common import BiasComputed
from tradedisha.core.indicators import EvidenceInfo


def info_of(b: BiasComputed, name: str) -> EvidenceInfo:
    """Where the evidence row `name` says its data came from."""
    info = next(c.result.info for c in b.bias.contributions if c.result.name == name)
    assert info is not None, name
    return info
