"""The paper orders and holdings of shares (spec §8.12).

An order fills against the five levels the feed shows, at once or as they change, and lapses
when its day ends. What it bought is kept as lots; holdings and positions are the open lots
added up. Every fill writes the order, its lots, their charges and the bank's move in one
transaction, so what is stored always adds up. Nothing here reaches a broker.

What falls due at the end of a day (orders lapsing, intraday shares sold or delivered) is
worked out from what is stored, so a day the app missed is done at the next start, and doing it
twice changes nothing.

Intraday, shares may be sold first and bought back (spec §8.14). A share is held one way at a
time: an order adds to what is there or closes it. What nobody sells back is bought in at the
exchange's auction.

Outside continuous trading (spec §8.16) an order waits: at night for its day, in an auction for
the one price everyone gets, and after the close for others to trade at the closing price.

Shares can also be bought with borrowed money and kept (spec §8.15); `loans.py` looks after what
is owed on them.
"""

from __future__ import annotations

import logging
import sqlite3
import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from tradedisha.core.clock import IST, ist_to_ms, ms_to_ist
from tradedisha.core.engine.share_book import BuyIn
from tradedisha.core.engine.signal_common import round_to_tick
from tradedisha.core.store.db import transaction
from tradedisha.trade.bank import PaperBank
from tradedisha.trade.charges import OrderCharges
from tradedisha.trade.shares.auctions import (
    BEFORE_OPEN,
    CLOSING,
    LIMITS_ONLY,
    AuctionWatch,
    Matched,
    allot,
    closing_band,
    dearest,
    no_orders,
    not_this_kind,
)
from tradedisha.trade.shares.charges import lot_weights, order_charges, share_out, share_rates
from tradedisha.trade.shares.events import SOLD_LATELY_DAYS, EventDesk
from tradedisha.trade.shares.fills import Fill, Side, Taken, match, traded_through
from tradedisha.trade.shares.loans import LoanDesk
from tradedisha.trade.shares.lots import KEPT, Lot, Product, Reason, close, split, take
from tradedisha.trade.shares.money import Move, bought, sold
from tradedisha.trade.shares.orders import Order, OrderRequest, OrderState, Quality
from tradedisha.trade.shares.store import (
    BankMove,
    Levels,
    MoveKind,
    ShareEvent,
    ShareStore,
)
from tradedisha.trade.trades import PaperError

if TYPE_CHECKING:
    from tradedisha.core.engine.share_book import (
        CompanyEvent,
        ShareBookSpec,
        ShareQuote,
        ShareTerms,
    )
    from tradedisha.core.engine.share_sessions import Phase
    from tradedisha.core.feed.bus import StampedTick
    from tradedisha.trade.parameters import TradeParams

log = logging.getLogger(__name__)

# after the auction day's close, before its closing prices are asked for
CLOSING_PRICES_MS = 30 * 60_000
MINUTE_MS = 60_000
# the orders the app places itself, as a refusal names them
_OWN: dict[Reason, str] = {
    "target": "target",
    "stop": "stop",
    "square_off": "square-off",
    "auction": "auction",
    "margin_call": "margin-call",
}


@dataclass(frozen=True)
class Position:
    """A share held in one product: its open lots added up, at the price it has now. The live
    figures are None until it has one. Of a `short` one, `average` and `cost` are what it was
    sold for, `value` and `close_price` what buying it back takes, and those that wait for the
    auction have no `value`: what it will cost is not known."""

    symbol: str
    key: str
    name: str
    product: Product
    qty: int
    settled: int  # in the account
    sellable: int  # less what is on a sale already, or cannot be sold yet
    average: float
    cost: float
    charges: float  # the purchases'
    margin: float  # held in the bank (intraday, or behind a loan)
    target: float | None
    stop: float | None
    lots: tuple[Lot, ...]  # first bought first
    ltp: float | None = None
    ltp_ts: int | None = None
    # what a sale gets now, the bid, or buying back takes, the ask; None: nobody is there
    close_price: float | None = None
    value: float | None = None
    gross: float | None = None
    net: float | None = None  # had it all been sold now
    day_gross: float | None = None  # since yesterday's close, or since bought today
    locked: int = 0  # bonus shares, not on sale yet
    paused: str | None = None  # why nothing is sold: a company event is suspected
    short: bool = False
    borrowed: float = 0.0  # the broker's part of the cost (spec §8.15)
    interest: float = 0.0  # what borrowing it has cost so far
    call_due: str | None = None  # sold on this day unless more margin is put in, ISO
    call_short: float | None = 0.0  # what is missing at the price now; None: it has none


@dataclass(frozen=True)
class OrderQuote:
    """What an order would be now. Nothing is placed. The figures are for the whole order at
    the prices the book shows, or at its limit."""

    symbol: str
    key: str
    name: str
    side: Side
    product: Product
    qty: int
    limit: float | None
    tick: float
    lot: int
    ltp: float | None
    bid: float | None
    ask: float | None
    lower_circuit: float | None
    upper_circuit: float | None
    short: bool  # it sells shares short, or buys them back
    held: int  # of this product; sold short, if `short`
    sellable: int
    average: float | None  # what those held cost
    margin_pct: float | None  # an intraday order's margin; None: it has no intraday
    no_intraday: str | None
    mtf_pct: float | None  # the trader's part with borrowed money; None: it cannot be
    no_mtf: str | None
    borrowed: float | None  # by a purchase with borrowed money
    interest: float | None  # what that adds a day to what is owed already
    price: float | None  # the average it would trade at
    value: float | None
    charges: OrderCharges | None
    needed: float | None  # what must be free in the bank
    available: float
    settles_on: str  # the day a delivery is in the account, ISO
    phase: Phase  # the session it would go into (spec §8.16)
    day: str  # and its day, ISO
    iep: float | None  # what the auction that is on would trade at now, and how many shares
    ieq: int | None
    refusal: str | None


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _dmy(day: str) -> str:
    return f"{date.fromisoformat(day):%d/%m/%Y}"


def _price(p: float) -> str:
    """₹1,099.9, as the refusals write a price."""
    return f"₹{p:,.2f}".rstrip("0").rstrip(".")


