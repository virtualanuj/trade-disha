"""Paper trades, their summary and the paper bank. The only changes to what is
stored that the page can make, besides the config and pruning ticks.

A trade is opened from an active signal, or by hand from a ticket; the target and
stop of any open trade can be changed."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from tradedisha.core.api.deps import State
from tradedisha.core.api.signals import SignalOut, signal_out
from tradedisha.core.app_state import AppState
from tradedisha.core.clock import ms_to_ist
from tradedisha.core.engine.signal_common import SignalStore
from tradedisha.core.store.ticks import day_bounds_ms
from tradedisha.trade.api.common import ChargeOut, PriceIn, charges_out, refused
from tradedisha.trade.api.share_book import (
    ShareEventOut,
    ShareLotOut,
    closed_lots,
    events_done,
)
from tradedisha.trade.desk import TradeDesk
from tradedisha.trade.paper_trade import LevelChange, PaperError, PaperTrade, Product
from tradedisha.trade.statement import SHARES, StatementKind
from tradedisha.trade.trade_stats import TradeStats, trade_stats
from tradedisha.trade.trade_store import PaperTradeStore
from tradedisha.trade.trades import PaperTradeManager

router = APIRouter()

ExpiryWhen = Literal["expiry_day", "day_before"]


class PaperTradeOut(BaseModel):
    """A paper trade, open or closed: prices are the traded option's premium or future's, in
    rupees. An open one also carries its live P&L at the price it would close at."""

    id: str
    signal_id: str
    index: str
    instrument_key: str
    trading_symbol: str
    direction: str
    strike: float
    expiry: str
    lots: int
    qty: int
    signal_entry: float
    entry_price: float
    entry_ts: int
    slippage: float
    target_price: float
    stop_price: float
    # the stop it opened with: the risk taken at the entry, which its result in R is measured
    # against (spec §28.3), is from the fill to here whatever the stop is changed to
    first_stop: float
    # the round trip's charges (spec §29.2): what it paid, or would if it closed now
    cost: float
    charges: list[ChargeOut]  # line by line
    # what opening it cost, and its closing order's charges as a flat part and a % of the
    # value, for the net at any price
    entry_charges: float
    exit_fixed: float
    exit_pct: float
    # the exchange's price step, which new levels are rounded to; None: market not loaded
    tick: float | None
    status: str
    exit_price: float | None
    exit_ts: int | None
    exit_reason: str | None
    exit_fill_quality: str | None
    exit_price_age_ms: int | None
    gross: float | None
    net: float | None
    warning: str | None
    blocked: float  # margin held in the paper bank while open; 0 for an option (§29.3)
    banked: bool
    # what its close brings into the bank later and the ISO day it arrives; None until it
    # closes, and for a trade from before the payments
    arriving: float | None = None
    arrives_on: str | None = None
    # INTRADAY, or CARRY: held overnight (spec §28.7); the ISO day an open one ends at the
    # latest; and when a margin call closes it unless money is added (epoch ms)
    product: Product = "INTRADAY"
    last_day: str | None = None
    call_due: int | None = None
    # opened on its contract's expiry day, or the market's last trading day before it (spec §28.3)
    expiry_when: ExpiryWhen | None = None
    levels_edited: bool  # target or stop changed after it opened
    manual: bool = False  # opened by hand, with no signal
    # the hint: Book profit, Cut loss or Hold and why; a closed trade's is the one it
    # closed under
    hint: str | None = None
    hint_reason: str | None = None
    hint_ts: int | None = None
    # the first Book profit or Cut loss, and the net P&L had the trade closed at its price
    first_exit_hint: str | None = None
    first_exit_hint_ts: int | None = None
    first_exit_hint_price: float | None = None
    first_exit_hint_net: float | None = None
    # live view of an open trade
    ltp: float | None = None
    ltp_ts: int | None = None
    close_price: float | None = None  # what closing it now gives: the bid, a short's ask
    live_gross: float | None = None
    live_net: float | None = None


class TradeStatsOut(BaseModel):
    """The trades summary for one scope over closed trades, net of cost: "overall" is index
    options only; bullion, each metal and "manual" have their own rows."""

    scope: str
    trades: int
    hits: int
    hit_rate: float | None
    avg_win: float | None
    avg_loss: float | None
    net_total: float
    gross_total: float
    avg_duration_s: float | None
    by_reason: dict[str, int]
    non_live_fills: int


class TradeSummaryOut(BaseModel):
    """The closed trades' figures, one row a scope, and how many trades are open."""

    stats: list[TradeStatsOut]
    open_trades: int


