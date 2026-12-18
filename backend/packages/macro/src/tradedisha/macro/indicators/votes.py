"""Macro group: the rupee, crude oil and gold. Spec §16.2.

Each instrument scores its own move over `macro.window_minutes` of 1-minute closes,
`sign * clamp(change% / full%)`. For the indices a weakening rupee, rising crude and rising
gold (risk-off) are bearish; silver is shown but never scored. For bullion a weakening
rupee is bullish (MCX price = world price * USD/INR). The metals' own cross-market votes
(the other metal, the world spot price) are in `indicators/metals.py`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from tradedisha.core.indicators import EvidenceInfo, IndicatorResult, clamp, warming
from tradedisha.macro.parameters import IndexMacro, MacroParams


@dataclass(frozen=True)
class MacroSeries:
    """One instrument's 1-minute closes up to the minute evaluated, oldest first."""

    closes: tuple[float, ...]
    fresh: bool  # its last tick is recent enough to count


def move_pct(closes: Sequence[float], window: int) -> float | None:
    """% change of the last close against the close `window` minutes before it."""
    if len(closes) < window + 1:
        return None
    base = closes[-1 - window]
    if base <= 0:
        return None
    return (closes[-1] - base) / base * 100


def macro_move(
    name: str,
    label: str,
    series: MacroSeries | None,
    *,
    sign: float,
    full_pct: float,
    window: int,
    scored: bool = True,
    info: EvidenceInfo | None = None,
) -> IndicatorResult:
    """`sign * clamp(move / full_pct)`; warming without data, history or a live price.

    `info`, where the data comes from (E48), is passed through to the result as it is."""
    if series is None or not series.closes:
        return IndicatorResult(name, "macro", 0.0, f"{label}: no price", "warming", info=info)
    if not series.fresh:
        note = f"{label}: price not live"
        return IndicatorResult(name, "macro", 0.0, note, "warming", info=info)
    chg = move_pct(series.closes, window)
    if chg is None:
        return replace(warming(name, "macro", window + 1, len(series.closes)), info=info)
    note = f"{label} {chg:+.2f}% in {window} min"
    value = {"change_pct": chg, "window": float(window)}
    if not scored:
        note = f"{note} (shown, not scored)"
        return IndicatorResult(name, "macro", 0.0, note, "info", value, info)
    return IndicatorResult(
        name, "macro", sign * clamp(chg / full_pct), note, value=value, info=info
    )


def index_macro_indicators(
    view: Mapping[str, MacroSeries],
    p: IndexMacro,
    info: Mapping[str, EvidenceInfo] | None = None,
) -> list[IndicatorResult]:
    """For NIFTY: everything rising is bearish; silver is shown only.

    `info` is keyed like `view` (E48)."""
    w = p.window_minutes
    info = info or {}

    def move(
        name: str, label: str, key: str, full_pct: float, *, scored: bool = True
    ) -> IndicatorResult:
        """One series' vote over the window, signed for the index: a rise reads bearish."""
        return macro_move(
            name,
            label,
            view.get(key),
            sign=-1,
            full_pct=full_pct,
            window=w,
            scored=scored,
            info=info.get(key),
        )

    return [
        move("usd_inr", "USD/INR", "usdinr", p.usdinr_full_pct),
        move("crude", "Crude", "crude", p.crude_full_pct),
        move("gold", "Gold", "gold", p.gold_full_pct),
        move("silver", "Silver", "silver", 1.0, scored=False),
    ]


def bullion_macro_indicators(
    view: Mapping[str, MacroSeries],
    p: MacroParams,
    info: Mapping[str, EvidenceInfo] | None = None,
) -> list[IndicatorResult]:
    """For the metals: a weakening rupee is bullish."""
    return [
        macro_move(
            "usd_inr",
            "USD/INR",
            view.get("usdinr"),
            sign=1,
            full_pct=p.usdinr_full_pct,
            window=p.window_minutes,
            info=(info or {}).get("usdinr"),
        ),
    ]
