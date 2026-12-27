"""The daily disclaimer's record (spec §10.5)."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from tradedisha.core import disclaimer as module
from tradedisha.core.clock import IST, ist_to_ms
from tradedisha.core.disclaimer import Disclaimer
from tradedisha.core.store.db import connect


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    return connect(tmp_path / "db.sqlite", [])


def _at(monkeypatch: pytest.MonkeyPatch, y: int, mo: int, d: int, h: int, mi: int) -> None:
    ms = ist_to_ms(datetime(y, mo, d, h, mi, tzinfo=IST))
    monkeypatch.setattr(module, "epoch_ms_now", lambda: ms)


def _rows(conn: sqlite3.Connection) -> list[tuple[object, ...]]:
    sql = "SELECT day, app, via, text FROM disclaimer_acceptances ORDER BY id"
    return [tuple(r) for r in conn.execute(sql)]


def test_a_day_is_accepted_until_midnight_ist(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    d = Disclaimer(conn, "nse")
    _at(monkeypatch, 2026, 12, 25, 0, 5)  # still the 24th in UTC
    assert not d.accepted()
    d.accept("web")
    assert d.accepted()
    _at(monkeypatch, 2026, 12, 25, 23, 59)
    assert d.accepted()
    _at(monkeypatch, 2026, 12, 26, 0, 0)
    assert not d.accepted()


def test_the_record_holds_the_wording_and_a_second_acceptance_adds_nothing(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _at(monkeypatch, 2026, 12, 25, 9, 0)
    Disclaimer(conn, "nse").accept("web")
    Disclaimer(conn, "bullion").accept("cli")  # another app on the same database
    assert _rows(conn) == [("2026-12-25", "nse", "web", module.TEXT)]
    assert module.INTRO in module.TEXT
    assert all(title in module.TEXT and text in module.TEXT for title, text in module.POINTS)


def test_new_wording_is_asked_again_the_same_day(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    d = Disclaimer(conn, "nse")
    d.accept("web")
    monkeypatch.setattr(module, "TEXT", "other words")
    assert not d.accepted()
    d.accept("web")
    assert d.accepted()
    assert len(_rows(conn)) == 2
