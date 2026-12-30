"""Company events on the shares held (spec §30.2): what the broker lists is kept, and done once
its ex-date comes, so an event known beforehand needs no answer on the day.

News can be late, and a split's price then looks like a fall. So a share held overnight whose
price does not fit yesterday's close, or whose ISIN changed, with no event to say why, is in
doubt: its target, stop and sales wait until the event is known or the trader says otherwise.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import TYPE_CHECKING, Literal

from tradedisha.core.clock import ms_to_ist
from tradedisha.core.engine.share_book import CompanyEvent
from tradedisha.core.engine.signal_common import round_to_tick
from tradedisha.core.store.db import transaction
from tradedisha.trade.shares.actions import (
    as_they_were,
    dividend_tax,
    entitled,
    rescale,
    restate,
    year_start,
)
from tradedisha.trade.shares.lots import EVENT_ORDER, KEPT, Lot
from tradedisha.trade.shares.store import BankMove, ShareEvent, ShareStore

if TYPE_CHECKING:
    from tradedisha.core.clock import MarketClock
    from tradedisha.core.engine.share_book import ShareBookSpec, ShareQuote
    from tradedisha.trade.parameters import ShareEvents

log = logging.getLogger(__name__)

# a price base this far from yesterday's close is no usual opening: the smallest bonus in use,
# 1 for 10, moves it by 1.1
OUT_OF_LINE = 1.08
SOLD_LATELY_DAYS = 7  # a share just sold is still asked about: its event may be listed late
SHOWN_DAYS = 30  # events done are shown this long
NOT_LISTED = "Not listed"
# on one day a dividend is paid on the shares as they were, and a bonus on the split ones
_ORDER = {"DIVIDEND": 0, "SPLIT": 1, "BONUS": 2, "OTHER": 3}


@dataclass
class _Day:
    """What is known of a share held overnight, for one session."""

    close: float | None  # the last price of the trading day before; None: not recorded
    looked: bool = False  # today's price was compared with it


@dataclass
class EventDesk:
    """The events of one session's share book. `reload` has the book read its lots and levels
    again after they changed."""

    store: ShareStore
    spec: ShareBookSpec
    params: Callable[[], ShareEvents]
    reload: Callable[[], None]
    _days: dict[str, _Day] = field(default_factory=dict)
    _day: str = ""  # the market day those are for
    _coming: list[ShareEvent] = field(default_factory=list)
    _doubts: dict[str, ShareEvent] = field(default_factory=dict)  # by symbol

    @property
    def _clock(self) -> MarketClock:
        return self.spec.clock

    def _today(self) -> str:
        return self._clock.today().isoformat()

    # -- a session's start ------------------------------------------------------------------

    def start(self) -> None:
        """Follow the shares held to their symbols and keys of today, and note the ones that
        changed."""
        held = self._look_back()
        with transaction(self.store.conn):
            for symbol in dict.fromkeys(x.symbol for x in held):
                self._follow(symbol, next(x.key for x in held if x.symbol == symbol))
        self._read()
        self.reload()

    def _look_back(self) -> list[Lot]:
        """Note what the shares held overnight last traded at. Returns every kept lot."""
        held = [x for x in self.store.open_lots() if x.product in KEPT]
        self._day = self._today()
        for symbol in dict.fromkeys(x.symbol for x in held if x.day < self._day):
            key = next(x.key for x in held if x.symbol == symbol)
            self._days[symbol] = _Day(self._last_close(key, self._clock.today()))
        return held

    def _last_close(self, key: str, day: date) -> float | None:
        """The last price of the trading day before `day`; None: not recorded."""
        # before the pre-open, whose auction already trades at the day's own prices
        price = self.spec.last_recorded(key, self.spec.day.starts(day) - 1)
        if price is None:
            return None
        on_time = ms_to_ist(price.ts).date() == self._clock.trading_day_before(day)
        return price.ltp if on_time else None

    def _follow(self, symbol: str, key: str) -> None:
        terms = self.spec.share(symbol)
        if terms is None:
            new = self.spec.symbol_of(key)
            if new is not None and new != symbol:
                log.warning("paper %s has a new symbol: %s", symbol, new)
                self.store.rename(symbol, new)
                if symbol in self._days:
                    self._days[new] = self._days.pop(symbol)
            elif not self.store.has_event(symbol, NOT_LISTED):
                self._add(symbol, "OTHER", NOT_LISTED, "it is not on the exchange's list any more")
            return
        if terms.key != key:
            self.store.rekey(symbol, terms.key)
            self._add(symbol, "SUSPECT", "ISIN", f"its ISIN is now {terms.key.partition('|')[2]}")

    def _add(self, symbol: str, kind: Literal["OTHER", "SUSPECT"], label: str, note: str) -> None:
        self.store.add_event(
            ShareEvent(
                symbol=symbol,
                kind=kind,
                ex_day=self._today(),
                label=label,
                note=note,
                state="by_hand",
                seen_ts=self._clock.now_ms(),
            )
        )

    def _read(self) -> None:
        open_ = self.store.events(("coming", "by_hand"))
        self._coming = [e for e in open_ if e.state == "coming"]
        self._doubts = {e.symbol: e for e in open_ if e.kind == "SUSPECT"}

    # -- what the broker lists ----------------------------------------------------------------

    def take(self, symbol: str, events: Sequence[CompanyEvent]) -> bool:
        """Keep what matters of a share's list, forget what was called off, and do what is due.
        True: something changed."""
        today = self._clock.today()
        lots = self.store.kept_lots(symbol)
        was = self.store.events(symbol=symbol)
        with transaction(self.store.conn):
            listed = {(e.kind, e.ex_day.isoformat(), e.label) for e in events}
            for old in was:
                if old.state == "coming" and (old.kind, old.ex_day, old.label) not in listed:
                    self.store.drop_event(old.id)
            for e in events:
                day = e.ex_day.isoformat()
                held = (
                    [x for x in lots if x.sale_id is None]
                    if e.ex_day > today
                    else entitled(lots, day)
                )
                if held:
                    self._keep(symbol, e, was)
        self._read()
        done = self.due()
        return done or self.store.events(symbol=symbol) != was

    def _keep(self, symbol: str, e: CompanyEvent, was: Sequence[ShareEvent]) -> None:
        day = e.ex_day.isoformat()
        new = ShareEvent(
            symbol=symbol,
            kind=e.kind,
            ex_day=day,
            label=e.label,
            note=e.note,
            amount=e.amount,
            gives=e.gives,
            per=e.per,
            state="coming",
            seen_ts=self._clock.now_ms(),
        )
        old = next((x for x in was if (x.kind, x.ex_day, x.label) == (e.kind, day, e.label)), None)
        if old is None:
            self.store.add_event(new)
        elif old.state == "coming":
            self.store.put_event(replace(new, id=old.id, seen_ts=old.seen_ts))

    # -- doing what is due ----------------------------------------------------------------------

    def due(self) -> bool:
        """Do the events whose ex-date has come. True: something changed."""
        today = self._today()
        ready = [e for e in self._coming if e.ex_day <= today]
        if not ready:
            return False
        if self._day != today:  # the app has run over midnight
            self._look_back()
        try:
            for e in sorted(ready, key=lambda e: (e.ex_day, _ORDER.get(e.kind, 9), e.id)):
                with transaction(self.store.conn):
                    self._apply(e)
        finally:  # one that cannot be written leaves those before it done, once, and seen
            self._read()
            self.reload()
        return True

    def _apply(self, e: ShareEvent) -> None:
        lots = entitled(self.store.kept_lots(e.symbol), e.ex_day)
        if not lots:
            self.store.drop_event(e.id)
            return
        qty = sum(x.qty for x in lots)
        if e.kind == "DIVIDEND":
            qty = as_they_were(lots, self._multiplied_since(e))
            self._pay(replace(e, qty=qty, gross=round(e.amount * qty, 2)))
        elif e.kind in ("SPLIT", "BONUS") and e.gives > e.per > 0:
            if self._corrected_since(e):
                note = f"you corrected this holding since, perhaps for this. {e.note}"
                self.store.put_event(replace(e, qty=qty, state="by_hand", note=note))
            else:
                self._multiply(replace(e, qty=qty), lots)
        else:
            self.store.put_event(replace(e, qty=qty, state="by_hand"))
        log.info("paper %s: %s of %s on %d shares", e.symbol, e.label or e.kind, e.ex_day, qty)

    def _multiplied_since(self, e: ShareEvent) -> list[tuple[str, int, int]]:
        """(ex-date, gives, per) of each split and bonus done already that comes after this
        event, the last first."""
        done = [
            x
            for x in self.store.events(("applied",), symbol=e.symbol)
            if x.kind in ("SPLIT", "BONUS") and x.ex_day >= e.ex_day
        ]
        done.sort(key=lambda x: (x.ex_day, _ORDER[x.kind]), reverse=True)
        return [(x.ex_day, x.gives, x.per) for x in done]

    def _corrected_since(self, e: ShareEvent) -> bool:
        """The trader set the holding on the ex-date or later, before the event was listed: they
        may have counted it in, and it must not be done twice."""
        return any(
            x.kind == "HAND" and x.ex_day >= e.ex_day
            for x in self.store.events(("applied",), symbol=e.symbol)
        )

    def _pay(self, e: ShareEvent) -> None:
        """A dividend, less the tax held back. Its money arrives some weeks later."""
        p = self.params()
        year = [
            x
            for x in self.store.events(("applied",), symbol=e.symbol)
            if x.kind == "DIVIDEND" and year_start(x.ex_day) == year_start(e.ex_day)
        ]
        tax = dividend_tax(
            sum(x.gross for x in year),
            sum(x.tax for x in year),
            e.gross,
            pct=p.dividend_tax_pct,
            above=p.dividend_tax_above,
        )
        self._bring(replace(e, tax=tax))

    def _bring(self, e: ShareEvent) -> None:
        """An event done, with the money it brings on its way."""
        ex_day = date.fromisoformat(e.ex_day)
        money = round(e.gross - e.tax, 2)
        if money > 0:
            by = ex_day + timedelta(days=max(self.params().dividend_days - 1, 0))
            e = replace(e, pays_on=self._clock.settlement_day(by).isoformat())
            self.store.add_move(
                BankMove(
                    ts=self._clock.session_bounds(ex_day)[0],
                    kind="DIVIDEND" if e.kind == "DIVIDEND" else "FRACTION",
                    order_id=f"{EVENT_ORDER}{e.id}",
                    symbol=e.symbol,
                    qty=e.qty,
                    cash=0.0,
                    held=0.0,
                    due=money,
                    usable=0.0,
                    due_on=e.pays_on,
                    charges=0.0,
                )
            )
        self.store.put_event(replace(e, state="applied"))

    def _multiply(self, e: ShareEvent, lots: Sequence[Lot]) -> None:
        """A split or a bonus: more shares, each at less, and the levels with them."""
        bonus = e.kind == "BONUS"
        ex_day = date.fromisoformat(e.ex_day)
        listed = self._clock.next_trading_day(self._clock.next_trading_day(ex_day))
        close = self._close_before(e, lots)
        after, part = rescale(
            lots,
            e.gives,
            e.per,
            new_id=lambda: uuid.uuid4().hex[:12],
            event_id=e.id if bonus else None,
            unlocks_on=listed.isoformat() if bonus else None,
        )
        for x in after:
            self.store.put_lot(x)
        qty, cost = sum(x.qty for x in after), sum(x.cost for x in after)
        price = close * e.per / e.gives if close is not None else cost / qty
        self._scale_levels(e)
        self._bring(replace(e, added=qty - e.qty, gross=round(part * price, 2)))
        for doubt in self.store.events(("by_hand",), symbol=e.symbol):
            if doubt.kind == "SUSPECT":
                self.store.put_event(replace(doubt, state="cleared"))
        if e.symbol in self._days:
            self._days[e.symbol].looked = False

    def _scale_levels(self, e: ShareEvent) -> None:
        terms = self.spec.share(e.symbol)
        tick = terms.tick if terms else 0.05
        self.store.divide_levels(
            e.symbol, e.ex_day, lambda level: round_to_tick(level * e.per / e.gives, tick)
        )

    # -- a price that does not fit ----------------------------------------------------------------

    def _factor(self, symbol: str, since: str | None = None) -> float:
        """How many shares one has become by the events of today, or of `since` and later."""
        out = 1.0
        for e in self.store.events(("applied",), symbol=symbol):
            if e.kind in ("SPLIT", "BONUS") and e.ex_day >= (since or self._today()):
                out *= e.gives / e.per
        return out

    def _close_before(self, e: ShareEvent, lots: Sequence[Lot]) -> float | None:
        """The close before an event's ex-date, as today's shares would have had it; None: not
        known. For one listed late yesterday's is no answer: the price has fallen by then."""
        day = self._days.get(e.symbol) if e.ex_day == self._today() else None
        if day is not None:  # read under the key the share had before today's change of ISIN
            close = day.close
        else:
            close = self._last_close(lots[0].key, date.fromisoformat(e.ex_day))
        return None if close is None else close / self._factor(e.symbol, e.ex_day)

    def _reference(self, symbol: str) -> float | None:
        """Yesterday's close as today's shares would have had it; None: not known."""
        day = self._days.get(symbol)
        return None if day is None or day.close is None else day.close / self._factor(symbol)

    def previous_close(self, symbol: str, q: ShareQuote) -> float | None:
        """What a share's change today is counted from. On an ex-date the feed may still give
        the close as it was, so the nearer of the two to the middle of the day's limits is it."""
        base = _middle(q)
        by = self._factor(symbol) if symbol in self._days else 1.0
        if q.prev_close is None or by == 1.0 or base is None:
            return q.prev_close
        return min(q.prev_close, q.prev_close / by, key=lambda p: max(p / base, base / p))

    def waits(self, symbol: str, q: ShareQuote) -> bool:
        """Whether a share held overnight is left alone at this price: it is in doubt, or the
        price is outside the day's limits, which are then still yesterday's. Compares the day's
        first good price with yesterday's close."""
        day = self._days.get(symbol)
        if day is None:
            return False
        close, base = self._reference(symbol) if not day.looked else None, _middle(q)
        if base is None:
            return symbol in self._doubts or (close is not None and _far(close, q.ltp))
        if not (q.lower_circuit or 0.0) <= q.ltp <= (q.upper_circuit or float("inf")):
            return True
        if not day.looked:
            day.looked = True
            if close is not None:
                self._compare(symbol, close, base)
        return symbol in self._doubts

    def _compare(self, symbol: str, close: float, base: float) -> None:
        doubt = self._doubts.get(symbol)
        with transaction(self.store.conn):
            if _far(close, base):
                if doubt is None:
                    self._add(symbol, "SUSPECT", "price", "its price does not fit the last close")
            elif doubt is not None and doubt.ex_day == self._today():
                self.store.put_event(replace(doubt, state="cleared"))
        self._read()

    def expected(self, symbol: str, day: date) -> bool:
        """Whether an event of that day or before is known and not done yet."""
        return any(e.symbol == symbol and e.ex_day <= day.isoformat() for e in self._coming)

    def paused(self, symbol: str) -> str | None:
        """Why the shares held overnight are not sold now."""
        doubt = self._doubts.get(symbol)
        if doubt is None:
            return None
        return (
            f"a split or bonus may have changed {symbol}: {doubt.note}. Its shares wait until"
            " that is known"
        )

    def doubts(self) -> list[str]:
        return list(self._doubts)

    # -- what is shown, and the trader's word -----------------------------------------------------

    def shown(self) -> list[ShareEvent]:
        """What waits for the trader, what is coming, and what was done lately; newest first."""
        today = self._today()
        since = (self._clock.today() - timedelta(days=SHOWN_DAYS)).isoformat()
        return [
            e
            for e in self.store.events(("coming", "by_hand", "applied"))
            if e.state != "applied" or e.ex_day >= since or (e.pays_on or "") > today
        ]

    def dismiss(self, event_id: int) -> bool:
        """The trader has dealt with it, or it is nothing. False: no such event waits."""
        found = next((e for e in self.store.events(("by_hand",)) if e.id == event_id), None)
        if found is None:
            return False
        with transaction(self.store.conn):
            self.store.put_event(replace(found, state="dismissed"))
        self._read()
        return True

    def correct(self, symbol: str, key: str, *, qty: int, average: float, cash: float) -> None:
        """Set what is held of a share as the trader gives it. `cash` came with it, or below zero
        was paid. What the holding cost changes with no sale, so the change is kept."""
        now, today = self._clock.now_ms(), self._today()
        lots = [x for x in self.store.kept_lots(symbol) if x.sale_id is None]
        before = sum(x.cost + x.charges + x.interest for x in lots)
        with transaction(self.store.conn):
            event_id = self.store.add_event(
                ShareEvent(
                    symbol=symbol,
                    kind="HAND",
                    ex_day=today,
                    label=str(now),
                    note=f"{qty:,} at {average:,.2f}",
                    state="applied",
                    seen_ts=now,
                )
            )
            # they stand for what was held before: selling them today is no intraday trade
            since = self._clock.trading_day_before(self._clock.today()).isoformat()
            if lots:
                after = [
                    replace(x, day=since, order_id=f"{EVENT_ORDER}{event_id}")
                    if x.day == today
                    else x
                    for x in restate(lots, qty, average)
                ]
            elif qty:
                after = [_given(symbol, key, qty, average, event_id, since, now)]
            else:
                after = []
            for gone in lots:
                self.store.drop_lot(gone.id)
            for x in after:
                self.store.put_lot(x)
            change = sum(x.cost + x.charges + x.interest for x in after) - before
            self.store.put_event(
                ShareEvent(
                    id=event_id,
                    symbol=symbol,
                    kind="HAND",
                    ex_day=today,
                    label=str(now),
                    note=f"{qty:,} at {average:,.2f}",
                    state="applied",
                    seen_ts=now,
                    qty=sum(x.qty for x in lots),
                    added=qty - sum(x.qty for x in lots),
                    gross=round(cash, 2),
                    cost=round(change, 2),
                    bought=round(sum(x.cost + x.charges for x in lots if x.day == today), 2),
                )
            )
            if cash:
                self.store.add_move(
                    BankMove(
                        ts=now,
                        kind="CORRECTION",
                        order_id=f"{EVENT_ORDER}{event_id}",
                        symbol=symbol,
                        qty=qty,
                        cash=round(cash, 2),
                        held=0.0,
                        due=0.0,
                        usable=0.0,
                        due_on=None,
                        charges=0.0,
                    )
                )
            self.store.drop_levels(symbol, "DELIVERY")
            for waiting in self.store.events(("by_hand",), symbol=symbol):
                self.store.put_event(replace(waiting, state="corrected"))
        self._read()
        self.reload()


def _given(
    symbol: str, key: str, qty: int, average: float, event_id: int, day: str, now: int
) -> Lot:
    """Shares that came without an order, such as a demerged company's."""
    return Lot(
        id=uuid.uuid4().hex[:12],
        symbol=symbol,
        key=key,
        product="DELIVERY",
        order_id=f"{EVENT_ORDER}{event_id}",
        day=day,
        settles_on=day,
        ts=now,
        qty=qty,
        price=average,
        charges=0.0,
    )


def _middle(q: ShareQuote) -> float | None:
    """What the exchange set the day's limits around: yesterday's close, after any event."""
    if not q.lower_circuit or not q.upper_circuit:
        return None
    return (q.lower_circuit + q.upper_circuit) / 2


def _far(a: float, b: float) -> bool:
    return max(a, b) > OUT_OF_LINE * min(a, b)
