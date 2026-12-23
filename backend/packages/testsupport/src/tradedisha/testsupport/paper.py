"""NIFTY options paper trades in tests: a harness around the paper-trade manager, the
signal engine it reads, and the bank behind them."""

from __future__ import annotations

from datetime import date, datetime, time

from tradedisha.core.clock import IST, MarketCalendar, MarketClock
from tradedisha.core.engine.aggregator import Bias, Label
from tradedisha.core.engine.bias_common import BiasComputed, OverlayPoint
from tradedisha.core.engine.signal_common import Signal
from tradedisha.core.engine.trading import BookSpec, Price
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import SubscriptionChange, Tick
from tradedisha.core.store.db import connect
from tradedisha.nse.engine.signals import SignalEngine
from tradedisha.nse.engine.trade_rules import index_rules
from tradedisha.nse.instruments.resolve import resolve_index
from tradedisha.nse.instruments.synthetic_master import build_synthetic_master
from tradedisha.nse.market.chain import ChainState
from tradedisha.nse.parameters import NseParams
from tradedisha.testsupport.clock import M, ist_ms
from tradedisha.testsupport.nse_params import nse_params
from tradedisha.trade.bank import PaperBank
from tradedisha.trade.book import TradersBook
from tradedisha.trade.parameters import TradeParams
from tradedisha.trade.trades import PaperTrade, PaperTradeManager

TODAY = date(2026, 11, 12)  # a Thursday, not an expiry day


def at(h: int, m: int, s: int = 0, day: date = TODAY) -> int:
    return ist_ms(day, h, m, s)


def nifty_bias(minute_ts: int, value: float) -> BiasComputed:
    label: Label = "Bullish" if value >= 0.2 else "Bearish" if value <= -0.2 else "Neutral"
    b = Bias(value, label, round(abs(value) * 100), {}, {}, [], False)
    return BiasComputed("NIFTY", minute_ts, b, OverlayPoint(minute_ts, None, None, None, None, 0))


class IndexPaperHarness:
    def __init__(
        self,
        *,
        enforce_hours: bool = True,
        day: date = TODAY,
        holidays: frozenset[date] = frozenset(),
    ) -> None:
        master = build_synthetic_master(TODAY)
        self.r = resolve_index(master, "NIFTY", day, 25_000.0, strike_window=3)
        self.chain = ChainState.from_resolved(self.r)
        self.params = nse_params()
        self.trade = TradeParams()  # the hints and the bank
        self.feed_live = True
        self.now = at(10, 0, day=day)
        self.prices: dict[str, Price] = {}
        self.holds: list[SubscriptionChange] = []  # the contracts held on and let off the feed
        self.expiry_prices: dict[tuple[str, date], float] = {}  # (index, expiry day) -> settled at
        self.carry = True  # a trade may be held overnight: False in a replay
        self.conn = connect(":memory:")
        self.enforce_hours = enforce_hours
        self.updates: list[PaperTrade] = []
        self.signal_events: list[Signal] = []
        self.clock = MarketClock(
            market_open=time(9, 15),
            market_close=time(15, 30),
            pre_open_start=time(9, 0),
            calendar=MarketCalendar(holidays),
            source=lambda: datetime.fromtimestamp(self.now / 1000, tz=IST),
        )
        self.signals = SignalEngine(
            clock=self.clock,
            params=lambda: self.params,
            resolved={"NIFTY": self.r},
            chains={"NIFTY": self.chain},
            conn=self.conn,
            feed_live=lambda: self.feed_live,
            enforce_hours=enforce_hours,
            market_open=time(9, 15),
            market_close=time(15, 30),
            risk_free_rate=0.065,
            on_signal=self.signal_events.append,
        )
        self.paper = self.new_manager()
        atm = next(p for p in self.r.strikes if p.strike == self.r.atm)
        self.ce = atm.ce.instrument_key
        self.pe = atm.pe.instrument_key

    def new_manager(self) -> PaperTradeManager[NseParams]:
        return PaperTradeManager(
            clock=self.clock,
            params=lambda: self.params,
            trade_params=lambda: self.trade,
            rules=index_rules(expiry_price=lambda index, day: self.expiry_prices.get((index, day))),
            conn=self.conn,
            signals=self.signals,
            price=self.prices.get,
            feed_live=lambda: self.feed_live,
            enforce_hours=self.enforce_hours,
            last_recorded=lambda key, before: self.prices.get(key),
            on_trade=self.updates.append,
            hold=self.holds.append,
            carry=self.carry,
        )

    def restart(self) -> None:
        """The app stops and starts again at the present time."""
        self.paper = self.new_manager()

    def tick(
        self,
        key: str,
        ltp: float,
        ts: int | None = None,
        *,
        quote: tuple[float, float] | None = None,
    ) -> None:
        """A tick reaches the chain, the price cache and the paper manager, as in the app;
        `quote` is its (bid, ask)."""
        ts = self.now if ts is None else ts
        bid, ask = quote or (None, None)
        t = Tick(key=key, ts=ts, ltp=ltp, bid=bid, ask=ask)
        self.chain.apply(t)
        self.prices[key] = Price.of(t)
        self.paper.on_tick(StampedTick(t, ts))

    def fire(self, value: float = 0.7, entry: float = 100.0) -> Signal:
        """Bias crosses the threshold at 10:00 with the ATM option at `entry`."""
        self.tick(self.ce if value > 0 else self.pe, entry)
        self.signals.on_bias(nifty_bias(self.now - M, value))
        return self.signals.active["NIFTY"]

    def open(self, fill: float = 101.0) -> PaperTrade:
        """Signal at 100 (target 130, stop 85), trader clicks when the price is `fill`.

        The trade's target and stop are the signal's +30 % / -15 % from the fill (§8.1),
        on NSE's 0.05 tick: 131.30 / 85.85 at the default 101.
        """
        signal = self.fire()
        self.tick(signal.instrument_key, fill)
        return self.paper.open(signal.id)


