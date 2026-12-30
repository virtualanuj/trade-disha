"""The closing chain of a past expiry (spec §17.5): recorded, or fetched once and stored."""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import date, datetime, time

import pytest

from tradedisha.core.clock import IST, MarketCalendar, MarketClock, ist_to_ms
from tradedisha.core.connections.sources import LoginNeededError
from tradedisha.core.feed.history import HistCandle
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.market.candles import Candle
from tradedisha.core.store.db import connect
from tradedisha.nse.api.chain import chain_out
from tradedisha.nse.market.chain import ChainSnapshotMinute, ChainState, LegState, StrikeRow
from tradedisha.nse.market.past_chain import (
    LIVE_ONLY,
    NO_LOGIN,
    PastChainError,
    PastChainFetchError,
    PastChains,
    closing_leg,
)
from tradedisha.nse.store.chain import ChainMinuteStore

# NIFTY expires on Tuesdays; 24/11/2026 is a holiday
CURRENT, NEXT = date(2027, 1, 5), date(2027, 1, 12)
LAST, OLDER = date(2026, 12, 29), date(2026, 12, 8)
HOLIDAY, MOVED = date(2026, 11, 24), date(2026, 11, 23)
INDEX_KEY = "NSE_INDEX|Nifty 50"


def _ms(day: date, hh: int, mm: int) -> int:
    return ist_to_ms(datetime.combine(day, time(hh, mm), tzinfo=IST))


def _option(expiry: date, strike: float, side: str) -> Instrument:
    return Instrument(
        instrument_key=f"NSE_FO|{strike:.0f}{side}",
        trading_symbol=f"NIFTY {strike:.0f} {side}",
        exchange="NSE",
        segment="NSE_FO",
        name="NIFTY",
        instrument_type="CE" if side == "CE" else "PE",
        expiry=expiry,
        strike=strike,
        lot_size=65,
        tick_size=0.05,
    )


def _options(expiry: date) -> list[Instrument]:
    return [_option(expiry, 24_500 + 50 * i, s) for i in range(41) for s in ("CE", "PE")]


class Broker:
    """The history of an expired expiry: each leg's last minute the day before, and three on
    the day, the last of them after the options stopped trading."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.spans: set[tuple[date, date, date]] = set()
        self.failing: dict[str, Exception] = {}  # by a part of the key
        self.options: list[Instrument] | None = None
        self.gate: asyncio.Event | None = None

    def _ask(self, key: str) -> None:
        self.asked.append(key)
        for part, error in self.failing.items():
            if part in key:
                raise error

    async def day(self, key: str, day: date) -> list[Candle]:
        self._ask(key)
        if self.gate is not None:
            await self.gate.wait()
        closes = [(15, 28, 25_300.0), (15, 29, 25_437.0), (15, 30, 26_000.0)]
        return [Candle(key, _ms(day, h, m), c, c, c, c) for h, m, c in closes]

    async def expired_options(self, underlying_key: str, expiry: date) -> list[Instrument]:
        self._ask("contracts")
        return _options(expiry) if self.options is None else self.options

    async def expired_minutes(
        self, key: str, expiry: date, first: date, last: date
    ) -> list[HistCandle]:
        self._ask(key)
        self.spans.add((expiry, first, last))
        return [
            HistCandle(key, _ms(first, 15, 29), 50, 50, 50, 50, 65, 1_000),
            HistCandle(key, _ms(last, 9, 15), 40, 41, 39, 39, 65, 1_500),
            HistCandle(key, _ms(last, 15, 28), 12, 12, 11, 11, 65, 3_900),
            HistCandle(key, _ms(last, 15, 29), 11, 11, 10, 10, 65, 4_000),
            HistCandle(key, _ms(last, 15, 30), 99, 99, 99, 99, 65, 9_999),
        ]

    async def intraday(self, key: str, *, before_ms: int) -> list[Candle]:
        raise NotImplementedError

    async def days(
        self, key: str, first: date, last: date, *, expired_on: date | None = None
    ) -> list[Candle]:
        raise NotImplementedError

    async def year_range(
        self, key: str, today: date, *, traded_only: bool = False
    ) -> tuple[float, float] | None:
        raise NotImplementedError


class Desk:
    def __init__(self) -> None:
        self.broker = Broker()
        self.conn: sqlite3.Connection = connect(":memory:")
        self.logged_in = True
        self.current: date | None = CURRENT
        self.chains = self.open()

    def open(self, *, live_feed: bool = True) -> PastChains:
        return PastChains(
            conn=self.conn,
            clock=MarketClock(
                market_open=time(9, 15),
                market_close=time(15, 30),
                pre_open_start=time(9, 0),
                calendar=MarketCalendar(frozenset({HOLIDAY})),
                source=lambda: datetime.combine(date(2026, 12, 30), time(11), tzinfo=IST),
            ),
            rest=lambda: self.broker if self.logged_in else None,
            master=lambda: [*_options(CURRENT), *_options(NEXT)],
            current=lambda _index: self.current,
            index_key=lambda _index: INDEX_KEY,
            strike_window=lambda: 2,
            live_feed=live_feed,
        )

    def record(
        self,
        day: date,
        hh: int,
        mm: int,
        ltp: float,
        *,
        oi: int = 1_000,
        oi_open: int = 900,
    ) -> None:
        """A minute of the chain as the app stores it: the puts with twice the calls' OI."""

        def leg(times: int) -> LegState:
            return LegState(
                "k", ltp=ltp, oi=oi * times, oi_open=oi_open * times, iv=0.15, delta=0.5
            )

        rows = {k: StrikeRow(k, leg(1), leg(2)) for k in (25_150.0, 25_200.0, 25_250.0)}
        chain = ChainState("NIFTY", day, 50.0, rows=rows, atm=25_200.0)
        snap = ChainSnapshotMinute(_ms(day, hh, mm), 25_200.0, chain.pcr(), chain.max_pain())
        ChainMinuteStore(self.conn).write(chain, snap)


