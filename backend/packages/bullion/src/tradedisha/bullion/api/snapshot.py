"""MCX tabs: gold and silver MCX futures, and the NSE gold and silver ETFs for the rates strip.
Spec §6.6."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from tradedisha.core.api.analysis import BiasPoint, CandleOut, OverlayOut, bias_points, candle_out
from tradedisha.core.api.deps import State
from tradedisha.core.app_state import AppState
from tradedisha.core.indicators.series import vwap_series
from tradedisha.core.market.candles import Candle
from tradedisha.core.market.quotes import price_ago
from tradedisha.core.store.ticks import day_bounds_ms

router = APIRouter()


class BullionMetalOut(BaseModel):
    """One MCX contract's card (`market/bullion.py:MetalSnapshot`): the near future's quote,
    the next month's for the calendar spread, and the year's range. `metal` is the
    contract, so a mini's is GOLDM or SILVERM."""

    metal: str
    trading_symbol: str
    expiry: date | None
    lot_size: int
    ltp: float | None
    prev_close: float | None
    change: float | None
    change_pct: float | None
    day_open: float | None
    day_high: float | None
    day_low: float | None
    range_pos: float | None
    atp: float | None
    volume: int | None
    oi: int | None
    bid: float | None
    ask: float | None
    bid_qty: int | None
    ask_qty: int | None
    spread: float | None
    tbq: int | None
    tsq: int | None
    buy_sell_ratio: float | None
    range_high: float | None
    range_low: float | None
    lower_circuit: float | None
    upper_circuit: float | None
    next_symbol: str | None
    next_expiry: date | None
    next_ltp: float | None
    calendar_spread: float | None
    calendar_spread_pct: float | None
    updated_ts: int | None
    point_value: int = 0  # rupees per point per lot
    ago_5m: float | None = None  # the price five minutes ago, for the top bar (E70)


class BullionEtfOut(BaseModel):
    """GOLDBEES / SILVERBEES: an NSE ETF shown under its metal; display only."""

    metal: str
    symbol: str
    ltp: float | None
    prev_close: float | None
    change: float | None
    change_pct: float | None
    day_open: float | None
    day_high: float | None
    day_low: float | None
    range_pos: float | None
    atp: float | None
    volume: int | None
    bid: float | None
    ask: float | None
    bid_qty: int | None
    ask_qty: int | None
    spread: float | None
    range_high: float | None
    range_low: float | None
    updated_ts: int | None


class BullionOut(BaseModel):
    metals: list[BullionMetalOut]
    ratio: float | None
    etfs: list[BullionEtfOut] = []


class BullionCandlesOut(BaseModel):
    metal: str
    candles: list[CandleOut]
    overlays: list[OverlayOut]
    bias: list[BiasPoint] = []  # today's stored bias per minute, for the chart's hover (E63)


def bullion_out(state: AppState) -> BullionOut:
    """Every contract's card, the gold/silver ratio and the NSE ETFs. The ETFs show even
    without bullion loaded (they are NSE ticks); the metals need it (live, or a bullion
    replay)."""
    etf_tracker = state.session.etfs
    etfs = [BullionEtfOut(**asdict(e)) for e in etf_tracker.snapshot()] if etf_tracker else []
    tracker = state.session.bullion
    if tracker is None:
        return BullionOut(metals=[], ratio=None, etfs=etfs)
    snap = tracker.snapshot()
    now = state.clock.now_ms()
    metals = [
        BullionMetalOut(**asdict(m), ago_5m=price_ago(tracker.closed_candles(m.metal), now))
        for m in snap.metals
    ]
    return BullionOut(metals=metals, ratio=snap.ratio, etfs=etfs)


def vwap_overlays(candles: list[Candle]) -> list[OverlayOut]:
    """A VWAP-only line per candle, running from the first one given: pass the whole day
    and slice after, or the line restarts at the slice."""
    return [
        OverlayOut(
            t=c.minute_ts, ema_fast=None, ema_slow=None, vwap=v, supertrend=None, supertrend_dir=0
        )
        for c, v in zip(candles, vwap_series(candles), strict=True)
    ]


def bullion_candles(state: AppState, metal: str, minutes: int) -> BullionCandlesOut:
    """The near contract's closed candles with a VWAP line from the first one of the day,
    and the contract's bias at each minute stored today."""
    tracker = state.session.bullion
    day = tracker.closed_candles(metal) if tracker else []
    overlays = vwap_overlays(day)[-minutes:]
    desk = state.session.bullion_desk
    today = day_bounds_ms(state.clock.today())
    points = bias_points(desk.bias.history(metal, *today))[-minutes:] if desk else []
    return BullionCandlesOut(
        metal=metal,
        candles=[candle_out(c) for c in day[-minutes:]],
        overlays=overlays,
        bias=points,
    )


def all_bullion_candles(state: AppState, minutes: int) -> list[BullionCandlesOut]:
    tracker = state.session.bullion
    return [bullion_candles(state, m, minutes) for m in (tracker.contracts if tracker else {})]


@router.get("/bullion", response_model=BullionOut)
async def bullion(state: State) -> BullionOut:
    """Gold and silver snapshot; no metals without the live feed."""
    return bullion_out(state)


@router.get("/bullion/{metal}/candles", response_model=BullionCandlesOut)
async def candles(metal: str, state: State, minutes: int = 900) -> BullionCandlesOut:
    tracker = state.session.bullion
    key = metal.upper()
    if tracker is None or key not in tracker.contracts:
        raise HTTPException(status_code=404, detail=f"no bullion contract for {metal}")
    return bullion_candles(state, key, minutes)
