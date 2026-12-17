"""Who needs each recorded tick, and the last-owner rule (spec §10.4)."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from tradedisha.core.clock import IST, ist_to_ms
from tradedisha.core.store.db import connect
from tradedisha.core.store.owners import (
    TickGroup,
    TickOwners,
    TickStoreKind,
    day_number,
    plan_prune,
    read_groups,
    read_marks,
)
from tradedisha.core.store.ticks import TickTable

NSE = TickStoreKind("nse", "NSE ticks", "nse", "ticks")
MCX = TickStoreKind("bullion", "MCX bullion ticks", "bullion", "bullion_ticks", ("MCX_FO|",))
SPOT = TickStoreKind("spot", "Spot ticks", "bullion", "bullion_ticks", ("CT|", "US|"))
MACRO = TickStoreKind("macro", "Macro ticks", "macro", "bullion_ticks", ("NCD_FO|", "MCX_FO|"))
KINDS = (NSE, MCX, SPOT, MACRO)

D10, D11, D12 = date(2026, 11, 10), date(2026, 11, 11), date(2026, 11, 12)


def _g(key: str, day: date, *owners: str, rows: int = 10) -> TickGroup:
    table: TickTable = "ticks" if key.startswith("NSE") else "bullion_ticks"
    return TickGroup(table, key, day, rows, frozenset(owners))


GOLD = "MCX_FO|GOLD"  # the near gold future: macro's and bullion's
OPT = "MCX_FO|GOLD_CE"  # a gold option: bullion's alone
CRUDE = "MCX_FO|CRUDE"  # macro's alone
SPOT_GOLD = "CT|XAUUSD"
NIFTY = "NSE_INDEX|Nifty 50"


@pytest.mark.parametrize(
    ("group", "pruning", "marks", "deleted", "waiting"),
    [
        # a sole owner lets go: deleted
        (_g(OPT, D10, "bullion"), [MCX], {}, True, ()),
        (_g(NIFTY, D10), [NSE], {}, True, ()),  # `ticks` has no owner rows: nse's alone
        # a shared key stays until both owners have let go
        (_g(GOLD, D10, "bullion", "macro"), [MCX], {}, False, ("macro",)),
        (_g(GOLD, D10, "bullion", "macro"), [MACRO], {}, False, ("bullion",)),
        (_g(GOLD, D10, "bullion", "macro"), [MCX, MACRO], {}, True, ()),
        # an earlier prune's mark counts
        (_g(GOLD, D10, "bullion", "macro"), [MCX], {"macro": D10}, True, ()),
        (_g(GOLD, D11, "bullion", "macro"), [MCX], {"macro": D10}, False, ("macro",)),
        # a day after the chosen one is never touched
        (_g(OPT, D12, "bullion"), [MCX], {}, False, ()),
        # an owner whose package is not installed keeps its rows
        (_g(CRUDE, D10, "macro", "gone"), [MACRO], {}, False, ("gone",)),
        # the spot and MCX stores are let go of separately, though one market owns both
        (_g(SPOT_GOLD, D10, "bullion"), [MCX], {}, False, ()),
        (_g(SPOT_GOLD, D10, "bullion"), [SPOT], {}, True, ()),
        (_g(OPT, D10, "bullion"), [SPOT], {}, False, ()),
        # no owner rows: any pruned store that holds the key may take it
        (_g(GOLD, D10), [MCX], {}, True, ()),
        (_g(GOLD, D10), [SPOT], {}, False, ()),
    ],
)
def test_the_last_owner_rule(
    group: TickGroup,
    pruning: list[TickStoreKind],
    marks: dict[str, date],
    deleted: bool,
    waiting: tuple[str, ...],
) -> None:
    plan = plan_prune([group], KINDS, pruning, D11, marks)
    assert (group in plan.delete) is deleted
    kept = {m for s in plan.stores.values() for m in s.kept}
    assert kept == set(waiting)


def test_the_plan_moves_only_the_pruned_stores_marks_and_never_back() -> None:
    plan = plan_prune([], KINDS, [MCX, MACRO], D11, {"bullion": D12, "spot": D10})
    assert plan.marks == {"bullion": D12, "macro": D11, "spot": D10}


def test_each_store_previews_its_own_rows_and_what_others_still_need() -> None:
    groups = [
        _g(GOLD, D10, "bullion", "macro", rows=5),
        _g(OPT, D10, "bullion", rows=7),
        _g(OPT, D12, "bullion", rows=3),
        _g(CRUDE, D10, "macro", rows=11),
        _g(NIFTY, D10, rows=13),
    ]
    plan = plan_prune(groups, KINDS, [MCX], D11, {}, shown=[MCX, MACRO])
    mcx = plan.stores["bullion"]
    assert (mcx.rows, mcx.days, mcx.oldest, mcx.newest) == (15, 2, D10, D12)
    assert (mcx.prune_rows, mcx.prune_days) == (7, 1)
    assert mcx.kept == {"macro": 5}  # the shared gold rows wait for macro
    macro = plan.stores["macro"]
    assert (macro.rows, macro.prune_rows) == (16, 0)  # shown, not ticked: nothing goes
    assert [g.key for g in plan.delete] == [OPT]


def test_pruning_every_store_takes_every_row_up_to_the_day() -> None:
    """In the full app every owner is loaded and ticked: exactly today's prune."""
    groups = [
        _g(GOLD, D10, "bullion", "macro"),
        _g(OPT, D11, "bullion"),
        _g(CRUDE, D10, "macro"),
        _g(SPOT_GOLD, D11, "bullion"),
        _g("NCD_FO|USDINR", D10, "macro"),
        _g(NIFTY, D11),
        _g(NIFTY, D12),
    ]
    plan = plan_prune(groups, KINDS, KINDS, D11, {})
    assert {(g.key, g.day) for g in plan.delete} == {(g.key, g.day) for g in groups if g.day <= D11}


