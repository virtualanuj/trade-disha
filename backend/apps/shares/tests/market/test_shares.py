"""The shares market in a session (spec §32): its list, its ticks' own table, the circuit
limits and earlier minutes from the broker, its gaps, and a replayed day."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx
import pytest

from tradedisha.core.feed.provider import FeedHealth, SubscriptionChange
from tradedisha.core.market.candles import CandleStore
from tradedisha.core.market.session import Session
from tradedisha.core.store.ticks import TickStore
from tradedisha.shares.market.part import ShareListError
from tradedisha.shares.store.picks import Pick, PickStore
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.session import make_session, play_out
from tradedisha.testsupport.share_market import (
    DAY,
    KCK,
    RELIANCE,
    TCS,
    at,
    live_session,
    publish_share,
    recorded_session,
    share_broker,
)
from tradedisha.testsupport.shares import shares_of
from tradedisha.testsupport.upstox import upstox_rest
from tradedisha.trade.shares.lots import Lot
from tradedisha.trade.shares.store import ShareStore


async def test_the_list_is_the_shares_added_by_hand_then_the_fno_stocks(tmp_path: Path) -> None:
    session, _, _ = live_session(tmp_path)
    PickStore(session.conn).add(Pick(KCK, "KCK"), 1)
    # its ISIN changed since it was picked (a split): found again by its symbol
    PickStore(session.conn).add(Pick("NSE_EQ|INE467B01000", "TCS"), 2)
    PickStore(session.conn).add(Pick("NSE_EQ|INE000000000", "GONE"), 3)
    part = shares_of(session)
    await part.load(DAY)

    assert part.keys == [KCK, TCS, RELIANCE]
    assert part.starting_keys() == [("shares", "exchange_feed", [KCK, TCS, RELIANCE])]
    assert part.reason is None


async def test_alone_a_failed_list_fails_the_start_so_it_is_tried_again(tmp_path: Path) -> None:
    session, _, _ = live_session(tmp_path)
    session.connections = {"upstox": upstox_rest(lambda _: httpx.Response(500), tmp_path)}
    with pytest.raises(httpx.HTTPStatusError):
        await shares_of(session).load(DAY)


async def test_the_circuit_limits_of_the_whole_list_come_in_one_call(tmp_path: Path) -> None:
    session, _, asked = live_session(tmp_path)
    PickStore(session.conn).add(Pick(KCK, "KCK"), 1)
    part = shares_of(session)
    await part.load(DAY)
    await part.fetch_quotes()

    quotes = [a for a in asked if "/market-quote/quotes" in a]
    assert len(quotes) == 1
    assert part.tracker is not None
    state = part.tracker.states[RELIANCE]
    assert (state.lower_circuit, state.upper_circuit) == (2_646.0, 3_234.0)
    assert (state.ltp, state.prev_close) == (2_945.0, 2_940.0)  # until it ticks


async def test_a_share_opened_gets_the_minutes_before_the_start(tmp_path: Path) -> None:
    session, driven, asked = live_session(tmp_path)
    part = shares_of(session)
    await part.load(DAY)
    assert not any("/intraday/" in a for a in asked)  # not for the whole list at once
    publish_share(session, driven, RELIANCE, at(10, 0, 40), 2_990.0)
    publish_share(session, driven, RELIANCE, at(10, 1, 5), 2_991.0)
    await part.fetch_minutes(RELIANCE)
    await part.fetch_minutes(RELIANCE)  # a second page opening it asks for nothing

    assert len([a for a in asked if "/intraday/" in a]) == 1
    minutes = part.minutes(RELIANCE)
    assert (minutes[0].minute_ts, minutes[-1].minute_ts) == (at(9, 15), at(10, 0))
    assert len(minutes) == 46
    assert minutes[-1].close == 2_990.0
    stored = CandleStore(session.conn).read(RELIANCE, at(9, 15), at(10, 0))
    assert len(stored) == 45


async def test_closed_minutes_are_stored_and_read_back_after_a_restart(tmp_path: Path) -> None:
    session, driven, _ = live_session(tmp_path)
    part = shares_of(session)
    await part.load(DAY)
    publish_share(session, driven, RELIANCE, at(10, 0, 40), 2_990.0)
    publish_share(session, driven, RELIANCE, at(10, 1, 5), 2_991.0)
    part.timers(at(10, 1, 6))

    again = shares_of(session.fresh())
    await again.load(DAY)
    assert [(c.minute_ts, c.close) for c in again.minutes(RELIANCE)] == [(at(10, 0), 2_990.0)]


async def test_a_share_is_added_and_taken_off_while_it_runs(tmp_path: Path) -> None:
    session, _, _ = live_session(tmp_path)
    part = shares_of(session)
    await part.load(DAY)

    assert part.add("tcs").trading_symbol == "TCS"
    part.add("TCS")  # twice is once
    assert part.keys == [TCS, RELIANCE]
    assert session._sub_changes.get_nowait() == (
        "shares",
        SubscriptionChange("TCS", [TCS], []),
    )
    assert session._sub_changes.empty()
    assert [p.symbol for p in PickStore(session.conn).all()] == ["TCS"]

    part.remove("TCS")
    assert part.keys == [RELIANCE]
    assert session._sub_changes.get_nowait()[1].remove == [TCS]
    assert PickStore(session.conn).all() == []


async def test_what_the_list_refuses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    session, _, _ = live_session(tmp_path)
    part = shares_of(session)
    with pytest.raises(ShareListError, match="not started"):
        part.add("TCS")
    await part.load(DAY)
    with pytest.raises(ShareListError, match="NOPE is not a share listed on NSE"):
        part.add("NOPE")
    with pytest.raises(ShareListError, match="RELIANCE has futures and options"):
        part.remove("RELIANCE")
    with pytest.raises(ShareListError, match="TCS is not on the list"):
        part.remove("TCS")
    monkeypatch.setattr("tradedisha.shares.market.part.MOST_LISTED", 1)
    with pytest.raises(ShareListError, match="at most 1"):
        part.add("TCS")


async def test_an_outage_is_logged_and_the_open_share_is_repaired(tmp_path: Path) -> None:
    session, driven, asked = live_session(tmp_path)
    part = shares_of(session)
    await part.load(DAY)
    session.health = lambda: FeedHealth("connected", None, 0, 0, "upstox")  # type: ignore[method-assign]
    watch = part.watch(RELIANCE)
    publish_share(session, driven, RELIANCE, at(10, 1), 2_950.0)
    await part.fetch_minutes(RELIANCE)
    watch.take_stale()
    part.track_gaps()
    assert part.live()
    driven.set_ms(at(10, 2))
    part.track_gaps()
    assert part.status() == ("stale", at(10, 1))
    publish_share(session, driven, RELIANCE, at(10, 5), 2_951.0)
    part.track_gaps()

    assert part.live()
    kinds = [r["kind"] for r in session.conn.execute("SELECT kind FROM feed_events ORDER BY ts")]
    assert kinds == ["share_gap_start", "share_gap_end"]
    assert watch.moved.is_set()
    assert watch.take_stale()  # its minutes are to be asked for again
    await part.fetch_minutes(RELIANCE)
    assert len([a for a in asked if "/intraday/" in a]) == 2
    part.unwatch(watch)


async def test_a_silence_no_timer_pass_saw_is_logged_on_the_next_tick(tmp_path: Path) -> None:
    """A fast replay, or a loop that stalled: the tick that ends the silence is the first to
    show it, and the open share's minutes are asked for again all the same."""
    session, driven, _ = live_session(tmp_path)
    part = shares_of(session)
    await part.load(DAY)
    session.health = lambda: FeedHealth("connected", None, 0, 0, "upstox")  # type: ignore[method-assign]
    watch = part.watch(RELIANCE)
    publish_share(session, driven, RELIANCE, at(10, 1), 2_950.0)
    await part.fetch_minutes(RELIANCE)
    watch.take_stale()

    publish_share(session, driven, RELIANCE, at(10, 5), 2_951.0)

    rows = session.conn.execute("SELECT kind, detail, source FROM feed_events ORDER BY ts")
    assert [tuple(r) for r in rows] == [("share_gap", "gap_ms=240000", "shares")]
    assert part.live()
    assert watch.take_stale()
    part.unwatch(watch)


