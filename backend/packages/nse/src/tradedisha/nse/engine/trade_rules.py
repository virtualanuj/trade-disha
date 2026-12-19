"""NIFTY's paper-trading rules (spec §8): options are bought, a flat fee per lot."""

from __future__ import annotations

from tradedisha.core.engine.trading import TradeRules
from tradedisha.nse.instruments.resolve import INDEX_NAMES
from tradedisha.nse.parameters import NseParams


def index_rules() -> TradeRules[NseParams]:
    """NIFTY options: the `paper` section, a flat fee per lot."""
    return TradeRules(
        owns=INDEX_NAMES.__contains__,
        square_off=lambda p: p.paper.square_off_time,
        lots=lambda p, _c: p.paper.lots,
        cost=lambda p, _entry, _qty, lots: p.paper.cost_per_trade * lots,
        block=lambda _p, _index, entry, qty, cost: entry * qty + cost,  # the premium paid
        last_entry=lambda p, expiry_day: (
            p.signal.last_signal_time_expiry if expiry_day else p.signal.last_signal_time
        ),
    )
