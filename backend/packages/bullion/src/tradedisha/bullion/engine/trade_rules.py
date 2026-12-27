"""Bullion's paper-trading rules (spec §26): MCX futures, bought or sold."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, time, timedelta

from tradedisha.bullion.engine.signals import FUTURE_TICK
from tradedisha.bullion.market.tracker import CONTRACTS
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.clock import MarketClock
from tradedisha.core.engine.trading import TradeRules


def last_carry_day(p: BullionParams, expiry: str, clock: MarketClock) -> date:
    """The trading day before the contract's delivery period, its last `delivery_days` trading
    days: a future still open into it could end in metal, not money."""
    day = date.fromisoformat(expiry) + timedelta(days=1)
    for _ in range(p.bullion.delivery_days + 1):
        day = clock.trading_day_before(day)
    return day


def bullion_rules(
    closes: time,
    entry_block: Callable[[int, BullionParams], str | None] | None = None,
) -> TradeRules[BullionParams]:
    """MCX GOLD / SILVER futures: the `bullion` section. They trade until `closes`, MCX's close.
    `entry_block` refuses an entry during a US data-release pause."""
    return TradeRules(
        owns=CONTRACTS.__contains__,
        square_off=lambda p: p.bullion.square_off_time,
        before_close=lambda p: p.bullion.square_off_before_close,
        closes=lambda _expiry, _day: closes,
        lots=lambda p, c: p.bullion.lots_for(c.product or c.index),
        charges="future",
        tick=FUTURE_TICK,
        margin=lambda p, metal, value: p.bullion.margin_pct(metal) / 100 * value,
        entry_block=entry_block,
        last_entry=lambda p, _expiry_day: p.bullion.last_signal_time,
        last_carry=last_carry_day,
    )