async def test_the_shares_app_replays_its_own_latest_day(tmp_path: Path) -> None:
    session = recorded_session(tmp_path, "shares")
    await play_out(session)
    part = shares_of(session)
    assert session.replay_day == DAY
    (minute,) = part.minutes(RELIANCE)
    assert (minute.open, minute.high, minute.close) == (2_950.0, 3_000.0, 3_000.0)
    assert part.tracker is not None
    assert part.tracker.states[RELIANCE].ltp == 3_000.0
    assert TickStore(session.conn, table="share_ticks").count() == 7  # nothing recorded again


DIVIDEND = {
    "name": "Dividend",
    "expiry_date": "24 Dec 2026",
    "amount": 5.5,
    "ratio": None,
    "event_details": [{"name": "Dividend type", "value": "Interim"}],
}


def _events_broker(
    asked: list[str], answers: dict[str, httpx.Response]
) -> Callable[[httpx.Request], httpx.Response]:
    """The broker, with its answer on the company events of an ISIN; 500 for any other."""
    other = share_broker(asked)

    def handle(req: httpx.Request) -> httpx.Response:
        if "/fundamentals/" not in req.url.path:
            return other(req)
        isin = req.url.path.split("/")[-2]
        asked.append(f"events {isin}")
        return answers.get(isin, httpx.Response(500))

    return handle


