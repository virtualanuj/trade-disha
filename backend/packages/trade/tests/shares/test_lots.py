"""Which shares a sale takes, and what buying and selling do to the bank (spec §30.1)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.trade.shares.lots import Lot, Product, close, split, take
from tradedisha.trade.shares.money import Move, bought, sold

OLD, MONDAY, TUESDAY, WEDNESDAY = "2026-12-01", "2026-12-14", "2026-12-15", "2026-12-16"


def lot(ident: str, day: str, qty: int, price: float = 100.0, product: Product = "DELIVERY") -> Lot:
    settles = {OLD: "2026-12-02", MONDAY: TUESDAY, TUESDAY: WEDNESDAY}[day]
    margin = qty * price * 0.2 if product == "INTRADAY" else 0.0
    return Lot(
        id=ident,
        symbol="RELIANCE",
        key="NSE_EQ|INE002A01018",
        product=product,
        order_id=f"o-{ident}",
        day=day,
        settles_on=settles,
        ts=0,
        qty=qty,
        price=price,
        charges=10.0,
        margin=margin,
    )


HELD = [lot("a", OLD, 10), lot("b", MONDAY, 5), lot("c", TUESDAY, 4)]


@pytest.mark.parametrize(
    ("qty", "settled_only", "want"),
    [
        (4, False, [("c", 4)]),  # today's first: they never leave the account
        (10, False, [("c", 4), ("a", 6)]),  # then the first bought
        (19, False, [("c", 4), ("a", 10), ("b", 5)]),
        (12, True, [("a", 10), ("b", 2)]),  # trade-to-trade: only what has settled
    ],
)
def test_a_sale_takes_todays_shares_then_the_oldest(
    qty: int, settled_only: bool, want: list[tuple[str, int]]
) -> None:
    got = take(HELD, qty, TUESDAY, settled_only=settled_only)
    assert [(held.id, n) for held, n in got] == want


def test_bonus_shares_go_in_their_turn_from_the_day_they_are_listed() -> None:
    """An account gives up shares in the order they came in: a bonus on shares bought long ago is
    after what was in the account by the day it was listed, and before what came later."""
    bonus = replace(lot("bonus", OLD, 10), event_id=7, settles_on=TUESDAY)
    for held in ([*HELD, bonus], [bonus, *HELD]):
        got = take(held, 29, WEDNESDAY)
        assert [(x.id, n) for x, n in got] == [("a", 10), ("b", 5), ("bonus", 10), ("c", 4)]


def test_more_than_is_held_cannot_be_taken() -> None:
    with pytest.raises(ValueError, match="20"):
        take(HELD, 20, TUESDAY)


def test_a_lot_split_shares_its_charges_and_margin() -> None:
    part, rest = split(lot("a", MONDAY, 3, product="INTRADAY"), 1, "new")
    assert rest is not None
    assert (part.id, part.qty, part.charges, part.margin) == ("new", 1, 3.33, 20.0)
    assert (rest.id, rest.qty, rest.charges, rest.margin) == ("a", 2, 6.67, 40.0)
    whole, none = split(rest, 2, "unused")
    assert (whole, none) == (rest, None)


def test_a_delivery_purchase_is_paid_in_full() -> None:
    assert bought("DELIVERY", 10_000.0, 0.0, 35.0) == Move(cash=-10_035.0)


def test_an_intraday_purchase_holds_its_margin() -> None:
    assert bought("INTRADAY", 10_000.0, 2_000.0, 15.0) == Move(cash=-15.0, held=2_000.0)


def _sold(held: Lot, price: float) -> Lot:
    return close(held, sale_id="s", day=TUESDAY, ts=1, price=price, reason="hand")


@pytest.mark.parametrize(
    ("held", "price", "want"),
    [
        # settled shares: the money buys other things at once, and is in tomorrow
        (lot("a", OLD, 10), 110.0, Move(due=1_050.0, usable=1_050.0)),
        # not delivered to us yet: it waits
        (lot("b", MONDAY, 10), 110.0, Move(due=1_050.0)),
    ],
)
def test_a_holdings_sale_pays_its_charges_from_what_it_brings(
    held: Lot, price: float, want: Move
) -> None:
    if held.day == MONDAY:
        assert sold([_sold(held, price)], MONDAY, 50.0) == want
    else:
        assert sold([_sold(held, price)], TUESDAY, 50.0) == want


def test_the_day_after_it_was_bought_a_share_has_settled() -> None:
    assert sold([_sold(lot("b", MONDAY, 10), 110.0)], TUESDAY, 0.0).usable == 1_100.0


def test_bought_and_sold_the_same_day_only_the_difference_settles() -> None:
    gain = sold([_sold(lot("c", TUESDAY, 10), 110.0)], TUESDAY, 50.0)
    assert gain == Move(cash=950.0, due=100.0)  # what it cost is back, less the charges
    loss = sold([_sold(lot("c", TUESDAY, 10), 90.0)], TUESDAY, 50.0)
    assert loss == Move(cash=850.0)


def test_an_intraday_sale_frees_the_margin() -> None:
    held = lot("i", TUESDAY, 10, product="INTRADAY")
    assert sold([_sold(held, 110.0)], TUESDAY, 5.0) == Move(cash=-5.0, held=-200.0, due=100.0)
    assert sold([_sold(held, 90.0)], TUESDAY, 5.0) == Move(cash=-105.0, held=-200.0)


@given(
    st.lists(st.tuples(st.sampled_from([OLD, MONDAY, TUESDAY]), st.integers(1, 50)), min_size=1),
    st.data(),
)
def test_shares_and_money_always_add_up(
    bought_lots: list[tuple[str, int]], data: st.DataObject
) -> None:
    product: Product = data.draw(st.sampled_from(["DELIVERY", "INTRADAY"]))
    held = [lot(str(i), day, q, 100.0 + i, product) for i, (day, q) in enumerate(bought_lots)]
    total = sum(x.qty for x in held)
    qty = data.draw(st.integers(1, total))
    price = data.draw(st.integers(5_000, 20_000)) / 100
    charges = data.draw(st.integers(0, 5_000)) / 100
    parts, left = [], []
    taken = {x.id: n for x, n in take(held, qty, TUESDAY)}
    for x in held:
        if x.id not in taken:
            left.append(x)
            continue
        part, rest = split(x, taken[x.id], f"{x.id}+")
        parts.append(_sold(part, price))
        left += [rest] if rest else []
    assert sum(x.qty for x in parts) == qty
    assert sum(x.qty for x in left) == total - qty
    assert round(sum(x.charges for x in [*parts, *left]), 2) == 10.0 * len(held)

    m = sold(parts, TUESDAY, charges)
    cost = sum(x.cost for x in parts) if product == "DELIVERY" else 0.0
    gross = sum(x.gross for x in parts)
    assert m.cash + m.due == pytest.approx(cost + gross - charges, abs=0.01)
    assert 0 <= m.usable <= m.due
    assert m.held == pytest.approx(-sum(x.margin for x in parts), abs=0.01)
