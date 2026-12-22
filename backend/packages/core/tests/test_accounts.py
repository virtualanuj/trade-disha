"""Registered users: inviting, the terms, pairing a phone, signing in, waits and consents."""

import sqlite3
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from tradedisha.core.accounts import (
    ADDRESS_WRONG,
    INVITE_MS,
    MAX_USERS,
    SESSION_MS,
    AccountError,
    Accounts,
    LinkError,
    clean_phone,
    network,
)
from tradedisha.core.admin_lock import IDLE_MS
from tradedisha.core.codes import MAX_WRONG, STEP_MS, WAIT_MS, UnlockError, totp
from tradedisha.core.config import CoreSettings, OwnerSeed
from tradedisha.core.store.admin_keys import new_secret
from tradedisha.core.store.db import connect
from tradedisha.core.store.users import OWNER_ID, Consent
from tradedisha.core.terms import TermsError, load_terms

OWNER_PHONE = "+919800000001"
ASHA = "+919800000002"
TERMS = "Version: 1\nDate: 22/12/2026\n\nFor education only.\n"
CONSENT = Consent("Someone", date(2026, 12, 1), "letter 7")


class Clock:
    def __init__(self) -> None:
        self.ms = 1_800_000_000_000

    def __call__(self) -> int:
        return self.ms


