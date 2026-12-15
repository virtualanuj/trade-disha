"""Macro data (spec §6.8): currency and crude contracts, the tracker, the evidence view."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.support.app import app_state
from tests.support.macro import (
    NSE_RECORDS,
    T0,
    TODAY,
    fed_macro_tracker,
    macro_contracts,
    macro_tick,
    metal_contract,
)
from tradedisha.feed.bus import StampedTick
from tradedisha.feed.provider import Tick
from tradedisha.instruments.upstox_master import parse_currency_futures
from tradedisha.market.bullion import BullionTracker
from tradedisha.market.candles import MINUTE_MS
from tradedisha.market.macro import (
    build_view,
    load_macro_contracts,
    macro_contracts_from,
)

# -- contracts ----------------------------------------------------------------------


def test_currency_futures_are_parsed_from_the_nse_file() -> None:
    got = parse_currency_futures(NSE_RECORDS, ["USDINR"])
    assert sorted(i.instrument_key for i in got) == ["NCD_FO|1", "NCD_FO|2"]
    usd = next(i for i in got if i.instrument_key == "NCD_FO|1")
    assert (usd.name, usd.segment, usd.instrument_type) == ("USDINR", "NCD_FO", "FUT")
    assert usd.expiry == date(2026, 11, 26)
    assert usd.tick_size == pytest.approx(0.0025)  # paise in the file


def test_each_macro_name_gets_its_near_month() -> None:
    keys = {name: c.instrument_key for name, c in macro_contracts().items()}
    assert keys == {
        "usdinr": "NCD_FO|1",  # the other currencies only made the dollar index (E50)
        "crude": "MCX_FO|11",  # the expiring one is in delivery
    }


def test_a_missing_contract_is_left_out() -> None:
    got = macro_contracts_from(parse_currency_futures(NSE_RECORDS, ["USDINR"]), [], TODAY)
    assert set(got) == {"usdinr"}


async def test_no_instrument_files_means_no_macro_and_no_error(tmp_path: Path) -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(503))
    assert await load_macro_contracts(tmp_path, TODAY, transport=transport) == {}


# -- the tracker and the view ---------------------------------------------------------


def test_the_tracker_builds_minute_candles_for_its_keys_only() -> None:
    tracker = fed_macro_tracker({"crude": [70.0, 71.0, 72.0]})
    tracker.on_tick(macro_tick("NSE_INDEX|Nifty 50", 3, 25_000.0))
    assert tracker.keys == {"NCD_FO|1", "MCX_FO|11"}
    assert [c.close for c in tracker.candles.closed("MCX_FO|11")] == [70.0, 71.0]
    assert tracker.last_tick_ts("crude") == T0 + 2 * MINUTE_MS + 30_000
    assert tracker.last_tick_ts("usdinr") is None


def test_the_view_has_closes_up_to_the_minute_with_the_forming_one_and_freshness() -> None:
    tracker = fed_macro_tracker({"crude": [70.0, 71.0, 72.0]})
    now = T0 + 3 * MINUTE_MS
    view = build_view(
        tracker, None, upto_minute_ts=T0 + 2 * MINUTE_MS, now_ms=now, max_age_ms=180_000
    )
    assert view["crude"].closes == (70.0, 71.0, 72.0)  # 72 is the minute still forming
    assert view["crude"].fresh
    earlier = build_view(
        tracker, None, upto_minute_ts=T0 + MINUTE_MS, now_ms=now, max_age_ms=180_000
    )
    assert earlier["crude"].closes == (70.0, 71.0)
    stale = build_view(
        tracker, None, upto_minute_ts=T0 + 2 * MINUTE_MS, now_ms=now + 600_000, max_age_ms=180_000
    )
    assert not stale["crude"].fresh
    assert "usdinr" not in view  # never ticked


def test_gold_and_silver_come_from_the_bullion_tracker() -> None:
    bullion = BullionTracker(
        {"GOLD": metal_contract("GOLD", "MCX_FO|1"), "SILVER": metal_contract("SILVER", "MCX_FO|2")}
    )
    for m, p in enumerate([1000.0, 1004.0]):
        bullion.on_tick(macro_tick("MCX_FO|1", m, p))
    view = build_view(
        None, bullion, upto_minute_ts=T0 + MINUTE_MS, now_ms=T0 + 2 * MINUTE_MS, max_age_ms=180_000
    )
    assert view["gold"].closes == (1000.0, 1004.0)
    assert view["gold"].fresh
    assert "silver" not in view
    assert build_view(None, None, upto_minute_ts=T0, now_ms=T0, max_age_ms=1) == {}


# -- routing in the session -----------------------------------------------------------


@pytest.mark.parametrize("key", ["NCD_FO|7074", "MCX_FO|472789", "US|GLD"])
def test_side_market_ticks_never_reach_index_candles_or_liveness(
    client: TestClient, key: str
) -> None:
    td = app_state(client)
    s = td.session
    assert client.portal is not None
    before = s.last_index_tick_ts
    future = (before or 0) + 10 * MINUTE_MS  # far ahead: would move liveness if it counted
    client.portal.call(s.tick_bus.publish, StampedTick(Tick(key=key, ts=future, ltp=88.0), future))
    assert s.last_index_tick_ts is None or s.last_index_tick_ts < future
    assert s.candles.current(key) is None
    s.bullion_tick_store.flush()
    rows = td.conn.execute("SELECT ltp FROM bullion_ticks WHERE key = ?", (key,)).fetchall()
    assert [r["ltp"] for r in rows] == [88.0]  # recorded with MCX, out of the NSE replay
