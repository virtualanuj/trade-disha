"""Premium-behaviour group: CE vs PE momentum, IV change, premium confirmation. Spec §20.3.

All three read the chain's per-minute history. The two that measure a premium's change follow
one strike, the one at the money now, across the window: at the money moves with the spot, and
the next strike's call costs less by about half the step, which is no fall in premium.
"""

from __future__ import annotations

from tradedisha.core.indicators import IndicatorResult, clamp, warming
from tradedisha.core.indicators.series import roc_pct
from tradedisha.nse.market.chain import ChainSnapshotMinute, ChainState
from tradedisha.nse.parameters import Premium


def _changes(now: ChainSnapshotMinute, then: ChainSnapshotMinute) -> tuple[float, float] | None:
    """The % change of the call and of the put of the strike at the money now, since `then`;
    None while either had no price at either end."""
    ce, pe = now.premiums(now.atm)
    ce_then, pe_then = then.premiums(now.atm)
    roc_ce, roc_pe = roc_pct(ce, ce_then), roc_pct(pe, pe_then)
    return None if roc_ce is None or roc_pe is None else (roc_ce, roc_pe)


def premium_momentum(chain: ChainState, p: Premium) -> IndicatorResult:
    """ATM call % change minus put % change over `premium_roc_minutes`; calls ahead is bullish."""
    hist = list(chain.history)
    need = p.premium_roc_minutes + 1
    if len(hist) < need:
        return warming("premium_momentum", "premium", need, len(hist))
    changes = _changes(hist[-1], hist[-need])
    if changes is None:
        return warming("premium_momentum", "premium", need, 0)
    roc_ce, roc_pe = changes
    spread = roc_ce - roc_pe
    score = clamp(spread / p.premium_roc_full_spread)
    return IndicatorResult(
        "premium_momentum",
        "premium",
        score,
        f"ATM CE {roc_ce:+.1f}% vs PE {roc_pe:+.1f}% over {p.premium_roc_minutes}m",
        value={"roc_ce": roc_ce, "roc_pe": roc_pe, "spread": spread},
    )


def iv_change(chain: ChainState, p: Premium) -> IndicatorResult:
    """Rising ATM IV backs the spot move's direction; falling IV or a flat spot votes 0."""
    hist = list(chain.history)
    need = p.iv_change_minutes + 1
    if len(hist) < need:
        return warming("iv_change", "premium", need, len(hist))
    now, then = hist[-1], hist[-need]
    if now.atm_iv is None or then.atm_iv is None or now.spot is None or then.spot is None:
        return warming("iv_change", "premium", need, 0)
    d_iv = now.atm_iv - then.atm_iv
    d_spot = now.spot - then.spot
    sign = 1.0 if d_spot > 0 else -1.0 if d_spot < 0 else 0.0
    score = sign * clamp(d_iv / p.iv_full_change, 0.0, 1.0)
    iv_dir = "rising" if d_iv > 0 else "falling" if d_iv < 0 else "flat"
    spot_dir = "up" if d_spot > 0 else "down" if d_spot < 0 else "flat"
    return IndicatorResult(
        "iv_change",
        "premium",
        score,
        f"IV {iv_dir} {abs(d_iv):.1f}pts with spot {spot_dir} over {p.iv_change_minutes}m",
        value={"d_iv": d_iv, "d_spot": d_spot},
    )


def premium_confirmation(chain: ChainState, p: Premium) -> IndicatorResult:
    """Whether the move's own leg (calls on an up-move, puts on a down-move) rose with spot.

    Agreement votes with the move; a lagging leg votes `divergence_score` against it.
    """
    hist = list(chain.history)
    need = p.confirmation_minutes + 1
    if len(hist) < need:
        return warming("premium_confirmation", "premium", need, len(hist))
    now, then = hist[-1], hist[-need]
    if now.spot is None or then.spot is None:
        return warming("premium_confirmation", "premium", need, 0)
    d_spot = now.spot - then.spot
    changes = _changes(now, then)
    if changes is None:
        return warming("premium_confirmation", "premium", need, 0)
    roc_ce, roc_pe = changes
    if d_spot == 0:
        return IndicatorResult(
            "premium_confirmation", "premium", 0.0, "spot flat; nothing to confirm", value={}
        )
    # the leg must rise, and by at least as much as the other leg fell
    if d_spot > 0:
        agrees = roc_ce > 0 and roc_ce >= -roc_pe
        score = clamp(roc_ce / p.confirmation_full_rise) if agrees else p.divergence_score
        note = "calls confirm the up-move" if agrees else "divergence: spot up but calls lag"
    else:
        agrees = roc_pe > 0 and roc_pe >= -roc_ce
        score = -clamp(roc_pe / p.confirmation_full_rise) if agrees else -p.divergence_score
        note = "puts confirm the down-move" if agrees else "divergence: spot down but puts lag"
    return IndicatorResult(
        "premium_confirmation",
        "premium",
        score,
        note,
        value={"d_spot": d_spot, "roc_ce": roc_ce, "roc_pe": roc_pe},
    )
