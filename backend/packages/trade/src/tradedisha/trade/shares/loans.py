"""The loans behind shares bought with borrowed money (spec §8.15): a day's interest, the margin
worked out from each evening's closing price, the call when the bank cannot give what is missing,
and paying a loan off.

All of it is worked out from what is stored, so a day the app missed is done at the next start,
and doing it twice changes nothing.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import TYPE_CHECKING

from tradedisha.core.clock import ms_to_ist
from tradedisha.core.store.db import transaction
from tradedisha.trade.shares.charges import share_out
from tradedisha.trade.shares.funding import interest_for, margin_for, too_far
from tradedisha.trade.shares.store import (
    INTEREST_ID,
    BankMove,
    Levels,
    MoveKind,
    ShareStore,
)

if TYPE_CHECKING:
    from tradedisha.core.engine.share_book import ShareBookSpec, ShareQuote
    from tradedisha.trade.parameters import ShareFunding
    from tradedisha.trade.shares.events import EventDesk
    from tradedisha.trade.shares.lots import Lot

log = logging.getLogger(__name__)


@dataclass
class LoanDesk:
    """The loans of one session's share book. `held` is its open lots, `free` what the bank can
    give now, and `reload` has the book read its lots and levels again after they changed."""

    store: ShareStore
    spec: ShareBookSpec
    params: Callable[[], ShareFunding]
    events: EventDesk
    held: Callable[[], Sequence[Lot]]
    free: Callable[[], float]
    reload: Callable[[], None]
    _next: date | None = None  # the first day whose interest is not charged yet
    _asked: set[tuple[str, date]] = field(default_factory=set)  # closing prices looked up

    def _loans(self) -> dict[str, list[Lot]]:
        """The lots with a loan, by symbol."""
        out: dict[str, list[Lot]] = {}
        for x in self.held():
            if x.product == "MTF":
                out.setdefault(x.symbol, []).append(x)
        return out

    def _closes(self, day: date) -> int:
        return self.spec.day.closes(day)

    def _over(self, day: date) -> int:
        """When the closing price is out, and nothing more is bought at it (spec §8.16)."""
        return self.spec.day.over(day)

    # -- interest ---------------------------------------------------------------------------

    def a_day(self, borrowed: float) -> float:
        """What borrowing this much costs a day."""
        p = self.params()
        return interest_for(borrowed, slab=p.interest_slab, each=p.interest_per_day)

    def charge(self, now: int) -> bool:
        """The interest of every day that is over, weekends and holidays included. True: some
        was charged."""
        if self._next is None:
            self._next = self._first_day(now)
        if now < self._closes(self._next):
            return False
        lots = {x.id: x for x in self.store.funded_lots() if not x.intraday}
        did = False
        while now >= self._closes(self._next):
            did = self._charge_day(self._next, lots) or did
            self._next += timedelta(days=1)
        if did:
            self.reload()
        return did

    def _first_day(self, now: int) -> date:
        last = self.store.last_interest()
        if last is not None:
            return date.fromisoformat(last) + timedelta(days=1)
        settled = [x.settles_on for x in self.store.funded_lots() if not x.intraday]
        today = ms_to_ist(now).date()
        return min([date.fromisoformat(day) for day in settled] + [today])

    def _charge_day(self, day: date, lots: dict[str, Lot]) -> bool:
        """A day's interest on all that was borrowed that day, shared over its lots."""
        owing = [x for x in lots.values() if self._owes(x, day)]
        cost = self.a_day(sum(x.borrowed for x in owing))
        if not cost:
            return False
        parts = share_out(cost, [x.borrowed for x in owing])
        with transaction(self.store.conn):
            for x, part in zip(owing, parts, strict=True):
                lots[x.id] = replace(x, interest=round(x.interest + part, 2))
                self.store.put_lot(lots[x.id])
            self._move(
                "INTEREST", f"{INTEREST_ID}{day.isoformat()}", "", 0, self._closes(day), cash=-cost
            )
        return True

    def _owes(self, x: Lot, day: date) -> bool:
        """The broker's money is out from the day the purchase settles, and back on the day the
        sale does. A bonus share stands for a part of one that was bought before."""
        if x.settles_on > day.isoformat() and x.event_id is None:
            return False
        if x.sold_day is None:
            return True
        return self.spec.clock.settlement_day(date.fromisoformat(x.sold_day)) > day

    # -- the evening --------------------------------------------------------------------------

    def review(self, now: int, *, late: bool) -> bool:
        """Work out the margin of each share again, once for the last trading day that is over,
        its last session included, at its closing price. `late`: company events have been done
        since, so also those that waited for one, and at the first price after it those whose
        closing price is not known. True: a margin or a call changed."""
        clock = self.spec.clock
        day = ms_to_ist(now).date()
        if not clock.is_trading_day(day) or now < self._over(day):
            day = clock.trading_day_before(day)
        did = False
        for symbol, lots in self._loans().items():
            if not any(
                x.ts <= self._over(day) and (x.marked or "") < day.isoformat() for x in lots
            ):
                continue
            if self.events.expected(symbol, day) or self.events.paused(symbol):
                continue
            price = self._closing_price(lots[0].key, day)
            if price is None and late:
                price = self._price_after(symbol, lots[0].key, day)
            if price is not None:
                did = self._mark(symbol, lots, price, day, now) or did
        return did

    def _closing_price(self, key: str, day: date) -> float | None:
        q = self.spec.quote(key)
        if q is not None and ms_to_ist(q.ts).date() == day:
            return q.ltp
        if (key, day) in self._asked:
            return None
        self._asked.add((key, day))
        price = self.spec.last_recorded(key, self._over(day))
        return price.ltp if price is not None and ms_to_ist(price.ts).date() == day else None

    def _price_after(self, symbol: str, key: str, day: date) -> float | None:
        q = self.spec.quote(key)
        if q is None or q.ts <= self._over(day) or self.events.waits(symbol, q):
            return None
        if self.spec.enforce_hours and not self.spec.clock.in_session(q.ts):
            return None
        return q.ltp

    def _need(self, symbol: str, lots: Sequence[Lot], price: float) -> float:
        """The margin these shares must have at a price."""
        cost, borrowed = sum(x.cost for x in lots), sum(x.borrowed for x in lots)
        terms = self.spec.share(symbol)
        pct = terms.mtf_pct if terms else None
        if pct is None:  # off the broker's list since: as when it was bought
            pct = 100 * (cost - borrowed) / cost
        value = price * sum(x.qty for x in lots)
        return margin_for(cost=cost, value=value, borrowed=borrowed, pct=pct)

    def _mark(self, symbol: str, lots: Sequence[Lot], price: float, day: date, now: int) -> bool:
        """Free the margin not needed any more, or take what is missing from the bank. What the
        bank cannot give is called for; a call that is open keeps its day."""
        margin = round(sum(x.margin for x in lots), 2)
        change = round(self._need(symbol, lots, price) - margin, 2)
        gives = min(change, max(self.free(), 0.0)) if change > 0 else change
        due = min((x.call_due for x in lots if x.call_due), default=None)
        was = due
        if gives < change:
            due = due or self._call_day(day)
            if was is None:
                log.warning("paper %s: margin call, due %s", symbol, due)
        else:
            due = None
        marked = [replace(x, marked=day.isoformat(), call_due=due) for x in lots]
        self._put(symbol, marked, margin, gives, now)
        return bool(gives) or due != was

    def _call_day(self, day: date) -> str:
        for _ in range(self.params().call_days):
            day = self.spec.clock.next_trading_day(day)
        return day.isoformat()

    def _put(
        self, symbol: str, lots: Sequence[Lot], margin: float, change: float, now: int
    ) -> None:
        """Store the lots, with the margin changed by `change` and shared over them by cost."""
        parts = share_out(round(margin + change, 2), [x.cost for x in lots])
        with transaction(self.store.conn):
            for x, part in zip(lots, parts, strict=True):
                self.store.put_lot(replace(x, margin=part))
            if change:
                on = lots[0].marked or lots[0].day
                self._move("TOPUP", f"margin-{symbol}-{on}", symbol, 0, now, held=change)
        self.reload()

    # -- a call ----------------------------------------------------------------------------------

    def meet(self, now: int) -> bool:
        """End the calls that the bank can meet now, or that the price has. True: one ended."""
        did = False
        for symbol, lots in self._loans().items():
            q = self.spec.quote(lots[0].key)
            if q is None or not any(x.call_due for x in lots) or self.events.waits(symbol, q):
                continue
            short = self.short(symbol, lots, q)
            if short > max(self.free(), 0.0):
                continue
            margin = round(sum(x.margin for x in lots), 2)
            self._put(symbol, [replace(x, call_due=None) for x in lots], margin, short, now)
            did = True
        return did

    def short(self, symbol: str, lots: Sequence[Lot], q: ShareQuote) -> float:
        """The margin missing at the price now."""
        margin = sum(x.margin for x in lots)
        return max(round(self._need(symbol, lots, q.ltp) - margin, 2), 0.0)

    def called(self) -> dict[str, date]:
        """The shares with a call open, and the day each must be met by."""
        out = {}
        for symbol, lots in self._loans().items():
            due = min((x.call_due for x in lots if x.call_due), default=None)
            if due is not None:
                out[symbol] = date.fromisoformat(due)
        return out

    def lost_too_much(self, key: str, q: ShareQuote) -> list[str]:
        """The shares of this key whose loss is more than the broker lets the margin bear."""
        limit = self.params().loss_limit_pct
        return [
            symbol
            for symbol, lots in self._loans().items()
            if lots[0].key == key
            and too_far(
                cost=sum(x.cost for x in lots),
                value=q.ltp * sum(x.qty for x in lots),
                margin=sum(x.margin for x in lots),
                limit_pct=limit,
            )
        ]

    # -- paying a loan off -------------------------------------------------------------------------

    def pay_off(self, symbol: str, lots: Sequence[Lot], fee: float, now: int) -> None:
        """The trader's money takes the broker's place, and the shares are a delivery holding.
        `fee` is for freeing them, and counts with their interest."""
        fees = share_out(fee, [x.cost for x in lots])
        margin = round(sum(x.margin for x in lots), 2)
        cost = round(sum(x.cost for x in lots), 2)
        levels = self.store.levels()
        with transaction(self.store.conn):
            for x, part in zip(lots, fees, strict=True):
                self.store.put_lot(
                    replace(
                        x,
                        product="DELIVERY",
                        margin=0.0,
                        borrowed=0.0,
                        interest=round(x.interest + part, 2),
                        marked=None,
                        call_due=None,
                    )
                )
            if (symbol, "MTF") in levels:
                if (symbol, "DELIVERY") not in levels:
                    self.store.put_levels(symbol, "DELIVERY", levels[symbol, "MTF"])
                self.store.put_levels(symbol, "MTF", Levels())
            qty = sum(x.qty for x in lots)
            self._move(
                "PAYOFF",
                f"payoff-{symbol}-{now}",
                symbol,
                qty,
                now,
                cash=round(-cost - fee, 2),
                held=-margin,
                charges=fee,
            )
        self.reload()

    def _move(
        self,
        kind: MoveKind,
        order_id: str,
        symbol: str,
        qty: int,
        ts: int,
        **money: float,
    ) -> None:
        none = {"cash": 0.0, "held": 0.0, "due": 0.0, "usable": 0.0, "charges": 0.0}
        self.store.add_move(
            BankMove(
                ts=ts,
                kind=kind,
                order_id=order_id,
                symbol=symbol,
                qty=qty,
                due_on=None,
                **{**none, **money},
            )
        )
