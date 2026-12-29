"""The trader's watchlists as they are kept (spec §32.8)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from tradedisha.core.store.db import connect
from tradedisha.shares.store import SCHEMA
from tradedisha.shares.store.watchlists import Watched, WatchlistError, WatchlistStore

TCS, INFY = Watched("NSE_EQ|INE467B01029", "TCS"), Watched("NSE_EQ|INE009A01021", "INFY")


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    c = connect(tmp_path / "books.sqlite", [SCHEMA])
    yield c
    c.close()


def test_a_list_keeps_its_shares_in_the_order_added(conn: sqlite3.Connection) -> None:
    lists = WatchlistStore(conn)
    swing = lists.create("Swing").id
    lists.add(swing, TCS)
    lists.add(swing, INFY)
    lists.add(swing, TCS)  # twice is once, in its first place
    (held,) = lists.all()
    assert (held.name, held.shares) == ("Swing", (TCS, INFY))
    lists.remove(swing, "TCS")
    assert lists.get(swing) == type(held)(swing, "Swing", (INFY,))
    assert lists.get(swing + 1) is None


def test_a_share_is_taken_off_every_list_by_its_symbol(conn: sqlite3.Connection) -> None:
    lists = WatchlistStore(conn)
    a, b = lists.create("A").id, lists.create("B").id
    lists.add(a, TCS)
    lists.add(b, Watched("NSE_EQ|INE467B01000", "TCS"))  # under an older key
    lists.add(b, INFY)
    lists.remove(None, "TCS")
    assert [w.shares for w in lists.all()] == [(), (INFY,)]


def test_a_deleted_list_takes_its_shares_with_it(conn: sqlite3.Connection) -> None:
    lists = WatchlistStore(conn)
    a, b = lists.create("A").id, lists.create("B").id
    lists.add(a, TCS)
    lists.add(b, INFY)
    lists.delete(a)
    assert [(w.name, w.shares) for w in lists.all()] == [("B", (INFY,))]
    assert conn.execute("SELECT COUNT(*) FROM share_watchlist_shares").fetchone()[0] == 1


def test_lists_are_moved_among_themselves(conn: sqlite3.Connection) -> None:
    lists = WatchlistStore(conn)
    a, b, c = (lists.create(n).id for n in "ABC")
    lists.move(a, 9)  # past the end is the end
    assert [w.id for w in lists.all()] == [b, c, a]
    lists.move(a, 1)
    assert [w.id for w in lists.all()] == [b, a, c]
    assert lists.create("D").id == lists.all()[-1].id  # a new one goes last


def test_a_name_is_trimmed_and_must_be_its_own(conn: sqlite3.Connection) -> None:
    lists = WatchlistStore(conn)
    assert lists.create("  Long   term ").name == "Long term"
    with pytest.raises(WatchlistError, match="named long term already"):
        lists.create("long term")
    with pytest.raises(WatchlistError, match="needs a name"):
        lists.create(" ")


def test_the_shares_added_before_there_were_lists_become_the_first(
    conn: sqlite3.Connection,
) -> None:
    """`share_picks` held them: the migration makes them "My list", in the order added."""
    conn.executemany(
        "INSERT INTO share_picks (key, symbol, added_ts) VALUES (?, ?, ?)",
        [(INFY.key, "INFY", 2), (TCS.key, "TCS", 1)],
    )
    conn.executescript((SCHEMA.files / "004_watchlists.sql").read_text())
    (mine,) = WatchlistStore(conn).all()
    assert (mine.name, mine.shares) == ("My list", (TCS, INFY))
    conn.executescript((SCHEMA.files / "004_watchlists.sql").read_text())
    assert len(WatchlistStore(conn).all()) == 1  # nothing the second time
