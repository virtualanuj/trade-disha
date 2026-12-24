"""The trades' section of the tunable parameters (spec §3.2): the hints on open trades and
the paper bank, shared by every market. Each market keeps its own trading rules (lots,
square-off) in its own section."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from tradedisha.core.parameters.guide import SPEC, Guide, g
from tradedisha.core.parameters.model import ParamSection


class Hints(BaseModel):
    """When an open paper trade is hinted Book profit, Cut loss or Hold
    (spec §8.6). Advice only: no trade is closed or changed. Index and bullion alike."""

    model_config = ConfigDict(extra="forbid")
    target_share: float = Field(
        0.8,
        gt=0,
        le=1,
        description=(
            "Book profit once the price has gone this share of the way from entry to target."
        ),
    )
    stop_share: float = Field(
        0.6,
        gt=0,
        le=1,
        description="Cut loss once the price has gone this share of the way from entry to stop.",
    )
    giveback_share: float = Field(
        0.5,
        gt=0,
        le=1,
        description=(
            "Book profit once the trade has given back this share of its best move since "
            "entry (still in profit)."
        ),
    )
    giveback_min_share: float = Field(
        0.4,
        gt=0,
        le=1,
        description=(
            "A give-back counts only after the best move reached this share of the way to "
            "target, so a small wobble near entry is not a reason to book."
        ),
    )
    square_off_minutes: int = Field(
        10,
        ge=0,
        le=120,
        description=(
            "Within this many minutes of the square-off: book a trade in profit, and cut one "
            "in loss that the bias no longer backs."
        ),
    )


class Bank(BaseModel):
    """The paper bank that funds paper trades. Spec §8.5."""

    model_config = ConfigDict(extra="forbid")
    opening_balance: float = Field(
        2_500_000.0,
        gt=0,
        le=10_000_000_000,
        description=(
            "Rupees put into the paper bank. A paper trade opens only if the bank has its "
            "money free (an option's premium, a future's margin, plus charges). Raising this "
            "deposits the difference, lowering it withdraws it; P&L made so far is kept."
        ),
    )


class Settlement(BaseModel):
    """How a paper trade is closed and paid (spec §8.1)."""

    model_config = ConfigDict(extra="forbid")
    square_off_before_close: int = Field(
        10,
        ge=1,
        le=120,
        description=(
            "A paper trade is squared off at its market's square-off time, but at the latest "
            "this many minutes before its contract stops trading."
        ),
    )
    margin_call_minutes: int = Field(
        60,
        ge=0,
        le=360,
        description=(
            "When the bank is short of money after an evening's settlement, carried futures are "
            "closed this many minutes after the next open, unless money is added first."
        ),
    )


class Charges(BaseModel):
    """What each order of a paper trade is charged (spec §8.8). The defaults are
    a discount broker's published rates on 20/12/2026; a trade keeps the rates it opened with."""

    model_config = ConfigDict(extra="forbid")
    brokerage_per_order: float = Field(
        20.0,
        ge=0,
        le=1000,
        description="Rupees the broker charges for each order. A trade has two: one in, one out.",
    )
    option_sale_tax_pct: float = Field(
        0.15,
        ge=0,
        le=5,
        description="Securities transaction tax on an option sale, as % of its premium.",
    )
    option_exchange_pct: float = Field(
        0.03553,
        ge=0,
        le=5,
        description="The exchange's fee on an option order, as % of its premium.",
    )
    option_stamp_pct: float = Field(
        0.003, ge=0, le=5, description="Stamp duty on an option purchase, as % of its premium."
    )
    future_sale_tax_pct: float = Field(
        0.01,
        ge=0,
        le=5,
        description="Commodity transaction tax on a future's sale, as % of its value.",
    )
    future_exchange_pct: float = Field(
        0.0021, ge=0, le=5, description="The exchange's fee on a future's order, as % of its value."
    )
    future_stamp_pct: float = Field(
        0.002, ge=0, le=5, description="Stamp duty on a future's purchase, as % of its value."
    )
    sebi_per_crore: float = Field(
        10.0,
        ge=0,
        le=1000,
        description="The regulator's fee: rupees per crore of an order's value.",
    )
    exercise_tax_pct: float = Field(
        0.15,
        ge=0,
        le=5,
        description=(
            "Securities transaction tax on an option held to its expiry, as % of what it pays."
        ),
    )
    gst_pct: float = Field(
        18.0,
        ge=0,
        le=100,
        description="GST, as % of the brokerage and the fees (the square-off fee included).",
    )
    square_off_fee: float = Field(
        50.0,
        ge=0,
        le=1000,
        description=(
            "Rupees the broker charges to close a trade for you: one the app squares off, closes "
            "before its delivery period or closes on a margin call."
        ),
    )


