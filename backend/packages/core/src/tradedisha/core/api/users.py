"""Admin → Users (spec §14.6): invite, change, remove, and the consents to share. The owner's,
behind the lock on Admin; 404 where accounts are off."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from tradedisha.core.accounts import (
    INVITABLE,
    MAX_USERS,
    AccountError,
    Accounts,
    Invitation,
)
from tradedisha.core.api.deps import AdminOnly, State
from tradedisha.core.api.session import accounts_of
from tradedisha.core.clock import ms_to_ist
from tradedisha.core.store.admin_keys import AdminKeyError
from tradedisha.core.store.users import Consent, Role, UserRow

router = APIRouter(dependencies=[AdminOnly])


class PhoneOut(BaseModel):
    """A paired phone; its key never leaves the server."""

    id: int
    added_at: int
    last_used_at: int | None


class UserOut(BaseModel):
    """`link_ends_at`: an unused link works until then. `terms_*`: what they accepted last."""

    id: int
    name: str
    phone: str | None
    role: Role
    registered: bool
    last_signed_in: int | None
    phones: list[PhoneOut]
    link_ends_at: int | None
    terms_version: str | None
    terms_accepted_at: int | None


class ConsentOut(BaseModel):
    given_by: str
    given_on: str  # ISO
    reference: str


class SharingOut(BaseModel):
    """Whether anyone but the owner may use the app, and what the owner recorded for it."""

    needed: bool  # the feed plays exchange data
    closed_because: str | None
    market_data: ConsentOut | None
    sebi: ConsentOut | None
    recorded_at: int | None


class UsersOut(BaseModel):
    users: list[UserOut]
    max_users: int  # besides the owner
    roles: list[Role]  # who can be invited
    sharing: SharingOut


Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class InviteIn(BaseModel):
    name: str = Field(max_length=200)
    phone: str = Field(max_length=40)
    role: Literal["viewer", "trader"]


class RoleIn(BaseModel):
    role: Literal["viewer", "trader"]


class InviteOut(BaseModel):
    """The link's secret, shown this once; the page makes the address of it."""

    user_id: int
    token: str
    ends_at: int


class ConsentIn(BaseModel):
    given_by: Words
    given_on: date
    reference: Words

    def consent(self) -> Consent:
        return Consent(self.given_by, self.given_on, self.reference)


class SharingIn(BaseModel):
    market_data: ConsentIn
    sebi: ConsentIn


@contextmanager
def _answers() -> Iterator[None]:
    """409 for what cannot be done, 404 for who or what is not there."""
    try:
        yield
    except (AccountError, AdminKeyError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _user_out(a: Accounts, row: UserRow) -> UserOut:
    accepted = a.store.last_accepted(row.id)
    ends = a.store.invite_ends(row.id)
    return UserOut(
        id=row.id,
        name=row.name,
        phone=row.phone,
        role=row.role,
        registered=row.registered_at is not None,
        last_signed_in=row.last_signed_in,
        phones=[
            PhoneOut(id=k.id, added_at=k.created_at, last_used_at=k.last_used_at)
            for k in a.store.keys(row.id)
        ],
        link_ends_at=ends if ends is not None and ends > a.now() else None,
        terms_version=accepted[0] if accepted else None,
        terms_accepted_at=accepted[1] if accepted else None,
    )


def _consent_out(c: Consent | None) -> ConsentOut | None:
    if c is None:
        return None
    return ConsentOut(given_by=c.given_by, given_on=c.given_on.isoformat(), reference=c.reference)


def users_out(a: Accounts) -> UsersOut:
    held = a.store.consent()
    return UsersOut(
        users=[_user_out(a, row) for row in a.store.all()],
        max_users=MAX_USERS,
        roles=list(INVITABLE),
        sharing=SharingOut(
            needed=a.real_data,
            closed_because=a.closed_because(),
            market_data=_consent_out(held.market_data if held else None),
            sebi=_consent_out(held.sebi if held else None),
            recorded_at=held.recorded_at if held else None,
        ),
    )


def _invite_out(i: Invitation) -> InviteOut:
    return InviteOut(user_id=i.user.id, token=i.token, ends_at=i.expires_at)


@router.get("/users", response_model=UsersOut)
async def users(state: State) -> UsersOut:
    return users_out(accounts_of(state))


@router.post("/users", response_model=InviteOut, status_code=201)
async def invite(body: InviteIn, state: State) -> InviteOut:
    a = accounts_of(state)
    with _answers():
        return _invite_out(a.invite(body.name, body.phone, body.role))


@router.post("/users/{user_id}/link", response_model=InviteOut, status_code=201)
async def new_link(user_id: int, state: State) -> InviteOut:
    """A new link to register or to add a phone; the person's last link stops working."""
    a = accounts_of(state)
    with _answers():
        return _invite_out(a.new_link(user_id))


@router.patch("/users/{user_id}", response_model=UsersOut)
async def change_role(user_id: int, body: RoleIn, state: State) -> UsersOut:
    a = accounts_of(state)
    with _answers():
        a.set_role(user_id, body.role)
    return users_out(a)


@router.delete("/users/{user_id}", response_model=UsersOut)
async def remove(user_id: int, state: State) -> UsersOut:
    """End a person's access at once: phones, link and every signed-in browser."""
    a = accounts_of(state)
    with _answers():
        a.remove(user_id)
    return users_out(a)


@router.delete("/users/{user_id}/phones/{phone_id}", response_model=UsersOut)
async def remove_phone(user_id: int, phone_id: int, state: State) -> UsersOut:
    a = accounts_of(state)
    with _answers():
        a.remove_phone(user_id, phone_id)
    return users_out(a)


@router.put("/sharing", response_model=UsersOut)
async def record_sharing(body: SharingIn, state: State) -> UsersOut:
    """Record the consents the owner holds; the app cannot check them."""
    a = accounts_of(state)
    today = ms_to_ist(a.now()).date()
    if max(body.market_data.given_on, body.sebi.given_on) > today:
        raise HTTPException(status_code=422, detail="A consent cannot be dated in the future.")
    a.record_consent(body.market_data.consent(), body.sebi.consent())
    return users_out(a)


@router.delete("/sharing", response_model=UsersOut)
async def withdraw_sharing(state: State) -> UsersOut:
    """Withdraw them: on exchange data everyone but the owner is signed out."""
    a = accounts_of(state)
    a.withdraw_consent()
    return users_out(a)
