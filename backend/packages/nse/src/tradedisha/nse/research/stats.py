"""How well the bias, each group and each factor foretell the price.

The measure is the rank information coefficient (IC): the Spearman correlation between a
score at a minute's close and the price's move over the next `h` minutes, over every
session minute of the period. Minutes are not independent (a score and its move overlap
the next minute's), so its t comes from a leave-one-day-out jackknife: the IC is worked
out again with each day left out, and their spread gives the error. Beside it, the
within-day IC: each day's own IC, averaged. It ranks a day's minutes against each other,
so the day's direction drops out and only the timing inside the day is left. A score can
read the day's direction well and time it badly; the two tell those apart. Plain Python:
the app has no numpy, and a month of minutes is small.

`fit` turns a table into weights: a factor whose |t| clears `min_t` is weighted in
proportion to its IC, its sign kept (a factor that reliably points the wrong way is
turned round), and the weights sum to one in size. `combine` is that weighted bias.
"""

from __future__ import annotations

import json
import math
import sqlite3
import statistics
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, time

from tradedisha.core.clock import ms_to_ist

HORIZONS = (5, 15, 30)  # minutes ahead
MIN_DAY_OBS = 30  # a day with fewer scored minutes says too little to count
MINUTE_MS = 60_000
NSE_SESSION = (time(9, 15), time(15, 30))
MCX_SESSION = (time(9, 0), time(23, 55))


@dataclass(frozen=True)
class Minute:
    """One stored bias minute: the bias, its groups and every factor that read `ok`."""

    ts: int
    bias: float
    groups: Mapping[str, float]
    factors: Mapping[str, float]
    source: str = ""  # the first factor's data source (bullion: which future it read)


@dataclass(frozen=True)
class IcRow:
    """How well one factor, group or the bias foretold the price `horizon` minutes on: its
    information coefficient (rank correlation)."""

    name: str  # "bias", "group:<name>" or a factor's name
    horizon: int  # minutes
    days: int
    minutes: int
    ic: float  # over every minute of the period
    t: float | None  # leave-one-day-out jackknife; None with under three days or no spread
    # the mean of each day's own IC: timing inside the day; None for a factor that holds one
    # value all day (FII and DII activity)
    within: float | None
    within_t: float | None  # its t over days
    positive: float | None  # share of days whose own IC is above zero; None as `within`


def in_session(ts: int, session: tuple[time, time]) -> bool:
    t = ms_to_ist(ts).time()
    return session[0] <= t < session[1]


def read_minutes(
    conn: sqlite3.Connection, index: str, session: tuple[time, time] = NSE_SESSION
) -> list[Minute]:
    """An index's or metal's stored bias minutes inside its session, oldest first (the app
    evaluates NIFTY after the close too, on carried-forward candles)."""
    out: list[Minute] = []
    for ts, bias, raw in conn.execute(
        "SELECT minute_ts, bias, breakdown_json FROM bias_minutes WHERE idx = ? ORDER BY minute_ts",
        (index,),
    ):
        if not in_session(ts, session):
            continue
        b = json.loads(raw)
        inds = b.get("indicators") or []
        factors = {
            i["name"]: float(i["score"])
            for i in inds
            if i.get("quality") == "ok" and i.get("score") is not None
        }
        source = str(((inds[0].get("info") or {}).get("source")) or "") if inds else ""
        out.append(Minute(ts, float(bias), dict(b.get("group_scores") or {}), factors, source))
    return out


def read_closes(conn: sqlite3.Connection, key: str) -> dict[int, float]:
    """A key's 1-minute closes by minute."""
    rows = conn.execute("SELECT minute_ts, c FROM candles_1m WHERE key = ?", (key,))
    return {int(ts): float(c) for ts, c in rows}