class ShareCharges(BaseModel):
    """What each order for shares is charged (spec §8.12). The regulator's fee, the GST and the
    square-off fee are those of `charges`. The defaults are a discount broker's published rates
    on 24/12/2026; an order keeps the rates it was placed with."""

    model_config = ConfigDict(extra="forbid")
    delivery_brokerage: float = Field(
        20.0, ge=0, le=1000, description="Rupees the broker charges for each delivery order."
    )
    intraday_brokerage_pct: float = Field(
        0.1,
        ge=0,
        le=5,
        description="The broker's charge for an intraday order, as % of its value.",
    )
    intraday_brokerage_max: float = Field(
        20.0, ge=0, le=1000, description="The most an intraday order's brokerage can be, in rupees."
    )
    delivery_tax_pct: float = Field(
        0.1,
        ge=0,
        le=5,
        description=(
            "Securities transaction tax on shares taken or given in delivery, as % of their "
            "value, buying and selling."
        ),
    )
    intraday_sale_tax_pct: float = Field(
        0.025,
        ge=0,
        le=5,
        description=(
            "Securities transaction tax on shares sold the day they were bought, as % of the sale."
        ),
    )
    exchange_pct: float = Field(
        0.00307, ge=0, le=5, description="The exchange's fee on an order, as % of its value."
    )
    delivery_stamp_pct: float = Field(
        0.015, ge=0, le=5, description="Stamp duty on a delivery purchase, as % of its value."
    )
    intraday_stamp_pct: float = Field(
        0.003, ge=0, le=5, description="Stamp duty on an intraday purchase, as % of its value."
    )
    dp_charge: float = Field(
        20.0,
        ge=0,
        le=1000,
        description=(
            "Rupees charged when shares leave the account: once a day for each share sold, "
            "however many orders sold it."
        ),
    )
    pledge_fee: float = Field(
        20.0,
        ge=0,
        le=1000,
        description=(
            "Rupees charged for pledging shares bought with borrowed money to the broker, once a "
            "day for each share, and again for freeing them when they are sold or paid off."
        ),
    )
    auction_penalty_pct: float = Field(
        0.05,
        ge=0,
        le=5,
        description=(
            "The exchange's penalty on shares sold short and bought in at its auction, as % of "
            "what they cost there."
        ),
    )


class ShareAuction(BaseModel):
    """Shares sold short that nobody sold back (spec §8.14)."""

    model_config = ConfigDict(extra="forbid")
    over_close_pct: float = Field(
        20.0,
        ge=0,
        le=100,
        description=(
            "Shares sold short and not bought back are bought in at this much above the auction "
            "day's close, as %, or at the highest price since the sale if that is more."
        ),
    )


class ShareFunding(BaseModel):
    """Shares bought with borrowed money (spec §8.15). The defaults are a discount broker's
    published terms on 24/12/2026."""

    model_config = ConfigDict(extra="forbid")
    interest_per_day: float = Field(
        20.0,
        ge=0,
        le=1000,
        description="Rupees of interest a day for every slab borrowed, a part of one as a whole.",
    )
    interest_slab: float = Field(
        40_000.0,
        ge=1000,
        le=10_000_000,
        description="The size of a slab in rupees. All that is borrowed counts together.",
    )
    loss_limit_pct: float = Field(
        70.0,
        gt=0,
        le=100,
        description=(
            "Shares bought with borrowed money are sold at once when their loss is more than this "
            "% of the margin held for them."
        ),
    )
    call_days: int = Field(
        5,
        ge=1,
        le=5,
        description=(
            "Trading days to put in the margin missing after a close before the shares are sold. "
            "The exchange's rules allow no more than 5, and a broker may give fewer."
        ),
    )


