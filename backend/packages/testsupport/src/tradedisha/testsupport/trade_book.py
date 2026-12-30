"""A book of paper trades in tests without a market (needs `tradedisha.trade`, spec §28): signals
made by hand stand in for a market's signal engine, so the trade package's own tests run the
manager as the app builds it, with the bank behind it."""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, time

from tradedisha.core.clock import IST, MarketCalendar, MarketClock
from tradedisha.core.engine.bias_common import BiasComputed
from tradedisha.core.engine.signal_common import (
    Direction,
    ManualContract,
    Signal,
    SignalStore,
    rescale_levels,
    round_levels,
)
from tradedisha.core.engine.trading import Price, TradeRules
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import SubscriptionChange, Tick
from tradedisha.core.store.db import connect
from tradedisha.testsupport.bias import computed
from tradedisha.testsupport.clock import M, ist_ms
from tradedisha.trade.bank import PaperBank
from tradedisha.trade.paper_trade import PaperTrade
from tradedisha.trade.parameters import TradeParams
from tradedisha.trade.trades import PaperTradeManager

TODAY = date(2026, 11, 12)  # a Thursday
INDEX = "NIFTY"  # the stand-in market trades one index's options
EXPIRY = "2026-11-17"
LOT = 75
TICK = 0.05
STRIKE = 25_000.0
CE = "NSE_FO|NIFTY17NOV2625000CE"
PE = "NSE_FO|NIFTY17NOV2625000PE"
SYMBOLS = {CE: "NIFTY17NOV2625000CE", PE: "NIFTY17NOV2625000PE"}
TARGET_PCT, STOP_PCT = 30.0, 15.0  # a signal's target above its price and its stop below


def at(h: int, m: int, s: int = 0, day: date = TODAY) -> int:
    return ist_ms(day, h, m, s)


def bias_at(minute_ts: int, value: float) -> BiasComputed:
    return computed(INDEX, minute_ts, value)


@dataclass(frozen=True)
class BookParams:
    """What the stand-in market's rules read from its parameters."""

    square_off_time: time = time(15, 15)
    before_close: int = 5  # minutes: the latest square-off, before the contract stops trading
    last_entry: time = time(15, 0)  # a trade opened by hand is held to it
    lots: int = 1


def book_rules() -> TradeRules[BookParams]:
    """Options, bought and paid for in full, that trade until 15:45 (15:30 on their last day)."""
    return TradeRules(
        owns=lambda index: index == INDEX,
        square_off=lambda p: p.square_off_time,
        before_close=lambda p: p.before_close,
        closes=lambda expiry, day: time(15, 30) if expiry == day.isoformat() else time(15, 45),
        lots=lambda p, _c: p.lots,
        charges="option",
        tick=TICK,
        last_entry=lambda p, _expiry_day: p.last_entry,
    )


def _contract(direction: Direction, clock: MarketClock) -> ManualContract:
    key = CE if direction == "BUY_CE" else PE
    return ManualContract(
        index=INDEX,
        direction=direction,
        instrument_key=key,
        trading_symbol=SYMBOLS[key],
        strike=STRIKE,
        expiry=EXPIRY,
        lot_size=LOT,
        is_expiry_day=clock.today().isoformat() == EXPIRY,
        product=INDEX,
    )