class ShareOrders:
    """The share book of a session (`core:engine/share_book.py:ShareBook`)."""

    def __init__(
        self,
        spec: ShareBookSpec,
        *,
        conn: sqlite3.Connection,
        params: Callable[[], TradeParams],
        bank: PaperBank,
        on_change: Callable[[], None],
        replay: bool,
    ) -> None:
        """`on_change` hears of every change to an order, a holding or the bank. `replay`: the
        day is a past one, so only shares bought and sold within it are traded, and what the
        database holds from other days is left alone."""
        self._spec = spec
        self._clock = spec.clock
        self._params = params
        self._bank = bank
        self._on_change = on_change
        self._replay = replay
        self.store = ShareStore(conn)
        self.orders: dict[str, Order] = {}  # those waiting, oldest first
        self.lots: list[Lot] = []  # those open, first bought first
        self.levels: dict[tuple[str, Product], Levels] = {}
        self._new: set[str] = set()  # orders that have not met the book yet
        self._taken: dict[tuple[str, Side], Taken] = {}
        self._volume: dict[str, int] = {}  # each share's volume at its last tick
        self._gap: set[str] = set()  # keys whose next tick is the first after an outage
        self._auctions = AuctionWatch()
        self._events = EventDesk(
            self.store, spec, params=lambda: self._params().share_events, reload=self._reload
        )
        self._loans = LoanDesk(
            self.store,
            spec,
            params=lambda: self._params().share_funding,
            events=self._events,
            held=lambda: self.lots,
            free=lambda: self._bank.summary().available,
            reload=self._reload,
        )
        self._load()
        if not replay:
            self._events.start()
        self._settle_up(self._clock.now_ms())

    def _load(self) -> None:
        """What is stored; in a replay, only its own day's."""
        orders, lots = self.store.open_orders(), self.store.open_lots()
        if self._replay:
            today = self.today()
            orders = [o for o in orders if o.day == today]
            lots = [x for x in lots if x.day == today and x.product == "INTRADAY"]
        self.orders = {o.id: o for o in orders}
        self.lots = lots
        self.levels = self.store.levels()

    def _reload(self) -> None:
        self.lots, self.levels = self._open_lots(), self.store.levels()

    def today(self) -> str:
        """The market's day, ISO."""
        return self._clock.today().isoformat()

    def _phase(self, terms: ShareTerms | None, now: int) -> Phase:
        """The session a share is in."""
        return self._spec.day.phase(now, auctioned=terms is not None and terms.closing_auction)

    def _order_day(self, now: int) -> str:
        """The day an order placed now is for, ISO."""
        return self._spec.day.order_day(now).isoformat()

    def _price_of(self, key: str, phase: Phase) -> ShareQuote | None:
        """A share's price now; before the market opens yesterday's will do."""
        return self._spec.quote(key) or (None if phase == "open" else self._spec.known(key))

    def default_qty(self) -> int:
        return self._spec.default_qty()

    # -- the trader's orders ------------------------------------------------------------

    def quote(self, r: OrderRequest) -> OrderQuote:
        """What the order would be now, and why it would be refused, if it would."""
        terms = self._terms(r.symbol)
        now = self._clock.now_ms()
        phase, day = self._phase(terms, now), self._order_day(now)
        q = self._price_of(terms.key, phase)
        refusal = self._refusal(r, terms, q, now)
        draft = value = likely = None
        if r.qty > 0 and q is not None:
            draft = likely = self._draft(r, terms, q, now)
            if phase != "open" and r.limit is None:  # it is reckoned at the most it can cost
                likely = replace(draft, estimate=q.iep or q.ltp)
            value = round(likely.estimate * r.qty, 2)
        if draft is not None and refusal is None:
            refusal = self._short_of_money(draft)
        held = self._held(terms.symbol, r.product)
        qty = sum(x.qty for x in held)
        borrowed = interest = None
        if r.product == "MTF" and r.side == "BUY" and value is not None and terms.mtf_pct:
            borrowed = round(value - value * terms.mtf_pct / 100, 2)
            owed = sum(x.borrowed for x in self.lots)
            interest = round(self._loans.a_day(owed + borrowed) - self.interest_a_day(), 2)
        return OrderQuote(
            symbol=terms.symbol,
            key=terms.key,
            name=terms.name,
            side=r.side,
            product=r.product,
            qty=r.qty,
            limit=r.limit,
            short=self._short(r, terms.symbol),
            tick=terms.tick,
            lot=terms.lot,
            ltp=q.ltp if q else None,
            bid=q.bid if q else None,
            ask=q.ask if q else None,
            lower_circuit=q.lower_circuit if q else None,
            upper_circuit=q.upper_circuit if q else None,
            held=qty,
            sellable=self._sellable(terms, r.product),
            average=round(sum(x.cost for x in held) / qty, 2) if qty else None,
            margin_pct=terms.margin_pct,
            no_intraday=terms.no_intraday,
            mtf_pct=terms.mtf_pct,
            no_mtf=terms.no_mtf,
            borrowed=borrowed,
            interest=interest,
            price=round(likely.estimate, 2) if likely else None,
            value=value,
            charges=self._quoted_charges(likely) if likely else None,
            needed=draft.needed() if draft else None,
            available=self._bank.summary().available,
            settles_on=self._clock.settlement_day(date.fromisoformat(day)).isoformat(),
            phase=phase,
            day=day,
            iep=q.iep if q else None,
            ieq=q.ieq if q else None,
            refusal=refusal,
        )

    def _quoted_charges(self, draft: Order) -> OrderCharges:
        """A sale's depend on which shares it takes: those bought today are intraday."""
        if draft.side == "BUY" or draft.product == "INTRADAY":
            return draft.all_charges()
        held = self._held(draft.symbol, draft.product)
        same_day = min(draft.qty, sum(x.qty for x in held if x.day == draft.day))
        price, qty = draft.estimate, draft.qty
        return self._sale_charges(draft.symbol, price, qty, same_day, draft.product, draft.day)

    def _sale_charges(
        self, symbol: str, price: float, qty: int, same_day: int, product: Product, day: str
    ) -> OrderCharges:
        """Selling a holding on a day, `same_day` of it bought on that day."""
        p = self._params()
        out = qty - same_day
        return order_charges(
            share_rates(p.charges, p.share_charges),
            sale=True,
            delivery=round(price * out, 2),
            intraday=round(price * same_day, 2),
            dp=out > 0 and not self.store.dp_charged(symbol, day),
            pledge=self._pledges(symbol, product, "SELL", day),
        )

    def _pledges(self, symbol: str, product: Product, side: Side, day: str) -> bool:
        """Whether an order would carry the day's fee for pledging the share, or freeing it."""
        return product == "MTF" and not self.store.pledge_charged(symbol, day, side)

    def submit(self, r: OrderRequest) -> Order:
        """Place a paper order: in continuous trading it meets the book at once, and what does
        not fill waits. Raises `PaperError` with the reason when it is refused."""
        terms = self._terms(r.symbol)
        now = self._clock.now_ms()
        q = self._price_of(terms.key, self._phase(terms, now))
        refusal = self._refusal(r, terms, q, now)
        if refusal is None and q is None:
            refusal = f"no price for {terms.symbol} yet"
        if refusal is not None or q is None:
            raise PaperError(refusal or "")
        order = self._draft(r, terms, q, now)
        self._reserve(order.needed())
        self._enter(order, now)
        return self._as_stands(order.id)

    def change(self, order_id: str, *, qty: int, limit: float | None) -> Order:
        """Change a waiting order's quantity (all of it, what has filled included) and limit."""
        order = self._waiting(order_id)
        if order.reason != "hand":
            raise PaperError(f"the {_OWN[order.reason]} order is the app's: it cannot be changed")
        terms = self._terms(order.symbol)
        now = self._clock.now_ms()
        phase = self._phase(terms, now)
        q = self._price_of(order.key, phase)
        self._must_be_free(order, phase, now)
        if qty <= order.filled:
            raise PaperError(f"{order.filled} have filled already: the quantity must be more")
        # once some have filled the levels are the holding's, and may have been moved since
        own = Levels() if order.filled else Levels(order.target, order.stop)
        r = OrderRequest(order.symbol, order.side, order.product, qty, limit, own.target, own.stop)
        refusal = self._refusal(r, terms, q, now, instead_of=order)
        if refusal is None and q is None:
            refusal = f"no price for {terms.symbol} yet"
        if refusal is not None or q is None:
            raise PaperError(refusal or "")
        changed = replace(order, qty=qty, limit=limit)
        if phase in CLOSING:  # it is one of the auction's own now, not one carried into it
            changed = replace(changed, placed_ts=now)
        changed = replace(changed, estimate=self._estimate(changed, q, phase, terms.tick))
        self._reserve(changed.needed() - order.reserved)
        self._enter(changed, now)
        return self._as_stands(order.id)

    def withdraw(self, order_id: str) -> Order:
        """Take a waiting order back; what has filled stays."""
        order, now = self._waiting(order_id), self._clock.now_ms()
        if order.reason in ("square_off", "margin_call"):
            raise PaperError(
                f"the {_OWN[order.reason]} order is the app's: it cannot be taken back"
            )
        self._must_be_free(order, self._phase(self._spec.share(order.symbol), now), now)
        done = self._end(order, "withdrawn", now)
        self._on_change()
        return done

    def set_levels(
        self, symbol: str, product: Product, *, target: float | None, stop: float | None
    ) -> Levels:
        """Change the target and the stop on what is held; None takes one off."""
        terms = self._terms(symbol)
        held = self._held(terms.symbol, product)
        if not held:
            raise PaperError(f"no {terms.symbol} is held")
        if not self._spec.feed_live():
            raise PaperError("feed is not live, so there is no price to check the levels at")
        q = self._spec.quote(terms.key)
        if q is None:
            raise PaperError(f"no price for {terms.symbol} yet")
        levels = _rounded(target, stop, terms.tick)
        short = held[0].short
        bad = _levels_refusal(levels, _closes_at(q, short), q.ltp, short=short)
        if bad:
            raise PaperError(bad)
        with transaction(self.store.conn):
            self._keep_levels(terms.symbol, product, levels)
        self._on_change()
        return levels

    # -- what is refused ------------------------------------------------------------------

    def _terms(self, symbol: str) -> ShareTerms:
        terms = self._spec.share(symbol.strip().upper())
        if terms is None:
            raise PaperError(
                f"{symbol.strip().upper()} is not on the list of shares", not_found=True
            )
        return terms

    def _waiting(self, order_id: str) -> Order:
        order = self.orders.get(order_id)
        if order is None:
            if self.store.order(order_id) is None:
                raise PaperError("unknown order", not_found=True)
            raise PaperError("the order is not waiting any more")
        return order

    def _must_be_free(self, order: Order, phase: Phase, now: int) -> None:
        """The exchange lets nobody touch an order while an auction is worked out, nor a market
        order in its last minutes."""
        day = self._spec.day
        why = no_orders(phase, day, day.order_day(now))
        if why is None and phase in LIMITS_ONLY and order.limit is None:
            why = "market orders cannot be changed or taken back now"
        if why is not None:
            raise PaperError(why)

    def _trading_at(self, now: int) -> bool:
        return not self._spec.enforce_hours or self._clock.in_session(now)

    def _refusal(
        self,
        r: OrderRequest,
        terms: ShareTerms,
        q: ShareQuote | None,
        now: int,
        *,
        instead_of: Order | None = None,
    ) -> str | None:
        """Why the order cannot be placed, the bank aside. `instead_of`: it changes that one,
        so the shares it is closing already are its own."""
        phase = self._phase(terms, now)
        refusal = self._when_refusal(r, phase, now) or self._size_refusal(r, terms, q, phase)
        if refusal is not None:
            return refusal
        short = instead_of.short if instead_of else self._short(r, terms.symbol)
        if (r.side == "BUY") == short:
            return self._closing_refusal(r, terms, instead_of, short=short, now=now)
        return (
            self._product_refusal(r, terms, now)
            or self._other_way_refusal(r, terms.symbol, short=short)
            or self._entry_levels_refusal(r, terms, q, phase, short=short)
        )

    def _short(self, r: OrderRequest, symbol: str) -> bool:
        """Whether an order sells shares short or buys them back. Intraday it goes with what is
        there: a sale closes what was bought, and with nothing there it is a short sale."""
        if r.product != "INTRADAY":
            return False
        held = self._held(symbol, "INTRADAY")
        return held[0].short if held else r.side == "SELL"

    def _other_way_refusal(self, r: OrderRequest, symbol: str, *, short: bool) -> str | None:
        """A share is held one way at a time, and an order that waits may still fill."""
        for o in self.orders.values():
            if o.symbol == symbol and o.product == r.product and o.opens and o.short != short:
                what = "short sale" if o.short else "purchase"
                return f"withdraw the {what} of {symbol} waiting first"
        return None

    def _when_refusal(self, r: OrderRequest, phase: Phase, now: int) -> str | None:
        if self._replay and r.product in KEPT:
            return "a replay's day is over: its shares can only be traded intraday"
        if phase == "overnight":
            return "a replay has no next day to place an order for" if self._replay else None
        day = self._spec.day
        on = day.order_day(now)
        refusal = no_orders(phase, day, on) or not_this_kind(phase, r.limit, day, on)
        if refusal is not None:
            return refusal
        live = self._spec.feed_live if phase == "open" else self._spec.connected
        return None if live() else "feed is not live"

    def _size_refusal(
        self, r: OrderRequest, terms: ShareTerms, q: ShareQuote | None, phase: Phase
    ) -> str | None:
        if r.qty < 1:
            return "the quantity must be at least 1"
        if r.qty % terms.lot:
            return f"{terms.symbol} trades in multiples of {terms.lot:,}"
        if r.limit is None:
            return None
        whose = "today's"
        low, high = (q.lower_circuit, q.upper_circuit) if q else (None, None)
        if phase == "overnight":  # the limits of its day are not known yet
            low = high = None
        elif phase in CLOSING and q is not None:
            whose = "the closing auction's"
            low, high = closing_band(q, terms.tick, self._spec.day.rules().closing_band_pct)
        if r.limit <= 0 or (low and r.limit < low) or (high and r.limit > high):
            band = f", {_price(low)} to {_price(high)}" if low and high else ""
            return f"{_price(r.limit)} is outside {whose} limits{band}"
        if abs(round_to_tick(r.limit, terms.tick) - r.limit) > 1e-6:
            return f"{terms.symbol}'s prices move in steps of {_price(terms.tick)}"
        return None

    def _product_refusal(self, r: OrderRequest, terms: ShareTerms, now: int) -> str | None:
        if r.product == "DELIVERY":
            return None
        if r.product == "MTF":
            if terms.mtf_pct is not None:
                return None
            return f"no margin funding in {terms.symbol}: {terms.no_mtf or 'not on the list'}"
        if terms.margin_pct is None:
            return f"no intraday in {terms.symbol}: {terms.no_intraday or 'not on the list'}"
        last, tonight = self._spec.last_entry(), self._phase(terms, now) == "overnight"
        if self._spec.enforce_hours and not tonight and ms_to_ist(now).time() >= last:
            return f"no new intraday order after {last:%H:%M}"
        return None

    def _closing_refusal(
        self,
        r: OrderRequest,
        terms: ShareTerms,
        instead_of: Order | None,
        *,
        short: bool,
        now: int,
    ) -> str | None:
        """A sale of what is held, or a purchase of what was sold short."""
        held = self._held(terms.symbol, r.product)
        qty = sum(x.qty for x in held)
        paused = self._events.paused(terms.symbol) if r.product in KEPT else None
        if paused is not None:
            return paused
        if not qty:
            return f"no {terms.symbol} is held"
        free = self._not_on_sale(terms, r.product) + (instead_of.left if instead_of else 0)
        wanted = r.qty - (instead_of.filled if instead_of else 0)
        if wanted <= free:
            return None
        if short:
            return _bought_back_refusal(terms.symbol, qty, free)
        day = self._order_day(now)
        coming = [x for x in held if x.settles_on > day]
        if terms.delivery_only and coming:
            n = sum(x.qty for x in coming)
            return (
                f"{terms.symbol} is delivery only: {n:,} of the {qty:,} held settle on"
                f" {_dmy(coming[-1].settles_on)} and cannot be sold before"
            )
        locked = [x for x in held if x.locked(day)]
        why = f"only {qty:,} {terms.symbol} are held"
        if locked:
            n = sum(x.qty for x in locked)
            why = (
                f"of the {qty:,} {terms.symbol} held {n:,} are bonus shares, on sale from"
                f" {_dmy(locked[-1].settles_on)}"
            )
        elif free < qty:
            why = f"{qty - free:,} of the {qty:,} {terms.symbol} held are already on a sale"
        return why

    def _entry_levels_refusal(
        self,
        r: OrderRequest,
        terms: ShareTerms,
        q: ShareQuote | None,
        phase: Phase,
        *,
        short: bool,
    ) -> str | None:
        """A target or a stop on the wrong side of the order's limit, or of the price it would
        get now, at which it would be sold again at once."""
        levels = _rounded(r.target, r.stop, terms.tick)
        if q is None or levels == Levels():
            return None
        better = max if short else min
        at = last = q.iep or q.ltp
        if phase == "open":
            at = (q.bid if short else q.ask) or q.ltp
            last = better(at, q.ltp)
        if r.limit is None:
            return _levels_refusal(levels, at, last, short=short)
        return _levels_refusal(levels, r.limit, r.limit, short=short) or _levels_refusal(
            levels, better(r.limit, at), better(r.limit, last), short=short
        )

    def _reserve(self, amount: float) -> None:
        if amount > 0:
            self._bank.reserve(amount, option=False)

    def _short_of_money(self, draft: Order) -> str | None:
        try:
            self._reserve(draft.needed())
        except PaperError as exc:
            return exc.reason
        return None

    def _held(self, symbol: str, product: Product) -> list[Lot]:
        return [x for x in self.lots if x.symbol == symbol and x.product == product]

    def _sellable(self, terms: ShareTerms, product: Product) -> int:
        """The shares held that a new sale may take: not those on another sale already, nor,
        for a trade-to-trade share, those not settled, nor bonus shares not listed yet. Of
        those sold short, the ones a new purchase may buy back."""
        return max(self._not_on_sale(terms, product), 0)

    def _not_on_sale(self, terms: ShareTerms, product: Product) -> int:
        """The same; below 0 where a company event left fewer than are on sale."""
        day = self._order_day(self._clock.now_ms())  # tonight's sale is tomorrow's
        free = sum(
            x.qty
            for x in self._held(terms.symbol, product)
            if not x.locked(day) and (not terms.delivery_only or x.settles_on <= day)
        )
        on_sale = sum(o.left for o in self._closing(terms.symbol, product))
        return free - on_sale

    def _closing(self, symbol: str, product: Product) -> list[Order]:
        """The orders waiting to sell what is held, or to buy back what was sold short."""
        return [
            o
            for o in self.orders.values()
            if not o.opens and o.symbol == symbol and o.product == product
        ]

    # -- an order's life ------------------------------------------------------------------

    def _draft(
        self, r: OrderRequest, terms: ShareTerms, q: ShareQuote, now: int, reason: Reason = "hand"
    ) -> Order:
        p = self._params()
        levels = _rounded(r.target, r.stop, terms.tick)
        margins = {"INTRADAY": terms.margin_pct, "MTF": terms.mtf_pct}
        short = self._short(r, terms.symbol)
        opens = (r.side == "BUY") != short
        phase, day = self._phase(terms, now), self._order_day(now)
        order = Order(
            id=_new_id(),
            symbol=terms.symbol,
            key=terms.key,
            side=r.side,
            product=r.product,
            qty=r.qty,
            limit=r.limit,
            reason=reason,
            day=day,
            placed_ts=now,
            rates=share_rates(p.charges, p.share_charges),
            estimate=q.ltp,
            margin_pct=margins.get(r.product),
            target=levels.target,
            stop=levels.stop,
            short=short,
            pledge=opens and self._pledges(terms.symbol, r.product, "BUY", day),
            entered=phase not in BEFORE_OPEN,
        )
        return replace(order, estimate=self._estimate(order, q, phase, terms.tick))

    def _estimate(self, order: Order, q: ShareQuote, phase: Phase, tick: float) -> float:
        """The price its waiting part is reckoned at: the limit, or what the book shows for it,
        with anything past the fifth level at that level's price; where it waits for an auction,
        the most it can cost."""
        if order.limit is not None:
            return order.limit
        if phase != "open":
            return dearest(phase, q, tick, self._spec.day.rules().closing_band_pct)
        seen = self._taken.get((order.key, order.side), Taken())
        fills = match(order.side, order.left, None, q.depth, Taken(dict(seen.at)))
        if not fills:
            return q.ltp
        short = order.left - sum(f.qty for f in fills)
        return (sum(f.price * f.qty for f in fills) + short * fills[-1].price) / order.left

    def _enter(self, order: Order, now: int) -> None:
        """Put an order in the book, new or changed, and in continuous trading see what it
        meets."""
        phase = self._phase(self._spec.share(order.symbol), now)
        order = replace(order, entered=phase not in BEFORE_OPEN)
        self._keep(order)
        if phase in ("open", "post_close"):  # what traded before it came is not for it
            q = self._spec.quote(order.key)
            self._volume[order.key] = (q.volume if q else None) or 0
        if phase == "open":
            self._new.add(order.id)
            self._meet(self.orders[order.id], now, "live")
        self._on_change()

    def _keep(self, order: Order) -> None:
        """Store an order that waits, with the money it needs now."""
        order = replace(order, reserved=order.needed())
        with transaction(self.store.conn):
            self.store.put_order(order)
        self.orders[order.id] = order

    def _end(self, order: Order, state: OrderState, now: int, note: str | None = None) -> Order:
        done = replace(order, state=state, done_ts=now, reserved=0.0, note=note)
        with transaction(self.store.conn):
            self.store.put_order(done)
        self.orders.pop(order.id, None)
        self._new.discard(order.id)
        return done

    def _as_stands(self, order_id: str) -> Order:
        stored = self.store.order(order_id)
        assert stored is not None
        return stored

    def _meet(self, order: Order, now: int, quality: Quality, traded: int = 0) -> int:
        """Give an order what its share's book has for it now, and one that was waiting its part
        of the `traded` shares others just bought and sold. Returns how many it got."""
        q = self._spec.quote(order.key)
        if q is None:
            return 0
        waiting = order.id not in self._new
        self._new.discard(order.id)
        taken = self._taken.setdefault((order.key, order.side), Taken())
        fills = match(order.side, order.left, order.limit, q.depth, taken, waiting=waiting)
        if waiting and order.limit is not None:
            got = sum(f.qty for f in fills)
            fills += traded_through(order.side, order.left - got, order.limit, q.ltp, traded - got)
        if fills:
            self._fill(replace(order, quality=quality), fills, now)
        return sum(f.qty for f in fills)

    # -- the auctions and the last session (spec §8.16) -------------------------------------

    def _run_sessions(self, now: int, key: str | None = None) -> bool:
        """Give the orders of a share (every share's without a `key`) what its auctions came to,
        once that is known. With a `key` a price of its came just now. True: an order changed."""
        if not self._spec.day.enforced:
            return False
        did, today = False, ms_to_ist(now).date()
        waiting = [
            o
            for o in self.orders.values()
            if o.day == today.isoformat() and (key is None or o.key == key)
        ]
        for k in dict.fromkeys(o.key for o in waiting):
            mine = [o for o in waiting if o.key == k]
            early = [o for o in mine if not o.entered]
            did = (bool(early) and self._open_up(k, early, now, priced=key is not None)) or did
            last = [o for o in mine if o.entered and self._for_the_close(o, today)]
            did = (bool(last) and self._close_down(k, last, today, now)) or did
        return did

    def _open_up(self, key: str, early: list[Order], now: int, *, priced: bool) -> bool:
        """The opening auction is over: its orders trade at its price, and the rest go on to the
        market, a market order as a limit at that price, or at yesterday's close where nothing
        traded. An auction the app did not see is made up for by the first price after it."""
        phase, today = self._spec.day.phase(now, auctioned=False), ms_to_ist(now).date()
        got = self._auctions.opening(today, key, over=phase not in BEFORE_OPEN)
        seen = self._auctions.saw_opening(today, key)
        if phase in BEFORE_OPEN and got is None:
            return False
        q = self._price_of(key, phase)
        if q is None or not (got or seen or priced):
            return False
        for symbol in {x.symbol for x in self.lots if x.key == key and x.product in KEPT}:
            self._events.waits(symbol, q)
        # the latest is looked at first: where fewer are held than are on sale, it gives way
        good = [o for o in reversed(early) if self._still_good(o, q, got, now)][::-1]
        if not seen:
            self._new.update(o.id for o in good)
            self._gap.add(key)
            return True
        self._share_out(good, got, now)
        price = got.price if got else q.prev_close or q.ltp
        for o in good:
            left = self.orders.get(o.id)
            if left is not None and left.limit is None:
                self._keep(replace(left, limit=price, estimate=price))
        self._volume[key] = got.traded if got else 0
        return True

    def _still_good(self, order: Order, q: ShareQuote, got: Matched | None, now: int) -> bool:
        """Look again at an order placed before its day began, on the day's own limits, margin
        and holdings. One that would be refused now lapses, with the reason."""
        terms = self._spec.share(order.symbol)
        r = OrderRequest(order.symbol, order.side, order.product, order.qty, order.limit)
        why: str | None
        if terms is None:
            why = f"{order.symbol} is not on the list of shares any more"
        elif terms.key != order.key:
            why = f"{order.symbol} has a new ISIN since it was placed"
        else:
            why = self._size_refusal(r, terms, q, "opening") or (
                self._product_refusal(r, terms, now)
                or _own_levels_refusal(order, got.price if got else q.ltp)
                if order.opens
                else self._closing_refusal(r, terms, order, short=order.short, now=now)
            )
        if why is None and terms is not None:
            margins = {"INTRADAY": terms.margin_pct, "MTF": terms.mtf_pct}
            order = replace(
                order,
                entered=True,
                margin_pct=margins.get(order.product),
                estimate=order.limit or (got.price if got else q.ltp),
            )
            try:
                self._reserve(order.needed() - order.reserved)
            except PaperError as exc:
                why = exc.reason
        if why is not None:
            self._end(order, "lapsed", now, why)
            return False
        self._keep(order)
        return True

    def _for_the_close(self, order: Order, day: date) -> bool:
        """Whether an order goes into the closing auction: those placed in it, and of those that
        waited before it the limit orders for shares that are kept."""
        times, terms = self._spec.day, self._spec.share(order.symbol)
        return (
            (terms is not None and terms.closing_auction)
            and order.product in KEPT
            and order.reason == "hand"
            and (order.limit is not None or order.placed_ts >= times.closes(day))
            and order.placed_ts < times.moment(day, "post_close_from")
        )

    def _close_down(self, key: str, last: list[Order], day: date, now: int) -> bool:
        """The closing auction: limits too far from its reference price are not taken into it,
        and once its trades are confirmed its orders get theirs and the rest lapse."""
        times, seen = self._spec.day, self._auctions
        if now < times.moment(day, "closing_from"):
            return False
        if now >= times.moment(day, "closing_matched"):
            got = seen.closing(day, key)
            for o in last:
                why = _own_levels_refusal(o, got.price) if got else None
                if why is not None:
                    self._end(o, "lapsed", now, why)
            self._share_out(last, got, now)
            note = "the closing auction did not reach it"
            if not seen.saw_closing(day, key):
                note = "the app did not see the closing auction"
            for o in last:
                if o.id in self.orders:
                    self._end(self.orders[o.id], "lapsed", now, note)
            return True
        q, did = self._spec.quote(key), False
        ref = seen.reference(day, key)
        if q is None or (ref is None and now < times.moment(day, "closing_entry")):
            return False  # its reference price comes with its first tick
        for o in last:
            terms = self._spec.share(o.symbol)
            if o.placed_ts >= times.closes(day) or terms is None:
                continue
            r = OrderRequest(o.symbol, o.side, o.product, o.qty, o.limit)
            why = self._size_refusal(r, terms, replace(q, ref_price=ref), "closing")
            if why is not None:
                self._end(o, "lapsed", now, why)
                did = True
        return did

    def _share_out(self, orders: Sequence[Order], got: Matched | None, now: int) -> None:
        """Our orders' part of what traded at one price, a side at a time."""
        if got is None:
            return
        sides: tuple[Side, ...] = ("BUY", "SELL")
        for side in sides:
            mine = [self.orders[o.id] for o in orders if o.side == side and o.id in self.orders]
            for order_id, qty in allot(mine, got).items():
                order = replace(self.orders[order_id], quality="live")
                self._fill(order, [Fill(got.price, qty)], now)

    def _meet_at_close(self, key: str, q: ShareQuote, now: int) -> bool:
        """After the close, orders get what others trade at the closing price while they wait."""
        traded = (q.volume or 0) - self._volume.get(key, q.volume or 0)
        self._volume[key] = q.volume or 0
        orders = [o for o in self.orders.values() if o.key == key and o.day == self.today()]
        if traded <= 0 or not orders:
            return False
        self._share_out(orders, Matched(q.ltp, traded), now)
        return True

    # -- a fill ---------------------------------------------------------------------------

    def _fill(self, order: Order, fills: Sequence[Fill], now: int) -> None:
        """Write what an order got: the order, its lots, everyone's charges and the bank's
        move, all or nothing."""
        with transaction(self.store.conn):
            self.store.add_fills(order.id, now, fills)
            if order.opens:
                order, move, charges = self._opened(order, fills, now)
            else:
                order, move, charges = self._closed(order, fills, now)
            order = replace(order, reserved=order.needed())
            if order.left == 0:
                order = replace(order, state="filled", done_ts=now, reserved=0.0)
            self.store.put_order(order)
            self._move(order, sum(f.qty for f in fills), move, charges, now)
            self.lots = self._open_lots()
            self._drop_levels(order.symbol, order.product)
        if order.state == "open":
            self.orders[order.id] = order
        else:
            self.orders.pop(order.id, None)
        log.info(
            "paper %s %s %s: %d of %d filled",
            order.side.lower(),
            order.symbol,
            order.id,
            order.filled,
            order.qty,
        )

    def _open_lots(self) -> list[Lot]:
        lots = self.store.open_lots()
        if self._replay:
            today = self.today()
            lots = [x for x in lots if x.day == today and x.product == "INTRADAY"]
        return lots

    def _opened(self, order: Order, fills: Sequence[Fill], now: int) -> tuple[Order, Move, float]:
        """New lots for what was bought, or sold short, or more in the lot this order has at
        that price."""
        day = ms_to_ist(now).date()
        intraday, funded = order.product == "INTRADAY", order.product == "MTF"
        starts = not order.filled or not self._held(order.symbol, order.product)
        pct = (order.margin_pct or 100.0) / 100 if intraday or funded else 0.0
        held = {x.price: x for x in self.store.lots_of(order.id) if x.sale_id is None}
        value = margin = 0.0
        for f in fills:
            cost = round(f.price * f.qty, 2)
            holds = round(cost * pct, 2)
            value, margin = value + cost, margin + holds
            borrowed = round(cost - holds, 2) if funded else 0.0
            lot = held.get(f.price)
            if lot is None:
                lot = Lot(
                    id=_new_id(),
                    symbol=order.symbol,
                    key=order.key,
                    product=order.product,
                    order_id=order.id,
                    day=day.isoformat(),
                    settles_on=self._clock.settlement_day(day).isoformat(),
                    ts=now,
                    qty=f.qty,
                    price=f.price,
                    charges=0.0,
                    margin=holds,
                    short=order.short,
                    borrowed=borrowed,
                )
            else:
                lot = replace(
                    lot,
                    qty=lot.qty + f.qty,
                    margin=round(lot.margin + holds, 2),
                    borrowed=round(lot.borrowed + borrowed, 2),
                )
            held[f.price] = lot
            self.store.put_lot(lot)
        first = not self.store.pledge_charged(order.symbol, day.isoformat(), "BUY")
        order = replace(order, pledge=funded and (first or (order.pledge and order.filled > 0)))
        order = self._traded(order, fills, value, netted=value if intraday else 0.0)
        order, charges = self._charge(order)
        if starts:  # later parts leave the levels alone: they may have been moved since
            was = self.levels.get((order.symbol, order.product), Levels())
            own = Levels(
                was.target if order.target is None else order.target,
                was.stop if order.stop is None else order.stop,
            )
            if own != was:
                self._keep_levels(order.symbol, order.product, own)
        return order, bought(order.product, value, margin, charges), charges

    def _closed(self, order: Order, fills: Sequence[Fill], now: int) -> tuple[Order, Move, float]:
        """The lots a sale takes, closed at what it got, or those a purchase buys back. Shares
        bought today are netted, which makes their purchase cheaper too."""
        today = ms_to_ist(now).date().isoformat()
        terms = self._spec.share(order.symbol)
        settled_only = terms is not None and terms.delivery_only
        done: list[Lot] = []
        for f in fills:
            held = [
                x
                for x in self._open_lots()
                if x.symbol == order.symbol
                and x.product == order.product
                and (order.product != "AUCTION" or x.settles_on == order.day)
            ]
            for lot, qty in take(held, f.qty, today, settled_only=settled_only):
                part, rest = split(lot, qty, _new_id())
                part = close(
                    part, sale_id=order.id, day=today, ts=now, price=f.price, reason=order.reason
                )
                self.store.put_lot(part)
                if rest is not None:
                    self.store.put_lot(rest)
                done.append(part)
        netted = [x for x in done if x.intraday]
        order = self._traded(
            order,
            fills,
            round(sum(x.proceeds for x in done), 2),
            netted=round(sum(x.proceeds for x in netted), 2),
        )
        if order.product in KEPT and len(netted) < len(done):  # some leave the account
            dp = order.dp or not self.store.dp_charged(order.symbol, today)
            pledge = order.pledge or self._pledges(order.symbol, order.product, "SELL", today)
            order = replace(order, dp=dp, pledge=pledge)
        order, charges = self._charge(order)
        if order.product in KEPT:
            costs: dict[str, float] = {}
            for x in netted:
                costs[x.order_id] = costs.get(x.order_id, 0.0) + x.cost
            for purchase_id, cost in costs.items():
                purchase = self._as_stands(purchase_id)
                purchase = replace(purchase, netted=round(purchase.netted + cost, 2))
                purchase, less = self._charge(purchase)
                self.store.put_order(purchase)
                if purchase.id in self.orders:
                    self.orders[purchase.id] = purchase
                charges += less
            if costs and self._pledges(order.symbol, order.product, "BUY", today):
                charges += self._pledge_another(order.symbol, today)
        charges = round(charges, 2)
        return order, sold(done, today, charges), charges

    def _pledge_another(self, symbol: str, today: str) -> float:
        """The purchase that carried the day's pledge fee is sold: one that is still held carries
        it. Returns what its charges changed by."""
        for x in self._open_lots():
            if (x.symbol, x.product, x.day) == (symbol, "MTF", today):
                order, more = self._charge(replace(self._as_stands(x.order_id), pledge=True))
                self.store.put_order(order)
                if order.id in self.orders:
                    self.orders[order.id] = order
                return more
        return 0.0

    @staticmethod
    def _traded(order: Order, fills: Iterable[Fill], value: float, *, netted: float) -> Order:
        return replace(
            order,
            filled=order.filled + sum(f.qty for f in fills),
            value=round(order.value + value, 2),
            netted=round(order.netted + netted, 2),
        )

    def _charge(self, order: Order) -> tuple[Order, float]:
        """Work out an order's charges again and share them over its lots, each with its own
        tax. Returns the order and what the charges changed by."""
        now = order.charges()
        lots = _joined(self.store, order)
        weights = lot_weights(
            order.rates,
            now,
            sale=order.side == "SELL",
            values=[(x.cost if order.opens else x.proceeds, x.intraday) for x in lots],
        )
        for lot, part in zip(lots, share_out(now.total, weights), strict=True):
            self.store.put_lot(
                replace(lot, charges=part) if order.opens else replace(lot, sale_charges=part)
            )
        return replace(order, charged=now.total), round(now.total - order.charged, 2)

    def _move(self, order: Order, qty: int, m: Move, charges: float, now: int) -> None:
        kinds: dict[Product, tuple[MoveKind, MoveKind]] = {
            "DELIVERY": ("BUY", "SELL"),
            "INTRADAY": ("MARGIN", "RELEASE"),
            "MTF": ("FUNDED", "REPAID"),
            "AUCTION": ("SHORTAGE", "AUCTION"),
        }
        due_on = self._clock.settlement_day(ms_to_ist(now).date()).isoformat()
        self.store.add_move(
            BankMove(
                ts=now,
                kind=kinds[order.product][not order.opens],
                order_id=order.id,
                symbol=order.symbol,
                qty=qty,
                cash=m.cash,
                held=m.held,
                due=m.due,
                usable=m.usable,
                due_on=due_on if m.due > 0 else None,
                charges=charges,
            )
        )

    # -- targets and stops ------------------------------------------------------------------

    def _keep_levels(self, symbol: str, product: Product, levels: Levels) -> None:
        self.store.put_levels(symbol, product, levels)
        self.levels.pop((symbol, product), None)
        if levels != Levels():
            self.levels[symbol, product] = levels

    def _drop_levels(self, symbol: str, product: Product) -> None:
        """Once nothing is left to sell."""
        if (symbol, product) in self.levels and not self._held(symbol, product):
            self._keep_levels(symbol, product, Levels())

    def _watch_levels(self, key: str, q: ShareQuote, now: int, quality: Quality) -> bool:
        """Close what has reached its target, once someone trades at it, or its stop, at the
        last price. True: something was."""
        did = False
        for (symbol, product), levels in list(self.levels.items()):
            held = self._held(symbol, product)
            if not held or held[0].key != key:
                continue
            if product in KEPT and self._events.waits(symbol, q):
                continue
            reason = _reached(levels, q, short=held[0].short)
            closing = self._closing(symbol, product)
            if reason is None or any(o.reason != "hand" for o in closing):
                continue
            did = self._close_all(symbol, product, reason, now, quality) or did
        return did

    def _watch_loans(self, key: str, q: ShareQuote, now: int, quality: Quality) -> bool:
        """Sell the shares whose loss has eaten too much of the margin behind their loan. True:
        some were."""
        did = False
        for symbol in self._loans.lost_too_much(key, q):
            if not self._events.waits(symbol, q):
                did = self._sell_for_margin(symbol, now, quality) or did
        return did

    def _sell_for_margin(self, symbol: str, now: int, quality: Quality) -> bool:
        """The broker sells what is held with its money, and buys no more of it."""
        if any(o.reason != "hand" for o in self._closing(symbol, "MTF")):
            return False  # waiting for someone to buy them
        for o in list(self.orders.values()):
            if o.symbol == symbol and o.product == "MTF" and o.opens:
                self._end(o, "withdrawn", now)
        return self._close_all(symbol, "MTF", "margin_call", now, quality)

    def _close_all(
        self, symbol: str, product: Product, reason: Reason, now: int, quality: Quality
    ) -> bool:
        """Sell everything held of a share, or buy back everything sold short, at the market,
        in place of any order waiting to."""
        terms, q = self._spec.share(symbol), None
        if terms is not None:
            q = self._spec.quote(terms.key)
        if terms is None or q is None:
            return False
        for o in self._closing(symbol, product):
            self._end(o, "withdrawn", now)
        qty = self._sellable(terms, product)
        if qty <= 0:
            return False
        side: Side = "BUY" if self._held(symbol, product)[0].short else "SELL"
        r = OrderRequest(symbol, side, product, qty)
        order = self._draft(r, terms, q, now, reason)
        with transaction(self.store.conn):
            self.store.put_order(order)
        self.orders[order.id] = order
        self._new.add(order.id)
        self._meet(order, now, quality)
        return True

    # -- the market's calls -------------------------------------------------------------------

    def on_tick(self, st: StampedTick) -> None:
        """A share's orders meet its new book, then its target and stop are looked at. Outside
        continuous trading its auctions are followed instead."""
        key, now, market = st.tick.key, st.tick.ts, self._clock.now_ms()
        times = self._spec.day
        phase = times.phase(now, auctioned=True)
        if times.enforced and market - now < MINUTE_MS:  # not what a feed repeats of last night
            self._auctions.see(ms_to_ist(now).date(), phase, st.tick)
        if not any(o.key == key for o in self.orders.values()) and not any(
            x.key == key for x in self.lots
        ):
            return
        q = self._spec.quote(key)
        if q is None:
            return
        did = self._run_sessions(market, key)
        if phase == times.phase(market, auctioned=True):
            if phase == "open":
                did = self._trade(key, q, now) or did
            elif phase == "post_close":
                did = self._meet_at_close(key, q, now) or did
        if did:
            self._on_change()

    def _trade(self, key: str, q: ShareQuote, now: int) -> bool:
        """A price in continuous trading. True: something changed."""
        quality: Quality = "after_gap" if key in self._gap else "live"
        self._gap.discard(key)
        doubts = self._events.doubts()
        for symbol in {x.symbol for x in self.lots if x.key == key and x.product in KEPT}:
            self._events.waits(symbol, q)
        did = self._events.doubts() != doubts
        traded = (q.volume or 0) - self._volume.get(key, q.volume or 0)
        for order_id in self._in_turn(key):
            # as it is now: one filled before it may have closed shares it bought
            order = self.orders.get(order_id)
            if order is not None and order.day == self.today():
                got = self._meet(order, now, quality, traded)
                traded -= got  # what one order got, the next cannot
                did = got > 0 or did
        did = self._watch_levels(key, q, now, quality) or did
        did = self._watch_loans(key, q, now, quality) or did
        self._volume[key] = q.volume or 0
        return did

    def _in_turn(self, key: str) -> list[str]:
        """A share's orders as the exchange would serve them: those at the market, then the
        better limits, and the earlier of two alike."""

        def rank(o: Order) -> tuple[bool, float]:
            limit = o.limit or 0.0
            return o.limit is not None, -limit if o.side == "BUY" else limit

        mine = [o for o in self.orders.values() if o.key == key]
        return [o.id for o in sorted(mine, key=rank)]

    def tick(self, now_ms: int) -> None:
        if self._settle_up(now_ms):
            self._on_change()

    def mark_gap(self) -> None:
        self._gap.update(o.key for o in self.orders.values())
        self._gap.update(x.key for x in self.lots)

    def held(self) -> list[str]:
        """Whatever the database holds, a replay's leaving alone included."""
        lots = self.store.open_lots()
        return list(
            dict.fromkeys([x.symbol for x in lots] + [o.symbol for o in self.store.open_orders()])
        )

    # -- what falls due -----------------------------------------------------------------------

    def _settle_up(self, now: int) -> bool:
        """End what has run its day: orders lapse when it closes, but for those the closing
        auction or the session after it takes. At the square-off time those
        waiting to open intraday shares are withdrawn, and intraday shares are sold or bought
        back: once that is missed, at the last price recorded before it. True: something
        changed."""
        did = self._run_sessions(now)
        today, times = ms_to_ist(now).date(), self._spec.day
        for order in list(self.orders.values()):
            day = date.fromisoformat(order.day)
            closes = times.closes(day)
            late = order.placed_ts >= closes or self._for_the_close(order, day)
            ends = times.over(day) if late else closes
            if day < today or (self._spec.enforce_hours and now >= ends):
                self._end(order, "lapsed", min(now, ends))
                did = True
            elif (
                self._spec.enforce_hours
                and order.product == "INTRADAY"
                and order.opens
                and now >= self._square_off_ms(day)
            ):  # whatever is held: it would open just to be closed
                self._end(order, "withdrawn", now)
                did = True
        intraday = {(x.symbol, x.day) for x in self.lots if x.product == "INTRADAY"}
        for symbol, opened_on in sorted(intraday):
            day = date.fromisoformat(opened_on)
            over = now >= self._clock.session_bounds(day)[1]
            if day == today and not self._spec.enforce_hours:
                continue
            if day < today or over:
                self._finish(symbol, day)
                did = True
            elif now >= self._square_off_ms(day):
                did = self._square_off(symbol, now) or did
        return (not self._replay and self._look_after(now)) or did

    def _look_after(self, now: int) -> bool:
        """What falls due on the shares kept from day to day: interest, the evening's margin,
        company events, and the calls. The evening's closing price is of the shares as they were
        before the next day's events. True: something changed."""
        did = self._loans.charge(now)
        did = self._loans.review(now, late=False) or did
        did = self._events.due() or did
        did = self._loans.review(now, late=True) or did
        did = self._loans.meet(now) or did
        for symbol, day in self._loans.called().items():
            q = self._spec.quote(self._held(symbol, "MTF")[0].key)
            if (
                q is not None
                and now >= self._square_off_ms(day)
                and self._trading_at(now)
                and self._spec.feed_live()
                and ms_to_ist(q.ts).date() == ms_to_ist(now).date()
                and not self._events.waits(symbol, q)
            ):
                did = self._sell_for_margin(symbol, now, "live") or did
        return did

    # -- loans ----------------------------------------------------------------------------------

    def interest_a_day(self) -> float:
        """What all that is borrowed now costs a day."""
        return self._loans.a_day(sum(x.borrowed for x in self.lots))

    def pay_off(self, symbol: str) -> None:
        """Repay the loan on a share from the bank: it is then held in full."""
        symbol, now = symbol.strip().upper(), self._clock.now_ms()
        if not self._replay:
            self._settle_up(now)
        lots = self._held(symbol, "MTF")
        if not lots:
            raise PaperError(f"no {symbol} is held with borrowed money")
        if any(o.symbol == symbol and o.product == "MTF" for o in self.orders.values()):
            raise PaperError(f"withdraw the orders waiting in {symbol} first")
        fee = 0.0
        if any(x.day < self.today() for x in lots):  # else they are not pledged yet
            p = self._params()
            fee = round(p.share_charges.pledge_fee * (1 + p.charges.gst_pct / 100), 2)
        self._reserve(round(sum(x.cost - x.margin for x in lots) + fee, 2))
        self._loans.pay_off(symbol, lots, fee, now)
        self._on_change()

    # -- company events -----------------------------------------------------------------------

    def to_ask(self) -> list[str]:
        """The shares whose events matter: those held, and those of another day sold in the
        last week, which are still entitled if they were sold on the ex-date or later."""
        if self._replay:
            return []
        since = (self._clock.today() - timedelta(days=SOLD_LATELY_DAYS)).isoformat()
        held = [x.symbol for x in self.lots if x.product in KEPT]
        return list(dict.fromkeys([*held, *self.store.sold_since(since)]))

    def in_doubt(self) -> list[str]:
        return [] if self._replay else self._events.doubts()

    def on_events(self, symbol: str, events: Sequence[CompanyEvent]) -> None:
        if not self._replay and self._events.take(symbol, events):
            self._on_change()

    def events(self) -> list[ShareEvent]:
        """What waits for the trader, what is coming and what was done lately."""
        return [] if self._replay else self._events.shown()

    def dismiss(self, event_id: int) -> None:
        """The trader has dealt with an event, or says that it is nothing."""
        if self._replay or not self._events.dismiss(event_id):
            raise PaperError("no such event waits for you", not_found=True)
        self._on_change()

    def correct(self, symbol: str, *, qty: int, average: float, cash: float = 0.0) -> None:
        """Set the delivery holding of a share by hand, as an event left it that the app cannot
        work out. `cash` came with it, or below zero was paid. Its target and stop are taken off."""
        if self._replay:
            raise PaperError("a replay holds no shares of other days")
        symbol = symbol.strip().upper()
        if self._held(symbol, "MTF"):
            raise PaperError(f"pay off the loan on {symbol} first")
        held = self._held(symbol, "DELIVERY")
        key = held[0].key if held else self._terms(symbol).key
        if any(o.symbol == symbol and o.product == "DELIVERY" for o in self.orders.values()):
            raise PaperError(f"withdraw the orders waiting in {symbol} first")
        if qty and average <= 0:
            raise PaperError("give what the shares cost each")
        self._reserve(-cash)
        self._events.correct(symbol, key, qty=qty, average=average, cash=cash)
        self._on_change()

    def _square_off_ms(self, day: date) -> int:
        """The square-off time that day, and never after its close (a short session)."""
        at = ist_to_ms(datetime.combine(day, self._spec.square_off(), tzinfo=IST))
        return min(at, self._clock.session_bounds(day)[1] - 60_000)

    def _square_off(self, symbol: str, now: int) -> bool:
        """Close a share's intraday lots at the market. With the feed down nothing is done, and
        the day's end does it at the last recorded price."""
        if any(o.reason == "square_off" for o in self._closing(symbol, "INTRADAY")):
            return False  # waiting for someone to trade with
        if not self._spec.feed_live():
            return False
        return self._close_all(symbol, "INTRADAY", "square_off", now, "live")

    def _finish(self, symbol: str, day: date) -> None:
        """The day is over with intraday shares still open. If the square-off was tried, nobody
        took the other side; else it was missed, and is done now at the last price recorded
        before it. With nobody there, or no price, shares bought are delivered and those sold
        short go to the auction."""
        lots = [x for x in self._held(symbol, "INTRADAY") if x.day == day.isoformat()]
        # with no hours kept, shares are bought after the square-off time too
        at = max(self._square_off_ms(day), *(x.ts for x in lots))
        short, price = lots[0].short, None
        if not self.store.square_off_tried(symbol, day.isoformat()):
            price = self._spec.last_recorded(lots[0].key, at)
        if price is not None:
            ours, theirs = (price.bid, price.ask) if short else (price.ask, price.bid)
            nobody = bool(ours) and not theirs
        if price is None or nobody or ms_to_ist(price.ts).date() != day:
            self._left_open(lots, day)
            return
        p = self._params()
        gets = price.to_close(-1 if short else 1)
        order = Order(
            id=_new_id(),
            symbol=symbol,
            key=lots[0].key,
            side="BUY" if short else "SELL",
            product="INTRADAY",
            qty=sum(x.qty for x in lots),
            limit=None,
            reason="square_off",
            day=day.isoformat(),
            placed_ts=at,
            rates=share_rates(p.charges, p.share_charges),
            estimate=gets,
            quality="stale",
            short=short,
        )
        self._fill(order, [Fill(gets, order.qty)], at)

    def _left_open(self, lots: Sequence[Lot], day: date) -> None:
        """Intraday shares that could not be closed are charged as a delivery. Those bought are
        kept and paid for in full. Those sold short are owed: what the auction may cost, less
        what they were sold for, is kept aside until it is held."""
        at, symbol = self._clock.session_bounds(day)[1], lots[0].symbol
        product: Product = "AUCTION" if lots[0].short else "DELIVERY"
        with transaction(self.store.conn):
            for order_id in dict.fromkeys(x.order_id for x in lots):
                mine = [x for x in lots if x.order_id == order_id]
                cost = round(sum(x.cost for x in mine), 2)
                aside = 0.0
                for x in mine:
                    owed = 0.0
                    if x.short:
                        dearest = self._auction_price(self._last_price(x, day, at))
                        owed = max(round(dearest * x.qty - x.cost, 2), 0.0)
                    self.store.put_lot(replace(x, product=product, margin=owed))
                    aside += owed - x.margin
                order = self._as_stands(order_id)
                order = replace(order, netted=round(order.netted - cost, 2))
                order, charges = self._charge(order)
                self.store.put_order(order)
                paid = 0.0 if order.short else cost
                move = Move(cash=round(-paid - charges, 2) + 0.0, held=round(aside, 2) + 0.0)
                qty = sum(x.qty for x in mine)
                self._move(replace(order, product=product), qty, move, charges, at)
            self.lots = self._open_lots()
            self._drop_levels(symbol, "INTRADAY")
        if product == "AUCTION":
            log.warning("paper %s sold short could not be bought back: to the auction", symbol)
        else:
            log.warning("paper %s bought intraday could not be sold: delivered", symbol)

    # -- the auction --------------------------------------------------------------------------

    def _auction_price(self, close: float, highest: float = 0.0) -> float:
        """What the exchange charges a share it bought in at: the highest price since it was
        sold, or so much above the auction day's close, whichever is more."""
        over = self._params().share_auction.over_close_pct
        return round(max(highest, close * (1 + over / 100)), 2)

    def _last_price(self, lot: Lot, day: date, at: int) -> float:
        """A share's last price of that day; what it was sold at when none is known."""
        for p in (self._spec.quote(lot.key), self._spec.last_recorded(lot.key, at)):
            if p is not None and p.ts <= at and ms_to_ist(p.ts).date() == day:
                return p.ltp
        return lot.price

    def to_buy_in(self) -> list[BuyIn]:
        """The auctions that are over, with their day's closing prices out."""
        now, due = self._clock.now_ms(), []
        for symbol, key, sold_on, on in dict.fromkeys(
            (x.symbol, x.key, x.day, x.settles_on) for x in self.lots if x.product == "AUCTION"
        ):
            day = date.fromisoformat(on)
            if now >= self._clock.session_bounds(day)[1] + CLOSING_PRICES_MS:
                due.append(BuyIn(symbol, key, date.fromisoformat(sold_on), day))
        return due

    def buy_in(self, due: BuyIn, *, highest: float, close: float) -> None:
        """The exchange bought these shares in: what they cost above what they were sold for is
        paid, with its penalty, and what was kept aside is free again."""
        day = due.on.isoformat()
        qty = sum(x.qty for x in self._held(due.symbol, "AUCTION") if x.settles_on == day)
        if not qty:
            return
        p, at = self._params(), self._clock.session_bounds(due.on)[1]
        price = self._auction_price(close, highest)
        order = Order(
            id=_new_id(),
            symbol=due.symbol,
            key=due.key,
            side="BUY",
            product="AUCTION",
            qty=qty,
            limit=None,
            reason="auction",
            day=day,
            placed_ts=at,
            rates=share_rates(p.charges, p.share_charges),
            estimate=price,
            short=True,
        )
        self._fill(order, [Fill(price, qty)], at)
        self._on_change()

    def shown_orders(self) -> list[Order]:
        """Today's orders and those placed for the next day, newest first."""
        today = self.today()
        return self.store.orders(today, today if self._replay else None)

    # -- what is held ---------------------------------------------------------------------------

    def positions(self, product: Product) -> list[Position]:
        """What is held in a product, by symbol, at the prices now."""
        by_symbol: dict[str, list[Lot]] = {}
        for x in self.lots:
            if x.product == product:
                by_symbol.setdefault(x.symbol, []).append(x)
        return [self._position(s, product, by_symbol[s]) for s in sorted(by_symbol)]

    def _position(self, symbol: str, product: Product, lots: list[Lot]) -> Position:
        terms, today = self._spec.share(symbol), self.today()
        qty = sum(x.qty for x in lots)
        cost = round(sum(x.cost for x in lots), 2)
        levels = self.levels.get((symbol, product), Levels())
        key = terms.key if terms else lots[0].key
        pos = Position(
            symbol=symbol,
            key=key,
            name=terms.name if terms else symbol,
            product=product,
            qty=qty,
            settled=sum(x.qty for x in lots if x.settles_on <= today and not x.short),
            sellable=self._sellable(terms, product) if terms and product != "AUCTION" else 0,
            average=round(cost / qty, 2),
            cost=cost,
            charges=round(sum(x.charges for x in lots), 2),
            margin=round(sum(x.margin for x in lots), 2),
            target=levels.target,
            stop=levels.stop,
            lots=tuple(lots),
            locked=sum(x.qty for x in lots if x.locked(today)),
            paused=self._events.paused(symbol) if product in KEPT else None,
            short=lots[0].short,
            borrowed=round(sum(x.borrowed for x in lots), 2),
            interest=round(sum(x.interest for x in lots), 2),
            call_due=min((x.call_due for x in lots if x.call_due), default=None),
        )
        q = self._spec.quote(key)
        if q is None:
            return replace(pos, call_short=None) if pos.call_due else pos
        if pos.call_due:
            pos = replace(pos, call_short=self._loans.short(symbol, lots, q))
        if product == "AUCTION":
            return replace(pos, ltp=q.ltp, ltp_ts=q.ts)
        # outside trading the buyers and sellers last seen are from before it stopped
        trading = self._phase(terms, self._clock.now_ms()) == "open"
        at = _closes_at(q, pos.short) if trading else q.ltp
        value = round(at * qty, 2)
        if product == "INTRADAY":
            p = self._params()
            rates = share_rates(p.charges, p.share_charges)
            selling = order_charges(rates, sale=not pos.short, intraday=value).total
        else:
            # trade-to-trade shares are never sold the day they are bought
            waits = terms is not None and terms.delivery_only
            new = [] if waits else [x for x in lots if x.day == today]
            today_s = sum(x.qty for x in new)
            selling = self._sale_charges(symbol, at, qty, today_s, product, today).total
            selling -= self._given_back(new)
        way = -1 if pos.short else 1
        gross = round(way * (value - cost), 2) + 0.0  # never -0.0
        close = self._events.previous_close(symbol, q)
        since = [(x.price if x.day == today else close or x.price, x.qty) for x in lots]
        return replace(
            pos,
            ltp=q.ltp,
            ltp_ts=q.ts,
            close_price=(q.ask if pos.short else q.bid) if trading else q.ltp,
            value=value,
            gross=gross,
            net=round(gross - pos.charges - selling - pos.interest, 2),
            day_gross=round(way * sum((at - was) * n for was, n in since), 2) + 0.0,
        )

    def _given_back(self, lots: Iterable[Lot]) -> float:
        """What selling these shares the day they were bought takes off their purchases' charges."""
        costs: dict[str, float] = {}
        for x in lots:
            costs[x.order_id] = costs.get(x.order_id, 0.0) + x.cost
        back = 0.0
        for purchase_id, cost in costs.items():
            o = self._as_stands(purchase_id)
            back += o.charged - replace(o, netted=round(o.netted + cost, 2)).charges().total
        return back


