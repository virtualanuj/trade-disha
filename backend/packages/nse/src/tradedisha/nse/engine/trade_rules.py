"""NIFTY's paper-trading rules (spec §28): options are bought."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, time

from tradedisha.core.engine.trading import TradeRules
from tradedisha.nse.engine.signals import OPTION_TICK
from tradedisha.nse.instruments.resolve import INDEX_NAMES
from tradedisha.nse.parameters import NseParams


def index_rules(
    *,
    closes: time = time(15, 45),
    expiry_closes: time = time(15, 30),
    expiry_price: Callable[[str, date], float | None] | None = None,
) -> TradeRules[NseParams]:
    """NIFTY options: the `paper` section. They trade until `closes`, and
    until `expiry_closes` on the day they expire, when one still held is settled in cash against
    `expiry_price` (index, day), the index's average."""
    return TradeRules(
        owns=INDEX_NAMES.__contains__,
        square_off=lambda p: p.paper.square_off_time,
        before_close=lambda p: p.paper.square_off_before_close,
        closes=lambda expiry, day: expiry_closes if expiry == day.isoformat() else closes,
        lots=lambda p, _c: p.paper.lots,
        charges="option",
        tick=OPTION_TICK,
        last_entry=lambda p, expiry_day: (
            p.signal.last_signal_time_expiry if expiry_day else p.signal.last_signal_time
        ),
        expiry_price=expiry_price,
    )
