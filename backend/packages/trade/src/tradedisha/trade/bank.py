"""The paper bank: the money behind paper trades (Milestone E17). Spec §8.5.

One account funds every market's paper trades (index options and bullion futures). Its money
moves as at a broker (spec §8.9): an option is paid for when it is bought, a future holds its
margin, losses and charges leave at once, and a gain arrives the next working day. Nothing is
ever deleted, and no running balance is stored; it is worked out each time:

    balance   = opening balance + what every trade has paid in or out so far (the cash)
    blocked   = the margin the open futures hold
    available = balance - blocked
    arriving  = what closed trades bring in on a later day; what options were sold for
                already buys other options

A trade from before the payments (no `opening_cash`) blocks its money while open and settles
its net P&L when it closes.

The opening balance is a parameter. The first read records it as the opening deposit;
raising it later is a cash deposit of the difference, lowering it a withdrawal. Each move
is a row in `bank_ledger`, and P&L history keeps counting throughout. A withdrawal is not
capped by the free money, and a futures loss can be larger than the margin it blocked, so
available (or the balance) can go negative; no new trade opens until it is positive again.

The statement (E26) lists every cash move with the running figures after it: the ledger's
rows, and for each funded trade a PREMIUM and a SALE (an option) or a MARGIN and a RELEASE (a
future), then an ARRIVE on the day its money came in. A trade from before the payments has a
BLOCK and a SETTLE.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Literal

from tradedisha.core.clock import IST, epoch_ms_now, ist_to_ms
from tradedisha.core.engine.signal_common import OPTION_DIRECTIONS
from tradedisha.trade.parameters import Bank
from tradedisha.trade.trades import PaperError, PaperTrade, PaperTradeStore

LedgerKind = Literal["OPEN", "DEPOSIT", "WITHDRAW"]
StatementKind = Literal[
    "OPEN",
    "DEPOSIT",
    "WITHDRAW",
    "PREMIUM",
    "SALE",
    "MARGIN",
    "RELEASE",
    "ARRIVE",
    "BLOCK",
    "SETTLE",
]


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
class Arrival:
    """Money closed trades bring in on a later day."""

    day: str  # ISO
    amount: float


@dataclass(frozen=True)
class BankSummary:
    """The bank's figures now, worked out from the ledger and the trades; rupees, to the
    paisa."""

    opening_balance: float  # the parameter in force: cash put in, net of withdrawals
    opened_ts: int  # when the opening deposit was recorded
    deposited: float  # cash deposited after the opening
    withdrawn: float
    realised: float  # net of every closed trade the bank funded
    balance: float  # the cash in the account now
    blocked: float  # margin held by open trades
    available: float
    available_options: float  # with what options were sold for, which buys options at once
    arriving: float
    arrivals: tuple[Arrival, ...]  # `arriving` by day, soonest first
    open_trades: int
    ledger: tuple[LedgerEntry, ...]

    def free_for(self, *, option: bool) -> float:
        """What a new trade can draw on."""
        return self.available_options if option else self.available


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


def _day_start(day: str) -> int:
    """The first moment, IST, of an ISO day: when its money is in."""
    return ist_to_ms(datetime.combine(date.fromisoformat(day), time(0), tzinfo=IST))


def _trade_moves(t: PaperTrade, today: date) -> list[_Move]:
    """What a trade the bank funded has done to it so far."""
    if t.opening_cash is None:  # from before the payments
        moves = [_Move(t.entry_ts, "BLOCK", held=t.blocked, trade=t)]
        if t.exit_ts is not None:
            moves.append(_Move(t.exit_ts, "SETTLE", held=-t.blocked, cash=t.net or 0.0, trade=t))
        return moves
    option = t.is_option
    entry_charges = t.charge_terms()[0]
    moves = [
        _Move(
            t.entry_ts,
            "PREMIUM" if option else "MARGIN",
            held=t.blocked,
            cash=t.opening_cash,
            charges=entry_charges,
            trade=t,
        )
    ]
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
    if t.arrives_on is not None and t.arrives_on <= today.isoformat():
        moves.append(
            _Move(_day_start(t.arrives_on), "ARRIVE", cash=arriving, due=-arriving, trade=t)
        )
    return moves


def build_statement(
    ledger: Iterable[LedgerEntry], trades: Iterable[PaperTrade], today: date
) -> list[StatementRow]:
    """Every cash move up to `today`, oldest first, with the running figures after each.

    Only trades the bank funded count. The opening deposit always comes first: ledger rows
    carry the wall clock and trades the market clock, which in a replay is another day.
    """
    moves = [
        _Move(e.ts, e.kind, cash=-e.amount if e.kind == "WITHDRAW" else e.amount) for e in ledger
    ]
    # in the order they closed, which is how money arriving on one day is listed
    for t in sorted(trades, key=lambda t: t.exit_ts or t.entry_ts):
        if t.banked:
            moves += _trade_moves(t, today)
    moves.sort(key=lambda m: (m.kind != "OPEN", m.ts))  # stable: a tie keeps its order

    rows: list[StatementRow] = []
    balance = blocked = arriving = 0.0
    for m in moves:
        balance = round(balance + m.cash, 2)
        blocked = round(blocked + m.held, 2)
        arriving = round(arriving + m.due, 2)
        trade = m.trade
        rows.append(
            StatementRow(
                ts=m.ts,
                kind=m.kind,
                held=round(m.held, 2) + 0.0,  # never -0.0
                cash=round(m.cash, 2) + 0.0,
                due=round(m.due, 2) + 0.0,
                charges=round(m.charges, 2),
                balance=balance,
                blocked=blocked,
                arriving=arriving,
                available=round(balance - blocked, 2),
                trade_id=trade.id if trade else None,
                index=trade.index if trade else None,
                direction=trade.direction if trade else None,
                strike=trade.strike if trade else None,
                trading_symbol=trade.trading_symbol if trade else None,
            )
        )
    return rows


def rupees(amount: float) -> str:
    """Whole rupees in lakhs and crores with the minus sign first, as the page shows them."""
    whole = round(amount)
    digits = str(abs(whole))
    head, tail = digits[:-3], digits[-3:]
    while head:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return f"{'−' if whole < 0 else ''}₹{tail}"  # noqa: RUF001 -- the page's minus sign


class PaperBank:
    """The one account behind every market's paper trades. Holds no state of its own: each
    read syncs the opening-balance parameter into `bank_ledger` and sums the trades."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        params: Callable[[], Bank],
        today: Callable[[], date],
        config_version: Callable[[], int | None] = lambda: None,
    ) -> None:
        """`params` is the `bank` group in force; `today` the market clock's day, which decides
        what has arrived; `config_version` stamps each ledger row with the parameter version in
        force."""
        self._conn = conn
        self._params = params
        self.today = today
        self._config_version = config_version

    def ledger(self) -> list[LedgerEntry]:
        """Every cash move, oldest first, after recording any change of the opening balance."""
        self._sync()
        return self._entries()

    def summary(self) -> BankSummary:
        """Balance, blocked and available now, over every market. Records a changed opening
        balance first, so the ledger is never empty here."""
        ledger = self.ledger()
        today = self.today().isoformat()
        # a trade from before the payments (no `opening_cash`) pays its whole net at its close
        realised, moved = self._conn.execute(
            "SELECT COALESCE(SUM(net), 0), COALESCE(SUM(CASE WHEN opening_cash IS NULL THEN"
            " COALESCE(net, 0) ELSE opening_cash + COALESCE(closing_cash, 0)"
            " + CASE WHEN arrives_on <= ? THEN arriving ELSE 0 END END), 0)"
            " FROM paper_trades WHERE banked = 1",
            (today,),
        ).fetchone()
        blocked_sum, n_open = self._conn.execute(
            "SELECT COALESCE(SUM(blocked), 0), COUNT(*) FROM paper_trades WHERE status = 'open'"
        ).fetchone()
        due: dict[str, float] = {}
        from_options = 0.0
        for day, direction, amount in self._conn.execute(
            "SELECT arrives_on, direction, SUM(arriving) FROM paper_trades"
            " WHERE banked = 1 AND arrives_on > ? GROUP BY arrives_on, direction"
            " ORDER BY arrives_on",
            (today,),
        ):
            due[day] = due.get(day, 0.0) + amount
            if direction in OPTION_DIRECTIONS:
                from_options += amount
        # the last row carries the parameter in force; deposits and withdrawals are in it
        opening = ledger[-1].opening_balance
        balance = round(opening + moved, 2)
        blocked = round(float(blocked_sum), 2)
        available = round(balance - blocked, 2)
        return BankSummary(
            opening_balance=opening,
            opened_ts=ledger[0].ts,
            deposited=round(sum(e.amount for e in ledger if e.kind == "DEPOSIT"), 2),
            withdrawn=round(sum(e.amount for e in ledger if e.kind == "WITHDRAW"), 2),
            realised=round(realised, 2),
            balance=balance,
            blocked=blocked,
            available=available,
            available_options=round(available + from_options, 2),
            arriving=round(sum(due.values()), 2),
            arrivals=tuple(Arrival(day, round(amount, 2)) for day, amount in due.items()),
            open_trades=int(n_open),
            ledger=tuple(ledger),
        )

    def statement(
        self,
        start_ms: int | None = None,
        end_ms: int | None = None,
        kinds: Collection[StatementKind] | None = None,
        index: str | None = None,
    ) -> list[StatementRow]:
        """The statement, narrowed after the running figures are worked out over the whole
        history. A market filter keeps trade rows only: cash moves belong to no market."""
        rows = build_statement(self.ledger(), PaperTradeStore(self._conn).read(), self.today())
        return [
            r
            for r in rows
            if (start_ms is None or r.ts >= start_ms)
            and (end_ms is None or r.ts <= end_ms)
            and (not kinds or r.kind in kinds)
            and (index is None or r.index == index)
        ]

    def reserve(self, amount: float, *, option: bool) -> None:
        """Refuse a trade the bank cannot pay for: `amount` must fit in what is free for that
        kind of contract. Says what is on its way that cannot be used yet."""
        s = self.summary()
        free = s.free_for(option=option)
        if amount <= free:
            return
        reason = (
            f"not enough money in the paper bank: needs {rupees(amount)}, {rupees(free)} available"
        )
        coming = round(s.arriving - (free - s.available), 2)  # not in `free` yet
        if coming > 0:
            last = date.fromisoformat(s.arrivals[-1].day)
            reason += f"; {rupees(coming)} more arrives by {last:%d/%m/%Y}"
        raise PaperError(reason)

    # -- internals -------------------------------------------------------------------

    def _entries(self) -> list[LedgerEntry]:
        """The ledger as stored, oldest first, with no sync."""
        rows = self._conn.execute(
            "SELECT id, ts, kind, amount, opening_balance, config_version"
            " FROM bank_ledger ORDER BY id"
        ).fetchall()
        return [
            LedgerEntry(int(r[0]), int(r[1]), r[2], float(r[3]), float(r[4]), r[5]) for r in rows
        ]

    def _sync(self) -> None:
        """Record the opening deposit, or the deposit or withdrawal a changed balance means."""
        want = self._params().opening_balance
        last = self._conn.execute(
            "SELECT opening_balance FROM bank_ledger ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if last is not None and float(last[0]) == want:
            return
        kind: LedgerKind
        if last is None:
            kind, amount = "OPEN", want
        else:
            diff = want - float(last[0])
            kind, amount = ("DEPOSIT", diff) if diff > 0 else ("WITHDRAW", -diff)
        with self._conn:
            self._conn.execute(
                "INSERT INTO bank_ledger (ts, kind, amount, opening_balance, config_version)"
                " VALUES (?, ?, ?, ?, ?)",
                (epoch_ms_now(), kind, round(amount, 2), want, self._config_version()),
            )
