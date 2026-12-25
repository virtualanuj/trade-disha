"""A pytest plugin (`-p tradedisha.testsupport.also`) that names tests to run whatever testmon
leaves out, so one run takes testmon's choice and what `affected.py` adds (spec §29.1):
`--also FILE` a whole test file, `--also-random FILE` only its property tests."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest


class Also:
    def __init__(self, files: set[Path], random: set[Path]) -> None:
        self.files = files
        self.random = random

    @pytest.hookimpl(tryfirst=True)
    def pytest_ignore_collect(self, collection_path: Path) -> bool | None:
        """False collects the file: testmon skips one with nothing to run in it."""
        return False if collection_path in self.files | self.random else None

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_collection_modifyitems(self, items: list[pytest.Item]) -> Generator[None]:
        named = [i for i in items if self._named(i)]
        yield
        kept = set(items)
        items += [i for i in named if i not in kept]

    def _named(self, item: pytest.Item) -> bool:
        return item.path in self.files or (
            item.path in self.random
            and getattr(getattr(item, "obj", None), "is_hypothesis_test", False)
        )


def pytest_addoption(parser: pytest.Parser) -> None:
    for option, what in (("--also", "this test file"), ("--also-random", "its property tests")):
        parser.addoption(
            option,
            action="append",
            default=[],
            metavar="FILE",
            help=f"run {what} even when testmon finds nothing in it affected",
        )


def pytest_configure(config: pytest.Config) -> None:
    files, random = (
        {config.rootpath / f for f in config.getoption(option)}
        for option in ("--also", "--also-random")
    )
    config.pluginmanager.register(Also(files, random))
