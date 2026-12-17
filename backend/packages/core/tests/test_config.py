"""Core's settings: paths from the home folder, and a package's own keys."""

from __future__ import annotations

from pathlib import Path

import pytest

from tradedisha.core.config import CoreSettings, own_fields, settings_as


class _Extra(CoreSettings):
    """A package's keys, on core's."""

    extra_file: Path = Path("config/x/extra.txt")
    """A file of the package's."""
    extra_rate: float = 1.0
    """A rate of the package's."""


def test_relative_paths_are_the_home_folders(tmp_path: Path) -> None:
    s = _Extra(_env_file=None, home=tmp_path, db_path=Path("/abs/t.sqlite"))
    assert s.data_dir == tmp_path / "data"
    assert s.extra_file == tmp_path / "config/x/extra.txt"  # a package's paths too
    assert s.db_path == Path("/abs/t.sqlite")
    assert CoreSettings(_env_file=None, home=tmp_path, db_path=Path(":memory:")).db_path == Path(
        ":memory:"
    )


def test_a_package_declares_only_its_own_keys() -> None:
    assert own_fields(_Extra) == ["extra_file", "extra_rate"]
    assert "feed_provider" in own_fields(CoreSettings)


def test_settings_as_a_packages_model() -> None:
    s = _Extra(_env_file=None)
    assert settings_as(s, _Extra) is s
    assert settings_as(s, CoreSettings) is s
    with pytest.raises(TypeError, match="_Extra"):
        settings_as(CoreSettings(_env_file=None), _Extra)
