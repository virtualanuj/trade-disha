"""Macro data (spec §16.1): currency and crude contracts, the tracker, the evidence view."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import httpx
import pytest

from tradedisha.core.market.candles import MINUTE_MS, Candle
from tradedisha.macro.market.tracker import (
    MacroTracker,
    build_view,
    load_macro_contracts,
    macro_contracts_from,
)
from tradedisha.testsupport.macro import (
    NSE_RECORDS,
    T0,
    TODAY,
    fed_macro_tracker,
    macro_contracts,
    macro_tick,
)
from tradedisha.testsupport.upstox import upstox_rest
from tradedisha.upstox.instruments.master import parse_currency_futures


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
    rest = upstox_rest(lambda _: httpx.Response(503), tmp_path)
    assert await load_macro_contracts(rest, TODAY) == {}


def test_the_tracker_builds_minute_candles_for_its_keys_only() -> None:
    tracker = fed_macro_tracker({"crude": [70.0, 71.0, 72.0]})
    tracker.on_tick(macro_tick("NSE_INDEX|Nifty 50", 3, 25_000.0))
    assert tracker.keys == {"NCD_FO|1", "MCX_FO|11"}
    assert [c.close for c in tracker.candles.closed("MCX_FO|11")] == [70.0, 71.0]
    assert tracker.last_tick_ts("crude") == T0 + 2 * MINUTE_MS + 30_000
    assert tracker.last_tick_ts("usdinr") is None
    assert tracker.last_price("crude") == (72.0, T0 + 2 * MINUTE_MS + 30_000)
    assert tracker.last_price("usdinr") is None


def test_the_last_price_before_a_tick_is_the_backfills() -> None:
    tracker = MacroTracker(macro_contracts())
    tracker.seed("usdinr", [Candle("NCD_FO|1", T0, 93.0, 93.2, 92.9, 93.1)])
    assert tracker.last_price("usdinr") == (93.1, T0)
    assert tracker.last_price("copper") is None


def test_the_view_has_closes_up_to_the_minute_with_the_forming_one_and_freshness() -> None:
    tracker = fed_macro_tracker({"crude": [70.0, 71.0, 72.0]})
    now = T0 + 3 * MINUTE_MS
    view = build_view(tracker, upto_minute_ts=T0 + 2 * MINUTE_MS, now_ms=now, max_age_ms=180_000)
    assert view["crude"].closes == (70.0, 71.0, 72.0)  # 72 is the minute still forming
    assert view["crude"].fresh
    earlier = build_view(tracker, upto_minute_ts=T0 + MINUTE_MS, now_ms=now, max_age_ms=180_000)
    assert earlier["crude"].closes == (70.0, 71.0)
    stale = build_view(
        tracker, upto_minute_ts=T0 + 2 * MINUTE_MS, now_ms=now + 600_000, max_age_ms=180_000
    )
    assert not stale["crude"].fresh
    assert "usdinr" not in view  # never ticked
