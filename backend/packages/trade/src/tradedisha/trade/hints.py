"""What to do with an open paper trade now: book the profit, cut the loss, or hold
(spec §28.5). Advice only: nothing here closes or changes a trade.

A pure function of the trade's prices, its market's latest bias label and the time left to
square-off; `PaperTradeManager` feeds it and records each change.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, NamedTuple

from tradedisha.core.engine.aggregator import Label
from tradedisha.trade.parameters import Hints

HintKind = Literal["BOOK_PROFIT", "CUT_LOSS", "HOLD"]

_OPPOSITE: dict[bool, Label] = {True: "Bearish", False: "Bullish"}


class HintInputs(NamedTuple):
    """What an open trade's hint is worked out from."""

    side: int  # +1 bought (an option or a long future), -1 a short future
    bullish: bool  # the view the trade backs: a call or a long future; a put or short is not
    entry: float
    price: float  # the traded instrument's latest
    target: float
    stop: float
    best: float  # the most favourable price since entry
    cost_per_unit: float  # the round-trip cost over the quantity: "in profit" is after it
    bias_label: Label | None  # the trade's market's latest; None before the first one
    # to the moment the app ends the trade, the square-off or an option's expiry; None when that
    # is not today or is not enforced
    minutes_left: float | None
    ends: str = ""  # that moment as the reason names it: "Square-off at 15:35"


@dataclass(frozen=True)
class TradeHint:
    kind: HintKind
    reason: str


def _price(v: float) -> str:
    """A level as the reason shows it: 85, 85.5, 135,000."""
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def _pct(share: float) -> str:
    return f"{round(share * 100)}%"


def trade_hint(x: HintInputs, p: Hints) -> TradeHint:
    """The hint, with the first reason that applies, in this order. A reason names the
    threshold crossed, not the live figure, so it changes only when the situation does.

    In profit (after cost): square-off near, most of the way to target, much of the best
    move given back, the bias no longer backing the trade; else hold.
    Otherwise: the bias reversed against it, most of the way to the stop, square-off near
    with the bias not backing it; else hold.
    """
    move = x.side * (x.price - x.entry)
    to_target = x.side * (x.target - x.entry)
    to_stop = x.side * (x.entry - x.stop)
    best_move = x.side * (x.best - x.entry)
    label = x.bias_label
    backs = label == ("Bullish" if x.bullish else "Bearish")
    opposes = label == _OPPOSITE[x.bullish]
    near_close = x.minutes_left is not None and x.minutes_left <= p.square_off_minutes
    square_off = x.ends or "Square-off near"
    rules: list[tuple[bool, HintKind, str]]
    if move - x.cost_per_unit > 0:
        gave_back = (
            to_target > 0
            and best_move >= p.giveback_min_share * to_target
            and best_move - move >= p.giveback_share * best_move
        )
        rules = [
            (near_close, "BOOK_PROFIT", square_off),
            (
                to_target > 0 and move >= p.target_share * to_target,
                "BOOK_PROFIT",
                f"Past {_pct(p.target_share)} of the way to target",
            ),
            (gave_back, "BOOK_PROFIT", f"Gave back {_pct(p.giveback_share)}+ of its best move"),
            (opposes, "BOOK_PROFIT", f"Bias reversed to {label}"),
            (label == "Neutral", "BOOK_PROFIT", "Bias turned Neutral"),
            (label is None, "HOLD", "In profit"),
            (True, "HOLD", f"In profit; bias still {label}"),
        ]
    else:
        stop = _price(x.stop)
        rules = [
            (opposes, "CUT_LOSS", f"Bias reversed to {label}"),
            (
                to_stop > 0 and -move >= p.stop_share * to_stop,
                "CUT_LOSS",
                f"Past {_pct(p.stop_share)} of the way to stop",
            ),
            (near_close and label == "Neutral", "CUT_LOSS", square_off),
            (label is None, "HOLD", f"Stop {stop}"),
            (backs, "HOLD", f"Bias still {label}; stop {stop}"),
            (True, "HOLD", f"Bias {label}; stop {stop}"),
        ]
    return next(TradeHint(kind, reason) for ok, kind, reason in rules if ok)