class LedgerEntryOut(BaseModel):
    """The opening deposit, or a deposit or withdrawal made by changing the opening-balance
    parameter (in `config_version`). `amount` is always positive; `ts` is wall clock."""

    id: int
    ts: int
    kind: str  # OPEN, DEPOSIT, WITHDRAW
    amount: float
    opening_balance: float
    config_version: int | None


class ArrivalOut(BaseModel):
    """Money trades bring in on a later day."""

    day: str  # ISO
    amount: float


class MarginCallOut(BaseModel):
    """The bank does not cover the futures held overnight (spec §28.7)."""

    short: float  # what to add, or free, to clear it
    due: int  # epoch ms: from then on futures are closed until it is covered


class BankOut(BaseModel):
    """The paper bank (spec §29.1, §29.3, §30.1): the cash in it, the margin open trades hold,
    what is on its way, and what is free."""

    opening_balance: float
    opened_ts: int
    deposited: float
    withdrawn: float
    realised: float
    balance: float
    blocked: float
    available: float
    available_options: float  # with what options were sold for, which buys options at once
    on_orders: float  # kept for the share orders still waiting
    shares_at_cost: float  # what the shares held were bought for, already out of `balance`
    borrowed: float  # the broker's part of the shares bought with borrowed money (§30.4)
    arriving: float
    arrivals: list[ArrivalOut]  # `arriving` by day, soonest first
    open_trades: int
    ledger: list[LedgerEntryOut]
    call: MarginCallOut | None = None


class StatementRowOut(BaseModel):
    """One cash move and the bank's figures after it; the trade fields are None for a
    deposit or withdrawal."""

    ts: int
    kind: StatementKind
    held: float  # change in what is blocked
    cash: float  # change in the balance
    due: float  # change in what is arriving
    charges: float  # what the trade's order was charged, already in `cash` or `due`
    balance: float
    blocked: float
    arriving: float
    available: float
    trade_id: str | None
    index: str | None
    direction: str | None
    strike: float | None
    trading_symbol: str | None
    order_id: str | None = None  # a share order's row (spec §30.1), and its shares
    qty: int | None = None
    # a cash move, or a trade of one of this app's markets; False: another app's market's
    # trade, a plain ledger row without its detail (one account per database)
    own: bool = True


class BankStatementOut(BaseModel):
    """Every cash move in the paper bank, oldest first, with the figures after it (§29.1)."""

    rows: list[StatementRowOut]


class DayCashOut(BaseModel):
    """What one day did to the bank's cash (§28.8)."""

    start: float
    paid_in: float
    paid_out: float  # negative, or 0
    end: float  # so far, on the day itself
    arriving: float  # what the day's own moves bring in on a later day


class TradeDayOut(BaseModel):
    """One day's trades and cash, for every market (§28.8)."""

    day: date
    today: bool  # the market clock's day: its open trades carry their live P&L
    trades: list[PaperTradeOut]  # held at any time that day, newest first
    shares: list[ShareLotOut]  # sold that day, newest first (§30.1)
    share_events: list[ShareEventOut]  # done that day, by ex-date (§30.2)
    cash: DayCashOut


def bank_out(state: AppState) -> BankOut:
    return BankOut.model_validate(asdict(TradeDesk.of(state.session).bank.summary()))


