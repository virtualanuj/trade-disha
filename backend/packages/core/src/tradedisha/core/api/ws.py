"""WebSocket push: `hello` snapshot on connect, then the frames of spec §12.2 (prices, chains,
candles, bias, signals, trades, the bank, bullion, charts, health, parameters, headlines).

Every frame carries t_src (exchange ts of the newest data in it), t_in (backend ingest of
that data) and t_out (send time) so the browser can compute per-hop latency.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from tradedisha.bullion.api.chain import all_bullion_chains
from tradedisha.bullion.api.snapshot import all_bullion_candles, bullion_out, vwap_overlays
from tradedisha.core.api.analysis import (
    bias_out,
    candle_out,
    candles_response,
    overlay_out,
    parameters_out,
)
from tradedisha.core.api.health import build_health
from tradedisha.core.api.news import news_out
from tradedisha.core.api.paper import bank_out, open_trades, today_trades, trade_out
from tradedisha.core.api.signals import active_signals, gates, signal_out, today_signals
from tradedisha.core.app_state import AppState
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.engine.bias_common import BiasComputed
from tradedisha.core.engine.paper import PaperTrade
from tradedisha.core.engine.signal_common import Signal
from tradedisha.core.events import (
    AuthChanged,
    CandlesRepaired,
    CtraderChanged,
    FeedHealthChanged,
    NewsChanged,
    ParametersChanged,
    SessionReplaced,
    WindowChanged,
)
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.market.candles import Candle
from tradedisha.core.market.chart_bars import ChartBar
from tradedisha.core.market.session import FeedSession
from tradedisha.core.metrics.latency import Market, hop
from tradedisha.nse.api.chain import chain_out
from tradedisha.nse.api.instruments import resolved_out
from tradedisha.nse.api.signals import flow_out, flow_readings
from tradedisha.nse.api.stats import all_quotes, all_stats
from tradedisha.nse.market.chain import ChainState
from tradedisha.nse.market.flow import FlowReading
from tradedisha.nse.market.stats import STRIP_QUOTES

log = logging.getLogger(__name__)
router = APIRouter()

SLOW_CLIENT_LIMIT = 64  # queued frames before we drop the client
OPEN_TRADES_PUSH_MS = 1000
# The charts' bars still open (E59): the owner's choice of cadence. Wall clock, like the
# other throttles, so a replay run flat out still sends one every 5 s of real time.
FORMING_PUSH_MS = 5_000
STRIP_KEYS = frozenset(k for _, k in STRIP_QUOTES)  # SENSEX: the `quotes` frame


@dataclass
class _Throttle:
    """The pusher's leading-edge throttle, kept from one pass to the next."""

    tick_ms: float
    chain_ms: float
    last_push: dict[str, float] = field(default_factory=dict)
    last_chain_push: dict[str, float] = field(default_factory=dict)
    last_trades_push: float = 0.0
    last_forming_push: float = 0.0
    last_stats: dict[str, str] = field(default_factory=dict)


