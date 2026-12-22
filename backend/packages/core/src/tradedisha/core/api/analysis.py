"""The shapes every market's candles, charts and bias share; the charts; the tunable
parameters. A market's own candle and bias routes are its own (`nse:api/candles.py`)."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import asdict
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from tradedisha.core.api.deps import AdminOnly, CurrentUser, State
from tradedisha.core.app_state import AppState
from tradedisha.core.engine.bias_common import BiasComputed, OverlayPoint
from tradedisha.core.events import ParametersChanged
from tradedisha.core.indicators.chart import ChartPoint
from tradedisha.core.market.candles import Candle
from tradedisha.core.parameters import ParameterValidationError
from tradedisha.core.parameters.schema import describe
from tradedisha.core.store.config_versions import ConfigVersion
from tradedisha.core.store.users import OWNER, User

router = APIRouter()


# -- schemas -------------------------------------------------------------------


class CandleOut(BaseModel):
    """A closed (or forming) bar as the page draws it; `t` is the bar's start, epoch ms.
    `synthetic`: a carried-forward bar for a minute with no ticks (spec §5.2)."""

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
    """An index's or metal's bias at a minute close with its full evidence (spec §7.2):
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


class SectionOut(BaseModel):
    """A parameter section: its stored name ("nse") and its name on the screens ("NIFTY").
    `shared`: no market's (core's, the trades'), so a revert restores it only when asked."""

    name: str
    label: str
    shared: bool


class ParametersOut(BaseModel):
    version: int
    tag: str
    created_ts: int
    params: dict[str, Any]  # by section: "core", each market's, the trades'
    sections: list[SectionOut]  # the sections this app loads, in `params`' order


class ParameterFieldOut(BaseModel):
    """One editable value for the Config drawer's typed editor: bounds, choices, the seed's
    default, and the raise / lower help (`parameters/guide.py`)."""

    path: str
    group: str
    key: str
    label: str  # the group's heading, "NIFTY · trend"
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
    shared: bool = False  # also restore the shared sections (headlines, hints, bank)


class ConfigVersionOut(BaseModel):
    """A stored parameter version without its values; `active`: the one in force (the
    highest). `source` is seed, edit or revert."""

    version: int
    tag: str
    created_ts: int
    source: str
    reverted_from: int | None
    active: bool
    changed: list[SectionOut]  # the sections whose values differ from the version before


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


def hidden_sections(state: AppState, user: User) -> set[str]:
    """The sections a viewer is not shown: the trades' and the bank's."""
    if user.can_trade:
        return set()
    return {m.name for m in state.session.modules if m.traders_only}


def parameters_out(state: AppState, user: User = OWNER) -> ParametersOut:
    cur = state.params.current
    hidden = hidden_sections(state, user)
    return ParametersOut(
        version=cur.version,
        tag=cur.tag,
        created_ts=cur.created_ts,
        params={k: v for k, v in cur.params.values().items() if k not in hidden},
        sections=[_section_out(state, n) for n in cur.params.sections if n not in hidden],
    )


def _section_out(state: AppState, name: str) -> SectionOut:
    p = state.params
    return SectionOut(name=name, label=p.label(name), shared=p.is_shared(name))


def _version_out(
    state: AppState, v: ConfigVersion, changed: Sequence[str] = ()
) -> ConfigVersionOut:
    """A stored version, marked active when it is the one in force, with the sections it
    changed (`ParameterService.changes`)."""
    return ConfigVersionOut(
        version=v.version,
        tag=v.tag,
        created_ts=v.created_ts,
        source=v.source,
        reverted_from=v.reverted_from,
        active=v.version == state.params.current.version,
        changed=[_section_out(state, name) for name in changed],
    )


async def _announce(state: AppState) -> ParametersOut:
    """Tell the screens; engines read the new set themselves at the next minute close
    of the market clock (in replay, the recorded day's)."""
    next_minute = (state.clock.now_ms() // 60_000 + 1) * 60_000
    await state.events.publish(ParametersChanged(state.params.current.version, next_minute))
    return parameters_out(state)


# -- routes -----------------------------------------------------------------------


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


@router.get("/parameters", response_model=ParametersOut)
async def parameters(state: State, user: CurrentUser) -> ParametersOut:
    return parameters_out(state, user)


@router.get("/parameters/schema", response_model=list[ParameterFieldOut], dependencies=[AdminOnly])
async def parameters_schema(state: State) -> list[ParameterFieldOut]:
    p = state.params  # the defaults shown are the seed files'; a bad one has none
    fields = describe(p.params, p.sections, p.seed_values())
    return [ParameterFieldOut(**asdict(f)) for f in fields]


@router.put(
    "/parameters",
    response_model=ParametersOut,
    responses={422: {"model": list[ReloadError]}},
    dependencies=[AdminOnly],
)
async def save_parameters(body: ParametersIn, state: State) -> ParametersOut:
    """Save edited values as a new version; it applies from the next minute close."""
    try:
        state.params.save_values(body.params, body.tag)
    except ParameterValidationError as e:
        raise HTTPException(status_code=422, detail=e.errors) from e
    return await _announce(state)


@router.get("/parameters/versions", response_model=list[ConfigVersionOut], dependencies=[AdminOnly])
async def parameter_versions(state: State) -> list[ConfigVersionOut]:
    changes = state.params.changes()
    return [_version_out(state, v, changes.get(v.version, ())) for v in state.params.versions()]


@router.get("/parameters/versions/{version}", response_model=ConfigVersionDetail)
async def parameter_version(version: int, state: State, user: CurrentUser) -> ConfigVersionDetail:
    """One version with its values by section, not re-validated against today's model (a
    version stored before the split per market is shown converted)."""
    v = state.params.get(version)
    if v is None:
        raise HTTPException(status_code=404, detail=f"there is no config version {version}")
    hidden = hidden_sections(state, user)
    changed = [n for n in state.params.changes().get(version, []) if n not in hidden]
    values = {n: x for n, x in state.params.values_of(v).items() if n not in hidden}
    return ConfigVersionDetail(**_version_out(state, v, changed).model_dump(), params=values)


@router.post(
    "/parameters/versions/{version}/revert",
    response_model=ParametersOut,
    responses={422: {"model": list[ReloadError]}},
    dependencies=[AdminOnly],
)
async def revert_parameters(version: int, body: RevertIn, state: State) -> ParametersOut:
    """Put an old version's values back in force, as a new version: this app's markets'
    sections, and the shared ones when `shared` is set."""
    try:
        state.params.revert(version, body.tag, shared=body.shared)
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
    dependencies=[AdminOnly],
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
