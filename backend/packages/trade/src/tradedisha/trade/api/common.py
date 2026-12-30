"""What the trade routes share: money and prices as a request gives them, charges as the page
reads them, and a refusal as an answer."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, Field

from tradedisha.trade.paper_trade import PaperError

# Money in a request: any real amount. A body's JSON may say `Infinity` or `NaN`, and one such
# amount among the bank's moves would make every balance after it infinite.
Amount = Annotated[float, Field(allow_inf_nan=False)]
# A price in a request: a real amount above zero.
PriceIn = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class ChargeOut(BaseModel):
    """One line of a trade's or an order's charges (spec §29.2)."""

    name: str  # "Brokerage", "Transaction tax", ...
    amount: float


def charges_out(lines: Iterable[tuple[str, float]]) -> list[ChargeOut]:
    return [ChargeOut(name=name, amount=amount) for name, amount in lines]


def refused(exc: PaperError) -> HTTPException:
    return HTTPException(status_code=404 if exc.not_found else 409, detail=exc.reason)