class LevelChangeOut(BaseModel):
    ts: int
    target: float
    stop: float
    ltp: float  # the price when they were set
    source: str  # entry, edit


class HintChangeOut(BaseModel):
    ts: int
    hint: str  # BOOK_PROFIT, CUT_LOSS, HOLD
    reason: str
    price: float  # the traded instrument's price then


class MarkOut(BaseModel):
    """One evening's settlement of a future held overnight (spec §28.7)."""

    day: str  # the trading day, ISO
    ts: int
    price: float  # the day's closing price
    cash: float  # a loss, paid that evening
    arriving: float  # a gain, and the ISO day it came in
    arrives_on: str | None


class PaperTradeDetailOut(BaseModel):
    """One trade, the signal it was taken from (none when opened by hand), every set of
    levels it has had, every hint and every evening settlement, for the Trade page."""

    trade: PaperTradeOut
    signal: SignalOut | None
    levels: list[LevelChangeOut]
    hints: list[HintChangeOut] = []
    marks: list[MarkOut] = []


class OpenRequest(BaseModel):
    signal_id: str
    product: Product = "INTRADAY"
    lots: int | None = None  # None: the contract's default; else 1 to 100


ManualDirection = Literal["BUY_CE", "BUY_PE", "BUY_FUT", "SELL_FUT"]


class TicketOut(BaseModel):
    """What a trade opened by hand would be, now. Nothing is opened."""

    index: str
    direction: str
    instrument_key: str
    trading_symbol: str
    strike: float
    expiry: str
    lots: int
    qty: int
    tick: float  # the exchange's price step: the levels are rounded to it
    ltp: float | None
    ltp_ts: int | None
    fill: float | None  # what it would open at: the ask, or a seller's bid
    target: float | None  # the signal rule's, at that price
    stop: float | None
    cost: float | None  # the round trip's charges, closing at the same price
    charges: list[ChargeOut]  # line by line
    entry_charges: float | None  # these three: as on `PaperTradeOut`
    exit_fixed: float | None
    exit_pct: float | None
    needed: float | None  # what must be free in the paper bank to open it
    available: float | None  # the bank's money free for this kind of contract
    refusal: str | None  # why an open would be refused now
    carry_until: str | None  # the last day it may be carried to, ISO
    carry_refusal: str | None  # why it cannot be held overnight
    intraday_refusal: str | None  # why it cannot be an intraday trade


class ManualOpenRequest(BaseModel):
    """Open by hand: an index option (strike required) or a metal's future (no strike).
    A level left out is the signal rule's at the fill."""

    index: str
    direction: ManualDirection
    strike: float | None = None
    quoted: PriceIn | None = None  # the price the ticket showed
    target: PriceIn | None = None
    stop: PriceIn | None = None
    contract: str | None = None  # a metal's mini, GOLDM or SILVERM; None: the full one
    lots: int | None = None  # None: the contract's default; else 1 to 100
    product: Product = "INTRADAY"


class LevelsRequest(BaseModel):
    target: PriceIn
    stop: PriceIn


class ProductRequest(BaseModel):
    product: Product


def trade_out(state: AppState, t: PaperTrade) -> PaperTradeOut:
    """A trade, with an open one's live P&L if it closed now, once its contract has a price."""
    entry_charges, exit_fixed, exit_pct = t.charge_terms()
    out = PaperTradeOut(
        **asdict(t),
        first_stop=_first_stop(state, t),
        manual=t.is_manual,
        charges=charges_out(t.charge_lines()),
        entry_charges=entry_charges,
        exit_fixed=exit_fixed,
        exit_pct=exit_pct,
        tick=next((m.rules.tick for m in _managers(state) if m.rules.owns(t.index)), None),
        expiry_when=_expiry_when(state, t),
    )
    if t.first_exit_hint_price is not None:
        out.first_exit_hint_net = t.pnl_at(t.first_exit_hint_price)[1]
    if t.is_open:
        mgr = next((m for m in _managers(state) if t.id in m.open_trades), None)
        out.last_day = mgr.last_day(t).isoformat() if mgr is not None else None
        price = state.session.price(t.instrument_key)
        if price is not None:
            out.ltp, out.ltp_ts = price.ltp, price.ts
            out.close_price = price.to_close(t.side)
            out.live_gross, out.live_net = t.pnl_at(out.close_price)
            out.cost = t.cost_at(out.close_price)
            out.charges = charges_out(t.charge_lines(out.close_price))
    return out


