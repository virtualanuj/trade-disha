"""Combine indicator results into one bias. Spec §7.2."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from tradedisha.core.indicators import Group, IndicatorResult

Label = Literal["Bullish", "Neutral", "Bearish"]
GROUPS: tuple[Group, ...] = ("trend", "oi", "premium", "flow", "macro", "options")
# Groups whose share goes back to the others while none of their readings is live.
INDEX_IDLE: tuple[Group, ...] = ("macro",)
BULLION_IDLE: tuple[Group, ...] = ("oi", "flow", "macro", "options")


@dataclass(frozen=True)
class Contribution:
    """One indicator's part in a bias: its result, the weight it had and what it added."""

    result: IndicatorResult
    weight: float  # effective weight of this indicator in the bias
    contribution: float  # score x weight (0 when quality != ok or switched off)
    enabled: bool = True  # False: switched off in the Evidence panel


@dataclass(frozen=True)
class Bias:
    """One reading of the view: `bias` in [-1, 1], its label against the neutral band and
    `strength` 0-100, with the group scores and weights and each indicator's part."""

    bias: float
    label: Label
    strength: int
    group_scores: dict[Group, float]
    group_weights: dict[Group, float]
    contributions: list[Contribution] = field(default_factory=list)
    is_expiry_day: bool = False


def spread(w: dict[Group, float], amount: float, to: tuple[Group, ...]) -> dict[Group, float]:
    """Add `amount` to the groups `to`, in proportion to their weights."""
    total = sum(w[g] for g in to)
    if total > 0:
        for g in to:
            w[g] += amount * w[g] / total
    return w


def _return_idle(
    w: dict[Group, float],
    by_group: dict[Group, list[IndicatorResult]],
    groups: tuple[Group, ...],
    off: frozenset[str],
) -> dict[Group, float]:
    """A group in `groups` with no live reading (market shut, warming, no data), or any
    group whose every factor is switched off, gives its share back to the others, in
    proportion to theirs."""

    def live(g: Group) -> bool:
        return any(r.quality == "ok" and r.name not in off for r in by_group[g])

    def all_off(g: Group) -> bool:
        return bool(by_group[g]) and all(r.name in off for r in by_group[g])

    idle = [g for g in GROUPS if w[g] > 0 and ((g in groups and not live(g)) or all_off(g))]
    if not idle:
        return w
    amount = sum(w[g] for g in idle)
    for g in idle:
        w[g] = 0.0
    return spread(w, amount, tuple(g for g in GROUPS if g not in idle and w[g] > 0))


def aggregate(
    results: list[IndicatorResult],
    *,
    weights: dict[Group, float],
    neutral_band: float,
    is_expiry_day: bool = False,
    idle_groups: tuple[Group, ...] = INDEX_IDLE,
    off: frozenset[str] = frozenset(),
) -> Bias:
    """Weighted group means, with the market's group `weights` and `neutral_band`. A group in
    `idle_groups` with no live reading gives its share back to the others. Factors named in
    `off` are shown but carry no weight."""
    weights = dict(weights)
    by_group: dict[Group, list[IndicatorResult]] = {g: [] for g in GROUPS}
    for r in results:
        by_group[r.group].append(r)
    weights = _return_idle(weights, by_group, idle_groups, off)

    group_scores: dict[Group, float] = {}
    contributions: list[Contribution] = []
    for g in GROUPS:
        members = by_group[g]
        ok = [r for r in members if r.quality == "ok" and r.name not in off]
        group_scores[g] = sum(r.score for r in ok) / len(ok) if ok else 0.0
        per = weights[g] / len(ok) if ok else 0.0
        for r in members:
            on = r.name not in off
            w = per if r.quality == "ok" and on else 0.0
            contributions.append(Contribution(r, w, r.score * w, on))

    bias = sum(weights[g] * group_scores[g] for g in GROUPS)
    bias = max(-1.0, min(1.0, bias))
    band = neutral_band
    label: Label = "Bullish" if bias >= band else "Bearish" if bias <= -band else "Neutral"
    return Bias(
        bias=bias,
        label=label,
        strength=round(abs(bias) * 100),
        group_scores=group_scores,
        group_weights=weights,
        contributions=contributions,
        is_expiry_day=is_expiry_day,
    )
