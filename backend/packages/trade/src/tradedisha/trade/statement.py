"""The bank statement: every cash move with the running figures after it. Spec §29.1.

It has the ledger's rows, and for each funded trade a PREMIUM and a SALE (an option) or a MARGIN
and a RELEASE (a future), then an ARRIVE on the day its money came in. A future carried overnight
has a DAILY for each evening's settlement (spec §28.7), each with its own ARRIVE. A trade from
before the payments has a BLOCK and a SETTLE. Shares have a BUY and a SELL, or a MARGIN and a
RELEASE when bought intraday (spec §30.1): one row for an order's fills with nothing between them.
Those bought with borrowed money have a FUNDED, a REPAID or a PAYOFF, an INTEREST each day and a
TOPUP on the evenings their margin changed (spec §30.4).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime, time
from typing import Literal

from tradedisha.core.clock import IST, ist_to_ms
from tradedisha.trade.paper_trade import PaperTrade
from tradedisha.trade.settlement import Mark
from tradedisha.trade.shares.store import BankMove

LedgerKind = Literal["OPEN", "DEPOSIT", "WITHDRAW"]
StatementKind = Literal[
    "OPEN",
    "DEPOSIT",
    "WITHDRAW",
    "PREMIUM",
    "SALE",
    "MARGIN",
    "DAILY",
    "RELEASE",
    "ARRIVE",
    "BLOCK",
    "SETTLE",
    "BUY",
    "SELL",
    "SHORTAGE",
    "AUCTION",
    "FUNDED",
    "REPAID",
    "INTEREST",
    "TOPUP",
    "PAYOFF",
    "DIVIDEND",
    "FRACTION",
    "CORRECTION",
]
SHARES = "SHARES"  # the market the statement files a share's rows under


@dataclass(frozen=True)
class LedgerEntry:
    """A `bank_ledger` row: the opening deposit, or a deposit or withdrawal made by changing
    the opening-balance parameter."""

    id: int
    ts: int  # wall clock
    kind: LedgerKind
    amount: float  # always positive
    opening_balance: float  # the parameter after this entry
    config_version: int | None


@dataclass(frozen=True)
class StatementRow:
    """One cash move and the bank's figures after it."""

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
    trade_id: str | None = None
    index: str | None = None
    direction: str | None = None
    strike: float | None = None
    trading_symbol: str | None = None
    order_id: str | None = None  # a share order's row, with the shares it is for
    qty: int | None = None


@dataclass(frozen=True)
class _Move:
    """One event of the statement, before the running figures."""

    ts: int
    kind: StatementKind
    held: float = 0.0
    cash: float = 0.0
    due: float = 0.0
    charges: float = 0.0
    trade: PaperTrade | None = None
    usable: float = 0.0  # the part of `due` that can be spent before it arrives
    share: BankMove | None = None  # the first of the fills it adds up


def _day_start(day: str) -> int:
    """The first moment, IST, of an ISO day: when its money is in."""
    return ist_to_ms(datetime.combine(date.fromisoformat(day), time(0), tzinfo=IST))


def _arrival(t: PaperTrade, day: str | None, amount: float, today: date) -> list[_Move]:
    if day is None or day > today.isoformat():
        return []
    return [_Move(_day_start(day), "ARRIVE", cash=amount, due=-amount, trade=t)]


def _trade_moves(t: PaperTrade, marks: Iterable[Mark], today: date) -> list[_Move]:
    """What a trade the bank funded has done to it so far, its evenings (`marks`) included."""
    if t.opening_cash is None:  # from before the payments
        moves = [_Move(t.entry_ts, "BLOCK", held=t.blocked, trade=t)]
        if t.exit_ts is not None:
            moves.append(_Move(t.exit_ts, "SETTLE", held=-t.blocked, cash=t.net or 0.0, trade=t))
        return moves
    option = t.is_option
    entry_charges = t.charge_terms()[0]
    marks = list(marks)
    moves = [
        _Move(
            t.entry_ts,
            "PREMIUM" if option else "MARGIN",
            held=round(t.blocked - sum(m.held for m in marks), 2),
            cash=t.opening_cash,
            charges=entry_charges,
            trade=t,
        )
    ]
    for m in marks:
        moves.append(_Move(m.ts, "DAILY", held=m.held, cash=m.cash, due=m.arriving, trade=t))
        moves += _arrival(t, m.arrives_on, m.arriving, today)
    if t.exit_ts is None:
        return moves
    arriving = t.arriving or 0.0
    moves.append(
        _Move(
            t.exit_ts,
            "SALE" if option else "RELEASE",
            held=-t.blocked,
            cash=t.closing_cash or 0.0,
            due=arriving,
            charges=t.cost - entry_charges,
            trade=t,
        )
    )
    return moves + _arrival(t, t.arrives_on, arriving, today)


