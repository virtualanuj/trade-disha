"""The paper orders and holdings of shares (spec §8.12).

An order fills against the five levels the feed shows, at once or as they change, and lapses
when its day ends. What it bought is kept as lots; holdings and positions are the open lots
added up. Every fill writes the order, its lots, their charges and the bank's move in one
transaction, so what is stored always adds up. Nothing here reaches a broker.

What falls due at the end of a day (orders lapsing, intraday shares sold or delivered) is
worked out from what is stored, so a day the app missed is done at the next start, and doing it
twice changes nothing.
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
from tradedisha.core.engine.signal_common import round_to_tick
from tradedisha.core.store.db import transaction
from tradedisha.trade.bank import PaperBank
from tradedisha.trade.charges import OrderCharges
from tradedisha.trade.shares.charges import lot_weights, order_charges, share_out, share_rates
from tradedisha.trade.shares.events import SOLD_LATELY_DAYS, EventDesk
from tradedisha.trade.shares.fills import Fill, Side, Taken, match, traded_through
from tradedisha.trade.shares.lots import Lot, Product, Reason, close, split, take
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
    from tradedisha.core.feed.bus import StampedTick
    from tradedisha.trade.parameters import TradeParams

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Position:
    """A share held in one product: its open lots added up, at the price it has now. The live
    figures are None until it has one."""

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
    margin: float  # held in the bank (intraday)
    target: float | None
    stop: float | None
    lots: tuple[Lot, ...]  # first bought first
    ltp: float | None = None
    ltp_ts: int | None = None
    close_price: float | None = None  # what a sale gets now: the bid; None with no buyer
    value: float | None = None
    gross: float | None = None
    net: float | None = None  # had it all been sold now
    day_gross: float | None = None  # since yesterday's close, or since bought today
    locked: int = 0  # bonus shares, not on sale yet
    paused: str | None = None  # why nothing is sold: a company event is suspected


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
    held: int  # of this product
    sellable: int
    average: float | None  # what those held cost
    margin_pct: float | None  # an intraday order's margin; None: it has no intraday
    no_intraday: str | None
    price: float | None  # the average it would trade at
    value: float | None
    charges: OrderCharges | None
    needed: float | None  # what must be free in the bank
    available: float
    settles_on: str  # the day a delivery is in the account, ISO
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
        self._events = EventDesk(
            self.store, spec, params=lambda: self._params().share_events, reload=self._reload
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

    def default_qty(self) -> int:
        return self._spec.default_qty()

    # -- the trader's orders ------------------------------------------------------------

    def quote(self, r: OrderRequest) -> OrderQuote:
        """What the order would be now, and why it would be refused, if it would."""
        terms = self._terms(r.symbol)
        q = self._spec.quote(terms.key)
        now = self._clock.now_ms()
        refusal = self._refusal(r, terms, q, now)
        draft = value = None
        if r.qty > 0 and q is not None:
            draft = self._draft(r, terms, q, now)
            value = round(draft.estimate * r.qty, 2)
        if draft is not None and refusal is None:
            refusal = self._short_of_money(draft)
        held = self._held(terms.symbol, r.product)
        qty = sum(x.qty for x in held)
        return OrderQuote(
            symbol=terms.symbol,
            key=terms.key,
            name=terms.name,
            side=r.side,
            product=r.product,
            qty=r.qty,
            limit=r.limit,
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
            price=round(draft.estimate, 2) if draft else None,
            value=value,
            charges=self._quoted_charges(draft) if draft else None,
            needed=draft.needed() if draft else None,
            available=self._bank.summary().available,
            settles_on=self._clock.settlement_day(self._clock.today()).isoformat(),
            refusal=refusal,
        )

    def _quoted_charges(self, draft: Order) -> OrderCharges:
        """A sale's depend on which shares it takes: those bought today are intraday."""
        if draft.side == "BUY" or draft.product == "INTRADAY":
            return draft.all_charges()
        held = self._held(draft.symbol, "DELIVERY")
        same_day = min(draft.qty, sum(x.qty for x in held if x.day == draft.day))
        return self._sale_charges(draft.symbol, draft.estimate, draft.qty, same_day)

    def _sale_charges(self, symbol: str, price: float, qty: int, same_day: int) -> OrderCharges:
        """Selling a holding now, `same_day` of it bought today."""
        p = self._params()
        out = qty - same_day
        return order_charges(
            share_rates(p.charges, p.share_charges),
            sale=True,
            delivery=round(price * out, 2),
            intraday=round(price * same_day, 2),
            dp=out > 0 and not self.store.dp_charged(symbol, self.today()),
        )

    def submit(self, r: OrderRequest) -> Order:
        """Place a paper order: it meets the book at once, and what does not fill waits. Raises
        `PaperError` with the reason when it is refused."""
        terms = self._terms(r.symbol)
        q = self._spec.quote(terms.key)
        now = self._clock.now_ms()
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
        terms = self._terms(order.symbol)
        q = self._spec.quote(order.key)
        now = self._clock.now_ms()
        if qty <= order.filled:
            raise PaperError(f"{order.filled} have filled already: the quantity must be more")
        r = OrderRequest(order.symbol, order.side, order.product, qty, limit)
        refusal = self._refusal(r, terms, q, now, instead_of=order)
        if refusal is None and q is None:
            refusal = f"no price for {terms.symbol} yet"
        if refusal is not None or q is None:
            raise PaperError(refusal or "")
        changed = replace(order, qty=qty, limit=limit)
        changed = replace(changed, estimate=self._estimate(changed, q))
        self._reserve(changed.needed() - order.reserved)
        self._enter(changed, now)
        return self._as_stands(order.id)

    def withdraw(self, order_id: str) -> Order:
        """Take a waiting order back; what has filled stays."""
        done = self._end(self._waiting(order_id), "withdrawn", self._clock.now_ms())
        self._on_change()
        return done

    def set_levels(
        self, symbol: str, product: Product, *, target: float | None, stop: float | None
    ) -> Levels:
        """Change the target and the stop on what is held; None takes one off."""
        terms = self._terms(symbol)
        if not self._held(terms.symbol, product):
            raise PaperError(f"no {terms.symbol} is held")
        if not self._spec.feed_live():
            raise PaperError("feed is not live, so there is no price to check the levels at")
        q = self._spec.quote(terms.key)
        if q is None:
            raise PaperError(f"no price for {terms.symbol} yet")
        levels = _rounded(target, stop, terms.tick)
        bad = _levels_refusal(levels, q.bid or q.ltp, q.ltp)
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
        so the shares it is selling already are its own."""
        return (
            self._when_refusal(r, now)
            or self._size_refusal(r, terms, q)
            or self._product_refusal(r, terms, now)
            or (
                self._sale_refusal(r, terms, instead_of)
                if r.side == "SELL"
                else self._entry_levels_refusal(r, terms, q)
            )
        )

    def _when_refusal(self, r: OrderRequest, now: int) -> str | None:
        if self._replay and r.product == "DELIVERY":
            return "a replay's day is over: its shares can only be traded intraday"
        if not self._trading_at(now):
            return f"the market is closed: shares trade {self._clock.hours_text()}"
        if not self._spec.feed_live():
            return "feed is not live"
        return None

    def _size_refusal(self, r: OrderRequest, terms: ShareTerms, q: ShareQuote | None) -> str | None:
        if r.qty < 1:
            return "the quantity must be at least 1"
        if r.qty % terms.lot:
            return f"{terms.symbol} trades in multiples of {terms.lot:,}"
        if r.limit is None:
            return None
        low, high = (q.lower_circuit, q.upper_circuit) if q else (None, None)
        if r.limit <= 0 or (low and r.limit < low) or (high and r.limit > high):
            band = f", {_price(low)} to {_price(high)}" if low and high else ""
            return f"{_price(r.limit)} is outside today's limits{band}"
        if abs(round_to_tick(r.limit, terms.tick) - r.limit) > 1e-6:
            return f"{terms.symbol}'s prices move in steps of {_price(terms.tick)}"
        return None

    def _product_refusal(self, r: OrderRequest, terms: ShareTerms, now: int) -> str | None:
        if r.product == "DELIVERY" or r.side == "SELL":
            return None
        if terms.margin_pct is None:
            return f"no intraday in {terms.symbol}: {terms.no_intraday or 'not on the list'}"
        last = self._spec.last_entry()
        if self._spec.enforce_hours and ms_to_ist(now).time() >= last:
            return f"no intraday purchase after {last:%H:%M}"
        return None

    def _sale_refusal(
        self, r: OrderRequest, terms: ShareTerms, instead_of: Order | None
    ) -> str | None:
        held = self._held(terms.symbol, r.product)
        qty = sum(x.qty for x in held)
        paused = self._events.paused(terms.symbol) if r.product == "DELIVERY" else None
        if paused is not None:
            return paused
        if not qty:
            how = "is held" if r.product == "DELIVERY" else "was bought intraday"
            return f"no {terms.symbol} {how}"
        free = self._sellable(terms, r.product) + (instead_of.left if instead_of else 0)
        wanted = r.qty - (instead_of.filled if instead_of else 0)
        if wanted <= free:
            return None
        today = self.today()
        coming = [x for x in held if x.settles_on > today]
        if terms.delivery_only and coming:
            n = sum(x.qty for x in coming)
            return (
                f"{terms.symbol} is delivery only: {n:,} of the {qty:,} held settle on"
                f" {_dmy(coming[-1].settles_on)} and cannot be sold before"
            )
        locked = [x for x in held if x.locked(today)]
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
        self, r: OrderRequest, terms: ShareTerms, q: ShareQuote | None
    ) -> str | None:
        levels = _rounded(r.target, r.stop, terms.tick)
        if q is None or levels == Levels():
            return None
        at = r.limit if r.limit is not None else (q.ask or q.ltp)
        return _levels_refusal(levels, at, min(at, q.ltp) if r.limit is None else at)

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
        for a trade-to-trade share, those not settled, nor bonus shares not listed yet."""
        today = self.today()
        free = sum(
            x.qty
            for x in self._held(terms.symbol, product)
            if not x.locked(today) and (not terms.delivery_only or x.settles_on <= today)
        )
        on_sale = sum(o.left for o in self._sales(terms.symbol, product))
        return max(free - on_sale, 0)

    def _sales(self, symbol: str, product: Product) -> list[Order]:
        return [
            o
            for o in self.orders.values()
            if o.side == "SELL" and o.symbol == symbol and o.product == product
        ]

    # -- an order's life ------------------------------------------------------------------

    def _draft(
        self, r: OrderRequest, terms: ShareTerms, q: ShareQuote, now: int, reason: Reason = "hand"
    ) -> Order:
        p = self._params()
        levels = _rounded(r.target, r.stop, terms.tick)
        order = Order(
            id=_new_id(),
            symbol=terms.symbol,
            key=terms.key,
            side=r.side,
            product=r.product,
            qty=r.qty,
            limit=r.limit,
            reason=reason,
            day=ms_to_ist(now).date().isoformat(),
            placed_ts=now,
            rates=share_rates(p.charges, p.share_charges),
            estimate=q.ltp,
            margin_pct=terms.margin_pct if r.product == "INTRADAY" else None,
            target=levels.target,
            stop=levels.stop,
        )
        return replace(order, estimate=self._estimate(order, q))

    def _estimate(self, order: Order, q: ShareQuote) -> float:
        """The price its waiting part is reckoned at: the limit, or what the book shows for it,
        with anything past the fifth level at that level's price."""
        if order.limit is not None:
            return order.limit
        seen = self._taken.get((order.key, order.side), Taken())
        fills = match(order.side, order.left, None, q.depth, Taken(dict(seen.at)))
        if not fills:
            return q.ltp
        short = order.left - sum(f.qty for f in fills)
        return (sum(f.price * f.qty for f in fills) + short * fills[-1].price) / order.left

    def _enter(self, order: Order, now: int) -> None:
        """Put an order in the book, new or changed, and see what it meets."""
        order = replace(order, reserved=order.needed())
        with transaction(self.store.conn):
            self.store.put_order(order)
        self.orders[order.id] = order
        self._new.add(order.id)
        self._meet(order, now, "live")
        self._on_change()

    def _end(self, order: Order, state: OrderState, now: int) -> Order:
        done = replace(order, state=state, done_ts=now, reserved=0.0)
        with transaction(self.store.conn):
            self.store.put_order(done)
        self.orders.pop(order.id, None)
        self._new.discard(order.id)
        return done

    def _as_stands(self, order_id: str) -> Order:
        stored = self.store.order(order_id)
        assert stored is not None
        return stored

    def _meet(self, order: Order, now: int, quality: Quality) -> bool:
        """What an order gets from its share's book now. True: something."""
        q = self._spec.quote(order.key)
        if q is None:
            return False
        waiting = order.id not in self._new
        self._new.discard(order.id)
        taken = self._taken.setdefault((order.key, order.side), Taken())
        fills = match(order.side, order.left, order.limit, q.depth, taken, waiting=waiting)
        if waiting and order.limit is not None:
            got = sum(f.qty for f in fills)
            traded = (q.volume or 0) - self._volume.get(order.key, q.volume or 0) - got
            fills += traded_through(order.side, order.left - got, order.limit, q.ltp, traded)
        if order.key not in self._volume:
            self._volume[order.key] = q.volume or 0
        if not fills:
            return False
        self._fill(replace(order, quality=quality), fills, now)
        return True

    # -- a fill ---------------------------------------------------------------------------

    def _fill(self, order: Order, fills: Sequence[Fill], now: int) -> None:
        """Write what an order got: the order, its lots, everyone's charges and the bank's
        move, all or nothing."""
        with transaction(self.store.conn):
            self.store.add_fills(order.id, now, fills)
            if order.side == "BUY":
                order, move, charges = self._bought(order, fills, now)
            else:
                order, move, charges = self._sold(order, fills, now)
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

    def _bought(self, order: Order, fills: Sequence[Fill], now: int) -> tuple[Order, Move, float]:
        """New lots for what was bought, or more in the lot this order has at that price."""
        day = ms_to_ist(now).date()
        intraday = order.product == "INTRADAY"
        pct = (order.margin_pct or 100.0) / 100 if intraday else 0.0
        held = {x.price: x for x in self.store.lots_of(order.id) if x.sale_id is None}
        value = margin = 0.0
        for f in fills:
            cost = round(f.price * f.qty, 2)
            holds = round(cost * pct, 2)
            value, margin = value + cost, margin + holds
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
                )
            else:
                lot = replace(lot, qty=lot.qty + f.qty, margin=round(lot.margin + holds, 2))
            held[f.price] = lot
            self.store.put_lot(lot)
        order = self._traded(order, fills, value, netted=value if intraday else 0.0)
        order, charges = self._charge(order)
        if order.target is not None or order.stop is not None:
            self._keep_levels(order.symbol, order.product, Levels(order.target, order.stop))
        return order, bought(order.product, value, margin, charges), charges

    def _sold(self, order: Order, fills: Sequence[Fill], now: int) -> tuple[Order, Move, float]:
        """The lots a sale takes, closed at what it got. Shares bought today are netted, which
        makes their purchase cheaper too."""
        today = ms_to_ist(now).date().isoformat()
        terms = self._spec.share(order.symbol)
        settled_only = terms is not None and terms.delivery_only
        done: list[Lot] = []
        for f in fills:
            held = [
                x
                for x in self._open_lots()
                if x.symbol == order.symbol and x.product == order.product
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
        leaves = len(netted) < len(done)
        if leaves and not order.dp and not self.store.dp_charged(order.symbol, today):
            order = replace(order, dp=True)
        order, charges = self._charge(order)
        if order.product == "DELIVERY":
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
        charges = round(charges, 2)
        return order, sold(done, today, charges), charges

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
        sale = order.side == "SELL"
        lots = _joined(self.store, order)
        weights = lot_weights(
            order.rates,
            now,
            sale=sale,
            values=[(x.proceeds if sale else x.cost, x.intraday) for x in lots],
        )
        for lot, part in zip(lots, share_out(now.total, weights), strict=True):
            self.store.put_lot(
                replace(lot, sale_charges=part) if sale else replace(lot, charges=part)
            )
        return replace(order, charged=now.total), round(now.total - order.charged, 2)

    def _move(self, order: Order, qty: int, m: Move, charges: float, now: int) -> None:
        kinds: dict[Product, tuple[MoveKind, MoveKind]] = {
            "DELIVERY": ("BUY", "SELL"),
            "INTRADAY": ("MARGIN", "RELEASE"),
        }
        due_on = self._clock.settlement_day(ms_to_ist(now).date()).isoformat()
        self.store.add_move(
            BankMove(
                ts=now,
                kind=kinds[order.product][order.side == "SELL"],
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
        """Sell what has reached its target, once a buyer pays it, or its stop, at the last
        price. True: something was sold."""
        did = False
        for (symbol, product), levels in list(self.levels.items()):
            held = self._held(symbol, product)
            if not held or held[0].key != key:
                continue
            if product == "DELIVERY" and self._events.waits(symbol, q):
                continue
            reason: Reason | None = None
            if levels.target is not None and q.bid is not None and q.bid >= levels.target:
                reason = "target"
            elif levels.stop is not None and q.ltp <= levels.stop:
                reason = "stop"
            sales = self._sales(symbol, product)
            if reason is None or any(o.reason != "hand" for o in sales):
                continue
            did = self._sell_all(symbol, product, reason, now, quality) or did
        return did

    def _sell_all(
        self, symbol: str, product: Product, reason: Reason, now: int, quality: Quality
    ) -> bool:
        """Sell everything of a share at the market, in place of any sale waiting."""
        terms, q = self._spec.share(symbol), None
        if terms is not None:
            q = self._spec.quote(terms.key)
        if terms is None or q is None:
            return False
        for o in self._sales(symbol, product):
            self._end(o, "withdrawn", now)
        qty = self._sellable(terms, product)
        if qty <= 0:
            return False
        r = OrderRequest(symbol, "SELL", product, qty)
        order = self._draft(r, terms, q, now, reason)
        with transaction(self.store.conn):
            self.store.put_order(order)
        self.orders[order.id] = order
        self._new.add(order.id)
        self._meet(order, now, quality)
        return True

    # -- the market's calls -------------------------------------------------------------------

    def on_tick(self, st: StampedTick) -> None:
        """A share's orders meet its new book, then its target and stop are looked at."""
        key, now = st.tick.key, st.tick.ts
        if not any(o.key == key for o in self.orders.values()) and not any(
            x.key == key for x in self.lots
        ):
            return
        q = self._spec.quote(key)
        if q is None or not self._trading_at(now) or not self._trading_at(self._clock.now_ms()):
            return
        quality: Quality = "after_gap" if key in self._gap else "live"
        self._gap.discard(key)
        doubts = self._events.doubts()
        for symbol in {x.symbol for x in self.lots if x.key == key and x.product == "DELIVERY"}:
            self._events.waits(symbol, q)
        did = self._events.doubts() != doubts
        for order in [o for o in self.orders.values() if o.key == key]:
            if order.id in self.orders and order.day == self.today():
                did = self._meet(order, now, quality) or did
        did = self._watch_levels(key, q, now, quality) or did
        self._volume[key] = q.volume or 0
        if did:
            self._on_change()

    def tick(self, now_ms: int) -> None:
        if (self.orders or self.lots) and self._settle_up(now_ms):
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
        """End what has run its day: orders lapse when it closes, and intraday shares are sold
        at the square-off time, or, once that is missed, at the last price recorded before it.
        True: something changed."""
        did = False
        today = ms_to_ist(now).date()
        for order in list(self.orders.values()):
            day = date.fromisoformat(order.day)
            closes = self._clock.session_bounds(day)[1]
            if day < today or (self._spec.enforce_hours and now >= closes):
                self._end(order, "lapsed", min(now, closes))
                did = True
        intraday = {(x.symbol, x.day) for x in self.lots if x.product == "INTRADAY"}
        for symbol, bought_on in sorted(intraday):
            day = date.fromisoformat(bought_on)
            over = now >= self._clock.session_bounds(day)[1]
            if day == today and not self._spec.enforce_hours:
                continue
            if day < today or over:
                self._finish(symbol, day)
                did = True
            elif now >= self._square_off_ms(day):
                did = self._square_off(symbol, now) or did
        return (not self._replay and self._events.due()) or did

    # -- company events -----------------------------------------------------------------------

    def to_ask(self) -> list[str]:
        """The shares whose events matter: those held, and those of another day sold in the
        last week, which are still entitled if they were sold on the ex-date or later."""
        if self._replay:
            return []
        since = (self._clock.today() - timedelta(days=SOLD_LATELY_DAYS)).isoformat()
        held = [x.symbol for x in self.lots if x.product == "DELIVERY"]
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
        """Sell a share's intraday lots at the market. With the feed down nothing is done, and
        the day's end does it at the last recorded price."""
        if any(o.reason == "square_off" for o in self._sales(symbol, "INTRADAY")):
            return False  # waiting for a buyer
        if not self._spec.feed_live():
            return False
        for o in [o for o in self.orders.values() if o.symbol == symbol]:
            if o.product == "INTRADAY" and o.side == "BUY":
                self._end(o, "withdrawn", now)
        return self._sell_all(symbol, "INTRADAY", "square_off", now, "live")

    def _finish(self, symbol: str, day: date) -> None:
        """The day is over with intraday shares unsold. If the square-off was tried, nobody
        bought them; else it was missed, and is done now at the last price recorded before it.
        Shares with no buyer, or no price, are delivered."""
        at = self._square_off_ms(day)
        lots = [x for x in self._held(symbol, "INTRADAY") if x.day == day.isoformat()]
        price = None
        if not self.store.square_off_tried(symbol, day.isoformat()):
            price = self._spec.last_recorded(lots[0].key, at)
        no_buyer = price is not None and not price.bid and bool(price.ask)
        if price is None or no_buyer or ms_to_ist(price.ts).date() != day:
            self._deliver(lots, self._clock.session_bounds(day)[1])
            return
        p = self._params()
        at = max(at, *(x.ts for x in lots))
        gets = price.to_close(1)
        order = Order(
            id=_new_id(),
            symbol=symbol,
            key=lots[0].key,
            side="SELL",
            product="INTRADAY",
            qty=sum(x.qty for x in lots),
            limit=None,
            reason="square_off",
            day=day.isoformat(),
            placed_ts=at,
            rates=share_rates(p.charges, p.share_charges),
            estimate=gets,
            quality="stale",
        )
        self._fill(order, [Fill(gets, order.qty)], at)

    def _deliver(self, lots: Sequence[Lot], at: int) -> None:
        """Intraday shares that could not be sold are kept: paid for in full, and charged as a
        delivery."""
        with transaction(self.store.conn):
            for order_id in dict.fromkeys(x.order_id for x in lots):
                mine = [x for x in lots if x.order_id == order_id]
                cost = round(sum(x.cost for x in mine), 2)
                margin = round(sum(x.margin for x in mine), 2)
                for x in mine:
                    self.store.put_lot(replace(x, product="DELIVERY", margin=0.0))
                order = self._as_stands(order_id)
                order = replace(order, netted=round(order.netted - cost, 2))
                order, charges = self._charge(order)
                self.store.put_order(order)
                paid = bought("DELIVERY", cost, 0.0, charges)
                self._move(
                    replace(order, product="DELIVERY"),
                    sum(x.qty for x in mine),
                    replace(paid, held=-margin),
                    charges,
                    at,
                )
            self.lots = self._open_lots()
            self._drop_levels(lots[0].symbol, "INTRADAY")
        log.warning("paper %s bought intraday could not be sold: delivered", lots[0].symbol)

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
            settled=sum(x.qty for x in lots if x.settles_on <= today),
            sellable=self._sellable(terms, product) if terms else 0,
            average=round(cost / qty, 2),
            cost=cost,
            charges=round(sum(x.charges for x in lots), 2),
            margin=round(sum(x.margin for x in lots), 2),
            target=levels.target,
            stop=levels.stop,
            lots=tuple(lots),
            locked=sum(x.qty for x in lots if x.locked(today)),
            paused=self._events.paused(symbol) if product == "DELIVERY" else None,
        )
        q = self._spec.quote(key)
        if q is None:
            return pos
        at = q.bid or q.ltp
        value = round(at * qty, 2)
        if product == "INTRADAY":
            p = self._params()
            rates = share_rates(p.charges, p.share_charges)
            selling = order_charges(rates, sale=True, intraday=value).total
        else:
            # trade-to-trade shares are never sold the day they are bought
            waits = terms is not None and terms.delivery_only
            new = [] if waits else [x for x in lots if x.day == today]
            selling = self._sale_charges(symbol, at, qty, sum(x.qty for x in new)).total
            selling -= self._given_back(new)
        gross = round(value - cost, 2)
        close = self._events.previous_close(symbol, q)
        since = [(x.price if x.day == today else close or x.price, x.qty) for x in lots]
        return replace(
            pos,
            ltp=q.ltp,
            ltp_ts=q.ts,
            close_price=q.bid,
            value=value,
            gross=gross,
            net=round(gross - pos.charges - selling, 2),
            day_gross=round(sum((at - was) * n for was, n in since), 2),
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
        same = (x.order_id, x.sale_id, x.price, x.sold_price, x.product, x.day, x.sold_day)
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
        )
        store.drop_lot(x.id)
    return list(out.values())


def _rounded(target: float | None, stop: float | None, tick: float) -> Levels:
    return Levels(
        None if target is None else round_to_tick(target, tick),
        None if stop is None else round_to_tick(stop, tick),
    )


def _levels_refusal(levels: Levels, sells_at: float, last: float) -> str | None:
    if levels.target is not None and levels.target <= sells_at:
        return f"the target {_price(levels.target)} must be above the price {_price(sells_at)}"
    if levels.stop is not None and levels.stop >= last:
        return f"the stop {_price(levels.stop)} must be below the price {_price(last)}"
    return None
