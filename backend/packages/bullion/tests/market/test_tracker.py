"""Gold and silver's contracts, the figures on their cards, and the tracker that follows their
ticks (spec §23)."""

import gzip
import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import httpx
import pytest

from tradedisha.bullion.engine.signals import FUTURE_TICK
from tradedisha.bullion.indicators.futures import MinuteBook
from tradedisha.bullion.market.tracker import (
    CONTRACTS,
    BullionContract,
    BullionTracker,
    contracts_from,
    enrich,
    family,
    gold_silver_ratio,
    load_contracts,
    metal_snapshot,
)
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.candles import MINUTE_MS, Candle
from tradedisha.testsupport.bullion import GOLDM_KEY, at, bullion_contracts
from tradedisha.testsupport.clock import M, ist_ms
from tradedisha.testsupport.mcx import bullion_contract, quoted_tracker, stamped
from tradedisha.testsupport.mcx_files import REAL_QUOTE, TODAY, mcx_records
from tradedisha.testsupport.upstox import upstox_rest
from tradedisha.upstox.feed.client import parse_full_quote
from tradedisha.upstox.instruments.master import mcx_master_path, parse_commodities


async def test_load_contracts_downloads_once(tmp_path: Path) -> None:
    calls = 0

    def handle(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, content=gzip.compress(json.dumps(mcx_records()).encode()))

    rest = upstox_rest(handle, tmp_path)
    first = await load_contracts(rest, TODAY)
    second = await load_contracts(rest, TODAY)

    assert calls == 1
    assert first == second
    assert first["GOLD"].near.instrument_key == "MCX_FO|495213"
    assert first["GOLD"].next is not None
    assert first["GOLD"].next.instrument_key == "MCX_FO|559933"
    assert mcx_master_path(tmp_path, TODAY).exists()


async def test_every_contract_moves_in_the_tick_levels_are_rounded_to(tmp_path: Path) -> None:
    """The file's own price step, for the minis too (E92)."""
    master = gzip.compress(json.dumps(mcx_records()).encode())
    contracts = await load_contracts(
        upstox_rest(lambda _: httpx.Response(200, content=master), tmp_path), TODAY
    )
    assert {c.near.tick_size for c in contracts.values()} == {FUTURE_TICK}


async def test_load_contracts_never_raises(tmp_path: Path) -> None:
    rest = upstox_rest(lambda _: httpx.Response(503), tmp_path)
    assert await load_contracts(rest, TODAY) == {}


async def test_enrich_fails_soft() -> None:
    contracts = {"GOLD": bullion_contract("GOLD")}
    got = await enrich(upstox_rest(lambda _: httpx.Response(500)), contracts, TODAY)

    assert got["GOLD"].quote is None
    assert got["GOLD"].range_high is None
    assert got["GOLD"].near == contracts["GOLD"].near


def test_gold_silver_ratio_compares_per_kilogram() -> None:
    assert gold_silver_ratio(134914.0, 170115.0) == 79.31
    assert gold_silver_ratio(None, 170115.0) is None


def test_metal_snapshot_figures() -> None:
    c = BullionContract(
        **{
            **bullion_contract("GOLD").__dict__,
            "quote": parse_full_quote(REAL_QUOTE),
            "range_high": 140000.0,
            "range_low": 90000.0,
        }
    )
    near = Tick(
        key=c.near.instrument_key,
        ts=5,
        ltp=135000.0,
        close_prev=136705.0,
        bid=134990.0,
        ask=135010.0,
        tbq=300,
        tsq=150,
        atp=135100.0,
    )
    nxt = Tick(key="MCX_FO|559933", ts=5, ltp=137025.0)
    s = metal_snapshot(c, near, nxt, (135853.0, 136000.0, 134000.0))

    assert (s.change, s.change_pct) == (-1705.0, -1.25)
    assert s.range_pos == 0.5
    assert s.spread == 20.0
    assert s.buy_sell_ratio == 2.0
    assert (s.lower_circuit, s.upper_circuit) == (132604.0, 140806.0)
    assert (s.next_symbol, s.next_ltp) == ("GOLD FUT 05 FEB 27", 137025.0)
    assert (s.calendar_spread, s.calendar_spread_pct) == (2025.0, 1.5)
    assert (s.range_high, s.range_low) == (140000.0, 90000.0)


def test_metal_snapshot_before_any_tick_uses_the_start_quote() -> None:
    c = bullion_contract("GOLD", parse_full_quote(REAL_QUOTE))
    s = metal_snapshot(c, None, None, (0.0, 0.0, 0.0))
    assert (s.ltp, s.prev_close, s.change) == (134914.0, 136705.0, -1791.0)
    assert (s.day_high, s.range_pos, s.spread, s.calendar_spread) == (None, None, None, None)


