"""The share book's ledger (spec §30.1): what an order got, written.

One fill changes the order, its lots, the charges of every order it touches and the bank. The
ledger writes all of it in one transaction, or none of it, and hands back what was written:
the book puts that in memory once the transaction is through, so a write that fails leaves the
book as it was, and as it is stored (spec §31).

The ledger reads the database alone, never the book in memory: inside its transaction the
database is what will be true, and the book is not yet.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from tradedisha.core.clock import ms_to_ist
from tradedisha.core.store.db import transaction
from tradedisha.trade.shares.charges import lot_weights, share_out
from tradedisha.trade.shares.lots import KEPT, Lot, Product, close, split, take
from tradedisha.trade.shares.money import Move, bought, sold
from tradedisha.trade.shares.store import BankMove, Levels, MoveKind, ShareStore

if TYPE_CHECKING:
    from tradedisha.core.engine.share_book import ShareBookSpec
    from tradedisha.trade.shares.fills import Fill, Side
    from tradedisha.trade.shares.orders import Order

# the bank's word for a product's move: what opens it, what closes it
MOVE_KINDS: dict[Product, tuple[MoveKind, MoveKind]] = {
    "DELIVERY": ("BUY", "SELL"),
    "INTRADAY": ("MARGIN", "RELEASE"),
    "MTF": ("FUNDED", "REPAID"),
    "AUCTION": ("SHORTAGE", "AUCTION"),
}


def new_id() -> str:
    """An order's or a lot's id."""
    return uuid.uuid4().hex[:12]


def as_stands(store: ShareStore, order_id: str) -> Order:
    """The order a lot names, as it is stored."""
    stored = store.order(order_id)
    if stored is None:  # a lot names the order that bought it: one cannot be without the other
        raise LookupError(f"order {order_id} of a lot held is not stored")
    return stored


@dataclass(frozen=True)
class Written:
    """What a write left, for the book to adopt: the lots open, the targets and stops, and the
    other orders it changed (a purchase made cheaper by a sale of the same day, the one that
    now carries the day's pledge fee), as they now stand."""

    lots: list[Lot]
    levels: dict[tuple[str, Product], Levels]
    orders: tuple[Order, ...] = ()


class FillLedger:
    """Writes fills. `replay`: the day is a past one, and the book holds its own day's
    intraday shares alone."""

    def __init__(self, store: ShareStore, spec: ShareBookSpec, *, replay: bool) -> None:
        self._store = store
        self._spec = spec
        self._clock = spec.clock
        self._replay = replay

    # -- reading ------------------------------------------------------------------------------

    def open_lots(self) -> list[Lot]:
        """The lots open, first bought first; in a replay, only its own day's."""
        lots = self._store.open_lots()
        if self._replay:
            today = self._today()
            lots = [x for x in lots if x.day == today and x.product == "INTRADAY"]
        return lots

    def pledges(self, symbol: str, product: Product, side: Side, day: str) -> bool:
        """Whether an order would carry the day's fee for pledging the share, or freeing it."""
        return product == "MTF" and not self._store.pledge_charged(symbol, day, side)

    def _today(self) -> str:
        return self._clock.today().isoformat()

    def _held(self, symbol: str, product: Product) -> list[Lot]:
        return [x for x in self.open_lots() if x.symbol == symbol and x.product == product]

    # -- a fill -------------------------------------------------------------------------------

    def fill(self, order: Order, fills: Sequence[Fill], now: int) -> tuple[Order, Written]:
        """Write what an order got: the order, its lots, everyone's charges and the bank's
        move, all or nothing. Returns the order as it now stands, and the rest."""
        others: dict[str, Order] = {}
        with transaction(self._store.conn):
            levels = self._store.levels()
            self._store.add_fills(order.id, now, fills)
            if order.opens:
                order, move, charges = self._opened(order, fills, now, levels)
            else:
                order, move, charges = self._closed(order, fills, now, others)
            order = replace(order, reserved=order.needed())
            if order.left == 0:
                order = replace(order, state="filled", done_ts=now, reserved=0.0)
            self._store.put_order(order)
            self._move(order, sum(f.qty for f in fills), move, charges, now)
            lots = self.open_lots()
            self._drop_levels(order.symbol, order.product, lots, levels)
        return order, Written(lots, levels, tuple(others.values()))

    def _opened(
        self,
        order: Order,
        fills: Sequence[Fill],
        now: int,
        levels: dict[tuple[str, Product], Levels],
    ) -> tuple[Order, Move, float]:
        """New lots for what was bought, or sold short, or more in the lot this order has at
        that price."""
        day = ms_to_ist(now).date()
        intraday, funded = order.product == "INTRADAY", order.product == "MTF"
        starts = not order.filled or not self._held(order.symbol, order.product)
        pct = (order.margin_pct or 100.0) / 100 if intraday or funded else 0.0
        held = {x.price: x for x in self._store.lots_of(order.id) if x.sale_id is None}
        value = margin = 0.0
        for f in fills:
            cost = round(f.price * f.qty, 2)
            holds = round(cost * pct, 2)
            value, margin = value + cost, margin + holds
            borrowed = round(cost - holds, 2) if funded else 0.0
            lot = held.get(f.price)
            if lot is None:
                lot = Lot(
                    id=new_id(),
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
            self._store.put_lot(lot)
        first = not self._store.pledge_charged(order.symbol, day.isoformat(), "BUY")
        order = replace(order, pledge=funded and (first or (order.pledge and order.filled > 0)))
        order = _traded(order, fills, value, netted=value if intraday else 0.0)
        order, charges = self._charge(order)
        if starts:  # later parts leave the levels alone: they may have been moved since
            was = levels.get((order.symbol, order.product), Levels())
            own = Levels(
                was.target if order.target is None else order.target,
                was.stop if order.stop is None else order.stop,
            )
            if own != was:
                self._keep_levels(order.symbol, order.product, own, levels)
        return order, bought(order.product, value, margin, charges), charges

    def _closed(
        self, order: Order, fills: Sequence[Fill], now: int, others: dict[str, Order]
    ) -> tuple[Order, Move, float]:
        """The lots a sale takes, closed at what it got, or those a purchase buys back. Shares
        bought today are netted, which makes their purchase cheaper too: each purchase changed
        is put in `others`."""
        today = ms_to_ist(now).date().isoformat()
        terms = self._spec.share(order.symbol)
        settled_only = terms is not None and terms.delivery_only
        done: list[Lot] = []
        for f in fills:
            held = [
                x
                for x in self.open_lots()
                if x.symbol == order.symbol
                and x.product == order.product
                and (order.product != "AUCTION" or x.settles_on == order.day)
            ]
            for lot, qty in take(held, f.qty, today, settled_only=settled_only):
                part, rest = split(lot, qty, new_id())
                part = close(
                    part, sale_id=order.id, day=today, ts=now, price=f.price, reason=order.reason
                )
                self._store.put_lot(part)
                if rest is not None:
                    self._store.put_lot(rest)
                done.append(part)
        netted = [x for x in done if x.intraday]
        order = _traded(
            order,
            fills,
            round(sum(x.proceeds for x in done), 2),
            netted=round(sum(x.proceeds for x in netted), 2),
        )
        if order.product in KEPT and len(netted) < len(done):  # some leave the account
            dp = order.dp or not self._store.dp_charged(order.symbol, today)
            pledge = order.pledge or self.pledges(order.symbol, order.product, "SELL", today)
            order = replace(order, dp=dp, pledge=pledge)
        order, charges = self._charge(order)
        if order.product in KEPT:
            costs: dict[str, float] = {}
            for x in netted:
                costs[x.order_id] = costs.get(x.order_id, 0.0) + x.cost
            for purchase_id, cost in costs.items():
                purchase = as_stands(self._store, purchase_id)
                purchase = replace(purchase, netted=round(purchase.netted + cost, 2))
                purchase, less = self._charge(purchase)
                self._store.put_order(purchase)
                others[purchase.id] = purchase
                charges += less
            if costs and self.pledges(order.symbol, order.product, "BUY", today):
                charges += self._pledge_another(order.symbol, today, others)
        charges = round(charges, 2)
        return order, sold(done, today, charges), charges

    def _pledge_another(self, symbol: str, today: str, others: dict[str, Order]) -> float:
        """The purchase that carried the day's pledge fee is sold: one that is still held carries
        it. Returns what its charges changed by."""
        for x in self.open_lots():
            if (x.symbol, x.product, x.day) == (symbol, "MTF", today):
                order = replace(as_stands(self._store, x.order_id), pledge=True)
                order, more = self._charge(order)
                self._store.put_order(order)
                others[order.id] = order
                return more
        return 0.0

    def _charge(self, order: Order) -> tuple[Order, float]:
        """Work out an order's charges again and share them over its lots, each with its own
        tax. Returns the order and what the charges changed by."""
        now = order.charges()
        lots = _joined(self._store, order)
        weights = lot_weights(
            order.rates,
            now,
            sale=order.side == "SELL",
            values=[(x.cost if order.opens else x.proceeds, x.intraday) for x in lots],
        )
        for lot, part in zip(lots, share_out(now.total, weights), strict=True):
            self._store.put_lot(
                replace(lot, charges=part) if order.opens else replace(lot, sale_charges=part)
            )
        return replace(order, charged=now.total), round(now.total - order.charged, 2)

    def _move(self, order: Order, qty: int, m: Move, charges: float, now: int) -> None:
        due_on = self._clock.settlement_day(ms_to_ist(now).date()).isoformat()
        self._store.add_move(
            BankMove(
                ts=now,
                kind=MOVE_KINDS[order.product][not order.opens],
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

    # -- targets and stops --------------------------------------------------------------------

    def _keep_levels(
        self,
        symbol: str,
        product: Product,
        own: Levels,
        levels: dict[tuple[str, Product], Levels],
    ) -> None:
        self._store.put_levels(symbol, product, own, self._today())
        levels.pop((symbol, product), None)
        if own != Levels():
            levels[symbol, product] = own

    def _drop_levels(
        self,
        symbol: str,
        product: Product,
        lots: Sequence[Lot],
        levels: dict[tuple[str, Product], Levels],
    ) -> None:
        """Once nothing is left to sell."""
        held = any(x.symbol == symbol and x.product == product for x in lots)
        if (symbol, product) in levels and not held:
            self._keep_levels(symbol, product, Levels(), levels)

    # -- the day's end ------------------------------------------------------------------------

    def left_open(self, lots: Sequence[Lot], at: int, *, owed: Callable[[Lot], float]) -> Written:
        """Intraday shares that could not be closed are charged as a delivery. Those bought are
        kept and paid for in full. Those sold short are owed: `owed` is what the auction may
        cost a lot, less what it was sold for, and is kept aside until it is held."""
        symbol = lots[0].symbol
        product: Product = "AUCTION" if lots[0].short else "DELIVERY"
        with transaction(self._store.conn):
            levels = self._store.levels()
            for order_id in dict.fromkeys(x.order_id for x in lots):
                mine = [x for x in lots if x.order_id == order_id]
                cost = round(sum(x.cost for x in mine), 2)
                aside = 0.0
                for x in mine:
                    kept = owed(x) if x.short else 0.0
                    self._store.put_lot(replace(x, product=product, margin=kept))
                    aside += kept - x.margin
                order = as_stands(self._store, order_id)
                order = replace(order, netted=round(order.netted - cost, 2))
                order, charges = self._charge(order)
                self._store.put_order(order)
                paid = 0.0 if order.short else cost
                move = Move(cash=round(-paid - charges, 2) + 0.0, held=round(aside, 2) + 0.0)
                qty = sum(x.qty for x in mine)
                self._move(replace(order, product=product), qty, move, charges, at)
            now = self.open_lots()
            self._drop_levels(symbol, "INTRADAY", now, levels)
        return Written(now, levels)


def _traded(order: Order, fills: Iterable[Fill], value: float, *, netted: float) -> Order:
    return replace(
        order,
        filled=order.filled + sum(f.qty for f in fills),
        value=round(order.value + value, 2),
        netted=round(order.netted + netted, 2),
    )


def _joined(store: ShareStore, order: Order) -> list[Lot]:
    """An order's lots, those alike in all but their size made one: a waiting order fills in
    many small parts at one price. Bonus shares stay apart from those they came from, which a
    tax return counts otherwise (spec §30.8)."""
    out: dict[tuple[object, ...], Lot] = {}
    for x in store.lots_of(order.id):
        same = (
            *(x.order_id, x.sale_id, x.price, x.sold_price, x.product, x.day, x.sold_day),
            *(x.marked, x.call_due, x.event_id, x.tax_price),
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
