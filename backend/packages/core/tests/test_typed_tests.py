"""The tests are type-checked as the code is (spec §28): none tells the checker to look away.
A helper that takes anything is given real parameters instead, so a renamed field fails in the
test that names it."""

from __future__ import annotations

from pathlib import Path

BACKEND = Path(__file__).resolve().parents[3]
LOOK_AWAY = "type" + ": ignore"  # spelt apart, so this file does not hold it


def test_no_test_or_test_helper_silences_the_type_checker() -> None:
    files = [
        *BACKEND.glob("*/*/tests/**/*.py"),
        *(BACKEND / "packages/testsupport/src").rglob("*.py"),
    ]
    assert len(files) > 300  # the walk found them
    found = sorted(
        f"{f.relative_to(BACKEND)}:{n}"
        for f in files
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
        if LOOK_AWAY in line
    )
    assert found == []