def test_the_past_expiries_go_back_to_the_first_recorded_day_and_move_for_a_holiday() -> None:
    d = Desk()
    assert d.chains.expiries("NIFTY") == []  # nothing recorded
    d.record(MOVED, 10, 0, 10.0)
    assert d.chains.expiries("NIFTY") == [
        LAST,
        date(2026, 12, 22),
        date(2026, 12, 15),
        OLDER,
        date(2026, 12, 1),
        MOVED,
    ]
    d.current = None  # not started
    assert d.chains.expiries("NIFTY") == []


def test_past_midnight_the_expiry_still_on_the_chain_is_not_a_past_one() -> None:
    d = Desk()
    d.record(date(2026, 12, 16), 10, 0, 10.0)
    d.current = LAST
    assert d.chains.expiries("NIFTY") == [date(2026, 12, 22)]


def test_a_recorded_close_is_read_as_the_page_showed_it() -> None:
    d = Desk()
    # the evening before's session, past midnight: not the day's
    d.record(LAST, 0, 5, 99.0, oi=890, oi_open=500)
    d.record(LAST, 9, 15, 20.0)
    d.record(LAST, 15, 20, 12.0)
    d.record(LAST, 15, 29, 10.0)
    chain = d.chains.read("NIFTY", LAST)
    assert chain is not None
    out = chain_out(chain)
    assert (out.expiry, out.atm, out.step, len(out.rows)) == ("2026-12-29", 25_200, 50, 3)
    assert (out.pcr, out.max_pain, out.total_ce_oi) == (2.0, 25_200, 3_000)
    assert out.updated_ts == _ms(LAST, 15, 30)
    ce = out.rows[0].ce
    assert (ce.ltp, ce.chg_pct, ce.oi, ce.oi_chg_open) == (10.0, -50.0, 1_000, 100)
    assert (ce.iv, ce.delta) == (15.0, 0.5)
    assert out.next_expiry is None


def test_an_opening_oi_from_before_the_open_was_a_session_old_and_is_put_right() -> None:
    """The app read it before the broker had moved on, and kept it (spec §5.3, §17.5)."""
    d = Desk()
    d.record(LAST, 9, 14, 20.0, oi=900, oi_open=100)  # 900: the close before, as nothing traded
    d.record(LAST, 15, 29, 10.0, oi=1_000, oi_open=100)
    chain = d.chains.read("NIFTY", LAST)
    assert chain is not None
    assert {row.ce.oi_chg_open for row in chain.rows.values()} == {100}

    d.record(LAST, 15, 29, 10.0, oi=1_000, oi_open=880)  # read again at the open: the settled one
    chain = d.chains.read("NIFTY", LAST)
    assert chain is not None
    assert {row.ce.oi_chg_open for row in chain.rows.values()} == {120}


