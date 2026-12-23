"""MCX gold and silver against the world price in rupees (E98)."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.bullion.indicators.parity import premium_pct, world_in_rupees


@pytest.mark.parametrize(
    ("metal", "usd", "usdinr", "duty", "rupees"),
    [
        ("GOLD", 3110.34768, 100.0, 0.0, 100_000.0),  # $100 a gram, 10 g, ₹100 a dollar
        ("GOLD", 3110.34768, 100.0, 15.0, 115_000.0),
        ("GOLDM", 3110.34768, 100.0, 15.0, 115_000.0),  # a mini is quoted like its metal
        ("SILVER", 31.1034768, 100.0, 0.0, 100_000.0),  # $1 a gram, 1 kg
        ("SILVERM", 31.1034768, 100.0, 15.0, 115_000.0),
    ],
)
def test_the_world_price_in_mcx_units(
    metal: str, usd: float, usdinr: float, duty: float, rupees: float
) -> None:
    assert world_in_rupees(metal, usd, usdinr, duty) == pytest.approx(rupees)


@pytest.mark.parametrize(
    ("mcx", "world", "pct"),
    [
        (101_000.0, 100_000.0, 1.0),  # MCX is dearer
        (99_000.0, 100_000.0, -1.0),
        (100_000.0, 100_000.0, 0.0),
        (None, 100_000.0, None),  # MCX has not ticked
        (100_000.0, 0.0, None),
    ],
)
def test_how_far_mcx_is_above_the_world_price(
    mcx: float | None, world: float, pct: float | None
) -> None:
    got = premium_pct(mcx, world)
    assert got is None if pct is None else got == pytest.approx(pct)


@given(
    usd=st.floats(min_value=1.0, max_value=20_000.0),
    usdinr=st.floats(min_value=10.0, max_value=200.0),
    duty=st.floats(min_value=0.0, max_value=50.0),
)
def test_mcx_at_the_duty_paid_price_has_no_premium(usd: float, usdinr: float, duty: float) -> None:
    world = world_in_rupees("GOLD", usd, usdinr, duty)
    assert premium_pct(world, world) == pytest.approx(0.0)
    assert world >= world_in_rupees("GOLD", usd, usdinr, 0.0)
