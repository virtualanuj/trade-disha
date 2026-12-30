"""The share book's routes (spec §30.1): what an order would be, placing, changing and taking
back a paper order, what is held, bought with borrowed money (spec §30.4) or sold short (spec
§30.3), and its company events (spec §30.2). Nothing here reaches a broker."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import asdict
from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from tradedisha.core.api.deps import State
from tradedisha.core.app_state import AppState
from tradedisha.core.engine.share_sessions import Phase
from tradedisha.core.store.ticks import day_bounds_ms
from tradedisha.trade.api.common import Amount, ChargeOut, PriceIn, charges_out, refused
from tradedisha.trade.charges import OrderCharges, charge_lines
from tradedisha.trade.desk import TradeDesk
from tradedisha.trade.paper_trade import PaperError
from tradedisha.trade.shares.book import OrderQuote, ShareOrders
from tradedisha.trade.shares.charges import transaction_tax
from tradedisha.trade.shares.fills import Side
from tradedisha.trade.shares.lots import Lot, Product, Reason, Traded
from tradedisha.trade.shares.orders import Order, OrderRequest, OrderState, Quality
from tradedisha.trade.shares.performance import performance
from tradedisha.trade.shares.positions import Position
from tradedisha.trade.shares.store import (
    ShareEvent,
    ShareEventKind,
    ShareEventState,
    ShareStore,
)
from tradedisha.trade.shares.tax import Group as TaxGroup
from tradedisha.trade.shares.tax import tax_report, tax_years, year_of

router = APIRouter()

MOST_SHARES = 10_000_000  # in one order; the bank refuses long before


class FillOut(BaseModel):
    ts: int
    price: float
    qty: int


class ShareOrderOut(BaseModel):
    """One paper order for shares as it stands. `limit` None: at the market."""

    id: str
    symbol: str
    side: Side
    product: Product
    qty: int
    limit: float | None
    reason: Reason
    day: str  # ISO: it is for this day, and lapses when it ends
    placed_ts: int
    state: OrderState
    done_ts: int | None
    quality: Quality
    filled: int
    average: float | None  # what the filled part traded at
    value: float
    charged: float
    charges: list[ChargeOut]
    reserved: float  # the money kept free for the part still waiting
    target: float | None
    stop: float | None
    short: bool  # it sells shares short, or buys them back (§30.3)
    note: str | None  # why it lapsed, where that is not just the end of its day (§30.5)


class ShareLotOut(BaseModel):
    """Shares bought at one price; sold ones carry the sale and the P&L. Of a `short` one,
    `day`, `ts`, `price` and `cost` are its sale's and the `sold_` fields its purchase's."""

    id: str
    symbol: str
    product: Product
    day: str  # bought on, ISO
    settles_on: str
    ts: int
    qty: int
    price: float
    cost: float
    charges: float  # the purchase's part, the sale's, and the interest
    interest: float  # the part of `charges` that borrowing cost (§30.4)
    borrowed: float  # the broker's part of the cost
    sold_day: str | None
    sold_ts: int | None
    sold_price: float | None
    reason: Reason | None
    intraday: bool  # charged as intraday: sold the day it was bought
    days_held: int | None
    bonus: bool  # given by a bonus: on sale only from `settles_on` (§30.2)
    short: bool  # sold first (§30.3)
    gross: float | None
    net: float | None


class PositionOut(BaseModel):
    """A share held in one product. The live figures are None until it has a price; `gross`,
    `net` and `value` are at what a buyer offers now. Of a `short` one, `average` and `cost` are
    what it was sold for, and the others are at what a seller asks."""

    symbol: str
    name: str
    product: Product
    qty: int
    settled: int
    sellable: int
    average: float
    cost: float
    charges: float
    margin: float
    borrowed: float  # the broker's part of the cost (§30.4)
    interest: float  # what borrowing has cost so far; not in `charges`
    call_due: str | None  # sold on this day unless more margin is put in, ISO
    call_short: float | None  # what is missing at the price now; None: no price
    target: float | None
    stop: float | None
    lots: list[ShareLotOut]
    ltp: float | None
    ltp_ts: int | None
    close_price: float | None
    value: float | None
    gross: float | None
    net: float | None
    day_gross: float | None
    locked: int  # bonus shares not on sale yet
    paused: str | None  # why its target, stop and sales wait: an event is suspected (§30.2)
    short: bool  # sold first, to be bought back (§30.3)


class ShareEventOut(BaseModel):
    """A company event on a share held (spec §30.2): coming, waiting for the trader, or done."""

    id: int
    symbol: str
    kind: ShareEventKind
    ex_day: str  # ISO
    label: str
    note: str
    state: ShareEventState
    amount: float  # a dividend's rupees a share
    gives: int  # shares after it for every `per` before
    per: int
    qty: int  # held on the evening before
    added: int  # shares it brought
    gross: float
    tax: float  # held back from a dividend
    net: float  # what it made: the money less the tax, and what a correction did to the cost
    pays_on: str | None  # the day its money arrives, ISO


class ShareBookOut(BaseModel):
    """What is held and the day's orders. `reason`: why there is no book now."""

    holdings: list[PositionOut]
    positions: list[PositionOut]  # intraday
    funded: list[PositionOut]  # bought with borrowed money (§30.4)
    interest: float  # what all that is borrowed costs a day
    auctions: list[PositionOut]  # sold short and not bought back: the exchange will (§30.3)
    orders: list[ShareOrderOut]  # today's and those for the next day, newest first
    closed: list[ShareLotOut]  # sold today, newest first
    # what waits for the trader, what is coming and what was done lately, latest ex-date first
    events: list[ShareEventOut]
    default_qty: int | None = None
    reason: str | None = None


