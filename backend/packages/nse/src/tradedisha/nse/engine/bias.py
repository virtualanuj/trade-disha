"""Runs all indicators at each spot-candle close and publishes the bias. Spec §19.

Reads the active NseParams at the start of each evaluation, so a config reload takes
effect at the next minute close, never mid-computation.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable

from tradedisha.core.engine.aggregator import aggregate
from tradedisha.core.engine.bias_common import (
    BiasComputed,
    BiasMinute,
    BiasStore,
    OverlayPoint,
    compute_overlays,
)
from tradedisha.core.engine.evidence import with_info
from tradedisha.core.indicators import IndicatorResult
from tradedisha.core.indicators.trend import ema_cross, supertrend_vote, vwap_position
from tradedisha.core.instruments.models import ResolvedIndex
from tradedisha.core.market.candles import Candle, CandleBuilder
from tradedisha.core.parameters.model import switched_off
from tradedisha.nse.engine.evidence import index_infos
from tradedisha.nse.indicators.oi import max_pain_drift, oi_change_atm, pcr_vote
from tradedisha.nse.indicators.premium import iv_change, premium_confirmation, premium_momentum
from tradedisha.nse.market.chain import ChainState
from tradedisha.nse.parameters import NseParams, effective_group_weights

log = logging.getLogger(__name__)


def run_indicators(
    spot: list[Candle],
    fut: list[Candle],
    fut_vwap: float | None,
    chain: ChainState,
    p: NseParams,
) -> list[IndicatorResult]:
    """An index's trend, OI and premium votes at a minute close (spec §19.1 to §19.3); the
    macro group is added by the engine."""
    fut_close = fut[-1].close if fut else None
    return [
        ema_cross(spot, p.trend),
        vwap_position(fut_close, fut_vwap, p.trend),
        supertrend_vote(spot, p.trend),
        pcr_vote(chain, p.oi),
        oi_change_atm(chain, p.oi),
        max_pain_drift(chain, p.oi),
        premium_momentum(chain, p.premium),
        iv_change(chain, p.premium),
        premium_confirmation(chain, p.premium),
    ]


class BiasEngine:
    """The index bias: every indicator at each spot candle's close, aggregated, stored and
    published through `on_bias`. Keeps each index's latest bias and its chart overlays."""

    def __init__(
        self,
        *,
        candles: CandleBuilder,
        chains: dict[str, ChainState],
        resolved: dict[str, ResolvedIndex],
        params: Callable[[], NseParams],
        conn: sqlite3.Connection,
        on_bias: Callable[[BiasComputed], None] | None = None,
        macro: Callable[[str, int], list[IndicatorResult]] | None = None,
        hours: str = "",
    ) -> None:
        """Subscribes to `candles`: only a spot key's close starts an evaluation."""
        self._candles = candles
        self._hours = hours  # NSE's session, shown with the evidence
        self._macro = macro  # an index's macro group for a minute (spec §15.2); none without data
        self._chains = chains
        self._resolved = resolved
        self._params = params
        self._store = BiasStore(conn)
        self._on_bias = on_bias
        self.latest: dict[str, BiasComputed] = {}
        self.overlays: dict[str, list[OverlayPoint]] = {i: [] for i in resolved}
        self.evaluations = 0
        self._spot_keys = {r.spot.instrument_key: i for i, r in resolved.items()}
        candles.on_close(self._on_candle_close)

    def _on_candle_close(self, c: Candle) -> None:
        """Evaluate the index whose spot closed a minute. A failure is logged and goes no
        further, so one bad minute never stops the candle builder's other listeners."""
        index = self._spot_keys.get(c.key)
        if index is None:
            return
        try:
            self.evaluate(index, c.minute_ts)
        except Exception:
            log.exception("bias evaluation failed for %s", index)

    def evaluate(self, index: str, minute_ts: int) -> BiasComputed:
        """Compute, store and publish an index's bias for the minute starting `minute_ts`,
        under the parameters in force now."""
        p = self._params()
        r = self._resolved[index]
        spot = self._candles.closed(r.spot.instrument_key)
        # the future by time, not as its bars stand: the spot's tick ends the minute, often
        # before the future's own next tick has closed its bar of it (spec §19.1)
        fut = self._candles.upto(r.future.instrument_key, minute_ts)
        fut_vwap = self._candles.vwap(r.future.instrument_key, upto=minute_ts)
        chain = self._chains[index]
        results = run_indicators(spot, fut, fut_vwap, chain, p)
        if self._macro is not None:
            results += self._macro(index, minute_ts)
        results = with_info(results, index_infos(r, spot, fut, chain, self._hours))
        bias = aggregate(
            results,
            weights=effective_group_weights(p, r.is_expiry_day),
            neutral_band=p.bias.neutral_band,
            is_expiry_day=r.is_expiry_day,
            off=switched_off(p.factors),  # switched off in Config
        )
        overlay = compute_overlays(spot, fut_vwap, p.trend)
        out = BiasComputed(index, minute_ts, bias, overlay)
        self.latest[index] = out
        self.overlays[index].append(overlay)
        # a day's NSE session is 375 minutes, so 400 keeps the whole day
        if len(self.overlays[index]) > 400:
            del self.overlays[index][: len(self.overlays[index]) - 400]
        self._store.write(index, minute_ts, bias)
        self.evaluations += 1
        if self._on_bias:
            self._on_bias(out)
        return out

    def warm(self, index: str) -> int:
        """After candles are backfilled: rebuild the chart overlays for those minutes.

        No bias is computed or stored for the past; only the EMA and supertrend lines,
        so the chart is not blank before the first live minute. VWAP history is not known.
        """
        p = self._params()
        spot = self._candles.closed(self._resolved[index].spot.instrument_key)[-400:]
        self.overlays[index] = [
            compute_overlays(spot[: i + 1], None, p.trend) for i in range(len(spot))
        ]
        return len(spot)

    def redraw(self, index: str, from_minute_ts: int) -> int:
        """After a gap's minutes are repaired: draw the lines again from that minute
        on, each point keeping the VWAP it had. Returns how many points were redrawn."""
        points = self.overlays.get(index)
        if not points:
            return 0
        p = self._params()
        spot = self._candles.closed(self._resolved[index].spot.instrument_key)
        n = 0
        for j, old in enumerate(points):
            if old.minute_ts < from_minute_ts:
                continue
            upto = [c for c in spot if c.minute_ts <= old.minute_ts]
            if upto and upto[-1].minute_ts == old.minute_ts:
                points[j] = compute_overlays(upto, old.vwap, p.trend)
                n += 1
        return n

    def history(self, index: str, start_ms: int, end_ms: int) -> list[BiasMinute]:
        return self._store.read_day(index, start_ms, end_ms)