def _first_stop(state: AppState, t: PaperTrade) -> float:
    """The stop the trade opened with: its stop, until the levels are changed, and then the
    first set kept for it."""
    if not t.levels_edited:
        return t.stop_price
    mgrs = _managers(state)
    kept = mgrs[0].store.first_stop(t.id) if mgrs else None
    return t.stop_price if kept is None else kept


def _expiry_when(state: AppState, t: PaperTrade) -> ExpiryWhen | None:
    """Whether the trade was opened on its contract's expiry day, or on the market's last
    trading day before it."""
    parts = (p.trading() for p in state.session.parts)
    clock = next((m.clock for m in parts if m is not None and m.owns(t.index)), None)
    entered, expiry = ms_to_ist(t.entry_ts).date(), date.fromisoformat(t.expiry)
    if entered == expiry:
        return "expiry_day"
    if clock is not None and entered == clock.trading_day_before(expiry):
        return "day_before"
    return None


def _managers(state: AppState) -> list[PaperTradeManager[Any]]:
    """Each loaded market's manager, in the app's order."""
    return TradeDesk.of(state.session).managers()


def open_trades(state: AppState) -> list[PaperTradeOut]:
    return [trade_out(state, t) for m in _managers(state) for t in m.open_trades.values()]


def today_trades(state: AppState) -> list[PaperTradeOut]:
    """Everything still open plus everything entered today, newest first."""
    mgrs = _managers(state)
    if not mgrs:
        return []
    start, end = day_bounds_ms(state.clock.today())
    seen = {t.id: t for t in mgrs[0].store.read(start_ms=start, end_ms=end)}
    for m in mgrs:
        seen.update(m.open_trades)
    ordered = sorted(seen.values(), key=lambda t: t.entry_ts, reverse=True)
    return [trade_out(state, t) for t in ordered]


def _manager(state: AppState, index: str | None) -> PaperTradeManager[Any]:
    """The manager of the market that trades `index`. An unknown signal or trade (no
    index) goes to the app's first market, whose manager refuses it."""
    traders = [t for p in state.session.parts if (t := p.trading()) is not None]
    primary = state.session.primary()
    trading = next((t for t in traders if index is not None and t.owns(index)), None)
    trading = trading or (primary.trading() if primary is not None else None)
    if trading is None:
        raise HTTPException(status_code=409, detail="no market is loaded")
    if not isinstance(trading.book, PaperTradeManager):
        raise HTTPException(status_code=409, detail=trading.not_loaded)
    return trading.book


def _range(start: date | None, end: date | None) -> tuple[int | None, int | None]:
    lo = day_bounds_ms(start)[0] if start else None
    hi = day_bounds_ms(end)[1] if end else None
    return lo, hi


def _read(
    state: AppState, start: date | None, end: date | None, index: str | None, status: str | None
) -> list[PaperTrade]:
    lo, hi = _range(start, end)
    store = PaperTradeStore(state.conn)
    return store.read(start_ms=lo, end_ms=hi, index=index.upper() if index else None, status=status)


@router.post("/paper-trades", response_model=PaperTradeOut, status_code=201)
async def open_trade(body: OpenRequest, state: State) -> PaperTradeOut:
    """Open a trade from an active signal at the current price, at the lots sent or the
    contract's default; the signal's market picks the manager. 404 for an unknown signal,
    409 for any refusal."""
    try:
        known = SignalStore(state.conn).get(body.signal_id)
        index = known.index if known else None
        return trade_out(
            state, _manager(state, index).open(body.signal_id, lots=body.lots, product=body.product)
        )
    except PaperError as exc:
        raise refused(exc) from exc


