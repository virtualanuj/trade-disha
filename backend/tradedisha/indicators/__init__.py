"""Pure indicator functions. Each returns an IndicatorResult; none touch I/O or time."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

# "flow" is bullion's order flow (Milestone E13); the index reads order flow at the trigger
Group = Literal["trend", "oi", "premium", "flow", "macro", "options"]
# "info": shown with the evidence, never weighted (silver in the macro group)
Quality = Literal["ok", "warming", "partial", "info"]


@dataclass(frozen=True)
class EvidenceInfo:
    """Where a reading's data comes from and what of it there is (E48), shown on hover.

    `source` names the feed and the instrument, `hours` when that market trades. The span
    is the first and last minute of data the reading had (epoch ms, minute starts), and
    `last_tick_ts` the latest price seen; each is None when unknown or when there is none.
    """

    source: str
    hours: str = ""
    data_from: int | None = None
    data_to: int | None = None
    last_tick_ts: int | None = None


@dataclass(frozen=True)
class IndicatorResult:
    """One vote with its evidence: `score` is clamped to [-1, +1] on construction, and
    `value` holds the numbers behind `note` for the stored breakdown.
    """

    name: str
    group: Group
    score: float  # in [-1, +1]; + bullish, - bearish
    note: str
    quality: Quality = "ok"
    value: dict[str, float] = field(default_factory=dict)
    info: EvidenceInfo | None = None  # filled in by the engines (E48)

    def __post_init__(self) -> None:
        object.__setattr__(self, "score", max(-1.0, min(1.0, float(self.score))))


def clamp(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def warming(name: str, group: Group, need: int, have: int) -> IndicatorResult:
    """A zero vote marked "warming" while fewer than `need` bars exist."""
    return IndicatorResult(
        name,
        group,
        0.0,
        f"warming up ({have}/{need} bars)",
        "warming",
        {"need": need, "have": have},
    )
