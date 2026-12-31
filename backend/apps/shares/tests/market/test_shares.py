"""The shares market in a session (spec §27): its list, its ticks' own table, the circuit
limits and earlier minutes from the broker, its gaps, and a replayed day."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx
import pytest

from tradedisha.core.connections.sources import LoginNeededError
from tradedisha.core.feed.provider import SubscriptionChange, Tick
from tradedisha.core.market.candles import CandleStore
from tradedisha.core.market.session import Session
from tradedisha.core.modules import Banner
from tradedisha.core.store.ticks import TickStore
from tradedisha.shares.api.shares import shares_out
from tradedisha.shares.market import part as shares_part
from tradedisha.shares.market.part import NoWatchlistError, ShareListError
from tradedisha.shares.store.watchlists import Watched, WatchlistError, WatchlistStore
from tradedisha.testsupport.app import connected, eventually
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.session import make_session, play_out, record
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
from tradedisha.upstox.instruments.master import master_path


async def test_the_list_is_the_shares_added_by_hand_then_the_fno_stocks(tmp_path: Path) -> None:
    session, _, _ = live_session(tmp_path)
    lists = WatchlistStore(session.conn)
    mine, other = lists.create("My list").id, lists.create("Banks").id
    lists.add(mine, Watched(KCK, "KCK"))
    # its ISIN changed since it was added (a split): found again by its symbol
    lists.add(other, Watched("NSE_EQ|INE467B01000", "TCS"))
    lists.add(other, Watched(KCK, "KCK"))  # on two lists: once on the list
    lists.add(mine, Watched("NSE_EQ|INE000000000", "GONE"))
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
    lists = WatchlistStore(session.conn)
    lists.add(lists.create("My list").id, Watched(KCK, "KCK"))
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
    (mine,) = WatchlistStore(session.conn).all()  # the first watchlist, made for it
    assert (mine.name, [w.symbol for w in mine.shares]) == ("My list", ["TCS"])

    part.remove("TCS")
    assert part.keys == [RELIANCE]
    assert session._sub_changes.get_nowait()[1].remove == [TCS]
    assert [w.shares for w in WatchlistStore(session.conn).all()] == [()]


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
    connected(session)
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
    connected(session)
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


@pytest.mark.parametrize("recorded", [True, False], ids=["shares recorded", "none recorded"])
async def test_a_live_day_without_its_instrument_file_replays_no_shares(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, *, recorded: bool
) -> None:
    """The recorded keys do not say which shares they are, and a made-up one would never move."""
    session = recorded_session(tmp_path, "shares", replay_date=DAY.isoformat())
    master_path(tmp_path, DAY).unlink()
    if not recorded:
        session.conn.execute("DELETE FROM share_ticks")
    with caplog.at_level(logging.WARNING):
        await session.start()  # with nothing to play, a replay has no end to wait for
        await session.stop()
    part = shares_of(session)
    assert part.keys == []
    assert part.reason == "no instrument file was kept for 24/12/2026, so its shares are not known"
    assert part.banner(started=True) == Banner("no_instruments", "error")
    assert [r.getMessage() for r in caplog.records if "instrument file" in r.getMessage()] == [
        "no instrument file for 2026-12-24: shares are not replayed"
    ]


async def test_a_synthetic_day_replays_its_made_up_shares(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    session, _ = make_session(
        tmp_path, at(20), app="shares", feed_provider="replay", synthetic_shares=2
    )
    made_up = "NSE_EQ|HDFCBANK"
    record(session, [Tick(key=made_up, ts=at(10), ltp=1_795.0)], table="share_ticks")
    with caplog.at_level(logging.WARNING):
        await session.start()
        await eventually(session.feed_ended.is_set, "the replay's end")
        await session.stop()
    part = shares_of(session)
    assert part.reason is None
    assert part.tracker is not None
    assert part.tracker.states[made_up].ltp == 1_795.0
    assert part.banner(started=True) != Banner("no_instruments", "error")
    assert not [r for r in caplog.records if "instrument file" in r.getMessage()]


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
        last, first = path.split("/days/1/")[1].split("/")
        rows = [
            [f"{day}T00:00:00+05:30", 2_900.0, high, 2_890.0, close, 7, 0]
            for day, (high, close) in sorted(days.items(), reverse=True)
            if first <= day <= last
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


async def _with_days(
    tmp_path: Path, days: dict[str, tuple[float, float]]
) -> tuple[Session, Callable[[], list[str]]]:
    """A session whose broker has these days of every share, and what it was asked for since
    the last look."""
    session, _, _ = live_session(tmp_path)
    asked: list[str] = []
    session.connections = {"upstox": upstox_rest(_days_broker(asked, days), tmp_path)}
    await shares_of(session).load(DAY)

    def daily() -> list[str]:
        out = [a for a in asked if "/days/1/" in a]
        asked.clear()
        return out

    return session, daily


async def _again(session: Session) -> None:
    """A later start on the same database."""
    part = shares_of(session)
    part.undo()
    await part.load(DAY)


async def test_a_shares_days_are_kept_and_only_those_since_are_asked_for(tmp_path: Path) -> None:
    days = {"2026-12-21": (3_000.0, 2_950.0), "2026-12-22": (3_100.0, 3_050.0)}
    session, daily = await _with_days(tmp_path, days)
    part = shares_of(session)
    assert [c.close for c in await part.days(RELIANCE)] == [2_950.0, 3_050.0]
    assert daily() == [f"{RELIANCE}/days/1/2026-12-23/2025-12-24"]  # the year to yesterday
    year = part.years[RELIANCE]
    assert (year.high, year.prev_high, year.prev_close, year.avg_volume) == (3_100, 3_100, 3_050, 7)
    await part.days(RELIANCE)
    assert daily() == []  # once a session

    days["2026-12-23"] = (3_200.0, 3_150.0)
    await _again(session)
    assert [c.close for c in await part.days(RELIANCE)] == [2_950.0, 3_050.0, 3_150.0]
    assert daily() == [f"{RELIANCE}/days/1/2026-12-23/2026-12-22"]  # from the last day kept

    await _again(session)
    assert len(await part.days(RELIANCE)) == 3
    assert daily() == []  # it has yesterday's: nothing to ask


async def test_a_history_the_broker_restated_is_read_afresh(tmp_path: Path) -> None:
    days = {"2026-12-21": (3_000.0, 2_950.0), "2026-12-22": (3_100.0, 3_050.0)}
    session, daily = await _with_days(tmp_path, days)
    part = shares_of(session)
    await part.days(RELIANCE)
    daily()
    # a bonus of one for one: every earlier price is halved
    days.update({"2026-12-21": (1_500.0, 1_475.0), "2026-12-22": (1_550.0, 1_525.0)})
    days["2026-12-23"] = (1_600.0, 1_575.0)
    await _again(session)
    assert [c.close for c in await part.days(RELIANCE)] == [1_475.0, 1_525.0, 1_575.0]
    assert daily() == [
        f"{RELIANCE}/days/1/2026-12-23/2026-12-22",
        f"{RELIANCE}/days/1/2026-12-23/2025-12-24",
    ]
    assert part.years[RELIANCE].high == 1_600.0


async def test_the_whole_lists_year_is_read_and_the_pages_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shares_part, "DAYS_PAUSE_S", 0.0)
    session, daily = await _with_days(tmp_path, {"2026-12-23": (3_200.0, 3_150.0)})
    part = shares_of(session)
    told: list[int] = []
    part.list_listeners.append(lambda: told.append(len(part.years)))
    assert await part.load_years() == []
    assert set(part.years) == set(part.keys) == {RELIANCE}
    assert told == [1]
    assert len(daily()) == 2  # the share's, and the index's for the portfolio (spec §27.5)
    assert await part.load_years() == []
    assert daily() == []  # nothing is read twice


async def test_a_share_the_broker_did_not_answer_for_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shares_part, "DAYS_PAUSE_S", 0.0)
    session, _, _ = live_session(tmp_path)

    def down(req: httpx.Request) -> httpx.Response:
        if "/days/1/" in unquote(str(req.url)):
            return httpx.Response(500)
        return share_broker([])(req)

    session.connections = {"upstox": upstox_rest(down, tmp_path)}
    part = shares_of(session)
    await part.load(DAY)
    assert await part.load_years() == [part.benchmark, RELIANCE]
    assert part.years == {}


async def test_a_replay_has_no_year(tmp_path: Path) -> None:
    session = recorded_session(tmp_path, "shares")
    part = shares_of(session)
    await part.load(DAY)
    assert await part.days(RELIANCE) == []
    assert part.years == {}


async def test_a_share_is_streamed_while_any_watchlist_has_it(tmp_path: Path) -> None:
    session, _, _ = live_session(tmp_path)
    part = shares_of(session)
    await part.load(DAY)
    told: list[int] = []
    part.list_listeners.append(lambda: told.append(len(part.keys)))
    swing, long_term = part.new_watchlist("Swing").id, part.new_watchlist("  Long   term ").id
    assert [w.name for w in part.watchlists()] == ["Swing", "Long term"]

    part.watch_on(swing, "tcs")
    part.watch_on(long_term, "TCS")
    part.watch_on(long_term, "RELIANCE")  # an F&O stock can be watched too
    assert part.keys == [TCS, RELIANCE]
    changes = [session._sub_changes.get_nowait()[1]]
    assert (changes[0].add, session._sub_changes.empty()) == ([TCS], True)  # subscribed once

    part.unwatch_on(swing, "TCS")
    assert part.keys == [TCS, RELIANCE]  # the other list still has it
    assert session._sub_changes.empty()
    part.unwatch_on(long_term, "TCS")
    assert part.keys == [RELIANCE]
    assert session._sub_changes.get_nowait()[1].remove == [TCS]
    part.unwatch_on(long_term, "RELIANCE")
    assert part.keys == [RELIANCE]  # it has futures and options: always on the list
    assert len(told) == 8  # every page is told of each change, once


async def test_a_watchlist_deleted_takes_its_shares_off_the_stream(tmp_path: Path) -> None:
    session, _, _ = live_session(tmp_path)
    part = shares_of(session)
    await part.load(DAY)
    swing, other = part.new_watchlist("Swing").id, part.new_watchlist("Other").id
    part.watch_on(swing, "TCS")
    part.watch_on(swing, "KCK")
    part.watch_on(other, "KCK")
    part.delete_watchlist(swing)
    assert part.keys == [KCK, RELIANCE]
    assert [w.name for w in part.watchlists()] == ["Other"]


async def test_watchlists_are_renamed_and_put_in_order(tmp_path: Path) -> None:
    session, _, _ = live_session(tmp_path)
    part = shares_of(session)
    await part.load(DAY)
    a, b, c = (part.new_watchlist(n).id for n in ("A", "B", "C"))
    part.move_watchlist(c, 0)
    part.rename_watchlist(b, "Banks")
    assert [(w.id, w.name) for w in part.watchlists()] == [(c, "C"), (a, "A"), (b, "Banks")]
    with pytest.raises(WatchlistError, match="named a already"):
        part.new_watchlist("a")
    with pytest.raises(WatchlistError, match="needs a name"):
        part.rename_watchlist(a, "   ")
    with pytest.raises(WatchlistError, match="at most 40"):
        part.new_watchlist("x" * 41)
    part.rename_watchlist(a, "a")  # its own name in other letters is no clash
    with pytest.raises(NoWatchlistError):
        part.watch_on(99, "TCS")
    with pytest.raises(ShareListError, match="NOPE is not a share listed on NSE"):
        part.watch_on(a, "NOPE")


async def test_a_share_held_stays_on_the_list_off_its_last_watchlist(tmp_path: Path) -> None:
    session, _, _ = live_session(tmp_path)
    ShareStore(session.conn).put_lot(
        Lot(
            id="held",
            symbol="TCS",
            key=TCS,
            product="DELIVERY",
            order_id="o-held",
            day="2026-12-22",
            settles_on="2026-12-23",
            ts=ist_ms(date(2026, 12, 22), 10),
            qty=10,
            price=2_900.0,
            charges=40.0,
        )
    )
    part = shares_of(session)
    await part.load(DAY)
    mine = part.new_watchlist("Mine").id
    part.watch_on(mine, "TCS")
    part.unwatch_on(mine, "TCS")
    assert part.keys == [TCS, RELIANCE]


# -- the open share's headlines and events (spec §27.9) ----------------------------------


def _news_broker(asked: list[str]) -> Callable[[httpx.Request], httpx.Response]:
    """The broker with no stories and no company events for any share."""
    other = share_broker([])

    def handle(req: httpx.Request) -> httpx.Response:
        path = unquote(str(req.url))
        if "/news" in path or "/corporate-actions" in path:
            asked.append(path)
            return httpx.Response(200, json={"status": "success", "data": []})
        return other(req)

    return handle


async def test_a_shares_headlines_and_events_are_kept_and_not_asked_for_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, _, _ = live_session(tmp_path)
    asked: list[str] = []
    session.connections = {"upstox": upstox_rest(_news_broker(asked), tmp_path)}
    part = shares_of(session)
    await part.load(DAY)
    assert part.universe is not None
    share = part.universe.by_symbol("RELIANCE")
    assert share is not None
    now = [ist_ms(DAY, 10, 0)]
    monkeypatch.setattr(shares_part, "epoch_ms_now", lambda: now[0])

    assert await part.headlines(share) == []
    assert await part.headlines(share) == []
    assert await part.events(share) == []
    assert await part.events(share) == []
    assert len([a for a in asked if "/news" in a]) == 1
    assert len([a for a in asked if "/corporate-actions" in a]) == 1

    now[0] += shares_part.HEADLINES_KEPT_MS  # a quarter of an hour on: the headlines again
    await part.headlines(share)
    await part.events(share)
    assert len([a for a in asked if "/news" in a]) == 2
    assert len([a for a in asked if "/corporate-actions" in a]) == 1  # the day's are kept


async def test_headlines_and_events_need_a_login_and_a_replay_has_none(tmp_path: Path) -> None:
    session, _, _ = live_session(tmp_path)
    part = shares_of(session)
    await part.load(DAY)
    assert part.universe is not None
    share = part.universe.by_symbol("RELIANCE")
    assert share is not None
    session.connections = {}
    with pytest.raises(LoginNeededError):
        await part.headlines(share)
    with pytest.raises(LoginNeededError):
        await part.events(share)

    (tmp_path / "played").mkdir()
    played = shares_of(recorded_session(tmp_path / "played", "shares"))
    assert await played.headlines(share) == []
    assert await played.events(share) == []


# -- for the portfolio's evenings (spec §27.5) --------------------------------------------


async def test_the_book_is_given_closing_prices_and_the_index_from_the_daily_candles(
    tmp_path: Path,
) -> None:
    days = {"2026-12-21": (3_000.0, 2_950.0), "2026-12-22": (3_100.0, 3_050.0)}
    session, daily = await _with_days(tmp_path, days)
    part = shares_of(session)
    assert part.benchmark == "NSE_INDEX|Nifty 50"
    assert part.benchmark_on(date(2026, 12, 22)) is None  # not read yet
    await part.load_years()
    assert any(a.startswith("NSE_INDEX|Nifty 50/") for a in daily())  # the index is read too
    assert part.benchmark_on(date(2026, 12, 22)) == 3_050.0
    assert part.close_on(RELIANCE, date(2026, 12, 21)) == 2_950.0
    assert part.close_on(RELIANCE, date(2026, 12, 20)) is None  # a Sunday: no such day

    await _again(session)  # a later start: the days kept answer before any is read again
    again = shares_of(session)
    assert again.close_on(RELIANCE, date(2026, 12, 22)) == 3_050.0
    assert again.benchmark_on(date(2026, 12, 21)) == 2_950.0


async def test_the_synthetic_feed_makes_an_index_up(tmp_path: Path) -> None:
    session, _ = make_session(tmp_path, at(10), app="shares", synthetic_shares=3)
    part = shares_of(session)
    await part.load(DAY)
    await part.load_years()
    yesterday = part.clock.trading_day_before(DAY)
    close = part.benchmark_on(yesterday)
    assert close is not None
    assert 20_000 < close < 30_000


async def test_a_share_listed_only_because_it_is_held_was_not_put_there(tmp_path: Path) -> None:
    session, _, _ = live_session(tmp_path)
    _hold(session, "KCK", KCK)
    part = shares_of(session)
    await part.load(DAY)

    def said() -> dict[str, tuple[bool, bool]]:
        return {s.symbol: (s.fno, s.added) for s in shares_out(part).shares}

    assert said() == {"KCK": (False, False), "RELIANCE": (True, False)}
    part.add("KCK")
    assert said() == {"KCK": (False, True), "RELIANCE": (True, False)}