class HandSignals:
    """What a book needs of a signal engine (`SignalSource`), with no market behind it: each
    signal is made by hand, on the call or the put at one strike, its target 30 % above the
    price and its stop 15 % below."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        clock: MarketClock,
        on_signal: Callable[[Signal], None] | None = None,
    ) -> None:
        self.active: dict[str, Signal] = {}
        self.store = SignalStore(conn)
        self._clock = clock
        self._on_signal = on_signal

    def fire(self, direction: Direction, price: float, bias: float) -> Signal:
        """A signal on `direction`'s option at `price`, now: stored, active and published."""
        now = self._clock.now_ms()
        c = _contract(direction, self._clock)
        target, stop = self.default_levels(c, price)
        s = Signal(
            id=uuid.uuid4().hex[:12],
            index=INDEX,
            minute_ts=now - M,
            ts_fired=now,
            direction=direction,
            instrument_key=c.instrument_key,
            trading_symbol=c.trading_symbol,
            strike=c.strike,
            expiry=c.expiry,
            lot_size=c.lot_size,
            entry_price=price,
            target_price=target,
            stop_price=stop,
            target_basis="pct",
            target_points=None,
            stop_points=None,
            delta_used=None,
            bias=bias,
            strength=round(abs(bias) * 100),
            breakdown_json="{}",
            expires_at=now + 5 * M,
            status="active",
            status_ts=now,
        )
        self.active[INDEX] = s
        self._publish(s)
        return s

    def _publish(self, s: Signal) -> None:
        self.store.upsert(s)
        if self._on_signal:
            self._on_signal(s)

    def mark_traded(self, signal_id: str, now_ms: int) -> Signal | None:
        s = self.active.get(INDEX)
        if s is None or s.id != signal_id:
            return None
        ended = replace(s, status="traded", status_ts=now_ms)
        del self.active[INDEX]
        self._publish(ended)
        return ended

    def levels_at(self, s: Signal, price: float) -> tuple[float, float]:
        return rescale_levels(s, price, None, TICK)

    def manual_contract(
        self, index: str, direction: Direction, strike: float | None, contract: str | None = None
    ) -> ManualContract | None:
        del contract
        if index != INDEX or strike != STRIKE or direction not in ("BUY_CE", "BUY_PE"):
            return None
        return _contract(direction, self._clock)

    def trade_contract(self, s: Signal) -> ManualContract | None:
        return _contract(s.direction, self._clock)

    def default_levels(self, c: ManualContract, price: float) -> tuple[float, float]:
        target, stop = price * (1 + TARGET_PCT / 100), price * (1 - STOP_PCT / 100)
        return round_levels(c.direction, price, target, stop, TICK)


class BookHarness:
    """A manager of paper trades at 10:00 on a trading day, its bank, and the signals, prices
    and clock it reads, all set by the test."""

    ce, pe = CE, PE
    lot_size = LOT

    def __init__(self, *, enforce_hours: bool = True, day: date = TODAY) -> None:
        self.params = BookParams()
        self.trade = TradeParams()  # the hints, the charges and the bank
        self.feed_live = True
        self.now = at(10, 0, day=day)
        self.prices: dict[str, Price] = {}
        self.holds: list[SubscriptionChange] = []  # the contracts held on and let off the feed
        self.conn = connect(":memory:")
        self.enforce_hours = enforce_hours
        self.updates: list[PaperTrade] = []
        self.signal_events: list[Signal] = []
        self.clock = MarketClock(
            market_open=time(9, 15),
            market_close=time(15, 30),
            pre_open_start=time(9, 0),
            calendar=MarketCalendar(frozenset()),
            source=lambda: datetime.fromtimestamp(self.now / 1000, tz=IST),
        )
        self.signals = HandSignals(self.conn, self.clock, self.signal_events.append)
        self.paper = self.new_manager()

    def new_manager(self) -> PaperTradeManager[BookParams]:
        """The manager as the app builds it: with the bank behind it, which pays for each trade
        and is paid at its close. Again, it is the app after a restart at the present time."""
        self.bank = PaperBank(self.conn, lambda: self.trade.bank, self.clock.today)
        return PaperTradeManager(
            clock=self.clock,
            params=lambda: self.params,
            trade_params=lambda: self.trade,
            rules=book_rules(),
            conn=self.conn,
            signals=self.signals,
            price=self.prices.get,
            feed_live=lambda: self.feed_live,
            enforce_hours=self.enforce_hours,
            last_recorded=lambda key, before: self.prices.get(key),
            on_trade=self.updates.append,
            hold=self.holds.append,
            bank=self.bank,
        )

    def tick(self, key: str, ltp: float, ts: int | None = None) -> None:
        """A tick reaches the price cache and the manager, as in the app."""
        ts = self.now if ts is None else ts
        t = Tick(key=key, ts=ts, ltp=ltp)
        self.prices[key] = Price.of(t)
        self.paper.on_tick(StampedTick(t, ts))

    def fire(self, value: float = 0.7, entry: float = 100.0) -> Signal:
        """A signal now, for the call when `value` is above zero, with its option at `entry`."""
        direction: Direction = "BUY_CE" if value > 0 else "BUY_PE"
        self.tick(self.ce if value > 0 else self.pe, entry)
        return self.signals.fire(direction, entry, value)

    def open(self, fill: float = 101.0) -> PaperTrade:
        """A signal at 100 (target 130, stop 85), taken when the price is `fill`: the trade's
        levels are the signal's +30 % / -15 % from the fill, on the 0.05 tick (spec §28.1):
        131.30 / 85.85 at the default 101."""
        signal = self.fire()
        self.tick(signal.instrument_key, fill)
        return self.paper.open(signal.id)
