"""NIFTY's paper-trading rules (spec §10): options are bought, a flat fee per lot."""

from __future__ import annotations

from tradedisha.core.engine.paper import METALS, PaperRules
from tradedisha.nse.parameters import NseParams


def index_rules() -> PaperRules[NseParams]:
    """NIFTY options: the `paper` section, a flat fee per lot."""
    return PaperRules(
        owns=lambda index: index not in METALS,
        square_off=lambda p: p.paper.square_off_time,
        lots=lambda p, _c: p.paper.lots,
        cost=lambda p, _entry, _qty, lots: p.paper.cost_per_trade * lots,
        block=lambda _p, _index, entry, qty, cost: entry * qty + cost,  # the premium paid
        last_entry=lambda p, expiry_day: (
            p.signal.last_signal_time_expiry if expiry_day else p.signal.last_signal_time
        ),
    )
