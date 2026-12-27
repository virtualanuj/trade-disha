"""One-time codes, the users and their sign-in (spec §10.6)."""

from __future__ import annotations

import base64
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from tradedisha.core.clock import IST, ist_to_ms
from tradedisha.core.codes import (
    MAX_WAIT_MS,
    MAX_WRONG,
    STEP_MS,
    WAIT_MS,
    CodeError,
    matching_steps,
    new_secret,
    otpauth_uri,
    totp,
)
from tradedisha.core.store.db import connect
from tradedisha.core.users import NAME_WRONG, USED, WRONG, UserError, Users, clean_name, network

KEY = new_secret()
HOME = "203.0.113.7"


class Clock:
    def __init__(self) -> None:
        self.ms = ist_to_ms(datetime(2026, 12, 25, 9, 0, tzinfo=IST))

    def __call__(self) -> int:
        return self.ms

    def at(self, y: int, mo: int, d: int, h: int, mi: int, s: int = 0) -> None:
        self.ms = ist_to_ms(datetime(y, mo, d, h, mi, s, tzinfo=IST))


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    return connect(tmp_path / "db.sqlite", [])


@pytest.fixture
def users(conn: sqlite3.Connection, clock: Clock) -> Users:
    out = Users(conn, clock)
    out.add("anuj", KEY)
    return out


