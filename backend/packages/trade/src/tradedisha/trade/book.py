"""One market's paper trades, of every trader (spec §8.11). The market drives one book; behind
it each trader has a `PaperTradeManager` of their own, on the market's rules and prices, with
their own trades and bank.

Where people sign in, a signal is offered to each trader until it ends by itself: taking it
ends it for the one who took it. With accounts off there is only the owner, and taking a
signal ends it in the market's engine, which frees the market for the next one.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import date
from typing import TYPE_CHECKING

from tradedisha.core.engine.bias_common import BiasComputed
from tradedisha.core.engine.signal_common import Direction, ManualContract, Signal, SignalStore
from tradedisha.core.engine.trading import BookSpec, SignalSource
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import SubscriptionChange
from tradedisha.core.store.users import OWNER_ID
from tradedisha.trade.trades import PaperTrade, PaperTradeManager, PaperTradeStore

if TYPE_CHECKING:
    from tradedisha.trade.bank import PaperBank
    from tradedisha.trade.parameters import TradeParams

OnTaken = Callable[[int, Signal], None]


def as_seen(store: PaperTradeStore, s: Signal) -> Signal:
    """The signal as that trader finds it: one they took is `traded`, whatever became of it
    for the others."""
    if s.status == "traded":
        return s
    at = store.taken(s.id)
    return s if at is None else replace(s, status="traded", status_ts=at)


class _SeenSignals(SignalStore):
    def __init__(self, conn: sqlite3.Connection, trades: PaperTradeStore) -> None:
        super().__init__(conn)
        self._trades = trades

    def get(self, signal_id: str) -> Signal | None:
        s = super().get(signal_id)
        return as_seen(self._trades, s) if s else None


class OwnSignals:
    """A market's signals for one of several traders: those they took are no longer on offer to
    them, and stay on offer to the rest. The trade itself records that it was taken."""

    def __init__(
        self, source: SignalSource, conn: sqlite3.Connection, user_id: int, on_taken: OnTaken
    ) -> None:
        self._source = source
        self._user_id = user_id
        self._trades = PaperTradeStore(conn, user_id)
        self._on_taken = on_taken
        self.store = _SeenSignals(conn, self._trades)

    @property
    def active(self) -> Mapping[str, Signal]:
        return {k: s for k, s in self._source.active.items() if self._trades.taken(s.id) is None}

    def mark_traded(self, signal_id: str, now_ms: int) -> Signal | None:
        s = next((s for s in self._source.active.values() if s.id == signal_id), None)
        if s is None:
            return None
        taken = replace(s, status="traded", status_ts=now_ms)
        self._on_taken(self._user_id, taken)
        return taken

    def levels_at(self, s: Signal, price: float) -> tuple[float, float]:
        return self._source.levels_at(s, price)

    def manual_contract(
        self, index: str, direction: Direction, strike: float | None, contract: str | None = None
    ) -> ManualContract | None:
        return self._source.manual_contract(index, direction, strike, contract)

    def trade_contract(self, s: Signal) -> ManualContract | None:
        return self._source.trade_contract(s)

    def default_levels(self, c: ManualContract, price: float) -> tuple[float, float]:
        return self._source.default_levels(c, price)


class TradersBook[P]:
    """A `TradeBook` over the traders' managers. A manager is made at start for the owner and
    for everyone with a trade open here, still allowed in or not, and for anyone else at their
    first request."""

    def __init__(
        self,
        spec: BookSpec[P],
        *,
        conn: sqlite3.Connection,
        trade_params: Callable[[], TradeParams],
        bank: Callable[[int], PaperBank],
        on_trade: Callable[[PaperTrade], None],
        on_taken: OnTaken | None = None,
        carry: bool = True,
    ) -> None:
        """`bank` is a trader's, by their id. `on_taken` hears of each signal taken where it
        stays on offer to others; None: accounts are off."""
        self.rules = spec.rules
        self._spec = spec
        self._conn = conn
        self._trade_params = trade_params
        self._bank = bank
        self._on_trade = on_trade
        self._on_taken = on_taken
        self._carry = carry
        self._managers: dict[int, PaperTradeManager[P]] = {}
        self._biases: dict[str, BiasComputed] = {}  # each market's latest, for a new manager
        self._restoring = False
        holders = PaperTradeStore.holders(conn)
        for user_id in sorted({OWNER_ID, *(u for u, index in holders if spec.rules.owns(index))}):
            self.of(user_id)

    def of(self, user_id: int) -> PaperTradeManager[P]:
        """That trader's trades in this market."""
        found = self._managers.get(user_id)
        if found is None:
            found = self._managers[user_id] = self._open(user_id)
            for b in self._biases.values():
                found.on_bias(b)
        return found

    def _open(self, user_id: int) -> PaperTradeManager[P]:
        s = self._spec
        signals = s.signals
        if self._on_taken is not None:
            signals = OwnSignals(signals, self._conn, user_id, self._on_taken)
        self._restoring = True
        try:
            return PaperTradeManager(
                rules=s.rules,
                clock=s.clock,
                params=s.params,
                signals=signals,
                price=s.price,
                feed_live=s.feed_live,
                enforce_hours=s.enforce_hours,
                last_recorded=s.last_recorded,
                hold=self._hold if s.hold else None,
                conn=self._conn,
                trade_params=self._trade_params,
                on_trade=self._on_trade,
                bank=self._bank(user_id),
                carry=self._carry,
                user_id=user_id,
            )
        finally:
            self._restoring = False

    def _hold(self, change: SubscriptionChange) -> None:
        """A contract is asked for with its first trade and let go with its last. A trade that
        ends while the managers are restored was never held: the feed starts on `held_keys`."""
        if self._restoring or self._spec.hold is None:
            return
        held = set(self.held_keys())
        add = [k for k in change.add if k not in held]
        remove = [k for k in change.remove if k not in held]
        if add or remove:
            self._spec.hold(SubscriptionChange(change.index, add=add, remove=remove))

    # -- what the market drives ----------------------------------------------------------

    def on_tick(self, st: StampedTick) -> None:
        for m in self._managers.values():
            m.on_tick(st)

    def on_bias(self, b: BiasComputed) -> None:
        self._biases[b.index] = b
        for m in self._managers.values():
            m.on_bias(b)

    def tick(self, now_ms: int) -> None:
        for m in self._managers.values():
            m.tick(now_ms)

    def mark_gap(self) -> None:
        for m in self._managers.values():
            m.mark_gap()

    def held_keys(self) -> list[str]:
        return list(dict.fromkeys(k for m in self._managers.values() for k in m.held_keys()))

    def expired(self) -> list[tuple[str, date]]:
        return list(dict.fromkeys(x for m in self._managers.values() for x in m.expired()))
