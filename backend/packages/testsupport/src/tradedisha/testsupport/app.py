"""The running app behind the `client` fixture: its state, its tick bus, and waits on it.

The synthetic feed runs on the app's own event loop in another thread, so a test waits for
a condition (`wait_until`) rather than sleeping for a guess, and calls into the loop through
`client.portal`.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable

from fastapi.testclient import TestClient

from tradedisha.bullion.market.part import BullionMarket
from tradedisha.core.api.ws import WsHub
from tradedisha.core.app_state import AppState
from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.engine.aggregator import Bias
from tradedisha.core.engine.bias_common import BiasComputed, OverlayPoint
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick
from tradedisha.core.market.session import Session
from tradedisha.macro.market.part import MacroMarket
from tradedisha.nse.api.frames import NseFrames
from tradedisha.nse.market.part import NseMarket


def app_state(client: TestClient) -> AppState:
    """The app's long-lived state (`app.state.td`), typed."""
    state: AppState = client.app.state.td  # type: ignore[attr-defined]
    return state


def feed_session(client: TestClient) -> Session:
    """The running feed session. It is replaced on a new day: read it again after a login."""
    return app_state(client).session


def nse_of(session: Session) -> NseMarket:
    """A session's NSE market, which the test's app must have."""
    part = NseMarket.of(session)
    assert part is not None, "the app has no NSE market"
    return part


def bullion_of(session: Session) -> BullionMarket:
    """A session's bullion market, which the test's app must have."""
    part = BullionMarket.of(session)
    assert part is not None, "the app has no bullion market"
    return part


def macro_of(session: Session) -> MacroMarket:
    """A session's macro market, which the test's app must have."""
    part = MacroMarket.of(session)
    assert part is not None, "the app has no macro market"
    return part


def nse_frames(hub: WsHub) -> NseFrames:
    """The hub's NSE frame source (`nse:api/frames.py`)."""
    return next(s for s in hub.sources if isinstance(s, NseFrames))


def nse(client: TestClient) -> NseMarket:
    """The running session's NSE market (read it again after a new day's login)."""
    return nse_of(feed_session(client))


def bullion(client: TestClient) -> BullionMarket:
    """The running session's bullion market (read it again after a new day's login)."""
    return bullion_of(feed_session(client))


def publish(client: TestClient, tick: Tick, t_in: int | None = None) -> None:
    """Put one tick on the bus, on the app's loop, as the feed would."""
    assert client.portal is not None
    stamped = StampedTick(tick, epoch_ms_now() if t_in is None else t_in)
    client.portal.call(feed_session(client).tick_bus.publish, stamped)


def wait_until(check: Callable[[], bool], timeout: float = 3.0, what: str = "condition") -> None:
    """Poll `check` until it holds; fail after `timeout` seconds."""
    end = time.monotonic() + timeout
    while not check():
        if time.monotonic() > end:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.01)


async def eventually(check: Callable[[], bool], what: str = "condition") -> None:
    """`wait_until` for a test running on the loop itself (3 s at most)."""
    end = time.monotonic() + 3.0
    while not check():
        if time.monotonic() > end:
            raise AssertionError(f"timed out waiting for {what}")
        await asyncio.sleep(0.01)


def chain_priced(client: TestClient, index: str = "NIFTY") -> bool:
    """Every call and put in the index's window has a price."""
    chains = nse(client).chains
    if chains is None or index not in chains.chains:
        return False
    rows = chains.chains[index].rows.values()
    return bool(rows) and all(r.ce.ltp is not None and r.pe.ltp is not None for r in rows)


def wait_for_chain(client: TestClient, index: str = "NIFTY") -> None:
    """Wait until the synthetic feed has priced the index's whole window."""
    wait_until(lambda: chain_priced(client, index), what=f"the {index} chain to be priced")


def hold_option_prices(client: TestClient) -> None:
    """Stop the feed's option ticks; the index keeps ticking, so the feed stays live.

    An option's price then stays where it is, so a signal or paper trade opened on it cannot
    reach its target or stop while the test looks at it (the random walk would otherwise
    hit a tight level now and then and the trade would be gone).
    """
    wait_for_chain(client)
    s = feed_session(client)
    chains = nse_of(s).chains
    assert chains is not None
    assert s.provider is not None
    assert client.portal is not None
    keys = [k for chain in chains.chains.values() for k in chain.key_set]
    client.portal.call(s.provider.unsubscribe, keys)


def _last_minute(s: Session) -> int:
    return s.clock.now_ms() // 60_000 * 60_000 - 60_000


def fire_index_signal(client: TestClient, index: str = "NIFTY") -> str:
    """Push a strong bullish minute through the real signal engine, on the app's loop;
    returns the signal id."""

    def fire() -> str:
        s = feed_session(client)
        signals = nse_of(s).signals
        assert signals is not None
        minute_ts = _last_minute(s)
        bias = Bias(0.8, "Bullish", 80, {}, {}, [], False)
        overlay = OverlayPoint(minute_ts, None, None, None, None, 0)
        signals.on_bias(BiasComputed(index, minute_ts, bias, overlay))
        assert signals.gates[index].fired, signals.gates[index]
        return signals.active[index].id

    assert client.portal is not None
    return client.portal.call(fire)


def fire_shadow_signal(client: TestClient, index: str = "NIFTY") -> str:
    """A setup plus agreeing order flow, through the real shadow engine, on the app's loop."""

    def fire() -> str:
        s = feed_session(client)
        shadow = nse_of(s).shadow_signals
        assert shadow is not None
        minute_ts = _last_minute(s)
        bias = Bias(0.4, "Bullish", 40, {}, {}, [], False)
        overlay = OverlayPoint(minute_ts, None, None, None, None, 0)
        shadow.on_bias(BiasComputed(index, minute_ts, bias, overlay))
        now = s.clock.now_ms()
        shadow.on_flow(index, now, 0.9)
        shadow.on_flow(index, now + 5000, 0.9)
        assert index in shadow.active, shadow.gates.get(index)
        return shadow.active[index].id

    assert client.portal is not None
    return client.portal.call(fire)


def open_index_trade(client: TestClient) -> tuple[str, str]:
    """Fire a NIFTY signal on held option prices and paper-trade it; (trade id, signal id).

    The trade stays open until the test closes it or publishes a price at a level."""
    hold_option_prices(client)
    sid = fire_index_signal(client)
    r = client.post("/api/paper-trades", json={"signal_id": sid})
    assert r.status_code == 201, r.text
    return str(r.json()["id"]), sid
