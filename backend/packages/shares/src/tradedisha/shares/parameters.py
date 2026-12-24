"""The shares' section of the tunable parameters (spec §3.2): the times and sizes of paper
orders. What an order is charged is in the trades' section, with every other charge."""

from __future__ import annotations

from datetime import time

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from tradedisha.core.parameters.guide import SPEC, Guide, g
from tradedisha.core.parameters.model import ParamSection, parse_time


class Orders(BaseModel):
    """Paper orders for shares. Spec §8.12."""

    model_config = ConfigDict(extra="forbid")
    default_quantity: int = Field(
        1,
        ge=1,
        le=1_000_000,
        description="How many shares a new ticket starts with; a share's lot, if that is more.",
    )
    last_intraday_entry: time = Field(
        time(15, 15),
        description=("No share is bought intraday, or sold short, from this time on (IST, HH:MM)."),
    )
    square_off_time: time = Field(
        time(15, 20),
        description=(
            "Shares bought intraday and still held are sold at this time (IST, HH:MM), and those "
            "sold short are bought back, for the square-off fee."
        ),
    )

    @field_validator("last_intraday_entry", "square_off_time", mode="before")
    @classmethod
    def _parse_time(cls, v: object) -> object:
        return parse_time(v)

    @model_validator(mode="after")
    def _in_order(self) -> Orders:
        if self.last_intraday_entry > self.square_off_time:
            raise ValueError("last_intraday_entry must not be after square_off_time")
        return self


class SharesParams(BaseModel):
    """The shares section."""

    model_config = ConfigDict(extra="forbid")
    orders: Orders = Field(default_factory=Orders)


SHARES_GUIDE: dict[str, Guide] = {
    "orders.default_quantity": g(
        "a new ticket starts with more shares", "a new ticket starts with fewer", f"{SPEC}8.12"
    ),
    "orders.last_intraday_entry": g(
        "shares can be bought intraday, or sold short, later: less time to close them",
        "new intraday orders stop earlier",
        f"{SPEC}8.12",
    ),
    "orders.square_off_time": g(
        "intraday shares are held longer, nearer the 15:30 close: less time to find a buyer, or"
        " a seller for those sold short",
        "intraday shares are closed earlier",
        f"{SPEC}8.12",
    ),
}

SHARES_SECTION = ParamSection("shares", "Shares", SharesParams, lambda _flat: {}, SHARES_GUIDE)
