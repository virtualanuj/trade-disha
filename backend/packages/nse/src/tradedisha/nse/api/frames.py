"""NSE's frames on the main socket (spec §10.2): `tick`, `chain`, `candle`, `flow` and
`stats`, and its part of `hello` (instruments, prices, chains, candles, flow, stats)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from tradedisha.core.api.analysis import candle_out
from tradedisha.core.api.frames import FrameSource, Throttle
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.events import WindowChanged
from tradedisha.core.market.candles import Candle
from tradedisha.nse.api.candles import candles_response
from tradedisha.nse.api.chain import chain_out
from tradedisha.nse.api.instruments import resolved_out
from tradedisha.nse.api.signals import flow_out, flow_readings
from tradedisha.nse.api.stats import all_stats
from tradedisha.nse.market.flow import FlowReading
from tradedisha.nse.market.part import NseMarket
from tradedisha.nse.market.stats import STRIP_QUOTES

if TYPE_CHECKING:
    from tradedisha.core.api.ws import WsHub
    from tradedisha.core.engine.bias_common import BiasComputed
    from tradedisha.core.feed.bus import StampedTick
    from tradedisha.core.market.session import Session

HELLO_MINUTES = 400  # of each index's candles in `hello`
STRIP_KEYS = frozenset(k for _, k in STRIP_QUOTES)  # SENSEX: the `quotes` frame


class NseFrames(FrameSource):
    """NSE's part of `/ws`: index prices, the option chain, candles, day statistics and order flow.
    Ticks only mark a frame due; `push` sends it."""

    def __init__(self, hub: WsHub) -> None:
        super().__init__(hub)
        self._dirty: dict[str, int] = {}  # index -> t_in of newest price tick since last push
        self._chain_dirty: dict[str, int] = {}  # index -> t_in of newest option tick
        self._flow_pending: dict[str, FlowReading] = {}
        self._last_push: dict[str, float] = {}
        self._last_chain_push: dict[str, float] = {}
        self._last_stats: dict[str, str] = {}
        hub.state.events.subscribe(WindowChanged, self._on_window)

    def _nse(self) -> NseMarket | None:
        return NseMarket.of(self.hub.state.session)

    def attach(self, session: Session) -> None:
        nse = NseMarket.of(session)
        if nse is not None:
            nse.candle_listeners.append(self._on_candle)
            nse.flow_listeners.append(self._on_flow)

    # -- inbound ----------------------------------------------------------------------

    def _index_for(self, key: str) -> str | None:
        nse = self._nse()
        for r in nse.resolved.values() if nse is not None else ():
            if key in (r.spot.instrument_key, r.future.instrument_key):
                return r.index
        return None

    def on_tick(self, st: StampedTick) -> bool:
        """SENSEX makes the `quotes` frame due, an index's spot or future its `tick`, an
        option in its window its `chain`. VIX and the sectors reach the page in `stats`,
        checked each second."""
        if st.tick.key in STRIP_KEYS:
            self.hub.quotes_due(st.t_in)
            return True
        index = self._index_for(st.tick.key)
        if index is not None:
            self._dirty[index] = st.t_in
            return True
        nse = self._nse()
        mgr = nse.chains if nse is not None else None
        if mgr is not None:
            for idx, chain in mgr.chains.items():
                if st.tick.key in chain.key_set:
                    self._chain_dirty[idx] = st.t_in
                    return True
        return False

    def _on_candle(self, c: Candle) -> None:
        """An index's spot or future 1-minute candle closed: a `candle` frame next pass."""
        nse = self._nse()
        index = self._index_for(c.key)
        if nse is None or index is None:
            return
        r = nse.resolved[index]
        role = "spot" if c.key == r.spot.instrument_key else "fut"
        payload = {"index": index, "role": role, "candle": candle_out(c).model_dump()}
        self.hub.immediate(self.hub.frame("candle", payload, t_src=c.minute_ts, t_in=None))

    def _on_flow(self, r: FlowReading) -> None:
        """About one a second per index; the newest replaces any not yet sent."""
        self._flow_pending[r.index] = r

    def _on_window(self, ev: WindowChanged) -> None:
        self._chain_dirty[ev.index] = epoch_ms_now()

    # -- outbound ---------------------------------------------------------------------

    def _prices_payload(self, index: str) -> dict[str, object] | None:
        """None for an index the session does not have (one queued before a new day's
        session replaced the old)."""
        nse = self._nse()
        r = nse.resolved.get(index) if nse is not None else None
        if r is None:
            return None
        p = self.hub.state.session.prices
        sk, fk = r.spot.instrument_key, r.future.instrument_key
        return {
            "index": index,
            "spot_ltp": p.ltp.get(sk),
            "spot_ts": p.ts.get(sk),
            "fut_ltp": p.ltp.get(fk),
            "fut_ts": p.ts.get(fk),
        }

    def push(self, th: Throttle, now: int) -> None:
        self._push_prices(th, now)
        self._push_chains(th, now)
        # flow: unthrottled, but only the newest reading per index since the last pass
        if self._flow_pending:
            pending, self._flow_pending = self._flow_pending, {}
            for r in pending.values():
                payload = flow_out(self.hub.state, r).model_dump()
                self.hub.broadcast(self.hub.frame("flow", payload, t_src=r.ts, t_in=None))

    def _push_prices(self, th: Throttle, now: int) -> None:
        """A `tick` frame per index whose prices moved, at most `ws_tick_hz` a second."""
        for index in list(self._dirty):
            if now - self._last_push.get(index, 0.0) < th.tick_ms:
                continue
            t_in = self._dirty.pop(index)
            self._last_push[index] = now
            payload = self._prices_payload(index)
            if payload is None:
                continue
            stamps = [v for v in (payload["spot_ts"], payload["fut_ts"]) if isinstance(v, int)]
            frame = self.hub.frame("tick", payload, t_src=max(stamps, default=None), t_in=t_in)
            self.hub.broadcast(frame)
            self.hub.state.latency.record("in_to_out", epoch_ms_now() - t_in)

    def _push_chains(self, th: Throttle, now: int) -> None:
        """A `chain` frame per index whose options moved, at most `ws_chain_hz` a second."""
        nse = self._nse()
        mgr = nse.chains if nse is not None else None
        for index in list(self._chain_dirty):
            if mgr is None or now - self._last_chain_push.get(index, 0.0) < th.chain_ms:
                continue
            t_in = self._chain_dirty.pop(index)
            self._last_chain_push[index] = now
            chain = mgr.chains.get(index)
            if chain is None:  # an index of a session since replaced
                continue
            payload = chain_out(chain).model_dump()
            frame = self.hub.frame("chain", payload, t_src=chain.updated_ts, t_in=t_in)
            self.hub.broadcast(frame)

    def every_second(self) -> None:
        """Each index's details, when they moved."""
        for st in all_stats(self.hub.state):
            body = st.model_dump()
            fingerprint = json.dumps(body, sort_keys=True)
            if self._last_stats.get(st.index) != fingerprint:
                self._last_stats[st.index] = fingerprint
                self.hub.broadcast(self.hub.frame("stats", body, t_src=None, t_in=None))

    def hello(self) -> dict[str, object]:
        s = self.hub.state
        nse = self._nse()
        resolved = nse.resolved if nse is not None else {}
        chains = dict(nse.chains.chains) if nse is not None and nse.chains else {}
        return {
            "instruments": [resolved_out(r).model_dump() for r in resolved.values()],
            "prices": [p for i in resolved if (p := self._prices_payload(i))],
            "chains": [chain_out(c).model_dump() for c in chains.values()],
            "candles": [
                candles_response(s, nse, i, HELLO_MINUTES).model_dump()
                for i in resolved
                if nse is not None
            ],
            "flow": [f.model_dump() for f in flow_readings(s)],
            "stats": [x.model_dump() for x in all_stats(s)],
        }

    def latest_bias(self) -> list[BiasComputed]:
        nse = self._nse()
        engine = nse.bias if nse is not None else None
        return list(engine.latest.values()) if engine else []

    def drop_pending(self) -> None:
        self._dirty.clear()
        self._chain_dirty.clear()
        self._flow_pending.clear()
