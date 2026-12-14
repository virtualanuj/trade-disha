"""The raw feed for the Data drawer (enhancement 56, spec §12.3): every tick as its provider
decoded it, with all its fields, on a socket of its own.

A page opens `/ws/raw` only while its Data drawer is open, so this load can neither slow nor
drop the main socket's frames (`api/ws.py`), whose code it leaves alone. Display only:
nothing is stored and nothing here reaches the engines.

`RawTap` keeps the last `RAW_BUFFER` ticks (a drawer that opens shows them at once) and,
while a page is connected, sends what arrived every `RAW_BATCH_MS`, filtered for that page.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import logging
from collections import deque
from dataclasses import dataclass, field

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from tradedisha.api.schemas import RawTickOut
from tradedisha.app_state import AppState
from tradedisha.clock import epoch_ms_now
from tradedisha.events import SessionReplaced
from tradedisha.feed.bus import StampedTick
from tradedisha.market.session import FeedSession
from tradedisha.market.stats import STRIP_QUOTES

log = logging.getLogger(__name__)
router = APIRouter()

RAW_BUFFER = 2000  # ticks kept for a drawer that opens
RAW_HELLO_MAX = 1000  # of those, the most a page is sent on opening (all it keeps)
RAW_BATCH_MS = 250
RAW_BATCH_MAX = 500  # the newest kept in one frame; the rest are counted as skipped
RAW_QUEUE_LIMIT = 16  # frames queued for a page before it is dropped
RATE_WINDOW_MS = 2000  # ticks per second is measured over this long
NAMES_TTL_MS = 10_000  # how long the instrument names are kept before they are re-read

GROUP_MCX = "MCX"
GROUP_ETF = "ETF"
GROUP_MACRO = "Macro"
GROUP_US = "US"
GROUP_CTRADER = "cTrader"  # spot gold and silver (E65)
GROUP_OTHER = "Other"
SIDE_GROUPS = (GROUP_MCX, GROUP_ETF, GROUP_MACRO, GROUP_US, GROUP_CTRADER, GROUP_OTHER)


@dataclass(frozen=True)
class RawFilter:
    """What one page asked to see. An empty `groups` admits every group."""

    groups: frozenset[str] = frozenset()
    text: str = ""  # lower case; found in the name or the key

    @classmethod
    def parse(cls, msg: dict[str, object]) -> RawFilter:
        """A page's `filter` message; a missing or malformed part admits everything."""
        groups = msg.get("groups")
        text = msg.get("text")
        return cls(
            groups=frozenset(g for g in groups if isinstance(g, str))
            if isinstance(groups, list)
            else frozenset(),
            text=text.strip().lower() if isinstance(text, str) else "",
        )

    def admits(self, row: RawTickOut) -> bool:
        if self.groups and row.group not in self.groups:
            return False
        return not self.text or self.text in row.name.lower() or self.text in row.key.lower()


@dataclass(eq=False)
class _Client:
    queue: asyncio.Queue[str] = field(default_factory=asyncio.Queue)
    filter: RawFilter = field(default_factory=RawFilter)
    # the newest tick's number in the last `raw_hello` it was sent: batches start after it
    seen: int = 0


def _side_names(session: FeedSession) -> dict[str, str]:
    """MCX futures and options, the macro contracts and the NSE ETFs."""
    names: dict[str, str] = {}
    insts = list(session.macro.contracts.values()) if session.macro is not None else []
    if session.bullion is not None:
        for c in session.bullion.contracts.values():
            insts += [c.near] if c.next is None else [c.near, c.next]
    for chain in session.bullion_chains.chains.values() if session.bullion_chains else ():
        for p in chain.series.pairs if chain.series is not None else ():
            insts += [p.ce, p.pe]
    names.update((i.instrument_key, i.trading_symbol) for i in insts)
    if session.etfs is not None:
        names.update((e.key, e.symbol) for e in session.etfs.etfs.values())
    return names


def instrument_names(session: FeedSession) -> dict[str, str]:
    """Trading symbol per instrument key, from every contract the session knows."""
    names = {i.instrument_key: i.trading_symbol for i in session.master}
    for r in session.resolved.values():
        insts = [r.spot, r.future, *(i for p in r.strikes for i in (p.ce, p.pe))]
        names.update((i.instrument_key, i.trading_symbol) for i in insts)
    names.update(_side_names(session))
    names.update((key, label) for label, key in STRIP_QUOTES)
    names.update((key, key.partition("|")[2] or key) for key in session.us_keys)  # US|GLD
    names.update((key, key.partition("|")[2] or key) for key in session.world_keys)  # CT|XAUUSD
    return names