def test_tracker_follows_day_range_candles_and_next_month() -> None:
    closed: list[tuple[str, Candle]] = []
    t = quoted_tracker(closed)
    t0 = ist_ms(TODAY, 9, 5)

    assert t.keys == {"MCX_FO|495213", "MCX_FO|559933", "MCX_FO|495214", "MCX_FO|564619"}
    t.on_tick(stamped("MCX_FO|495213", t0, 136100.0, volume=10))  # above the quote's high
    t.on_tick(stamped("MCX_FO|559933", t0, 138000.0))
    t.on_tick(stamped("NSE_FO|1", t0, 1.0))  # not bullion: ignored
    t.on_tick(stamped("MCX_FO|495213", t0 + MINUTE_MS, 136050.0, volume=15))  # closes a minute

    gold = t.snapshot().metals[0]
    assert (gold.day_open, gold.day_high, gold.day_low) == (135853.0, 136100.0, 134385.0)
    assert gold.volume == 15
    assert gold.calendar_spread == 1950.0
    assert [(m, c.close) for m, c in closed] == [("GOLD", 136100.0)]
    assert [c.close for c in t.closed_candles("GOLD")] == [136100.0]


def test_tracker_prefers_the_feeds_day_candle() -> None:
    t = quoted_tracker()
    t.on_tick(stamped("MCX_FO|495213", 1, 136100.0, day_open=1.0, day_high=200000.0, day_low=0.5))
    gold = t.snapshot().metals[0]
    assert (gold.day_open, gold.day_high, gold.day_low) == (1.0, 200000.0, 0.5)


def test_tracker_without_ticks_or_quote_has_no_ratio() -> None:
    snap = quoted_tracker().snapshot()
    assert [m.metal for m in snap.metals] == ["GOLD", "SILVER"]
    assert snap.metals[1].ltp is None
    assert snap.ratio is None


def test_tracker_keeps_the_last_reading_of_each_minute_for_the_bias() -> None:
    t = quoted_tracker()
    t0 = ist_ms(TODAY, 9, 5)
    gold, nxt = "MCX_FO|495213", "MCX_FO|559933"
    t.on_tick(stamped(gold, t0, 136000.0, oi=1000, tbq=50, tsq=70, bid_qty5=5, ask_qty5=6))
    t.on_tick(stamped(gold, t0 + 30_000, 136010.0, tbq=55))  # OI and the rest carried over
    t.on_tick(stamped(nxt, t0 + 40_000, 138000.0, oi=9))  # next month: not read
    t.on_tick(stamped(gold, t0 + MINUTE_MS, 136020.0, oi=1010))
    t.on_tick(stamped(gold, t0 + 50_000, 1.0, oi=1))  # late for a minute already moved past

    assert t.minute_book("GOLD", t0 + MINUTE_MS) == [
        MinuteBook(t0, 136010.0, 1000, 55, 70, 5, 6),
        MinuteBook(t0 + MINUTE_MS, 136020.0, 1010, 55, 70, 5, 6),
    ]
    assert [b.minute_ts for b in t.minute_book("GOLD", t0)] == [t0]
    assert t.minute_book("SILVER", t0 + MINUTE_MS) == []


def _with_minis() -> dict[str, BullionContract]:
    master = parse_commodities(mcx_records(), CONTRACTS)
    return contracts_from(master, TODAY)


def test_each_mini_is_a_market_of_its_own_in_tab_order() -> None:
    c = _with_minis()
    assert CONTRACTS == ("GOLD", "SILVER", "GOLDM", "SILVERM")
    assert list(c) == ["GOLD", "GOLDM", "SILVER", "SILVERM"]
    assert (c["GOLDM"].metal, c["GOLDM"].near.instrument_key) == ("GOLDM", "MCX_FO|575011")
    assert c["GOLDM"].next is not None
    assert c["GOLDM"].next.instrument_key == "MCX_FO|575012"
    assert (c["SILVERM"].metal, c["SILVERM"].near.instrument_key) == ("SILVERM", "MCX_FO|483080")
    assert c["SILVERM"].next is None
    assert c["GOLD"].near.instrument_key == "MCX_FO|495213"  # the full contracts unchanged


def test_a_metal_without_a_mini_still_loads() -> None:
    master = parse_commodities(mcx_records(), ["GOLD", "SILVER"])
    c = contracts_from(master, TODAY)
    assert list(c) == ["GOLD", "SILVER"]
    assert c["GOLD"].near.instrument_key == "MCX_FO|495213"


