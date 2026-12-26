"""The session's connections: opened, counted per key and put on the one tick bus (spec §6.1)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.connections.connector import AuthState, Connection, Role
from tradedisha.core.feed.bus import StampedTick, TickBus
from tradedisha.core.feed.provider import FeedHealth, MarketDataProvider

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ConnectionHealth:
    """One connection's state, as the health frame and the top bar read it."""

    state: str  # the stream's: connecting, connected, disconnected; "idle" without one
    last_tick_ts: int | None
    reconnects: int
    subscribed: int
    auth: AuthState
    limited: bool  # the broker refused the socket: too many open (its connection limit)


# -- the hub --------------------------------------------------------------------------


@dataclass
class _Open:
    stream: MarketDataProvider
    task: asyncio.Task[None]


@dataclass
class _Wants:
    """A connection's wanted keys, in the order first asked for, and who wants each."""

    owners: dict[str, set[str]] = field(default_factory=dict)

    def add(self, owner: str, keys: Sequence[str]) -> list[str]:
        """The keys nobody wanted before."""
        new = []
        for k in keys:
            who = self.owners.setdefault(k, set())
            if not who:
                new.append(k)
            who.add(owner)
        return new

    def remove(self, owner: str, keys: Sequence[str]) -> list[str]:
        """The keys nobody wants any more."""
        gone = []
        for k in keys:
            who = self.owners.get(k)
            if who is None:
                continue
            who.discard(owner)
            if not who:
                del self.owners[k]
                gone.append(k)
        return gone