def _listed(*rows: dict[str, Any]) -> httpx.Response:
    return httpx.Response(200, json={"status": "success", "data": list(rows)})


def _hold(session: Session, symbol: str, key: str, bought: str = "2026-12-22") -> None:
    ShareStore(session.conn).put_lot(
        Lot(
            id=symbol,
            symbol=symbol,
            key=key,
            product="DELIVERY",
            order_id=f"o-{symbol}",
            day=bought,
            settles_on="2026-12-23",
            ts=ist_ms(date.fromisoformat(bought), 10),
            qty=10,
            price=2_900.0,
            charges=40.0,
        )
    )


async def test_the_events_of_the_shares_held_are_asked_for(tmp_path: Path) -> None:
    session, driven, _ = live_session(tmp_path)
    asked: list[str] = []
    answers = {"INE002A01018": _listed(DIVIDEND)}
    broker = _events_broker(asked, answers)
    session.connections = {"upstox": upstox_rest(broker, tmp_path)}
    _hold(session, "RELIANCE", "NSE_EQ|INE002A01000")  # its ISIN of the day it was bought
    _hold(session, "TCS", TCS)
    part = shares_of(session)
    await part.load(DAY)

    def events() -> list[str]:
        out = [a for a in asked if a.startswith("events ")]
        asked.clear()
        return out

    events()
    await part.ask_events()
    assert events() == ["events INE002A01018", "events INE467B01029"]
    [paid] = ShareStore(session.conn).events(("applied",))
    assert (paid.symbol, paid.label, paid.qty, paid.gross) == ("RELIANCE", "Interim", 10, 55.0)

    # a minute later only the share in doubt (its ISIN changed) and the one not answered
    driven.set_ms(at(10, 1, 30))
    await part.ask_events()
    assert events() == ["events INE002A01018", "events INE467B01029"]
    answers["INE467B01029"] = _listed()
    [doubt] = ShareStore(session.conn).events(("by_hand",))
    assert part.book is not None
    assert part.book.in_doubt() == [doubt.symbol] == ["RELIANCE"]
    driven.set_ms(at(10, 2, 30))
    await part.ask_events()
    driven.set_ms(at(10, 3, 30))
    await part.ask_events()
    assert events() == ["events INE002A01018", "events INE467B01029", "events INE002A01018"]

    # all of them again an hour after the first time, and none once the market is closed
    driven.set_ms(at(11, 0, 31))
    await part.ask_events()
    assert events() == ["events INE002A01018", "events INE467B01029"]
    driven.set_ms(at(16, 0))
    await part.ask_events()
    assert events() == []


