"""Writes that fail in tests, to see what a failed write leaves behind."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

_VERBS = ("INSERT", "UPDATE", "DELETE")


@contextmanager
def refused_writes(conn: sqlite3.Connection, table: str) -> Iterator[None]:
    """While it lasts, every row added to `table`, changed in it or taken out of it is
    refused, as a full disk would refuse it: the statement raises a `sqlite3.Error`."""
    for verb in _VERBS:
        conn.execute(
            f"CREATE TEMP TRIGGER refuse_{verb.lower()}_{table} BEFORE {verb} ON main.{table}"
            " BEGIN SELECT RAISE(ABORT, 'the write is refused'); END"
        )
    try:
        yield
    finally:
        for verb in _VERBS:
            conn.execute(f"DROP TRIGGER refuse_{verb.lower()}_{table}")
