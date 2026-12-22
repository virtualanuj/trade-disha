"""Admin's lock (enhancement 93, spec §14.5): unlock with a code, lock, and the keys."""

from __future__ import annotations

import math

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from tradedisha.core.admin_lock import LockStatus, UnlockError
from tradedisha.core.api.deps import AdminOnly, State, admin_cookie, admin_token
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


@router.get("/admin/lock", response_model=AdminLockOut)
async def lock_status(request: Request, state: State) -> AdminLockOut:
    return _out(state.admin.status(admin_token(request, state)))


@router.post("/admin/unlock", response_model=AdminLockOut)
async def unlock(
    body: UnlockIn, request: Request, response: Response, state: State
) -> AdminLockOut:
    """Trade a code for a session cookie: 401 for a wrong or used code, 429 with
    `Retry-After` after too many wrong ones."""
    if not state.admin.status(None).enabled:
        return _out(state.admin.status(None))
    try:
        token = state.admin.unlock(body.code)
    except UnlockError as exc:
        if exc.wait_ms is None:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        retry = {"Retry-After": str(math.ceil(exc.wait_ms / 1000))}
        raise HTTPException(status_code=429, detail=str(exc), headers=retry) from exc
    state.admin.lock(admin_token(request, state))  # the session it replaces
    response.set_cookie(
        admin_cookie(state),
        token,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return _out(state.admin.status(token))


@router.post("/admin/touch", response_model=AdminLockOut)
async def touch(request: Request, state: State) -> AdminLockOut:
    """The owner is using Admin (typing, clicking): keep it unlocked."""
    return _out(state.admin.touch(admin_token(request, state)))


@router.post("/admin/lock", response_model=AdminLockOut)
async def lock(request: Request, response: Response, state: State) -> AdminLockOut:
    state.admin.lock(admin_token(request, state))
    response.delete_cookie(admin_cookie(state), httponly=True, samesite="strict")
    return _out(state.admin.status(None))


@router.put("/admin/switch", response_model=AdminLockOut, dependencies=[AdminOnly])
async def switch(body: SwitchIn, state: State) -> AdminLockOut:
    """Turn the lock on or off with the keys kept. Turned on, it locks every browser, this
    one too; 409 with no key."""
    try:
        state.admin.switch(body.on)
    except AdminKeyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _out(state.admin.status(None))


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
