"""Headlines (spec §12): the stock list and the poll interval. Parsing and the poller's
fetches, through the Upstox connection: `upstox/tests/feed/test_news.py`."""

from __future__ import annotations

from pathlib import Path

import pytest

from tradedisha.core.config import REPO_ROOT
from tradedisha.core.market.news import MAX_NEWS_KEYS, NewsStock, load_news_stocks
from tradedisha.core.parameters.model import CORE_SECTION, CoreParams, News, ParameterSet
from tradedisha.core.parameters.schema import describe
from tradedisha.testsupport.params import saved_without

# -- the stock list -----------------------------------------------------------------


def test_load_news_stocks_reads_symbol_and_key_and_skips_comments(tmp_path: Path) -> None:
    f = tmp_path / "news.txt"
    f.write_text("# top\nHDFCBANK NSE_EQ|INE040A01034\n\nSBIN  NSE_EQ|INE062A01020 # bank\n")
    assert load_news_stocks(f) == (
        NewsStock("HDFCBANK", "NSE_EQ|INE040A01034"),
        NewsStock("SBIN", "NSE_EQ|INE062A01020"),
    )


def test_load_news_stocks_reads_the_index_column(tmp_path: Path) -> None:
    f = tmp_path / "news.txt"
    f.write_text("ITC NSE_EQ|I N\nACME NSE_EQ|A\n")
    assert [s.indices for s in load_news_stocks(f)] == [("NIFTY",), ()]


def test_load_news_stocks_rejects_an_unknown_index_code(tmp_path: Path) -> None:
    f = tmp_path / "news.txt"
    f.write_text("ITC NSE_EQ|I N\nPNB NSE_EQ|P B\n")  # BANK NIFTY is gone (E61)
    with pytest.raises(ValueError, match="line 2"):
        load_news_stocks(f)


def test_load_news_stocks_missing_file_is_empty(tmp_path: Path) -> None:
    assert load_news_stocks(tmp_path / "absent.txt") == ()


def test_load_news_stocks_rejects_more_than_30(tmp_path: Path) -> None:
    f = tmp_path / "news.txt"
    f.write_text("".join(f"S{i} NSE_EQ|K{i}\n" for i in range(MAX_NEWS_KEYS + 1)))
    with pytest.raises(ValueError, match="30"):
        load_news_stocks(f)


@pytest.mark.parametrize("line", ["HDFCBANK", "HDFCBANK INE040A01034", "A NSE_EQ|X N extra"])
def test_load_news_stocks_rejects_bad_line(tmp_path: Path, line: str) -> None:
    f = tmp_path / "news.txt"
    f.write_text(f"SBIN NSE_EQ|INE062A01020\n{line}\n")
    with pytest.raises(ValueError, match="line 2"):
        load_news_stocks(f)


def test_load_news_stocks_rejects_a_repeated_key(tmp_path: Path) -> None:
    f = tmp_path / "news.txt"
    f.write_text("SBIN NSE_EQ|INE062A01020\nSBI NSE_EQ|INE062A01020\n")
    with pytest.raises(ValueError, match="line 2"):
        load_news_stocks(f)


def test_shipped_news_stocks_file_is_valid() -> None:
    stocks = load_news_stocks(REPO_ROOT / "config" / "core" / "news-stocks.txt")
    assert 1 <= len(stocks) <= MAX_NEWS_KEYS
    assert all(s.key.startswith("NSE_EQ|") for s in stocks)
    assert len({s.symbol for s in stocks}) == len(stocks)
    assert all(s.indices for s in stocks)  # every shipped stock says which index it moves
    assert all(s.indices == ("NIFTY",) for s in stocks)


# -- the interval is a config parameter (spec §3.2) ---------------------------------


def test_poll_seconds_is_in_the_config_with_limits_and_help() -> None:
    assert CoreParams().news.poll_seconds == 180
    specs = describe(ParameterSet({"core": CoreParams()}), [CORE_SECTION])
    (spec,) = [s for s in specs if s.path == "core.news.poll_seconds"]
    assert (spec.kind, spec.ge, spec.le) == ("integer", 30, 3600)
    assert "Upstox" in spec.help


@pytest.mark.parametrize("bad", [29, 3601, 0])
def test_poll_seconds_out_of_range_is_rejected(bad: int) -> None:
    with pytest.raises(ValueError, match="poll_seconds"):
        News(poll_seconds=bad)


def test_a_stored_version_without_news_still_loads() -> None:
    stored = saved_without(CoreParams(), "news")
    assert CoreParams.model_validate(stored) == CoreParams()


def test_the_seed_file_sets_the_interval() -> None:
    from tradedisha.core.parameters.service import load_section  # noqa: PLC0415

    seed = load_section(CORE_SECTION, REPO_ROOT / "config" / "core" / "params.toml")
    assert isinstance(seed, CoreParams)
    assert seed.news.poll_seconds == 180