class ConnectionHub:
    """The session's connections: each role bound to one, keys counted per connection.

    A key two markets want (the gold near future, in macro and in bullion) is subscribed
    once and dropped only when neither wants it. `on_end` is awaited when a stream runs
    out of ticks (a replay's end).
    """

    def __init__(
        self,
        connections: Mapping[str, Connection],
        roles: Mapping[Role, str],
        bus: TickBus,
        *,
        on_end: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        self.connections = dict(connections)
        self.roles = dict(roles)
        self._bus = bus
        self._on_end = on_end
        self._wants: dict[str, _Wants] = {}
        self._open: dict[str, _Open] = {}
        self._restarting: set[asyncio.Task[None]] = set()
        # One at a time per connection: a restart awaits its old stream's end, and a second
        # one starting meanwhile would open a stream the first then loses track of.
        self._changing: dict[str, asyncio.Lock] = {}
        self._closed = False  # after `close`, a restart still on its way opens nothing

    def bind(self, role: Role, connection: Connection) -> None:
        """Bind `role` to `connection`, adding it to the hub; opened by `open` or `restart`."""
        self.connections[connection.name] = connection
        self.roles[role] = connection.name

    def bound(self, role: Role) -> Connection | None:
        name = self.roles.get(role)
        return self.connections.get(name) if name is not None else None

    def stream(self, role: Role) -> MarketDataProvider | None:
        name = self.roles.get(role)
        opened = self._open.get(name) if name is not None else None
        return opened.stream if opened is not None else None

    def wanted(self, name: str) -> list[str]:
        w = self._wants.get(name)
        return list(w.owners) if w is not None else []

    def owners(self, key: str) -> set[str]:
        """Who wants `key`, on any connection."""
        return {o for w in self._wants.values() for o in w.owners.get(key, ())}

    def want(self, owner: str, role: Role, keys: Sequence[str]) -> None:
        """Before `open`: what `owner` starts with on `role` (no network)."""
        name = self.roles.get(role)
        if name is not None:
            self._wants.setdefault(name, _Wants()).add(owner, keys)

    async def change(
        self, owner: str, role: Role, add: Sequence[str], remove: Sequence[str]
    ) -> None:
        """After `open`: subscribe the keys nobody had, drop those nobody wants now."""
        name = self.roles.get(role)
        if name is None:
            return
        wants = self._wants.setdefault(name, _Wants())
        new, gone = wants.add(owner, add), wants.remove(owner, remove)
        opened = self._open.get(name)
        if opened is None:
            return
        if new:
            await opened.stream.subscribe(new)
        if gone:
            await opened.stream.unsubscribe(gone)

    async def open(self) -> None:
        """Every bound connection something is wanted on: its stream opened, connected and
        subscribed (the exchange feed first), and pumped onto the bus."""
        for name in dict.fromkeys(self.roles.values()):
            if name in self._wants:
                await self._start(name)

    async def _start(self, name: str) -> None:
        """Its upkeep first (a token due for refresh is refreshed before the socket opens),
        then the stream."""
        conn = self.connections[name]
        work = conn.housekeeping(epoch_ms_now())
        if work is not None:
            try:
                await work
            except Exception as exc:
                log.warning("%s upkeep failed: %s", name, type(exc).__name__)
        stream = conn.open_stream()
        if stream is None:
            return
        try:
            await stream.connect()
            await stream.subscribe(self.wanted(name))
        except BaseException:
            with contextlib.suppress(Exception):
                await stream.close()  # never left open half-started
            raise
        task = asyncio.create_task(self._pump(name, stream), name=f"feed-{name}")
        self._open[name] = _Open(stream, task)

    async def _pump(self, name: str, stream: MarketDataProvider) -> None:
        try:
            async for tick in stream.ticks():
                self._bus.publish(StampedTick(tick, epoch_ms_now(), name))
        except Exception:
            log.exception("%s stream failed", name)
            return
        if self._on_end is not None:
            await self._on_end(name)

    async def restart(self, name: str) -> None:
        """Close `name`'s stream and open a new one on the same keys (new credentials). Two
        restarts of one connection run one after the other."""
        async with self._changing.setdefault(name, asyncio.Lock()):
            await self._stop(name)
            bound = name in self.connections and name in self.roles.values()
            if bound and name in self._wants and not self._closed:
                await self._start(name)

    async def _stop(self, name: str) -> None:
        opened = self._open.pop(name, None)
        if opened is None:
            return
        with contextlib.suppress(Exception):
            await opened.stream.close()
        opened.task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await opened.task

    async def close(self) -> None:
        self._closed = True
        for t in list(self._restarting):
            t.cancel()
        for name in list(self.connections):
            async with self._changing.setdefault(name, asyncio.Lock()):
                await self._stop(name)  # after a restart of it that was under way

    def housekeeping(self, now_ms: int) -> None:
        """Each bound connection's upkeep, in the background (a refreshed token opens its
        stream again); one at a time."""
        if self._restarting:
            return
        for name in dict.fromkeys(self.roles.values()):
            work = self.connections[name].housekeeping(now_ms)
            if work is None:
                continue
            task = asyncio.create_task(self._upkeep(name, work), name=f"upkeep-{name}")
            self._restarting.add(task)
            task.add_done_callback(self._restarting.discard)

    async def _upkeep(self, name: str, work: Awaitable[bool]) -> None:
        try:
            if await work:
                await self.restart(name)
        except Exception as exc:
            log.warning("%s upkeep failed: %s", name, exc)

    def health(self) -> dict[str, ConnectionHealth]:
        """Each bound connection: its stream's state and its login."""
        out: dict[str, ConnectionHealth] = {}
        for name in dict.fromkeys(self.roles.values()):
            c = self.connections[name]
            opened = self._open.get(name)
            h: FeedHealth | None = opened.stream.health() if opened is not None else None
            out[name] = ConnectionHealth(
                state=h.state if h is not None else "idle",
                last_tick_ts=h.last_tick_ts if h is not None else None,
                reconnects=h.reconnects if h is not None else 0,
                subscribed=h.subscribed if h is not None else 0,
                auth=c.auth_state(),
                limited=h.limited if h is not None else False,
            )
        return out
