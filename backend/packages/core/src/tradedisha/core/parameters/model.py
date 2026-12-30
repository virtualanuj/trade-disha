"""The tunable parameters (spec §3.2): core's own sections, the types every market shares,
and the set in force.

Each module owns a section of the parameters (`ParamSection`, declared by its `AppModule`):
core `news`; trade `hints` and `bank`; nse NIFTY's; bullion the metals'. A version is stored as
one JSON object keyed by section name, then by group (`{"core": {"news": ...}, "nse":
...}`). `ParameterSet` is the version in force: the app's sections, typed, and the stored
sections of modules the app does not load, kept as they were. Components take their own
section (`params.section(NseParams)`), never the whole set.

Units: percentages are percent (30 means 30 %), times are IST "HH:MM", durations are
minutes unless the name says seconds, and prices are rupees.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import time
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator,
)

from tradedisha.core.parameters.guide import CORE_GUIDE, Guide


def parse_time(v: object) -> object:
    """ "15:00" as typed, or "15:00:00" as stored; anything else is left to the validator."""
    if isinstance(v, str):
        try:
            return time.fromisoformat(v.strip())
        except ValueError:
            return v
    return v


class Trend(BaseModel):
    """The price-trend group's votes on spot and futures candles (spec §19.1)."""

    model_config = ConfigDict(extra="forbid")
    ema_fast: int = Field(
        9,
        ge=2,
        le=200,
        description="Minutes in the fast EMA of spot closes. Must be smaller than the slow EMA.",
    )
    ema_slow: int = Field(21, ge=3, le=400, description="Minutes in the slow EMA of spot closes.")
    ema_k: float = Field(
        8.0,
        gt=0,
        description=(
            "Steepness of the EMA-separation score (tanh of this times the separation in % "
            "of the slow EMA)."
        ),
    )
    vwap_full_pct: float = Field(
        0.3, gt=0, description="Distance of futures from VWAP, in %, that counts as full strength."
    )
    supertrend_period: int = Field(
        20, ge=2, le=100, description="ATR period of the supertrend line, in minutes."
    )
    supertrend_mult: float = Field(
        3.0, gt=0, description="ATR multiple the supertrend line trails the price by."
    )
    supertrend_ramp_bars: int = Field(
        3, ge=1, description="Bars after a supertrend flip until its vote is at full strength."
    )

    @model_validator(mode="after")
    def _fast_below_slow(self) -> Trend:
        if self.ema_fast >= self.ema_slow:
            raise ValueError("ema_fast must be smaller than ema_slow")
        return self


# No longer in the bias: the dollar-index proxy and the US ETF votes, with their strengths and
# switches. An older saved version that has them still loads; they are dropped.
RETIRED_MACRO = (
    "dollar_full_pct",
    "us_window_minutes",
    "us_metal_full_pct",
    "us_dollar_full_pct",
    "us_real_yield_full_pct",
    "us_miners_full_pct",
)
RETIRED_FACTORS = ("dollar_index", "us_metal", "us_dollar", "us_real_yield", "us_miners")


def drop_retired(data: object, names: tuple[str, ...]) -> object:
    """A stored version's section without the retired `names`, so it still loads."""
    if isinstance(data, dict) and any(n in data for n in names):
        return {k: v for k, v in data.items() if k not in names}
    return data


class News(BaseModel):
    """The Headlines panel (spec §11). Display only: nothing here shapes a signal."""

    model_config = ConfigDict(extra="forbid")
    poll_seconds: int = Field(
        900,
        ge=30,
        le=3600,
        description=(
            "Seconds between asks to Upstox for headlines while logged in. Unlike the signal "
            "parameters, a change applies as soon as it is saved."
        ),
    )


