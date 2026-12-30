"""How the recorded signals turned out, and which kinds of signal did better.

Two kinds of signal are measured, never in one table (docs/research.md, Part 2):

- an **options** signal (NIFTY) buys a call or a put. The app followed its option tick by
  tick (`signal_outcomes`), so its result is the app's own; one that reached neither level
  is closed at the option's last minute close before the horizon ended.
- a **futures** signal (a metal) buys or sells the near future and was never scored. It is
  walked over the future's 1-minute candles to the first of its target, its stop, the
  horizon and the session's close.

A walk starts at the first whole minute after the signal fired, so nothing from before it
counts, and a minute that touches both levels is a stop: the order inside a minute is not
known. Either kind can be walked again with other levels (`levels_of`), an option over its
minute closes in the chain, which see no touch inside a minute.

Each signal is one lot. `net` is rupees after a flat cost per round trip, and `r` is that
as a share of the rupees at risk, so results under different level sizes can be compared.
The error of an average is a leave-one-day-out jackknife: signals of one day share its
market, so the days, not the signals, are the independent facts.
"""

from __future__ import annotations

import bisect
import json
import math
import sqlite3
import statistics
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time

from tradedisha.core.clock import IST, ist_to_ms, ms_to_ist
from tradedisha.core.store.ticks import day_bounds_ms

MINUTE_MS = 60_000
OPTIONS = ("BUY_CE", "BUY_PE")
FUTURES = ("BUY_FUT", "SELL_FUT")
LOOK_BACK = 30  # the bars before a signal that say how busy and how wide its market was
PRE_MOVE = 10  # minutes: how far the price had already gone its way
MAX_GAP_MS = 2 * MINUTE_MS  # a price this long before the time asked for still counts
MIN_DAYS = 3  # under this there is no error across days
AT_THE_MONEY = 25.0  # index points either side of the spot
ATM_DELTA = 0.5  # taken for a signal that recorded no delta: it bought the strike at the money


@dataclass(frozen=True)
class Bar:
    """One minute of a contract: `ts` is its start, the prices are known at its end."""

    ts: int
    high: float
    low: float
    close: float
    volume: int = 0


@dataclass(frozen=True)
class Signal:
    id: str
    index: str
    ts: int  # when it fired
    minute_ts: int  # the closed minute it was worked out on
    direction: str
    key: str
    strike: float
    expiry: str  # ISO
    lot_size: int
    entry: float
    target: float
    stop: float
    bias: float
    shadow: bool
    spread_pct: float | None
    delta: float | None
    groups: Mapping[str, float]  # each group's score
    factors: Mapping[str, float]  # each factor that read `ok`

    @property
    def day(self) -> date:
        return ms_to_ist(self.ts).date()

    @property
    def short(self) -> bool:
        """It gains as its contract's price falls."""
        return self.direction == "SELL_FUT"

    @property
    def side(self) -> int:
        """The way it expects the market to go: up +1, down -1."""
        return 1 if self.direction in ("BUY_CE", "BUY_FUT") else -1


@dataclass(frozen=True)
class Levels:
    target: float
    stop: float


@dataclass(frozen=True)
class Outcome:
    result: str  # target | stop | neither
    exit: float
    exit_ts: int
    best: float  # the furthest price in its favour while it was open
    worst: float


@dataclass(frozen=True)
class Scored:
    """A signal as one lot bought (or sold) at its entry and closed at its outcome."""

    signal: Signal
    outcome: Outcome
    levels: Levels
    net: float  # rupees after the cost
    r: float  # net over the rupees at risk
    facts: Mapping[str, float]  # what else is known of it, for the slices


@dataclass(frozen=True)
class Line:
    """One row of a table: a group of signals and how they turned out."""

    label: str
    signals: int
    days: int
    target: float  # per cent of the signals
    stop: float
    neither: float
    win: float  # per cent with net above zero
    r: float  # mean
    net: float  # mean rupees a signal
    error: float | None  # of `net`, across days; None under `MIN_DAYS`
    profit_factor: float | None  # winnings over losses; None with no loss


# -- reading ----------------------------------------------------------------------------


