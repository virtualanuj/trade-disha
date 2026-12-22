"""Admin's lock (enhancement 93, spec §14.5): unlock with a code, lock, and the keys."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from tradedisha.core.admin_lock import LockStatus
from tradedisha.core.api.deps import AdminOnly, OwnerOnly, State, admin_cookie, admin_token
from tradedisha.core.api.session import refused
from tradedisha.core.codes import UnlockError
from tradedisha.core.store.admin_keys import AdminKeyError

router = APIRouter()


class AdminLockOut(BaseModel):
    """`enabled`: at least one key exists and the lock is on. `expires_at` (epoch ms):
    when it locks if unused."""

    enabled: bool
    unlocked: bool
    expires_at: int | None


class UnlockIn(BaseModel):
    code: str = Field(max_length=32)


class SwitchIn(BaseModel):
    on: bool


class AdminKeyOut(BaseModel):
    """A key by name; the key itself never leaves the server."""

    id: int
    name: str
    created_at: int
    last_used_at: int | None


def _out(s: LockStatus) -> AdminLockOut:
    return AdminLockOut(enabled=s.enabled, unlocked=s.unlocked, expires_at=s.expires_at)


@router.get("/admin/lock", response_model=AdminLockOut, dependencies=[OwnerOnly])
async def lock_status(request: Request, state: State) -> AdminLockOut:
    return _out(state.admin.status(admin_token(request, state)))


@router.post("/admin/unlock", response_model=AdminLockOut, dependencies=[OwnerOnly])
async def unlock(
    body: UnlockIn, request: Request, response: Response, state: State
) -> AdminLockOut:
    """Trade a code for a session cookie: 401 for a wrong or used code, 429 with
    `Retry-After` after too many wrong ones."""
    held = admin_token(request, state)
    if not state.admin.status(held).enabled:
        return _out(state.admin.status(held))
    try:
        token = state.admin.unlock(body.code, held)
    except UnlockError as exc:
        raise refused(exc) from exc
    if token is None:  # with accounts: the sign-in's cookie stands
        return _out(state.admin.status(held))
    response.set_cookie(
        admin_cookie(state),
        token,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return _out(state.admin.status(token))


@router.post("/admin/touch", response_model=AdminLockOut, dependencies=[OwnerOnly])
async def touch(request: Request, state: State) -> AdminLockOut:
    """The owner is using Admin (typing, clicking): keep it unlocked."""
    return _out(state.admin.touch(admin_token(request, state)))


@router.post("/admin/lock", response_model=AdminLockOut, dependencies=[OwnerOnly])
async def lock(request: Request, response: Response, state: State) -> AdminLockOut:
    held = admin_token(request, state)
    state.admin.lock(held)
    response.delete_cookie(admin_cookie(state), httponly=True, samesite="strict")
    return _out(state.admin.status(held))


@router.put("/admin/switch", response_model=AdminLockOut, dependencies=[AdminOnly])
async def switch(body: SwitchIn, request: Request, state: State) -> AdminLockOut:
    """Turn the lock on or off with the keys kept. Turned on, it locks every browser, this
    one too; 409 with no key."""
    try:
        state.admin.switch(body.on)
    except AdminKeyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _out(state.admin.status(admin_token(request, state)))


@router.get("/admin/keys", response_model=list[AdminKeyOut], dependencies=[AdminOnly])
async def keys(state: State) -> list[AdminKeyOut]:
    return [
        AdminKeyOut(id=k.id, name=k.name, created_at=k.created_at, last_used_at=k.last_used_at)
        for k in state.admin.keys.all()
    ]


@router.delete("/admin/keys/{key_id}", response_model=list[AdminKeyOut], dependencies=[AdminOnly])
async def remove_key(key_id: int, state: State) -> list[AdminKeyOut]:
    """End a key: its codes and the sessions it opened stop at once. The keys left; 409 for
    the last one."""
    try:
        found = state.admin.keys.remove(key_id)
    except AdminKeyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not found:
        raise HTTPException(status_code=404, detail="There is no such key.")
    return await keys(state)
