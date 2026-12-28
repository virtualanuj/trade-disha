"""WebSocket push: `hello` snapshot on connect, then the frames of spec §10.2 (prices, chains,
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

from tradedisha.core.api.analysis import bias_out, candle_out, overlay_out, parameters_out
from tradedisha.core.api.deps import user_of
from tradedisha.core.api.disclaimer import disclaimer_out
from tradedisha.core.api.frames import FrameSource, Throttle
from tradedisha.core.api.health import build_health
from tradedisha.core.api.news import news_out
from tradedisha.core.api.quotes import all_quotes
from tradedisha.core.api.schemas import DisclaimerOut
from tradedisha.core.api.signals import active_signals, gates, signal_out, today_signals
from tradedisha.core.app_state import AppState
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.engine.bias_common import BiasComputed
from tradedisha.core.engine.signal_common import Signal
from tradedisha.core.events import (
    AlertsChanged,
    AuthChanged,
    CandlesRepaired,
    CtraderChanged,
    FeedHealthChanged,
    NewsChanged,
    ParametersChanged,
    SessionReplaced,
    UpdatesChanged,
)
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.market.chart_bars import ChartBar
from tradedisha.core.market.session import Session
from tradedisha.core.metrics.latency import hop
from tradedisha.core.store.users import User

log = logging.getLogger(__name__)
router = APIRouter()

SLOW_CLIENT_LIMIT = 64  # queued frames before we drop the client
OPEN_TRADES_PUSH_MS = 1000
# The charts' bars still open: the owner's choice of cadence. Wall clock, like the
# other throttles, so a replay run flat out still sends one every 5 s of real time.
FORMING_PUSH_MS = 5_000


@dataclass(eq=False)
class _Page:
    """One open page: whose it is (None where nobody signs in), its frames waiting to be sent,
    and the disclaimer as it last had it (`_push_disclaimer`)."""

    user: User | None
    disclaimer: DisclaimerOut
    queue: asyncio.Queue[str] = field(default_factory=asyncio.Queue)


class WsHub:
    """Fans backend state out to every connected browser: the frames every app has here,
    each market's from its `FrameSource` (`api/frames.py`)."""

    def __init__(self, state: AppState) -> None:
        """Joins the current session's listener lists and the event bus at once; frames
        go out only once `start()` runs the pusher."""
        self.state = state
        self._pages: set[_Page] = set()
        self._quotes_dirty: int | None = None  # t_in of newest strip-quote tick
        # the market a quote tick timed (spot) and its newest t_in
        self._quotes_lat: tuple[str, int] | None = None
        self._last_quotes_push = 0.0
        self._health_dirty = False
        # Frames to send on the next pusher pass; a callable is built then (see `_on_bias`).
        self._immediate: list[str | Callable[[], str]] = []
        # the last `chart_forming` bars sent: when no open bar has moved (a quiet market,
        # or every market shut) nothing is sent, rather than the same bars every 5 s
        self._last_forming: list[dict[str, object]] = []
        self._task: asyncio.Task[None] | None = None
        # each module's frames: the markets' in the app's order, then the features'
        self.sources: list[FrameSource] = [
            src for m in state.session.modules if (src := m.frames(self)) is not None
        ]
        self._attach(state.session)
        state.events.subscribe(SessionReplaced, self._on_session_replaced)
        state.events.subscribe(CandlesRepaired, self._on_candles_repaired)
        state.events.subscribe(FeedHealthChanged, self._on_health)
        state.events.subscribe(AuthChanged, self._on_health)
        state.events.subscribe(CtraderChanged, self._on_health)
        state.events.subscribe(AlertsChanged, self._on_health)
        state.events.subscribe(UpdatesChanged, self._on_health)
        state.events.subscribe(ParametersChanged, self._on_params)
        state.events.subscribe(NewsChanged, self._on_news)

    def _attach(self, session: Session) -> None:
        """Listen to a session's ticks and its bias, signal and chart news, and
        let each market's source join its part."""
        session.tick_bus.subscribe(self._on_tick)
        session.bias_listeners.append(self._on_bias)
        session.signal_listeners.append(self._on_signal)
        session.chart_bar_listeners.append(self._on_chart_bar)
        for src in self.sources:
            src.attach(session)

    def _on_session_replaced(self, _: SessionReplaced) -> None:
        """A new day's session: follow it, and give every page a fresh
        `hello`, which replaces all its live state."""
        self._attach(self.state.session)
        self._drop_pending()
        self._broadcast_hello()

    def _on_candles_repaired(self, _: CandlesRepaired) -> None:
        """A feed gap's carried-forward minutes were replaced: every page reloads
        its candles and charts from a fresh `hello`."""
        self._broadcast_hello()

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
        """Each market's source marks the frame a tick makes due; the pusher sends it on
        its next throttled pass. Runs on every tick: no frame here."""
        for src in self.sources:
            if src.on_tick(st):
                return

    def quotes_due(self, t_in: int, lat: str | None = None) -> None:
        """A strip quote moved (a source's tick): the `quotes` frame is due; `lat`, the
        market whose ingest-to-send it times."""
        self._quotes_dirty = t_in
        if lat is not None:
            self._quotes_lat = (lat, t_in)

    def immediate(self, frame: str | Callable[[], str]) -> None:
        """A frame for the next pusher pass, in the order events happened; a callable is
        built then (see `_on_bias`)."""
        self._immediate.append(frame)

    def _on_chart_bar(self, bar: ChartBar) -> None:
        """A 10 s, 30 s or 5 m bar closed, or a spot chart's 1 m one: every
        client gets it; a page keeps it only for a chart it has loaded."""
        payload = {
            "name": bar.name,
            "interval": bar.interval,
            "role": bar.role,
            "candle": candle_out(bar.candle).model_dump(),
            "overlay": overlay_out(bar.overlay).model_dump() if bar.overlay else None,
        }
        frame = self.frame("chart_bar", payload, t_src=bar.candle.minute_ts, t_in=None)
        self._immediate.append(frame)

    def _gates(self) -> list[dict[str, object]]:
        return [g.model_dump() for g in gates(self.state)]

    def _on_bias(self, b: BiasComputed) -> None:
        # The hub hears the bias before the signal engines evaluate the minute (they are
        # wired later, at feed start), so the gates are read when the frame is sent.
        payload: dict[str, object] = {
            "bias": bias_out(b).model_dump(),
            "overlay": overlay_out(b.overlays).model_dump(),
        }
        self._immediate.append(
            lambda: self.frame(
                "bias", payload | {"gates": self._gates()}, t_src=b.minute_ts, t_in=None
            )
        )

    def _on_signal(self, s: Signal) -> None:
        # A reversal is announced before the entry rule has run: gates are read on sending.
        payload: dict[str, object] = {"signal": signal_out(self.state, s).model_dump()}
        t_src = s.status_ts
        self._immediate.append(
            lambda: self.frame("signal", payload | {"gates": self._gates()}, t_src=t_src, t_in=None)
        )

    def _on_health(
        self,
        _: FeedHealthChanged | AuthChanged | CtraderChanged | AlertsChanged | UpdatesChanged,
    ) -> None:
        self._health_dirty = True

    def _on_params(self, ev: ParametersChanged) -> None:
        """A new parameter version: the set, and the minute close it applies from."""
        payload = {
            **parameters_out(self.state).model_dump(mode="json"),
            "effective_from_minute_ts": ev.effective_from_minute_ts,
        }
        self._immediate.append(self.frame("parameters", payload, t_src=None, t_in=None))
        for src in self.sources:
            src.on_params()

    def _on_news(self, _: NewsChanged) -> None:
        news = self.state.news
        payload = news_out(self.state).model_dump()
        self._immediate.append(self.frame("news", payload, t_src=news.fetched_at, t_in=None))

    # -- outbound ----------------------------------------------------------

    def frame(
        self,
        type_: str,
        payload: object,
        *,
        t_src: int | None,
        t_in: int | None,
        lat: str | None = None,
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
            "t_mkt": self.state.clock.now_ms(),
            "payload": payload,
        }
        if lat is not None:  # the market whose tick this frame carries: the browser times it
            body["lat"] = lat
        return json.dumps(body, separators=(",", ":"))

    def hello(self, disclaimer: DisclaimerOut) -> str:
        """The full snapshot a page gets on connecting, and every page on a new day's
        session; it replaces all the page's live state. Each market adds its keys. Only the
        disclaimer is the page's own: each user accepts it for themselves (spec §10.5)."""
        s = self.state
        latest = [b for src in self.sources for b in src.latest_bias()]
        payload: dict[str, object] = {
            "health": build_health(s).model_dump(),
            "disclaimer": disclaimer.model_dump(),
            "bias": [bias_out(b).model_dump() for b in latest],
            "parameters": parameters_out(s).model_dump(mode="json"),
            "signals_active": [x.model_dump() for x in active_signals(s)],
            "signals_today": [x.model_dump() for x in today_signals(s)],
            "gates": [g.model_dump() for g in gates(s)],
            "quotes": [x.model_dump() for x in all_quotes(s)],
            "news": news_out(s).model_dump(),
        }
        for src in self.sources:
            payload.update(src.hello())
        return self.frame("hello", payload, t_src=None, t_in=None)

    def _broadcast_built(self, frame: str | Callable[[], str]) -> None:
        """Send a queued frame, building it now if it was queued as a builder."""
        if isinstance(frame, str):
            self.broadcast(frame)
            return
        try:
            built = frame()
        except Exception:  # a frame that cannot be built must not stop the pusher
            log.exception("building a websocket frame failed")
            return
        self.broadcast(built)

    def broadcast(self, frame: str) -> None:
        """Queue a frame for every page."""
        for page in list(self._pages):
            self._queue(page, frame)

    def _queue(self, page: _Page, frame: str) -> None:
        """Queue a frame for one page. A page `SLOW_CLIENT_LIMIT` frames behind is dropped:
        its writer gets the empty sentinel and closes the socket."""
        if page.queue.qsize() >= SLOW_CLIENT_LIMIT:
            self._pages.discard(page)  # the writer will see the sentinel and close
            page.queue.put_nowait("")
            return
        page.queue.put_nowait(frame)

    def _by_user(self) -> list[tuple[DisclaimerOut, list[_Page]]]:
        """The open pages, each user's together, with the disclaimer as that user finds it."""
        pages: dict[User | None, list[_Page]] = {}
        for page in self._pages:
            pages.setdefault(page.user, []).append(page)
        return [(disclaimer_out(self.state, user), own) for user, own in pages.items()]

    def _broadcast_hello(self) -> None:
        """A fresh `hello` for every page."""
        for disclaimer, pages in self._by_user():
            frame = self.hello(disclaimer)
            for page in pages:
                page.disclaimer = disclaimer
                self._queue(page, frame)

    def _push_every_second(self) -> None:
        """The disclaimer when it changed, live levels of waiting signals, then each source's own
        (open trades' P&L)."""
        self._push_disclaimer()
        waiting = active_signals(self.state)
        if waiting:
            payload = {"signals": [s.model_dump() for s in waiting]}
            self.broadcast(self.frame("signal_live", payload, t_src=None, t_in=None))
        for src in self.sources:
            src.every_second()

    def _push_disclaimer(self) -> None:
        """A new day, or an acceptance, wherever it was made: another tab, another app on the
        database, the command line (spec §10.5). All show here as a changed state."""
        for now, pages in self._by_user():
            behind = [p for p in pages if p.disclaimer != now]
            if not behind:
                continue
            frame = self.frame("disclaimer", now.model_dump(), t_src=None, t_in=None)
            for page in behind:
                page.disclaimer = now
                self._queue(page, frame)

    def _push_quotes(self, now: float, interval_ms: float) -> None:
        """The strip's market-wide quotes (SENSEX, the spot prices) in one frame, throttled
        like `tick`."""
        t_in = self._quotes_dirty
        if t_in is None or now - self._last_quotes_push < interval_ms:
            return
        self._quotes_dirty = None
        self._last_quotes_push = now
        timed, self._quotes_lat = self._quotes_lat, None
        quotes = all_quotes(self.state)
        stamps = [q.updated_ts for q in quotes if q.updated_ts is not None]
        payload = [q.model_dump() for q in quotes]
        lat = timed[0] if timed is not None else None
        t_src = max(stamps, default=None)
        self.broadcast(self.frame("quotes", payload, t_src=t_src, t_in=t_in, lat=lat))
        if timed is not None:
            self.state.latency.record(hop("in_to_out", timed[0]), epoch_ms_now() - timed[1])

    def _drop_pending(self) -> None:
        """With nobody connected, nothing waits to be sent: the next hello carries it all."""
        self._quotes_dirty = None
        self._quotes_lat = None
        self._immediate.clear()
        self._health_dirty = False
        for src in self.sources:
            src.drop_pending()

    async def _pusher(self) -> None:
        """Leading-edge throttle per channel; immediate frames go out on the next pass.

        A pass that fails is logged and the next one carries on: one frame that cannot be
        built must not end the task, or no page gets another frame until a restart.
        """
        th = Throttle(
            tick_ms=1000.0 / self.state.settings.ws_tick_hz,
            chain_ms=1000.0 / self.state.settings.ws_chain_hz,
        )
        while True:
            await asyncio.sleep(th.tick_ms / 4000)
            if not self._pages:
                self._drop_pending()
                continue
            try:
                self._push_pass(th, epoch_ms_now())
            except Exception:
                log.exception("a websocket push pass failed")

    def _push_pass(self, th: Throttle, now: int) -> None:
        """One pusher pass at wall-clock `now`: the queued event frames first, in the order
        they happened, then each throttled channel that is due. More at once than a page may
        have waiting (the bars carried over hours of silence) go as one `hello`, which says the
        same: one by one they would close every page as too slow, to come back for it."""
        if len(self._immediate) > SLOW_CLIENT_LIMIT:
            self._drop_pending()
            self._broadcast_hello()
        elif self._immediate:
            frames, self._immediate = self._immediate, []
            for f in frames:
                self._broadcast_built(f)
        for src in self.sources:
            src.push(th, now)
        self._push_quotes(now, th.tick_ms)
        if now - th.last_forming_push >= FORMING_PUSH_MS:
            th.last_forming_push = now
            self._push_forming()
        if now - th.last_trades_push >= OPEN_TRADES_PUSH_MS:
            th.last_trades_push = now
            self._push_every_second()
        if self._health_dirty:
            self._health_dirty = False
            payload = build_health(self.state).model_dump()
            self.broadcast(self.frame("health", payload, t_src=None, t_in=None))

    def _push_forming(self) -> None:
        """Every chart's bars still open, when any has moved since the last frame.
        The bar's close comes later in its own frame (`candle`, `bullion_candle` or
        `chart_bar`), which the page keeps in place of this one."""
        chart = self.state.session.chart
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
        # the newest bar's start: the frame is no fresher than that (latency, §11.1)
        t_src = max(f.candle.minute_ts for f in forming)
        self.broadcast(self.frame("chart_forming", {"bars": bars}, t_src=t_src, t_in=None))

    # -- per-connection ----------------------------------------------------

    async def serve(self, ws: WebSocket) -> None:
        """One page's connection: `hello`, then every broadcast frame, until it closes or
        falls too far behind. A `ping` is answered with `pong`."""
        await ws.accept()
        user = user_of(ws)
        page = _Page(user, disclaimer_out(self.state, user))
        q = page.queue
        # joined before the snapshot is built: a frame from then on waits behind `hello`
        self._pages.add(page)
        await ws.send_text(self.hello(page.disclaimer))

        async def reader() -> None:
            while True:
                if _is_ping(await ws.receive_text()):
                    # queued, not sent here: the writer is the socket's only sender
                    q.put_nowait(self.frame("pong", None, t_src=None, t_in=None))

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
            self._pages.discard(page)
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
