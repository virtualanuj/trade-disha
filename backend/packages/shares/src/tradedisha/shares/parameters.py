"""The shares' section of the tunable parameters (spec §3.2): the times and sizes of paper
orders, and when the exchange's sessions change. What an order is charged is in the trades'
section, with every other charge."""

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


class Sessions(BaseModel):
    """The exchange's opening and closing auctions and the session after them, for paper
    orders: `core:engine/share_sessions.py:SessionRules`, a field each. Spec §8.16."""

    model_config = ConfigDict(extra="forbid")
    opening_market: int = Field(
        5,
        ge=0,
        le=60,
        description=(
            "Minutes from the start of the pre-open (09:00) in which the opening auction takes "
            "market orders; from then on it takes limit orders only."
        ),
    )
    opening_entry: int = Field(
        8,
        ge=0,
        le=60,
        description=(
            "Minutes from the start of the pre-open in which the opening auction takes any order. "
            "The exchange stops at a random moment in its last two minutes; this is the earliest."
        ),
    )
    closing_from: int = Field(
        1,
        ge=0,
        le=60,
        description="Minutes after the close until the closing auction takes orders.",
    )
    closing_market: int = Field(
        6,
        ge=0,
        le=60,
        description="Minutes after the close until the closing auction stops taking market orders.",
    )
    closing_entry: int = Field(
        8,
        ge=0,
        le=60,
        description=(
            "Minutes after the close until the closing auction takes no more orders: the earliest "
            "moment of the exchange's random end."
        ),
    )
    closing_matched: int = Field(
        15,
        ge=0,
        le=60,
        description=(
            "Minutes after the close until every trade of the closing auction is confirmed. Paper "
            "orders are then filled from what it traded."
        ),
    )
    post_close_from: int = Field(
        20,
        ge=0,
        le=120,
        description="Minutes after the close until the session at the closing price starts.",
    )
    post_close_until: int = Field(
        30,
        ge=1,
        le=120,
        description=(
            "Minutes after the close until that session ends. Orders placed later are for the "
            "next trading day."
        ),
    )
    closing_band_pct: float = Field(
        3.0,
        gt=0,
        le=20,
        description=(
            "How far from its reference price, in %, the closing auction may trade. Limit orders "
            "outside it are not taken."
        ),
    )

    @model_validator(mode="after")
    def _in_order(self) -> Sessions:
        order = (
            ("opening_market", "opening_entry"),
            ("closing_from", "closing_market"),
            ("closing_market", "closing_entry"),
            ("closing_entry", "closing_matched"),
            ("closing_matched", "post_close_from"),
            ("post_close_from", "post_close_until"),
        )
        for first, then in order:
            if getattr(self, first) > getattr(self, then):
                raise ValueError(f"{first} must not be after {then}")
        return self


class SharesParams(BaseModel):
    """The shares section."""

    model_config = ConfigDict(extra="forbid")
    orders: Orders = Field(default_factory=Orders)
    sessions: Sessions = Field(default_factory=Sessions)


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
    "sessions.opening_market": g(
        "market orders are taken later into the opening auction than the exchange takes them",
        "market orders stop earlier; a limit order still goes in",
        f"{SPEC}8.16",
    ),
    "sessions.opening_entry": g(
        "orders are taken later, when the exchange may have stopped already",
        "the opening auction stops taking orders earlier",
        f"{SPEC}8.16",
    ),
    "sessions.closing_from": g(
        "a longer pause between the close and the closing auction",
        "the closing auction starts sooner, before its reference price may be out",
        f"{SPEC}8.16",
    ),
    "sessions.closing_market": g(
        "market orders are taken later into the closing auction than the exchange takes them",
        "market orders stop earlier; a limit order still goes in",
        f"{SPEC}8.16",
    ),
    "sessions.closing_entry": g(
        "orders are taken later, when the exchange may have stopped already",
        "the closing auction stops taking orders earlier",
        f"{SPEC}8.16",
    ),
    "sessions.closing_matched": g(
        "paper orders are filled later, surer that everything it traded is in",
        "paper orders are filled sooner, maybe before all of its trades are in",
        f"{SPEC}8.16",
    ),
    "sessions.post_close_from": g(
        "the session at the closing price starts later",
        "the session at the closing price starts sooner",
        f"{SPEC}8.16",
    ),
    "sessions.post_close_until": g(
        "orders at the closing price are taken longer, and the evening's work on borrowed money"
        " waits for it",
        "the day ends sooner, and orders are for the next day from then on",
        f"{SPEC}8.16",
    ),
    "sessions.closing_band_pct": g(
        "limits further from the reference price go into the closing auction, and a market order"
        " keeps more money free",
        "only limits nearer the reference price go in",
        f"{SPEC}8.16",
    ),
}

SHARES_SECTION = ParamSection("shares", "Shares", SharesParams, lambda _flat: {}, SHARES_GUIDE)