class Desk:
    """An app's accounts over one database, which can be started again."""

    def __init__(self, tmp_path: Path) -> None:
        self.clock = Clock()
        self.conn: sqlite3.Connection = connect(":memory:", [])
        self.file = tmp_path / "terms.md"
        self.file.write_text(TERMS)
        self.owner_key = new_secret()
        self.start()

    def start(self, **settings: Any) -> Accounts:  # noqa: ANN401
        owner = OwnerSeed(name="Anu", phone=OWNER_PHONE, key=SecretStr(self.owner_key))
        given: dict[str, Any] = {"owner": owner, "terms_file": self.file} | settings
        self.a = Accounts(CoreSettings(**given), self.conn, self.clock)
        return self.a

    def code(self, secret: str, steps: int = 0) -> str:
        return totp(secret, self.clock.ms // STEP_MS + steps)

    def register(self, token: str) -> tuple[str, str]:
        """(the phone's key, the session's token)"""
        _, secret = self.a.begin(token, self.a.terms.version)
        done = self.a.finish(token, self.code(secret))
        self.clock.ms += STEP_MS  # that code is used
        return secret, done.token

    def viewer(self) -> tuple[int, str, str]:
        """(id, key, session) of a registered viewer."""
        invitation = self.a.invite("Asha", ASHA, "viewer")
        return (invitation.user.id, *self.register(invitation.token))


@pytest.fixture
def desk(tmp_path: Path) -> Desk:
    return Desk(tmp_path)


def _wrong(desk: Desk, secret: str) -> str:
    near = {desk.code(secret, s) for s in (-1, 0, 1)}
    return next(c for c in ("000000", "111111", "222222", "333333") if c not in near)


@pytest.mark.parametrize(
    ("typed", "phone"),
    [
        ("9812345678", "+919812345678"),
        ("098123 45678", "+919812345678"),
        ("91-98123-45678", "+919812345678"),
        ("+91 98123 45678", "+919812345678"),
        ("+44 (20) 7946 0958", "+442079460958"),
    ],
)
def test_a_number_is_read_however_it_is_typed(typed: str, phone: str) -> None:
    assert clean_phone(typed) == phone


@pytest.mark.parametrize("typed", ["", "12345", "1234567890", "+0123456789", "98123x5678"])
def test_what_is_no_number_is_refused(typed: str) -> None:
    with pytest.raises(AccountError, match="not a phone number"):
        clean_phone(typed)


def test_an_ipv6_guesser_counts_as_its_network() -> None:
    assert network("2001:db8:1:2::9") == network("2001:db8:1:2:ffff::1") == "2001:db8:1:2::/64"
    assert network("10.0.0.1") != network("10.0.0.2")


# -- starting ------------------------------------------------------------------------


def test_the_owner_is_user_one_with_the_settings_phone(desk: Desk) -> None:
    done = desk.a.sign_in("98000 00001", desk.code(desk.owner_key), "x")
    assert (done.user.id, done.user.name, done.user.role) == (OWNER_ID, "Anu", "admin")
    assert desk.a.current(done.token) == done.user


def test_a_start_with_nobody_able_to_sign_in_is_refused(tmp_path: Path) -> None:
    (tmp_path / "terms.md").write_text(TERMS)
    settings = CoreSettings(terms_file=tmp_path / "terms.md")
    with pytest.raises(AccountError, match="make owner-new"):
        Accounts(settings, connect(":memory:", []))


@pytest.mark.parametrize("text", [None, "", "Hello", "Version: 1\nDate: 22/12/2026\n\n"])
def test_a_start_without_terms_is_refused(desk: Desk, text: str | None) -> None:
    desk.file.unlink()
    if text is not None:
        desk.file.write_text(text)
    with pytest.raises(TermsError):
        desk.start()


def test_a_new_owner_key_adds_a_phone_and_one_removed_stays_removed(desk: Desk) -> None:
    first = desk.owner_key
    desk.owner_key = new_secret()
    a = desk.start()
    keys = a.store.keys(OWNER_ID)
    assert [k.secret for k in keys] == [first, desk.owner_key]
    a.remove_phone(OWNER_ID, keys[1].id)
    assert [k.secret for k in desk.start().store.keys(OWNER_ID)] == [first]
    with pytest.raises(AccountError, match="only phone"):
        a.remove_phone(OWNER_ID, keys[0].id)


# -- registering -----------------------------------------------------------------------


def test_an_invited_person_accepts_pairs_and_is_signed_in(desk: Desk) -> None:
    i = desk.a.invite(" Asha  R ", "9800000002", "viewer")
    assert i.user.name == "Asha R"
    assert desk.a.invited(i.token).id == i.user.id
    _, secret = desk.a.begin(i.token, "1")
    assert desk.a.begin(i.token, "1")[1] == secret  # the page was reloaded
    done = desk.a.finish(i.token, desk.code(secret))
    user = desk.a.current(done.token)
    assert user is not None
    assert (user.role, user.can_trade, user.is_admin) == ("viewer", False, False)
    assert desk.a.store.last_accepted(user.id) == ("1", desk.clock.ms)


def test_the_terms_come_before_the_key(desk: Desk) -> None:
    token = desk.a.invite("Asha", ASHA, "viewer").token
    with pytest.raises(AccountError, match="Accept"):
        desk.a.begin(token, None)
    with pytest.raises(AccountError, match="have changed"):
        desk.a.begin(token, "0")
    with pytest.raises(AccountError, match="Accept"):
        desk.a.finish(token, "123456")
    assert desk.a.store.keys(desk.a.invited(token).id) == []


def test_a_wrong_code_registers_nobody_and_the_link_still_works(desk: Desk) -> None:
    token = desk.a.invite("Asha", ASHA, "viewer").token
    _, secret = desk.a.begin(token, "1")
    with pytest.raises(UnlockError, match="Wrong code"):
        desk.a.finish(token, _wrong(desk, secret))
    assert desk.a.finish(token, desk.code(secret)).user.name == "Asha"


def _used(desk: Desk, token: str) -> None:
    desk.register(token)


def _expired(desk: Desk, token: str) -> None:
    desk.clock.ms += INVITE_MS


def _replaced(desk: Desk, token: str) -> None:
    desk.a.new_link(desk.a.invited(token).id)


def _removed(desk: Desk, token: str) -> None:
    desk.a.remove(desk.a.invited(token).id)


@pytest.mark.parametrize("end", [_used, _expired, _replaced, _removed])
def test_a_link_ends(desk: Desk, end: Callable[[Desk, str], None]) -> None:
    token = desk.a.invite("Asha", ASHA, "viewer").token
    end(desk, token)
    with pytest.raises(LinkError):
        desk.a.invited(token)
    with pytest.raises(LinkError):
        desk.a.begin(token, "1")
    with pytest.raises(LinkError):
        desk.a.finish(token, "123456")


def test_a_second_phone_works_beside_the_first(desk: Desk) -> None:
    user_id, first, _ = desk.viewer()
    second, _ = desk.register(desk.a.new_link(user_id).token)
    assert desk.a.sign_in(ASHA, desk.code(first), "x")
    assert desk.a.sign_in(ASHA, desk.code(second), "x")


def test_who_can_be_invited(desk: Desk) -> None:
    desk.a.invite("Asha", ASHA, "viewer")
    with pytest.raises(AccountError, match="already registered or invited"):
        desk.a.invite("Other", ASHA, "viewer")
    with pytest.raises(AccountError, match="cannot be added"):
        desk.a.invite("Boss", "9800000003", "admin")
    for n in range(MAX_USERS - 1):
        desk.a.invite("Someone", f"98000001{n:02}", "viewer")
    with pytest.raises(AccountError, match="already 10"):
        desk.a.invite("One more", "9800000200", "viewer")


def test_neither_link_nor_cookie_is_in_the_database(desk: Desk) -> None:
    waiting = desk.a.invite("Bina", "9800000003", "viewer").token
    _, _, session = desk.viewer()
    dump = "\n".join(desk.conn.iterdump())
    assert waiting not in dump
    assert session not in dump


# -- signing in ------------------------------------------------------------------------


def test_a_code_works_once(desk: Desk) -> None:
    code = desk.code(desk.owner_key)
    desk.a.sign_in(OWNER_PHONE, code, "x")
    with pytest.raises(UnlockError, match="already used"):
        desk.a.sign_in(OWNER_PHONE, code, "x")


def test_an_unknown_number_gets_the_answers_a_wrong_code_does(desk: Desk) -> None:
    wrong = _wrong(desk, desk.owner_key)

    def said(phone: str) -> list[str]:
        out = []
        for n in range(MAX_WRONG + 1):
            with pytest.raises(UnlockError) as e:
                desk.a.sign_in(phone, wrong, f"10.0.{len(phone)}.{n}")
            out.append(str(e.value))
        return out

    known, unknown = said(OWNER_PHONE), said("+919811111111")
    assert known == unknown
    assert "Too many" in known[-1]
    with pytest.raises(UnlockError, match="Too many"):  # the right one waits too
        desk.a.sign_in(OWNER_PHONE, desk.code(desk.owner_key), "y")
    desk.clock.ms += WAIT_MS
    assert desk.a.sign_in(OWNER_PHONE, desk.code(desk.owner_key), "y")


def test_one_address_trying_many_numbers_is_stopped(desk: Desk) -> None:
    for n in range(ADDRESS_WRONG):
        with pytest.raises(UnlockError):
            desk.a.sign_in(f"98111111{n:02}", "123456", "6.6.6.6")
    with pytest.raises(UnlockError, match="Too many"):
        desk.a.sign_in(OWNER_PHONE, desk.code(desk.owner_key), "6.6.6.6")
    assert desk.a.sign_in(OWNER_PHONE, desk.code(desk.owner_key), "7.7.7.7")


def test_a_session_lasts_seven_days_and_a_restart(desk: Desk) -> None:
    _, _, token = desk.viewer()
    desk.clock.ms += SESSION_MS - 2 * STEP_MS
    assert desk.start().current(token)
    desk.clock.ms += 2 * STEP_MS
    assert desk.a.current(token) is None


def test_what_ends_a_session(desk: Desk) -> None:
    user_id, secret, token = desk.viewer()
    desk.a.sign_out(token)
    assert desk.a.current(token) is None

    token = desk.a.sign_in(ASHA, desk.code(secret), "x").token
    desk.a.remove_phone(user_id, desk.a.store.keys(user_id)[0].id)
    assert desk.a.current(token) is None

    _, token = desk.register(desk.a.new_link(user_id).token)
    assert desk.a.current(token)
    desk.a.remove(user_id)
    assert desk.a.current(token) is None
    assert desk.a.store.last_accepted(user_id)  # the record stays
    assert desk.a.invite("Asha again", ASHA, "viewer").user.id != user_id


def test_the_owner_can_be_neither_removed_nor_changed(desk: Desk) -> None:
    with pytest.raises(AccountError):
        desk.a.remove(OWNER_ID)
    with pytest.raises(AccountError):
        desk.a.set_role(OWNER_ID, "viewer")


# -- the terms -------------------------------------------------------------------------


def test_new_terms_are_asked_for_and_the_owner_is_not(desk: Desk) -> None:
    _, _, token = desk.viewer()
    desk.file.write_text(TERMS.replace("Version: 1", "Version: 2").replace("only", "purposes"))
    a = desk.start()
    user = a.current(token)
    assert user is not None
    assert a.terms_needed(user)
    with pytest.raises(AccountError):
        a.accept(user, "1")
    a.accept(user, "2")
    assert not a.terms_needed(user)
    owner = a.sign_in(OWNER_PHONE, desk.code(desk.owner_key), "x").user
    assert not a.terms_needed(owner)


def test_accepted_terms_cannot_change_under_their_version(desk: Desk) -> None:
    desk.file.write_text(TERMS.replace("only", "alone"))
    desk.start()  # nobody has accepted them yet
    desk.viewer()
    desk.file.write_text(TERMS)
    with pytest.raises(AccountError, match="new version"):
        desk.start()


def test_the_terms_shipped_say_education_and_leave_the_owner_blanks() -> None:
    terms = load_terms(CoreSettings().terms_file)
    assert "FOR EDUCATION ONLY" in terms.text
    assert len(terms.blanks) == 3


# -- the consents ------------------------------------------------------------------------


@pytest.mark.parametrize("feed", ["upstox", "replay"])
def test_exchange_data_is_the_owners_alone_until_consent(desk: Desk, feed: str) -> None:
    user_id, secret, token = desk.viewer()  # on the synthetic feed
    a = desk.start(feed_provider=feed)
    assert a.current(token) is None
    with pytest.raises(AccountError, match="No consent"):
        a.invite("Bina", "9800000003", "viewer")
    with pytest.raises(AccountError, match="No consent"):
        a.new_link(user_id)
    with pytest.raises(AccountError, match="owner only"):
        a.sign_in(ASHA, desk.code(secret), "x")
    owner = a.sign_in(OWNER_PHONE, desk.code(desk.owner_key), "x")
    assert a.current(owner.token)

    a.record_consent(CONSENT, CONSENT)
    assert a.current(token)
    a.invite("Bina", "9800000003", "viewer")

    a.withdraw_consent()
    assert a.current(token) is None
    assert a.current(owner.token)
    a.record_consent(CONSENT, CONSENT)
    assert a.current(token) is None  # signed out, not only shut out


def test_blanks_in_the_terms_keep_a_live_app_the_owners(desk: Desk) -> None:
    desk.file.write_text(TERMS + "Contact: [OWNER'S NAME]\n")
    a = desk.start(feed_provider="upstox")
    a.record_consent(CONSENT, CONSENT)
    with pytest.raises(AccountError, match="OWNER'S NAME"):
        a.invite("Asha", ASHA, "viewer")


# -- Admin -----------------------------------------------------------------------------


def test_admin_needs_the_owner_and_a_recent_code(desk: Desk) -> None:
    _, viewer_key, viewer = desk.viewer()
    lock = desk.a.lock
    assert not lock.allows(None)
    assert not lock.allows(viewer)
    with pytest.raises(UnlockError, match="as the owner"):
        lock.unlock(desk.code(viewer_key), viewer)

    owner = desk.a.sign_in(OWNER_PHONE, desk.code(desk.owner_key), "x").token
    assert lock.allows(owner)  # the code was given just now
    desk.clock.ms += IDLE_MS
    assert not lock.allows(owner)
    assert desk.a.current(owner)  # still signed in
    assert lock.unlock(desk.code(desk.owner_key), owner) is None
    assert lock.allows(owner)
    lock.lock(owner)
    assert not lock.allows(owner)


def test_admins_lock_switched_off_still_needs_the_owner(desk: Desk) -> None:
    _, _, viewer = desk.viewer()
    owner = desk.a.sign_in(OWNER_PHONE, desk.code(desk.owner_key), "x").token
    desk.a.lock.switch(on=False)
    desk.clock.ms += IDLE_MS
    assert desk.a.lock.allows(owner)
    assert not desk.a.lock.allows(viewer)
    assert not desk.a.lock.allows(None)
