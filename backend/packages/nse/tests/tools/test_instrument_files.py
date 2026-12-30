"""Where the command-line tools find the instrument files of the days a database recorded: in
the data folder of the app that recorded it, which is beside it (spec §20.3)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pytest

from tradedisha.core.connections.sources import InstrumentSource
from tradedisha.core.engine.signal_common import Signal
from tradedisha.core.feed.provider import Tick
from tradedisha.core.modules import AppModule
from tradedisha.core.store.db import connect
from tradedisha.core.store.ticks import TickStore
from tradedisha.nse.config import NseSettings
from tradedisha.nse.engine.outcomes import Outcome
from tradedisha.nse.research.pull import find_master
from tradedisha.nse.research.stats import Minute
from tradedisha.nse.tools import research, score
from tradedisha.nse.tools.instrument_files import instrument_files
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.master import write_nse_master
from tradedisha.upstox.instruments.master import UpstoxInstruments, master_path

D1, D2 = date(2026, 11, 13), date(2026, 11, 16)


@pytest.fixture
def live(tmp_path: Path) -> Path:
    """Another home's database, with a tick of two days and the first day's file beside it."""
    data = tmp_path / "live" / "data"
    write_nse_master(data, D1)
    conn = connect(data / "live.sqlite")
    store = TickStore(conn)
    for day in (D1, D2):
        store.add(Tick(key="NSE_INDEX|Nifty 50", ts=ist_ms(day, 11, 30), ltp=25_110.0))
    store.flush()
    conn.close()
    return data / "live.sqlite"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The home the tool itself runs in."""
    monkeypatch.setenv("TRADEDISHA_HOME", str(tmp_path / "dev"))
    monkeypatch.delenv("TRADEDISHA_DATA_DIR", raising=False)
    monkeypatch.setattr(research, "_set_up_log", lambda: None)
    return tmp_path / "dev"


def listing(folder: Path) -> dict[str, bytes]:
    """A data folder's files, without what SQLite puts beside a database that is read."""
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.suffix in (".gz", ".sqlite")}


def test_the_files_beside_the_database_come_first_then_the_settings_own(
    live: Path, home: Path
) -> None:
    settings = NseSettings(_env_file=None, data_dir=home / "data")
    write_nse_master(home / "data", D2)
    beside, own = instrument_files(settings, live)
    assert beside.recorded_days("NSE_FO") == [D1]
    assert own.recorded_days("NSE_FO") == [D2]
    # the research folder's copies outlast both, and come last
    write_nse_master(home / "data" / "research", D1)
    write_nse_master(home / "data" / "research", D2)
    assert [f.recorded_days("NSE_FO") for f in research.all_files(settings, live)] == [
        [D1],
        [D2],
        [D1, D2],
    ]
    # the settings' own database: one folder, looked in once
    assert len(instrument_files(settings, home / "data" / "live.sqlite")) == 1


def test_a_scored_day_is_replayed_on_the_file_beside_its_database(
    live: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_nse_master(home / "data", D1).write_bytes(b"the tool's own home's")
    seen: list[tuple[date, bytes | None]] = []

    async def replay(
        settings: NseSettings, day: date, *, params_path: Path | None = None
    ) -> tuple[list[Signal], dict[str, Outcome]]:
        file = master_path(settings.data_dir, day)
        seen.append((day, file.read_bytes() if file.exists() else None))
        assert settings.data_dir not in (live.parent, home / "data")  # a scratch folder
        return [], {}

    monkeypatch.setattr(score, "replay_day", replay)
    before = listing(live.parent)
    score.main(["--db", str(live), "--days", D1.isoformat(), D2.isoformat()])
    # the second day has no file of its own anywhere: an earlier one is not taken for it
    assert seen == [(D1, master_path(live.parent, D1).read_bytes()), (D2, None)]
    assert listing(live.parent) == before  # read, never written to


def test_a_day_is_planned_on_the_nearest_file_and_the_first_folder_of_a_tie(
    tmp_path: Path,
) -> None:
    beside, own = UpstoxInstruments(tmp_path / "a"), UpstoxInstruments(tmp_path / "b")
    write_nse_master(tmp_path / "a", D1)
    assert find_master([beside, own], D2) == (D1, beside)
    write_nse_master(tmp_path / "b", D2)
    assert find_master([beside, own], D2) == (D2, own)
    write_nse_master(tmp_path / "a", D2)
    assert find_master([beside, own], D2) == (D2, beside)
    assert find_master([beside, own], date(2026, 11, 1)) is None


class Metal(AppModule):
    """A market whose near future is named by the first day of the files given."""

    def near_symbol(self, files: InstrumentSource, day: date, name: str) -> str:
        days = files.recorded_days("NSE_FO")
        return f"{name} {days[0]}" if days else ""


def test_an_old_minutes_contract_is_looked_for_in_every_folder(tmp_path: Path) -> None:
    empty, beside = UpstoxInstruments(tmp_path / "none"), UpstoxInstruments(tmp_path / "a")
    write_nse_master(tmp_path / "a", D1)
    minute = Minute(ist_ms(D2, 10, 0), 0.5, {}, {})

    def source(files: Sequence[InstrumentSource]) -> str:
        named = [(D1, "GOLD, as its signal named it", "MCX_FO|1")]
        [m] = research.with_sources([minute], files, Metal(), "GOLD", named)
        return m.source

    assert source([empty, beside]) == "GOLD 2026-11-13"
    assert source([empty]) == "GOLD, as its signal named it"