def _share_moves(shares: Iterable[BankMove], today: date) -> list[_Move]:
    """What the share orders have done: a row a fill, and one an order for the money of its
    that arrived on a day."""
    moves: list[_Move] = []
    arrived: dict[tuple[str, str], _Move] = {}
    for m in shares:
        moves.append(
            _Move(
                m.ts,
                m.kind,
                held=m.held,
                cash=m.cash,
                due=m.due,
                charges=m.charges,
                usable=m.usable,
                share=m,
            )
        )
        if m.due_on is None or m.due_on > today.isoformat():
            continue
        came = arrived.get((m.due_on, m.order_id)) or _Move(
            _day_start(m.due_on), "ARRIVE", share=replace(m, qty=0)
        )
        arrived[m.due_on, m.order_id] = _joined(
            came, _Move(m.ts, "ARRIVE", cash=m.due, due=-m.due, usable=-m.usable, share=m)
        )
    return moves + list(arrived.values())


def _joined(a: _Move, b: _Move) -> _Move:
    """Two moves of one share order as one row."""
    if a.share is None or b.share is None:
        return a
    return replace(
        a,
        held=a.held + b.held,
        cash=a.cash + b.cash,
        due=a.due + b.due,
        charges=a.charges + b.charges,
        usable=a.usable + b.usable,
        share=replace(a.share, qty=a.share.qty + b.share.qty),
    )


def _one_row(moves: list[_Move]) -> list[_Move]:
    """A share order's fills with nothing between them, as one row."""
    out: list[_Move] = []
    for m in moves:
        last = out[-1] if out else None
        if (
            last is not None
            and last.share is not None
            and m.share is not None
            and (last.kind, last.share.order_id) == (m.kind, m.share.order_id)
            and m.kind != "ARRIVE"
        ):
            out[-1] = _joined(last, m)
        else:
            out.append(m)
    return out


def build_statement(
    ledger: Iterable[LedgerEntry],
    trades: Iterable[PaperTrade],
    marks: Iterable[Mark],
    today: date,
    shares: Iterable[BankMove] = (),
) -> list[StatementRow]:
    """Every cash move up to `today`, oldest first, with the running figures after each.

    Only trades the bank funded count. The opening deposit always comes first: ledger rows
    carry the wall clock and trades the market clock, which in a replay is another day.
    """
    moves = [
        _Move(e.ts, e.kind, cash=-e.amount if e.kind == "WITHDRAW" else e.amount) for e in ledger
    ]
    evenings: dict[str, list[Mark]] = {}
    for m in marks:
        evenings.setdefault(m.trade_id, []).append(m)
    # in the order they closed, which is how money arriving on one day is listed
    for t in sorted(trades, key=lambda t: t.exit_ts or t.entry_ts):
        if t.banked:
            moves += _trade_moves(t, evenings.get(t.id, []), today)
    moves += _share_moves(shares, today)
    moves.sort(key=lambda move: (move.kind != "OPEN", move.ts))  # stable: a tie keeps its order

    rows: list[StatementRow] = []
    balance = blocked = arriving = usable = 0.0
    for move in _one_row(moves):
        balance = round(balance + move.cash, 2)
        blocked = round(blocked + move.held, 2)
        arriving = round(arriving + move.due, 2)
        usable = round(usable + move.usable, 2)
        trade, share = move.trade, move.share
        rows.append(
            StatementRow(
                ts=move.ts,
                kind=move.kind,
                held=round(move.held, 2) + 0.0,  # never -0.0
                cash=round(move.cash, 2) + 0.0,
                due=round(move.due, 2) + 0.0,
                charges=round(move.charges, 2),
                balance=balance,
                blocked=blocked,
                arriving=arriving,
                available=round(balance - blocked + usable, 2),
                trade_id=trade.id if trade else None,
                index=trade.index if trade else SHARES if share else None,
                direction=trade.direction if trade else None,
                strike=trade.strike if trade else None,
                trading_symbol=trade.trading_symbol if trade else share.symbol if share else None,
                order_id=share.order_id if share else None,
                qty=share.qty if share else None,
            )
        )
    return rows
