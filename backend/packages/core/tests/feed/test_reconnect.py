"""The wait between a stream's reconnects, and closing a socket that may already be gone
(spec §6.1)."""

from __future__ import annotations

import logging

import pytest

from tradedisha.core.feed.reconnect import Backoff, close_quietly


def test_the_wait_doubles_up_to_its_cap() -> None:
    backoff = Backoff(cap=8.0)
    assert [backoff.next() for _ in range(6)] == [1.0, 2.0, 4.0, 8.0, 8.0, 8.0]


def test_the_wait_starts_again_once_prices_flow() -> None:
    backoff = Backoff(cap=60.0)
    for _ in range(4):
        backoff.next()
    backoff.reset()
    assert backoff.next() == 1.0
    assert backoff.next() == 2.0


@pytest.mark.parametrize(("start", "cap"), [(0.0, 60.0), (-1.0, 60.0), (2.0, 1.0)])
def test_a_wait_that_could_never_grow_is_refused(start: float, cap: float) -> None:
    with pytest.raises(ValueError, match="backoff"):
        Backoff(start=start, cap=cap)


class _Socket:
    def __init__(self, error: Exception | None = None) -> None:
        self.closed = 0
        self._error = error

    async def close(self) -> None:
        self.closed += 1
        if self._error is not None:
            raise self._error


async def test_a_socket_is_closed() -> None:
    ws = _Socket()
    await close_quietly(ws, "the test")
    assert ws.closed == 1


async def test_a_close_that_fails_is_noted_and_goes_no_further(
    caplog: pytest.LogCaptureFixture,
) -> None:
    ws = _Socket(ConnectionError("already gone"))
    with caplog.at_level(logging.DEBUG, logger="tradedisha.core.feed.reconnect"):
        await close_quietly(ws, "the test")
    assert ws.closed == 1
    assert "closing the test socket: ConnectionError: already gone" in caplog.text