def read_signals(
    conn: sqlite3.Connection,
    index: str,
    directions: Sequence[str],
    *,
    shadow: bool = False,
    above_ceiling: bool = False,
    first: date | None = None,
    last: date | None = None,
) -> list[Signal]:
    """An index's or a contract's signals of one kind, oldest first: the live rule's, with
    `shadow` the other rule's, or with `above_ceiling` those the entry ceiling held back
    (spec §7.4), which are in neither of the others. `first` and `last` are the days they
    fired on, both included."""
    marks = ", ".join("?" for _ in directions)
    rows = conn.execute(
        "SELECT id, ts_fired, minute_ts, direction, instrument_key, strike, expiry, lot_size,"
        " entry_price, target_price, stop_price, bias, spread_pct, delta_used, breakdown_json"
        f" FROM signals WHERE idx = ? AND shadow = ? AND COALESCE(above_ceiling, 0) = ?"
        f" AND direction IN ({marks}) ORDER BY ts_fired",
        (index, int(shadow or above_ceiling), int(above_ceiling), *directions),
    ).fetchall()
    since = 0 if first is None else day_bounds_ms(first)[0]
    until = math.inf if last is None else day_bounds_ms(last)[1]
    out: list[Signal] = []
    for (
        sid,
        ts,
        minute,
        direction,
        key,
        strike,
        expiry,
        lot,
        e,
        t,
        s,
        bias,
        spread,
        delta,
        raw,
    ) in rows:
        if not since <= ts < until:
            continue
        b = json.loads(raw)
        factors = {
            i["name"]: float(i["score"])
            for i in b.get("indicators") or []
            if i.get("quality") == "ok" and i.get("score") is not None
        }
        groups = {k: float(v) for k, v in (b.get("group_scores") or {}).items()}
        out.append(
            Signal(
                sid,
                index,
                ts,
                minute,
                direction,
                key,
                float(strike),
                expiry,
                int(lot),
                float(e),
                float(t),
                float(s),
                float(bias),
                shadow,
                spread,
                delta,
                groups,
                factors,
            )
        )
    return out


def read_bars(conn: sqlite3.Connection, key: str) -> list[Bar]:
    """A contract's 1-minute candles, oldest first."""
    rows = conn.execute(
        "SELECT minute_ts, h, l, c, v FROM candles_1m WHERE key = ? ORDER BY minute_ts", (key,)
    )
    return [Bar(int(ts), float(h), float(low), float(c), int(v)) for ts, h, low, c, v in rows]


def read_option_bars(
    conn: sqlite3.Connection, index: str, strike: float, side: str, what: str = "ltp"
) -> list[Bar]:
    """An option's price at each minute's close, from the chain: a bar with no range. With
    `what = "iv"`, its implied volatility instead, as the feed sends it (a fraction)."""
    column = f"{side.lower()}_{what}"
    if column not in ("ce_ltp", "pe_ltp", "ce_iv", "pe_iv"):
        raise ValueError(f"no chain column {column}")
    rows = conn.execute(
        f"SELECT minute_ts, {column} FROM chain_minutes"
        f" WHERE idx = ? AND strike = ? AND {column} IS NOT NULL ORDER BY minute_ts",
        (index, strike),
    )
    return [Bar(int(ts), float(px), float(px), float(px)) for ts, px in rows]


def _late_share(pre: float | None, best: float | None) -> float | None:
    """How much of the move in its favour had happened before it fired (signal.md section 11)."""
    before, after = max(pre or 0.0, 0.0), max(best or 0.0, 0.0)
    return None if pre is None or best is None or before + after <= 0 else before / (before + after)


