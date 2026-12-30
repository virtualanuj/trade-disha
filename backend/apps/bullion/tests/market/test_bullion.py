"""MCX gold and silver in the running app (spec §22): their own ticks, candles, frames, hours
and liveness, apart from NSE's."""

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tradedisha.bullion.market.tracker import BullionTracker
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import MINUTE_MS, Candle
from tradedisha.testsupport.app import app_state, on_loop, publish, read_hello
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.mcx import bullion_contract, hours_session, with_bullion
from tradedisha.testsupport.mcx_files import TODAY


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


def test_no_bullion_status_without_bullion(tmp_path: Path) -> None:
    session, _ = hours_session(tmp_path, ist_ms(TODAY, 11, 0), "bullion")
    bullion_of(session).tracker = None
    assert bullion_of(session).status() is None


def test_health_carries_the_bullion_status(client: TestClient) -> None:
    assert client.get("/api/health").json()["bullion"] is None  # the fixture turns MCX off
    with_bullion(client)
    body = client.get("/api/health").json()["bullion"]
    assert body["status"] in {"live", "stale", "closed", "holiday"}  # depends on the wall clock
    assert set(body) == {"status", "since_ms", "release_errors"}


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
