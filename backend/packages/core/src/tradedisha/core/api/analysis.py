"""Candles with overlays, bias with evidence, and the tunable parameters."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from tradedisha.core.api.deps import State
from tradedisha.core.app_state import AppState
from tradedisha.core.engine.bias_common import BiasComputed, OverlayPoint
from tradedisha.core.events import ParametersChanged
from tradedisha.core.indicators.chart import ChartPoint
from tradedisha.core.market.candles import Candle
from tradedisha.core.parameters import ParameterValidationError
from tradedisha.core.parameters.model import ParameterSet
from tradedisha.core.parameters.schema import describe
from tradedisha.core.parameters.service import load_file
from tradedisha.core.store.config_versions import ConfigVersion
from tradedisha.core.store.ticks import day_bounds_ms

router = APIRouter()


# -- schemas -------------------------------------------------------------------


class CandleOut(BaseModel):
    """A closed (or forming) bar as the page draws it; `t` is the bar's start, epoch ms.
    `synthetic`: a carried-forward bar for a minute with no ticks (spec §7.1)."""

    t: int
    o: float
    h: float
    l: float  # noqa: E741
    c: float
    v: int
    synthetic: bool
    # Buyer- and seller-initiated volume (Milestone E8); None where the candle has no side
    # information: an index, or a minute backfilled from the candle API.
    bv: int | None = None
    sv: int | None = None


class OverlayOut(BaseModel):
    """The chart lines at one bar: EMAs, VWAP and Supertrend, None while warming up.
    `supertrend_dir`: +1 price above the line, -1 below, 0 not yet known."""

    t: int
    ema_fast: float | None
    ema_slow: float | None
    vwap: float | None
    supertrend: float | None
    supertrend_dir: int


class ChartOut(BaseModel):
    """A chart at one interval (E27): closed bars, the lines at each, and the volume bars
    (an index's future, or the metal itself) for VWAP and net volume."""

    name: str
    interval: Literal["10s", "30s", "1m", "5m"]
    candles: list[CandleOut]
    overlays: list[OverlayOut]
    vol_candles: list[CandleOut]


class BiasPoint(BaseModel):
    """A market's bias at one minute close, without the evidence."""

    t: int
    bias: float
    label: str
    strength: int


class CandlesResponse(BaseModel):
    index: str
    spot_key: str
    candles: list[CandleOut]
    overlays: list[OverlayOut]
    fut_candles: list[CandleOut] = []  # the near-month future's, for net volume
    bias: list[BiasPoint] = []  # today's stored bias per minute, for the chart's hover (E63)


class EvidenceInfoOut(BaseModel):
    """Where an evidence row's data comes from (E48); absent from biases stored before."""

    source: str
    hours: str = ""
    data_from: int | None = None
    data_to: int | None = None
    last_tick_ts: int | None = None


class IndicatorOut(BaseModel):
    """One evidence row of a bias: the indicator's score (-1 bearish to +1 bullish), its
    effective weight and what it added (0 unless `quality` is ok and it is switched on)."""

    name: str
    group: str
    score: float
    note: str
    quality: str
    value: dict[str, float]
    weight: float
    contribution: float
    enabled: bool = True  # False: switched off in the Evidence panel (E15); absent before
    info: EvidenceInfoOut | None = None


class BiasOut(BaseModel):
    """An index's or metal's bias at a minute close with its full evidence (spec §8.4):
    `bias` in [-1, +1], `strength` its size as 0 to 100."""

    index: str
    minute_ts: int
    bias: float
    label: str
    strength: int
    is_expiry_day: bool
    group_scores: dict[str, float]
    group_weights: dict[str, float]
    indicators: list[IndicatorOut]


class ParametersOut(BaseModel):
    version: int
    tag: str
    created_ts: int
    params: ParameterSet


class ParameterFieldOut(BaseModel):
    """One editable value for the Config drawer's typed editor: bounds, choices, the seed's
    default, and the raise / lower help (`parameters/guide.py`)."""

    path: str
    group: str
    key: str
    kind: str
    help: str
    ge: float | None
    gt: float | None
    le: float | None
    lt: float | None
    choices: list[str] | None
    default: float | int | str | None
    higher: str | None
    lower: str | None
    doc: str


class ParametersIn(BaseModel):
    tag: str
    params: dict[str, Any]


class RevertIn(BaseModel):
    tag: str | None = None


class ConfigVersionOut(BaseModel):
    """A stored parameter version without its values; `active`: the one in force (the
    highest). `source` is seed, edit or revert."""

    version: int
    tag: str
    created_ts: int
    source: str
    reverted_from: int | None
    active: bool


class ConfigVersionDetail(ConfigVersionOut):
    params: dict[str, Any]  # as stored; an old version may not match today's fields


class ReloadError(BaseModel):
    field: str
    message: str


# -- converters ------------------------------------------------------------------


def candle_out(c: Candle) -> CandleOut:
    """A candle in the short field names every frame and chart response uses."""
    return CandleOut(
        t=c.minute_ts,
        o=c.open,
        h=c.high,
        l=c.low,
        c=c.close,
        v=c.volume,
        synthetic=c.synthetic,
        bv=c.buy_volume,
        sv=c.sell_volume,
    )


def overlay_out(o: OverlayPoint | ChartPoint) -> OverlayOut:
    """The bias engine's minute lines or a chart interval's (E27): the same shape."""
    return OverlayOut(
        t=o.minute_ts,
        ema_fast=o.ema_fast,
        ema_slow=o.ema_slow,
        vwap=o.vwap,
        supertrend=o.supertrend,
        supertrend_dir=o.supertrend_dir,
    )


def bias_out(b: BiasComputed) -> BiasOut:
    """A computed bias with each contribution flattened into its evidence row."""
    return BiasOut(
        index=b.index,
        minute_ts=b.minute_ts,
        bias=b.bias.bias,
        label=b.bias.label,
        strength=b.bias.strength,
        is_expiry_day=b.bias.is_expiry_day,
        group_scores=dict(b.bias.group_scores),
        group_weights=dict(b.bias.group_weights),
        indicators=[
            IndicatorOut(
                **asdict(c.result),
                weight=c.weight,
                contribution=c.contribution,
                enabled=c.enabled,
            )
            for c in b.bias.contributions
        ],
    )


def bias_points(rows: list[sqlite3.Row]) -> list[BiasPoint]:
    """Stored `bias_minutes` rows (`BiasStore.read_day`) as the page's points."""
    return [
        BiasPoint(t=r["minute_ts"], bias=r["bias"], label=r["label"], strength=r["strength"])
        for r in rows
    ]


def candles_response(state: AppState, index: str, minutes: int) -> CandlesResponse:
    """The last `minutes` closed 1-minute candles of an index's spot and future, and the
    bias engine's lines (none before the feed starts). `index` must be resolved."""
    r = state.session.resolved[index]
    candles = state.session.candles.closed(r.spot.instrument_key)[-minutes:]
    fut = state.session.candles.closed(r.future.instrument_key)[-minutes:]
    engine = state.session.bias
    overlays = engine.overlays.get(index, [])[-minutes:] if engine else []
    today = day_bounds_ms(state.clock.today())
    points = bias_points(engine.history(index, *today))[-minutes:] if engine else []
    return CandlesResponse(
        index=index,
        spot_key=r.spot.instrument_key,
        candles=[candle_out(c) for c in candles],
        overlays=[overlay_out(o) for o in overlays],
        fut_candles=[candle_out(c) for c in fut],
        bias=points,
    )


def parameters_out(state: AppState) -> ParametersOut:
    cur = state.params.current
    return ParametersOut(
        version=cur.version, tag=cur.tag, created_ts=cur.created_ts, params=cur.params
    )


def _version_out(state: AppState, v: ConfigVersion) -> ConfigVersionOut:
    """A stored version, marked active when it is the one in force."""
    return ConfigVersionOut(
        version=v.version,
        tag=v.tag,
        created_ts=v.created_ts,
        source=v.source,
        reverted_from=v.reverted_from,
        active=v.version == state.params.current.version,
    )


async def _announce(state: AppState) -> ParametersOut:
    """Tell the screens; engines read the new set themselves at the next minute close
    of the market clock (in replay, the recorded day's)."""
    next_minute = (state.clock.now_ms() // 60_000 + 1) * 60_000
    await state.events.publish(ParametersChanged(state.params.current.version, next_minute))
    return parameters_out(state)


def _index(state: AppState, index: str) -> str:
    key = index.upper()
    if key not in state.session.resolved:
        raise HTTPException(status_code=404, detail=f"unknown index {index}")
    return key


# -- routes -----------------------------------------------------------------------


@router.get("/candles/{index}", response_model=CandlesResponse)
async def candles(index: str, state: State, minutes: int = 375) -> CandlesResponse:
    return candles_response(state, _index(state, index), max(1, min(minutes, 400)))


@router.get("/chart/{name}", response_model=ChartOut)
async def chart(
    name: str, state: State, interval: Literal["10s", "30s", "1m", "5m"] = "1m"
) -> ChartOut:
    """A chart's closed bars at one interval (E27): an index, a metal or a spot symbol
    (XAUUSD, E67); 404 for a name the session has no chart for. The bar still forming
    comes only over the socket."""
    try:
        price, vol, lines = state.session.chart.bars(name.upper(), interval)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no chart for {name}") from None
    return ChartOut(
        name=name.upper(),
        interval=interval,
        candles=[candle_out(c) for c in price],
        overlays=[overlay_out(o) for o in lines],
        vol_candles=[candle_out(c) for c in vol],
    )


@router.get("/bias/{index}", response_model=BiasOut | None)
async def bias(index: str, state: State) -> BiasOut | None:
    key = _index(state, index)
    engine = state.session.bias
    latest = engine.latest.get(key) if engine else None
    return bias_out(latest) if latest else None


@router.get("/bias/{index}/history", response_model=list[BiasPoint])
async def bias_history(index: str, state: State, day: date | None = None) -> list[BiasPoint]:
    """An index's stored bias per minute over an IST day (today by the market clock);
    empty before the feed starts."""
    key = _index(state, index)
    engine = state.session.bias
    if engine is None:
        return []
    start, end = day_bounds_ms(day or state.clock.today())
    return bias_points(engine.history(key, start, end))


@router.get("/parameters", response_model=ParametersOut)
async def parameters(state: State) -> ParametersOut:
    return parameters_out(state)


@router.get("/parameters/schema", response_model=list[ParameterFieldOut])
async def parameters_schema(state: State) -> list[ParameterFieldOut]:
    try:  # the defaults shown are the seed file's; without it there are none (fail soft)
        seed: ParameterSet | None = load_file(state.params.seed_path)
    except ParameterValidationError:
        seed = None
    return [ParameterFieldOut(**asdict(f)) for f in describe(state.params.params, seed)]


@router.put(
    "/parameters",
    response_model=ParametersOut,
    responses={422: {"model": list[ReloadError]}},
)
async def save_parameters(body: ParametersIn, state: State) -> ParametersOut:
    """Save edited values as a new version; it applies from the next minute close."""
    try:
        state.params.save_values(body.params, body.tag)
    except ParameterValidationError as e:
        raise HTTPException(status_code=422, detail=e.errors) from e
    return await _announce(state)


@router.get("/parameters/versions", response_model=list[ConfigVersionOut])
async def parameter_versions(state: State) -> list[ConfigVersionOut]:
    return [_version_out(state, v) for v in state.params.versions()]


@router.get("/parameters/versions/{version}", response_model=ConfigVersionDetail)
async def parameter_version(version: int, state: State) -> ConfigVersionDetail:
    """One version with its values as stored, not re-validated against today's model."""
    v = state.params.get(version)
    if v is None:
        raise HTTPException(status_code=404, detail=f"there is no config version {version}")
    return ConfigVersionDetail(
        **_version_out(state, v).model_dump(), params=json.loads(v.params_json)
    )


@router.post(
    "/parameters/versions/{version}/revert",
    response_model=ParametersOut,
    responses={422: {"model": list[ReloadError]}},
)
async def revert_parameters(version: int, body: RevertIn, state: State) -> ParametersOut:
    """Put an old version's values back in force, as a new version."""
    try:
        state.params.revert(version, body.tag)
    except ParameterValidationError as e:
        raise HTTPException(status_code=422, detail=e.errors) from e
    return await _announce(state)


# -- factor switches (Milestone E16) ------------------------------------------------


class FactorIn(BaseModel):
    enabled: bool


@router.put(
    "/parameters/factors/{scope}/{name}",
    response_model=ParametersOut,
    responses={422: {"model": list[ReloadError]}},
)
async def set_factor(scope: str, name: str, body: FactorIn, state: State) -> ParametersOut:
    """Switch one factor of an index's or metal's bias on or off: a new version, tagged
    `Factor NIFTY.pcr: off`, from the next minute close. No version when already so."""
    before = state.params.current.version
    try:
        after = state.params.set_factor(scope, name, enabled=body.enabled).version
    except ParameterValidationError as e:
        raise HTTPException(status_code=422, detail=e.errors) from e
    return await _announce(state) if after != before else parameters_out(state)
