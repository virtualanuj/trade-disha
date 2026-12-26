"""The connection hub: role binding, keys counted per connection,
ticks onto the bus, restart and health."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable
from pathlib import Path

from tradedisha.core.config import CoreSettings
from tradedisha.core.connections.connector import (
    EXCHANGE_FEED,
    SPOT_METALS,
    AuthState,
    LoginKind,
    bindings,
)
from tradedisha.core.connections.hub import ConnectionHub
from tradedisha.core.connections.stand_in import StandIn
from tradedisha.core.feed.bus import StampedTick, TickBus
from tradedisha.core.feed.provider import FeedHealth, FeedState, Tick
from tradedisha.testsupport.app import eventually


class FakeStream:
    def __init__(self, name: str, ticks: list[Tick] | None = None) -> None:
        self.name = name
        self.calls: list[tuple[str, list[str]]] = []
        self._ticks = ticks or []
        self.closed = False
        self.state: FeedState = "disconnected"
        self.hold = asyncio.Event()  # a live stream: never ends until closed

    async def connect(self) -> None:
        self.state = "connected"

    async def subscribe(self, keys: list[str]) -> None:
        self.calls.append(("sub", list(keys)))

    async def unsubscribe(self, keys: list[str]) -> None:
        self.calls.append(("unsub", list(keys)))

    async def ticks(self) -> AsyncIterator[Tick]:
        for t in self._ticks:
            yield t
        await self.hold.wait()

    async def close(self) -> None:
        self.closed = True
        self.hold.set()

    def health(self) -> FeedHealth:
        return FeedHealth(self.state, None, 0, 3, self.name, limited=self.name == "full")


class FakeConnection:
    def __init__(self, name: str, *, ready: bool = True, refresh: bool = False) -> None:
        self.name = name
        self.label = name
        self.ready = ready
        self.refresh = refresh
        self.opened: list[FakeStream] = []

    def auth_state(self) -> AuthState:
        return "valid" if self.ready else "missing"

    def login_kind(self) -> LoginKind:
        return "daily"

    def open_stream(self) -> FakeStream | None:
        if not self.ready:
            return None
        s = FakeStream(self.name, [Tick(f"{self.name}|k", 1, 1.0)])
        self.opened.append(s)
        return s

    def housekeeping(self, now_ms: int) -> Awaitable[bool] | None:
        if not self.refresh:
            return None
        self.refresh = False

        async def work() -> bool:
            return True

        return work()

    async def close(self) -> None:
        return None


def _hub(*conns: FakeConnection, roles: dict[str, str]) -> tuple[ConnectionHub, list[str]]:
    bus = TickBus()
    seen: list[str] = []
    bus.subscribe(lambda st: seen.append(st.tick.key))
    hub = ConnectionHub({c.name: c for c in conns}, roles, bus)  # type: ignore[arg-type]
    return hub, seen


async def _settle() -> None:
    """A few turns of the loop, to see that nothing more happens."""
    for _ in range(5):
        await asyncio.sleep(0)


async def test_a_key_two_markets_want_is_subscribed_once_and_dropped_last() -> None:
    up = FakeConnection("upstox")
    hub, _ = _hub(up, roles={EXCHANGE_FEED: "upstox"})
    hub.want("macro", EXCHANGE_FEED, ["CRUDE", "GOLD"])
    hub.want("bullion", EXCHANGE_FEED, ["GOLD", "SILVER"])
    await hub.open()
    stream = up.opened[0]
    assert stream.calls == [("sub", ["CRUDE", "GOLD", "SILVER"])]
    await hub.change("bullion", EXCHANGE_FEED, [], ["GOLD", "SILVER"])
    assert stream.calls[-1] == ("unsub", ["SILVER"])  # macro still wants GOLD
    await hub.change("macro", EXCHANGE_FEED, [], ["GOLD"])
    assert stream.calls[-1] == ("unsub", ["GOLD"])
    await hub.change("bullion", EXCHANGE_FEED, ["CRUDE"], [])
    assert stream.calls[-1] == ("unsub", ["GOLD"])  # CRUDE was already subscribed
    await hub.close()
    assert stream.closed


async def test_each_role_opens_its_own_connection_and_ticks_reach_the_bus() -> None:
    up, ct = FakeConnection("upstox"), FakeConnection("ctrader")
    hub, seen = _hub(up, ct, roles={EXCHANGE_FEED: "upstox", SPOT_METALS: "ctrader"})
    hub.want("nse", EXCHANGE_FEED, ["N"])
    hub.want("bullion", SPOT_METALS, ["CT|XAUUSD"])
    await hub.open()
    await eventually(lambda: len(seen) == 2, "both streams' ticks")
    assert sorted(seen) == ["ctrader|k", "upstox|k"]
    assert hub.stream(SPOT_METALS) is ct.opened[0]
    assert ct.opened[0].calls == [("sub", ["CT|XAUUSD"])]
    await hub.close()


async def test_each_tick_is_stamped_with_the_connection_it_came_on() -> None:
    up, ct = FakeConnection("upstox"), FakeConnection("ctrader")
    hub, _ = _hub(up, ct, roles={EXCHANGE_FEED: "upstox", SPOT_METALS: "ctrader"})
    seen: list[StampedTick] = []
    hub._bus.subscribe(seen.append)
    hub.want("nse", EXCHANGE_FEED, ["A"])
    hub.want("bullion", SPOT_METALS, ["B"])
    await hub.open()
    await eventually(lambda: len(seen) == 2, "both streams' ticks")
    assert {st.tick.key: st.source for st in seen} == {
        "upstox|k": "upstox",
        "ctrader|k": "ctrader",
    }
    await hub.close()


async def test_an_unbound_role_and_an_unready_connection_open_nothing() -> None:
    up, ct = FakeConnection("upstox"), FakeConnection("ctrader", ready=False)
    hub, _ = _hub(up, ct, roles={EXCHANGE_FEED: "upstox", SPOT_METALS: "ctrader"})
    hub.want("bullion", SPOT_METALS, ["CT|XAUUSD"])
    await hub.open()
    assert up.opened == []  # nothing wanted on it
    assert hub.stream(SPOT_METALS) is None
    assert hub.health()["ctrader"].state == "idle"
    assert hub.health()["ctrader"].auth == "missing"
    unbound, _ = _hub(up, roles={})
    unbound.want("nse", EXCHANGE_FEED, ["N"])
    await unbound.open()
    assert unbound.bound(EXCHANGE_FEED) is None


async def test_a_refresh_due_at_open_runs_before_the_socket_opens() -> None:
    ct = FakeConnection("ctrader", refresh=True)
    hub, _ = _hub(ct, roles={SPOT_METALS: "ctrader"})
    hub.want("bullion", SPOT_METALS, ["CT|XAUUSD"])
    await hub.open()
    assert not ct.refresh  # done first
    assert len(ct.opened) == 1  # so one socket, already on the new token
    await hub.close()


async def test_a_refreshed_token_reopens_the_stream_on_the_same_keys() -> None:
    ct = FakeConnection("ctrader")
    hub, _ = _hub(ct, roles={SPOT_METALS: "ctrader"})
    hub.want("bullion", SPOT_METALS, ["CT|XAUUSD", "CT|XAGUSD"])
    await hub.open()
    ct.refresh = True  # the hourly check finds the token due
    hub.housekeeping(0)
    await eventually(lambda: len(ct.opened) == 2 and ct.opened[0].closed, "the restart")
    assert len(ct.opened) == 2
    assert ct.opened[0].closed
    assert ct.opened[1].calls == [("sub", ["CT|XAUUSD", "CT|XAGUSD"])]
    hub.housekeeping(0)  # nothing due: no new stream
    await _settle()
    assert len(ct.opened) == 2
    await hub.close()


async def test_health_reports_each_connection_and_its_limit() -> None:
    full = FakeConnection("full")
    hub, _ = _hub(full, roles={EXCHANGE_FEED: "full"})
    hub.want("nse", EXCHANGE_FEED, ["N"])
    await hub.open()
    h = hub.health()["full"]
    assert (h.state, h.subscribed, h.auth, h.limited) == ("connected", 3, "valid", True)
    await hub.close()


async def test_a_stand_in_serves_every_role_and_reports_its_end() -> None:
    stream = FakeStream("replay", [Tick("A", 1, 1.0)])
    stream.hold.set()  # a replay runs out
    ended: list[str] = []

    async def on_end(name: str) -> None:
        ended.append(name)

    bus = TickBus()
    seen: list[StampedTick] = []
    bus.subscribe(seen.append)
    stand_in = StandIn(stream)
    hub = ConnectionHub(
        {"replay": stand_in}, {EXCHANGE_FEED: "replay", SPOT_METALS: "replay"}, bus, on_end=on_end
    )
    hub.want("nse", EXCHANGE_FEED, ["A"])
    hub.want("bullion", SPOT_METALS, ["CT|XAUUSD"])
    await hub.open()
    await eventually(lambda: ended == ["replay"], "the replay's end")
    assert stream.calls == [("sub", ["A", "CT|XAUUSD"])]
    assert [s.tick.key for s in seen] == ["A"]
    assert ended == ["replay"]
    assert stand_in.open_stream() is None  # played once
    assert hub.health()["replay"].auth == "not_required"


def test_bindings_come_from_the_settings(tmp_path: Path) -> None:
    s = CoreSettings(_env_file=None, data_dir=tmp_path)
    assert bindings(s, ["upstox", "ctrader"]) == {
        EXCHANGE_FEED: "upstox",
        SPOT_METALS: "ctrader",
    }
    s2 = s.model_copy(update={"spot_metals": "", "exchange_feed": "nobody"})
    assert bindings(s2, ["upstox", "ctrader"]) == {}


async def test_two_restarts_at_once_leave_one_stream_open() -> None:
    """Two saves of a connection's credentials in quick succession: the second must not open
    a stream the first then loses track of, to run on with nothing to close it."""
    ct = FakeConnection("ctrader")
    hub, _ = _hub(ct, roles={SPOT_METALS: "ctrader"})
    hub.want("bullion", SPOT_METALS, ["CT|XAUUSD"])
    await hub.open()
    await asyncio.gather(hub.restart("ctrader"), hub.restart("ctrader"))
    assert [s for s in ct.opened if not s.closed] == [hub.stream(SPOT_METALS)]
    await hub.close()
    assert all(s.closed for s in ct.opened)


async def test_a_restart_after_the_hub_closed_opens_nothing() -> None:
    ct = FakeConnection("ctrader")
    hub, _ = _hub(ct, roles={SPOT_METALS: "ctrader"})
    hub.want("bullion", SPOT_METALS, ["CT|XAUUSD"])
    await hub.open()
    await hub.close()
    await hub.restart("ctrader")
    assert all(s.closed for s in ct.opened)
    assert hub.stream(SPOT_METALS) is None
