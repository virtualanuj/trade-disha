"""The next expiry's option chains while some page shows them (spec §16.2, §17.3).

One `ChainManager` per index at the expiry after the nearest, view only: no
`chain_minutes`, no window events, and nothing reads it but the page. The first watcher
builds it around the current chain's spot and queues the subscription of its window; the
last one leaving drops it and queues the removal of the keys it has then. Both go through
the session's subscription queue, behind any re-centre already queued, so no key is left
on the feed. Its ticks are not recorded (`owns`): nothing would read them.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date

from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import SubscriptionChange
from tradedisha.core.instruments.models import Instrument
from tradedisha.nse.instruments.resolve import ResolutionError, resolve_index
from tradedisha.nse.market.chain import ChainState
from tradedisha.nse.market.chain_manager import ChainManager
from tradedisha.nse.parameters import Chain

NEXT_LABEL = " next"  # a subscription change for a next expiry's chain: "NIFTY next"
NOT_STARTED = "Feed not started"  # the one reason that passes: the page tries again


class NextChainUnavailableError(Exception):
    """Why the next expiry's chain cannot be shown; the message is the page's text."""


class NextExpiryChains:
    """The next expiry's chain of each index being watched, and how many pages watch it."""

    def __init__(
        self,
        *,
        master: list[Instrument],
        today: date,
        params: Callable[[], Chain],
        queue: Callable[[SubscriptionChange], None],
    ) -> None:
        """`params` gives the `chain` parameters in force, the current chain's own; `queue`
        takes the subscription changes, in order (the session's queue)."""
        self._master = master
        self._today = today
        self._params = params
        self._queue = queue
        self.chains: dict[str, ChainManager] = {}
        self.watchers: dict[str, int] = {}
        # every key ever subscribed for a next expiry this session: kept after the last page
        # leaves, so a tick that arrives before the unsubscribe is still known as one
        self._keys: set[str] = set()

    def on_tick(self, st: StampedTick) -> None:
        for mgr in list(self.chains.values()):
            mgr.on_tick(st)

    def watch(self, index: str, current: ChainState) -> ChainState:
        """A page shows the index's next expiry: built on the first, shared after.
        Raises `NextChainUnavailableError` when the index has no later expiry."""
        mgr = self.chains.get(index)
        if mgr is None:
            spot = current.spot if current.spot is not None else current.atm
            try:
                r = resolve_index(
                    self._master,
                    index,
                    self._today,
                    spot,
                    strike_window=self._params().strike_window,
                    expiry_rank=1,
                )
            except ResolutionError:
                raise NextChainUnavailableError("No next expiry") from None
            mgr = ChainManager(
                master=self._master,
                resolved={index: r},
                today=self._today,
                params=self._params,
                conn=None,
                events=None,
                on_subscription_change=self._relabel,
            )
            mgr.chains[index].set_spot(spot)
            self.chains[index] = mgr
            self._keys.update(r.option_keys)
            self._queue(SubscriptionChange(index + NEXT_LABEL, sorted(r.option_keys), []))
        self.watchers[index] = self.watchers.get(index, 0) + 1
        return mgr.chains[index]

    def unwatch(self, index: str) -> None:
        """A page stopped showing it; the last one drops the chain and its keys. One call
        too many does nothing."""
        left = self.watchers.get(index, 0) - 1
        if left > 0:
            self.watchers[index] = left
            return
        self.watchers.pop(index, None)
        mgr = self.chains.pop(index, None)
        if mgr is not None:
            keys = sorted(mgr.resolved[index].option_keys)
            self._queue(SubscriptionChange(index + NEXT_LABEL, [], keys))

    def owns(self, key: str) -> bool:
        """The key is a next expiry's option (its ticks are not recorded). The current
        chain's never are: within a session the two expiries do not change."""
        return key in self._keys

    def manager(self, label: str) -> ChainManager | None:
        """The manager a subscription change's label names, if it is a next expiry's."""
        if not label.endswith(NEXT_LABEL):
            return None
        return self.chains.get(label.removesuffix(NEXT_LABEL))

    def _relabel(self, change: SubscriptionChange) -> None:
        """A re-centre of a next expiry's chain, labelled as its own."""
        self._keys.update(change.add)
        self._queue(replace(change, index=change.index + NEXT_LABEL))