def with_opening(p: TradeParams, amount: float) -> TradeParams:
    return p.model_copy(update={"bank": p.bank.model_copy(update={"opening_balance": amount})})


class BankHarness(IndexPaperHarness):
    """The index harness with a bank behind its manager."""

    def __init__(
        self, opening: float = 100_000.0, *, holidays: frozenset[date] = frozenset()
    ) -> None:
        self.opening = opening
        super().__init__(holidays=holidays)

    def new_manager(self) -> PaperTradeManager[NseParams]:
        self.trade = with_opening(self.trade, self.opening)
        self.bank = PaperBank(self.conn, lambda: self.trade.bank, self.clock.today)
        mgr = super().new_manager()
        mgr.bank = self.bank
        return mgr

    def set_opening(self, amount: float) -> None:
        self.trade = with_opening(self.trade, amount)

    def close(self, trade: PaperTrade, price: float) -> PaperTrade:
        """Close by hand at `price`, unless the tick itself reached the target or stop."""
        self.tick(trade.instrument_key, price)
        if trade.id in self.paper.open_trades:
            return self.paper.close_manual(trade.id)
        closed = self.paper.store.get(trade.id)
        assert closed is not None
        return closed


class TradersHarness(IndexPaperHarness):
    """The index harness with a book several traders share, each with a bank of their own.
    `shared` False: accounts are off, so taking a signal ends it."""

    def __init__(self, *, shared: bool = True, opening: float = 100_000.0) -> None:
        super().__init__()
        self.shared = shared
        self.trade = with_opening(self.trade, opening)
        self.taken: list[tuple[int, Signal]] = []
        self.book = self.new_book()

    def bank(self, user_id: int) -> PaperBank:
        return PaperBank(self.conn, lambda: self.trade.bank, self.clock.today, user_id=user_id)

    def new_book(self) -> TradersBook[NseParams]:
        spec = BookSpec(
            rules=index_rules(expiry_price=lambda index, day: self.expiry_prices.get((index, day))),
            clock=self.clock,
            params=lambda: self.params,
            signals=self.signals,
            price=self.prices.get,
            feed_live=lambda: self.feed_live,
            enforce_hours=self.enforce_hours,
            last_recorded=lambda key, before: self.prices.get(key),
            hold=self.holds.append,
        )
        return TradersBook(
            spec,
            conn=self.conn,
            trade_params=lambda: self.trade,
            bank=self.bank,
            on_trade=self.updates.append,
            on_taken=(lambda user_id, s: self.taken.append((user_id, s))) if self.shared else None,
        )

    def price(self, key: str, ltp: float) -> None:
        """A tick reaches the chain, the price cache and the book."""
        super().tick(key, ltp)
        self.book.on_tick(StampedTick(Tick(key=key, ts=self.now, ltp=ltp), self.now))
