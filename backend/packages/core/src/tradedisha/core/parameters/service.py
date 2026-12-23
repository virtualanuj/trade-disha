"""The tunable parameters in force, and every version of them that was saved.

The database is the source of truth: each save is a new numbered, tagged version and the
highest version is in force. A version holds one object per section (`model.py`); the app
validates its own sections and keeps the others as stored, so a save in one app never wipes
another's. Each section's seed file (`config/<section>/params.toml`) supplies it for a
database that has none: version 1, or a version tagged `seed <section>` when an app first
runs on a database another app made. A version saved before the sections (one flat set) is
read through each installed section's `from_flat`; the first load saves it split, tagged
`split per market`, so no value changes. One saved while the hints and the bank were core's
(`MOVED_FROM_CORE`) is read with them in the trades' section, and saved so, tagged `trade
split out`, by whichever app loads it first. A save that fails validation changes nothing.
Spec §3.2.
"""

from __future__ import annotations

import contextlib
import json
import logging
import sqlite3
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from tradedisha.core.clock import epoch_ms_now
from tradedisha.core.parameters.model import (
    CORE_SECTION,
    MOVED_FROM_CORE,
    ParameterSet,
    ParamSection,
)
from tradedisha.core.store.config_versions import ConfigVersion, ConfigVersionStore, Source

log = logging.getLogger(__name__)

MAX_TAG = 60
SEED_TAG = "initial"
SPLIT_TAG = "split per market"
MOVED_TAG = "trade split out"
_MOVED_GROUPS = frozenset(g for groups in MOVED_FROM_CORE.values() for g in groups)


class ParameterValidationError(Exception):
    def __init__(self, errors: list[dict[str, str]]) -> None:
        super().__init__("invalid parameters")
        self.errors = errors


@dataclass(frozen=True)
class LoadedParameters:
    """The parameters in force and the saved version they came from."""

    params: ParameterSet
    version: int
    tag: str
    created_ts: int


def _format_errors(exc: ValidationError, prefix: str) -> list[dict[str, str]]:
    """Pydantic's errors as the editor shows them: a dotted field path from the section's
    name, and a plain message."""
    return [
        {
            "field": ".".join([prefix, *(str(p) for p in e["loc"])]),
            "message": e["msg"].removeprefix("Value error, "),
        }
        for e in exc.errors()
    ]


def validate_section(section: ParamSection, data: object) -> BaseModel:
    """`data` as the section's model; ParameterValidationError naming each bad field."""
    try:
        return section.model.model_validate(data)
    except ValidationError as e:
        raise ParameterValidationError(_format_errors(e, section.name)) from e


