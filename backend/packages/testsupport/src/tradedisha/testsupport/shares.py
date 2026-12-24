"""The shares market in tests (needs `tradedisha.shares`)."""

from __future__ import annotations

from tradedisha.core.market.session import Session
from tradedisha.shares.market.part import SharesMarket


def shares_of(session: Session) -> SharesMarket:
    """A session's shares market, which the test's app must have."""
    part = SharesMarket.of(session)
    assert part is not None, "the app has no shares market"
    return part
