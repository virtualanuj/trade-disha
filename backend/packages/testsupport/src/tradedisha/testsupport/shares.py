"""The shares market in tests (needs `tradedisha.shares`)."""

from __future__ import annotations

from tradedisha.core.market.session import Session
from tradedisha.shares.market.part import SharesMarket
from tradedisha.testsupport.app import wait_until


def shares_of(session: Session) -> SharesMarket:
    """A session's shares market, which the test's app must have."""
    part = SharesMarket.of(session)
    assert part is not None, "the app has no shares market"
    return part


def wait_for_books(session: Session) -> None:
    """Until every share on the list has a price, a book and its circuit limits."""
    part = shares_of(session)
    wait_until(
        lambda: (
            part.tracker is not None
            and all(x.ts and x.depth and x.upper_circuit for x in part.tracker.states.values())
        )
    )
