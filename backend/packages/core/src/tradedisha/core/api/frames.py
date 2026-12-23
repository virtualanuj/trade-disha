"""A market's part of the main socket (spec §10.2): the frames its ticks and events make
due, and its part of `hello`.

Each market module gives the hub one `FrameSource` (`AppModule.frames`). The hub keeps the
clients, the throttle, the stamps and the frames every app has (health, parameters,
signals, bias, charts, quotes, headlines); a source marks its own frames due on a
tick and sends them, throttled, when the hub's pusher calls `push`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tradedisha.core.api.ws import WsHub
    from tradedisha.core.engine.bias_common import BiasComputed
    from tradedisha.core.feed.bus import StampedTick
    from tradedisha.core.market.session import Session
    from tradedisha.core.store.users import User


@dataclass
class Throttle:
    """The pusher's intervals, and the hub's own channels' last sends (wall clock, ms)."""

    tick_ms: float  # at most `ws_tick_hz` price frames a second per channel
    chain_ms: float  # at most `ws_chain_hz` chain frames a second per channel
    last_trades_push: float = 0.0
    last_forming_push: float = 0.0


class FrameSource:
    """One market's frames. Every hook does nothing by default."""

    def __init__(self, hub: WsHub) -> None:
        self.hub = hub

    def for_user(self, user: User) -> bool:
        """Whether this user is sent the source's frames and its part of `hello`. A source
        that says no to some passes it to the hub with each frame (`to`)."""
        return True

    def attach(self, session: Session) -> None:
        """Join the session's market part's listener lists (at once, and on a new day's
        session)."""

    def on_tick(self, st: StampedTick) -> bool:
        """Mark what a tick makes due; True: the tick is this market's, and no later
        source needs to look at it. Runs on every tick: no frame here."""
        return False

    def push(self, th: Throttle, now: int) -> None:
        """Send each throttled frame that is due at wall-clock `now`."""

    def on_params(self) -> None:
        """New parameters are in force; their own frame is already queued."""

    def every_second(self) -> None:
        """The once-a-second frames (an index's details when they moved)."""

    def hello(self, user: User) -> dict[str, object]:
        """The source's keys of that user's `hello` snapshot."""
        return {}

    def latest_bias(self) -> list[BiasComputed]:
        """The market's latest bias per index or contract, for `hello`."""
        return []

    def drop_pending(self) -> None:
        """Nobody is connected: forget what was due, the next `hello` carries it."""