def _joined(store: ShareStore, order: Order) -> list[Lot]:
    """An order's lots, those alike in all but their size made one: a waiting order fills in
    many small parts at one price."""
    out: dict[tuple[object, ...], Lot] = {}
    for x in store.lots_of(order.id):
        same = (
            *(x.order_id, x.sale_id, x.price, x.sold_price, x.product, x.day, x.sold_day),
            *(x.marked, x.call_due),
        )
        first = out.get(same)
        if first is None:
            out[same] = x
            continue
        out[same] = replace(
            first,
            qty=first.qty + x.qty,
            charges=round(first.charges + x.charges, 2),
            sale_charges=round(first.sale_charges + x.sale_charges, 2),
            margin=round(first.margin + x.margin, 2),
            borrowed=round(first.borrowed + x.borrowed, 2),
            interest=round(first.interest + x.interest, 2),
        )
        store.drop_lot(x.id)
    return list(out.values())


def _rounded(target: float | None, stop: float | None, tick: float) -> Levels:
    return Levels(
        None if target is None else round_to_tick(target, tick),
        None if stop is None else round_to_tick(stop, tick),
    )


def _bought_back_refusal(symbol: str, qty: int, free: int) -> str:
    """Why more shares cannot be bought back than the `free` of the `qty` sold short."""
    if free < qty:
        return f"{qty - free:,} of the {qty:,} {symbol} sold are already on a purchase"
    return f"only {qty:,} {symbol} were sold: buy those back first"