def ranks(xs: Sequence[float]) -> list[float]:
    """1-based ranks, ties sharing their average rank."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    out = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return out


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sx = sum((x - mx) ** 2 for x in xs)
    sy = sum((y - my) ** 2 for y in ys)
    if sx <= 0 or sy <= 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / math.sqrt(sx * sy)


def spearman(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    """Rank correlation; None under three points or with no spread on a side."""
    if len(xs) < 3:
        return None
    return _pearson(ranks(xs), ranks(ys))


def summarize(per_day: Sequence[float]) -> tuple[float, float | None, float]:
    """(mean, t over days, share positive) of daily ICs."""
    mean = statistics.fmean(per_day)
    positive = sum(1 for v in per_day if v > 0) / len(per_day)
    if len(per_day) < 2:
        return mean, None, positive
    sd = statistics.stdev(per_day)
    t = mean / (sd / math.sqrt(len(per_day))) if sd > 0 else None
    return mean, t, positive


def _readers(minutes: Iterable[Minute]) -> dict[str, Callable[[Minute], float | None]]:
    names: dict[str, Callable[[Minute], float | None]] = {"bias": lambda m: m.bias}
    groups = sorted({g for m in minutes for g in m.groups})
    factors = sorted({f for m in minutes for f in m.factors})
    for g in groups:
        names[f"group:{g}"] = lambda m, g=g: m.groups.get(g)  # type: ignore[misc]
    for f in factors:
        names[f] = lambda m, f=f: m.factors.get(f)  # type: ignore[misc]
    return names


def jackknife_t(pairs_by_day: Sequence[Sequence[tuple[float, float]]]) -> float | None:
    """The pooled IC over its leave-one-day-out standard error."""
    days = len(pairs_by_day)
    if days < 3:
        return None
    every = [p for day in pairs_by_day for p in day]
    full = spearman([p[0] for p in every], [p[1] for p in every])
    loo: list[float] = []
    for d in range(days):
        rest = [p for k, day in enumerate(pairs_by_day) if k != d for p in day]
        ic = spearman([p[0] for p in rest], [p[1] for p in rest])
        if ic is None:
            return None
        loo.append(ic)
    mean = statistics.fmean(loo)
    se = math.sqrt((days - 1) / days * sum((v - mean) ** 2 for v in loo))
    return None if full is None or se <= 0 else full / se


def ic_table(
    minutes: Sequence[Minute],
    move: Move,
    *,
    horizons: Sequence[int] = HORIZONS,
    min_obs: int = MIN_DAY_OBS,
) -> list[IcRow]:
    """The IC of the bias, each group and each factor at each horizon (see `moves_from`);
    a minute with no move is skipped, a day with under `min_obs` minutes left out."""
    by_day: dict[date, list[Minute]] = defaultdict(list)
    for m in minutes:
        by_day[ms_to_ist(m.ts).date()].append(m)
    out: list[IcRow] = []
    for name, read in _readers(minutes).items():
        for h in horizons:
            days: list[list[tuple[float, float]]] = []
            for day_minutes in by_day.values():
                pairs = [
                    (v, d)
                    for m in day_minutes
                    if (v := read(m)) is not None and (d := move(m, h)) is not None
                ]
                if len(pairs) >= min_obs:
                    days.append(pairs)
            every = [p for day in days for p in day]
            pooled = spearman([p[0] for p in every], [p[1] for p in every]) if days else None
            daily = [
                ic
                for day in days
                if (ic := spearman([p[0] for p in day], [p[1] for p in day])) is not None
            ]
            if pooled is None:
                continue
            within, within_t, positive = summarize(daily) if daily else (None, None, None)
            out.append(
                IcRow(
                    name,
                    h,
                    len(days),
                    len(every),
                    pooled,
                    jackknife_t(days),
                    within,
                    within_t,
                    positive,
                )
            )
    return out


def is_factor(name: str) -> bool:
    return name != "bias" and not name.startswith("group:")


def fit(rows: Iterable[IcRow], *, horizon: int, min_t: float) -> dict[str, float]:
    """Weights for the factors with evidence at `horizon`: |t| >= `min_t`, in proportion
    to the IC with its sign, rounded to two places and summing to one in size."""
    keep = [
        r
        for r in rows
        if r.horizon == horizon
        and is_factor(r.name)
        and r.t is not None
        and abs(r.t) >= min_t
        and r.ic != 0
    ]
    total = sum(abs(r.ic) for r in keep)
    if total == 0:
        return {}
    w = {r.name: round(r.ic / total, 2) for r in keep}
    w = {k: v for k, v in w.items() if v != 0}
    if not w:
        return {}
    biggest = max(w, key=lambda k: abs(w[k]))
    rest = round(1.0 - sum(abs(v) for v in w.values()), 2)
    w[biggest] = round(math.copysign(abs(w[biggest]) + rest, w[biggest]), 2)
    return w


def combine(factors: Mapping[str, float], weights: Mapping[str, float]) -> float | None:
    """The weighted bias over the factors present: sum(w * s) / sum(|w|), within -1..1;
    None when no weighted factor is present."""
    present = [(w, factors[k]) for k, w in weights.items() if k in factors and w != 0]
    size = sum(abs(w) for w, _ in present)
    if size == 0:
        return None
    return max(-1.0, min(1.0, sum(w * s for w, s in present) / size))


def matched_threshold(
    champion: Sequence[float], champion_threshold: float, challenger: Sequence[float]
) -> float:
    """The challenger's |bias| threshold that clears as many minutes as the champion's."""
    share = sum(1 for v in champion if abs(v) >= champion_threshold) / len(champion)
    sizes = sorted((abs(v) for v in challenger), reverse=True)
    k = round(share * len(sizes))
    if k == 0:
        return round(sizes[0] + 0.01, 2) if sizes else 1.0
    return sizes[k - 1]


Move = Callable[[Minute, int], float | None]  # a minute's price move over h minutes


def moves_from(closes: Mapping[int, float], session: tuple[time, time] = NSE_SESSION) -> Move:
    """Moves on one price series (NIFTY spot): the close h minutes on less this one's,
    while that minute is still inside the session."""

    def move(m: Minute, h: int) -> float | None:
        then = m.ts + h * MINUTE_MS
        later = closes.get(then)
        now = closes.get(m.ts)
        if later is None or now is None or not in_session(then, session):
            return None
        return later - now

    return move


def source_symbol(m: Minute) -> str:
    """The contract a minute's first factor read: `GOLD FUT 05 FEB 27, 1-minute ...`."""
    return m.source.split(",", 1)[0].strip()


def moves_by_source(
    series: Mapping[str, Mapping[int, float]], session: tuple[time, time] = MCX_SESSION
) -> Move:
    """Moves for a market whose contract rolls over (bullion): each minute on the contract
    it read, so a roll never mixes two contracts. `series` maps a symbol to its closes."""
    per = {sym: moves_from(closes, session) for sym, closes in series.items()}

    def move(m: Minute, h: int) -> float | None:
        f = per.get(source_symbol(m))
        return None if f is None else f(m, h)

    return move
