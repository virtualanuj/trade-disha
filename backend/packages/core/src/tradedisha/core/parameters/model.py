"""The tunable parameters (spec §3.2): core's own sections, the types every market shares,
and the set in force.

Each module owns a section of the parameters (`ParamSection`, declared by its `AppModule`):
core `hints`, `bank` and `news`; nse NIFTY's; bullion the metals'. A version is stored as
one JSON object keyed by section name, then by group (`{"core": {"hints": ...}, "nse":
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

from pydantic import BaseModel, ConfigDict, Field, model_validator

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
    """The price-trend group's votes on spot and futures candles (spec §8.1)."""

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
        10, ge=2, le=100, description="ATR period of the supertrend line, in minutes."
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


# Taken out of the bias (E50): the dollar-index proxy, its strength and its switches. A
# version saved with them still loads; they are dropped.
# E66: the US ETF votes went with Alpaca; their window is now `world_window_minutes`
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


class Hints(BaseModel):
    """When an open paper trade is hinted Book profit, Cut loss or Hold (enhancement 64,
    spec §10.6). Advice only: no trade is closed or changed. Index and bullion alike."""

    model_config = ConfigDict(extra="forbid")
    target_share: float = Field(
        0.8,
        gt=0,
        le=1,
        description=(
            "Book profit once the price has gone this share of the way from entry to target."
        ),
    )
    stop_share: float = Field(
        0.6,
        gt=0,
        le=1,
        description="Cut loss once the price has gone this share of the way from entry to stop.",
    )
    giveback_share: float = Field(
        0.5,
        gt=0,
        le=1,
        description=(
            "Book profit once the trade has given back this share of its best move since "
            "entry (still in profit)."
        ),
    )
    giveback_min_share: float = Field(
        0.4,
        gt=0,
        le=1,
        description=(
            "A give-back counts only after the best move reached this share of the way to "
            "target, so a small wobble near entry is not a reason to book."
        ),
    )
    square_off_minutes: int = Field(
        10,
        ge=0,
        le=120,
        description=(
            "Within this many minutes of the square-off: book a trade in profit, and cut one "
            "in loss that the bias no longer backs."
        ),
    )


class Bank(BaseModel):
    """The paper bank that funds paper trades (Milestone E17). Spec §10.5."""

    model_config = ConfigDict(extra="forbid")
    opening_balance: float = Field(
        2_500_000.0,
        gt=0,
        le=10_000_000_000,
        description=(
            "Rupees put into the paper bank. A paper trade opens only if the bank can block "
            "its money (an option's premium, a future's margin, plus cost). Raising this "
            "deposits the difference, lowering it withdraws it; P&L made so far is kept."
        ),
    )


class News(BaseModel):
    """The Headlines panel (spec §6.7). Display only: nothing here shapes a signal."""

    model_config = ConfigDict(extra="forbid")
    poll_seconds: int = Field(
        180,
        ge=30,
        le=3600,
        description=(
            "Seconds between asks to Upstox for headlines while logged in. Unlike the signal "
            "parameters, a change applies as soon as it is saved."
        ),
    )


# -- factor switches (Milestone E16) ---------------------------------------------------

OnOff = Literal["on", "off"]


def switch(label: str) -> OnOff:
    return Field("on", description=f"{label}: off leaves it out of the bias.")


def switched_off(switches: BaseModel) -> frozenset[str]:
    """The factors a set of switches turns off."""
    return frozenset(k for k, v in switches.model_dump().items() if v == "off")


class CoreParams(BaseModel):
    """Core's section: what every market shares (the hints on open trades, the paper bank,
    the headlines)."""

    model_config = ConfigDict(extra="forbid")
    hints: Hints = Field(default_factory=Hints)
    bank: Bank = Field(default_factory=Bank)
    news: News = Field(default_factory=News)


def core_from_flat(flat: Mapping[str, Any]) -> dict[str, Any]:
    """Core's groups of a version saved before the sections (one flat set)."""
    return {k: flat[k] for k in ("hints", "bank", "news") if k in flat}


# -- sections and the set in force ---------------------------------------------------------


@dataclass(frozen=True)
class ParamSection:
    """A module's section of the parameters, as the module declares it."""

    name: str  # its key in a stored version: core, nse, bullion
    label: str  # its heading in the Config drawer
    model: type[BaseModel]
    # its values in a version saved before the sections, from that version's flat set
    from_flat: Callable[[Mapping[str, Any]], dict[str, Any]]
    # what raising and lowering each field does, by its path in the section (`trend.ema_fast`)
    guide: Mapping[str, Guide] = field(default_factory=dict)
    # the factor switches' scopes as the engines name them -> their path in the section
    factor_scopes: Mapping[str, str] = field(default_factory=dict)


CORE_SECTION = ParamSection("core", "Shared", CoreParams, core_from_flat, CORE_GUIDE)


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
