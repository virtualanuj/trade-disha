"""What the trade routes take from a request: money and prices are real numbers."""

from __future__ import annotations

import pytest
from pydantic import BaseModel, ValidationError

from tradedisha.trade.api.share_book import HoldingIn, ShareLevelsIn, ShareOrderChange, ShareOrderIn
from tradedisha.trade.api.trades import LevelsRequest, ManualOpenRequest

# a request body as JSON allows it: Python's parser reads `Infinity` and `NaN`
NOT_NUMBERS = [float("inf"), float("-inf"), float("nan")]

FIELDS: list[tuple[type[BaseModel], dict[str, object], str]] = [
    (HoldingIn, {"qty": 1, "average": 10.0}, "cash"),
    (HoldingIn, {"qty": 1}, "average"),
    (ShareOrderIn, {"symbol": "RELIANCE", "side": "BUY", "qty": 1}, "limit"),
    (ShareOrderIn, {"symbol": "RELIANCE", "side": "BUY", "qty": 1}, "target"),
    (ShareOrderIn, {"symbol": "RELIANCE", "side": "BUY", "qty": 1}, "stop"),
    (ShareOrderChange, {"qty": 1}, "limit"),
    (ShareLevelsIn, {}, "target"),
    (ShareLevelsIn, {}, "stop"),
    (LevelsRequest, {"stop": 90.0}, "target"),
    (LevelsRequest, {"target": 150.0}, "stop"),
    (ManualOpenRequest, {"index": "NIFTY", "direction": "BUY_CE"}, "quoted"),
    (ManualOpenRequest, {"index": "NIFTY", "direction": "BUY_CE"}, "target"),
    (ManualOpenRequest, {"index": "NIFTY", "direction": "BUY_CE"}, "stop"),
]


@pytest.mark.parametrize(("model", "rest", "field"), FIELDS)
@pytest.mark.parametrize("bad", NOT_NUMBERS)
def test_money_and_prices_in_a_request_are_finite(
    model: type[BaseModel], rest: dict[str, object], field: str, bad: float
) -> None:
    """One infinite amount in the bank's moves would make every later balance infinite."""
    with pytest.raises(ValidationError):
        model.model_validate({**rest, field: bad})


@pytest.mark.parametrize(("model", "rest", "field"), [f for f in FIELDS if f[2] != "cash"])
def test_a_price_in_a_request_is_above_zero(
    model: type[BaseModel], rest: dict[str, object], field: str
) -> None:
    if field != "average":  # a holding given at no cost is allowed (bonus shares)
        with pytest.raises(ValidationError):
            model.model_validate({**rest, field: 0.0})
    with pytest.raises(ValidationError):
        model.model_validate({**rest, field: -1.0})


def test_cash_with_a_holding_may_be_paid_or_received() -> None:
    assert HoldingIn(qty=1, average=10.0, cash=-250.5).cash == -250.5
    assert HoldingIn(qty=1, average=10.0).cash == 0.0
