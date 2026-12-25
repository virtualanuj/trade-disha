"""Minute history of a contract, for research: the candle, the error a source raises
(besides `core:connections/sources.py:LoginNeededError`), and the `HistorySource` a connector
implements (Upstox's is `upstox:feed/history.py`).

Research reads history only through this interface: never a broker's URL or its token.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol


class HistoryError(RuntimeError):
    """A request the source refused; names the contract and the status, never a token."""


@dataclass(frozen=True)
class HistCandle:
    """A 1-minute candle pulled from a broker's history, for the research tools."""

    key: str
    minute_ts: int  # the minute's start, epoch ms
    o: float
    h: float
    l: float  # noqa: E741 - the candle's low, as everywhere else
    c: float
    v: int  # traded in the minute (0 for an index)
    oi: int | None  # open interest at the minute's end; None for an index


class HistorySource(Protocol):
    """1-minute candles of one contract from `frm` to `to`, oldest first; `expiry` is a
    contract's expiry, so one that expired before `today` can still be read. `requests`
    counts the calls made to the broker, for the pull's report."""

    requests: int

    def candles(
        self, key: str, frm: date, to: date, *, today: date, expiry: date | None = None
    ) -> list[HistCandle]: ...