def _closes_at(q: ShareQuote, short: bool) -> float:
    """What a share held sells at now, or what one sold short is bought back at."""
    return (q.ask if short else q.bid) or q.ltp


def _reached(levels: Levels, q: ShareQuote, *, short: bool) -> Reason | None:
    """Whether a target has someone to trade at it, or the last price is at the stop."""
    way, other = (-1, q.ask) if short else (1, q.bid)
    if levels.target is not None and other is not None and way * (other - levels.target) >= 0:
        return "target"
    if levels.stop is not None and way * (q.ltp - levels.stop) <= 0:
        return "stop"
    return None


def _own_levels_refusal(order: Order, price: float) -> str | None:
    """Why an order gets nothing in an auction that came to `price`: past its own target or stop
    already, it would be closed again at once."""
    if not order.opens or order.filled:
        return None
    if order.limit is not None:
        price = max(order.limit, price) if order.short else min(order.limit, price)
    return _levels_refusal(Levels(order.target, order.stop), price, price, short=order.short)


def _levels_refusal(levels: Levels, closes_at: float, last: float, *, short: bool) -> str | None:
    """A target is where it earns, above the price, and a stop below; a short's the other way
    round."""
    way = -1 if short else 1
    gains, loses = ("below", "above") if short else ("above", "below")
    if levels.target is not None and way * (levels.target - closes_at) <= 0:
        return f"the target {_price(levels.target)} must be {gains} the price {_price(closes_at)}"
    if levels.stop is not None and way * (levels.stop - last) >= 0:
        return f"the stop {_price(levels.stop)} must be {loses} the price {_price(last)}"
    return None