def recorded_outcomes(
    conn: sqlite3.Connection, signals: Sequence[Signal]
) -> dict[str, tuple[Outcome, dict[str, float]]]:
    """The app's own outcome of each options signal that has one, with what it noted
    beside it. One that reached neither level is closed at its option's last minute close
    before the horizon ended, else at its price 15 minutes on, else at its entry
    (`unpriced`)."""
    by_id = {s.id: s for s in signals}
    chain: dict[tuple[float, str], list[Bar]] = {}
    out: dict[str, tuple[Outcome, dict[str, float]]] = {}
    rows = conn.execute(
        "SELECT signal_id, result, result_ts, end_ts, best_price, worst_price, px_15m,"
        " spot_at_fire, spot_pre_move, spot_best_move FROM signal_outcomes"
        " WHERE result != 'open'"
    )
    for sid, result, result_ts, end_ts, best, worst, px15, spot, pre, best_move in rows:
        s = by_id.get(sid)
        if s is None:
            continue
        facts: dict[str, float] = {}
        if result == "target":
            exit_px, exit_ts = s.target, int(result_ts or end_ts)
        elif result == "stop":
            exit_px, exit_ts = s.stop, int(result_ts or end_ts)
        else:
            side = s.direction[-2:]
            if (s.strike, side) not in chain:
                chain[(s.strike, side)] = read_option_bars(conn, s.index, s.strike, side)
            closes = window(chain[(s.strike, side)], s.ts, int(end_ts))
            if closes:
                exit_px = closes[-1].close
            elif px15 is not None:
                exit_px = float(px15)
            else:
                exit_px, facts["unpriced"] = s.entry, 1.0
            exit_ts = int(end_ts)
        late = _late_share(pre, best_move)
        noted = {"late_share": late, "spot": spot, "px_15m": px15, "best_move": best_move}
        noted["pre_move"] = pre
        facts |= {k: float(v) for k, v in noted.items() if v is not None}
        out[sid] = (Outcome(result, exit_px, exit_ts, float(best), float(worst)), facts)
    return out


# -- the walk ---------------------------------------------------------------------------


def session_end(ts: int, session: tuple[time, time]) -> int:
    """When the session a signal fired in closes."""
    day = ms_to_ist(ts).date()
    return ist_to_ms(datetime.combine(day, session[1], tzinfo=IST))


