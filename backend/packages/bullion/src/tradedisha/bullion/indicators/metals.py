"""The metals' cross-market votes: the other metal's trend, and the world spot price.
Spec §16.2, §25.

Bullion's own evidence; the series maths and `macro_move` come from the macro group.
"""

from __future__ import annotations

from collections.abc import Sequence

from tradedisha.bullion.parameters import Bullion
from tradedisha.core.indicators import EvidenceInfo, IndicatorResult
from tradedisha.macro.indicators.votes import MacroSeries, macro_move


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


def world_bullion_indicators(
    metal: MacroSeries | None,
    symbol: str,
    p: Bullion,
    *,
    info: EvidenceInfo | None = None,
    kind: str = "Spot",
) -> list[IndicatorResult]:
    """The world spot price of a metal (E65): XAUUSD for gold, XAGUSD for silver, from
    cTrader; or, when `bullion.world_price` says so, its world future (`kind`; E98). Rising
    is bullish. Spot trades about 23 hours a day, so it has a say through most of the MCX
    session. Measured over `world_window_minutes`."""
    return [
        macro_move(
            "world_metal",
            f"{kind} {symbol}",
            metal,
            sign=1,
            full_pct=p.world_metal_full_pct,
            window=p.world_window_minutes,
            info=info,
        )
    ]
