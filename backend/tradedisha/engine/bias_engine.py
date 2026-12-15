"""Runs all indicators at each spot-candle close and publishes the bias. Spec §8.

Reads the active ParameterSet at the start of each evaluation, so a config reload takes
effect at the next minute close, never mid-computation.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Callable
from dataclasses import asdict, dataclass

from tradedisha.engine.aggregator import Bias, aggregate
from tradedisha.engine.evidence import index_infos, with_info
from tradedisha.indicators import IndicatorResult
from tradedisha.indicators.oi import max_pain_drift, oi_change_atm, pcr_vote
from tradedisha.indicators.premium import iv_change, premium_confirmation, premium_momentum
from tradedisha.indicators.series import ema, supertrend
from tradedisha.indicators.trend import ema_cross, supertrend_vote, vwap_position
from tradedisha.instruments.models import ResolvedIndex
from tradedisha.market.candles import Candle, CandleBuilder
from tradedisha.market.chain import ChainState
from tradedisha.parameters.model import ParameterSet

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class BiasComputed:
    index: str
    minute_ts: int
    bias: Bias
    overlays: OverlayPoint


@dataclass(frozen=True)
class OverlayPoint:
    """The chart's indicator lines at one minute close; None (or a 0 direction) while
    there are too few candles. `vwap` is the future's day VWAP, drawn on the spot chart."""

    minute_ts: int
    ema_fast: float | None
    ema_slow: float | None
    vwap: float | None
    supertrend: float | None
    supertrend_dir: int


def breakdown_json(b: Bias) -> str:
    """The bias's full evidence, compact, for `breakdown_json` in `bias_minutes`."""
    return json.dumps(
        {
            "group_scores": b.group_scores,
            "group_weights": b.group_weights,
            "is_expiry_day": b.is_expiry_day,
            "indicators": [
                {
                    **asdict(c.result),
                    "weight": c.weight,
                    "contribution": c.contribution,
                    "enabled": c.enabled,
                }
                for c in b.contributions
            ],
        },
        separators=(",", ":"),
    )


class BiasStore:
    """`bias_minutes`: one row per market and minute, shared by the index and bullion
    engines (a metal's name is its `idx`)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def write(self, index: str, minute_ts: int, b: Bias) -> None:
        """Store a minute's bias; a re-evaluated minute replaces the earlier row."""
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO bias_minutes (idx, minute_ts, bias, label, strength,"
                " breakdown_json) VALUES (?,?,?,?,?,?)",
                (index, minute_ts, b.bias, b.label, b.strength, breakdown_json(b)),
            )

    def read_day(self, index: str, start_ms: int, end_ms: int) -> list[sqlite3.Row]:
        """The bias history in [start_ms, end_ms), oldest first, without the breakdown."""
        return list(
            self._conn.execute(
                "SELECT minute_ts, bias, label, strength FROM bias_minutes"
                " WHERE idx = ? AND minute_ts >= ? AND minute_ts < ? ORDER BY minute_ts",
                (index, start_ms, end_ms),
            )
        )


def compute_overlays(spot: list[Candle], fut_vwap: float | None, p: ParameterSet) -> OverlayPoint:
    """The lines as of the last candle in `spot`, with the same periods as the trend votes."""
    closes = [c.close for c in spot]
    ef = ema(closes, p.trend.ema_fast)[-1] if closes else None
    es = ema(closes, p.trend.ema_slow)[-1] if closes else None
    st_line: float | None = None
    st_dir = 0
    if len(spot) >= p.trend.supertrend_period + 1:
        line, direction = supertrend(spot, p.trend.supertrend_period, p.trend.supertrend_mult)
        st_line, st_dir = line[-1], direction[-1]
    return OverlayPoint(spot[-1].minute_ts if spot else 0, ef, es, fut_vwap, st_line, st_dir)


def run_indicators(
    spot: list[Candle],
    fut: list[Candle],
    fut_vwap: float | None,
    chain: ChainState,
    p: ParameterSet,
) -> list[IndicatorResult]:
    """An index's trend, OI and premium votes at a minute close (spec §8.1-8.3); the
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
        params: Callable[[], ParameterSet],
        conn: sqlite3.Connection,
        on_bias: Callable[[BiasComputed], None] | None = None,
        macro: Callable[[str, int], list[IndicatorResult]] | None = None,
        hours: str = "",
    ) -> None:
        """Subscribes to `candles`: only a spot key's close starts an evaluation."""
        self._candles = candles
        self._hours = hours  # NSE's session, shown with the evidence (E48)
        self._macro = macro  # an index's macro group for a minute (spec §8.6); none without data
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
        fut = self._candles.closed(r.future.instrument_key)
        fut_vwap = self._candles.vwap(r.future.instrument_key)
        chain = self._chains[index]
        results = run_indicators(spot, fut, fut_vwap, chain, p)
        if self._macro is not None:
            results += self._macro(index, minute_ts)
        results = with_info(results, index_infos(r, spot, fut, chain, self._hours))
        off = p.factors.off_for(index)  # switched off in Config (E16)
        bias = aggregate(results, p, is_expiry_day=r.is_expiry_day, off=off)
        overlay = compute_overlays(spot, fut_vwap, p)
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
        self.overlays[index] = [compute_overlays(spot[: i + 1], None, p) for i in range(len(spot))]
        return len(spot)

    def redraw(self, index: str, from_minute_ts: int) -> int:
        """After a gap's minutes are repaired (E69): draw the lines again from that minute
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
                points[j] = compute_overlays(upto, old.vwap, p)
                n += 1
        return n

    def history(self, index: str, start_ms: int, end_ms: int) -> list[sqlite3.Row]:
        return self._store.read_day(index, start_ms, end_ms)