def _ms(day: date, h: int = 10) -> int:
    return ist_to_ms(datetime(day.year, day.month, day.day, h, 0, tzinfo=IST))


def test_day_number_is_the_ist_calendar_day() -> None:
    assert day_number(_ms(D10, 0)) == day_number(_ms(D10, 23))
    assert day_number(_ms(D11, 0)) == day_number(_ms(D10, 23)) + 1


def test_owners_are_written_once_per_key_and_day_and_read_back_with_the_groups() -> None:
    conn = connect(":memory:")
    asked: list[str] = []

    def owners_of(key: str) -> set[str]:
        asked.append(key)
        return {"bullion", "macro"} if key == GOLD else set()

    owners = TickOwners(conn, owners_of)
    for h in (10, 11, 12):
        owners.note(GOLD, _ms(D10, h))
        owners.note("MCX_FO|NOBODY", _ms(D10, h))
    owners.note(GOLD, _ms(D11))
    rows = conn.execute("SELECT day, key, market FROM tick_owners ORDER BY day, market")
    assert [tuple(r) for r in rows] == [
        ("2026-11-10", GOLD, "bullion"),
        ("2026-11-10", GOLD, "macro"),
        ("2026-11-11", GOLD, "bullion"),
        ("2026-11-11", GOLD, "macro"),
    ]
    assert asked.count(GOLD) == 2  # once a day
    assert asked.count("MCX_FO|NOBODY") == 3  # nobody yet: asked again

    for day in (D10, D10, D11):
        conn.execute("INSERT INTO bullion_ticks (key, ts, ltp) VALUES (?, ?, 1)", (GOLD, _ms(day)))
    conn.execute("INSERT INTO ticks (key, ts, ltp) VALUES (?, ?, 1)", (NIFTY, _ms(D10)))
    got = sorted(read_groups(conn), key=lambda g: (g.table, g.day))
    assert got == [
        TickGroup("bullion_ticks", GOLD, D10, 2, frozenset({"bullion", "macro"})),
        TickGroup("bullion_ticks", GOLD, D11, 1, frozenset({"bullion", "macro"})),
        TickGroup("ticks", NIFTY, D10, 1, frozenset()),
    ]
    assert read_marks(conn) == {}