class WsHub:
    """Fans backend state out to every connected browser."""

    def __init__(self, state: AppState) -> None:
        """Joins the current session's listener lists and the event bus at once; frames
        go out only once `start()` runs the pusher."""
        self._state = state
        self._clients: set[asyncio.Queue[str]] = set()
        self._dirty: dict[str, int] = {}  # index -> t_in of newest price tick since last push
        self._chain_dirty: dict[str, int] = {}  # index -> t_in of newest option tick
        self._bullion_dirty: int | None = None  # t_in of newest gold / silver tick
        self._last_bullion_push = 0.0
        self._options_dirty: int | None = None  # t_in of newest MCX option tick (E53)
        self._last_options_push = 0.0
        self._quotes_dirty: int | None = None  # t_in of newest strip-quote tick (SENSEX)
        # newest MCX / US tick since the last push: what in_to_out times per market (enh. 43)
        self._mcx_t_in: int | None = None
        self._spot_t_in: int | None = None
        self._last_quotes_push = 0.0
        self._health_dirty = False
        # Frames to send on the next pusher pass; a callable is built then (see `_on_bias`).
        self._immediate: list[str | Callable[[], str]] = []
        self._flow_pending: dict[str, FlowReading] = {}
        # the last `chart_forming` bars sent: when no open bar has moved (a quiet market,
        # or every market shut) nothing is sent, rather than the same bars every 5 s
        self._last_forming: list[dict[str, object]] = []
        self._task: asyncio.Task[None] | None = None
        self._attach(state.session)
        state.events.subscribe(SessionReplaced, self._on_session_replaced)
        state.events.subscribe(CandlesRepaired, self._on_candles_repaired)
        state.events.subscribe(FeedHealthChanged, self._on_health)
        state.events.subscribe(AuthChanged, self._on_health)
        state.events.subscribe(CtraderChanged, self._on_health)
        state.events.subscribe(WindowChanged, self._on_window)
        state.events.subscribe(ParametersChanged, self._on_params)
        state.events.subscribe(NewsChanged, self._on_news)

    def _attach(self, session: FeedSession) -> None:
        """Listen to a session's ticks and its candle, bias, signal and trade news."""
        session.tick_bus.subscribe(self._on_tick)
        session.tick_bus.subscribe(self._on_option_tick)
        session.candle_listeners.append(self._on_candle)
        session.bias_listeners.append(self._on_bias)
        session.signal_listeners.append(self._on_signal)
        session.trade_listeners.append(self._on_trade)
        session.flow_listeners.append(self._on_flow)
        session.bullion_candle_listeners.append(self._on_bullion_candle)
        session.chart_bar_listeners.append(self._on_chart_bar)

    def _on_session_replaced(self, _: SessionReplaced) -> None:
        """A new day's session (enhancement 45): follow it, and give every page a fresh
        `hello`, which replaces all its live state."""
        self._attach(self._state.session)
        self._drop_pending()
        self._broadcast(self.hello())

    def _on_candles_repaired(self, _: CandlesRepaired) -> None:
        """A feed gap's carried-forward minutes were replaced (E69): every page reloads
        its candles and charts from a fresh `hello`."""
        self._broadcast(self.hello())

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        self._task = asyncio.create_task(self._pusher(), name="ws-pusher")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    # -- inbound -----------------------------------------------------------

    def _on_tick(self, st: StampedTick) -> None:
        """Mark the frame a tick makes due (bullion, quotes, an index's `tick` or `chain`);
        the pusher sends it on its next throttled pass. Runs on every tick: no frame here."""
        session = self._state.session
        if st.tick.key in session.bullion_keys:
            self._bullion_dirty = self._mcx_t_in = st.t_in
            return
        if st.tick.key in session.etf_keys:  # NSE ETFs: in the bullion frame, not MCX's time
            self._bullion_dirty = st.t_in
            return
        if st.tick.key in session.world_keys:
            self._quotes_dirty = self._spot_t_in = st.t_in
            return
        if st.tick.key in STRIP_KEYS:
            self._quotes_dirty = st.t_in
            return
        index = self._index_for(st.tick.key)
        if index is not None:
            self._dirty[index] = st.t_in
            return
        mgr = self._state.session.chains
        if mgr is not None:
            for idx, chain in mgr.chains.items():
                if st.tick.key in chain.key_set:
                    self._chain_dirty[idx] = st.t_in
                    return
        # anything else makes nothing due here: VIX and the sectors reach the page in
        # `stats`, checked each second; MCX options are `_on_option_tick`'s

    def _on_option_tick(self, st: StampedTick) -> None:
        """An MCX option, or the future it is written on: the options panel is due (E53)."""
        if st.tick.key in self._state.session.bullion_option_keys:
            self._options_dirty = st.t_in

    def _on_candle(self, c: Candle) -> None:
        """An index's spot or future 1-minute candle closed: a `candle` frame next pass."""
        index = self._index_for(c.key)
        if index is None:
            return
        r = self._state.session.resolved[index]
        role = "spot" if c.key == r.spot.instrument_key else "fut"
        payload = {"index": index, "role": role, "candle": candle_out(c).model_dump()}
        self._immediate.append(self._frame("candle", payload, t_src=c.minute_ts, t_in=None))

    def _on_bullion_candle(self, metal: str, c: Candle) -> None:
        """A contract's minute closed: the candle with the day's VWAP through it (the builder
        has already kept it, so it is the last of `closed_candles`)."""
        bullion = self._state.session.bullion
        day = bullion.closed_candles(metal) if bullion else [c]
        overlay = vwap_overlays(day or [c])[-1]
        payload = {
            "metal": metal,
            "candle": candle_out(c).model_dump(),
            "overlay": overlay.model_dump(),
        }
        self._immediate.append(self._frame("bullion_candle", payload, t_src=c.minute_ts, t_in=None))

    def _on_chart_bar(self, bar: ChartBar) -> None:
        """A 10 s, 30 s or 5 m bar closed (E27), or a spot chart's 1 m one (E67): every
        client gets it; a page keeps it only for a chart it has loaded."""
        payload = {
            "name": bar.name,
            "interval": bar.interval,
            "role": bar.role,
            "candle": candle_out(bar.candle).model_dump(),
            "overlay": overlay_out(bar.overlay).model_dump() if bar.overlay else None,
        }
        frame = self._frame("chart_bar", payload, t_src=bar.candle.minute_ts, t_in=None)
        self._immediate.append(frame)

    def _gates(self) -> list[dict[str, object]]:
        return [g.model_dump() for g in gates(self._state)]

    def _on_bias(self, b: BiasComputed) -> None:
        # The hub hears the bias before the signal engines evaluate the minute (they are
        # wired later, at feed start), so the gates are read when the frame is sent.
        payload: dict[str, object] = {
            "bias": bias_out(b).model_dump(),
            "overlay": overlay_out(b.overlays).model_dump(),
        }
        self._immediate.append(
            lambda: self._frame(
                "bias", payload | {"gates": self._gates()}, t_src=b.minute_ts, t_in=None
            )
        )

    def _on_signal(self, s: Signal) -> None:
        # A reversal is announced before the entry rule has run: gates are read on sending.
        payload: dict[str, object] = {"signal": signal_out(self._state, s).model_dump()}
        t_src = s.status_ts
        self._immediate.append(
            lambda: self._frame(
                "signal", payload | {"gates": self._gates()}, t_src=t_src, t_in=None
            )
        )

    def _on_flow(self, r: FlowReading) -> None:
        """About one a second per index; the newest replaces any not yet sent."""
        self._flow_pending[r.index] = r

    def _on_trade(self, t: PaperTrade) -> None:
        payload = {"trades": [trade_out(self._state, t).model_dump()]}
        self._immediate.append(self._frame("paper_trade", payload, t_src=None, t_in=None))
        self._push_bank()

    def _push_bank(self) -> None:
        """The paper bank moves when a trade opens or closes, or the opening balance changes."""
        payload = bank_out(self._state).model_dump()
        self._immediate.append(self._frame("bank", payload, t_src=None, t_in=None))

    def _on_health(self, _: FeedHealthChanged | AuthChanged | CtraderChanged) -> None:
        self._health_dirty = True

    def _on_window(self, ev: WindowChanged) -> None:
        self._chain_dirty[ev.index] = epoch_ms_now()

    def _on_params(self, ev: ParametersChanged) -> None:
        """A new parameter version: the set, and the minute close it applies from."""
        payload = {
            **parameters_out(self._state).model_dump(mode="json"),
            "effective_from_minute_ts": ev.effective_from_minute_ts,
        }
        self._immediate.append(self._frame("parameters", payload, t_src=None, t_in=None))
        self._push_bank()  # a new opening balance is a deposit or withdrawal: record it now

    def _on_news(self, _: NewsChanged) -> None:
        news = self._state.news
        payload = news_out(self._state).model_dump()
        self._immediate.append(self._frame("news", payload, t_src=news.fetched_at, t_in=None))

    def _index_for(self, key: str) -> str | None:
        for r in self._state.session.resolved.values():
            if key in (r.spot.instrument_key, r.future.instrument_key):
                return r.index
        return None

    # -- outbound ----------------------------------------------------------

    def _frame(
        self,
        type_: str,
        payload: object,
        *,
        t_src: int | None,
        t_in: int | None,
        lat: Market | None = None,
    ) -> str:
        """One frame as compact JSON. `t_src` (exchange time of the newest data in it) and
        `t_in` (when the backend took that data in) are None when the frame carries no
        tick; `ts` and `t_out` are both the wall-clock send time."""
        body: dict[str, object] = {
            "type": type_,
            "ts": epoch_ms_now(),
            "t_src": t_src,
            "t_in": t_in,
            "t_out": epoch_ms_now(),
            # the market clock (in replay, the recorded day's): the page's times read it
            "t_mkt": self._state.clock.now_ms(),
            "payload": payload,
        }
        if lat is not None:  # the market whose tick this frame carries: the browser times it
            body["lat"] = lat
        return json.dumps(body, separators=(",", ":"))

    def _prices_payload(self, index: str) -> dict[str, object] | None:
        """None for an index the session does not have (one queued before a new day's
        session replaced the old, enhancement 45)."""
        r = self._state.session.resolved.get(index)
        if r is None:
            return None
        p = self._state.session.prices
        sk, fk = r.spot.instrument_key, r.future.instrument_key
        return {
            "index": index,
            "spot_ltp": p.ltp.get(sk),
            "spot_ts": p.ts.get(sk),
            "fut_ltp": p.ltp.get(fk),
            "fut_ts": p.ts.get(fk),
        }

    def _chains(self) -> dict[str, ChainState]:
        mgr = self._state.session.chains
        return dict(mgr.chains) if mgr else {}

    def hello(self) -> str:
        """The full snapshot a page gets on connecting, and every page on a new day's
        session; it replaces all the page's live state. 400 minutes of index candles and
        900 of each bullion contract's."""
        s = self._state
        engine, desk = s.session.bias, s.session.bullion_desk
        latest = list(engine.latest.values()) if engine else []
        latest += list(desk.bias.latest.values()) if desk else []  # GOLD / SILVER
        payload = {
            "health": build_health(s).model_dump(),
            "instruments": [resolved_out(r).model_dump() for r in s.session.resolved.values()],
            "prices": [p for i in s.session.resolved if (p := self._prices_payload(i))],
            "chains": [chain_out(c).model_dump() for c in self._chains().values()],
            "candles": [candles_response(s, i, 400).model_dump() for i in s.session.resolved],
            "bias": [bias_out(b).model_dump() for b in latest],
            "parameters": parameters_out(s).model_dump(mode="json"),
            "signals_active": [x.model_dump() for x in active_signals(s)],
            "signals_today": [x.model_dump() for x in today_signals(s)],
            "gates": [g.model_dump() for g in gates(s)],
            "flow": [f.model_dump() for f in flow_readings(s)],
            "paper_trades": [t.model_dump() for t in today_trades(s)],
            "bank": bank_out(s).model_dump(),
            "stats": [x.model_dump() for x in all_stats(s)],
            "quotes": [x.model_dump() for x in all_quotes(s)],
            "bullion": bullion_out(s).model_dump(mode="json"),
            "bullion_chains": [c.model_dump(mode="json") for c in all_bullion_chains(s)],
            "bullion_candles": [x.model_dump() for x in all_bullion_candles(s, 900)],
            "news": news_out(s).model_dump(),
        }
        return self._frame("hello", payload, t_src=None, t_in=None)

    def _broadcast_built(self, frame: str | Callable[[], str]) -> None:
        """Send a queued frame, building it now if it was queued as a builder."""
        if isinstance(frame, str):
            self._broadcast(frame)
            return
        try:
            built = frame()
        except Exception:  # a frame that cannot be built must not stop the pusher
            log.exception("building a websocket frame failed")
            return
        self._broadcast(built)

    def _broadcast(self, frame: str) -> None:
        """Queue a frame for every page. A page `SLOW_CLIENT_LIMIT` frames behind is dropped:
        its writer gets the empty sentinel and closes the socket."""
        for q in list(self._clients):
            if q.qsize() >= SLOW_CLIENT_LIMIT:
                self._clients.discard(q)  # the writer will see the sentinel and close
                q.put_nowait("")
                continue
            q.put_nowait(frame)

    def _push_every_second(self, last_stats: dict[str, str]) -> None:
        """Live P&L of open trades, live levels of waiting signals, index details if moved."""
        live = open_trades(self._state)
        if live:
            payload = {"trades": [t.model_dump() for t in live]}
            self._broadcast(self._frame("paper_trade", payload, t_src=None, t_in=None))
        waiting = active_signals(self._state)
        if waiting:
            payload = {"signals": [s.model_dump() for s in waiting]}
            self._broadcast(self._frame("signal_live", payload, t_src=None, t_in=None))
        for st in all_stats(self._state):
            body = st.model_dump()
            fingerprint = json.dumps(body, sort_keys=True)
            if last_stats.get(st.index) != fingerprint:
                last_stats[st.index] = fingerprint
                self._broadcast(self._frame("stats", body, t_src=None, t_in=None))

    def _push_bullion(self, now: float, interval_ms: float) -> None:
        """The whole bullion snapshot in one frame, throttled like `tick`; display only."""
        t_in = self._bullion_dirty
        if t_in is None or now - self._last_bullion_push < interval_ms:
            return
        self._bullion_dirty = None
        self._last_bullion_push = now
        mcx_t_in, self._mcx_t_in = self._mcx_t_in, None
        body = bullion_out(self._state)
        stamps = [m.updated_ts for m in body.metals if m.updated_ts is not None]
        payload = body.model_dump(mode="json")
        lat: Market | None = "mcx" if mcx_t_in is not None else None
        frame = self._frame("bullion", payload, t_src=max(stamps, default=None), t_in=t_in, lat=lat)
        self._broadcast(frame)
        if mcx_t_in is not None:
            self._state.latency.record(hop("in_to_out", "mcx"), epoch_ms_now() - mcx_t_in)

    def _push_options(self, now: float, interval_ms: float) -> None:
        """Every metal's MCX options in one `bullion_chain` frame (E53), at most once a
        `ws_chain_hz` interval, like the option chain; display only."""
        t_in = self._options_dirty
        if t_in is None or now - self._last_options_push < interval_ms:
            return
        self._options_dirty = None
        self._last_options_push = now
        chains = all_bullion_chains(self._state)
        stamps = [c.updated_ts for c in chains if c.updated_ts is not None]
        payload = [c.model_dump(mode="json") for c in chains]
        frame = self._frame("bullion_chain", payload, t_src=max(stamps, default=None), t_in=t_in)
        self._broadcast(frame)

    def _push_quotes(self, now: float, interval_ms: float) -> None:
        """The strip's market-wide quotes (SENSEX) in one frame, throttled like `tick`."""
        t_in = self._quotes_dirty
        if t_in is None or now - self._last_quotes_push < interval_ms:
            return
        self._quotes_dirty = None
        self._last_quotes_push = now
        spot_t_in, self._spot_t_in = self._spot_t_in, None
        quotes = all_quotes(self._state)
        stamps = [q.updated_ts for q in quotes if q.updated_ts is not None]
        payload = [q.model_dump() for q in quotes]
        lat: Market | None = "spot" if spot_t_in is not None else None
        t_src = max(stamps, default=None)
        self._broadcast(self._frame("quotes", payload, t_src=t_src, t_in=t_in, lat=lat))
        if spot_t_in is not None:
            self._state.latency.record(hop("in_to_out", "spot"), epoch_ms_now() - spot_t_in)

    def _drop_pending(self) -> None:
        """With nobody connected, nothing waits to be sent: the next hello carries it all."""
        self._dirty.clear()
        self._chain_dirty.clear()
        self._bullion_dirty = None
        self._options_dirty = None
        self._quotes_dirty = None
        self._mcx_t_in = self._spot_t_in = None
        self._immediate.clear()
        self._flow_pending.clear()
        self._health_dirty = False

    async def _pusher(self) -> None:
        """Leading-edge throttle per channel; immediate frames go out on the next pass.

        A pass that fails is logged and the next one carries on: one frame that cannot be
        built must not end the task, or no page gets another frame until a restart.
        """
        th = _Throttle(
            tick_ms=1000.0 / self._state.settings.ws_tick_hz,
            chain_ms=1000.0 / self._state.settings.ws_chain_hz,
        )
        while True:
            await asyncio.sleep(th.tick_ms / 4000)
            if not self._clients:
                self._drop_pending()
                continue
            try:
                self._push_pass(th, epoch_ms_now())
            except Exception:
                log.exception("a websocket push pass failed")

    def _push_pass(self, th: _Throttle, now: int) -> None:
        """One pusher pass at wall-clock `now`: the queued event frames first, in the order
        they happened, then each throttled channel that is due."""
        if self._immediate:
            frames, self._immediate = self._immediate, []
            for f in frames:
                self._broadcast_built(f)
        self._push_prices(th, now)
        self._push_bullion(now, th.tick_ms)
        self._push_options(now, th.chain_ms)
        self._push_quotes(now, th.tick_ms)
        self._push_chains(th, now)
        if now - th.last_forming_push >= FORMING_PUSH_MS:
            th.last_forming_push = now
            self._push_forming()
        if now - th.last_trades_push >= OPEN_TRADES_PUSH_MS:
            th.last_trades_push = now
            self._push_every_second(th.last_stats)
        # flow: unthrottled, but only the newest reading per index since the last pass
        if self._flow_pending:
            pending, self._flow_pending = self._flow_pending, {}
            for r in pending.values():
                payload = flow_out(self._state, r).model_dump()
                self._broadcast(self._frame("flow", payload, t_src=r.ts, t_in=None))
        if self._health_dirty:
            self._health_dirty = False
            payload = build_health(self._state).model_dump()
            self._broadcast(self._frame("health", payload, t_src=None, t_in=None))

    def _push_forming(self) -> None:
        """Every chart's bars still open (E59), when any has moved since the last frame.
        The bar's close comes later in its own frame (`candle`, `bullion_candle` or
        `chart_bar`), which the page keeps in place of this one."""
        chart = self._state.session.chart
        forming = [f for name in chart.names for f in chart.forming(name)]
        bars: list[dict[str, object]] = [
            {
                "name": f.name,
                "interval": f.interval,
                "role": f.role,
                "candle": candle_out(f.candle).model_dump(),
            }
            for f in forming
        ]
        if not bars or bars == self._last_forming:
            return
        self._last_forming = bars
        # the newest bar's start: the frame is no fresher than that (latency, §13.1)
        t_src = max(f.candle.minute_ts for f in forming)
        self._broadcast(self._frame("chart_forming", {"bars": bars}, t_src=t_src, t_in=None))

    def _push_prices(self, th: _Throttle, now: int) -> None:
        """A `tick` frame per index whose prices moved, at most `ws_tick_hz` a second."""
        for index in list(self._dirty):
            if now - th.last_push.get(index, 0.0) < th.tick_ms:
                continue
            t_in = self._dirty.pop(index)
            th.last_push[index] = now
            payload = self._prices_payload(index)
            if payload is None:
                continue
            stamps = [v for v in (payload["spot_ts"], payload["fut_ts"]) if isinstance(v, int)]
            frame = self._frame("tick", payload, t_src=max(stamps, default=None), t_in=t_in)
            self._broadcast(frame)
            self._state.latency.record("in_to_out", epoch_ms_now() - t_in)

    def _push_chains(self, th: _Throttle, now: int) -> None:
        """A `chain` frame per index whose options moved, at most `ws_chain_hz` a second."""
        mgr = self._state.session.chains
        for index in list(self._chain_dirty):
            if mgr is None or now - th.last_chain_push.get(index, 0.0) < th.chain_ms:
                continue
            t_in = self._chain_dirty.pop(index)
            th.last_chain_push[index] = now
            chain = mgr.chains.get(index)
            if chain is None:  # an index of a session since replaced
                continue
            payload = chain_out(chain).model_dump()
            self._broadcast(self._frame("chain", payload, t_src=chain.updated_ts, t_in=t_in))

    # -- per-connection ----------------------------------------------------

    async def serve(self, ws: WebSocket) -> None:
        """One page's connection: `hello`, then every broadcast frame, until it closes or
        falls too far behind. A `ping` is answered with `pong`."""
        await ws.accept()
        q: asyncio.Queue[str] = asyncio.Queue()
        # queued before the snapshot is built: a frame from then on waits behind `hello`
        self._clients.add(q)
        await ws.send_text(self.hello())

        async def reader() -> None:
            while True:
                if _is_ping(await ws.receive_text()):
                    # queued, not sent here: the writer is the socket's only sender
                    q.put_nowait(self._frame("pong", None, t_src=None, t_in=None))

        async def writer() -> None:
            """Drains the queue; the empty sentinel means too slow, closed with 1008."""
            while True:
                frame = await q.get()
                if frame == "":
                    await ws.close(code=1008, reason="client too slow")
                    return
                await ws.send_text(frame)

        tasks = [asyncio.create_task(reader()), asyncio.create_task(writer())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                exc = t.exception()
                if exc and not isinstance(exc, WebSocketDisconnect):
                    log.debug("ws task ended: %r", exc)
        finally:
            self._clients.discard(q)
            for t in tasks:
                t.cancel()
            for t in tasks:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await t


def _is_ping(msg: str) -> bool:
    """A page's `{"type": "ping"}`, however spaced; anything else, or not JSON, is not."""
    try:
        body = json.loads(msg)
    except ValueError:
        return False
    return isinstance(body, dict) and body.get("type") == "ping"


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    hub: WsHub = ws.app.state.ws_hub
    with contextlib.suppress(WebSocketDisconnect):
        await hub.serve(ws)
