"""Macro's own gold and silver legs (E77.1, spec §16.1): NIFTY's gold vote reads the same
near future bullion trades, built from the same ticks, without the bullion tracker.

These tests read both packages on purpose: they prove the two trackers agree.
"""

from __future__ import annotations

from datetime import date

from hypothesis import given, settings
from hypothesis import strategies as st

from tradedisha.bullion.market.tracker import CONTRACTS, BullionTracker, contracts_from
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import MINUTE_MS, Candle
from tradedisha.macro.market.tracker import (
    COMMODITIES,
    MacroTracker,
    build_view,
    macro_contracts_from,
    minute_closes,
)
from tradedisha.testsupport.bullion import metal_contract
from tradedisha.testsupport.macro import NSE_RECORDS, T0, TODAY, crude_record, macro_tick
from tradedisha.upstox.instruments.master import parse_commodities, parse_currency_futures

GOLD_KEY = "MCX_FO|1"
MAX_AGE_MS = 180_000

# GOLD's December contract expires today, so both trackers must roll to January's.
METAL_RECORDS = [
    crude_record(date(2026, 12, 17), 11),
    crude_record(TODAY, 20, "GOLD"),
    crude_record(date(2026, 12, 4), 21, "GOLD"),
    crude_record(date(2027, 2, 5), 22, "GOLD"),
    crude_record(date(2026, 12, 4), 23, "GOLDM"),
    crude_record(date(2026, 12, 5), 30, "SILVER"),
    crude_record(date(2027, 3, 5), 31, "SILVER"),
]


def test_macro_takes_the_near_future_bullion_trades() -> None:
    macro = macro_contracts_from(
        parse_currency_futures(NSE_RECORDS, ["USDINR"]),
        parse_commodities(METAL_RECORDS, COMMODITIES.values()),
        TODAY,
    )
    bullion = contracts_from(parse_commodities(METAL_RECORDS, CONTRACTS), TODAY)
    assert macro["gold"].instrument_key == bullion["GOLD"].near.instrument_key == "MCX_FO|21"
    assert macro["silver"].instrument_key == bullion["SILVER"].near.instrument_key
    assert set(macro) == {"usdinr", "crude", "gold", "silver"}


def _gold_only() -> tuple[MacroTracker, BullionTracker]:
    gold = metal_contract("GOLD", GOLD_KEY)
    macro = MacroTracker({"gold": gold.near})
    bullion = BullionTracker({"GOLD": gold})
    return macro, bullion


def test_the_view_reads_gold_and_silver_from_the_macro_tracker() -> None:
    macro = MacroTracker(
        {
            "gold": metal_contract("GOLD", "MCX_FO|1").near,
            "silver": metal_contract("SILVER", "MCX_FO|2").near,
        }
    )
    for m, p in enumerate([1000.0, 1004.0]):
        macro.on_tick(macro_tick("MCX_FO|1", m, p))
    view = build_view(
        macro, upto_minute_ts=T0 + MINUTE_MS, now_ms=T0 + 2 * MINUTE_MS, max_age_ms=MAX_AGE_MS
    )
    assert view["gold"].closes == (1000.0, 1004.0)
    assert view["gold"].fresh
    assert "silver" not in view  # never ticked
    assert build_view(None, upto_minute_ts=T0, now_ms=T0, max_age_ms=1) == {}


def test_a_late_tick_never_moves_gold_freshness_back() -> None:
    """Macro judges freshness by its newest tick; bullion by the last one received. They
    part only when a tick older than the newest arrives last (a choice, stated in E77.1)."""
    macro, _ = _gold_only()
    macro.on_tick(macro_tick(GOLD_KEY, 5, 1000.0))
    macro.on_tick(macro_tick(GOLD_KEY, 0, 999.0))  # late
    view = build_view(
        macro,
        upto_minute_ts=T0 + 5 * MINUTE_MS,
        now_ms=T0 + 5 * MINUTE_MS + 30_000 + MAX_AGE_MS,
        max_age_ms=MAX_AGE_MS,
    )
    assert view["gold"].fresh


# (minutes after the last tick, second in the minute, price, run the housekeeping flush)
_steps = st.lists(
    st.tuples(
        st.integers(0, 3),
        st.integers(0, 59),
        st.floats(900.0, 1100.0, allow_nan=False),
        st.booleans(),
    ),
    min_size=1,
    max_size=40,
)


@settings(max_examples=150, deadline=None)
@given(steps=_steps, seeded=st.integers(0, 5))
def test_macro_gold_matches_what_bullion_would_have_given(
    steps: list[tuple[int, int, float, bool]], seeded: int
) -> None:
    """In-order ticks, with quiet minutes, a backfill seed and the session's half-second
    flush in between: macro's gold closes and freshness equal those read from bullion's
    near contract before E77.1."""
    macro, bullion = _gold_only()
    backfill = [
        Candle(GOLD_KEY, T0 + m * MINUTE_MS, 990.0 + m, 991.0 + m, 989.0 + m, 990.5 + m, 10)
        for m in range(seeded)
    ]
    macro.seed("gold", backfill)
    bullion.seed("GOLD", backfill)
    minute, last_ts = seeded, T0 + seeded * MINUTE_MS
    for gap, sec, price, flush in steps:
        minute += gap
        ts = max(last_ts, T0 + minute * MINUTE_MS + sec * 1000)
        last_ts = ts
        st_ = StampedTick(Tick(key=GOLD_KEY, ts=ts, ltp=price), ts)
        macro.on_tick(st_)
        bullion.on_tick(st_)
        if flush:
            now = ts + 2_500
            macro.candles.flush_stale(now)
            bullion.candles.flush_stale(now)
        for upto in range(T0, T0 + (minute + 1) * MINUTE_MS, MINUTE_MS):
            for now in (ts, ts + MAX_AGE_MS + 1):
                got = build_view(macro, upto_minute_ts=upto, now_ms=now, max_age_ms=MAX_AGE_MS)
                want = minute_closes(bullion.candles, GOLD_KEY, upto)
                last = bullion.ltp("GOLD")
                fresh = last is not None and now - last.ts <= MAX_AGE_MS
                if not want:
                    assert "gold" not in got
                    continue
                assert got["gold"].closes == tuple(c for _, c in want)
                assert got["gold"].fresh == fresh
