"""One market's outages (spec §4): when its feed goes quiet in its hours and when it is back,
by the half-second timer, and a silence only the next tick shows. The market here is made up:
the watch names none."""

from __future__ import annotations

from pathlib import Path

import pytest

from tradedisha.core.market.gap_watch import GapEvents, GapWatch
from tradedisha.core.store.db import connect
from tradedisha.core.store.feed_events import FeedEventLog

T = 1_796_978_000_000
AGE = 5_000
EVENTS = GapEvents("alpha", start="alpha_down", end="alpha_up", late="alpha_late")


class Market:
    """A watch over a clock, a connection and hours the test sets."""

    def __init__(self, tmp_path: Path) -> None:
        self.now = T
        self.connected = True
        self.open = True
        self.started = 0
        self.ended: list[tuple[int, int]] = []
        self._log = FeedEventLog(connect(tmp_path / "t.sqlite"), "one")
        self.watch = GapWatch(
            EVENTS,
            self._log,
            now_ms=lambda: self.now,
            max_age_ms=lambda: AGE,
            connected=lambda: self.connected,
            expecting=lambda: self.open,
            on_start=self._on_start,
            on_end=lambda start, end: self.ended.append((start, end)),
        )

    def _on_start(self) -> None:
        self.started += 1

    def tick(self, at: int) -> None:
        """A tick the timer sees at once."""
        self.now = at
        self.watch.note_tick(at)
        self.watch.track()

    def wait(self, until: int) -> None:
        """The timer's passes up to `until`, every half second."""
        while self.now < until:
            self.now = min(self.now + 500, until)
            self.watch.track()

    def events(self) -> list[tuple[str, str, str]]:
        return [(r.kind, r.detail, r.source) for r in self._log.recent(50)]


@pytest.fixture
def m(tmp_path: Path) -> Market:
    return Market(tmp_path)


def test_a_feed_that_never_ticked_is_no_outage(m: Market) -> None:
    m.wait(T + 60_000)
    assert (m.watch.fresh(), m.watch.since, m.events(), m.started) == (False, None, [], 0)


def test_ticks_within_the_age_are_fresh(m: Market) -> None:
    m.tick(T)
    m.wait(T + AGE)
    assert (m.watch.fresh(), m.watch.since, m.events()) == (True, None, [])


def test_a_silence_is_logged_from_its_last_tick_until_the_feed_is_back(m: Market) -> None:
    m.tick(T)
    m.wait(T + 20_000)
    assert (m.watch.fresh(), m.watch.since, m.started) == (False, T, 1)
    assert m.events() == [("alpha_down", f"last_tick_ts={T}", "alpha")]

    m.tick(T + 20_300)
    assert (m.watch.fresh(), m.watch.since) == (True, None)
    assert m.watch.last_gap == (T, T + 20_300)
    assert m.events()[-1] == ("alpha_up", "gap_ms=20300", "alpha")
    assert (m.started, m.ended) == (1, [(T, T + 20_300)])


def test_a_dropped_connection_is_a_silence_at_once(m: Market) -> None:
    m.tick(T)
    m.connected = False
    m.wait(T + 500)
    assert (m.watch.fresh(), m.watch.since) == (False, T)
    m.connected = True
    m.wait(T + 1_000)  # the last tick is still young enough
    assert (m.watch.fresh(), m.watch.since, m.ended) == (True, None, [(T, T + 1_000)])


def test_a_silence_ends_with_the_market(m: Market) -> None:
    m.tick(T)
    m.wait(T + 20_000)
    m.open = False
    m.wait(T + 21_000)
    assert m.watch.since is None
    assert m.events()[-1] == ("alpha_up", "market_closed", "alpha")
    assert m.ended == []  # nothing to put back: the feed never returned


def test_quiet_after_the_close_is_no_outage_and_nor_is_the_next_open_before_a_tick(
    m: Market,
) -> None:
    m.tick(T)
    m.open = False
    m.wait(T + 60_000)
    m.open = True  # the next session, before its first tick
    m.wait(T + 120_000)
    assert (m.watch.since, m.events(), m.started) == (None, [], 0)


def test_a_silence_the_timer_missed_is_seen_on_the_next_tick(m: Market) -> None:
    """A fast replay, or a loop that stalled: no timer pass fell inside the silence."""
    m.watch.note_tick(T)
    m.now = T + 30_000
    m.watch.note_tick(T + 30_000)
    assert m.events() == [("alpha_late", "gap_ms=30000", "alpha")]
    assert m.watch.last_gap == (T, T + 30_000)
    assert (m.started, m.ended, m.watch.since) == (1, [(T, T + 30_000)], None)


def test_the_tick_that_ends_a_silence_the_timer_saw_is_not_a_second_one(m: Market) -> None:
    m.tick(T)
    m.wait(T + 20_000)
    m.tick(T + 20_300)
    assert [kind for kind, _, _ in m.events()] == ["alpha_down", "alpha_up"]
    assert m.started == 1


def test_ticks_far_apart_out_of_hours_are_no_outage(m: Market) -> None:
    m.open = False
    m.watch.note_tick(T)
    m.watch.note_tick(T + 30_000)
    assert (m.events(), m.started, m.ended) == ([], 0, [])


def test_the_first_tick_of_the_hours_after_one_from_before_them_is_no_outage(m: Market) -> None:
    """A broker sends each contract's last price when it is subscribed, before the market
    opens; the first trade comes minutes later, and nothing was missed between them."""
    m.open = False
    m.tick(T)  # the price as it stood, before the hours
    m.wait(T + 600_000)
    m.open = True
    m.tick(T + 900_000)  # the day's first trade
    assert (m.events(), m.started, m.ended, m.watch.last_gap) == ([], 0, [], None)
    assert m.watch.fresh()


def test_the_first_tick_of_the_hours_after_yesterdays_last_is_no_outage(m: Market) -> None:
    """With no timer pass between: a replay that runs flat out from one day into the next."""
    m.watch.note_tick(T)  # the last of yesterday's hours
    m.open = False
    m.watch.note_tick(T + 60_000)  # after the close
    m.open = True
    m.watch.note_tick(T + 900_000)
    assert (m.events(), m.started, m.ended) == ([], 0, [])


@pytest.mark.parametrize("apart", [1, AGE])
def test_ticks_no_further_apart_than_the_age_are_no_outage(m: Market, apart: int) -> None:
    m.watch.note_tick(T)
    m.watch.note_tick(T + apart)
    assert (m.events(), m.watch.last_tick_ts) == ([], T + apart)


def test_an_older_tick_does_not_move_the_last_one_back(m: Market) -> None:
    m.watch.note_tick(T + 1_000)
    m.watch.note_tick(T)
    assert m.watch.last_tick_ts == T + 1_000