def code(clock: Clock, secret: str = KEY, steps: int = 0) -> str:
    return totp(secret, clock.ms // STEP_MS + steps)


def wrong(clock: Clock, secret: str = KEY) -> str:
    """A code that none of the steps around now has."""
    return next(c for i in range(9) if not matching_steps(secret, c := f"{i:06d}", clock.ms))


# -- codes ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (59, "287082"),
        (1111111109, "081804"),
        (1111111111, "050471"),
        (1234567890, "005924"),
        (2000000000, "279037"),
        (20000000000, "353130"),
    ],
)
def test_the_codes_are_those_of_rfc_6238(seconds: int, expected: str) -> None:
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert totp(secret, seconds // 30) == expected


def test_a_code_is_taken_one_step_early_or_late(clock: Clock) -> None:
    now = clock.ms // STEP_MS
    for steps in (-1, 0, 1):
        assert now + steps in matching_steps(KEY, code(clock, steps=steps), clock.ms)
    for steps in (-2, 2):
        assert now + steps not in matching_steps(KEY, code(clock, steps=steps), clock.ms)
    spaced = code(clock)
    assert matching_steps(KEY, f" {spaced[:3]} {spaced[3:]} ", clock.ms)
    for bad in ("", "12345", "1234567", "abcdef", "١٢٣٤٥٦"):
        assert matching_steps(KEY, bad, clock.ms) == []


def test_the_qr_codes_address_escapes_the_name() -> None:
    uri = otpauth_uri("A b", KEY)
    assert uri.startswith("otpauth://totp/TradeDisha:A%20b?")
    assert f"secret={KEY}" in uri


# -- signing in ----------------------------------------------------------------------------


def test_signing_in_lasts_until_midnight_ist(users: Users, clock: Clock) -> None:
    done = users.sign_in(" ANUJ ", code(clock), HOME)
    assert done.user.name == "anuj"
    assert users.current(done.token) == done.user
    assert users.current("other") is None
    assert users.current(None) is None
    clock.at(2026, 12, 25, 23, 59, 59)
    assert users.current(done.token) == done.user
    clock.at(2026, 12, 26, 0, 0)
    assert users.current(done.token) is None


def test_a_session_survives_a_restart_and_is_stored_as_a_hash(
    users: Users, conn: sqlite3.Connection, clock: Clock
) -> None:
    done = users.sign_in("anuj", code(clock), HOME)
    assert Users(conn, clock).current(done.token) == done.user
    assert done.token not in str([tuple(r) for r in conn.execute("SELECT * FROM user_sessions")])
    users.sign_out(done.token)
    assert users.current(done.token) is None


def test_a_code_works_once(users: Users, clock: Clock) -> None:
    given = code(clock)
    users.sign_in("anuj", given, HOME)
    with pytest.raises(CodeError, match=USED):
        users.sign_in("anuj", given, HOME)
    clock.ms += STEP_MS
    users.sign_in("anuj", code(clock), HOME)


def test_an_unknown_name_is_answered_as_a_wrong_code(users: Users, clock: Clock) -> None:
    said = []
    for name, place in (("anuj", "198.51.100.1"), ("nobody", "198.51.100.2")):
        for _ in range(MAX_WRONG + 1):
            with pytest.raises(CodeError) as refused:
                users.sign_in(name, wrong(clock), place)
            said.append((str(refused.value), refused.value.wait_ms))
    assert said[: MAX_WRONG + 1] == said[MAX_WRONG + 1 :]
    assert said[0] == (WRONG, None)


# -- guessing ------------------------------------------------------------------------------


def _guess_until_stopped(users: Users, clock: Clock, place: str) -> int:
    """The wait an address is given after its wrong codes."""
    for _ in range(MAX_WRONG):
        with pytest.raises(CodeError) as refused:
            users.sign_in(f"x{clock.ms}", wrong(clock), place)
    assert refused.value.wait_ms is not None
    return refused.value.wait_ms


def test_an_address_waits_longer_each_time_and_others_do_not(users: Users, clock: Clock) -> None:
    waits = []
    for _ in range(12):
        waits.append(_guess_until_stopped(users, clock, HOME))
        with pytest.raises(CodeError):  # a right code too
            users.sign_in("anuj", code(clock), HOME)
        clock.ms += waits[-1]
    assert waits[:3] == [WAIT_MS, 2 * WAIT_MS, 4 * WAIT_MS]
    assert waits[-1] == MAX_WAIT_MS
    users.sign_in("anuj", code(clock), "198.51.100.9")


def test_a_right_code_starts_an_addresss_count_again(users: Users, clock: Clock) -> None:
    for _ in range(3):
        for _ in range(MAX_WRONG - 1):
            with pytest.raises(CodeError, match="do not match"):
                users.sign_in("anuj", wrong(clock), HOME)
        users.sign_in("anuj", code(clock), HOME)
        clock.ms += STEP_MS


def test_a_name_has_so_many_wrong_codes_a_day_from_everywhere(users: Users, clock: Clock) -> None:
    signed_in = users.sign_in("anuj", code(clock), HOME)
    clock.ms += STEP_MS
    for i in range(NAME_WRONG):
        with pytest.raises(CodeError):
            users.sign_in("Anuj", wrong(clock), f"198.51.100.{i}")
    with pytest.raises(CodeError) as refused:
        users.sign_in("anuj", code(clock), HOME)
    assert refused.value.wait_ms == 15 * 3_600_000 - STEP_MS  # from 09:00 to midnight
    assert users.current(signed_in.token) == signed_in.user  # a browser already in stays in
    clock.at(2026, 12, 26, 0, 1)
    users.sign_in("anuj", code(clock), HOME)


def test_an_ipv6_guesser_is_the_whole_64() -> None:
    assert network("2001:db8:1:2:3::4") == network("2001:db8:1:2:ffff::9")
    assert network("2001:db8:1:2::1") != network("2001:db8:1:3::1")
    assert network("testclient") == "testclient"


# -- adding, resetting, removing -------------------------------------------------------------


def test_names_are_plain_and_one_of_each(users: Users) -> None:
    with pytest.raises(UserError, match="already"):
        users.add("ANUJ", new_secret())
    for bad in ("", " ", "-x", "a'b", 'a"b', "a\\b", "a\nb#", "x" * 41):
        with pytest.raises(UserError):
            clean_name(bad)
    assert clean_name("  A.  b-c_1 ") == "A. b-c_1"


def test_a_bad_key_is_refused_and_not_shown(users: Users) -> None:
    for bad in ("", "short", "not base32 at all!", "ABCDEFGH"):
        with pytest.raises(UserError) as refused:
            users.add("other", bad)
        assert not bad or bad not in str(refused.value)


def test_a_new_key_ends_the_old_ones_codes_and_sessions(users: Users, clock: Clock) -> None:
    done, fresh = users.sign_in("anuj", code(clock), HOME), new_secret()
    users.reset("Anuj", fresh)
    assert users.current(done.token) is None
    with pytest.raises(CodeError):
        users.sign_in("anuj", code(clock, steps=1), HOME)
    users.sign_in("anuj", code(clock, fresh), HOME)


def test_removing_ends_access_and_keeps_only_the_name(
    users: Users, conn: sqlite3.Connection, clock: Clock
) -> None:
    users.add("other", new_secret())
    done = users.sign_in("anuj", code(clock), HOME)
    users.remove("anuj")
    assert users.current(done.token) is None
    assert [r.name for r in users.all()] == ["other"]
    assert [tuple(r) for r in conn.execute("SELECT secret FROM users WHERE name='anuj'")] == [("",)]
    with pytest.raises(CodeError):
        users.sign_in("anuj", code(clock, steps=1), HOME)
    with pytest.raises(UserError, match="no user"):
        users.remove("anuj")
    assert users.add("anuj", new_secret()).id != done.user.id  # the same name, a new person


# -- from the settings ---------------------------------------------------------------------


def test_the_settings_users_are_taken_once_each(conn: sqlite3.Connection, clock: Clock) -> None:
    users = Users(conn, clock)
    given = {"anuj": KEY, "other": new_secret()}
    users.seed(given)
    users.remove("other")
    users.seed(given)  # the next start
    assert [r.name for r in users.all()] == ["anuj"]


def test_a_new_key_in_the_settings_replaces_the_users(users: Users, clock: Clock) -> None:
    done, fresh = users.sign_in("anuj", code(clock), HOME), new_secret()
    users.seed({"Anuj": fresh})
    assert users.current(done.token) is None
    users.sign_in("anuj", code(clock, fresh), HOME)


def test_one_bad_key_in_the_settings_takes_none(conn: sqlite3.Connection, clock: Clock) -> None:
    users = Users(conn, clock)
    with pytest.raises(UserError):
        users.seed({"anuj": KEY, "other": "bad"})
    assert users.all() == []
