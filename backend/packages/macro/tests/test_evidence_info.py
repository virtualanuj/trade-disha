"""Each macro row says which contract it reads, its hours and the minutes there were (E48)."""

from __future__ import annotations

from tradedisha.core.indicators import EvidenceInfo
from tradedisha.macro.indicators.votes import index_macro_indicators, macro_move
from tradedisha.macro.market.tracker import CURRENCY_HOURS, build_info, build_view
from tradedisha.macro.parameters import IndexMacro
from tradedisha.testsupport.clock import M
from tradedisha.testsupport.macro import T0, fed_macro_tracker


def test_a_macro_row_carries_its_info_with_a_price_or_without() -> None:
    info = EvidenceInfo("USDINR FUT 29 DEC 26 · Upstox market feed", CURRENCY_HOURS)
    none = macro_move("usd_inr", "USD/INR", None, sign=-1, full_pct=0.2, window=30, info=info)
    assert none.quality == "warming"
    assert none.info == info
    rows = index_macro_indicators({}, IndexMacro(), {"usdinr": info})
    assert next(r for r in rows if r.name == "usd_inr").info == info
    assert next(r for r in rows if r.name == "crude").info is None


def test_macro_info_names_each_contract_and_the_minutes_it_has() -> None:
    tracker = fed_macro_tracker({"usdinr": [88.0, 88.1, 88.2]})
    info = build_info(tracker, upto_minute_ts=T0 + 2 * M, mcx_hours="09:00 to 23:30 IST")
    usd = info["usdinr"]
    assert usd.source.startswith(tracker.contracts["usdinr"].trading_symbol)
    assert usd.hours == CURRENCY_HOURS
    assert (usd.data_from, usd.data_to) == (T0, T0 + 2 * M)
    assert usd.last_tick_ts == tracker.last_tick_ts("usdinr")
    assert "dollar" not in info  # retired (E50)
    crude = info["crude"]  # loaded, never ticked: the source, no span
    assert crude.hours == "09:00 to 23:30 IST"
    assert (crude.data_from, crude.data_to, crude.last_tick_ts) == (None, None, None)
    assert "crude" not in build_view(
        tracker, upto_minute_ts=T0 + 2 * M, now_ms=T0 + 3 * M, max_age_ms=180_000
    )
