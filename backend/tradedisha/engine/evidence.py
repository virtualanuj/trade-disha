"""Where each evidence row's data comes from, and what of it there was (E48). Spec §8.

The engines know the instruments and the series each indicator read, so they attach an
`EvidenceInfo` to every result that did not bring its own (the macro and US rows bring
theirs from the session, which knows those contracts). Stored with the bias, shown on hover.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from tradedisha.indicators import EvidenceInfo, IndicatorResult
from tradedisha.indicators.futures import MinuteBook
from tradedisha.instruments.models import ResolvedIndex
from tradedisha.market.bullion_chain import MetalChain
from tradedisha.market.candles import Candle
from tradedisha.market.chain import ChainState

UPSTOX = "Upstox market feed"
TREND = ("ema_cross", "supertrend")
CHAIN = (
    "pcr",
    "oi_change_atm",
    "max_pain_drift",
    "premium_momentum",
    "iv_change",
    "premium_confirmation",
)


def candle_info(source: str, hours: str, candles: Sequence[Candle]) -> EvidenceInfo:
    """A reading over 1-minute candles: their first and last minute."""
    if not candles:
        return EvidenceInfo(source, hours)
    return EvidenceInfo(source, hours, candles[0].minute_ts, candles[-1].minute_ts)


def with_info(
    results: Sequence[IndicatorResult], infos: Mapping[str, EvidenceInfo]
) -> list[IndicatorResult]:
    """Each result with its info: its own if it brought one, else the engine's by name."""
    return [
        r if r.info is not None or r.name not in infos else replace(r, info=infos[r.name])
        for r in results
    ]


def index_infos(
    r: ResolvedIndex,
    spot: Sequence[Candle],
    fut: Sequence[Candle],
    chain: ChainState,
    hours: str,
) -> dict[str, EvidenceInfo]:
    """The index's own rows: spot trend, the future's VWAP, and the option chain."""
    spot_info = candle_info(
        f"{r.spot.trading_symbol} spot, 1-minute candles · {UPSTOX}", hours, spot
    )
    out = dict.fromkeys(TREND, spot_info)
    out["vwap_position"] = candle_info(
        f"{r.future.trading_symbol}, today's VWAP from 1-minute candles · {UPSTOX}", hours, fut
    )
    minutes = [s.minute_ts for s in chain.history]
    chain_info = EvidenceInfo(
        f"{r.index} options expiring {chain.expiry:%d/%m/%Y}, strikes around ATM"
        f" {chain.atm:g} · {UPSTOX}",
        hours,
        minutes[0] if minutes else None,
        minutes[-1] if minutes else None,
        chain.updated_ts,
    )
    out.update(dict.fromkeys(CHAIN, chain_info))
    return out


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
