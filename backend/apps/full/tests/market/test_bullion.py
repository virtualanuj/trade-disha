"""MCX gold and silver in the running app (spec §23): their own ticks, candles, frames, hours
and liveness, apart from NSE's."""

import json
from datetime import date
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tradedisha.bullion.market.tracker import BullionTracker
from tradedisha.core.clock import DrivenClock, epoch_ms_now
from tradedisha.core.feed.provider import FeedHealth, Tick
from tradedisha.core.market.candles import MINUTE_MS, Candle
from tradedisha.core.market.session import Session
from tradedisha.testsupport.app import app_state, on_loop, publish, read_hello
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.mcx import bullion_contract, stamped, with_bullion
from tradedisha.testsupport.mcx_files import TODAY
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.session import make_session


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


def test_a_contracts_card_carries_its_price_five_minutes_ago(client: TestClient) -> None:
    """The top bar's fast move reads the contract's own minutes."""
    td, tracker = with_bullion(client)
    now = td.clock.now_ms()
    minute = now - now % MINUTE_MS
    key = "MCX_FO|495213"
    tracker.seed(
        "GOLD",
        [Candle(key, minute - (10 - i) * MINUTE_MS, 1, 1, 1, 136_000.0 + i) for i in range(10)],
    )
    metals = {m["metal"]: m for m in client.get("/api/bullion").json()["metals"]}
    assert metals["GOLD"]["ago_5m"] in (136_004.0, 136_005.0)  # if the clock crossed a minute
    assert metals["SILVER"]["ago_5m"] is None


def test_without_mcx_there_is_no_bullion(client: TestClient) -> None:
    assert client.get("/api/bullion").json() == {"metals": [], "ratio": None, "futures": {}}
    assert client.get("/api/bullion/GOLD/candles").status_code == 404


def test_ws_hello_bullion_and_candle_frames(client: TestClient) -> None:
    with_bullion(client)
    t0 = epoch_ms_now() // MINUTE_MS * MINUTE_MS - MINUTE_MS
    with client.websocket_connect("/ws") as ws:
        hello = read_hello(ws)
        assert [m["metal"] for m in hello["payload"]["bullion"]["metals"]] == ["GOLD", "SILVER"]
        assert [c["metal"] for c in hello["payload"]["bullion_candles"]] == ["GOLD", "SILVER"]

        # the first tick only sets the volume baseline; the second trades 5
        publish(client, Tick(key="MCX_FO|495213", ts=t0, ltp=135000.0, volume=4))
        publish(client, Tick(key="MCX_FO|495213", ts=t0 + 1_000, ltp=135050.0, volume=9))
        publish(client, Tick(key="MCX_FO|495213", ts=t0 + MINUTE_MS, ltp=135100.0, volume=9))
        seen: dict[str, dict[str, Any]] = {}
        for _ in range(600):
            frame = json.loads(ws.receive_text())
            if frame["type"] == "bullion" and frame["payload"]["metals"][0]["ltp"] != 135100.0:
                continue  # throttled: a frame sent between the ticks has an earlier price
            if frame["type"] in ("bullion", "bullion_candle"):
                seen[frame["type"]] = frame
            if len(seen) == 2:
                break
        else:
            raise AssertionError(f"missing frames, saw {sorted(seen)}")

    assert seen["bullion"]["payload"]["metals"][0]["ltp"] == 135100.0
    candle = seen["bullion_candle"]["payload"]
    assert candle["metal"] == "GOLD"
    assert (candle["candle"]["t"], candle["candle"]["c"], candle["candle"]["v"]) == (
        t0,
        135050.0,
        5,
    )
    assert candle["overlay"]["vwap"] == 135050.0


# -- hours and liveness (NSE and MCX trade different hours) -------------------------------


class _Connected:
    """A provider stub: only `health()` matters to the liveness checks."""

    name = "upstox"

    def health(self) -> FeedHealth:
        return FeedHealth("connected", None, 0, 0, self.name)


