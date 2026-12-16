"""Bullion's contracts for the synthetic feed: what the live paths read from the MCX file
they read from here."""

from datetime import date

import pytest

from tradedisha.bullion.instruments.synthetic_master import (
    synthetic_futures_master,
    synthetic_options,
    universes,
)
from tradedisha.bullion.market.chain import CHAIN_METALS, pick_series
from tradedisha.bullion.market.tracker import MARKETS, contracts_from
from tradedisha.macro.instruments.synthetic_master import synthetic_contracts

DAYS = [date(2026, 11, 12), date(2026, 12, 5), date(2026, 12, 31), date(2027, 6, 30)]


@pytest.mark.parametrize("today", DAYS)
def test_every_market_has_a_near_and_next_future(today: date) -> None:
    contracts = contracts_from(synthetic_futures_master(today), today)
    assert tuple(contracts) == MARKETS
    for c in contracts.values():
        assert c.next is not None
        assert c.near.expiry is not None
        assert c.next.expiry is not None
        assert today < c.near.expiry < c.next.expiry


@pytest.mark.parametrize("today", DAYS)
def test_gold_and_silver_are_the_keys_macro_reads(today: date) -> None:
    contracts = contracts_from(synthetic_futures_master(today), today)
    macro = synthetic_contracts(today)
    assert contracts["GOLD"].near.instrument_key == macro["gold"].instrument_key
    assert contracts["SILVER"].near.instrument_key == macro["silver"].instrument_key


@pytest.mark.parametrize("today", DAYS)
def test_each_metal_has_an_option_series_on_a_listed_future(today: date) -> None:
    futures = synthetic_futures_master(today)
    options = synthetic_options(today, futures)
    keys = {f.instrument_key for f in futures}
    for metal in CHAIN_METALS:
        series = pick_series(options, metal, today, roll_days=2)
        assert series is not None
        assert series.underlying_key in keys
        assert series.step == {"GOLD": 500.0, "SILVER": 1_000.0}[metal]
        assert len(series.pairs) == 61


def test_one_walk_per_metal_carries_its_mini_and_later_months() -> None:
    today = date(2026, 11, 12)
    futures = synthetic_futures_master(today)
    contracts = contracts_from(futures, today)
    options = synthetic_options(today, futures)
    by = {u.index: u for u in universes(contracts, futures, options)}
    assert set(by) == {"GOLD", "SILVER"}
    gold = by["GOLD"]
    assert gold.spot_key is None
    assert gold.fut_key == contracts["GOLD"].near.instrument_key
    assert gold.fut_oi
    assert gold.iv_fraction  # as the live MCX feed sends it
    linked = dict(gold.linked)
    assert contracts["GOLDM"].near.instrument_key in linked
    assert contracts["GOLD"].next is not None
    assert linked[contracts["GOLD"].next.instrument_key] > 0  # a later month trades higher
    assert {k for k, _, _ in gold.options} == {
        o.instrument_key for o in options if o.name == "GOLD"
    }
