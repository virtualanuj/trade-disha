"""Signing in and registering (spec §14.6): the only routes open to someone not signed in, with
the terms. With accounts off, `GET /session` says so and the rest are 404."""

from __future__ import annotations

import math

import segno
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from tradedisha.core.accounts import SESSION_MS, AccountError, Accounts, LinkError
from tradedisha.core.api.deps import CurrentUser, State, user_cookie, user_of, user_token
from tradedisha.core.app_state import AppState
from tradedisha.core.codes import UnlockError, otpauth_uri
from tradedisha.core.store.users import Role

router = APIRouter()


class SessionUserOut(BaseModel):
    name: str
    role: Role


class SessionOut(BaseModel):
    """`accounts`: people sign in here. `user`: whose browser this is; None: nobody's yet."""

    accounts: bool
    user: SessionUserOut | None
    terms_needed: bool


class SignInIn(BaseModel):
    phone: str = Field(max_length=40)
    code: str = Field(max_length=32)


class TermsOut(BaseModel):
    version: str
    date: str
    text: str


class AcceptIn(BaseModel):
    version: str = Field(max_length=40)


class LinkIn(BaseModel):
    token: str = Field(max_length=200)


class LinkOut(BaseModel):
    """Whose invitation it is. `terms_needed`: the terms come first."""

    name: str
    role: Role
    terms_needed: bool


class PairIn(LinkIn):
    version: str | None = Field(None, max_length=40)


class PairOut(BaseModel):
    """The key for the authenticator app: a QR code as an image address, and to type."""

    qr: str
    secret: str
    uri: str


class ConfirmIn(LinkIn):
    code: str = Field(max_length=32)


def accounts_of(state: AppState) -> Accounts:
    if state.accounts is None:
        raise HTTPException(status_code=404, detail="This app has no accounts.")
    return state.accounts


def refused(exc: UnlockError) -> HTTPException:
    """401 for a code not taken; 429 with `Retry-After` while none is."""
    if exc.wait_ms is None:
        return HTTPException(status_code=401, detail=str(exc))
    retry = {"Retry-After": str(math.ceil(exc.wait_ms / 1000))}
    return HTTPException(status_code=429, detail=str(exc), headers=retry)


def _link_error(exc: AccountError) -> HTTPException:
    return HTTPException(status_code=410 if isinstance(exc, LinkError) else 409, detail=str(exc))


def _keep(request: Request, response: Response, state: AppState, token: str) -> None:
    response.set_cookie(
        user_cookie(state),
        token,
        max_age=SESSION_MS // 1000,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )


@router.get("/session", response_model=SessionOut)
async def session(request: Request, state: State) -> SessionOut:
    user = user_of(request, state)
    needed = state.accounts is not None and user is not None and state.accounts.terms_needed(user)
    return SessionOut(
        accounts=state.accounts is not None,
        user=SessionUserOut(name=user.name, role=user.role) if user else None,
        terms_needed=needed,
    )


@router.post("/session", status_code=204)
async def sign_in(body: SignInIn, request: Request, response: Response, state: State) -> None:
    """Phone number and code: a cookie for 7 days."""
    accounts = accounts_of(state)
    address = request.client.host if request.client else "?"
    try:
        done = accounts.sign_in(body.phone, body.code, address)
    except UnlockError as exc:
        raise refused(exc) from exc
    except AccountError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    accounts.sign_out(user_token(request, state))  # the session it replaces
    _keep(request, response, state, done.token)


@router.delete("/session", status_code=204)
async def sign_out(request: Request, response: Response, state: State) -> None:
    accounts_of(state).sign_out(user_token(request, state))
    response.delete_cookie(user_cookie(state), httponly=True, samesite="strict")


@router.get("/terms", response_model=TermsOut)
async def terms(state: State) -> TermsOut:
    t = accounts_of(state).terms
    return TermsOut(version=t.version, date=t.date, text=t.text)


@router.post("/session/terms", status_code=204)
async def accept(body: AcceptIn, state: State, user: CurrentUser) -> None:
    """A signed-in person accepts new terms; 409 when they are not the ones in force."""
    try:
        accounts_of(state).accept(user, body.version)
    except AccountError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/register/open", response_model=LinkOut)
async def open_link(body: LinkIn, state: State) -> LinkOut:
    """Whose invitation this is; 410 once the link has ended. Reading it uses nothing up."""
    accounts = accounts_of(state)
    try:
        row = accounts.invited(body.token)
    except AccountError as exc:
        raise _link_error(exc) from exc
    return LinkOut(name=row.name, role=row.role, terms_needed=accounts.terms_needed(row.user))


@router.post("/register/accept", response_model=PairOut)
async def begin(body: PairIn, state: State) -> PairOut:
    """The terms in `version` are accepted: the key to scan. 409 without them."""
    try:
        row, secret = accounts_of(state).begin(body.token, body.version)
    except AccountError as exc:
        raise _link_error(exc) from exc
    uri = otpauth_uri(row.name, secret)
    qr = segno.make(uri, micro=False).png_data_uri(scale=6, border=3)
    return PairOut(qr=qr, secret=secret, uri=uri)


@router.post("/register/confirm", status_code=204)
async def confirm(body: ConfirmIn, request: Request, response: Response, state: State) -> None:
    """A code from the phone: the account works, the link does not, and they are signed in."""
    accounts = accounts_of(state)
    try:
        done = accounts.finish(body.token, body.code)
    except UnlockError as exc:
        raise refused(exc) from exc
    except AccountError as exc:
        raise _link_error(exc) from exc
    accounts.sign_out(user_token(request, state))
    _keep(request, response, state, done.token)
