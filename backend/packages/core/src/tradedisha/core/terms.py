"""The disclaimer and terms a person accepts to use the app (spec §14.6): `terms_file`, kept in
the home folder for the owner to edit. Its first lines give its version and date; the rest is
shown as it is, as plain text."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_HEAD = re.compile(r"\AVersion: *(?P<version>\S+) *\nDate: *(?P<date>\d\d/\d\d/\d{4}) *\n")
_BLANK = re.compile(r"\[[^\]\n]+\]")  # [OWNER'S NAME]: left for the owner to fill in


class TermsError(ValueError):
    """The file cannot be used; the message says why."""


@dataclass(frozen=True)
class Terms:
    version: str
    date: str  # DD/MM/YYYY
    text: str

    @property
    def blanks(self) -> list[str]:
        """What the owner has still to fill in."""
        return _BLANK.findall(self.text)


def load_terms(path: Path) -> Terms:
    try:
        raw = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    except OSError as exc:
        raise TermsError(f"{path}: the terms cannot be read ({exc.strerror})") from exc
    head = _HEAD.match(raw)
    if head is None:
        raise TermsError(f"{path} must start with the lines 'Version: 1' and 'Date: 22/12/2026'")
    text = raw[head.end() :].strip()
    if not text:
        raise TermsError(f"{path} has no terms in it")
    return Terms(head["version"], head["date"], text)