class ShareQuoteOut(BaseModel):
    """What an order would be now. Nothing is placed."""

    symbol: str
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
    short: bool  # it sells shares short, or buys them back (§30.3)
    held: int  # of this product; sold short, if `short`
    sellable: int
    average: float | None
    margin_pct: float | None
    no_intraday: str | None
    mtf_pct: float | None  # the trader's part with borrowed money (§30.4); None: it cannot be
    no_mtf: str | None
    borrowed: float | None  # by a purchase with borrowed money, and what that adds a day
    interest: float | None
    price: float | None
    value: float | None
    cost: float | None  # its charges, and line by line
    charges: list[ChargeOut]
    needed: float | None
    available: float
    settles_on: str
    phase: Phase  # the session it would go into, and its day, ISO (§30.5)
    day: str
    iep: float | None  # what the auction that is on would trade at now, and how many shares
    ieq: int | None
    refusal: str | None


class ShareOrderIn(BaseModel):
    symbol: str
    side: Side
    product: Traded = "DELIVERY"
    qty: int = Field(ge=1, le=MOST_SHARES)
    limit: PriceIn | None = None
    target: PriceIn | None = None
    stop: PriceIn | None = None


class ShareOrderChange(BaseModel):
    qty: int = Field(ge=1, le=MOST_SHARES)
    limit: PriceIn | None = None


class ShareLevelsIn(BaseModel):
    """None takes the level off."""

    target: PriceIn | None = None
    stop: PriceIn | None = None


class HoldingIn(BaseModel):
    """A delivery holding as the trader gives it, after an event the app cannot work out."""

    qty: int = Field(ge=0, le=MOST_SHARES)
    average: Amount = Field(ge=0)
    cash: Amount = 0.0  # what came with it; below zero: what was paid


class ShareHistoryOut(BaseModel):
    """The orders of some days with their fills, and the shares sold and the company events
    done on them, newest first."""

    orders: list[ShareOrderOut]
    fills: dict[str, list[FillOut]]  # by order
    closed: list[ShareLotOut]
    events: list[ShareEventOut]


class PerformancePointOut(BaseModel):
    """An evening on the two lines: what was made from the first evening to this one."""

    day: str  # ISO
    worth: float
    pct: float
    benchmark_pct: float | None  # the index's, over the same days; None: not known


class SharePerformanceOut(BaseModel):
    """How the shares kept from day to day have done over some evenings (spec §30.7)."""

    benchmark: str  # the index's name; empty: there is none
    first_day: str | None  # the first evening on record, ISO; nothing is known before it
    points: list[PerformancePointOut]
    worth: float  # at the last close
    cost: float
    borrowed: float
    put_in: float  # bought less sold over the days, charges included
    realised: float
    unrealised: float  # before the charges of selling
    dividends: float
    pct: float
    benchmark_pct: float | None
    largest_fall_pct: float


