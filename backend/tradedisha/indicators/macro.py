"""Macro group: the dollar, the rupee, crude oil and gold. Spec §8.6.

Each instrument scores its own move over `macro.window_minutes` of 1-minute closes,
`sign * clamp(change% / full%)`. For the indices a rising dollar, a weakening rupee, rising
crude and rising gold (risk-off) are bearish; silver is shown but never scored. For bullion
a rising dollar is bearish and a weakening rupee bullish (MCX price = world price * USD/INR).

There is no dollar index on Upstox, so it is rebuilt from NSE's currency futures: the
dollar against the euro, yen and pound (the real DXY's three biggest weights, 83 % of it)
through their rupee rates. Only its % change is used, so its level does not matter.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from tradedisha.indicators import EvidenceInfo, IndicatorResult, clamp, warming
from tradedisha.parameters.model import Macro

# The real DXY's weights for the currencies NSE trades against the rupee.
DXY_EUR, DXY_JPY, DXY_GBP = 0.576, 0.136, 0.119
_DXY_TOTAL = DXY_EUR + DXY_JPY + DXY_GBP


@dataclass(frozen=True)
class MacroSeries:
    """One instrument's 1-minute closes up to the minute evaluated, oldest first."""

    closes: tuple[float, ...]
    fresh: bool  # its last tick is recent enough to count


def dollar_index_proxy(usdinr: float, eurinr: float, gbpinr: float, jpyinr: float) -> float:
    """The dollar against the euro, yen and pound, from rupee rates. JPYINR is per 100 yen."""
    eurusd = eurinr / usdinr
    gbpusd = gbpinr / usdinr
    usdjpy = usdinr / (jpyinr / 100)
    return float(
        eurusd ** (-DXY_EUR / _DXY_TOTAL)
        * usdjpy ** (DXY_JPY / _DXY_TOTAL)
        * gbpusd ** (-DXY_GBP / _DXY_TOTAL)
    )


def align_closes(series: Sequence[Sequence[tuple[int, float]]]) -> list[tuple[float, ...]]:
    """Per-minute closes of several instruments side by side, from the first minute all have.

    Each input is (minute_ts, close) in time order. A minute one of them did not trade
    carries its last close forward.
    """
    if not series or any(not s for s in series):
        return []
    start = max(s[0][0] for s in series)
    minutes = sorted({m for s in series for m, _ in s if m >= start})
    by_minute = [dict(s) for s in series]
    last = [
        next(c for m, c in reversed(s) if m <= start) for s in series
    ]  # the close in force at `start`
    out: list[tuple[float, ...]] = []
    for m in minutes:
        last = [d.get(m, prev) for d, prev in zip(by_minute, last, strict=True)]
        out.append(tuple(last))
    return out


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
    """For NIFTY and BANK NIFTY: everything rising is bearish; silver is shown only.

    `info` is keyed like `view` (E48)."""
    w = p.window_minutes
    info = info or {}

    def move(
        name: str, label: str, key: str, full_pct: float, *, scored: bool = True
    ) -> IndicatorResult:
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
        move("dollar_index", "Dollar", "dollar", p.dollar_full_pct),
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
    """For GOLD and SILVER: a rising dollar is bearish, a weakening rupee bullish."""
    w = p.window_minutes
    info = info or {}
    return [
        macro_move(
            "dollar_index",
            "Dollar",
            view.get("dollar"),
            sign=-1,
            full_pct=p.dollar_full_pct,
            window=w,
            info=info.get("dollar"),
        ),
        macro_move(
            "usd_inr",
            "USD/INR",
            view.get("usdinr"),
            sign=1,
            full_pct=p.usdinr_full_pct,
            window=w,
            info=info.get("usdinr"),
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
