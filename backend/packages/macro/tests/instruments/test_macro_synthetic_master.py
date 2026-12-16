"""Macro's contracts for the synthetic feed."""

from datetime import date

import pytest

from tradedisha.macro.instruments.synthetic_master import (
    synthetic_contracts,
    synthetic_futures,
    universes,
)
from tradedisha.macro.market.tracker import NAMES

DAYS = [date(2026, 11, 12), date(2026, 12, 5), date(2026, 12, 31), date(2027, 6, 30)]


@pytest.mark.parametrize("today", DAYS)
def test_every_macro_name_has_a_near_future_after_today(today: date) -> None:
    contracts = synthetic_contracts(today)
    assert set(contracts) == set(NAMES)
    for c in contracts.values():
        assert c.expiry is not None
        assert c.expiry > today
        assert c.instrument_type == "FUT"
    assert contracts["usdinr"].segment == "NCD_FO"
    assert {contracts[n].segment for n in ("crude", "gold", "silver")} == {"MCX_FO"}


def test_the_listing_follows_the_exchanges_cycles() -> None:
    futs = synthetic_futures(date(2026, 11, 12))
    gold = sorted(f.expiry for f in futs if f.name == "GOLD" and f.expiry)
    silver = sorted(f.expiry for f in futs if f.name == "SILVER" and f.expiry)
    assert gold == [date(2026, 12, 5), date(2027, 2, 5), date(2027, 4, 5)]
    assert silver == [date(2026, 12, 5), date(2027, 3, 5), date(2027, 5, 5)]
    lots = {f.name: (f.lot_size, f.qty_multiplier) for f in futs}
    assert lots["GOLD"] == (1, 100.0)
    assert lots["SILVER"] == (30, 30.0)


def test_a_key_with_another_source_gets_no_walk_of_its_own() -> None:
    contracts = synthetic_contracts(date(2026, 11, 12))
    gold = contracts["gold"].instrument_key
    every = universes(contracts)
    assert len(every) == 4
    assert all(u.spot_key is None for u in every)
    rest = universes(contracts, skip=[gold])
    assert gold not in {u.fut_key for u in rest}
    assert len(rest) == 3


def test_each_contract_keeps_its_own_hours() -> None:
    contracts = synthetic_contracts(date(2026, 11, 12))

    def mcx(_: int) -> bool:
        return True

    def ncd(_: int) -> bool:
        return False

    by = {u.index: u for u in universes(contracts, mcx_open=mcx, currency_open=ncd)}
    assert by["USDINR"].is_open is ncd
    assert by["CRUDEOIL"].is_open is mcx