class TaxRowOut(BaseModel):
    """One lot sold in a tax year (spec §30.8)."""

    group: TaxGroup
    symbol: str
    qty: int
    bought: str  # the day the holding counts from, ISO
    sold: str
    days: int
    cost: float
    proceeds: float
    charges: float  # those a return takes off: all but the transaction tax
    transaction_tax: float
    interest: float  # on borrowed money; not taken off
    gain: float  # the proceeds less the cost and those charges
    bonus: bool
    short: bool


class TaxTotalOut(BaseModel):
    group: TaxGroup
    sales: int
    cost: float
    proceeds: float
    charges: float
    transaction_tax: float
    interest: float
    gain: float


class TaxDividendOut(BaseModel):
    symbol: str
    label: str
    ex_day: str
    paid: str  # the day the money arrives, else the ex-date
    qty: int
    gross: float
    tax: float  # held back
    net: float


class TaxOtherOut(BaseModel):
    """Money or a change of cost with no sale behind it."""

    symbol: str
    kind: str
    day: str
    note: str
    amount: float


class ShareTaxOut(BaseModel):
    """What a tax year's sales of shares come to (spec §30.8); no tax is worked out."""

    year: int  # the year its April is in
    first: str  # ISO
    last: str
    years: list[int]  # those there is anything for, the latest first
    rows: list[TaxRowOut]  # by group, then by the day sold
    totals: list[TaxTotalOut]  # intraday, short-term, long-term
    dividends: list[TaxDividendOut]
    dividend_gross: float
    dividend_tax: float
    others: list[TaxOtherOut]


def _lines(charged: OrderCharges) -> list[ChargeOut]:
    return charges_out(charge_lines(charged))


def order_out(o: Order) -> ShareOrderOut:
    return ShareOrderOut(
        **{k: v for k, v in vars(o).items() if k in ShareOrderOut.model_fields},
        average=o.average,
        charges=_lines(o.charges()),
    )


def lot_out(x: Lot) -> ShareLotOut:
    done = x.sold_day is not None
    held = (date.fromisoformat(x.sold_day) - date.fromisoformat(x.day)).days if x.sold_day else None
    return ShareLotOut(
        id=x.id,
        symbol=x.symbol,
        product=x.product,
        day=x.day,
        settles_on=x.settles_on,
        ts=x.ts,
        qty=x.qty,
        price=x.price,
        cost=x.cost,
        charges=round(x.charges + x.sale_charges + x.interest, 2),
        interest=x.interest,
        borrowed=x.borrowed,
        sold_day=x.sold_day,
        sold_ts=x.sold_ts,
        sold_price=x.sold_price,
        reason=x.reason,
        intraday=x.intraday,
        days_held=held,
        bonus=x.event_id is not None,
        short=x.short,
        gross=x.gross if done else None,
        net=x.net if done else None,
    )


def event_out(e: ShareEvent) -> ShareEventOut:
    fields = {k: v for k, v in vars(e).items() if k in ShareEventOut.model_fields}
    return ShareEventOut(**fields, net=e.net)


def events_done(state: AppState, first: date | None, last: date | None) -> list[ShareEventOut]:
    """The company events done from `first` to `last`, by ex-date; in any app."""
    days = [d.isoformat() if d else None for d in (first, last)]
    return [event_out(e) for e in ShareStore(state.conn).events_done(*days)]


def _position_out(p: Position) -> PositionOut:
    fields = {k: v for k, v in vars(p).items() if k in PositionOut.model_fields and k != "lots"}
    return PositionOut(**fields, lots=[lot_out(x) for x in p.lots])


def _quote_out(q: OrderQuote) -> ShareQuoteOut:
    fields = {k: v for k, v in vars(q).items() if k in ShareQuoteOut.model_fields}
    return ShareQuoteOut(
        **{**fields, "charges": _lines(q.charges) if q.charges else []},
        cost=q.charges.total if q.charges else None,
    )


def _newest_first(lots: Iterable[Lot]) -> list[ShareLotOut]:
    return [lot_out(x) for x in sorted(lots, key=lambda x: x.sold_ts or 0, reverse=True)]


