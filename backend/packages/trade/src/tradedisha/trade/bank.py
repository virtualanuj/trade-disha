"""The paper bank: the money behind paper trades. Spec §8.5.

One account funds every market's paper trades (index options and bullion futures). Its money
moves as at a broker (spec §8.9): an option is paid for when it is bought, a future holds its
margin, losses and charges leave at once, and a gain arrives the next working day. Nothing is
ever deleted, and no running balance is stored; it is worked out each time:

    balance   = opening balance + what every trade has paid in or out so far (the cash)
    blocked   = the margin the open futures hold
    on orders = what the share orders still waiting would take
    arriving  = what sales, closed trades and evening settlements bring in on a later day; what
                options were sold for already buys other options, and what a holding of shares
                was sold for already buys anything (the usable part)
    available = balance - blocked - on orders + the usable part

A trade from before the payments (no `opening_cash`) blocks its money while open and settles
its net P&L when it closes.

The opening balance is a parameter. The first read records it as the opening deposit;
raising it later is a cash deposit of the difference, lowering it a withdrawal. Each move
is a row in `bank_ledger`, and P&L history keeps counting throughout. A withdrawal is not
capped by the free money, and a futures loss can be larger than the margin it blocked, so
available (or the balance) can go negative; no new trade opens until it is positive again.

The statement, every cash move with the running figures after it, is in `statement.py`.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import date

from tradedisha.core.clock import epoch_ms_now, ms_to_ist
from tradedisha.core.engine.signal_common import OPTION_DIRECTIONS
from tradedisha.trade.paper_trade import PaperError
from tradedisha.trade.parameters import Bank
from tradedisha.trade.shares.store import ShareStore
from tradedisha.trade.statement import (
    LedgerEntry,
    LedgerKind,
    StatementKind,
    StatementRow,
    build_statement,
)
from tradedisha.trade.trade_store import PaperTradeStore


@dataclass(frozen=True)
class Arrival:
    """Money trades bring in on a later day."""

    day: str  # ISO
    amount: float


@dataclass(frozen=True)
class MarginCall:
    """The bank does not cover the futures held overnight (spec §8.10)."""

    short: float  # what to add, or free, to clear it
    due: int  # epoch ms: from then on futures are closed until it is covered


@dataclass(frozen=True)
class BankSummary:
    """The bank's figures now, worked out from the ledger and the trades; rupees, to the
    paisa."""

    opening_balance: float  # the parameter in force: cash put in, net of withdrawals
    opened_ts: int  # when the opening deposit was recorded
    deposited: float  # cash deposited after the opening
    withdrawn: float
    realised: float  # net of every closed trade the bank funded, and of every share sold
    balance: float  # the cash in the account now
    blocked: float  # margin held by open trades
    available: float
    available_options: float  # with what options were sold for, which buys options at once
    arriving: float
    arrivals: tuple[Arrival, ...]  # `arriving` by day, soonest first
    open_trades: int
    ledger: tuple[LedgerEntry, ...]
    on_orders: float = 0.0  # kept for the share orders still waiting
    shares_at_cost: float = 0.0  # what the shares held were bought for, already out of `balance`
    call: MarginCall | None = None
    borrowed: float = 0.0  # for the shares held on margin funding (spec §8.15)

    def free_for(self, *, option: bool) -> float:
        """What a new trade can draw on."""
        return self.available_options if option else self.available


@dataclass(frozen=True)
class DayCash:
    """What one day did to the cash; rupees, to the paisa."""

    start: float
    paid_in: float
    paid_out: float  # negative, or 0
    end: float  # so far, on the day itself
    arriving: float  # what the day's own moves bring in on a later day


@dataclass(frozen=True)
class _Shares:
    """The share book's part of the bank's figures (spec §8.12)."""

    due: tuple[tuple[str, float], ...]  # (ISO day, rupees), soonest first
    usable: float  # the part of it that can be spent already
    on_orders: float
    realised: float
    at_cost: float
    borrowed: float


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
        today = self.today()
        realised = self._conn.execute(
            "SELECT COALESCE(SUM(net), 0) FROM paper_trades WHERE banked = 1"
        ).fetchone()[0]
        n_open, call_due = self._conn.execute(
            "SELECT COUNT(*), MIN(call_due) FROM paper_trades WHERE status = 'open'"
        ).fetchone()
        due: dict[str, float] = {}
        from_options = 0.0
        for day, direction, amount in self._conn.execute(
            "SELECT arrives_on, direction, SUM(arriving) FROM ("
            " SELECT arrives_on, direction, arriving FROM paper_trades WHERE banked = 1"
            " UNION ALL SELECT m.arrives_on, t.direction, m.arriving FROM paper_trade_marks m"
            " JOIN paper_trades t ON t.id = m.trade_id WHERE t.banked = 1"
            ") WHERE arrives_on > ? GROUP BY arrives_on, direction ORDER BY arrives_on",
            (today.isoformat(),),
        ):
            due[day] = due.get(day, 0.0) + amount
            if direction in OPTION_DIRECTIONS:
                from_options += amount
        shares = self._shares(today)
        for day, amount in shares.due:
            due[day] = due.get(day, 0.0) + amount
        # the last row carries the parameter in force; deposits and withdrawals are in it
        opening = ledger[-1].opening_balance
        balance, blocked = self._held_on(today, opening)
        available = round(balance - blocked - shares.on_orders + shares.usable, 2)
        call = None
        if call_due is not None:
            short = self.shortfall(max(today, ms_to_ist(call_due).date()))
            call = MarginCall(short, call_due) if short > 0 else None
        return BankSummary(
            opening_balance=opening,
            opened_ts=ledger[0].ts,
            deposited=round(sum(e.amount for e in ledger if e.kind == "DEPOSIT"), 2),
            withdrawn=round(sum(e.amount for e in ledger if e.kind == "WITHDRAW"), 2),
            realised=round(realised + shares.realised, 2),
            balance=balance,
            blocked=blocked,
            available=available,
            available_options=round(available + from_options, 2),
            arriving=round(sum(due.values()), 2),
            arrivals=tuple(Arrival(day, round(amount, 2)) for day, amount in sorted(due.items())),
            open_trades=int(n_open),
            ledger=tuple(ledger),
            on_orders=shares.on_orders,
            shares_at_cost=shares.at_cost,
            borrowed=shares.borrowed,
            call=call,
        )

    def shortfall(self, day: date) -> float:
        """What the bank is short of its open trades' margins once the money due by `day` is in;
        0 when it covers them. What shares were sold for counts before it arrives."""
        balance, blocked = self._held_on(day, self.ledger()[-1].opening_balance)
        return max(round(blocked - balance - self._shares(day).usable, 2), 0.0)

    def statement(
        self,
        start_ms: int | None = None,
        end_ms: int | None = None,
        kinds: Collection[StatementKind] | None = None,
        index: str | None = None,
    ) -> list[StatementRow]:
        """The statement from `start_ms` until `end_ms` (left out), narrowed after the running
        figures are worked out over the whole history. A market filter keeps trade rows only:
        cash moves belong to no market."""
        store = PaperTradeStore(self._conn)
        rows = build_statement(
            self.ledger(),
            store.read(),
            store.marks(),
            self.today(),
            ShareStore(self._conn).moves(),
        )
        return [
            r
            for r in rows
            if (start_ms is None or r.ts >= start_ms)
            and (end_ms is None or r.ts < end_ms)
            and (not kinds or r.kind in kinds)
            and (index is None or r.index == index)
        ]

    def day_cash(self, start_ms: int, end_ms: int) -> DayCash:
        """The cash over one day, `end_ms` left out. The opening deposit counts as there before
        any day it was not made on: in a replay its wall clock is later than the market's."""
        start = paid_in = paid_out = arriving = 0.0
        for r in self.statement():
            if start_ms <= r.ts < end_ms:
                paid_in += max(r.cash, 0.0)
                paid_out += min(r.cash, 0.0)
                if r.kind != "ARRIVE":  # that is an earlier day's money, now in `paid_in`
                    arriving += r.due
            elif r.ts < start_ms or r.kind == "OPEN":
                start += r.cash
        return DayCash(
            start=round(start, 2),
            paid_in=round(paid_in, 2),
            paid_out=round(paid_out, 2),
            end=round(start + paid_in + paid_out, 2),
            arriving=round(arriving, 2),
        )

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

    def _held_on(self, day: date, opening: float) -> tuple[float, float]:
        """(the cash, the margins held) with the money due by `day` in. A trade from before the
        payments (no `opening_cash`) pays its whole net at its close."""
        by = day.isoformat()
        moved, blocked = self._conn.execute(
            "SELECT COALESCE(SUM(CASE WHEN banked = 0 THEN 0 WHEN opening_cash IS NULL THEN"
            " COALESCE(net, 0) ELSE opening_cash + COALESCE(closing_cash, 0)"
            " + CASE WHEN arrives_on <= ? THEN arriving ELSE 0 END END), 0),"
            " COALESCE(SUM(CASE WHEN status = 'open' THEN blocked ELSE 0 END), 0)"
            " FROM paper_trades",
            (by,),
        ).fetchone()
        evenings = self._conn.execute(
            "SELECT COALESCE(SUM(m.cash + CASE WHEN m.arrives_on <= ? THEN m.arriving ELSE 0 END),"
            " 0) FROM paper_trade_marks m JOIN paper_trades t ON t.id = m.trade_id"
            " WHERE t.banked = 1",
            (by,),
        ).fetchone()[0]
        shares, held = self._conn.execute(
            "SELECT COALESCE(SUM(cash + CASE WHEN due_on <= ? THEN due ELSE 0 END), 0),"
            " COALESCE(SUM(held), 0) FROM bank_moves",
            (by,),
        ).fetchone()
        return round(opening + moved + evenings + shares, 2), round(blocked + held, 2) + 0.0

    def _shares(self, day: date) -> _Shares:
        """What the share book adds to the summary, with the money due by `day` in."""
        due = self._conn.execute(
            "SELECT due_on, SUM(due), SUM(usable) FROM bank_moves WHERE due_on > ?"
            " GROUP BY due_on ORDER BY due_on",
            (day.isoformat(),),
        ).fetchall()
        on_orders = self._conn.execute(
            "SELECT COALESCE(SUM(reserved), 0) FROM paper_orders WHERE state = 'open'"
        ).fetchone()[0]
        realised, at_cost, borrowed = self._conn.execute(
            "SELECT COALESCE(SUM(CASE WHEN sale_id IS NOT NULL"
            " THEN ROUND((sold_price - price) * qty * (1 - 2 * short), 2) - charges - sale_charges"
            " - interest ELSE 0 END), 0),"
            " COALESCE(SUM(CASE WHEN sale_id IS NULL AND product = 'DELIVERY'"
            " THEN price * qty ELSE 0 END), 0),"
            " COALESCE(SUM(CASE WHEN sale_id IS NULL THEN borrowed ELSE 0 END), 0)"
            " FROM share_lots"
        ).fetchone()
        realised += self._conn.execute(  # dividends, and the trader's corrections (spec §8.13)
            "SELECT COALESCE(SUM(gross - tax + cost), 0) FROM share_events WHERE state = 'applied'"
        ).fetchone()[0]
        return _Shares(
            due=tuple((d, float(amount)) for d, amount, _ in due),
            usable=round(sum(u for _, _, u in due), 2),
            on_orders=round(on_orders, 2),
            realised=round(realised, 2),
            at_cost=round(at_cost, 2),
            borrowed=round(borrowed, 2),
        )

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
