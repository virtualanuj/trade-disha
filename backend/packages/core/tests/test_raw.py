"""The Data drawer's rows: what a filter lets through, and how a tick reads as a row."""

from dataclasses import fields

from tradedisha.core.api.raw import GROUP_OTHER, RawFilter, raw_row
from tradedisha.core.api.schemas import RawTickOut
from tradedisha.core.feed.bus import StampedTick
from tradedisha.core.feed.provider import Tick


def _row(**kw: object) -> RawTickOut:
    base: dict[str, object] = {
        "key": "NSE_FO|1",
        "name": "NIFTY 24500 CE",
        "group": "NIFTY",
        "source": "feed",
        "ts": 1,
        "t_in": 2,
        "ltp": 1.0,
    }
    fields: dict[str, object] = {f: None for f in RawTickOut.model_fields if f not in base}
    return RawTickOut.model_validate(fields | base | kw)


def test_filter_parse_and_admits() -> None:
    f = RawFilter.parse({"type": "filter", "groups": ["NIFTY", 3], "text": "  24500 "})
    assert f == RawFilter(groups=frozenset({"NIFTY"}), text="24500")
    assert f.admits(_row())
    assert not f.admits(_row(group="MCX"))
    assert not f.admits(_row(name="NIFTY 24600 CE"))
    assert RawFilter.parse({"groups": "x", "text": 5}) == RawFilter()
    assert RawFilter().admits(_row(group="US"))
    assert RawFilter(text="nse_fo|1").admits(_row())  # the key is searched too


def test_an_unknown_key_is_other_and_named_by_its_key() -> None:
    st = StampedTick(Tick(key="X|1", ts=5, ltp=2.5, oi=10), t_in=7)
    row = raw_row(st, {}, {})
    assert (row.name, row.group, row.ltp, row.oi, row.t_in, row.bid) == (
        "X|1",
        GROUP_OTHER,
        2.5,
        10,
        7,
        None,
    )


def test_a_row_says_which_connection_its_tick_came_on() -> None:
    st = StampedTick(Tick(key="X|1", ts=5, ltp=2.5), t_in=7, source="feed")
    assert raw_row(st, {}, {}).source == "feed"


def test_a_row_has_every_field_of_its_tick() -> None:
    auction = Tick(key="NSE_EQ|1", ts=5, ltp=2.5, iep=2.6, ieq=1_200, ref_price=2.4)
    sent = raw_row(StampedTick(auction, t_in=7), {}, {}).model_dump()
    assert {f.name for f in fields(Tick)} <= sent.keys()
    assert (sent["iep"], sent["ieq"], sent["ref_price"]) == (2.6, 1_200, 2.4)