@router.get("/paper-trades/ticket", response_model=TicketOut)
async def ticket(
    state: State,
    index: str,
    direction: ManualDirection,
    strike: float | None = None,
    contract: str | None = None,
    lots: int | None = None,
) -> TicketOut:
    """What a trade opened by hand would be now: price, levels, cost and why an open
    would be refused, in the ticket rather than as an error (an unknown contract is a 404).
    Nothing is opened or held."""
    try:
        quote = _manager(state, index.upper()).quote_manual(
            index.upper(),
            direction,
            strike,
            contract=contract.upper() if contract else None,
            lots=lots,
        )
    except PaperError as exc:
        raise refused(exc) from exc
    return TicketOut(**{**asdict(quote), "charges": charges_out(quote.charges)})


@router.post("/paper-trades/manual", response_model=PaperTradeOut, status_code=201)
async def open_manual(body: ManualOpenRequest, state: State) -> PaperTradeOut:
    """Open a trade by hand, with no signal, at the current price; 409 when refused."""
    index = body.index.upper()
    try:
        trade = _manager(state, index).open_manual(
            index,
            body.direction,
            body.strike,
            quoted=body.quoted,
            target=body.target,
            stop=body.stop,
            contract=body.contract.upper() if body.contract else None,
            lots=body.lots,
            product=body.product,
        )
    except PaperError as exc:
        raise refused(exc) from exc
    return trade_out(state, trade)


@router.patch("/paper-trades/{trade_id}/levels", response_model=PaperTradeOut)
async def set_levels(trade_id: str, body: LevelsRequest, state: State) -> PaperTradeOut:
    """Change an open trade's target and stop, rounded to the exchange's tick
    and checked against the current price; refused while the feed is not live."""
    try:
        known = PaperTradeStore(state.conn).get(trade_id)
        if known is None:
            raise PaperError("unknown paper trade", not_found=True)
        mgr = _manager(state, known.index)
        return trade_out(state, mgr.set_levels(trade_id, target=body.target, stop=body.stop))
    except PaperError as exc:
        raise refused(exc) from exc


@router.patch("/paper-trades/{trade_id}/product", response_model=PaperTradeOut)
async def set_product(trade_id: str, body: ProductRequest, state: State) -> PaperTradeOut:
    """Switch an open trade between intraday and carried overnight (spec §28.7)."""
    try:
        known = PaperTradeStore(state.conn).get(trade_id)
        if known is None:
            raise PaperError("unknown paper trade", not_found=True)
        return trade_out(state, _manager(state, known.index).set_product(trade_id, body.product))
    except PaperError as exc:
        raise refused(exc) from exc


@router.post("/paper-trades/{trade_id}/close", response_model=PaperTradeOut)
async def close_trade(trade_id: str, state: State) -> PaperTradeOut:
    """Close an open trade by hand at the current price; refused while the feed is not
    live (spec §4)."""
    try:
        known = PaperTradeStore(state.conn).get(trade_id)
        index = known.index if known else None
        return trade_out(state, _manager(state, index).close_manual(trade_id))
    except PaperError as exc:
        raise refused(exc) from exc


@router.get("/paper-trades", response_model=list[PaperTradeOut])
async def list_trades(
    state: State,
    index: str | None = None,
    status: str | None = None,
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
) -> list[PaperTradeOut]:
    """Trades from the store, index and bullion, newest first; `from` and `to` are IST
    days of entry, inclusive."""
    return [trade_out(state, t) for t in _read(state, start, end, index, status)]


