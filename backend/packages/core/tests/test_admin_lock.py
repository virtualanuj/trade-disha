"""The lock on Admin: codes, their reuse, wrong ones, sessions, and keys side by side."""

import sqlite3

import pytest

from tradedisha.core.admin_lock import (
    IDLE_MS,
    MAX_WAIT_MS,
    STEP_MS,
    WAIT_MS,
    AdminLock,
    UnlockError,
    totp,
)
from tradedisha.core.logs import redact
from tradedisha.core.store.admin_keys import AdminKeyError, new_secret
from tradedisha.core.store.db import connect

RFC_KEY = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890"


class Clock:
    def __init__(self) -> None:
        self.ms = 1_800_000_000_000

    def __call__(self) -> int:
        return self.ms


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def lock(clock: Clock) -> AdminLock:
    return AdminLock(connect(":memory:", []), clock)


def _code(lock: AdminLock, clock: Clock, key: int = 0, steps: int = 0) -> str:
    return totp(lock.keys.all()[key].secret, clock.ms // STEP_MS + steps)


def _wrong(lock: AdminLock, clock: Clock) -> str:
    near = {_code(lock, clock, k, s) for k in range(len(lock.keys.all())) for s in (-1, 0, 1)}
    return next(c for c in ("000000", "111111", "222222", "333333") if c not in near)


@pytest.mark.parametrize(
    ("seconds", "code"),
    [
        (59, "287082"),
        (1111111109, "081804"),
        (1111111111, "050471"),
        (1234567890, "005924"),
        (2000000000, "279037"),
        (20000000000, "353130"),
    ],
)
def test_the_codes_of_rfc_6238(seconds: int, code: str) -> None:
    assert totp(RFC_KEY, seconds // 30) == code


def test_no_keys_is_no_lock(lock: AdminLock) -> None:
    assert lock.allows(None)
    assert not lock.status(None).enabled


def test_the_first_key_locks_and_its_code_unlocks(lock: AdminLock, clock: Clock) -> None:
    lock.keys.add("Phone", clock.ms)
    assert not lock.allows(None)
    assert not lock.allows("made up")
    code = _code(lock, clock)
    token = lock.unlock(f"{code[:3]} {code[3:]}")  # as the apps show it
    assert lock.allows(token)
    assert lock.keys.all()[0].last_used_at == clock.ms


@pytest.mark.parametrize(("steps", "taken"), [(-2, False), (-1, True), (1, True), (2, False)])
def test_a_clock_a_step_out_is_allowed(
    lock: AdminLock, clock: Clock, steps: int, taken: bool
) -> None:
    lock.keys.add("Phone", clock.ms)
    code = _code(lock, clock, steps=steps)
    if taken:
        assert lock.unlock(code)
    else:
        with pytest.raises(UnlockError):
            lock.unlock(code)


def test_a_code_works_once(lock: AdminLock, clock: Clock) -> None:
    lock.keys.add("Phone", clock.ms)
    code = _code(lock, clock)
    lock.unlock(code)
    with pytest.raises(UnlockError, match="already used"):
        lock.unlock(code)
    clock.ms += STEP_MS
    assert lock.unlock(_code(lock, clock))


@pytest.mark.parametrize("text", ["", "12345", "1234567", "abcdef", "١٢٣٤٥٦"])
def test_what_is_no_code_is_wrong(lock: AdminLock, clock: Clock, text: str) -> None:
    lock.keys.add("Phone", clock.ms)
    with pytest.raises(UnlockError):
        lock.unlock(text)


def _until_stopped(lock: AdminLock, clock: Clock) -> int:
    for _ in range(4):
        with pytest.raises(UnlockError) as e:
            lock.unlock(_wrong(lock, clock))
        assert e.value.wait_ms is None
    with pytest.raises(UnlockError) as e:
        lock.unlock(_wrong(lock, clock))
    assert e.value.wait_ms is not None
    return e.value.wait_ms


def test_five_wrong_codes_stop_every_code_for_a_while(lock: AdminLock, clock: Clock) -> None:
    lock.keys.add("Phone", clock.ms)
    open_already = lock.unlock(_code(lock, clock))
    assert _until_stopped(lock, clock) == WAIT_MS
    with pytest.raises(UnlockError, match="5 minutes"):
        lock.unlock(_code(lock, clock, steps=1))  # the right one too
    assert lock.allows(open_already)  # a guesser cannot put the owner out
    clock.ms += WAIT_MS
    assert _until_stopped(lock, clock) == 2 * WAIT_MS
    for _ in range(5):
        clock.ms += MAX_WAIT_MS
        wait = _until_stopped(lock, clock)
    assert wait == MAX_WAIT_MS
    clock.ms += MAX_WAIT_MS
    lock.unlock(_code(lock, clock))
    assert _until_stopped(lock, clock) == WAIT_MS  # a right code starts the count again


def test_a_session_ends_fifteen_minutes_after_its_last_use(lock: AdminLock, clock: Clock) -> None:
    lock.keys.add("Phone", clock.ms)
    token = lock.unlock(_code(lock, clock))
    clock.ms += IDLE_MS - 1
    assert lock.allows(token)  # asking is not use
    lock.touch(token)
    clock.ms += IDLE_MS - 1
    assert lock.allows(token)
    clock.ms += 1
    assert not lock.allows(token)
    assert not lock.touch(token).unlocked


def test_lock_ends_this_session_alone(lock: AdminLock, clock: Clock) -> None:
    lock.keys.add("Phone", clock.ms)
    a = lock.unlock(_code(lock, clock))
    b = lock.unlock(_code(lock, clock, steps=1))
    lock.lock(a)
    assert not lock.allows(a)
    assert lock.allows(b)


def test_a_new_key_leaves_the_others_working_until_removed(lock: AdminLock, clock: Clock) -> None:
    old = lock.keys.add("Old phone", clock.ms)
    a = lock.unlock(_code(lock, clock, 0))
    lock.keys.add("New phone", clock.ms)
    b = lock.unlock(_code(lock, clock, 1))
    assert lock.allows(a)
    assert lock.unlock(_code(lock, clock, 0, steps=1))

    old_code = _code(lock, clock, 0, steps=1)
    assert lock.keys.remove(old.id)
    assert not lock.allows(a)
    assert lock.allows(b)
    clock.ms += STEP_MS
    with pytest.raises(UnlockError):
        lock.unlock(old_code)
    assert lock.unlock(_code(lock, clock, 0))


def test_the_last_key_goes_only_when_said_so(lock: AdminLock, clock: Clock) -> None:
    key = lock.keys.add("Phone", clock.ms)
    with pytest.raises(AdminKeyError, match="last key"):
        lock.keys.remove(key.id)
    assert not lock.keys.remove(999)
    assert lock.keys.remove(key.id, allow_last=True)
    assert lock.allows(None)


def test_names_are_needed_and_unique(lock: AdminLock) -> None:
    lock.keys.add(" My   phone ", 1)
    assert lock.keys.all()[0].name == "My phone"
    for bad in ("my PHONE", "  ", "x" * 41, "a\x1b[2J"):
        with pytest.raises(AdminKeyError):
            lock.keys.add(bad, 1)


def test_an_unreadable_table_is_never_an_open_door(lock: AdminLock) -> None:
    lock.keys._conn.execute("DROP TABLE admin_keys")
    with pytest.raises(sqlite3.Error):
        lock.allows(None)


def test_a_key_is_masked_in_the_log(lock: AdminLock) -> None:
    key = lock.keys.add("Phone", 1)
    assert key.secret not in redact(f"oops {key.secret}")


def test_the_settings_keys_are_added_once_and_stay_removed(lock: AdminLock) -> None:
    a, b = new_secret(), new_secret()
    assert lock.keys.seed({"A": a, "B": b}, 1) == ["A", "B"]
    assert lock.keys.seed({"A": a, "B": b}, 2) == []
    assert lock.keys.remove(lock.keys.all()[0].id)
    assert lock.keys.seed({"A": a, "B": b}, 3) == []  # the admin's removal stands
    assert lock.keys.seed({"A": new_secret(), "B": b}, 4) == ["A"]  # a new key for A
    with pytest.raises(AdminKeyError, match='"D"'):
        lock.keys.seed({"C": new_secret(), "D": "short"}, 5)
    assert [k.name for k in lock.keys.all()] == ["B", "A"]


def test_a_key_that_failed_to_add_is_tried_again(lock: AdminLock) -> None:
    lock.keys.add("Phone", 1)
    secret = new_secret()
    with pytest.raises(AdminKeyError, match="already a key"):
        lock.keys.seed({"phone": secret}, 2)
    lock.keys.remove(lock.keys.all()[0].id, allow_last=True)
    assert lock.keys.seed({"phone": secret}, 3) == ["phone"]


def test_switching_on_ends_the_sessions(lock: AdminLock, clock: Clock) -> None:
    lock.keys.add("Phone", clock.ms)
    token = lock.unlock(_code(lock, clock))
    lock.switch(False)
    assert lock.allows(None)
    lock.switch(True)
    assert not lock.allows(token)
