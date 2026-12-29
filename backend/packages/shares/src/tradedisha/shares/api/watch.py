"""One share for the page that shows it (spec §32.3), on a socket of its own: every move of
its price and book, where the main socket sends the list once a second.

The first frames are the share as it stands (`share`) and its minutes so far (`share_day`);
then a `share` frame at each tick, at most `ws_tick_hz` a second, and another `share_day`
once the broker's own minutes are in, at the start and after an outage. A new day's session
closes it (1012), so the page reconnects to the new one. Display only.
"""

from __future__ import annotations

import asyncio
import contextlib
import json

from fastapi import APIRouter, WebSocket
from pydantic import BaseModel

from tradedisha.core.api.analysis import candle_out, overlay_out
from tradedisha.core.api.sockets import SESSION_REPLACED, TRY_LATER, serve_while_open
from tradedisha.core.app_state import AppState
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.indicators.chart import ChartPoint
from tradedisha.core.instruments.models import Instrument
from tradedisha.core.market.candles import Candle
from tradedisha.core.market.session import Session
from tradedisha.core.metrics.latency import hop
from tradedisha.shares.api.schemas import ShareDayOut
from tradedisha.shares.api.shares import detail_out
from tradedisha.shares.indicators.lines import minute_lines
from tradedisha.shares.market.part import LATENCY, SharesMarket, Watch

router = APIRouter()

LOOK_AGAIN_S = 1.0  # with no tick: whether the session is still the app's


class _Sender:
    """What one page is sent about its share."""

    def __init__(
        self, ws: WebSocket, state: AppState, part: SharesMarket, share: Instrument
    ) -> None:
        self.ws, self.state, self.part, self.share = ws, state, part, share
        self.key = share.instrument_key
        self._since = 0  # the minute the page has bars up to
        # The chart's lines at the closed minutes (spec §32.7), worked out again only when a
        # minute closes or the parameters change, not at every tick.
        self._lines: list[ChartPoint] = []
        self._lined: tuple[int, int, int, int] | None = None
        # The newest tick already timed: one from before the page came is not, as its age is
        # how long the share was quiet.
        state_now = part.tracker.states.get(self.key) if part.tracker is not None else None
        self._timed = state_now.t_in if state_now is not None else None

    async def _send(
        self, kind: str, body: BaseModel, *, t_src: int | None, t_in: int | None
    ) -> None:
        frame: dict[str, object] = {
            "type": kind,
            "t_src": t_src,
            "t_in": t_in,
            "t_out": epoch_ms_now(),
            "t_mkt": self.state.clock.now_ms(),
            "payload": body.model_dump(),
        }
        if t_in is not None:
            frame["lat"] = LATENCY
        await self.ws.send_text(json.dumps(frame, separators=(",", ":")))

    def _line_up(self, closed: list[Candle], *, afresh: bool = False) -> list[ChartPoint]:
        """The lines at the closed minutes; `afresh` when earlier minutes may have changed."""
        chart = self.part.params().chart
        last = closed[-1].minute_ts if closed else 0
        now = (len(closed), last, chart.ema_fast, chart.ema_slow)
        if afresh or now != self._lined:
            self._lines = minute_lines(closed, chart.ema_fast, chart.ema_slow)
            self._lined = now
        return self._lines

    async def day(self) -> None:
        """Every minute so far."""
        candles = self.part.minutes(self.key)
        if candles:
            self._since = candles[-1].minute_ts
        body = ShareDayOut(
            symbol=self.share.trading_symbol,
            candles=[candle_out(c) for c in candles],
            lines=[overlay_out(p) for p in self._line_up(candles, afresh=True)],
        )
        await self._send("share_day", body, t_src=None, t_in=None)

    async def now(self) -> bool:
        """The share as it stands; False: it has left the list."""
        tracker = self.part.tracker
        s = tracker.states.get(self.key) if tracker is not None else None
        if s is None:
            return False
        lines = self._line_up(self.part.minutes(self.key))
        body = detail_out(self.part, self.share, s, self._since, lines)
        closed = [b.t for b in body.bars[:-1]]
        self._since = max([self._since, *closed])
        fresh = s.t_in if s.t_in != self._timed else None  # timed once a tick
        self._timed = s.t_in
        await self._send("share", body, t_src=s.ts, t_in=fresh)
        if fresh is not None:
            self.state.latency.record(hop("in_to_out", LATENCY), epoch_ms_now() - fresh)
        return True


async def _unavailable(ws: WebSocket, reason: str, *, retry: bool) -> None:
    await ws.send_text(json.dumps({"type": "unavailable", "reason": reason, "retry": retry}))
    await ws.close(code=TRY_LATER if retry else 1000)


async def _send_while_open(
    ws: WebSocket, state: AppState, session: Session, part: SharesMarket, w: Watch
) -> None:
    share = part.share(w.key)
    if share is None:
        return
    out = _Sender(ws, state, part, share)
    every = 1.0 / max(state.settings.ws_tick_hz, 0.1)
    fetch: asyncio.Task[bool] | None = None
    await out.day()
    try:
        while True:
            if state.session is not session:
                await ws.close(code=SESSION_REPLACED, reason="new session")
                return
            w.moved.clear()
            if w.take_stale() and fetch is None:  # beside the prices, which do not wait for it
                fetch = asyncio.create_task(part.fetch_minutes(w.key))
                fetch.add_done_callback(lambda _: w.moved.set())
            if fetch is not None and fetch.done():
                came, fetch = fetch.result(), None
                if came:
                    await out.day()
            if not await out.now():
                await _unavailable(ws, _gone(share), retry=False)
                return
            await asyncio.sleep(every)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(w.moved.wait(), LOOK_AGAIN_S)
    finally:
        if fetch is not None:
            fetch.cancel()


def _gone(share: Instrument) -> str:
    return f"{share.trading_symbol} is not on the list"


@router.websocket("/ws/share/{symbol}")
async def share_endpoint(ws: WebSocket, symbol: str) -> None:
    """One share on the list, for as long as a page shows it."""
    state: AppState = ws.app.state.td
    session = state.session  # the watch belongs to this session, even after a new day's
    part = SharesMarket.of(session)
    await ws.accept()
    if part is None or part.universe is None:
        # a session still starting (a new day's, or before the login) is worth another try
        reason = part.reason if part is not None else "this app has no shares"
        await _unavailable(ws, reason or "", retry=part is not None and not session.started)
        return
    share = part.universe.by_symbol(symbol)
    if share is None or share.instrument_key not in part.keys:
        await _unavailable(ws, f"{symbol.upper()} is not on the list", retry=False)
        return
    w = part.watch(share.instrument_key)
    try:
        await serve_while_open(ws, _send_while_open(ws, state, session, part, w))
    finally:
        part.unwatch(w)