def instrument_groups(session: FeedSession) -> dict[str, str]:
    """The drawer's group per key; a key not here is `Other`. Read on each send, since the
    option windows move."""
    out: dict[str, str] = {}
    for key in session.us_keys:
        out[key] = GROUP_US
    for key in session.world_keys:
        out[key] = GROUP_CTRADER
    for key in session.macro_keys:
        out[key] = GROUP_MACRO
    for key in session.etf_keys:
        out[key] = GROUP_ETF
    for key in session.bullion_keys | session.bullion_option_keys:
        out[key] = GROUP_MCX
    chains = session.chains.chains if session.chains is not None else {}
    for index, r in session.resolved.items():
        chain = chains.get(index)
        for key in chain.key_set if chain is not None else ():
            out[key] = index
        out[r.spot.instrument_key] = index
        out[r.future.instrument_key] = index
    return out


def raw_row(st: StampedTick, names: dict[str, str], groups: dict[str, str]) -> RawTickOut:
    """A tick with every field, named and grouped for the drawer; an unknown key is named
    by itself and grouped as `Other`."""
    t = st.tick
    return RawTickOut(
        **dataclasses.asdict(t),
        t_in=st.t_in,
        name=names.get(t.key, t.key),
        group=groups.get(t.key, GROUP_OTHER),
    )


