"""A day's kept instrument files go once no tick of their exchange is left that day."""

from datetime import date
from pathlib import Path

from tradedisha.upstox.instruments.master import UpstoxInstruments, master_path, mcx_master_path

DAY = date(2026, 11, 10)


def _kept(tmp_path: Path) -> UpstoxInstruments:
    for path in (master_path(tmp_path, DAY), mcx_master_path(tmp_path, DAY)):
        path.write_bytes(b"")
    return UpstoxInstruments(tmp_path)


def test_the_mcx_file_goes_while_the_index_or_currency_ticks_hold_the_nse_file(
    tmp_path: Path,
) -> None:
    files = _kept(tmp_path)
    assert files.forget(DAY, {"NCD_FO"}) == [mcx_master_path(tmp_path, DAY).name]
    assert master_path(tmp_path, DAY).exists()
    assert files.forget(DAY, {"NSE_FO", "NSE_INDEX"}) == []


def test_the_nse_file_goes_while_mcx_holds_its_own(tmp_path: Path) -> None:
    files = _kept(tmp_path)
    assert files.forget(DAY, {"MCX_FO"}) == [master_path(tmp_path, DAY).name]
    assert mcx_master_path(tmp_path, DAY).exists()


def test_nothing_held_takes_both_and_a_missing_file_is_no_error(tmp_path: Path) -> None:
    files = _kept(tmp_path)
    assert len(files.forget(DAY, set())) == 2
    assert files.forget(DAY, set()) == []
    assert list(tmp_path.iterdir()) == []
