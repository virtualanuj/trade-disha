"""Describes every tunable parameter for the editor: kind, limits, choices, help text, the
fuller guide (`guide.py`) and the seed default."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time
from typing import Any, Literal, get_args, get_origin

from pydantic import BaseModel
from pydantic.fields import FieldInfo

from tradedisha.core.parameters.guide import guide_for
from tradedisha.core.parameters.model import ParameterSet

Kind = Literal["number", "integer", "choice", "time"]
Value = float | int | str


@dataclass(frozen=True)
class FieldSpec:
    """One editable value as the Config drawer shows it; bounds are pydantic's, None if unset."""

    path: str  # "bias.entry_threshold", "signal.expiry_points.NIFTY.target"
    group: str  # "bias"
    key: str  # the path without its group
    kind: Kind
    help: str
    ge: float | None = None
    gt: float | None = None
    le: float | None = None
    lt: float | None = None
    choices: list[str] | None = None
    default: Value | None = None  # the seed's value (config/params.toml), if it has the key
    higher: str | None = None  # what raising it does; later, for a time
    lower: str | None = None
    doc: str = ""  # "signal.md §6.2"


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


def _spec(path: str, info: FieldInfo, help_text: str, default: object) -> FieldSpec:
    """The field's editor kind from its annotation (a Literal is a choice, a time a time),
    with the guide's raise/lower text; only numbers carry bounds."""
    group, key = path.split(".", 1)
    annotation: Any = info.annotation
    g = guide_for(path)
    extra: dict[str, Any] = {
        "default": _shown(default),
        "higher": g.higher if g else None,
        "lower": g.lower if g else None,
        "doc": g.doc if g else "",
    }
    if get_origin(annotation) is Literal:
        choices = list(get_args(annotation))
        return FieldSpec(path, group, key, "choice", help_text, choices=choices, **extra)
    if annotation is time:
        return FieldSpec(path, group, key, "time", help_text, **extra)
    kind: Kind = "integer" if annotation is int else "number"
    lim = _limits(info)
    return FieldSpec(
        path,
        group,
        key,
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


# Not typed in the editor: flipped one at a time by a switch, each a version (E16).
SWITCHED = frozenset({"factors"})


def _walk(model: BaseModel, seed: object, prefix: str, inherited: str) -> list[FieldSpec]:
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
            out += _walk(value, seeded, path, help_text)
        elif isinstance(value, dict):
            for k, item in value.items():
                out += _walk(item, _child(seeded, k), f"{path}.{k}", help_text)
        else:
            default = None if seeded is _MISSING else seeded
            out.append(_spec(path, info, help_text, default))
    return out


def describe(params: ParameterSet, seed: ParameterSet | None = None) -> list[FieldSpec]:
    """One entry per editable value, in the order the groups and fields are declared.

    Takes the set in force because some fields are keyed by data (expiry points per index).
    `seed` (the set `config/params.toml` gives) supplies each field's default; without it,
    or where it lacks a key, the default is None.
    """
    return _walk(params, seed if seed is not None else _MISSING, "", "")