class RawTap:
    """Listens to the tick bus, keeps the newest ticks and sends them to open drawers."""

    def __init__(self, state: AppState) -> None:
        """Listens to the current session's tick bus at once, and to a new day's once it
        replaces it; nothing is sent until `start()`."""
        self._state = state
        self._buffer: deque[StampedTick] = deque(maxlen=RAW_BUFFER)
        # arrived since the last pass, while watched, each with its number (`_count`)
        self._pending: list[tuple[int, StampedTick]] = []
        self._clients: list[_Client] = []
        self._count = 0  # ticks heard, for the rate
        self._samples: deque[tuple[int, int]] = deque()  # (epoch ms, count) per pass
        self._names: dict[str, str] = {}
        self._names_ts = 0
        self._task: asyncio.Task[None] | None = None
        self._attach(state.session)
        state.events.subscribe(SessionReplaced, self._on_session_replaced)

    def _attach(self, session: FeedSession) -> None:
        session.tick_bus.subscribe(self._on_tick)

    def _on_session_replaced(self, _: SessionReplaced) -> None:
        """A new day's session: follow its bus; the old day's ticks and names go."""
        self._attach(self._state.session)
        self._buffer.clear()
        self._pending.clear()
        self._names_ts = 0

    def _on_tick(self, st: StampedTick) -> None:
        self._buffer.append(st)
        self._count += 1
        if self._clients:
            self._pending.append((self._count, st))

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        self._task = asyncio.create_task(self._pusher(), name="ws-raw-pusher")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def _pusher(self) -> None:
        """A pass that fails is logged and the next carries on, as the hub's does."""
        while True:
            await asyncio.sleep(RAW_BATCH_MS / 1000)
            try:
                self.push_pass(epoch_ms_now())
            except Exception:
                log.exception("a raw-feed push pass failed")

    # -- outbound ----------------------------------------------------------

    def rate(self) -> float:
        """Ticks a second over the last `RATE_WINDOW_MS`, every instrument counted."""
        if len(self._samples) < 2:
            return 0.0
        (t0, c0), (t1, c1) = self._samples[0], self._samples[-1]
        return round((c1 - c0) * 1000 / (t1 - t0), 1) if t1 > t0 else 0.0

    def _sample(self, now: int) -> None:
        self._samples.append((now, self._count))
        while len(self._samples) > 2 and now - self._samples[0][0] > RATE_WINDOW_MS:
            self._samples.popleft()

    def _rows(self, ticks: list[StampedTick], now: int) -> list[RawTickOut]:
        session = self._state.session
        if now - self._names_ts > NAMES_TTL_MS:
            self._names, self._names_ts = instrument_names(session), now
        groups = instrument_groups(session)
        return [raw_row(st, self._names, groups) for st in ticks]

    def groups(self) -> list[str]:
        """The drawer's filter chips: each index, then the side markets."""
        return [*self._state.session.resolved, *SIDE_GROUPS]

    def _frame(self, type_: str, payload: object) -> str:
        """The main socket's envelope less `t_src` and `t_in`: each tick row has its own."""
        body = {
            "type": type_,
            "t_out": epoch_ms_now(),
            "t_mkt": self._state.clock.now_ms(),
            "payload": payload,
        }
        return json.dumps(body, separators=(",", ":"))

    def _payload(self, rows: list[RawTickOut], skipped: int) -> dict[str, object]:
        """Rows given oldest first go out newest first; `skipped` counts the matched ticks
        left out of a batch over `RAW_BATCH_MAX`."""
        return {
            "provider": self._state.settings.feed_provider,
            "rate": self.rate(),
            "skipped": skipped,
            "ticks": [r.model_dump() for r in reversed(rows)],  # newest first
        }

    def join(self, client: _Client) -> str:
        """Add a drawer and return its `raw_hello`, in one step with nothing able to run
        between: every tick is then in the hello or in a later batch, and only once."""
        client.seen = self._count
        self._clients.append(client)
        return self.hello(client.filter)

    def hello(self, flt: RawFilter, now: int | None = None) -> str:
        """The newest buffered ticks that pass the filter, and the groups to filter by."""
        rows = [r for r in self._rows(list(self._buffer), now or epoch_ms_now()) if flt.admits(r)]
        payload = self._payload(rows[-RAW_HELLO_MAX:], 0) | {"groups": self.groups()}
        return self._frame("raw_hello", payload)

    def push_pass(self, now: int) -> None:
        """One `raw_ticks` frame to each open drawer: what arrived since the last pass."""
        self._sample(now)
        if not self._clients:
            self._pending.clear()
            return
        pending, self._pending = self._pending, []
        numbers = [n for n, _ in pending]
        rows = list(zip(numbers, self._rows([st for _, st in pending], now), strict=True))
        for client in list(self._clients):
            # a tick its hello already carried is not sent again
            matched = [r for n, r in rows if n > client.seen and client.filter.admits(r)]
            skipped = max(0, len(matched) - RAW_BATCH_MAX)
            frame = self._frame("raw_ticks", self._payload(matched[-RAW_BATCH_MAX:], skipped))
            self._enqueue(client, frame)

    def _enqueue(self, client: _Client, frame: str) -> None:
        if client.queue.qsize() >= RAW_QUEUE_LIMIT:
            self._drop(client)
            client.queue.put_nowait("")  # the writer sees the sentinel and closes
            return
        client.queue.put_nowait(frame)

    def _drop(self, client: _Client) -> None:
        with contextlib.suppress(ValueError):
            self._clients.remove(client)

    # -- per-connection ----------------------------------------------------

    def _on_message(self, client: _Client, text: str) -> None:
        """A page's `ping` or `filter`; anything else, or text that is not JSON, is ignored.
        Replies go through the queue, so only the writer sends on the socket."""
        try:
            msg = json.loads(text)
        except json.JSONDecodeError:
            return
        if not isinstance(msg, dict):
            return
        if msg.get("type") == "ping":
            self._enqueue(client, self._frame("pong", None))
        elif msg.get("type") == "filter":
            client.filter = RawFilter.parse(msg)
            client.seen = self._count
            self._enqueue(client, self.hello(client.filter))  # the list starts again

    async def serve(self, ws: WebSocket) -> None:
        """One drawer's connection: an unfiltered `raw_hello`, then `raw_ticks` every pass
        until it closes or falls `RAW_QUEUE_LIMIT` frames behind."""
        await ws.accept()
        client = _Client()
        # joined before the send: a tick that comes while it is sent waits in `_pending`
        await ws.send_text(self.join(client))

        async def reader() -> None:
            while True:
                self._on_message(client, await ws.receive_text())

        async def writer() -> None:
            """Drains the queue; the empty sentinel means too slow, closed with 1008."""
            while True:
                frame = await client.queue.get()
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
                    log.debug("raw ws task ended: %r", exc)
        finally:
            self._drop(client)
            for t in tasks:
                t.cancel()
            for t in tasks:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await t


@router.websocket("/ws/raw")
async def raw_endpoint(ws: WebSocket) -> None:
    tap: RawTap = ws.app.state.raw_tap
    with contextlib.suppress(WebSocketDisconnect):
        await tap.serve(ws)
