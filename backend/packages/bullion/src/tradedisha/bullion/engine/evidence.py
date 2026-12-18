"""A metal's evidence rows (E48): its candles and per-minute book, the other metal's
candles, and its MCX options. Spec §25."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from tradedisha.bullion.indicators.futures import MinuteBook
from tradedisha.bullion.market.chain import MetalChain
from tradedisha.core.engine.evidence import UPSTOX, candle_info
from tradedisha.core.indicators import EvidenceInfo
from tradedisha.core.market.candles import Candle


def bullion_infos(
    symbol: str,
    candles: Sequence[Candle],
    book: Sequence[MinuteBook],
    hours: str,
    last_tick_ts: int | None,
) -> dict[str, EvidenceInfo]:
    """A metal's own rows: trend and traded volume on its candles, OI and the book on its
    per-minute readings."""
    trend = candle_info(f"{symbol}, 1-minute candles · {UPSTOX}", hours, candles)
    trend = replace(trend, last_tick_ts=last_tick_ts)
    book_info = EvidenceInfo(
        f"{symbol}, open interest and order book at each minute's end · {UPSTOX}",
        hours,
        book[0].minute_ts if book else None,
        book[-1].minute_ts if book else None,
        last_tick_ts,
    )
    return {
        "ema_cross": trend,
        "vwap_position": replace(
            trend, source=f"{symbol}, today's VWAP from 1-minute candles · {UPSTOX}"
        ),
        "supertrend": trend,
        "net_volume": replace(
            trend, source=f"{symbol}, buyer- and seller-initiated volume per minute · {UPSTOX}"
        ),
        "futures_oi": book_info,
        "book_imbalance": book_info,
    }


def peer_info(symbol: str, candles: Sequence[Candle], hours: str) -> EvidenceInfo:
    """The other metal's trend votes, read on its own candles."""
    return candle_info(f"{symbol}, its trend on 1-minute candles · {UPSTOX}", hours, candles)


def option_info(chain: MetalChain, upto_minute_ts: int, hours: str) -> EvidenceInfo:
    """A metal's MCX options (E53): the series, the strikes read and the minutes kept."""
    series = chain.series
    if series is None:
        return EvidenceInfo(f"{chain.metal} options: no series loaded · {UPSTOX}", hours)
    source = f"{chain.metal} options expiring {series.expiry:%d/%m/%Y}"
    if chain.window:
        lo, hi = chain.window[0].strike, chain.window[-1].strike
        source += f", strikes {lo:,.0f} to {hi:,.0f}"
        price = chain.price
        if price is not None:
            atm = min(chain.window, key=lambda p: abs(p.strike - price)).strike
            source += f" around ATM {atm:,.0f}"
    minutes = [m.minute_ts for m in chain.history(upto_minute_ts)]
    return EvidenceInfo(
        f"{source} · {UPSTOX}",
        hours,
        minutes[0] if minutes else None,
        minutes[-1] if minutes else None,
        chain.last_tick_ts,
    )
