"""The trades summary: hits, averages and totals over closed paper trades (spec §28)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from tradedisha.core.engine.signal_common import OPTION_DIRECTIONS
from tradedisha.trade.paper_trade import PaperTrade

# -- the trades summary -------------------------------------------------------------


@dataclass(frozen=True)
class TradeStats:
    """The trades summary for one scope, over closed trades; money in rupees, net of cost."""

    scope: str  # "overall" (index options), an index, "bullion", a metal, or "manual"
    trades: int
    hits: int
    hit_rate: float | None  # share of closed trades with net > 0
    avg_win: float | None
    avg_loss: float | None
    net_total: float
    gross_total: float
    avg_duration_s: float | None
    by_reason: dict[str, int]
    non_live_fills: int


def _stats(scope: str, closed: list[PaperTrade]) -> TradeStats:
    """A scope's figures over `closed`; a break-even trade counts as a loss. The averages
    and hit rate are None with no trades to average."""
    nets = [t.net or 0.0 for t in closed]
    wins = [n for n in nets if n > 0]
    losses = [n for n in nets if n <= 0]
    durations = [(t.exit_ts or t.entry_ts) - t.entry_ts for t in closed]
    by_reason: dict[str, int] = {}
    for t in closed:
        key = t.exit_reason or "UNKNOWN"
        by_reason[key] = by_reason.get(key, 0) + 1
    n = len(closed)
    return TradeStats(
        scope=scope,
        trades=n,
        hits=len(wins),
        hit_rate=round(len(wins) / n, 4) if n else None,
        avg_win=round(sum(wins) / len(wins), 2) if wins else None,
        avg_loss=round(sum(losses) / len(losses), 2) if losses else None,
        net_total=round(sum(nets), 2),
        gross_total=round(sum(t.gross or 0.0 for t in closed), 2),
        avg_duration_s=round(sum(durations) / n / 1000, 1) if n else None,
        by_reason=by_reason,
        non_live_fills=sum(1 for t in closed if t.exit_fill_quality != "live"),
    )


def trade_stats(trades: Iterable[PaperTrade]) -> list[TradeStats]:
    """Overall (index options only) first, then one entry per index; then, when there are
    bullion trades, a `bullion` total and one entry per metal; last, when there are any,
    `manual`: every trade opened by hand, kept out of the others so they measure the
    signals alone. Only closed trades count. An option or a future is told by its
    direction, so the trades of a market this app does not load count where they belong."""
    closed = [t for t in trades if not t.is_open]
    manual = [t for t in closed if t.is_manual]
    signalled = [t for t in closed if not t.is_manual]
    options = [t for t in signalled if t.direction in OPTION_DIRECTIONS]
    bullion = [t for t in signalled if t.direction not in OPTION_DIRECTIONS]
    out = [_stats("overall", options)]
    for index in sorted({t.index for t in options}):
        out.append(_stats(index, [t for t in options if t.index == index]))
    if bullion:
        out.append(_stats("bullion", bullion))
        for metal in sorted({t.index for t in bullion}):
            out.append(_stats(metal, [t for t in bullion if t.index == metal]))
    if manual:
        out.append(_stats("manual", manual))
    return out