class ShareEvents(BaseModel):
    """What a company's dividend on shares held brings (spec §8.13)."""

    model_config = ConfigDict(extra="forbid")
    dividend_days: int = Field(
        30,
        ge=1,
        le=90,
        description=(
            "Days from a dividend's ex-date to the day its money arrives. Companies pay within "
            "30 days of declaring it, and the broker does not say when."
        ),
    )
    dividend_tax_pct: float = Field(
        10.0,
        ge=0,
        le=50,
        description="Income tax a company holds back from its dividends, as % of them.",
    )
    dividend_tax_above: float = Field(
        10_000.0,
        ge=0,
        le=10_000_000,
        description=(
            "Rupees one company may pay in a tax year (April to March) before tax is held back; "
            "past it, all it paid in the year is taxed."
        ),
    )


class TradeParams(BaseModel):
    """The trade section: the hints on open trades, how trades settle and what they are charged,
    and the paper bank."""

    model_config = ConfigDict(extra="forbid")
    hints: Hints = Field(default_factory=Hints)
    settlement: Settlement = Field(default_factory=Settlement)
    charges: Charges = Field(default_factory=Charges)
    share_charges: ShareCharges = Field(default_factory=ShareCharges)
    share_auction: ShareAuction = Field(default_factory=ShareAuction)
    share_funding: ShareFunding = Field(default_factory=ShareFunding)
    share_events: ShareEvents = Field(default_factory=ShareEvents)
    bank: Bank = Field(default_factory=Bank)


def trade_from_flat(flat: Mapping[str, Any]) -> dict[str, Any]:
    """The trades' groups of a version saved before the sections (one flat set)."""
    return {k: flat[k] for k in ("hints", "bank") if k in flat}


ORDER_MORE = "share orders placed from now on are charged more"
ORDER_LESS = "share orders placed from now on are charged less"
CHARGED_MORE = "trades opened from now on are charged more"
CHARGED_LESS = "trades opened from now on are charged less"

