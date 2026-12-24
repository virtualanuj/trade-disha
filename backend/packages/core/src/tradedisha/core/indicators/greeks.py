"""Black-Scholes helpers used when the feed does not supply Greeks (spec §19.2), and Black-76
for MCX options, which are written on a future."""

from __future__ import annotations

import math

SECONDS_PER_YEAR = 365.0 * 24 * 3600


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