async def test_a_share_not_answered_is_logged_once(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    session, _, _ = live_session(tmp_path)
    session.connections = {"upstox": upstox_rest(_events_broker([], {}), tmp_path)}
    _hold(session, "TCS", TCS)
    part = shares_of(session)
    await part.load(DAY)
    for _ in range(3):
        await part.ask_events()
    assert caplog.text.count("company events not read for TCS") == 1


async def test_a_holding_whose_share_took_a_new_symbol_is_followed(tmp_path: Path) -> None:
    session, _, _ = live_session(tmp_path)
    _hold(session, "TCSOLD", TCS)
    part = shares_of(session)
    await part.load(DAY)
    assert part.book is not None
    assert part.book.held() == ["TCS"]
    assert part.keys == [TCS, RELIANCE]


async def test_a_replay_asks_for_no_events(tmp_path: Path) -> None:
    session = recorded_session(tmp_path, "shares")
    await shares_of(session).load(DAY)
    assert shares_of(session).tasks() == []


async def test_the_synthetic_feed_makes_up_dividends(tmp_path: Path) -> None:
    session, _ = make_session(tmp_path, at(10), app="shares", synthetic_shares=3)
    part = shares_of(session)
    await part.load(DAY)
    assert part.universe is not None
    share = part.universe.by_symbol("HDFCBANK")
    assert share is not None
    _hold(session, "HDFCBANK", share.instrument_key)
    part = shares_of(session.fresh())
    await part.load(DAY)
    await part.ask_events()
    [coming] = ShareStore(session.conn).events(("coming",))
    assert (coming.kind, coming.ex_day) == ("DIVIDEND", "2027-01-11")  # the 10th is a Sunday


def _days_broker(
    asked: list[str], days: dict[str, tuple[float, float]]
) -> Callable[[httpx.Request], httpx.Response]:
    """The broker, with daily candles: a day's highest price and its close."""
    other = share_broker(asked)

    def handle(req: httpx.Request) -> httpx.Response:
        path = unquote(str(req.url))
        if "/days/1/" not in path:
            return other(req)
        asked.append(path.split("/v3/historical-candle/")[1])
        rows = [
            [f"{day}T00:00:00+05:30", 2_900.0, high, 2_890.0, close, 7, 0]
            for day, (high, close) in sorted(days.items(), reverse=True)
        ]
        return httpx.Response(200, json={"data": {"candles": rows}})

    return handle


def _short(session: Session) -> None:
    """Ten Reliance sold short on the 22nd, for the auction of the 23rd."""
    ShareStore(session.conn).put_lot(
        Lot(
            id="short",
            symbol="RELIANCE",
            key=RELIANCE,
            product="AUCTION",
            order_id="o-short",
            day="2026-12-22",
            settles_on="2026-12-23",
            ts=ist_ms(date(2026, 12, 22), 10),
            qty=10,
            price=2_900.0,
            charges=40.0,
            margin=6_000.0,
            short=True,
        )
    )


async def test_the_auctions_prices_are_asked_for_until_they_come(tmp_path: Path) -> None:
    session, driven, _ = live_session(tmp_path)
    asked: list[str] = []
    days = {"2026-12-22": (3_100.0, 3_100.0)}  # the auction day's candle is not out yet
    session.connections = {"upstox": upstox_rest(_days_broker(asked, days), tmp_path)}
    _short(session)
    part = shares_of(session)
    await part.load(DAY)

    def daily() -> list[str]:
        out = [a for a in asked if "/days/1/" in a]
        asked.clear()
        return out

    await part.ask_auctions()
    assert daily() == [f"{RELIANCE}/days/1/2026-12-23/2026-12-22"]
    store = ShareStore(session.conn)
    assert store.closed_lots() == []

    days["2026-12-23"] = (3_050.0, 2_500.0)
    driven.set_ms(at(10, 10))
    await part.ask_auctions()
    assert daily() == []  # not every minute
    driven.set_ms(at(10, 16))
    await part.ask_auctions()
    assert len(daily()) == 1
    [done] = store.closed_lots()
    # the highest since the sale; 20 % above the close is 3,000
    assert (done.reason, done.sold_day, done.sold_price) == ("auction", "2026-12-23", 3_100.0)
    driven.set_ms(at(10, 40))
    await part.ask_auctions()
    assert daily() == []


async def test_a_broker_that_does_not_answer_leaves_the_auction_waiting(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    session, _, _ = live_session(tmp_path)
    _short(session)
    part = shares_of(session)
    await part.load(DAY)
    session.connections = {"upstox": upstox_rest(lambda _: httpx.Response(500), tmp_path)}
    await part.ask_auctions()
    assert "auction prices not read for RELIANCE" in caplog.text
    assert len(ShareStore(session.conn).open_lots()) == 1


async def test_the_synthetic_feed_has_the_auctions_prices(tmp_path: Path) -> None:
    session, _ = make_session(tmp_path, at(10), app="shares", synthetic_shares=3)
    _short(session)
    part = shares_of(session)
    await part.load(DAY)
    await part.ask_auctions()
    [done] = ShareStore(session.conn).closed_lots()
    assert done.reason == "auction"