TRADE_GUIDE: dict[str, Guide] = {
    # -- trade hints (spec.md §8.6) ---------------------------------------------------------
    "hints.target_share": g(
        "Book profit comes later, nearer the target", "Book profit comes sooner", f"{SPEC}8.6"
    ),
    "hints.stop_share": g(
        "Cut loss comes later, nearer the stop", "Cut loss comes sooner", f"{SPEC}8.6"
    ),
    "hints.giveback_share": g(
        "more of the best move may be given back before Book profit",
        "Book profit at a smaller give-back: quicker, and more often on noise",
        f"{SPEC}8.6",
    ),
    "hints.giveback_min_share": g(
        "a give-back counts only after a bigger best move",
        "a give-back counts after a smaller best move: more hints near entry",
        f"{SPEC}8.6",
    ),
    "hints.square_off_minutes": g(
        "the square-off hints start earlier", "the square-off hints start later", f"{SPEC}8.6"
    ),
    # -- settlement (spec.md §8.1) ----------------------------------------------------------
    "settlement.square_off_before_close": g(
        "the latest square-off is earlier, with more market left to close in",
        "trades may stay open nearer the close",
        f"{SPEC}8.1",
    ),
    "settlement.margin_call_minutes": g(
        "more of the next session to add money in before a carried future is closed",
        "carried futures are closed sooner after the open when the bank is short",
        f"{SPEC}8.10",
    ),
    # -- charges (spec.md §8.8) --------------------------------------------------------------
    "charges.brokerage_per_order": g(CHARGED_MORE, CHARGED_LESS, f"{SPEC}8.8"),
    "charges.option_sale_tax_pct": g(CHARGED_MORE, CHARGED_LESS, f"{SPEC}8.8"),
    "charges.option_exchange_pct": g(CHARGED_MORE, CHARGED_LESS, f"{SPEC}8.8"),
    "charges.option_stamp_pct": g(CHARGED_MORE, CHARGED_LESS, f"{SPEC}8.8"),
    "charges.future_sale_tax_pct": g(CHARGED_MORE, CHARGED_LESS, f"{SPEC}8.8"),
    "charges.future_exchange_pct": g(CHARGED_MORE, CHARGED_LESS, f"{SPEC}8.8"),
    "charges.future_stamp_pct": g(CHARGED_MORE, CHARGED_LESS, f"{SPEC}8.8"),
    "charges.sebi_per_crore": g(CHARGED_MORE, CHARGED_LESS, f"{SPEC}8.8"),
    "charges.exercise_tax_pct": g(CHARGED_MORE, CHARGED_LESS, f"{SPEC}8.10"),
    "charges.gst_pct": g(CHARGED_MORE, CHARGED_LESS, f"{SPEC}8.8"),
    "charges.square_off_fee": g(CHARGED_MORE, CHARGED_LESS, f"{SPEC}8.8"),
    # -- share charges (spec.md §8.12) -------------------------------------------------------
    "share_charges.delivery_brokerage": g(ORDER_MORE, ORDER_LESS, f"{SPEC}8.12"),
    "share_charges.intraday_brokerage_pct": g(ORDER_MORE, ORDER_LESS, f"{SPEC}8.12"),
    "share_charges.intraday_brokerage_max": g(ORDER_MORE, ORDER_LESS, f"{SPEC}8.12"),
    "share_charges.delivery_tax_pct": g(ORDER_MORE, ORDER_LESS, f"{SPEC}8.12"),
    "share_charges.intraday_sale_tax_pct": g(ORDER_MORE, ORDER_LESS, f"{SPEC}8.12"),
    "share_charges.exchange_pct": g(ORDER_MORE, ORDER_LESS, f"{SPEC}8.12"),
    "share_charges.delivery_stamp_pct": g(ORDER_MORE, ORDER_LESS, f"{SPEC}8.12"),
    "share_charges.intraday_stamp_pct": g(ORDER_MORE, ORDER_LESS, f"{SPEC}8.12"),
    "share_charges.dp_charge": g(ORDER_MORE, ORDER_LESS, f"{SPEC}8.12"),
    # -- short sales (spec.md §8.14) ---------------------------------------------------------
    "share_charges.auction_penalty_pct": g(
        "a short sale that ends in the auction costs more",
        "a short sale that ends in the auction costs less",
        f"{SPEC}8.14",
    ),
    "share_auction.over_close_pct": g(
        "a short sale that ends in the auction costs more, and more is kept aside for it",
        "a short sale that ends in the auction costs less, and less is kept aside for it",
        f"{SPEC}8.14",
    ),
    # -- shares bought with borrowed money (spec.md §8.15) -------------------------------------
    "share_charges.pledge_fee": g(ORDER_MORE, ORDER_LESS, f"{SPEC}8.15"),
    "share_funding.interest_per_day": g(
        "borrowed money costs more from today on",
        "borrowed money costs less from today on",
        f"{SPEC}8.15",
    ),
    "share_funding.interest_slab": g(
        "borrowed money costs less from today on",
        "borrowed money costs more from today on",
        f"{SPEC}8.15",
    ),
    "share_funding.loss_limit_pct": g(
        "a falling share is held longer before it is sold for you",
        "a falling share is sold for you sooner",
        f"{SPEC}8.15",
    ),
    "share_funding.call_days": g(
        "more days to put in missing margin",
        "fewer days to put in missing margin before the shares are sold",
        f"{SPEC}8.15",
    ),
    # -- company events (spec.md §8.13) -----------------------------------------------------
    "share_events.dividend_days": g(
        "a dividend's money arrives later", "a dividend's money arrives sooner", f"{SPEC}8.13"
    ),
    "share_events.dividend_tax_pct": g(
        "more is held back from a dividend", "less is held back from a dividend", f"{SPEC}8.13"
    ),
    "share_events.dividend_tax_above": g(
        "fewer dividends are taxed", "more dividends are taxed", f"{SPEC}8.13"
    ),
    "bank.opening_balance": g(
        "deposits the difference into the paper bank: room for more or bigger trades",
        "withdraws the difference: trades the bank cannot cover are refused",
        f"{SPEC}8.5",
    ),
}

TRADE_SECTION = ParamSection(
    "trade", "Trades", TradeParams, trade_from_flat, TRADE_GUIDE, shared=True
)
