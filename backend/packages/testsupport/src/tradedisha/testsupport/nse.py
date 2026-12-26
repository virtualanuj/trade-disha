"""The NSE market in a running app (needs `tradedisha.nse`): its part, its frames, a
priced chain, and signals and trades pushed through the real engines."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tradedisha.core.api.ws import WsHub
from tradedisha.core.engine.aggregator import Bias
from tradedisha.core.engine.bias_common import BiasComputed, OverlayPoint
from tradedisha.core.market.session import Session
from tradedisha.nse.api.frames import NseFrames
from tradedisha.nse.market.part import NseMarket
from tradedisha.testsupport.app import feed_session, wait_until


def nse_of(session: Session) -> NseMarket:
    """A session's NSE market, which the test's app must have."""
    part = NseMarket.of(session)
    assert part is not None, "the app has no NSE market"
    return part


def nse_frames(hub: WsHub) -> NseFrames:
    """The hub's NSE frame source (`nse:api/frames.py`)."""
    return next(s for s in hub.sources if isinstance(s, NseFrames))


def nse(client: TestClient) -> NseMarket:
    """The running session's NSE market (read it again after a new day's login)."""
    return nse_of(feed_session(client))


def _chain_priced(client: TestClient, index: str = "NIFTY") -> bool:
    """Every call and put in the index's window has a price."""
    chains = nse(client).chains
    if chains is None or index not in chains.chains:
        return False
    rows = chains.chains[index].rows.values()
    return bool(rows) and all(r.ce.ltp is not None and r.pe.ltp is not None for r in rows)


def wait_for_chain(client: TestClient, index: str = "NIFTY") -> None:
    """Wait until the synthetic feed has priced the index's whole window."""
    wait_until(lambda: _chain_priced(client, index), what=f"the {index} chain to be priced")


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
    """The start of a minute that closes this instant: the signal engines fire nothing on a
    minute evaluated long after it closed (spec §5.3), and a test pushes its minute at any
    second of the clock."""
    return s.clock.now_ms() - 60_000


def fire_index_signal(client: TestClient, index: str = "NIFTY") -> str:
    """Push a strong bullish minute through the real signal engine, on the app's loop;
    returns the signal id. From then on that engine hears only the test: a real minute closing
    now would reverse the signal."""

    def fire() -> str:
        s = feed_session(client)
        signals = nse_of(s).signals
        assert signals is not None
        if signals.on_bias in s.bias_listeners:
            s.bias_listeners.remove(signals.on_bias)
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