def closed_lots(state: AppState, start: int | None, end: int | None) -> list[ShareLotOut]:
    """The shares sold from `start` until `end` (epoch ms), newest first; in any app."""
    return _newest_first(ShareStore(state.conn).closed_lots(start, end))


def share_book_out(state: AppState) -> ShareBookOut:
    book = TradeDesk.of(state.session).shares()
    if book is None:
        return ShareBookOut(
            holdings=[],
            positions=[],
            funded=[],
            interest=0.0,
            auctions=[],
            orders=[],
            closed=[],
            events=[],
            reason="shares are not loaded",
        )
    today = book.today()
    start, end = day_bounds_ms(date.fromisoformat(today))
    return ShareBookOut(
        holdings=[_position_out(p) for p in book.positions("DELIVERY")],
        positions=[_position_out(p) for p in book.positions("INTRADAY")],
        funded=[_position_out(p) for p in book.positions("MTF")],
        interest=book.interest_a_day(),
        auctions=[_position_out(p) for p in book.positions("AUCTION")],
        orders=[order_out(o) for o in book.shown_orders()],
        closed=closed_lots(state, start, end),
        events=[event_out(e) for e in book.events()],
        default_qty=book.default_qty(),
    )


def _book(state: AppState) -> ShareOrders:
    book = TradeDesk.of(state.session).shares()
    if book is None:
        raise HTTPException(status_code=409, detail="shares are not loaded")
    return book


@router.get("/share-book", response_model=ShareBookOut)
async def share_book(state: State) -> ShareBookOut:
    return share_book_out(state)


@router.get("/share-book/ticket", response_model=ShareQuoteOut)
async def share_ticket(
    state: State,
    symbol: str,
    side: Side,
    qty: Annotated[int, Query(ge=0, le=MOST_SHARES)],
    product: Traded = "DELIVERY",
    limit: float | None = None,
    target: float | None = None,
    stop: float | None = None,
) -> ShareQuoteOut:
    """What the order would be now: its price, charges, the money it needs, and why it would
    be refused, in the ticket rather than as an error (an unknown share is a 404)."""
    try:
        return _quote_out(
            _book(state).quote(OrderRequest(symbol, side, product, qty, limit, target, stop))
        )
    except PaperError as exc:
        raise refused(exc) from exc


@router.post("/share-book", response_model=ShareOrderOut, status_code=201)
async def submit(body: ShareOrderIn, state: State) -> ShareOrderOut:
    """Place a paper order; 409 with the reason when it is refused."""
    try:
        return order_out(_book(state).submit(OrderRequest(**body.model_dump())))
    except PaperError as exc:
        raise refused(exc) from exc


@router.patch("/share-book/{order_id}", response_model=ShareOrderOut)
async def change(order_id: str, body: ShareOrderChange, state: State) -> ShareOrderOut:
    """Change a waiting order's quantity and limit; no limit makes it a market order."""
    try:
        return order_out(_book(state).change(order_id, qty=body.qty, limit=body.limit))
    except PaperError as exc:
        raise refused(exc) from exc


@router.delete("/share-book/{order_id}", response_model=ShareOrderOut)
async def withdraw(order_id: str, state: State) -> ShareOrderOut:
    """Take a waiting order back; what has filled stays."""
    try:
        return order_out(_book(state).withdraw(order_id))
    except PaperError as exc:
        raise refused(exc) from exc


@router.put("/share-book/levels/{product}/{symbol}", response_model=ShareLevelsIn)
async def set_levels(
    product: Traded, symbol: str, body: ShareLevelsIn, state: State
) -> ShareLevelsIn:
    """The target and the stop on what is held, rounded to the share's price step."""
    try:
        levels = _book(state).set_levels(symbol, product, target=body.target, stop=body.stop)
    except PaperError as exc:
        raise refused(exc) from exc
    return ShareLevelsIn(**asdict(levels))


@router.put("/share-book/holdings/{symbol}", response_model=ShareBookOut)
async def correct(symbol: str, body: HoldingIn, state: State) -> ShareBookOut:
    """Set what is held of a share for delivery by hand (spec §30.2)."""
    try:
        _book(state).correct(symbol, qty=body.qty, average=body.average, cash=body.cash)
    except PaperError as exc:
        raise refused(exc) from exc
    return share_book_out(state)


