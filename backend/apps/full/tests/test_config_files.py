"""The default files a bundle carries in `config/` (E77.10): what the app reads from its
home's `config/`, from its parameter sections and its settings, and nothing else."""

from __future__ import annotations

import pytest

from tradedisha.core.config import REPO_ROOT
from tradedisha.core.tools.config_files import config_files


def test_the_bullion_app_reads_its_own_and_the_shared_files() -> None:
    assert config_files("bullion") == [
        "config/bullion/params.toml",
        "config/bullion/us-events.txt",
        "config/core/news-stocks.txt",
        "config/core/params.toml",
        "config/core/terms.md",
        "config/macro/mcx-holidays.txt",
        # macro's calendar for the NSE currency futures: the one NSE file it reads
        "config/nse/nse-holidays.txt",
        "config/trade/params.toml",
    ]


def test_the_nse_app_reads_no_bullion_file() -> None:
    files = config_files("nse")
    assert "config/nse/params.toml" in files
    assert not [f for f in files if f.startswith("config/bullion/")]


@pytest.mark.parametrize("app", ["full", "nse", "bullion"])
def test_every_file_listed_is_in_the_repository(app: str) -> None:
    for f in config_files(app):
        assert (REPO_ROOT / f).is_file(), f
