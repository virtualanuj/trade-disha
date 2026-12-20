"""Bullion's paper-trading rules (spec §26): MCX futures, bought or sold."""

from __future__ import annotations

from collections.abc import Callable
from datetime import time

from tradedisha.bullion.market.tracker import CONTRACTS
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.engine.trading import TradeRules


def bullion_rules(
    closes: time,
    entry_block: Callable[[int, BullionParams], str | None] | None = None,
) -> TradeRules[BullionParams]:
    """MCX GOLD / SILVER futures: the `bullion` section. They trade until `closes`, MCX's close.
    `entry_block` refuses an entry during a US data-release pause (E18)."""
    return TradeRules(
        owns=CONTRACTS.__contains__,
        square_off=lambda p: p.bullion.square_off_time,
        closes=lambda _expiry, _day: closes,
        lots=lambda p, c: p.bullion.lots_for(c.product or c.index),
        charges="future",
        block=lambda p, metal, entry, qty, cost: (
            p.bullion.margin_pct(metal) / 100 * entry * qty + cost
        ),
        entry_block=entry_block,
        last_entry=lambda p, _expiry_day: p.bullion.last_signal_time,
    )
