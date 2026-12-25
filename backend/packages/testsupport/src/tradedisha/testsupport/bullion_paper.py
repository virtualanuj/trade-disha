"""Bullion paper trades in tests (needs `tradedisha.bullion` and `tradedisha.trade`): the
signal harness with a paper-trade manager on bullion's rules."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, time
from pathlib import Path

from tradedisha.bullion.engine.trade_rules import bullion_rules
from tradedisha.bullion.market.tracker import BullionTracker
from tradedisha.bullion.market.us_events import UsEvent
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.engine.trading import Price
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.bullion import SILVER_KEY, SignalHarness, at
from tradedisha.trade.bank import PaperBank
from tradedisha.trade.paper_trade import PaperTrade
from tradedisha.trade.parameters import TradeParams
from tradedisha.trade.trades import PaperTradeManager


class PaperHarness(SignalHarness):
    def __init__(
        self,
        tmp_path: Path,
        *,
        now: int,
        events: tuple[UsEvent, ...] = (),
        tracker: BullionTracker | None = None,
        holidays: frozenset[date] = frozenset(),
        closes: Mapping[date, time] | None = None,
        opening: float | None = None,
        enforce_hours: bool = True,
    ) -> None:
        """`opening` puts a paper bank with that balance behind the trades."""
        super().__init__(
            tmp_path, now=now, events=events, tracker=tracker, holidays=holidays, closes=closes
        )
        self.trade = TradeParams()  # the hints, the settlement and the bank
        self.trades: list[PaperTrade] = []
        self.prices: dict[str, Price] = {}
        self.recorded: dict[str, list[Price]] = {}  # every tick, as the tick store keeps them
        self.bank: PaperBank | None = None
        self.enforce_hours = enforce_hours
        if opening is not None:
            self.set_opening(opening)
            self.bank = PaperBank(self.conn, lambda: self.trade.bank, self.mcx.today)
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
            enforce_hours=self.enforce_hours,
            last_recorded=self._last_recorded,
            on_trade=self.trades.append,
            bank=self.bank,
        )

    def _last_recorded(self, key: str, before_ms: int) -> Price | None:
        return next(
            (p for p in reversed(self.recorded.get(key, [])) if p.ts <= before_ms),
            None,
        )

    def set_opening(self, amount: float) -> None:
        bank = self.trade.bank.model_copy(update={"opening_balance": amount})
        self.trade = self.trade.model_copy(update={"bank": bank})

    def restart(self, now: int) -> None:
        """The app was off until `now`: only what was recorded before is known."""
        self.now = now
        self.prices.clear()
        self.paper = self._manager()

    def quote(self, key: str, ltp: float, quote: tuple[float, float] | None = None) -> None:
        """The contract's price before a trade: `quote` is its (bid, ask)."""
        bid, ask = quote or (None, None)
        self.prices[key] = Price(ltp, self.now, bid, ask)
        self.price(key, ltp)

    def tick(self, key: str, ltp: float, quote: tuple[float, float] | None = None) -> None:
        bid, ask = quote or (None, None)
        t = Tick(key=key, ts=self.now, ltp=ltp, bid=bid, ask=ask)
        self.prices[key] = Price.of(t)
        self.recorded.setdefault(key, []).append(Price.of(t))
        self.paper.on_tick(StampedTick(t, self.now))

    def short_silver(self) -> PaperTrade:
        self.quote(SILVER_KEY, 170_000.0)
        self.evaluate("SILVER", -0.7)
        return self.paper.open(self.engine.active["SILVER"].id)


def banked(
    tmp_path: Path, opening: float = 2_500_000.0, now: int | None = None
) -> tuple[PaperHarness, PaperBank]:
    """The harness with a paper bank behind it, at 20:01 unless told otherwise."""
    h = PaperHarness(tmp_path, now=at(20, 1, 20) if now is None else now, opening=opening)
    assert h.bank is not None
    return h, h.bank
