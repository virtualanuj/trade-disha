"""In-memory option chain for one index, with the derived values the dashboard shows.

Everything here is incremental per tick and pure with respect to time: the caller tells
the chain when a minute has closed. Spec §18.1.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from tradedisha.core.connections.sources import OptionSnapshot
from tradedisha.core.feed.provider import Tick
from tradedisha.core.indicators.greeks import iv_percent
from tradedisha.core.instruments.models import ResolvedIndex

GREEKS = ("delta", "gamma", "theta", "vega", "rho")
# the longest window a vote may have (`nse:parameters.py`: 60), and the minute it starts from
HISTORY_MINUTES = 61

BuildUp = Literal["long_buildup", "short_buildup", "short_covering", "long_unwinding", "none"]


def classify_buildup(d_price: float, d_oi: float) -> BuildUp:
    """Standard OI reading from the signs of price and OI change over a period."""
    if d_price == 0 or d_oi == 0:
        return "none"
    if d_price > 0:
        return "long_buildup" if d_oi > 0 else "short_covering"
    return "short_buildup" if d_oi > 0 else "long_unwinding"


@dataclass
class LegState:
    """One option of the window (a strike's call or put) as seen this session; the `_prev_min`
    fields are the last minute close's, compared at the next for the build-up."""

    key: str
    ltp: float | None = None
    open_ltp: float | None = None  # first LTP seen this session
    oi: int | None = None
    oi_open: int | None = None  # first OI seen this session (or backfilled)
    oi_prev_min: int | None = None
    ltp_prev_min: float | None = None
    iv: float | None = None  # as the feed sends it, a fraction; read `iv_pct`
    delta: float | None = None
    # for one unit of the option (spec §18.2); ₹ a calendar day, per IV point, per rate point
    gamma: float | None = None
    theta: float | None = None
    vega: float | None = None
    rho: float | None = None
    volume: int | None = None
    bid: float | None = None
    ask: float | None = None
    last_ts: int | None = None
    buildup: BuildUp = "none"
    oi_delta_min: int = 0  # OI change over the last closed minute
    baselined: bool = False  # oi_open came from a snapshot, not from the first tick seen
    ltp_delta_min: float = 0.0

    def apply(self, t: Tick) -> None:
        """A field the tick leaves None keeps its last value. The first price and OI seen
        become the opening ones, until a snapshot baseline replaces the OI."""
        self.ltp = t.ltp
        if self.open_ltp is None:
            self.open_ltp = t.ltp
        if t.oi is not None:
            self.oi = t.oi
            if self.oi_open is None:
                self.oi_open = t.oi
        if t.iv is not None:
            self.iv = t.iv
        for greek in GREEKS:
            if (value := getattr(t, greek)) is not None:
                setattr(self, greek, value)
        if t.volume is not None:
            self.volume = t.volume
        if t.bid is not None:
            self.bid = t.bid
        if t.ask is not None:
            self.ask = t.ask
        self.last_ts = t.ts

    @property
    def iv_pct(self) -> float | None:
        return iv_percent(self.iv)

    @property
    def spread_pct(self) -> float | None:
        """Bid-ask spread as a percentage of the mid price; None without a two-sided quote."""
        if self.bid is None or self.ask is None or self.ask < self.bid:
            return None
        mid = (self.bid + self.ask) / 2
        return (self.ask - self.bid) / mid * 100 if mid > 0 else None

    @property
    def chg_pct(self) -> float | None:
        if self.ltp is None or not self.open_ltp:
            return None
        return (self.ltp - self.open_ltp) / self.open_ltp * 100

    @property
    def oi_chg_open(self) -> int | None:
        if self.oi is None or self.oi_open is None:
            return None
        return self.oi - self.oi_open

    @property
    def oi_chg_min(self) -> int | None:
        if self.oi is None or self.oi_prev_min is None:
            return None
        return self.oi - self.oi_prev_min

    def close_minute(self) -> None:
        """The build-up and the price and OI change since the last close; this minute then
        becomes the comparison. With no previous close the changes are 0 and "none"."""
        d_price = (self.ltp or 0) - (
            self.ltp_prev_min if self.ltp_prev_min is not None else (self.ltp or 0)
        )
        d_oi = (self.oi or 0) - (
            self.oi_prev_min if self.oi_prev_min is not None else (self.oi or 0)
        )
        self.buildup = classify_buildup(d_price, d_oi)
        self.oi_delta_min = int(d_oi)
        self.ltp_delta_min = float(d_price)
        self.ltp_prev_min = self.ltp
        self.oi_prev_min = self.oi


@dataclass
class StrikeRow:
    strike: float
    ce: LegState
    pe: LegState


@dataclass(frozen=True)
class ChainDerived:
    """The chain's headline numbers: PCR over ATM ± 5 strikes, totals over the window."""

    atm: float
    pcr: float | None
    max_pain: float | None
    total_ce_oi: int
    total_pe_oi: int
    oi_baseline: Literal["session_open", "partial"]
    updated_ts: int | None


@dataclass(frozen=True)
class ChainSnapshotMinute:
    """The chain at a minute's close; the last `HISTORY_MINUTES` are kept in
    `ChainState.history` for the OI and premium indicators."""

    minute_ts: int
    atm: float
    pcr: float | None
    max_pain: float | None
    spot: float | None = None
    atm_ce_ltp: float | None = None
    atm_pe_ltp: float | None = None
    atm_iv: float | None = None  # mean of ATM CE and PE IV, percent
    # the call's and the put's price of every other strike in the chain, by strike
    ltps: Mapping[float, tuple[float | None, float | None]] = field(default_factory=dict)

    def premiums(self, strike: float) -> tuple[float | None, float | None]:
        """The call's and the put's price of `strike` at this minute's close; None for a side
        that had not traded, and for a strike the chain did not hold."""
        if strike == self.atm:
            return self.atm_ce_ltp, self.atm_pe_ltp
        return self.ltps.get(strike, (None, None))


@dataclass
class ChainState:
    """One index's chain over the strike window, rows ascending by strike. `oi_baseline` is
    "partial" while some leg's opening OI is only the first value seen after a late start,
    not the previous close from the snapshot (`apply_baseline`)."""

    index: str
    expiry: date
    step: float
    rows: dict[float, StrikeRow] = field(default_factory=dict)
    atm: float = 0.0
    spot: float | None = None
    history: deque[ChainSnapshotMinute] = field(
        default_factory=lambda: deque(maxlen=HISTORY_MINUTES)
    )
    oi_baseline: Literal["session_open", "partial"] = "session_open"
    updated_ts: int | None = None
    # the options expiry after this one, which the page can show instead; set by the
    # manager on the current chain only
    next_expiry: date | None = None
    _by_key: dict[str, tuple[float, str]] = field(default_factory=dict, repr=False)

    # -- construction / window changes -----------------------------------

    @classmethod
    def from_resolved(cls, r: ResolvedIndex) -> ChainState:
        c = cls(index=r.index, expiry=r.options_expiry, step=r.strike_step, atm=r.atm)
        c.set_window(r)
        return c

    def set_window(self, r: ResolvedIndex) -> None:
        """Adopt a (re-centred) strike window, keeping state for strikes that remain."""
        keep: dict[float, StrikeRow] = {}
        for pair in r.strikes:
            row = self.rows.get(pair.strike)
            if row is None:
                row = StrikeRow(
                    strike=pair.strike,
                    ce=LegState(pair.ce.instrument_key),
                    pe=LegState(pair.pe.instrument_key),
                )
            keep[pair.strike] = row
        self.rows = dict(sorted(keep.items()))
        self._by_key = {}
        for row in self.rows.values():
            self._by_key[row.ce.key] = (row.strike, "ce")
            self._by_key[row.pe.key] = (row.strike, "pe")
        self.atm = r.atm

    def keys(self) -> list[str]:
        return list(self._by_key)

    @property
    def key_set(self) -> dict[str, tuple[float, str]]:
        return self._by_key

    # -- ticks -----------------------------------------------------------

    def apply(self, t: Tick) -> bool:
        """Apply an option tick. Returns False if the key is not in this chain."""
        hit = self._by_key.get(t.key)
        if hit is None:
            return False
        strike, side = hit
        row = self.rows[strike]
        (row.ce if side == "ce" else row.pe).apply(t)
        self.updated_ts = t.ts
        return True

    def set_baseline(self, key: str, oi_open: int, oi_now: int | None = None) -> None:
        """Opening OI from a chain snapshot; it replaces "first value seen"."""
        hit = self._by_key.get(key)
        if hit is None:
            return
        strike, side = hit
        row = self.rows[strike]
        leg = row.ce if side == "ce" else row.pe
        leg.oi_open = oi_open
        leg.baselined = True
        if leg.oi is None and oi_now is not None:
            leg.oi = oi_now

    def all_baselined(self) -> bool:
        return all(r.ce.baselined and r.pe.baselined for r in self.rows.values())

    def set_spot(self, spot: float) -> None:
        self.spot = spot

    def close_minute(self, minute_ts: int) -> ChainSnapshotMinute:
        """Close the minute on every leg, then record the chain's summary at `minute_ts` in
        `history` and return it. ATM IV is the mean of the sides that have one."""
        for row in self.rows.values():
            row.ce.close_minute()
            row.pe.close_minute()
        atm_row = self.rows.get(self.atm)
        sides = (atm_row.ce, atm_row.pe) if atm_row else ()
        ivs = [leg.iv_pct for leg in sides if leg.iv_pct is not None]
        snap = ChainSnapshotMinute(
            minute_ts,
            self.atm,
            self.pcr(),
            self.max_pain(),
            spot=self.spot,
            atm_ce_ltp=atm_row.ce.ltp if atm_row else None,
            atm_pe_ltp=atm_row.pe.ltp if atm_row else None,
            atm_iv=sum(ivs) / len(ivs) if ivs else None,
            ltps={s: (r.ce.ltp, r.pe.ltp) for s, r in self.rows.items() if s != self.atm},
        )
        self.history.append(snap)
        return snap

    # -- derived values --------------------------------------------------

    def strikes_within(self, n: int) -> list[StrikeRow]:
        lo, hi = self.atm - n * self.step, self.atm + n * self.step
        return [r for s, r in self.rows.items() if lo - 1e-9 <= s <= hi + 1e-9]

    def pcr(self, strike_range: int = 5) -> float | None:
        rows = self.strikes_within(strike_range)
        ce = sum(r.ce.oi or 0 for r in rows)
        pe = sum(r.pe.oi or 0 for r in rows)
        return None if ce == 0 else round(pe / ce, 3)

    def max_pain(self) -> float | None:
        """Strike at which total option-buyer payout is lowest."""
        rows = [r for r in self.rows.values() if r.ce.oi is not None or r.pe.oi is not None]
        if not rows:
            return None
        best: tuple[float, float] | None = None
        for cand in rows:
            k = cand.strike
            payout = 0.0
            for r in rows:
                payout += (r.ce.oi or 0) * max(0.0, k - r.strike)
                payout += (r.pe.oi or 0) * max(0.0, r.strike - k)
            if best is None or payout < best[1]:
                best = (k, payout)
        return best[0] if best else None

    def derived(self) -> ChainDerived:
        """The headline numbers as of the last tick, not the last minute close."""
        return ChainDerived(
            atm=self.atm,
            pcr=self.pcr(),
            max_pain=self.max_pain(),
            total_ce_oi=sum(r.ce.oi or 0 for r in self.rows.values()),
            total_pe_oi=sum(r.pe.oi or 0 for r in self.rows.values()),
            oi_baseline=self.oi_baseline,
            updated_ts=self.updated_ts,
        )

    def max_abs_oi_chg(self) -> int:
        return max(
            (abs(v) for r in self.rows.values() for v in (r.ce.oi_chg_open, r.pe.oi_chg_open) if v),
            default=0,
        )


def apply_baseline(
    chain: ChainState, snaps: Mapping[str, OptionSnapshot], *, only: set[str] | None = None
) -> int:
    """Set opening OI on the chain's legs from a snapshot. Returns how many legs were set.

    The chain is marked `session_open` only when every leg in the window has a baseline.
    """
    done = 0
    for key in chain.key_set:
        if only is not None and key not in only:
            continue
        snap = snaps.get(key)
        if snap is None or snap.prev_oi is None:
            continue
        chain.set_baseline(key, snap.prev_oi, snap.oi)
        done += 1
    chain.oi_baseline = "session_open" if chain.all_baselined() else "partial"
    return done
