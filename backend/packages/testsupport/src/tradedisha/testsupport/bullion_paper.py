"""Bullion paper trades in tests (needs `tradedisha.bullion` and `tradedisha.trade`): the
signal harness with a paper-trade manager on bullion's rules."""

from __future__ import annotations

from pathlib import Path

from tradedisha.bullion.engine.trade_rules import bullion_rules
from tradedisha.bullion.market.tracker import BullionTracker
from tradedisha.bullion.market.us_events import UsEvent
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.engine.trading import Price
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.bullion import SILVER_KEY, SignalHarness
from tradedisha.trade.parameters import TradeParams
from tradedisha.trade.trades import PaperTrade, PaperTradeManager


class PaperHarness(SignalHarness):
    def __init__(
        self,
        tmp_path: Path,
        *,
        now: int,
        events: tuple[UsEvent, ...] = (),
        tracker: BullionTracker | None = None,
    ) -> None:
        super().__init__(tmp_path, now=now, events=events, tracker=tracker)
        self.trade = TradeParams()  # the hints
        self.trades: list[PaperTrade] = []
        self.prices: dict[str, Price] = {}
        self.paper = self._manager()

    def _manager(self) -> PaperTradeManager[BullionParams]:
        return PaperTradeManager(
            clock=self.mcx,
            params=lambda: self.params,
            trade_params=lambda: self.trade,
            rules=bullion_rules(self.mcx.close_time, self.engine.trade_block),
            conn=self.conn,
            signals=self.engine,
            price=self.prices.get,
            feed_live=lambda: self.live,
            enforce_hours=True,
            on_trade=self.trades.append,
        )

    def quote(self, key: str, ltp: float, quote: tuple[float, float] | None = None) -> None:
        """The contract's price before a trade: `quote` is its (bid, ask)."""
        bid, ask = quote or (None, None)
        self.prices[key] = Price(ltp, self.now, bid, ask)
        self.price(key, ltp)

    def tick(self, key: str, ltp: float, quote: tuple[float, float] | None = None) -> None:
        bid, ask = quote or (None, None)
        t = Tick(key=key, ts=self.now, ltp=ltp, bid=bid, ask=ask)
        self.prices[key] = Price.of(t)
        self.paper.on_tick(StampedTick(t, self.now))

    def short_silver(self) -> PaperTrade:
        self.quote(SILVER_KEY, 170_000.0)
        self.evaluate("SILVER", -0.7)
        return self.paper.open(self.engine.active["SILVER"].id)
