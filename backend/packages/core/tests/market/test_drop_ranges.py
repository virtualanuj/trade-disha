"""The time ranges a replay withholds (`TRADEDISHA_REPLAY_DROP`)."""

from datetime import date
from functools import partial

from tradedisha.core.market.session import parse_drop_ranges
from tradedisha.testsupport.clock import ist_ms

DAY = date(2026, 11, 12)


at = partial(ist_ms, DAY)


def test_drop_ranges_are_read_as_ist_times_on_the_replay_day() -> None:
    assert parse_drop_ranges(["10:01:00-10:01:30", "11:00-11:05"], DAY) == [
        (at(10, 1), at(10, 1, 30)),
        (at(11, 0), at(11, 5)),
    ]
