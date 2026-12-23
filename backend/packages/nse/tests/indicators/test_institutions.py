"""The FII and DII votes: the previous trading day's buying and selling (spec §20.5)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.core.engine.aggregator import aggregate
from tradedisha.core.indicators import Group, IndicatorResult
from tradedisha.core.market.institutions import InstitutionDay
from tradedisha.nse.indicators.institutions import (
    InstitutionSnapshot,
    dii_activity,
    fii_activity,
)
from tradedisha.nse.parameters import NiftyMacro

DAY = date(2026, 12, 22)
P = NiftyMacro(fii_full_pct=5.0, dii_full_pct=10.0)


def _futures(bought: float, sold: float, held: int = 100_000) -> InstitutionDay:
    return InstitutionDay(DAY, "FII", "index_futures", bought, sold, held // 4, held - held // 4)


def _cash(investor: str, bought: float, sold: float) -> InstitutionDay:
    return InstitutionDay(DAY, "FII" if investor == "FII" else "DII", "cash", bought, sold)


def _snap(
    fut: InstitutionDay | None = None,
    fii_cash: InstitutionDay | None = None,
    dii_cash: InstitutionDay | None = None,
    usual: float | None = None,
) -> InstitutionSnapshot:
    return InstitutionSnapshot(DAY, fut, fii_cash, dii_cash, usual)


@pytest.mark.parametrize(
    ("bought", "sold", "direction", "score"),
    [
        (12_500, 10_000, "follow", 0.5),  # 2.5 % of 100,000 held, at full 5 %
        (10_000, 12_500, "follow", -0.5),
        (12_500, 10_000, "fade", -0.5),
        (30_000, 10_000, "follow", 1.0),  # 20 %: past full strength
        (10_000, 10_000, "follow", 0.0),
    ],
)
def test_fii_scores_the_days_net_buying_of_index_futures(
    bought: float, sold: float, direction: str, score: float
) -> None:
    p = P.model_copy(update={"fii_direction": direction})
    r = fii_activity(_snap(_futures(bought, sold)), p)
    assert (r.name, r.group, r.quality) == ("fii_activity", "macro", "ok")
    assert r.score == pytest.approx(score)


def test_the_fii_note_has_the_futures_the_cash_and_the_day() -> None:
    r = fii_activity(_snap(_futures(13_283, 17_864), _cash("FII", 11_542.58, 14_076.89)), P)
    assert r.note == (
        "FIIs sold 4,581 index futures net (-4.6% of held), sold ₹2,534 cr of shares net,"
        " on 22/12/2026"
    )
    assert r.value["net_contracts"] == -4581
    assert r.value["cash_net_cr"] == pytest.approx(-2534.31)


def test_fii_cash_is_shown_and_never_scored() -> None:
    fut = _futures(12_500, 10_000)
    without = fii_activity(_snap(fut), P)
    with_cash = fii_activity(_snap(fut, _cash("FII", 1, 99_999)), P)
    assert without.score == with_cash.score
    assert "of shares" not in without.note


@pytest.mark.parametrize(
    ("bought", "sold", "usual", "direction", "score"),
    [
        (5_600, 4_400, 7.0, "follow", 0.5),  # +12 % against a usual +7 %, at full 10
        (5_100, 4_900, 7.0, "follow", -0.5),  # a net buyer, but less than usual
        (5_600, 4_400, 7.0, "fade", -0.5),
        (9_000, 1_000, 7.0, "follow", 1.0),
        (4_400, 5_600, -12.0, "follow", 0.0),
    ],
)
def test_dii_scores_cash_buying_against_its_usual(
    bought: float, sold: float, usual: float, direction: str, score: float
) -> None:
    p = P.model_copy(update={"dii_direction": direction})
    r = dii_activity(_snap(dii_cash=_cash("DII", bought, sold), usual=usual), p)
    assert (r.name, r.group, r.quality) == ("dii_activity", "macro", "ok")
    assert r.score == pytest.approx(score)


def test_the_dii_note_has_the_net_the_usual_and_the_day() -> None:
    r = dii_activity(_snap(dii_cash=_cash("DII", 15_436.64, 12_105.20), usual=7.04), P)
    assert r.note == (
        "DIIs bought ₹3,331 cr of shares net (+12.1% of turnover, usually +7.0%), on 22/12/2026"
    )


@pytest.mark.parametrize(
    "snap",
    [
        None,
        _snap(),
        _snap(_futures(10, 5, held=0), dii_cash=_cash("DII", 0, 0), usual=1.0),  # nothing held
    ],
)
def test_both_warm_without_figures(snap: InstitutionSnapshot | None) -> None:
    for r in (fii_activity(snap, P), dii_activity(snap, P)):
        assert (r.quality, r.score) == ("warming", 0.0)


def test_one_investors_missing_figures_leave_the_other_voting() -> None:
    fii_only = _snap(_futures(12_500, 10_000))
    assert fii_activity(fii_only, P).quality == "ok"
    assert dii_activity(fii_only, P).quality == "warming"
    dii_only = _snap(dii_cash=_cash("DII", 5_600, 4_400), usual=7.0)
    assert fii_activity(dii_only, P).quality == "warming"
    assert dii_activity(dii_only, P).quality == "ok"


def test_dii_warms_until_there_are_days_enough_for_its_usual() -> None:
    r = dii_activity(_snap(dii_cash=_cash("DII", 5_600, 4_400), usual=None), P)
    assert (r.quality, r.score) == ("warming", 0.0)
    assert "bought ₹1,200 cr" in r.note  # still shown


@given(
    bought=st.floats(0, 1e7),
    sold=st.floats(0, 1e7),
    held=st.integers(0, 10_000_000),
    usual=st.floats(-100, 100),
    full=st.floats(0.1, 100),
    direction=st.sampled_from(["follow", "fade"]),
)
def test_scores_are_bounded(
    bought: float, sold: float, held: int, usual: float, full: float, direction: str
) -> None:
    p = NiftyMacro.model_validate(
        {
            "fii_full_pct": full,
            "dii_full_pct": full,
            "fii_direction": direction,
            "dii_direction": direction,
        }
    )
    snap = _snap(_futures(bought, sold, held), None, _cash("DII", bought, sold), usual)
    for r in (fii_activity(snap, p), dii_activity(snap, p)):
        assert -1.0 <= r.score <= 1.0
        if r.quality != "ok":
            assert r.score == 0.0


def test_switched_off_they_are_shown_and_leave_the_bias_as_it_was() -> None:
    weights: dict[Group, float] = {
        "trend": 0.45, "oi": 0.27, "premium": 0.18, "macro": 0.10, "flow": 0.0, "options": 0.0,
    }  # fmt: skip
    base = [
        IndicatorResult("ema_cross", "trend", 0.8, ""),
        IndicatorResult("crude", "macro", -0.5, ""),
    ]
    snap = _snap(_futures(12_500, 10_000), None, _cash("DII", 5_600, 4_400), 7.0)
    votes = [fii_activity(snap, P), dii_activity(snap, P)]
    off = frozenset({"fii_activity", "dii_activity"})
    for others in (base, [replace(r, quality="warming") for r in base]):  # and no live macro
        before = aggregate(others, weights=weights, neutral_band=0.2)
        after = aggregate(others + votes, weights=weights, neutral_band=0.2, off=off)
        assert after.bias == before.bias
        assert after.group_weights == before.group_weights
        shown = {c.result.name: c for c in after.contributions}
        assert shown["fii_activity"].result.score == pytest.approx(0.5)
        assert (shown["fii_activity"].weight, shown["dii_activity"].weight) == (0.0, 0.0)