@router.get("/paper-trades/day", response_model=TradeDayOut)
async def trade_day(state: State, day: date | None = None) -> TradeDayOut:
    """The trades held on an IST day (today when left out), whichever day they were opened,
    and what the day did to the bank's cash."""
    today = state.clock.today()
    day = day or today
    start, end = day_bounds_ms(day)
    held = PaperTradeStore(state.conn).held_between(start, end)
    live = {t.id: t for m in _managers(state) for t in m.open_trades.values()}
    cash = TradeDesk.of(state.session).bank.day_cash(start, end)
    return TradeDayOut(
        day=day,
        today=day == today,
        trades=[trade_out(state, live.get(t.id, t)) for t in held],
        shares=closed_lots(state, start, end),
        share_events=events_done(state, day, day),
        cash=DayCashOut(**asdict(cash)),
    )


@router.get("/paper-trades/summary", response_model=TradeSummaryOut)
async def trade_summary(
    state: State,
    index: str | None = None,
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
) -> TradeSummaryOut:
    """The trades summary over trades entered in the range; open ones are only counted."""
    trades = _read(state, start, end, index, None)
    return TradeSummaryOut(
        stats=[TradeStatsOut(**asdict(s)) for s in trade_stats(trades)],
        open_trades=sum(1 for t in trades if t.is_open),
    )


@router.get("/paper-trades/{trade_id}", response_model=PaperTradeDetailOut)
async def get_trade(trade_id: str, state: State) -> PaperTradeDetailOut:
    """An open trade comes from its manager (live P&L), a closed one from the store."""
    t = find_trade(state, trade_id)
    store = PaperTradeStore(state.conn)
    if t is None:
        raise HTTPException(status_code=404, detail="unknown trade")
    # one signals table serves index and bullion, and is there before the feed starts
    s = None if t.is_manual else SignalStore(state.conn).get(t.signal_id)
    return PaperTradeDetailOut(
        trade=trade_out(state, t),
        signal=signal_out(state, s) if s is not None else None,
        levels=[_level_out(c) for c in store.levels(t.id)],
        hints=[
            HintChangeOut(ts=c.ts, hint=c.hint, reason=c.reason, price=c.price)
            for c in store.hints(t.id)
        ],
        marks=[MarkOut.model_validate(asdict(m)) for m in store.marks(t.id)],
    )


def find_trade(state: AppState, trade_id: str) -> PaperTrade | None:
    """An open trade from its manager (it carries the live state), else from the store."""
    live = next(
        (m.open_trades[trade_id] for m in _managers(state) if trade_id in m.open_trades), None
    )
    return live or PaperTradeStore(state.conn).get(trade_id)


def _level_out(c: LevelChange) -> LevelChangeOut:
    return LevelChangeOut(ts=c.ts, target=c.target, stop=c.stop, ltp=c.ltp, source=c.source)


@router.get("/bank", response_model=BankOut)
async def bank(state: State) -> BankOut:
    return bank_out(state)


@router.get("/bank/statement", response_model=BankStatementOut)
async def bank_statement(
    state: State,
    index: str | None = None,
    kind: Annotated[list[StatementKind] | None, Query()] = None,
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
) -> BankStatementOut:
    """The bank statement, oldest first. The running figures are worked out over all
    history before the filters apply; a market filter keeps trade rows only."""
    lo, hi = _range(start, end)
    rows = TradeDesk.of(state.session).bank.statement(
        start_ms=lo, end_ms=hi, kinds=kind, index=index.upper() if index else None
    )
    traders = [t for p in state.session.parts if (t := p.trading()) is not None]
    shares = TradeDesk.of(state.session).shares() is not None
    return BankStatementOut(
        rows=[
            StatementRowOut.model_validate(
                {
                    **asdict(r),
                    "own": r.index is None
                    or (shares if r.index == SHARES else any(t.owns(r.index) for t in traders)),
                }
            )
            for r in rows
        ]
    )


__all__ = [
    "TradeStats",
    "bank_out",
    "find_trade",
    "open_trades",
    "router",
    "today_trades",
    "trade_out",
]
