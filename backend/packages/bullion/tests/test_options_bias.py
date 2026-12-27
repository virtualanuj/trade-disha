"""The MCX options votes in the bullion bias, with their evidence info."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from tradedisha.bullion.engine.bias import BullionBiasEngine
from tradedisha.bullion.engine.evidence import option_info
from tradedisha.bullion.indicators.options import bullion_option_indicators
from tradedisha.core.indicators import IndicatorResult
from tradedisha.core.market.candles import MINUTE_MS
from tradedisha.testsupport.bullion import GOLD_KEY, BiasHarness
from tradedisha.testsupport.bullion_options import silver_chain
from tradedisha.testsupport.bullion_params import bullion_params
from tradedisha.testsupport.mcx_options import T0

VOTES = ("option_pcr", "option_walls", "option_skew")


def _bullish(_market: str, _minute_ts: int) -> list[IndicatorResult]:
    return [IndicatorResult(n, "options", 1.0, f"{n} bullish") for n in VOTES]


def _engine(
    h: BiasHarness, options: Callable[[str, int], list[IndicatorResult]]
) -> BullionBiasEngine:
    return BullionBiasEngine(
        tracker=h.tracker,
        params=lambda: h.params,
        conn=h.conn,
        options=options,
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
    p = bullion_params()
    h.engine = _engine(h, lambda _m, _t: bullion_option_indicators([], p.bullion))
    after = h.engine.evaluate("GOLD", last).bias
    assert after.bias == pytest.approx(before)
    assert after.group_weights["options"] == 0.0
    assert [c.result.name for c in after.contributions][-3:] == list(VOTES)


def test_a_vote_switched_off_weighs_nothing(tmp_path: Path) -> None:
    h = BiasHarness(tmp_path, offset=0)
    h.params = bullion_params(
        {**h.params.model_dump(mode="json"), "factors": {"gold": {"option_pcr": "off"}}}
    )
    h.engine = _engine(h, _bullish)
    b = h.engine.evaluate("GOLD", h.seed("GOLD", GOLD_KEY)).bias
    pcr = next(c for c in b.contributions if c.result.name == "option_pcr")
    assert (pcr.weight, pcr.enabled) == (0.0, False)
    walls = next(c for c in b.contributions if c.result.name == "option_walls")
    assert walls.weight > 0


def test_option_rows_name_the_series_and_strikes() -> None:
    c = silver_chain(3)
    info = option_info(c, T0 + 2 * MINUTE_MS, "09:00 to 23:30 IST")
    assert info.source == (
        "SILVER options expiring 28/12/2026, strikes 230,000 to 250,000 around ATM 240,000"
        " · Upstox market feed"
    )
    assert info.hours == "09:00 to 23:30 IST"
    assert (info.data_from, info.data_to) == (T0, T0 + 2 * MINUTE_MS)
    assert info.last_tick_ts == T0 + 2 * MINUTE_MS + 4_000
