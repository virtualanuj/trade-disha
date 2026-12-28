"""The names the connector declares are those of the files it downloads (spec §9.5)."""

from datetime import date
from fnmatch import fnmatch
from pathlib import Path

import httpx
import pytest

from tradedisha.upstox.connector import CONNECTOR
from tradedisha.upstox.instruments import margins
from tradedisha.upstox.instruments.master import master_path, mcx_master_path

DAY = date(2026, 12, 28)


async def test_every_file_it_downloads_is_declared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = [master_path(tmp_path, DAY), mcx_master_path(tmp_path, DAY)]

    async def noted(url: str, path: Path, transport: httpx.AsyncBaseTransport | None) -> None:
        kept.append(path)

    monkeypatch.setattr(margins, "download_once", noted)
    for fetch in (margins.fetch_margins, margins.fetch_funded):
        with pytest.raises(FileNotFoundError):  # nothing was written to read
            await fetch(tmp_path, DAY, None)

    assert len(kept) == 4
    for path in kept:
        assert any(fnmatch(path.name, p) for p in CONNECTOR.data_files), path.name
