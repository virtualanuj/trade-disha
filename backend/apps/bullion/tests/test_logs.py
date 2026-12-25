"""The Logs drawer: a bullion feed gap as it shows it."""

import pytest

from tradedisha.core.api.logs import FeedEventOut, feed_events_out
from tradedisha.core.modules import event_kinds
from tradedisha.core.store.feed_events import FeedEventRow

# --- feed events, as the drawer shows them


T = 1_796_978_000_000  # a moment on 11/12/2026


def paired(rows: list[tuple[int, str, str]]) -> list[FeedEventOut]:
    """The rows (oldest first) as the drawer's, by the installed packages' kinds."""
    return feed_events_out([FeedEventRow(*r) for r in rows], event_kinds())


@pytest.mark.parametrize(
    ("end", "ended", "duration"),
    [
        ((T + 100_000, "bullion_gap_end", "market_closed"), "market_closed", 100_000),
        ((T + 100_000, "session_stop", "ticks_written=5"), "app_stopped", 100_000),
        ((T + 100_000, "session_start", "provider=upstox keys=9"), "app_stopped", None),
    ],
)
def test_how_a_bullion_gap_ended(
    end: tuple[int, str, str], ended: str, duration: int | None
) -> None:
    rows = [(T + 10_000, "bullion_gap_start", f"last_tick_ts={T}"), end]
    gap = next(r for r in paired(rows) if r.kind == "gap")
    assert gap.market == "MCX"
    assert gap.ended == ended
    assert gap.from_ms == T
    assert gap.duration_ms == duration