def test_an_evening_start_on_the_expiry_day_counts_as_its_close() -> None:
    d = Desk()
    d.record(LAST, 19, 37, 10.0)
    assert d.chains.read("NIFTY", LAST) is not None


async def test_a_recording_that_stopped_early_is_fetched_once_and_stored() -> None:
    d = Desk()
    d.record(OLDER, 13, 15, 10.0)
    assert d.chains.read("NIFTY", OLDER) is None
    await d.chains.fetch("NIFTY", OLDER)
    # the index, the contracts, and five strikes' two sides
    assert len(d.broker.asked) == 12
    assert d.broker.spans == {(OLDER, date(2026, 12, 7), OLDER)}

    d.broker.asked.clear()
    d.chains = d.open()  # a restart
    chain = d.chains.read("NIFTY", OLDER)
    assert chain is not None
    out = chain_out(chain)
    # around the index's last price before the close, 25,437
    assert [r.strike for r in out.rows] == [25_350, 25_400, 25_450, 25_500, 25_550]
    assert (out.atm, out.step, out.pcr) == (25_450, 50, 1.0)
    assert out.updated_ts == _ms(OLDER, 15, 30)
    ce = out.rows[0].ce
    assert (ce.ltp, ce.chg_pct, ce.oi, ce.oi_chg_open) == (10, -75.0, 4_000, 3_000)
    assert (ce.buildup, ce.iv, ce.delta) == ("short_buildup", None, None)
    await d.chains.fetch("NIFTY", OLDER)
    assert d.broker.asked == []


async def test_a_recorded_close_is_never_fetched() -> None:
    d = Desk()
    d.record(LAST, 15, 29, 10.0)
    await d.chains.fetch("NIFTY", LAST)
    assert d.broker.asked == []


async def test_two_pages_at_once_fetch_once() -> None:
    d = Desk()
    d.broker.gate = asyncio.Event()
    both = [asyncio.create_task(d.chains.fetch("NIFTY", OLDER)) for _ in range(2)]
    await asyncio.sleep(0)
    d.broker.gate.set()
    await asyncio.gather(*both)
    assert len(d.broker.asked) == 12


@pytest.mark.parametrize(
    ("failing", "error", "text"),
    [
        ("25400CE", RuntimeError("HTTP 500"), "try again"),  # one leg is enough
        ("contracts", RuntimeError("HTTP 400"), "try again"),
        ("25400CE", LoginNeededError("401"), "log in again"),
    ],
)
async def test_a_fetch_that_fails_in_part_stores_nothing(
    failing: str, error: Exception, text: str
) -> None:
    d = Desk()
    d.broker.failing = {failing: error}
    with pytest.raises(PastChainFetchError, match=text):
        await d.chains.fetch("NIFTY", OLDER)
    assert d.chains.read("NIFTY", OLDER) is None
    d.broker.failing = {}
    await d.chains.fetch("NIFTY", OLDER)
    assert d.chains.read("NIFTY", OLDER) is not None


async def test_an_expiry_the_broker_no_longer_has_says_so() -> None:
    d = Desk()
    d.broker.options = []
    with pytest.raises(PastChainFetchError, match="no history"):
        await d.chains.fetch("NIFTY", OLDER)


async def test_why_it_cannot_be_fetched() -> None:
    d = Desk()
    assert d.chains.blocked() is None
    d.logged_in = False
    assert d.chains.blocked() == NO_LOGIN
    with pytest.raises(PastChainError, match="log in"):
        await d.chains.fetch("NIFTY", OLDER)
    assert d.open(live_feed=False).blocked() == LIVE_ONLY
    assert d.broker.asked == []


def test_an_option_that_did_not_trade_on_its_last_day_keeps_the_day_befores_price() -> None:
    day, close = _ms(OLDER, 0, 0), _ms(OLDER, 15, 30)
    old = HistCandle("k", _ms(date(2026, 12, 7), 14, 0), 5, 5, 5, 5, 65, 700)
    leg = closing_leg("k", [old], day_ms=day, close_ms=close)
    assert (leg.ltp, leg.chg_pct, leg.oi, leg.oi_chg_open) == (5, None, 700, 0)
    empty = closing_leg("k", [], day_ms=day, close_ms=close)
    assert (empty.ltp, empty.oi, empty.buildup) == (None, None, "none")
