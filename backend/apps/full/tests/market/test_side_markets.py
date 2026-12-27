"""What the other markets' ticks must never touch: NIFTY's candles, its liveness and the `ticks`
table. Each has a table of its own (spec §23, §24, §32)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from tradedisha.bullion.market.world import WorldTracker
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.connections.sources import FuturesContract
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.session import Session
from tradedisha.core.store.ticks import TickStore
from tradedisha.testsupport import gold_options, share_market
from tradedisha.testsupport.app import app_state, publish
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.mcx import hours_session, stamped, with_bullion
from tradedisha.testsupport.mcx_files import TODAY
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.session import make_session
from tradedisha.testsupport.shares import shares_of


def test_bullion_ticks_are_tracked_and_stay_out_of_the_index_ticks(client: TestClient) -> None:
    td, _ = with_bullion(client)
    now = epoch_ms_now()
    publish(client, Tick(key="MCX_FO|495213", ts=now, ltp=134914.0, close_prev=136705.0))
    publish(client, Tick(key="MCX_FO|495214", ts=now, ltp=170115.0))
    assert client.portal is not None
    client.portal.call(td.session.tick_store.flush)

    assert (
        td.session.tick_store.read_day(td.clock.today(), sorted(bullion_of(td.session).keys)) == []
    )
    body = client.get("/api/bullion").json()
    assert body["ratio"] == 79.31
    gold = body["metals"][0]
    assert (gold["metal"], gold["ltp"], gold["change"]) == ("GOLD", 134914.0, -1791.0)
    assert gold["expiry"] == "2026-12-04"
    assert client.get("/api/bullion/gold/candles").json()["candles"] == []
    assert client.get("/api/bullion/copper/candles").status_code == 404


# -- MCX's hours and liveness are its own ------------------------------------------------------


def test_bullion_status_follows_mcx_hours(tmp_path: Path) -> None:
    session, driven = hours_session(tmp_path, ist_ms(TODAY, 23, 45), "full")
    assert bullion_of(session).status() == ("closed", None)

    driven.set_ms(ist_ms(date(2026, 12, 25), 11, 0))  # NSE holiday, MCX at 17:00
    assert session.clock.status() == "holiday"
    assert bullion_of(session).status() == ("closed", None)
    driven.set_ms(ist_ms(date(2026, 12, 25), 17, 30))
    assert bullion_of(session).mcx_clock.status() == "live"
    assert bullion_of(session).status() == ("stale", None)  # MCX open, no tick seen yet

    driven.set_ms(ist_ms(date(2026, 11, 14), 12, 0))  # a Saturday
    assert bullion_of(session).status() == ("holiday", None)


def _feed_events(session: Session) -> list[str]:
    return [r["kind"] for r in session._conn.execute("SELECT kind FROM feed_events ORDER BY rowid")]


def test_bullion_ticks_do_not_keep_a_silent_index_feed_live(tmp_path: Path) -> None:
    session, driven = hours_session(tmp_path, ist_ms(TODAY, 11, 0), "full")
    nse_ts = ist_ms(TODAY, 11, 0)
    session.tick_bus.publish(stamped("NSE_INDEX|Nifty 50", nse_ts, 25_000.0))
    assert session.feed_live()
    session.track_gaps()

    for sec in range(1, 11):  # gold keeps ticking, the index does not
        driven.set_ms(nse_ts + sec * 1000)
        session.tick_bus.publish(stamped("MCX_FO|495213", nse_ts + sec * 1000, 134_900.0))
    session.track_gaps()

    assert not session.feed_live()
    assert nse_of(session).gap_since == nse_ts
    assert bullion_of(session).status() == ("live", None)


def test_an_mcx_outage_after_the_nse_close_is_noticed_and_logged(tmp_path: Path) -> None:
    session, driven = hours_session(tmp_path, ist_ms(TODAY, 20, 0), "full")
    t0 = ist_ms(TODAY, 20, 0)
    session.tick_bus.publish(stamped("MCX_FO|495213", t0, 134_900.0))
    session.track_gaps()
    assert bullion_of(session).status() == ("live", None)

    driven.set_ms(t0 + 30_000)  # thirty seconds without a bullion tick
    session.track_gaps()
    assert bullion_of(session).status() == ("stale", t0)

    driven.set_ms(t0 + 40_000)
    session.tick_bus.publish(stamped("MCX_FO|495214", t0 + 40_000, 170_100.0))
    session.track_gaps()
    assert bullion_of(session).status() == ("live", None)

    assert _feed_events(session) == ["bullion_gap_start", "bullion_gap_end"]
    sources = {r["source"] for r in session._conn.execute("SELECT source FROM feed_events")}
    assert sources == {"bullion"}
    assert nse_of(session).gap_since is None  # the index session is closed: not an index outage


# -- each kind of tick, recorded and out of the index pipeline ----------------------------------


async def test_option_ticks_are_recorded_and_never_reach_the_index_pipeline(
    tmp_path: Path,
) -> None:
    day, seven = gold_options.DAY, gold_options.at(19, 0)
    gold_options.write_options_file(tmp_path)
    s, _ = make_session(tmp_path, seven, feed_provider="synthetic")
    tracker = gold_options.file_tracker(tmp_path)
    bullion_of(s).attach(tracker)
    chains = await bullion_of(s).load_options(day, tracker, price={"GOLD": 136_100.0})
    assert chains is not None
    bullion_of(s).attach_options(chains)
    tick = Tick(key=gold_options.option_key("CE", 136_000.0), ts=seven + 5_000, ltp=900.0, oi=50)
    assert s.is_side_market(tick.key)
    s.tick_bus.publish(StampedTick(tick, seven + 5_000))
    s.bullion_tick_store.flush()
    assert TickStore(s._conn, table="bullion_ticks").count() == 1
    assert TickStore(s._conn).count() == 0
    assert nse_of(s).candles.closed(tick.key) == []
    assert tracker.ltp("GOLD") is None  # the futures' tracker ignores it
    gold_chain = chains.for_market("GOLD")
    assert gold_chain is not None
    assert gold_chain.latest(tick.key) is not None


def test_spot_ticks_are_a_side_market_recorded_with_bullion(client: TestClient) -> None:
    s = app_state(client).session
    assert client.portal is not None
    client.portal.call(
        bullion_of(s).attach_world, WorldTracker({"gold": "XAUUSD"}, "cTrader (demo)")
    )
    assert s.is_side_market("CT|XAUUSD")
    now = s.clock.now_ms()
    publish(client, Tick("CT|XAUUSD", now, 2600.0), now)
    client.portal.call(s.bullion_tick_store.flush)
    n = s._conn.execute("SELECT COUNT(*) FROM bullion_ticks WHERE key = 'CT|XAUUSD'").fetchone()
    assert n[0] == 1
    assert nse_of(s).candles.current("CT|XAUUSD") is None  # never the index candles


def test_the_ticks_are_recorded_with_bullion_and_never_reach_the_index(client: TestClient) -> None:
    s = app_state(client).session
    gold = "CB|GOL-27JAN27"
    contracts = {"gold": FuturesContract("GOL-27JAN27", date(2027, 1, 27), 3607.5)}
    assert client.portal is not None
    client.portal.call(bullion_of(s).attach_futures, contracts, "Coinbase")
    assert s.is_side_market(gold)
    now = s.clock.now_ms()
    publish(client, Tick(gold, now, 3604.5), now)
    client.portal.call(s.bullion_tick_store.flush)
    n = s._conn.execute("SELECT COUNT(*) FROM bullion_ticks WHERE key = ?", (gold,)).fetchone()
    assert n[0] == 1
    assert nse_of(s).candles.current(gold) is None
    assert bullion_of(s).latency_market(gold) is None  # the spot figures stay spot's


async def test_a_shares_tick_has_its_own_table_and_never_reaches_nifty(tmp_path: Path) -> None:
    reliance, day = share_market.RELIANCE, share_market.DAY
    session, driven, _ = share_market.live_session(tmp_path, app="nse,shares")
    await shares_of(session).load(day)
    share_market.publish_share(session, driven, reliance, share_market.at(10, 1), 2_950.0)
    session.flush_ticks()

    counts = {
        t: session.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        for t in ("ticks", "bullion_ticks", "share_ticks", "tick_owners")
    }
    assert counts == {"ticks": 0, "bullion_ticks": 0, "share_ticks": 1, "tick_owners": 0}
    (stored,) = TickStore(session.conn, table="share_ticks").read_day(day)
    assert stored.depth is not None
    assert stored.depth[0] == share_market.BOOK[0]
    assert nse_of(session).last_index_tick_ts is None
    assert nse_of(session).candles.current(reliance) is None
    assert session.price(reliance) is not None
