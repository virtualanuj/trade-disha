"""Keeps one ChainState per index fed from the tick bus, closes minutes, re-centres.

A second manager per index can keep the next expiry's chain for the page: built on
windows at that expiry and with no store or events, it re-centres the same way (at its
chains' own expiry) but writes no `chain_minutes` and announces no window change.

Re-centring (spec §18.1): when the spot's ATM has moved `recenter_strikes` or more from
the window centre, or the window's width is no longer the `strike_window` in force (both
are the `chain` parameters, read at each spot tick), resolve a new window from the master,
subscribe the new keys, unsubscribe the ones that fell out, and publish WindowChanged.
Subscription changes are async, so they are queued for the session to apply.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import Callable
from datetime import date

from tradedisha.core.events import EventBus, WindowChanged
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import SubscriptionChange
from tradedisha.core.instruments.models import Instrument, ResolvedIndex
from tradedisha.nse.instruments.resolve import (
    atm_strike,
    needs_recenter,
    option_expiries,
    resolve_index,
)
from tradedisha.nse.market.chain import ChainState
from tradedisha.nse.parameters import Chain
from tradedisha.nse.store.chain import ChainMinuteStore

log = logging.getLogger(__name__)


class ChainManager:
    """The index chains: option ticks into their `ChainState`, the spot moves the window,
    and each closed minute is written to `chain_minutes`."""

    def __init__(
        self,
        *,
        master: list[Instrument],
        resolved: dict[str, ResolvedIndex],
        today: date,
        params: Callable[[], Chain],
        conn: sqlite3.Connection | None,
        events: EventBus | None,
        on_subscription_change: Callable[[SubscriptionChange], None] | None = None,
    ) -> None:
        """`params` gives the `chain` parameters in force; `resolved` must have been made
        with their `strike_window`, and is the session's own dict: a re-centre replaces its
        entry, so the bias and flow see the new window. `on_subscription_change` runs on the
        tick path and must only queue (the session applies changes in a task of its own). A
        re-centre keeps a chain at its own expiry, the nearest or a later one; without `conn`
        no minute is written, and without `events` no window change is announced."""
        self._master = master
        self.resolved = resolved
        self._today = today
        self._params = params
        # the width each window was made with: a saved change of it makes a new window
        self._width = dict.fromkeys(resolved, params().strike_window)
        self.store = ChainMinuteStore(conn) if conn is not None else None
        self._events = events
        self._on_change = on_subscription_change
        self.chains: dict[str, ChainState] = {
            idx: ChainState.from_resolved(r) for idx, r in resolved.items()
        }
        # each chain's expiry by rank (0 the nearest), for its re-centres
        self._rank: dict[str, int] = {}
        for idx, chain in self.chains.items():
            expiries = option_expiries(master, idx, today)
            rank = expiries.index(chain.expiry) if chain.expiry in expiries else 0
            self._rank[idx] = rank
            if rank == 0 and rank + 1 < len(expiries):  # the current chain names the next one
                chain.next_expiry = expiries[1]
        self._spot_keys = {r.spot.instrument_key: idx for idx, r in resolved.items()}
        self._current_minute: dict[str, int] = {}
        # window changes heard with no event loop running, so not published: in the app a
        # loop always runs and this stays empty; synchronous tests read it instead
        self.pending_window_events: list[WindowChanged] = []
        self._tasks: set[asyncio.Task[None]] = set()
        self.minutes_written = 0  # `chain_minutes` rows written: a count for tests and logs

    # -- tick bus consumer ---------------------------------------------------

    def on_tick(self, st: StampedTick) -> None:
        """A spot tick sets the chain's spot and may re-centre; an option tick updates its
        leg. Other keys fall through untouched. A tick that opens a new minute closes the
        one before first, so the closed minute (its snapshot and its `chain_minutes` rows)
        is the chain as that minute left it: not moved by the new minute's first tick, nor
        re-centred by it."""
        t = st.tick
        idx = self._spot_keys.get(t.key)
        if idx is not None:
            chain = self.chains[idx]
            self._maybe_close_minute(idx, t.ts)
            chain.set_spot(t.ltp)
            self._maybe_recenter(idx, t.ltp)
            return
        for idx, chain in self.chains.items():
            if t.key in chain.key_set:
                self._maybe_close_minute(idx, t.ts)
                chain.apply(t)
                return

    # -- minute close ----------------------------------------------------------

    def _maybe_close_minute(self, idx: str, ts: int) -> None:
        """The index's first tick of a later minute closes the one before. There is no
        wall-clock flush: a quiet chain's minute waits for its next tick, and of a run of
        skipped minutes only the open one is closed."""
        minute = ts // 60_000
        current = self._current_minute.get(idx)
        if current is None:
            self._current_minute[idx] = minute
            return
        if minute > current:
            snap = self.chains[idx].close_minute(current * 60_000)
            if self.store is not None:
                self.minutes_written += self.store.write(self.chains[idx], snap)
            self._current_minute[idx] = minute

    # -- re-centring -----------------------------------------------------------

    def _maybe_recenter(self, idx: str, spot: float) -> None:
        """Once the ATM has moved `recenter_strikes`, or the width in force has changed: a new
        window around `spot` (state kept for strikes that stay), the key change queued, and
        `WindowChanged` published."""
        chain = self.chains[idx]
        p = self._params()
        new_atm = atm_strike(spot, chain.step)
        if self._width[idx] == p.strike_window and not needs_recenter(
            chain.atm, new_atm, chain.step, p.recenter_strikes
        ):
            return
        old = self.resolved[idx]
        new = resolve_index(
            self._master,
            idx,
            self._today,
            spot,
            strike_window=p.strike_window,
            expiry_rank=self._rank[idx],
        )
        self._width[idx] = p.strike_window
        old_keys, new_keys = set(old.option_keys), set(new.option_keys)
        self.resolved[idx] = new
        chain.set_window(new)
        change = SubscriptionChange(
            idx, add=sorted(new_keys - old_keys), remove=sorted(old_keys - new_keys)
        )
        log.info(
            "recentre %s atm %s -> %s (+%d/-%d)",
            idx,
            old.atm,
            new.atm,
            len(change.add),
            len(change.remove),
        )
        if self._on_change:
            self._on_change(change)
        if self._events is None:
            return
        event = WindowChanged(idx, new.atm, tuple(p.strike for p in new.strikes))
        # The tick path is synchronous: publish from a task, held in `_tasks` until done so it
        # is not collected mid-flight. Without a running loop the event is only kept.
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self.pending_window_events.append(event)
        else:
            task = loop.create_task(self._events.publish(event))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
