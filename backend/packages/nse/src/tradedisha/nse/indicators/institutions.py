"""What FIIs and DIIs did on the previous trading day, as two votes for NIFTY. Spec §20.5.

FIIs are read on their index futures: what they bought less what they sold, as a share of
the contracts they hold. Their position is not used: it has been net short on every day
since April 2026, so it would say the same thing each day, and it jumps at a monthly expiry.

DIIs are read on shares, all the broker has for them: their net buying as a share of what
they dealt, against its own usual. They are net buyers on four days in five, so the plain
figure would be a standing bullish vote.

FII dealing in shares is shown with their vote and never scored: DIIs mostly buy what FIIs
sell, so the two would cancel.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

from tradedisha.core.indicators import IndicatorResult, clamp
from tradedisha.core.market.institutions import InstitutionDay
from tradedisha.nse.parameters import NiftyMacro

FII = "fii_activity"
DII = "dii_activity"


@dataclass(frozen=True)
class InstitutionSnapshot:
    """The figures of `day`, the trading day before the one they are read on; None for those
    not published yet."""

    day: date
    fii_futures: InstitutionDay | None
    fii_cash: InstitutionDay | None
    dii_cash: InstitutionDay | None
    dii_usual_pct: float | None  # DIIs' average net % of turnover on the days before `day`

    @property
    def whole(self) -> bool:
        return None not in (self.fii_futures, self.fii_cash, self.dii_cash)


def _missing(name: str, who: str, snap: InstitutionSnapshot | None) -> IndicatorResult:
    when = f" for {snap.day:%d/%m/%Y}" if snap is not None else ""
    return IndicatorResult(name, "macro", 0.0, f"{who}s: no figures{when} yet", "warming")


def _did(net: float) -> str:
    return "bought" if net >= 0 else "sold"


def _shares(d: InstitutionDay) -> str:
    return f"{_did(d.net)} ₹{abs(d.net):,.0f} cr of shares net"


def _sign(direction: Literal["follow", "fade"]) -> float:
    return 1.0 if direction == "follow" else -1.0


def fii_activity(snap: InstitutionSnapshot | None, p: NiftyMacro) -> IndicatorResult:
    """`dir * clamp(net % of the contracts held / full)`."""
    if snap is None or snap.fii_futures is None or snap.fii_futures.held <= 0:
        return _missing(FII, "FII", snap)
    fut = snap.fii_futures
    pct = fut.net / fut.held * 100
    value = {"net_contracts": fut.net, "net_pct": pct}
    note = f"FIIs {_did(fut.net)} {abs(fut.net):,.0f} index futures net ({pct:+.1f}% of held)"
    if snap.fii_cash is not None:
        value["cash_net_cr"] = snap.fii_cash.net
        note += f", {_shares(snap.fii_cash)}"
    score = _sign(p.fii_direction) * clamp(pct / p.fii_full_pct)
    return IndicatorResult(FII, "macro", score, f"{note}, on {snap.day:%d/%m/%Y}", value=value)


def dii_activity(snap: InstitutionSnapshot | None, p: NiftyMacro) -> IndicatorResult:
    """`dir * clamp((net % of turnover - its usual) / full)`."""
    pct = snap.dii_cash.net_pct_of_turnover if snap is not None and snap.dii_cash else None
    if snap is None or snap.dii_cash is None or pct is None:
        return _missing(DII, "DII", snap)
    value = {"cash_net_cr": snap.dii_cash.net, "net_pct": pct}
    note = f"DIIs {_shares(snap.dii_cash)} ({pct:+.1f}% of turnover"
    day = f"on {snap.day:%d/%m/%Y}"
    usual = snap.dii_usual_pct
    if usual is None:
        note = f"{note}; too few days to know the usual), {day}"
        return IndicatorResult(DII, "macro", 0.0, note, "warming", value)
    value["usual_pct"] = usual
    score = _sign(p.dii_direction) * clamp((pct - usual) / p.dii_full_pct)
    note = f"{note}, usually {usual:+.1f}%), {day}"
    return IndicatorResult(DII, "macro", score, note, value=value)
