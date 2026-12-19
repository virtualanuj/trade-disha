"""NIFTY's paper-trading rules (spec §8): options are bought, a flat fee per lot."""

from __future__ import annotations

from datetime import time

from tradedisha.core.engine.trading import TradeRules
from tradedisha.nse.instruments.resolve import INDEX_NAMES
from tradedisha.nse.parameters import NseParams


def index_rules(
    *, closes: time = time(15, 45), expiry_closes: time = time(15, 30)
) -> TradeRules[NseParams]:
    """NIFTY options: the `paper` section, a flat fee per lot. They trade until `closes`,
    and until `expiry_closes` on the day they expire."""
    return TradeRules(
        owns=INDEX_NAMES.__contains__,
        square_off=lambda p: p.paper.square_off_time,
        closes=lambda expiry, day: expiry_closes if expiry == day.isoformat() else closes,
        lots=lambda p, _c: p.paper.lots,
        cost=lambda p, _entry, _qty, lots: p.paper.cost_per_trade * lots,
        block=lambda _p, _index, entry, qty, cost: entry * qty + cost,  # the premium paid
        last_entry=lambda p, expiry_day: (
            p.signal.last_signal_time_expiry if expiry_day else p.signal.last_signal_time
        ),
    )