@router.post("/share-book/payoff/{symbol}", response_model=ShareBookOut)
async def pay_off(symbol: str, state: State) -> ShareBookOut:
    """Repay the loan on a share from the paper bank; it is then held in full (spec §30.4)."""
    try:
        _book(state).pay_off(symbol)
    except PaperError as exc:
        raise refused(exc) from exc
    return share_book_out(state)


@router.delete("/share-book/events/{event_id}", response_model=ShareBookOut)
async def dismiss(event_id: int, state: State) -> ShareBookOut:
    """The trader has seen to an event that waited for them, or it is nothing."""
    try:
        _book(state).dismiss(event_id)
    except PaperError as exc:
        raise refused(exc) from exc
    return share_book_out(state)


@router.get("/share-book/history", response_model=ShareHistoryOut)
async def history(
    state: State,
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
) -> ShareHistoryOut:
    """The orders placed, and the shares sold, on the IST days from `from` to `to`."""
    store = ShareStore(state.conn)
    orders = store.orders(start.isoformat() if start else None, end.isoformat() if end else None)
    fills = store.fills_of([o.id for o in orders])
    return ShareHistoryOut(
        orders=[order_out(o) for o in orders],
        fills={
            i: [FillOut(ts=ts, price=f.price, qty=f.qty) for ts, f in got]
            for i, got in fills.items()
        },
        closed=closed_lots(
            state,
            day_bounds_ms(start)[0] if start else None,
            day_bounds_ms(end)[1] if end else None,
        ),
        events=events_done(state, start, end),
    )


@router.get("/share-book/performance", response_model=SharePerformanceOut)
async def share_performance(
    state: State,
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
) -> SharePerformanceOut:
    """The return of the shares kept over the evenings from `from` to `to`, beside the
    index's, measured from the evening before the first (spec §30.7)."""
    store = ShareStore(state.conn)
    days = store.portfolio_days(
        start.isoformat() if start else None, end.isoformat() if end else None
    )
    before = store.portfolio_day_before(days[0].day) if days else None
    book = TradeDesk.of(state.session).shares()
    done = performance(days, before)
    return SharePerformanceOut(
        benchmark=book.benchmark_name if book is not None else "",
        first_day=store.first_portfolio_day(),
        points=[PerformancePointOut(**asdict(x)) for x in done.points],
        **{k: v for k, v in asdict(done).items() if k != "points"},
    )


def _transaction_tax(store: ShareStore) -> Callable[[Lot], float]:
    """What of a lot's charges, both ways, was the transaction tax: at the rates its two
    orders were charged at. An order there is no more, or the exchange's auction, has none."""
    orders: dict[str, Order | None] = {}

    def of(order_id: str | None, value: float, *, intraday: bool) -> float:
        if not order_id:
            return 0.0
        if order_id not in orders:
            orders[order_id] = store.order(order_id)
        o = orders[order_id]
        if o is None or o.reason == "auction":
            return 0.0
        return transaction_tax(o.rates, sale=o.side == "SELL", value=value, intraday=intraday)

    def both(x: Lot) -> float:
        given = x.event_id is not None  # by a bonus: the purchase's tax is on the shares bought
        opened = 0.0 if given else of(x.order_id, x.tax_cost, intraday=x.intraday)
        return round(opened + of(x.sale_id, x.proceeds, intraday=x.intraday), 2)

    return both


@router.get("/share-book/tax", response_model=ShareTaxOut)
async def share_tax(
    state: State, year: Annotated[int | None, Query(ge=2000, le=2100)] = None
) -> ShareTaxOut:
    """The tax year that begins in April of `year` (this one, without): each lot sold in it as
    intraday, short-term or long-term, the dividends paid in it, and the totals (spec §30.8).
    The figures are as the book stands: a company event that comes late can change a year
    gone by."""
    store = ShareStore(state.conn)
    lots, events = store.closed_lots(), store.events(("applied",))
    today = state.clock.today().isoformat()
    first = date(year if year is not None else year_of(today), 4, 1).isoformat()
    report = tax_report(lots, events, first, _transaction_tax(store))
    return ShareTaxOut(
        years=tax_years(lots, events, today),
        **{k: v for k, v in asdict(report).items()},
    )
