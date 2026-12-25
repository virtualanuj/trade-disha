"""What the trade routes share: charges as the page reads them, and a refusal as an answer."""

from __future__ import annotations

from collections.abc import Iterable

from fastapi import HTTPException
from pydantic import BaseModel

from tradedisha.trade.paper_trade import PaperError


class ChargeOut(BaseModel):
    """One line of a trade's or an order's charges (spec §8.8)."""

    name: str  # "Brokerage", "Transaction tax", ...
    amount: float


def charges_out(lines: Iterable[tuple[str, float]]) -> list[ChargeOut]:
    return [ChargeOut(name=name, amount=amount) for name, amount in lines]


def refused(exc: PaperError) -> HTTPException:
    return HTTPException(status_code=404 if exc.not_found else 409, detail=exc.reason)