def test_the_mini_has_its_own_figures_and_candles() -> None:
    t = BullionTracker(_with_minis())
    assert {"MCX_FO|575011", "MCX_FO|575012", "MCX_FO|483080"} <= t.keys
    t.on_tick(
        stamped(
            "MCX_FO|575011",
            5,
            134_950.0,
            close_prev=136_700.0,
            bid=134_940.0,
            ask=134_960.0,
            volume=40,
            oi=900,
            tbq=60,
            tsq=30,
            atp=135_000.0,
        )
    )
    t.on_tick(stamped("MCX_FO|575011", 6, 134_900.0))  # widens the day
    t.on_tick(stamped("MCX_FO|575012", 6, 135_400.0))  # the mini's next month
    snap = {s.metal: s for s in t.snapshot().metals}
    m = snap["GOLDM"]
    assert (m.metal, m.trading_symbol, m.expiry, m.point_value) == (
        "GOLDM",
        "GOLDM FUT 04 DEC 26",
        date(2026, 12, 4),
        1,  # the fixture's multiplier
    )
    assert (m.ltp, m.change, m.spread, m.updated_ts) == (134_900.0, -1800.0, 20.0, 6)
    assert (m.day_open, m.day_high, m.day_low) == (134_950.0, 134_950.0, 134_900.0)
    assert (m.volume, m.oi, m.buy_sell_ratio, m.atp) == (40, 900, 2.0, 135_000.0)
    assert (m.next_symbol, m.next_ltp, m.calendar_spread) == (
        "GOLDM FUT 05 JAN 27",
        135_400.0,
        500.0,
    )
    assert snap["GOLD"].ltp is None  # a mini tick is not the full contract's price
    assert [b.oi for b in t.minute_book("GOLDM", 10**15)] == [900]
    assert t.closed_candles("GOLD") == []
    assert t.instrument("GOLDM") == _with_minis()["GOLDM"].near
    assert t.instrument("GOLDM", "GOLDM") == _with_minis()["GOLDM"].near
    assert t.instrument("GOLD", "GOLDM") is None  # a mini is not its metal's contract


def test_the_mini_before_any_tick_uses_its_start_quote() -> None:
    c = _with_minis()
    c = {**c, "GOLDM": replace(c["GOLDM"], quote=parse_full_quote(REAL_QUOTE))}
    m = {s.metal: s for s in BullionTracker(c).snapshot().metals}["GOLDM"]
    assert (m.ltp, m.prev_close, m.change) == (134914.0, 136705.0, -1791.0)
    assert (m.day_high, m.upper_circuit) == (136055.0, 140806.0)


async def test_enrich_gives_the_mini_its_quote_and_year_range() -> None:
    def handle(req: httpx.Request) -> httpx.Response:
        if "market-quote" in req.url.path:
            rows = {
                k: {**REAL_QUOTE, "instrument_token": k}
                for k in req.url.params["instrument_key"].split(",")
            }
            return httpx.Response(200, json={"data": rows})
        return httpx.Response(
            200,
            json={"data": {"candles": [["2026-11-13T00:00:00+05:30", 1, 140000, 90000, 1, 5, 0]]}},
        )

    got = await enrich(upstox_rest(handle), _with_minis(), TODAY)
    mini = got["GOLDM"]
    assert mini.quote is not None
    assert (mini.range_high, mini.range_low) == (140000.0, 90000.0)
    assert got["GOLD"].quote is not None


@pytest.mark.parametrize(
    ("name", "metal"),
    [("GOLD", "GOLD"), ("GOLDM", "GOLD"), ("SILVER", "SILVER"), ("SILVERM", "SILVER")],
)
def test_each_contract_belongs_to_its_metal(name: str, metal: str) -> None:
    assert family(name) == metal
    assert name in CONTRACTS


def test_a_mini_ticks_into_its_own_candles_book_and_card() -> None:
    t = BullionTracker(bullion_contracts())
    t0 = at(20, 1)
    for i, px in enumerate([135_000.0, 135_020.0, 135_010.0]):
        t.on_tick(StampedTick(Tick(key=GOLDM_KEY, ts=t0 + i * M, ltp=px, oi=900 + i), t0))
    assert [c.close for c in t.closed_candles("GOLDM")] == [135_000.0, 135_020.0]
    assert [b.oi for b in t.minute_book("GOLDM", t0 + M)] == [900, 901]
    assert t.closed_candles("GOLD") == []  # the full contract is its own market
    snap = {s.metal: s for s in t.snapshot().metals}
    assert list(snap) == ["GOLD", "GOLDM", "SILVER", "SILVERM"]
    assert (snap["GOLDM"].ltp, snap["GOLDM"].point_value) == (135_010.0, 10)
    assert snap["GOLD"].ltp is None
