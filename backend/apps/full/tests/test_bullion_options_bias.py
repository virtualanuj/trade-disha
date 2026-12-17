"""The MCX options votes in the bullion bias, with their evidence info (E53)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.bullion.engine.bias import BullionBiasEngine
from tradedisha.bullion.engine.evidence import option_info
from tradedisha.bullion.indicators.options import bullion_option_indicators
from tradedisha.bullion.market.chain import BullionChains, MetalChain
from tradedisha.bullion.parameters import BullionParams
from tradedisha.core.indicators import IndicatorResult
from tradedisha.core.market.candles import MINUTE_MS
from tradedisha.testsupport.app import app_state, bullion_of
from tradedisha.testsupport.bullion import GOLD_KEY, BiasHarness
from tradedisha.testsupport.mcx_options import OPTIONS, T0, T0_DAY, fut_tick, opt_tick

VOTES = ("option_pcr", "option_walls", "option_skew")


def _bullish(_market: str, _minute_ts: int) -> list[IndicatorResult]:
    return [IndicatorResult(n, "options", 1.0, f"{n} bullish") for n in VOTES]


def _engine(h: BiasHarness, options: object) -> BullionBiasEngine:
    return BullionBiasEngine(
        tracker=h.tracker,
        params=lambda: h.params,
        conn=h.conn,
        options=options,  # type: ignore[arg-type]
    )


def test_the_options_group_carries_its_share_once_the_votes_read(tmp_path: Path) -> None:
    h = BiasHarness(tmp_path, offset=0)
    h.engine = _engine(h, _bullish)
    b = h.engine.evaluate("GOLD", h.seed("GOLD", GOLD_KEY)).bias
    # OI, flow and macro warming: their 0.40 goes to trend and options (0.45 : 0.15)
    assert b.group_weights["options"] == pytest.approx(0.15 / 0.60)
    assert b.group_scores["options"] == 1.0
    weighted = {c.result.name for c in b.contributions if c.weight > 0}
    assert set(VOTES) <= weighted


def test_with_no_option_data_the_bias_is_what_it_was(tmp_path: Path) -> None:
    h = BiasHarness(tmp_path, offset=0)
    last = h.seed("GOLD", GOLD_KEY)
    before = h.engine.evaluate("GOLD", last).bias.bias
    p = BullionParams()
    h.engine = _engine(h, lambda _m, _t: bullion_option_indicators([], p.bullion))
    after = h.engine.evaluate("GOLD", last).bias
    assert after.bias == pytest.approx(before)
    assert after.group_weights["options"] == 0.0
    assert [c.result.name for c in after.contributions][-3:] == list(VOTES)


def test_a_vote_switched_off_weighs_nothing(tmp_path: Path) -> None:
    h = BiasHarness(tmp_path, offset=0)
    h.params = BullionParams.model_validate(
        {**h.params.model_dump(mode="json"), "factors": {"gold": {"option_pcr": "off"}}}
    )
    h.engine = _engine(h, _bullish)
    b = h.engine.evaluate("GOLD", h.seed("GOLD", GOLD_KEY)).bias
    pcr = next(c for c in b.contributions if c.result.name == "option_pcr")
    assert (pcr.weight, pcr.enabled) == (0.0, False)
    walls = next(c for c in b.contributions if c.result.name == "option_walls")
    assert walls.weight > 0


def _silver_chain(minutes: int) -> MetalChain:
    p = BullionParams()
    c = MetalChain("SILVER", OPTIONS, params=lambda: p)
    c.start(T0_DAY, 240_000.0)
    for i in range(minutes):
        t = T0 + i * MINUTE_MS
        c.on_tick(fut_tick(t, 240_000.0))
        c.on_tick(opt_tick(t + 1_000, "CE", 240_000.0, 5_000.0, oi=100 + i, iv=0.22))
        c.on_tick(opt_tick(t + 2_000, "PE", 240_000.0, 4_900.0, oi=120 + i, iv=0.225))
    c.close_through(T0 + minutes * MINUTE_MS)
    return c


def test_option_rows_name_the_series_and_strikes() -> None:
    c = _silver_chain(3)
    info = option_info(c, T0 + 2 * MINUTE_MS, "09:00 to 23:30 IST")
    assert info.source == (
        "SILVER options expiring 28/12/2026, strikes 230,000 to 250,000 around ATM 240,000"
        " · Upstox market feed"
    )
    assert info.hours == "09:00 to 23:30 IST"
    assert (info.data_from, info.data_to) == (T0, T0 + 2 * MINUTE_MS)
    assert info.last_tick_ts == T0 + 2 * MINUTE_MS + 2_000


def test_goldm_and_silverm_read_their_metal_s_options(client: TestClient) -> None:
    td = app_state(client)
    s = td.session
    assert bullion_of(s).option_votes("SILVERM", T0) == []  # no chains loaded
    bullion_of(s).chains = BullionChains({"SILVER": _silver_chain(31)})
    upto = T0 + 30 * MINUTE_MS
    rows = bullion_of(s).option_votes("SILVERM", upto)
    assert [r.name for r in rows] == list(VOTES)
    assert rows[0].quality == "ok"  # 31 minutes recorded: the 30-minute window reads
    assert all(r.info is not None and r.info.source.startswith("SILVER options") for r in rows)
    assert bullion_of(s).option_votes("GOLD", upto) == []  # no GOLD chain
