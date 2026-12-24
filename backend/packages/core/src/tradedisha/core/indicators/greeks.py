"""Black-Scholes helpers used when the feed does not supply Greeks (spec §19.2), and Black-76
for MCX options, which are written on a future."""

from __future__ import annotations

import math
from dataclasses import dataclass

SECONDS_PER_YEAR = 365.0 * 24 * 3600
MINUTES_PER_DAY = 24 * 60


def iv_percent(iv: float | None) -> float | None:
    """The feed's IV in percent: Upstox sends it as a fraction (0.22 for 22 %). None when
    it sent none (0 means none)."""
    return iv * 100 if iv is not None and iv > 0 else None


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_delta(
    spot: float, strike: float, t_years: float, iv_pct: float, rate: float, *, call: bool
) -> float:
    """Delta of a European option; `iv_pct` is annualised volatility in percent."""
    if spot <= 0 or strike <= 0:
        return 0.0
    if t_years <= 0 or iv_pct <= 0:
        intrinsic = spot > strike if call else spot < strike
        return (1.0 if call else -1.0) if intrinsic else 0.0
    sigma = iv_pct / 100.0
    d1 = (math.log(spot / strike) + (rate + 0.5 * sigma * sigma) * t_years) / (
        sigma * math.sqrt(t_years)
    )
    return norm_cdf(d1) if call else norm_cdf(d1) - 1.0


def years_between_ms(now_ms: int, expiry_ms: int) -> float:
    return max(0.0, (expiry_ms - now_ms) / 1000.0 / SECONDS_PER_YEAR)


# -- a move of the underlying, and time, as premium (spec §21.5) ----------------


def premium_move(delta: float, gamma: float, points: float) -> float:
    """What a bought option gains when its underlying moves `points` its way, or loses (a
    negative answer) when it moves against it: |delta| a point, itself changing by `gamma` a
    point, but never past 1 or below 0."""
    d, g = min(abs(delta), 1.0), max(gamma, 0.0)
    if g == 0:
        return d * points
    if points >= 0:
        bending = min(points, (1.0 - d) / g)  # past this delta is 1, a rupee a point
        return d * bending + 0.5 * g * bending * bending + (points - bending)
    bending = min(-points, d / g)  # past this delta is 0 and nothing more is lost
    return -(d * bending - 0.5 * g * bending * bending)


def time_decay(theta: float, minutes: float) -> float:
    """The rupees a unit loses to time in `minutes`; `theta` is ₹ a calendar day, negative."""
    return max(-theta, 0.0) * minutes / MINUTES_PER_DAY


# -- Black-76: options on a future (MCX) ---------------------------------------

IV_LOW_PCT = 0.1
IV_HIGH_PCT = 300.0
IV_TOLERANCE_PCT = 0.01
IV_MAX_STEPS = 100


def black76_price(
    future: float, strike: float, t_years: float, iv_pct: float, *, call: bool
) -> float:
    """The premium of a European option on a future, undiscounted: MCX options settle
    into the future, and a few weeks' discounting is noise next to the spread."""
    intrinsic = max(future - strike, 0.0) if call else max(strike - future, 0.0)
    if future <= 0 or strike <= 0 or t_years <= 0 or iv_pct <= 0:
        return intrinsic
    sd = iv_pct / 100.0 * math.sqrt(t_years)
    d1 = (math.log(future / strike) + 0.5 * sd * sd) / sd
    d2 = d1 - sd
    if call:
        return future * norm_cdf(d1) - strike * norm_cdf(d2)
    return strike * norm_cdf(-d2) - future * norm_cdf(-d1)


@dataclass(frozen=True, slots=True)
class Greeks:
    """An option's sensitivities in the feed's units, for one unit of it (spec §19.2)."""

    delta: float  # per point of the underlying
    gamma: float  # delta's change per point
    theta: float  # ₹ a calendar day
    vega: float  # ₹ per point of IV
    rho: float  # ₹ per percentage point of the interest rate


def black76_greeks(
    future: float, strike: float, t_years: float, iv_pct: float, *, call: bool
) -> Greeks | None:
    """The greeks of `black76_price`; None without a price, time or volatility. Rho is that of
    an option on a spot at a rate of 0, as the feed has it on MCX's too."""
    if future <= 0 or strike <= 0 or t_years <= 0 or iv_pct <= 0:
        return None
    root_t = math.sqrt(t_years)
    sd = iv_pct / 100.0 * root_t
    d1 = math.log(future / strike) / sd + 0.5 * sd
    density = math.exp(-0.5 * d1 * d1) / math.sqrt(2.0 * math.pi)
    sign = 1.0 if call else -1.0
    return Greeks(
        delta=sign * norm_cdf(sign * d1),
        gamma=density / (future * sd),
        theta=-future * density * iv_pct / 100.0 / (2.0 * root_t) / 365.0,
        vega=future * density * root_t / 100.0,
        rho=sign * strike * t_years * norm_cdf(sign * (d1 - sd)) / 100.0,
    )


def black76_iv(
    premium: float, future: float, strike: float, t_years: float, *, call: bool
) -> float | None:
    """The volatility, in percent, that prices `premium`; None where none fits: a premium
    at or below intrinsic, beyond what 300% explains, expired, or a missing price."""
    if premium <= 0 or future <= 0 or strike <= 0 or t_years <= 0:
        return None
    lo, hi = IV_LOW_PCT, IV_HIGH_PCT
    if not black76_price(future, strike, t_years, lo, call=call) < premium:
        return None
    if premium > black76_price(future, strike, t_years, hi, call=call):
        return None
    for _ in range(IV_MAX_STEPS):
        mid = (lo + hi) / 2
        if black76_price(future, strike, t_years, mid, call=call) < premium:
            lo = mid
        else:
            hi = mid
        if hi - lo < IV_TOLERANCE_PCT:
            break
    return (lo + hi) / 2
