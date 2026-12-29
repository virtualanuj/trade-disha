"""The paper share book in tests (needs `tradedisha.trade`): a harness around it with prices,
a clock and a bank the test sets."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import date, datetime, time

from tradedisha.core.clock import IST, MarketCalendar, MarketClock
from tradedisha.core.engine.share_book import ShareBookSpec, ShareQuote, ShareTerms
from tradedisha.core.engine.share_sessions import SessionRules, ShareDay
from tradedisha.core.engine.trading import Price
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Level, Tick
from tradedisha.core.store.db import connect
from tradedisha.testsupport.clock import ist_ms
from tradedisha.trade.bank import PaperBank
from tradedisha.trade.parameters import TradeParams
from tradedisha.trade.shares.book import ShareOrders
from tradedisha.trade.shares.fills import Side
from tradedisha.trade.shares.lots import Product
from tradedisha.trade.shares.orders import Order, OrderRequest

THURSDAY = date(2026, 12, 10)
FRIDAY = date(2026, 12, 11)
MONDAY = date(2026, 12, 14)
TUESDAY = date(2026, 12, 15)

RELIANCE = ShareTerms(
    "NSE_EQ|INE1",
    "RELIANCE",
    "Reliance Industries",
    0.1,
    1,
    False,
    20.0,
    None,
    25.0,
    closing_auction=True,
)
INFY = ShareTerms(
    "NSE_EQ|INE2",
    "INFY",
    "Infosys",
    0.1,
    1,
    False,
    50.0,
    no_mtf="not on the list",
    closing_auction=True,
)
T2T = ShareTerms("NSE_EQ|INE3", "SLOW", "Slow Traders", 0.05, 1, True, None, "delivery only")
SME = ShareTerms("NSE_EQ|INE4", "SMALL", "Small Enterprise", 0.05, 1200, False, None, "not listed")


def book_of(bid: float, ask: float, size: int = 10_000, step: float = 0.1) -> tuple[Level, ...]:
    """Five levels of `size` each side; a price of 0 leaves that side empty."""
    return tuple(
        (
            round(bid - n * step, 2) if bid else 0.0,
            size if bid else 0,
            round(ask + n * step, 2) if ask else 0.0,
            size if ask else 0,
        )
        for n in range(5)
    )


class ShareHarness:
    """`now` is the market time, and a price is what the test last gave."""

    def __init__(
        self,
        *,
        conn: sqlite3.Connection | None = None,
        enforce_hours: bool = True,
        replay: bool = False,
        calendar: MarketCalendar | None = None,
        balance: float = 1_000_000.0,
    ) -> None:
        self.conn = conn or connect(":memory:")
        self.enforce_hours = enforce_hours
        self.replay = replay
        self.now = ist_ms(THURSDAY, 10, 0)
        self.feed_live = True
        self.connected = True
        self.params = TradeParams()
        self.params.bank.opening_balance = balance
        self.terms = {t.symbol: t for t in (RELIANCE, INFY, T2T, SME)}
        self.quotes: dict[str, ShareQuote] = {}
        self.recorded: dict[str, list[Price]] = {}  # oldest first
        self.closes: dict[tuple[str, date], float] = {}  # a share's daily closes, by key
        self.benchmarks: dict[date, float] = {}  # the index's
        self.changes = 0
        self.clock = MarketClock(
            market_open=time(9, 15),
            market_close=time(15, 30),
            pre_open_start=time(9, 0),
            calendar=calendar or MarketCalendar(),
            source=lambda: datetime.fromtimestamp(self.now / 1000, tz=IST),
        )
        self.bank = PaperBank(self.conn, lambda: self.params.bank, self.clock.today)
        self.restart()

    def last_recorded(self, key: str, before_ms: int) -> Price | None:
        until = [p for p in self.recorded.get(key, ()) if p.ts <= before_ms]
        return until[-1] if until else None

    def restart(self) -> None:
        """A new session on the same database."""
        self.book = ShareOrders(
            ShareBookSpec(
                clock=self.clock,
                share=self.terms.get,
                symbol_of=lambda key: next(
                    (t.symbol for t in self.terms.values() if t.key == key), None
                ),
                quote=self.quotes.get,
                feed_live=lambda: self.feed_live,
                enforce_hours=self.enforce_hours,
                last_entry=lambda: time(15, 15),
                square_off=lambda: time(15, 20),
                default_qty=lambda: 1,
                last_recorded=self.last_recorded,
                day=ShareDay(self.clock, SessionRules, enforced=self.enforce_hours),
                connected=lambda: self.connected,
                known=self.quotes.get,
                close=lambda key, day: self.closes.get((key, day)),
                benchmark=self.benchmarks.get,
                benchmark_name="NIFTY 50",
            ),
            conn=self.conn,
            params=lambda: self.params,
            bank=self.bank,
            on_change=self._changed,
            replay=self.replay,
        )

    def _changed(self) -> None:
        self.changes += 1

    def at(self, day: date, h: int, m: int, s: int = 0) -> None:
        self.now = ist_ms(day, h, m, s)
        self.book.tick(self.now)

    def price(
        self,
        bid: float,
        ask: float,
        *,
        ltp: float | None = None,
        size: int = 10_000,
        traded: int = 0,
        terms: ShareTerms = RELIANCE,
    ) -> None:
        """A tick: the best bid and ask with four more levels behind them, and `traded` shares
        since the last. Circuit limits stay at 10 % either side of the first price."""
        was = self.quotes.get(terms.key)
        last = ltp if ltp is not None else (bid or ask)
        close = was.prev_close if was and was.prev_close else last
        self.quotes[terms.key] = ShareQuote(
            ltp=last,
            ts=self.now,
            depth=book_of(bid, ask, size, max(terms.tick, 0.1)),
            volume=(was.volume or 0 if was else 0) + traded,
            prev_close=close,
            lower_circuit=round(close * 0.9, 1),
            upper_circuit=round(close * 1.1, 1),
        )
        self._tick(terms, last, volume=self.quotes[terms.key].volume, atp=last)

    def _tick(
        self,
        terms: ShareTerms,
        ltp: float,
        *,
        volume: int | None = None,
        atp: float | None = None,
        iep: float | None = None,
        ieq: int | None = None,
        ref: float | None = None,
    ) -> None:
        t = Tick(
            key=terms.key,
            ltp=ltp,
            ts=self.now,
            volume=volume or None,
            atp=atp,
            iep=iep,
            ieq=ieq,
            ref_price=ref,
        )
        self.book.on_tick(StampedTick(t, self.now))

    def new_day(self, close: float = 100.0, *, terms: ShareTerms = RELIANCE) -> None:
        """The day's limits are out, reckoned from yesterday's close, and nothing has traded."""
        self.quotes[terms.key] = ShareQuote(
            ltp=close,
            ts=self.now,
            prev_close=close,
            lower_circuit=round(close * 0.9, 1),
            upper_circuit=round(close * 1.1, 1),
        )

    def gathers(
        self,
        iep: float | None,
        ieq: int = 0,
        *,
        ref: float | None = None,
        terms: ShareTerms = RELIANCE,
    ) -> None:
        """A tick while an auction takes orders: the last price stays, `iep` is what it would
        trade at now, and in the morning the volume is only what would trade."""
        was = self.quotes[terms.key]
        self.quotes[terms.key] = replace(was, ts=self.now, iep=iep, ieq=ieq or None, ref_price=ref)
        morning = self.clock.status() == "pre_open"
        volume = ieq if morning else was.volume
        self._tick(terms, was.ltp, volume=volume, iep=iep, ieq=ieq or None, ref=ref)

    def matches(self, price: float, traded: int, *, terms: ShareTerms = RELIANCE) -> None:
        """The tick with which an auction ends: everyone traded at one price."""
        was = self.quotes[terms.key]
        morning = self.clock.status() == "pre_open"
        volume = traded if morning else (was.volume or 0) + traded
        self.quotes[terms.key] = replace(
            was, ltp=price, ts=self.now, volume=volume, iep=None, ieq=None, ref_price=None
        )
        self._tick(terms, price, volume=volume, atp=price)

    def buy(
        self,
        qty: int,
        limit: float | None = None,
        *,
        product: Product = "DELIVERY",
        symbol: str = "RELIANCE",
        target: float | None = None,
        stop: float | None = None,
    ) -> Order:
        return self.order("BUY", qty, limit, product, symbol, target, stop)

    def sell(
        self,
        qty: int,
        limit: float | None = None,
        *,
        product: Product = "DELIVERY",
        symbol: str = "RELIANCE",
    ) -> Order:
        return self.order("SELL", qty, limit, product, symbol)

    def order(
        self,
        side: Side,
        qty: int,
        limit: float | None = None,
        product: Product = "DELIVERY",
        symbol: str = "RELIANCE",
        target: float | None = None,
        stop: float | None = None,
    ) -> Order:
        return self.book.submit(self.request(side, qty, limit, product, symbol, target, stop))

    def request(
        self,
        side: Side,
        qty: int,
        limit: float | None = None,
        product: Product = "DELIVERY",
        symbol: str = "RELIANCE",
        target: float | None = None,
        stop: float | None = None,
    ) -> OrderRequest:
        return OrderRequest(symbol, side, product, qty, limit, target, stop)

    def stored(self, order: Order) -> Order:
        """The order as it stands now."""
        now = self.book.store.order(order.id)
        assert now is not None
        return now

    def stored_sale(self) -> Order:
        """The latest sale."""
        return next(o for o in self.book.store.orders() if o.side == "SELL")

    def check(self) -> None:
        """What must hold at any moment: the statement ends at the bank's figures, and every
        rupee it moved is in a lot."""
        s = self.bank.summary()
        last = self.bank.statement()[-1]
        assert (last.balance, last.blocked, last.arriving) == (s.balance, s.blocked, s.arriving)
        assert round(last.available - s.on_orders, 2) == s.available
        store = self.book.store
        closed, held = store.closed_lots(), store.open_lots()
        if not self.replay:  # a replay's book holds its own day alone
            # the book in memory is the book as stored: nothing adopted that was not written
            assert self.book.lots == held
            assert self.book.orders == {o.id: o for o in store.open_orders()}
        paid = sum(x.cost for x in held if x.product == "DELIVERY")
        paid += sum(x.charges + x.interest for x in held)
        done = store.events(("applied",))
        brought = sum(e.gross - e.tax + e.cost for e in done)
        assert abs(s.realised - sum(x.net for x in closed) - brought) < 0.01
        total = s.opening_balance + s.realised - paid
        # a split price has no end of decimals, so each part sold of one may be a paisa out
        assert abs(s.balance + s.arriving - total) < (0.05 if done else 0.01)
        assert abs(s.blocked - sum(x.margin for x in held)) < 0.01
        assert abs(s.borrowed - sum(x.borrowed for x in held)) < 0.01
        assert all((x.borrowed > 0) == (x.product == "MTF") for x in held)
        for o in store.orders():
            mine = store.lots_of(o.id)
            assert o.filled == sum(f.qty for _, f in store.fills(o.id))
            changed = {e.symbol: e.kind for e in done}
            if changed.get(o.symbol) == "HAND":
                continue  # its lots are what the trader says
            if o.symbol not in changed or o.side == "SELL":
                assert sum(x.qty for x in mine) == o.filled
            part = sum(x.charges if o.opens else x.sale_charges for x in mine)
            assert abs(part - o.charged) < 0.01
            assert abs(o.charged - o.charges().total) < 0.01