def _hours_session(tmp_path: Path, start_ms: int) -> tuple[Session, DrivenClock]:
    mcx_file = tmp_path / "mcx.txt"
    mcx_file.write_text("2026-12-25 17:00\n")
    session, driven = make_session(
        tmp_path, start_ms, enforce_signal_hours=True, mcx_holidays_file=mcx_file
    )
    session.health = _Connected().health  # type: ignore[method-assign]
    tracker = BullionTracker(
        {"GOLD": bullion_contract("GOLD"), "SILVER": bullion_contract("SILVER")}
    )
    bullion_of(session).tracker = tracker
    session.tick_bus.subscribe(session._on_tick)  # as `_start` wires them
    session.tick_bus.subscribe(tracker.on_tick)
    return session, driven


def _feed_events(session: Session) -> list[str]:
    return [r["kind"] for r in session._conn.execute("SELECT kind FROM feed_events ORDER BY rowid")]


def test_bullion_ticks_do_not_keep_a_silent_index_feed_live(tmp_path: Path) -> None:
    session, driven = _hours_session(tmp_path, ist_ms(TODAY, 11, 0))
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
    session, driven = _hours_session(tmp_path, ist_ms(TODAY, 20, 0))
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


def test_bullion_status_follows_mcx_hours(tmp_path: Path) -> None:
    session, driven = _hours_session(tmp_path, ist_ms(TODAY, 23, 45))
    assert bullion_of(session).status() == ("closed", None)

    driven.set_ms(ist_ms(date(2026, 12, 25), 11, 0))  # NSE holiday, MCX at 17:00
    assert session.clock.status() == "holiday"
    assert bullion_of(session).status() == ("closed", None)
    driven.set_ms(ist_ms(date(2026, 12, 25), 17, 30))
    assert bullion_of(session).mcx_clock.status() == "live"
    assert bullion_of(session).status() == ("stale", None)  # MCX open, no tick seen yet

    driven.set_ms(ist_ms(date(2026, 11, 14), 12, 0))  # a Saturday
    assert bullion_of(session).status() == ("holiday", None)


def test_no_bullion_status_without_bullion(tmp_path: Path) -> None:
    session, _ = _hours_session(tmp_path, ist_ms(TODAY, 11, 0))
    bullion_of(session).tracker = None
    assert bullion_of(session).status() is None


def test_health_carries_the_bullion_status(client: TestClient) -> None:
    assert client.get("/api/health").json()["bullion"] is None  # the fixture turns MCX off
    with_bullion(client)
    body = client.get("/api/health").json()["bullion"]
    assert body["status"] in {"live", "stale", "closed", "holiday"}  # depends on the wall clock
    assert set(body) == {"status", "since_ms"}


# -- a restart ----------------------------------------------------------------------


def test_the_session_restores_from_the_bullion_ticks_table(client: TestClient) -> None:
    td = app_state(client)
    store = td.session.bullion_tick_store
    t0 = ist_ms(TODAY, 9, 5)
    for tick in [
        Tick(key="MCX_FO|495213", ts=t0, ltp=136000.0, oi=1000),
        Tick(key="NSE_FO|1", ts=t0, ltp=1.0),
    ]:
        store.add(tick)
    on_loop(client, store.flush)
    tracker = BullionTracker(
        {"GOLD": bullion_contract("GOLD"), "SILVER": bullion_contract("SILVER")}
    )
    assert bullion_of(td.session).restore(tracker, TODAY, before_ms=t0 + MINUTE_MS) == 1
    # the parameter sets how old the recording may be
    later = t0 + (bullion_of(td.session).params().bullion.restore_max_gap_minutes + 2) * MINUTE_MS
    fresh = BullionTracker({"GOLD": bullion_contract("GOLD"), "SILVER": bullion_contract("SILVER")})
    assert bullion_of(td.session).restore(fresh, TODAY, before_ms=later) == 0
    assert [b.oi for b in tracker.minute_book("GOLD", t0)] == [1000]
