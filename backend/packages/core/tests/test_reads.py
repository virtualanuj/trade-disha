"""Every test that reads the repository's files as text is known to `make test` (spec §32),
which testmon alone would not run when such a file changes."""

from __future__ import annotations

import re
from pathlib import Path

from tradedisha.testsupport.affected import READS

REPO = Path(__file__).resolve().parents[4]
# `PACKAGES` is testsupport's name for the packages' folder
READS_THE_REPO = re.compile(r"\bREPO_ROOT\b|\bPACKAGES\b|__file__")
# These read only files whose change runs every test: the config folder, migrations, the
# packages' pyproject.toml and a legacy database's schema
RUN_BY_ANY_SUCH_CHANGE = {
    "backend/apps/full/tests/test_config_files.py",
    "backend/apps/full/tests/test_factors.py",
    "backend/apps/full/tests/test_schema.py",
    "backend/apps/full/tests/test_startup.py",
    "backend/packages/bullion/tests/test_parameters.py",
    "backend/packages/core/tests/market/test_news.py",
    "backend/packages/core/tests/store/test_db.py",
    "backend/packages/core/tests/test_parameters.py",
    "backend/packages/nse/tests/research/test_rebuild.py",
    "backend/packages/nse/tests/test_parameters.py",
    "backend/packages/nse/tests/tools/test_score.py",
}


def test_every_test_that_reads_the_repository_is_accounted_for() -> None:
    found = {
        p.relative_to(REPO).as_posix()
        for p in (REPO / "backend").glob("*/*/tests/**/test_*.py")
        if READS_THE_REPO.search(p.read_text(encoding="utf-8"))
    }
    assert found == READS.keys() | RUN_BY_ANY_SUCH_CHANGE
    assert not READS.keys() & RUN_BY_ANY_SUCH_CHANGE