def window(bars: Sequence[Bar], fired: int, end: int | None) -> Sequence[Bar]:
    """The bars a signal is followed over: from the first whole minute after it fired to
    the last that has closed by `end`."""
    first = -(-fired // MINUTE_MS) * MINUTE_MS
    lo = bisect.bisect_left(bars, first, key=lambda b: b.ts)
    hi = (
        len(bars) if end is None else bisect.bisect_right(bars, end - MINUTE_MS, key=lambda b: b.ts)
    )
    return bars[lo:hi]


def levels_of(
    signal: Signal, *, stop_pct: float | None = None, reward_risk: float | None = None
) -> Levels:
    """The signal's own levels, or others on its side: a stop `stop_pct` per cent of the
    entry away, and a target `reward_risk` times the stop's distance. One alone keeps the
    other as it fired."""
    fired_risk = abs(signal.entry - signal.stop)
    risk = fired_risk if stop_pct is None else signal.entry * stop_pct / 100
    if reward_risk is None:
        reward_risk = abs(signal.target - signal.entry) / fired_risk if fired_risk > 0 else 0.0
    way = -1 if signal.short else 1
    return Levels(signal.entry + way * reward_risk * risk, signal.entry - way * risk)


def walk(
    bars: Sequence[Bar], entry: float, levels: Levels, *, short: bool = False
) -> Outcome | None:
    """What a signal did over `bars`: the first of its stop and its target, else its last
    close. None with no bar to follow it on."""
    if not bars:
        return None
    way = -1 if short else 1
    best = worst = entry
    for b in bars:
        favour, against = (b.low, b.high) if short else (b.high, b.low)
        if way * (against - levels.stop) <= 0:
            return Outcome("stop", levels.stop, b.ts + MINUTE_MS, best, levels.stop)
        if way * (favour - levels.target) >= 0:
            return Outcome("target", levels.target, b.ts + MINUTE_MS, levels.target, worst)
        best = max(best, favour, key=lambda p: way * p)
        worst = min(worst, against, key=lambda p: way * p)
    last = bars[-1]
    return Outcome("neither", last.close, last.ts + MINUTE_MS, best, worst)


def drift(bars: Sequence[Bar], signal: Signal, minutes: int) -> float | None:
    """The contract's move in the signal's favour `minutes` after it fired, per cent of its
    entry; None when the bars stop before then."""
    end = signal.ts + minutes * MINUTE_MS
    seen = window(bars, signal.ts, end)
    if not seen or end - (seen[-1].ts + MINUTE_MS) > MAX_GAP_MS:
        return None
    way = -1 if signal.short else 1
    return 100 * way * (seen[-1].close - signal.entry) / signal.entry


def _present(facts: Mapping[str, float | None]) -> dict[str, float]:
    return {k: v for k, v in facts.items() if v is not None}


def price_at(bars: Sequence[Bar], ts: int) -> float | None:
    """The last close known at `ts`; None when it is older than `MAX_GAP_MS`."""
    at = bisect.bisect_right(bars, ts - MINUTE_MS, key=lambda b: b.ts)
    if at == 0 or ts - (bars[at - 1].ts + MINUTE_MS) > MAX_GAP_MS:
        return None
    return bars[at - 1].close


def volume_ratio(bars: Sequence[Bar], minute_ts: int) -> float | None:
    """How busy a contract's minute was: its volume over the median of the half hour before
    it. None without that half hour, or where it traded nothing."""
    at = bisect.bisect_right(bars, minute_ts, key=lambda b: b.ts)
    seen = bars[max(0, at - LOOK_BACK - 1) : at]
    if len(seen) <= LOOK_BACK or seen[-1].ts != minute_ts:
        return None
    usual = statistics.median(b.volume for b in seen[:-1])
    return seen[-1].volume / usual if usual > 0 else None


def future_facts(signal: Signal, bars: Sequence[Bar]) -> dict[str, float]:
    """The market a futures signal fired in, from the half hour before it: how busy its
    minute was against the others (`volume_ratio`), how wide the half hour ranged
    (`range_pct` of the entry) and how far the price had gone the signal's way in the last
    ten minutes (`pre_move_pct`). Empty without the half hour."""
    at = bisect.bisect_right(bars, signal.minute_ts, key=lambda b: b.ts)
    seen = bars[max(0, at - LOOK_BACK - 1) : at]
    if len(seen) <= LOOK_BACK or seen[-1].ts != signal.minute_ts:
        return {}
    recent = seen[-LOOK_BACK:]
    spread = max(b.high for b in recent) - min(b.low for b in recent)
    moved = signal.side * (seen[-1].close - seen[-1 - PRE_MOVE].close)
    return _present(
        {
            "range_pct": 100 * spread / signal.entry,
            "pre_move_pct": 100 * moved / signal.entry,
            "volume_ratio": volume_ratio(bars, signal.minute_ts),
        }
    )


# -- the measures -----------------------------------------------------------------------


def scored(
    signal: Signal,
    outcome: Outcome,
    levels: Levels,
    *,
    cost: float = 0.0,
    facts: Mapping[str, float] | None = None,
) -> Scored:
    way = -1 if signal.short else 1
    net = way * (outcome.exit - signal.entry) * signal.lot_size - cost
    risk = abs(signal.entry - levels.stop) * signal.lot_size
    return Scored(signal, outcome, levels, net, net / risk if risk > 0 else 0.0, facts or {})


def one_at_a_time(rows: Sequence[Scored]) -> list[Scored]:
    """The signals a trader holding one position would have taken: each is skipped while
    an earlier one taken is still open."""
    kept: list[Scored] = []
    free_at = -math.inf
    for row in sorted(rows, key=lambda r: r.signal.ts):
        if row.signal.ts >= free_at:
            kept.append(row)
            free_at = row.outcome.exit_ts
    return kept


def _day_error(rows: Sequence[Scored]) -> float | None:
    """The standard error of the mean net, leaving each day out in turn."""
    by_day: dict[date, list[float]] = defaultdict(list)
    for r in rows:
        by_day[r.signal.day].append(r.net)
    days = len(by_day)
    if days < MIN_DAYS:
        return None
    total, count = sum(r.net for r in rows), len(rows)
    left_out = [(total - sum(v)) / (count - len(v)) for v in by_day.values()]
    mean = statistics.fmean(left_out)
    return math.sqrt((days - 1) / days * sum((v - mean) ** 2 for v in left_out))


def line(label: str, rows: Sequence[Scored]) -> Line:
    """One table row over `rows`, which must not be empty."""
    n = len(rows)

    def share(result: str) -> float:
        return 100 * sum(1 for r in rows if r.outcome.result == result) / n

    wins = sum(r.net for r in rows if r.net > 0)
    losses = -sum(r.net for r in rows if r.net < 0)
    return Line(
        label,
        n,
        len({r.signal.day for r in rows}),
        share("target"),
        share("stop"),
        share("neither"),
        100 * sum(1 for r in rows if r.net > 0) / n,
        statistics.fmean(r.r for r in rows),
        statistics.fmean(r.net for r in rows),
        _day_error(rows),
        wins / losses if losses > 0 else None,
    )


Slice = Callable[[Scored], str | None]


def table(rows: Sequence[Scored], by: Slice) -> list[Line]:
    """A line for each label `by` gives, in the labels' order; a row it has no label for
    is left out."""
    groups: dict[str, list[Scored]] = defaultdict(list)
    for r in rows:
        label = by(r)
        if label is not None:
            groups[label].append(r)
    return [line(label, groups[label]) for label in sorted(groups)]


# -- the slices -------------------------------------------------------------------------


def band(value: float, edges: Sequence[float], digits: int = 2) -> str:
    """The band of `edges` a value falls in: `<0.50`, `0.50-0.65`, `0.65+`."""
    names = [f"{e:.{digits}f}" for e in edges]
    at = bisect.bisect_right(edges, value)
    if at == 0:
        return f"<{names[0]}"
    return f"{names[-1]}+" if at == len(edges) else f"{names[at - 1]}-{names[at]}"


def _fact(name: str, edges: Sequence[float], digits: int = 2) -> Slice:
    return lambda r: band(r.facts[name], edges, digits) if name in r.facts else None


def _agrees(score: float | None, side: int) -> str:
    if not score:
        return "none"
    return "with" if score * side > 0 else "against"


def _factor(name: str) -> Slice:
    """Whether a factor's vote was on the signal's side."""
    return lambda r: _agrees(r.signal.factors.get(name), r.signal.side)


def _group(name: str) -> Slice:
    return lambda r: _agrees(r.signal.groups.get(name), r.signal.side)


def _groups(r: Scored) -> str:
    """Whether every group that voted was on the signal's side."""
    votes = [v * r.signal.side for v in r.signal.groups.values() if v]
    return "all agree" if all(v > 0 for v in votes) else "mixed"


def _hour(r: Scored) -> str:
    return f"{ms_to_ist(r.signal.ts).hour:02d}"


FAR_DAYS = 3  # this many days to the expiry and more are one band


def _days_to_expiry(r: Scored) -> int:
    return (date.fromisoformat(r.signal.expiry) - r.signal.day).days


def _days_left(r: Scored) -> str:
    days = _days_to_expiry(r)
    return str(days) if days < FAR_DAYS else f"{FAR_DAYS}+"


def _strike(r: Scored) -> str | None:
    """Where the strike bought sat against the spot as it fired."""
    spot = r.facts.get("spot")
    if spot is None:
        return None
    beyond = r.signal.side * (r.signal.strike - spot)  # a call above the spot, a put below
    if abs(beyond) <= AT_THE_MONEY:
        return "at the money"
    return "out of the money" if beyond > 0 else "in the money"


def _part(parts: Sequence[tuple[int, str]]) -> Slice:
    """The part of the day a signal fired in: `parts` is each part's first hour and name,
    in order."""
    starts = [hour for hour, _ in parts]
    return lambda r: parts[bisect.bisect_right(starts, ms_to_ist(r.signal.ts).hour) - 1][1]


# NSE's day in three; MCX's by who else is trading: India alone, Europe as well, then the US,
# whose last hours leave a signal little time before the close
INDEX_DAY = ((0, "09:15-11:00"), (11, "11:00-13:00"), (13, "13:00-15:30"))
MCX_DAY = ((0, "09-13 India"), (13, "13-18 Europe"), (18, "18-20 US"), (20, "20-24 US, late"))


BIAS = (0.5, 0.65, 0.8)
OPTION_SLICES: dict[str, Slice] = {
    "bias": lambda r: band(abs(r.signal.bias), BIAS),
    "expiry day": lambda r: "expiry day" if _days_to_expiry(r) == 0 else "other day",
    "days to expiry": _days_left,
    "direction": lambda r: r.signal.direction,
    "part of day": _part(INDEX_DAY),
    "hour": _hour,
    # index points it had already gone the signal's way in the ten minutes before; the late
    # share (signal.md section 11) is not a slice: it is worked out from what came after
    "move before": _fact("pre_move", (0.0, 15.0, 30.0), 0),
    "spread %": lambda r: (
        None if r.signal.spread_pct is None else band(r.signal.spread_pct, (0.5, 1.0))
    ),
    "strike": _strike,
    "premium": lambda r: band(r.signal.entry, (60, 120), 0),
    "groups": _groups,
    "future's volume": _fact("volume_ratio", (0.5, 1.0, 2.0)),
}
FUTURE_SLICES: dict[str, Slice] = {
    "bias": lambda r: band(abs(r.signal.bias), (0.6, 0.7, 0.8)),
    "direction": lambda r: r.signal.direction,
    "session": _part(MCX_DAY),
    "hour": _hour,
    "world price": _factor("world_metal"),
    "other metal": _factor("peer_metal"),
    "rupee": _factor("usd_inr"),
    "flow": _group("flow"),
    "open interest": _group("oi"),
    "options": _group("options"),
    "groups": _groups,
    "volume": _fact("volume_ratio", (0.5, 1.0, 2.0)),
    "range %": _fact("range_pct", (0.15, 0.3, 0.5)),
    "move before %": _fact("pre_move_pct", (0.0, 0.1, 0.25)),
}


# -- a run ------------------------------------------------------------------------------

OPTION_HORIZON = 30  # minutes: how long the app follows an index signal
OPTION_MOVES = (5, 15, 30)  # minutes after firing at which the option's price is read
FUTURE_MOVES = (15, 30, 60, 120)
INDEX_FUTURES = "NSE_FO|%"  # the candles kept for the index's futures
DECAY_AT = 15  # minutes: where the premium's change is split into the index's part and the rest


@dataclass(frozen=True)
class Rules:
    """How a run scores its signals. `horizon` (minutes), `stop_pct` and `reward_risk`
    left as None keep what was recorded: the app's own outcome for an option, the levels as
    fired and the session's close for a future."""

    horizon: int | None = None
    stop_pct: float | None = None
    reward_risk: float | None = None
    cost: float = 0.0  # rupees a round trip
    shadow: bool = False  # the other entry rule's signals
    above_ceiling: bool = False  # those the entry ceiling held back

    @property
    def as_recorded(self) -> bool:
        return self.horizon is None and self.stop_pct is None and self.reward_risk is None

    def levels(self, signal: Signal) -> Levels:
        return levels_of(signal, stop_pct=self.stop_pct, reward_risk=self.reward_risk)


def _option_facts(
    s: Signal, levels: Levels, series: tuple[Sequence[Bar], Sequence[Bar], Sequence[Bar]]
) -> dict[str, float]:
    """What decides an option's result, read off the minutes after it fired. `series` is
    the option's closes, its IV and the spot's bars.

    `needs` and `allows` are the index points its target and its stop stand for at its
    delta (`ATM_DELTA` where none was recorded, marked `delta_assumed`). `decay_15` is the
    premium's change 15 minutes on that the index's move does not explain, per cent of the
    entry: time decay and the change in IV together, to first order (gamma is left out)."""
    prices, ivs, spot = series
    moves = {f"move_{h}": drift(prices, s, h) for h in OPTION_MOVES}
    start = price_at(spot, s.ts)
    for h in (DECAY_AT, OPTION_HORIZON):
        then = price_at(spot, s.ts + h * MINUTE_MS)
        moves[f"spot_move_{h}"] = None if start is None or then is None else s.side * (then - start)
    facts = _present(moves)
    iv, later = price_at(ivs, s.ts), price_at(ivs, s.ts + DECAY_AT * MINUTE_MS)
    if iv is not None:
        facts["iv"] = 100 * iv
        if later is not None:
            facts["iv_change_15"] = 100 * (later - iv)
    delta = abs(s.delta or 0.0)
    if delta <= 0:
        delta, facts["delta_assumed"] = ATM_DELTA, 1.0
    facts["delta"] = delta
    facts["needs"] = (levels.target - s.entry) / delta
    facts["allows"] = (s.entry - levels.stop) / delta
    if "move_15" in facts and "spot_move_15" in facts:
        explained = 100 * delta * facts["spot_move_15"] / s.entry
        facts["decay_15"] = facts["move_15"] - explained
    return facts


def option_rows(
    conn: sqlite3.Connection,
    index: str,
    spot_key: str,
    rules: Rules,
    session: tuple[time, time],
    *,
    first: date | None = None,
    last: date | None = None,
) -> tuple[list[Scored], int]:
    """An index's options signals from `first` to `last` scored under `rules`, and how many of
    them could not be: no outcome recorded, no chain minute to walk, or a contract that had
    already expired (one fired at the open on the day before's series: nothing a trader could
    have bought)."""
    signals = read_signals(
        conn,
        index,
        OPTIONS,
        shadow=rules.shadow,
        above_ceiling=rules.above_ceiling,
        first=first,
        last=last,
    )
    recorded = recorded_outcomes(conn, signals)
    spot = read_bars(conn, spot_key)
    keys = conn.execute("SELECT DISTINCT key FROM candles_1m WHERE key LIKE ?", (INDEX_FUTURES,))
    futures = [read_bars(conn, key) for (key,) in keys.fetchall()]
    chain: dict[tuple[float, str], tuple[list[Bar], list[Bar]]] = {}
    rows: list[Scored] = []
    for s in signals:
        strike = (s.strike, s.direction[-2:])
        if strike not in chain:
            chain[strike] = (
                read_option_bars(conn, index, *strike),
                read_option_bars(conn, index, *strike, what="iv"),
            )
        prices, ivs = chain[strike]
        levels = rules.levels(s)
        outcome, facts = recorded.get(s.id, (None, {}))
        if date.fromisoformat(s.expiry) < s.day:
            continue
        if not rules.as_recorded:
            end = s.ts + (rules.horizon or OPTION_HORIZON) * MINUTE_MS
            end = min(end, session_end(s.ts, session))
            outcome = walk(window(prices, s.ts, end), s.entry, levels)
        if outcome is None:
            continue
        facts = facts | _option_facts(s, levels, (prices, ivs, spot))
        # the index future's volume: whichever recorded future traded in its minute
        busy = [v for bars in futures if (v := volume_ratio(bars, s.minute_ts)) is not None]
        if busy:
            facts["volume_ratio"] = max(busy)
        if "best_move" in facts and "needs" in facts:
            facts["reached"] = float(facts["best_move"] >= facts["needs"])
        rows.append(scored(s, outcome, levels, cost=rules.cost, facts=facts))
    return rows, len(signals) - len(rows)


def future_rows(
    conn: sqlite3.Connection,
    index: str,
    rules: Rules,
    session: tuple[time, time],
    *,
    first: date | None = None,
    last: date | None = None,
) -> tuple[list[Scored], int]:
    """A contract's futures signals from `first` to `last` walked under `rules`, and how many
    of them had no candle to walk."""
    signals = read_signals(
        conn,
        index,
        FUTURES,
        shadow=rules.shadow,
        above_ceiling=rules.above_ceiling,
        first=first,
        last=last,
    )
    bars: dict[str, list[Bar]] = {}
    rows: list[Scored] = []
    for s in signals:
        if s.key not in bars:
            bars[s.key] = read_bars(conn, s.key)
        seen = bars[s.key]
        close = session_end(s.ts, session)
        end = close if rules.horizon is None else min(close, s.ts + rules.horizon * MINUTE_MS)
        levels = rules.levels(s)
        outcome = walk(window(seen, s.ts, end), s.entry, levels, short=s.short)
        if outcome is None:
            continue
        to_close = window(seen, s.ts, close)
        way = -1 if s.short else 1
        facts = future_facts(s, seen) | _present(
            {f"move_{h}": drift(seen, s, h) for h in FUTURE_MOVES}
        )
        facts["move_close"] = 100 * way * (to_close[-1].close - s.entry) / s.entry
        rows.append(scored(s, outcome, levels, cost=rules.cost, facts=facts))
    return rows, len(signals) - len(rows)


@dataclass(frozen=True)
class Spread:
    """How one fact is spread over a group of signals."""

    name: str
    signals: int  # those that have it
    mean: float
    median: float
    positive: float  # per cent above zero


def spread(rows: Sequence[Scored], name: str) -> Spread | None:
    values = [r.facts[name] for r in rows if name in r.facts]
    if not values:
        return None
    above = 100 * sum(1 for v in values if v > 0) / len(values)
    return Spread(name, len(values), statistics.fmean(values), statistics.median(values), above)
