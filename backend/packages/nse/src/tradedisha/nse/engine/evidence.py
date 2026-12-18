"""The index's evidence rows (E48): where its spot trend, the future's VWAP and the option
chain votes come from. Spec §7.1."""

from __future__ import annotations

from collections.abc import Sequence

from tradedisha.core.engine.evidence import UPSTOX, candle_info
from tradedisha.core.indicators import EvidenceInfo
from tradedisha.core.instruments.models import ResolvedIndex
from tradedisha.core.market.candles import Candle
from tradedisha.nse.market.chain import ChainState

TREND = ("ema_cross", "supertrend")
CHAIN = (
    "pcr",
    "oi_change_atm",
    "max_pain_drift",
    "premium_momentum",
    "iv_change",
    "premium_confirmation",
)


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