def parse_optional_time(v: object) -> object:
    """As `parse_time`, with nothing typed (an empty box) as no value."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    return parse_time(v)


class Storage(BaseModel):
    """Where the recorded market data is kept (spec §8.4). Nothing here shapes a signal."""

    model_config = ConfigDict(extra="forbid")
    move_time: time | None = Field(
        None,
        description=(
            "When the days before today are moved out of the database into day files, IST; "
            "an app started later moves them at its start. Empty, the time in the .env file "
            "(TRADEDISHA_MOVE_MARKET_DATA_TIME, 08:00 unless set) is used. A change applies "
            "within five minutes of being saved, to a day not yet moved."
        ),
    )

    _parse = field_validator("move_time", mode="before")(parse_optional_time)

    @model_serializer(mode="wrap")
    def _unset_is_absent(self, dump: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """A time not set is not stored at all, so a version saved before this group and one
        saved after it with nothing set hold the same values."""
        out: dict[str, Any] = dump(self)
        return {k: v for k, v in out.items() if v is not None}


# -- factor switches ---------------------------------------------------

OnOff = Literal["on", "off"]


def switch(label: str, default: OnOff = "on") -> OnOff:
    return Field(default, description=f"{label}: off leaves it out of the bias.")


def switched_off(switches: BaseModel) -> frozenset[str]:
    """The factors a set of switches turns off."""
    return frozenset(k for k, v in switches.model_dump().items() if v == "off")


class CoreParams(BaseModel):
    """Core's section: what every app has (the headlines, where the recorded data is kept)."""

    model_config = ConfigDict(extra="forbid")
    news: News = Field(default_factory=News)
    storage: Storage = Field(default_factory=Storage)

    @model_serializer(mode="wrap")
    def _unset_is_absent(self, dump: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """The storage group with nothing set is not stored (`Storage`)."""
        out: dict[str, Any] = dump(self)
        if not out.get("storage"):
            out.pop("storage", None)
        return out


def core_from_flat(flat: Mapping[str, Any]) -> dict[str, Any]:
    """Core's groups of a version saved before the sections (one flat set)."""
    return {k: flat[k] for k in ("news",) if k in flat}


# -- sections and the set in force ---------------------------------------------------------


@dataclass(frozen=True)
class ParamSection:
    """A module's section of the parameters, as the module declares it."""

    name: str  # its key in a stored version: core, nse, bullion, trade
    label: str  # its heading in the Config drawer
    model: type[BaseModel]
    # its values in a version saved before the sections, from that version's flat set
    from_flat: Callable[[Mapping[str, Any]], dict[str, Any]]
    # what raising and lowering each field does, by its path in the section (`trend.ema_fast`)
    guide: Mapping[str, Guide] = field(default_factory=dict)
    # the factor switches' scopes as the engines name them -> their path in the section
    factor_scopes: Mapping[str, str] = field(default_factory=dict)
    # no market's: a revert leaves it alone unless asked for the shared settings too
    shared: bool = False


CORE_SECTION = ParamSection("core", "Shared", CoreParams, core_from_flat, CORE_GUIDE, shared=True)

# Groups that left core's section for another package's, by that section's name. A
# version, or a home's seed file, from before the move still holds them in core's.
MOVED_FROM_CORE: Mapping[str, tuple[str, ...]] = {"trade": ("hints", "bank")}


@dataclass(frozen=True)
class ParameterSet:
    """The parameters in force: the app's sections by name, typed, and the stored sections
    of modules the app does not load (`others`), kept as they were and written back on
    every save."""

    sections: Mapping[str, BaseModel]
    others: Mapping[str, Any] = field(default_factory=dict)

    def section[T: BaseModel](self, model: type[T]) -> T:
        """The section of type `model`: a component's own parameters."""
        for s in self.sections.values():
            if isinstance(s, model):
                return s
        raise KeyError(f"no {model.__name__} section in the parameters")

    @property
    def core(self) -> CoreParams:
        return self.section(CoreParams)

    def with_section(self, name: str, value: BaseModel) -> ParameterSet:
        """The same set with section `name` replaced."""
        return ParameterSet({**self.sections, name: value}, self.others)

    def values(self) -> dict[str, Any]:
        """The app's sections as JSON (what the API and the editor see)."""
        return {name: s.model_dump(mode="json") for name, s in self.sections.items()}

    def dump(self) -> dict[str, Any]:
        """Everything a stored version holds: the app's sections, then the others."""
        return {**self.values(), **self.others}
