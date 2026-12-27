"""Describes every tunable parameter for the editor: kind, limits, choices, help text, the
fuller guide (each section's `guide`) and the seed default. Paths start with the section's
name (`nse.trend.ema_fast`)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import time
from typing import Any, Literal, get_args, get_origin

from pydantic import BaseModel
from pydantic.fields import FieldInfo

from tradedisha.core.parameters.guide import Guide, guide_for
from tradedisha.core.parameters.model import ParameterSet, ParamSection

Kind = Literal["number", "integer", "choice", "time"]
Value = float | int | str


@dataclass(frozen=True)
class FieldSpec:
    """One editable value as the Config drawer shows it; bounds are pydantic's, None if unset."""

    path: str  # "nse.bias.entry_threshold", "nse.signal.expiry_points.NIFTY.target"
    group: str  # "nse.bias"
    key: str  # the path without its group
    label: str  # the group's heading: its section's label and its name, "NIFTY · bias"
    kind: Kind
    help: str
    ge: float | None = None
    gt: float | None = None
    le: float | None = None
    lt: float | None = None
    choices: list[str] | None = None
    default: Value | None = None  # the seed's value (config/<section>/params.toml), if any
    higher: str | None = None  # what raising it does; later, for a time
    lower: str | None = None
    doc: str = ""  # "signal.md §7.2"
    optional: bool = False  # may be left empty: then `when_empty` applies
    when_empty: str | None = None  # what applies while it is empty, as shown ("08:00")


def _limits(info: FieldInfo) -> dict[str, float]:
    """The field's numeric bounds by name (ge, gt, le, lt); absent ones are left out."""
    out: dict[str, float] = {}
    for m in info.metadata:  # pydantic keeps each bound as an object with that attribute
        for name in ("ge", "gt", "le", "lt"):
            bound = getattr(m, name, None)
            if isinstance(bound, int | float):
                out[name] = float(bound)
    return out


def _shown(value: object) -> Value | None:
    if isinstance(value, time):
        return value.strftime("%H:%M")
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    return value


@dataclass(frozen=True)
class _Walk:
    """The section being walked: its name, heading and guide."""

    name: str
    label: str
    guide: Mapping[str, Guide]
    when_empty: Mapping[str, str]


def _spec(sec: _Walk, rel: str, info: FieldInfo, help_text: str, default: object) -> FieldSpec:
    """The field's editor kind from its annotation (a Literal is a choice, a time a time, a
    time or nothing a time that may be left empty), with the guide's raise/lower text; only
    numbers carry bounds. `rel` is its path in the section."""
    group_name, key = rel.split(".", 1)
    path, group = f"{sec.name}.{rel}", f"{sec.name}.{group_name}"
    # a group named as its section (bullion's `bullion`) is headed by the section alone
    label = sec.label if group_name == sec.name else f"{sec.label} · {group_name}"
    annotation: Any = info.annotation
    g = guide_for(sec.guide, rel)
    extra: dict[str, Any] = {
        "default": _shown(default),
        "higher": g.higher if g else None,
        "lower": g.lower if g else None,
        "doc": g.doc if g else "",
    }
    if get_origin(annotation) is Literal:
        choices = list(get_args(annotation))
        return FieldSpec(path, group, key, label, "choice", help_text, choices=choices, **extra)
    if annotation is time:
        return FieldSpec(path, group, key, label, "time", help_text, **extra)
    if annotation == (time | None):
        empty = sec.when_empty.get(path)
        return FieldSpec(
            path, group, key, label, "time", help_text, optional=True, when_empty=empty, **extra
        )
    kind: Kind = "integer" if annotation is int else "number"
    lim = _limits(info)
    return FieldSpec(
        path,
        group,
        key,
        label,
        kind,
        help_text,
        lim.get("ge"),
        lim.get("gt"),
        lim.get("le"),
        lim.get("lt"),
        **extra,
    )


_MISSING = object()


def _child(seed: object, name: str) -> object:
    """The same field in the seed, or `_MISSING` where the seed has no such key."""
    if isinstance(seed, BaseModel):
        return getattr(seed, name, _MISSING)
    if isinstance(seed, dict):
        return seed.get(name, _MISSING)
    return _MISSING


# Not typed in the editor: flipped one at a time by a switch, each a version.
SWITCHED = frozenset({"factors"})


def _walk(
    sec: _Walk, model: BaseModel, seed: object, prefix: str, inherited: str
) -> list[FieldSpec]:
    """Depth first through nested models and dicts of models; a leaf without a description
    of its own takes its parent field's (as `expiry_points.NIFTY.target` does)."""
    out: list[FieldSpec] = []
    for name, info in type(model).model_fields.items():
        value = getattr(model, name)
        path = f"{prefix}.{name}" if prefix else name
        if path in SWITCHED:
            continue
        help_text = info.description or inherited
        seeded = _child(seed, name)
        if isinstance(value, BaseModel):
            out += _walk(sec, value, seeded, path, help_text)
        elif isinstance(value, dict):
            for k, item in value.items():
                out += _walk(sec, item, _child(seeded, k), f"{path}.{k}", help_text)
        else:
            default = None if seeded is _MISSING else seeded
            out.append(_spec(sec, path, info, help_text, default))
    return out


def describe(
    params: ParameterSet,
    sections: Sequence[ParamSection],
    seeds: Mapping[str, BaseModel] | None = None,
    when_empty: Mapping[str, str] | None = None,
) -> list[FieldSpec]:
    """One entry per editable value of the app's `sections`, in their order and the order
    their groups and fields are declared.

    Takes the set in force because some fields are keyed by data (expiry points per index).
    `seeds` (each section as its seed file gives it) supplies each field's default; where a
    seed is missing or lacks a key, the default is None. `when_empty` says, by path, what
    applies while a value that may be left empty is (a setting's value, as shown).
    """
    out: list[FieldSpec] = []
    for s in sections:
        seed: object = (seeds or {}).get(s.name, _MISSING)
        walk = _Walk(s.name, s.label, s.guide, when_empty or {})
        out += _walk(walk, params.sections[s.name], seed, "", "")
    return out
