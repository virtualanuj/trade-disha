"""The trades' section of the tunable parameters (spec §3.2): the hints on open trades and
the paper bank, shared by every market. Each market keeps its own trading rules (lots, cost,
square-off) in its own section."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from tradedisha.core.parameters.guide import SPEC, Guide, g
from tradedisha.core.parameters.model import ParamSection


class Hints(BaseModel):
    """When an open paper trade is hinted Book profit, Cut loss or Hold (enhancement 64,
    spec §8.6). Advice only: no trade is closed or changed. Index and bullion alike."""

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
    """The paper bank that funds paper trades (Milestone E17). Spec §8.5."""

    model_config = ConfigDict(extra="forbid")
    opening_balance: float = Field(
        2_500_000.0,
        gt=0,
        le=10_000_000_000,
        description=(
            "Rupees put into the paper bank. A paper trade opens only if the bank can block "
            "its money (an option's premium, a future's margin, plus cost). Raising this "
            "deposits the difference, lowering it withdraws it; P&L made so far is kept."
        ),
    )


class Settlement(BaseModel):
    """How a paper trade is closed and paid (enhancement 82, spec §8.1)."""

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


class TradeParams(BaseModel):
    """The trade section: the hints on open trades, how trades settle, and the paper bank."""

    model_config = ConfigDict(extra="forbid")
    hints: Hints = Field(default_factory=Hints)
    settlement: Settlement = Field(default_factory=Settlement)
    bank: Bank = Field(default_factory=Bank)


def trade_from_flat(flat: Mapping[str, Any]) -> dict[str, Any]:
    """The trades' groups of a version saved before the sections (one flat set)."""
    return {k: flat[k] for k in ("hints", "bank") if k in flat}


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
    "bank.opening_balance": g(
        "deposits the difference into the paper bank: room for more or bigger trades",
        "withdraws the difference: trades the bank cannot cover are refused",
        f"{SPEC}8.5",
    ),
}

TRADE_SECTION = ParamSection(
    "trade", "Trades", TradeParams, trade_from_flat, TRADE_GUIDE, shared=True
)