def _toml(text: str) -> dict[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ParameterValidationError([{"field": "<toml>", "message": str(e)}]) from e


def parse_section(section: ParamSection, text: str) -> BaseModel:
    """A section from its TOML (`config/<section>/params.toml`). Core's may be from a home
    made before its groups moved: those are left out (`ParameterService.seed` reads them)."""
    data = _toml(text)
    if section.name == CORE_SECTION.name:
        data = {k: v for k, v in data.items() if k not in _MOVED_GROUPS}
    return validate_section(section, data)


def load_section(section: ParamSection, path: Path) -> BaseModel:
    """Parse and validate a section's file; raises ParameterValidationError on failure."""
    if not path.exists():
        raise ParameterValidationError([{"field": "<file>", "message": f"{path} does not exist"}])
    return parse_section(section, path.read_text())


def is_flat(raw: object) -> bool:
    """A version saved before the sections: one flat set, with no `core` section."""
    return isinstance(raw, dict) and "core" not in raw


def moved_groups(source: object) -> dict[str, dict[str, Any]]:
    """The groups in `source` (core's stored section or seed file, or a flat version) that
    are another section's now, by that section's name."""
    if not isinstance(source, dict):
        return {}
    found = {
        section: {g: source[g] for g in groups if g in source}
        for section, groups in MOVED_FROM_CORE.items()
    }
    return {section: values for section, values in found.items() if values}


def _dump(params: ParameterSet) -> str:
    return json.dumps(params.dump(), separators=(",", ":"))


def _clean_tag(tag: str) -> str:
    """The tag trimmed; refused when empty or over MAX_TAG characters."""
    tag = tag.strip()
    if not tag:
        raise ParameterValidationError([{"field": "tag", "message": "a tag is required"}])
    if len(tag) > MAX_TAG:
        raise ParameterValidationError(
            [{"field": "tag", "message": f"at most {MAX_TAG} characters"}]
        )
    return tag


class ParameterService:
    """The version in force, read through `params` after `load()`; components take their
    own section of it as a callable, so a save applies at the next minute close. Every
    save, revert or factor flip is a new version: none is ever rewritten.
    """

    def __init__(
        self,
        conn: sqlite3.Connection,
        sections: Sequence[ParamSection],
        seeds: Mapping[str, Path],
        *,
        installed: Sequence[ParamSection] = (),
    ) -> None:
        """`sections` are the app's (core's first), `seeds` each one's seed file; a flat
        version is converted by every `installed` section, so the sections of a market this
        app does not load are kept for the app that does."""
        self.sections = list(sections)
        self.seeds = dict(seeds)
        self._installed = {s.name: s for s in (*installed, *sections)}
        self._store = ConfigVersionStore(conn)
        self._loaded: LoadedParameters | None = None

    # -- seeds -------------------------------------------------------------------------

    def seed(self, section: ParamSection) -> BaseModel:
        """The section from its seed file; ParameterValidationError when that is missing or
        invalid. A home made before the section's groups left core's has them in core's file."""
        path = self.seeds[section.name]
        core = self.seeds.get(CORE_SECTION.name)
        if section.name in MOVED_FROM_CORE and not path.exists() and core and core.exists():
            old = moved_groups(_toml(core.read_text())).get(section.name)
            if old:
                return validate_section(section, old)
        return load_section(section, path)

    def seed_values(self) -> dict[str, BaseModel]:
        """Each section's seed that loads (the editor's defaults; a bad file has none)."""
        out: dict[str, BaseModel] = {}
        for s in self.sections:
            try:
                out[s.name] = self.seed(s)
            except ParameterValidationError:
                continue
        return out

    # -- reading versions ----------------------------------------------------------------

    def nested(self, raw: object) -> dict[str, Any]:
        """A stored version's values by section. A flat one is converted by every installed
        section, and core's old groups are given to the sections they moved to, installed or
        not; what is converted is normalised by its section's model where it validates."""
        if not isinstance(raw, dict):
            return {}
        if is_flat(raw):
            out = {s.name: self._normal(s.name, s.from_flat(raw)) for s in self._installed.values()}
            moved = moved_groups(raw)
        else:
            out = dict(raw)
            moved = moved_groups(raw["core"])
            if moved:
                out["core"] = {k: v for k, v in raw["core"].items() if k not in _MOVED_GROUPS}
        for name, values in moved.items():
            # a section already there was saved since the move: core's old groups are then an
            # older build's defaults
            if name not in out:
                out[name] = self._normal(name, values)
        return out

    def _normal(self, name: str, data: dict[str, Any]) -> dict[str, Any]:
        """Converted values as their section's model stores them; kept as they are where it
        is not installed or refuses them (the app that loads it says why)."""
        section = self._installed.get(name)
        if section is not None:
            with contextlib.suppress(ParameterValidationError):
                return validate_section(section, data).model_dump(mode="json")
        return data

    def values_of(self, version: ConfigVersion) -> dict[str, Any]:
        """A stored version's values by section, as the API shows it."""
        return self.nested(json.loads(version.params_json))

    def _read(self, nested: Mapping[str, Any]) -> tuple[ParameterSet, list[str], list[str]]:
        """The app's sections of a stored version: (the set, the sections it lacks, which
        took their seed, and those no longer valid, which did too)."""
        sections: dict[str, BaseModel] = {}
        missing: list[str] = []
        invalid: list[str] = []
        for s in self.sections:
            if s.name not in nested:
                missing.append(s.name)
                sections[s.name] = self.seed(s)
                continue
            try:
                sections[s.name] = validate_section(s, nested[s.name])
            except ParameterValidationError as e:
                # saved by a build whose parameters this one no longer accepts
                log.error("parameters %s no longer valid (%s); using its file", s.name, e.errors)
                invalid.append(s.name)
                sections[s.name] = self.seed(s)
        others = {k: v for k, v in nested.items() if k not in sections}
        return ParameterSet(sections, others), missing, invalid

    def load(self) -> LoadedParameters:
        """The version in force. A database with none takes version 1 from the seed files;
        a flat version is saved split, as is one with the trades' groups in core's section; a
        section the version lacks or no longer accepts
        takes its seed, as a new version.

        Raises ParameterValidationError when a section is needed from its file and the file
        is missing or invalid.
        """
        latest = self._store.latest()
        if latest is None:
            first = ParameterSet({s.name: self.seed(s) for s in self.sections})
            return self._insert(first, SEED_TAG, "seed", None)
        raw = json.loads(latest.params_json)
        params, missing, invalid = self._read(self.nested(raw))
        reasons: list[str] = []
        if is_flat(raw):
            reasons.append(SPLIT_TAG)
        elif moved_groups(raw["core"]):
            reasons.append(MOVED_TAG)
        reasons += [f"seed {name}" for name in missing]
        if invalid:
            reasons.append(f"file defaults: v{latest.version} {', '.join(invalid)} no longer valid")
        if reasons:
            return self._insert(params, "; ".join(reasons), "seed", None)
        self._loaded = LoadedParameters(params, latest.version, latest.tag, latest.created_ts)
        log.info("parameters loaded: config v%d (%s)", latest.version, latest.tag)
        return self._loaded

    # -- saving --------------------------------------------------------------------------

    def save(
        self,
        params: ParameterSet,
        tag: str,
        *,
        source: Source = "edit",
        reverted_from: int | None = None,
    ) -> LoadedParameters:
        """Store `params` as the next version and put it in force."""
        tag = _clean_tag(tag)
        if self._loaded is not None and params == self._loaded.params:
            raise ParameterValidationError(
                [{"field": "<params>", "message": "nothing changed: these values are in force"}]
            )
        return self._insert(params, tag, source, reverted_from)

    def save_values(self, values: object, tag: str) -> LoadedParameters:
        """Validate values as they come from the editor (by section), then save them.

        A section left out keeps its values. The typed editor has no factor switches (they
        are flipped one at a time, see `set_factor`), so a section without `factors` keeps
        the switches in force. Sections of markets the app does not load are kept.
        """
        cur = self.current.params
        if not isinstance(values, dict):
            raise ParameterValidationError(
                [{"field": "<params>", "message": "expected the values by section"}]
            )
        sections: dict[str, BaseModel] = {}
        errors: list[dict[str, str]] = []
        for s in self.sections:
            data = values.get(s.name)
            if data is None:
                sections[s.name] = cur.sections[s.name]
                continue
            switches = getattr(cur.sections[s.name], "factors", None)
            if isinstance(data, dict) and isinstance(switches, BaseModel) and "factors" not in data:
                data = {**data, "factors": switches.model_dump(mode="json")}
            try:
                sections[s.name] = validate_section(s, data)
            except ParameterValidationError as e:
                errors += e.errors
        if errors:
            raise ParameterValidationError(errors)
        return self.save(ParameterSet(sections, cur.others), tag)

    def set_factor(self, scope: str, name: str, *, enabled: bool) -> LoadedParameters:
        """Switch one factor of an index's or metal's bias on or off, as a new version
        tagged `Factor NIFTY.pcr: off`. Nothing is saved when it is already so."""
        cur = self.current.params
        found = next(
            ((s, s.factor_scopes[scope]) for s in self.sections if scope in s.factor_scopes), None
        )
        if found is None:
            raise ParameterValidationError(
                [{"field": "factors", "message": f"{scope} is not a market of this app"}]
            )
        section, path = found
        attrs = path.split(".")
        chain: list[BaseModel] = [cur.sections[section.name]]
        for a in attrs:
            chain.append(getattr(chain[-1], a))
        switches = chain[-1]
        if name not in type(switches).model_fields:
            raise ParameterValidationError(
                [{"field": "factors", "message": f"{scope} has no factor {name}"}]
            )
        value = "on" if enabled else "off"
        if getattr(switches, name) == value:
            return self.current
        new = switches.model_copy(update={name: value})
        for parent, a in reversed(list(zip(chain[:-1], attrs, strict=True))):
            new = parent.model_copy(update={a: new})
        return self.save(cur.with_section(section.name, new), f"Factor {scope}.{name}: {value}")

    def revert(
        self, version: int, tag: str | None = None, *, shared: bool = False
    ) -> LoadedParameters:
        """Put an old version's values back in force, as a new version (spec §3.2): the
        sections of this app's markets, and the shared ones (core's, the trades') only when
        `shared`. A section
        the old version lacks, and every section of a market this app does not load, keeps
        its current values."""
        old = self._store.get(version)
        if old is None:
            raise ParameterValidationError(
                [{"field": "version", "message": f"there is no version {version}"}]
            )
        nested = self.values_of(old)
        cur = self.current.params
        sections = dict(cur.sections)
        for s in self.sections:
            if s.name in nested and (shared or not s.shared):
                sections[s.name] = validate_section(s, nested[s.name])
        return self.save(
            ParameterSet(sections, cur.others),
            tag or f"Revert to v{version}",
            source="revert",
            reverted_from=version,
        )

    def changes(self) -> dict[int, list[str]]:
        """Each version's sections whose values differ from the version before it, by
        version; the first version changed every section it holds. A version saved before
        the sections is compared as converted, so the split itself changes nothing."""
        out: dict[int, list[str]] = {}
        before: dict[str, Any] = {}
        for v in sorted(self._store.list(), key=lambda v: v.version):
            nested = self.values_of(v)
            out[v.version] = [k for k, values in nested.items() if values != before.get(k)]
            before = nested
        return out

    def is_shared(self, name: str) -> bool:
        """Whether a section is no market's, so a revert restores it only when asked."""
        section = self._installed.get(name)
        return section is not None and section.shared

    def label(self, name: str) -> str:
        """A section's name as the screens show it ("NIFTY"); a section no installed module
        declares is shown by its stored name."""
        section = self._installed.get(name)
        return section.label if section is not None else name

    def versions(self) -> list[ConfigVersion]:
        """Every saved version, newest first."""
        return self._store.list()

    def get(self, version: int) -> ConfigVersion | None:
        return self._store.get(version)

    def _insert(
        self, params: ParameterSet, tag: str, source: Source, reverted_from: int | None
    ) -> LoadedParameters:
        """Write the next version and put it in force; `created_ts` is wall-clock epoch ms."""
        v = self._store.insert(
            tag=tag,
            created_ts=epoch_ms_now(),
            source=source,
            params_json=_dump(params),
            reverted_from=reverted_from,
        )
        self._loaded = LoadedParameters(params, v.version, v.tag, v.created_ts)
        log.info("config v%d saved (%s, %s)", v.version, v.source, v.tag)
        return self._loaded

    @property
    def current(self) -> LoadedParameters:
        if self._loaded is None:
            raise RuntimeError("parameters not loaded")
        return self._loaded

    @property
    def params(self) -> ParameterSet:
        return self.current.params
