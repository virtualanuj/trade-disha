"""Macro group: the rupee, crude oil and gold. Spec §8.6.

Each instrument scores its own move over `macro.window_minutes` of 1-minute closes,
`sign * clamp(change% / full%)`. For the indices a weakening rupee, rising crude and rising
gold (risk-off) are bearish; silver is shown but never scored. For bullion a weakening
rupee is bullish (MCX price = world price * USD/INR). The US read of the dollar (UUP) is
in `us_bullion_indicators`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from tradedisha.indicators import EvidenceInfo, IndicatorResult, clamp, warming
from tradedisha.parameters.model import Macro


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
    p: Macro,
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


def peer_metal(metal: str, trend: Sequence[IndicatorResult]) -> IndicatorResult:
    """The other metal's trend (the mean of its `ok` trend votes) as evidence for this one.

    Gold and silver usually move together, so one confirms the other, and a split
    softens the bias. Its own trend votes, not its bias, so neither metal reads itself.
    """
    ok = [r for r in trend if r.quality == "ok"]
    if not ok:
        return IndicatorResult("peer_metal", "macro", 0.0, f"{metal} trend warming up", "warming")
    score = sum(r.score for r in ok) / len(ok)
    return IndicatorResult(
        "peer_metal",
        "macro",
        score,
        f"{metal} trend {score:+.2f}",
        value={"score": score, "votes": float(len(ok))},
    )


def bullion_macro_indicators(
    view: Mapping[str, MacroSeries],
    p: Macro,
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


def us_bullion_indicators(
    metal: MacroSeries | None,
    symbol: str,
    dollar: MacroSeries | None,
    p: Macro,
    *,
    real_yield: MacroSeries | None = None,
    miners: MacroSeries | None = None,
    miners_symbol: str = "miners",
    info: Mapping[str, EvidenceInfo] | None = None,
) -> list[IndicatorResult]:
    """The US read of a metal (E30, E31).

    `metal` is the metal's ETF (GLD for gold, SLV for silver; `symbol` names it), rising is
    bullish; `dollar` UUP, rising is bearish; `real_yield` TIP, rising (real yields falling)
    is bullish; `miners` the metal's miners (GDX, SIL), rising is bullish. They trade only in
    US hours; outside them the price is not fresh, so each warms. `info` is keyed metal,
    dollar, real_yield and miners (E48).
    """
    w = p.us_window_minutes
    info = info or {}
    return [
        macro_move(
            "us_metal",
            f"US {symbol}",
            metal,
            sign=1,
            full_pct=p.us_metal_full_pct,
            window=w,
            info=info.get("metal"),
        ),
        macro_move(
            "us_dollar",
            "US dollar (UUP)",
            dollar,
            sign=-1,
            full_pct=p.us_dollar_full_pct,
            window=w,
            info=info.get("dollar"),
        ),
        macro_move(
            "us_real_yield",
            "US real yields (TIP)",
            real_yield,
            sign=1,
            full_pct=p.us_real_yield_full_pct,
            window=w,
            info=info.get("real_yield"),
        ),
        macro_move(
            "us_miners",
            f"US miners ({miners_symbol})",
            miners,
            sign=1,
            full_pct=p.us_miners_full_pct,
            window=w,
            info=info.get("miners"),
        ),
    ]


def world_bullion_indicators(
    metal: MacroSeries | None,
    symbol: str,
    p: Macro,
    *,
    info: EvidenceInfo | None = None,
) -> list[IndicatorResult]:
    """The world spot price of a metal (E65): XAUUSD for gold, XAGUSD for silver, from
    cTrader. Rising is bullish. Spot trades about 23 hours a day, so unlike the US ETFs it
    has a say through most of the MCX session. Measured over the US window."""
    return [
        macro_move(
            "world_metal",
            f"Spot {symbol}",
            metal,
            sign=1,
            full_pct=p.world_metal_full_pct,
            window=p.us_window_minutes,
            info=info,
        )
    ]
