"""Admin -> cTrader (spec §15.1): the credentials for spot gold and silver, and how the
stream is doing. Secrets go in and never come out: the page sees each one masked."""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from tradedisha.core.api.deps import State
from tradedisha.core.app_state import AppState
from tradedisha.core.config import settings_as
from tradedisha.core.connections.connector import SPOT_METALS
from tradedisha.core.logs import masked
from tradedisha.ctrader.auth import CtraderError
from tradedisha.ctrader.config import CtraderSettings
from tradedisha.ctrader.connection import CtraderConnection

log = logging.getLogger(__name__)
router = APIRouter()


class CtraderSymbolOut(BaseModel):
    """One spot symbol: its last price and when it came, None before the first."""

    name: str  # gold, silver
    symbol: str  # XAUUSD
    ltp: float | None
    updated_ts: int | None


class CtraderStatusOut(BaseModel):
    """What the cTrader drawer shows. `state` is not_configured, missing, valid or expired.
    The stream fields are None while no stream runs (no token, not live, or not started)."""

    state: str
    host: str  # demo or live
    client_id: str | None  # the id is not a secret: shown whole
    client_secret: str | None  # masked, e.g. ••••ab12
    access_token: str | None
    refresh_token: str | None
    expires_at: int | None
    saved_at: int | None
    source: str | None  # saved, refreshed or forgotten
    streaming: bool  # a stream runs
    connected: bool
    rejected: bool
    error: str | None
    reconnects: int
    account_id: int | None
    broker: str | None
    scope: str | None  # SCOPE_VIEW or SCOPE_TRADE: TradeDisha only ever reads prices
    missing: list[str]  # symbols the account does not list
    symbols: list[CtraderSymbolOut]


class CtraderCredentialsIn(BaseModel):
    """A save: a blank or missing field keeps what is in force."""

    client_id: str | None = None
    client_secret: str | None = None
    access_token: str | None = None
    refresh_token: str | None = None


def _ctrader(state: AppState) -> CtraderConnection:
    conn = state.connections.get(CtraderConnection.name)
    if not isinstance(conn, CtraderConnection):
        raise HTTPException(status_code=404, detail="This app has no cTrader connection.")
    return conn


def _symbols(state: AppState) -> list[CtraderSymbolOut]:
    """The symbols the markets have asked this connection for, at their last price, named
    as the markets name them."""
    session = state.session
    hub = session.hub
    bound = hub.roles.get(SPOT_METALS) if hub is not None else None
    wanted = sorted(hub.wanted(bound)) if hub is not None and bound is not None else []
    names = session.instrument_names()
    out: list[CtraderSymbolOut] = []
    for key in wanted:
        symbol = key.partition("|")[2] or key
        ltp, ts = session.prices.ltp.get(key), session.prices.ts.get(key)
        out.append(
            CtraderSymbolOut(name=names.get(key, symbol), symbol=symbol, ltp=ltp, updated_ts=ts)
        )
    return out


def ctrader_status(state: AppState) -> CtraderStatusOut:
    """The cTrader drawer's state: the credentials (masked), the token's life, the stream."""
    conn = _ctrader(state)
    c = conn.creds.current()
    stream = conn.stream
    symbols = _symbols(state)
    return CtraderStatusOut(
        state=conn.creds.state(),
        host=settings_as(state.settings, CtraderSettings).ctrader_host,
        client_id=c.client_id or None,
        client_secret=masked(c.client_secret),
        access_token=masked(c.access_token),
        refresh_token=masked(c.refresh_token),
        expires_at=c.expires_at,
        saved_at=c.saved_at,
        source=c.source,
        streaming=stream is not None,
        connected=stream is not None and stream.connected,
        rejected=stream is not None and stream.rejected,
        error=None if stream is None else stream.error,
        reconnects=0 if stream is None else stream.reconnects,
        account_id=None if stream is None else stream.account_id,
        broker=None if stream is None else stream.broker,
        scope=None if stream is None else stream.scope,
        missing=[] if stream is None else list(stream.missing),
        symbols=symbols,
    )


@router.get("/ctrader", response_model=CtraderStatusOut)
async def get_ctrader(state: State) -> CtraderStatusOut:
    return ctrader_status(state)


@router.put("/ctrader/credentials", response_model=CtraderStatusOut)
async def save_ctrader(state: State, body: CtraderCredentialsIn) -> CtraderStatusOut:
    """Save, then start the stream again on the new credentials (no app restart). It does
    not wait for cTrader: the drawer reads the status again to see the connection."""
    await _ctrader(state).creds.save(
        client_id=body.client_id,
        client_secret=body.client_secret,
        access_token=body.access_token,
        refresh_token=body.refresh_token,
    )
    await state.session.restart_role(SPOT_METALS)
    return ctrader_status(state)


@router.post("/ctrader/refresh", response_model=CtraderStatusOut)
async def refresh_ctrader(state: State) -> CtraderStatusOut:
    """A new access token for the refresh token now; 400 with cTrader's reason if not."""
    try:
        await _ctrader(state).creds.refresh()
    except CtraderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await state.session.restart_role(SPOT_METALS)
    return ctrader_status(state)


@router.delete("/ctrader/credentials", response_model=CtraderStatusOut)
async def forget_ctrader(state: State) -> CtraderStatusOut:
    """Drop both tokens and stop the stream; the client id and secret stay."""
    await _ctrader(state).creds.forget()
    await state.session.restart_role(SPOT_METALS)
    return ctrader_status(state)
