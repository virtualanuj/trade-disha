"""Macro data in the running app (spec §16.1): its ticks stay a side market, and NIFTY reads
GIFT Nifty's overnight move (spec §19.5) and the FII and DII figures (§19.6)."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import MINUTE_MS
from tradedisha.core.market.institutions import InstitutionDay
from tradedisha.nse.indicators.gift import GiftSnapshot
from tradedisha.nse.market.gift import GiftNifty
from tradedisha.nse.market.institutions import Institutions
from tradedisha.nse.store.gift import GiftStore
from tradedisha.nse.store.institutions import InstitutionStore
from tradedisha.testsupport.app import app_state, on_loop, publish
from tradedisha.testsupport.nse import nse_of

MONDAY = date(2026, 11, 16)


@pytest.mark.parametrize("key", ["NCD_FO|7074", "MCX_FO|472789", "US|GLD"])
def test_side_market_ticks_never_reach_index_candles_or_liveness(
    client: TestClient, key: str
) -> None:
    td = app_state(client)
    s = td.session
    before = nse_of(s).last_index_tick_ts
    future = (before or 0) + 10 * MINUTE_MS  # far ahead: would move liveness if it counted
    publish(client, Tick(key=key, ts=future, ltp=88.0), future)
    last = nse_of(s).last_index_tick_ts
    assert last is None or last < future
    assert nse_of(s).candles.current(key) is None
    on_loop(client, s.bullion_tick_store.flush)
    rows = td.conn.execute("SELECT ltp FROM bullion_ticks WHERE key = ?", (key,)).fetchall()
    assert [r["ltp"] for r in rows] == [88.0]  # recorded with MCX, out of the NSE replay


def test_nifty_gets_the_gift_vote_and_another_index_does_not(client: TestClient) -> None:
    td = app_state(client)
    s = td.session
    open_ms, _ = s.clock.session_bounds(MONDAY)
    minute = open_ms + 4 * MINUTE_MS  # the 09:19 candle: 5 minutes since the open
    assert nse_of(s).macro_votes("NIFTY", minute) == []  # synthetic: no GIFT service, no macro

    store = GiftStore(td.conn)
    nse_of(s).gift = GiftNifty(store, s.clock)
    nifty = nse_of(s).macro_votes("NIFTY", minute)
    assert [(r.name, r.quality) for r in nifty] == [("gift_nifty", "warming")]  # no row yet

    on_loop(client, store.put, GiftSnapshot(MONDAY, 1, 25000.0, 2, 25125.0), 0)
    (r,) = nse_of(s).macro_votes("NIFTY", minute)
    assert (r.name, r.quality) == ("gift_nifty", "ok")
    assert r.score == pytest.approx(1.0 * (1 - 5 / 30))  # +0.50 % at full 0.50
    assert nse_of(s).macro_votes("FINNIFTY", minute) == []


def test_nifty_gets_the_institution_votes_and_another_index_does_not(client: TestClient) -> None:
    td = app_state(client)
    s = td.session
    open_ms, _ = s.clock.session_bounds(MONDAY)
    store = InstitutionStore(td.conn)
    nse_of(s).institutions = Institutions(store, s.clock)
    votes = nse_of(s).macro_votes("NIFTY", open_ms)
    assert [(r.name, r.quality) for r in votes] == [
        ("fii_activity", "warming"),
        ("dii_activity", "warming"),
    ]

    friday = date(2026, 11, 13)
    row = InstitutionDay(friday, "FII", "index_futures", 13_500, 10_000, 40_000, 60_000)
    on_loop(client, store.put, [row], 0)
    fii, dii = nse_of(s).macro_votes("NIFTY", open_ms)
    assert (fii.quality, dii.quality) == ("ok", "warming")
    assert fii.score == pytest.approx(0.5)  # 3.5 % of held, at full 7
    assert fii.info is not None
    assert fii.info.data_from == s.clock.session_bounds(friday)[0]
    assert nse_of(s).macro_votes("FINNIFTY", open_ms) == []
