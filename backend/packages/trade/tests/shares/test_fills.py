"""What an order meets in a share's book (spec §8.12): worked cases, and what must always hold."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tradedisha.core.feed.provider import Level
from tradedisha.trade.shares.fills import Fill, Taken, match, traded_through

BOOK: tuple[Level, ...] = (
    (99.9, 100, 100.0, 50),
    (99.8, 200, 100.1, 70),
    (99.7, 300, 100.2, 80),
    (99.6, 400, 100.3, 90),
    (99.5, 500, 100.4, 10),
)


@pytest.mark.parametrize(
    ("side", "qty", "limit", "want"),
    [
        ("BUY", 30, None, [(100.0, 30)]),
        ("BUY", 100, None, [(100.0, 50), (100.1, 50)]),  # a big one pays more
        ("BUY", 1000, None, [(100.0, 50), (100.1, 70), (100.2, 80), (100.3, 90), (100.4, 10)]),
        ("BUY", 1000, 100.1, [(100.0, 50), (100.1, 70)]),  # never past its limit
        ("BUY", 10, 99.9, []),  # no seller at its price: it waits
        ("SELL", 150, None, [(99.9, 100), (99.8, 50)]),
        ("SELL", 150, 99.9, [(99.9, 100)]),
        ("SELL", 10, 100.0, []),
    ],
)
def test_an_order_fills_against_the_five_levels(
    side: str, qty: int, limit: float | None, want: list[tuple[float, int]]
) -> None:
    got = match(side, qty, limit, BOOK, Taken())  # type: ignore[arg-type]
    assert got == [Fill(p, q) for p, q in want]


def test_a_share_at_its_upper_circuit_has_no_seller() -> None:
    locked: tuple[Level, ...] = ((110.0, 5000, 0.0, 0),) * 5
    assert match("BUY", 10, None, locked, Taken()) == []
    assert match("BUY", 10, None, None, Taken()) == []  # no book sent yet


def test_the_same_quantity_is_never_taken_twice() -> None:
    taken = Taken()
    assert match("BUY", 80, 100.0, BOOK, taken) == [Fill(100.0, 50)]
    assert match("BUY", 30, 100.0, BOOK, taken) == []  # the next tick shows the same 50
    more = ((99.9, 100, 100.0, 65), *BOOK[1:])
    assert match("BUY", 30, 100.0, more, taken) == [Fill(100.0, 15)]  # 15 new sellers came
    fewer = ((99.9, 100, 100.0, 20), *BOOK[1:])
    assert match("BUY", 15, 100.0, fewer, taken) == []  # those 20 were among ours
    back = ((99.9, 100, 100.0, 60), *BOOK[1:])
    assert match("BUY", 15, 100.0, back, taken) == [Fill(100.0, 15)]


def test_an_order_already_waiting_trades_at_its_own_price() -> None:
    """Sellers who come down to a waiting order meet it at its price, not at theirs."""
    cheaper: tuple[Level, ...] = ((99.0, 10, 99.5, 40),)
    assert match("BUY", 80, 100.0, cheaper, Taken(), waiting=True) == [Fill(100.0, 40)]
    assert match("BUY", 80, 100.0, cheaper, Taken()) == [Fill(99.5, 40)]
    assert match("BUY", 80, None, cheaper, Taken(), waiting=True) == [Fill(99.5, 40)]


def test_a_level_that_left_the_book_starts_afresh() -> None:
    taken = Taken()
    match("BUY", 50, 100.0, BOOK, taken)
    match("BUY", 1, 99.0, BOOK[1:], taken)  # 100.0 has gone
    assert match("BUY", 50, 100.0, BOOK, taken) == [Fill(100.0, 50)]


@pytest.mark.parametrize(
    ("side", "limit", "ltp", "traded", "want"),
    [
        ("BUY", 100.0, 99.9, 30, [(100.0, 30)]),  # sold below our price: ours came first
        ("BUY", 100.0, 99.9, 500, [(100.0, 80)]),  # no more than is left
        ("BUY", 100.0, 100.0, 500, []),  # at our price: our place in the queue is not known
        ("BUY", 100.0, 99.9, 0, []),
        ("SELL", 100.0, 100.1, 30, [(100.0, 30)]),
        ("SELL", 100.0, 100.0, 30, []),
    ],
)
def test_a_trade_through_a_waiting_limit_fills_it(
    side: str, limit: float, ltp: float, traded: int, want: list[tuple[float, int]]
) -> None:
    got = traded_through(side, 80, limit, ltp, traded)  # type: ignore[arg-type]
    assert got == [Fill(p, q) for p, q in want]


prices = st.integers(9_000, 11_000).map(lambda p: p / 100)
levels = st.tuples(prices, st.integers(0, 500), prices, st.integers(0, 500))


@given(
    st.sampled_from(["BUY", "SELL"]),
    st.integers(1, 3000),
    st.none() | prices,
    st.lists(st.lists(levels, max_size=5).map(tuple), max_size=6),
)
def test_a_fill_never_breaks_its_limit_its_size_or_the_book(
    side: str, qty: int, limit: float | None, books: list[tuple[Level, ...]]
) -> None:
    taken, left = Taken(), qty
    for book in books:
        fills = match(side, left, limit, book, taken)  # type: ignore[arg-type]
        shown = sum(level[3 if side == "BUY" else 1] for level in book)
        assert sum(f.qty for f in fills) <= min(left, shown)
        for f in fills:
            assert f.qty > 0
            assert limit is None or (f.price <= limit if side == "BUY" else f.price >= limit)
        left -= sum(f.qty for f in fills)
        assert match(side, left, limit, book, taken) == []  # type: ignore[arg-type]
