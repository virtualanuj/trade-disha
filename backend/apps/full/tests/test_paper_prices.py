"""What a paper trade fills at, and when its market is still there to fill it (enhancement 82,
spec §8.1): the bid and the ask, the latest square-off, and the contract kept on the feed."""

from __future__ import annotations

from datetime import date, time
from typing import TYPE_CHECKING

import pytest

from tradedisha.core.connections import EXCHANGE_FEED
from tradedisha.core.engine.trading import Price
from tradedisha.core.feed.provider import Tick
from tradedisha.testsupport.app import app_state, publish, wait_until
from tradedisha.testsupport.bullion import DAY as MCX_DAY
from tradedisha.testsupport.bullion import GOLD_KEY, SILVER_KEY
from tradedisha.testsupport.bullion import at as mcx_at
from tradedisha.testsupport.bullion_paper import PaperHarness
from tradedisha.testsupport.nse import fire_index_signal, hold_option_prices, nse
from tradedisha.testsupport.paper import IndexPaperHarness, at
from tradedisha.trade.trades import PaperError, PaperTrade

if TYPE_CHECKING:
    from pathlib import Path

    from fastapi.testclient import TestClient

EXPIRY = date(2026, 11, 17)


# -- the quote --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("bid", "ask", "buys_at", "sells_at"),
    [
        (99.0, 101.0, 101.0, 99.0),
        (100.0, 100.0, 100.0, 100.0),
        (None, 101.0, 100.5, 100.5),  # half a quote, or none: the last price
        (99.0, None, 100.5, 100.5),
        (0.0, 101.0, 100.5, 100.5),  # nobody is buying
        (102.0, 101.0, 100.5, 100.5),  # crossed: not a price to trade at
    ],
)
def test_a_buyer_pays_the_ask_and_a_seller_gets_the_bid(
    bid: float | None, ask: float | None, buys_at: float, sells_at: float
) -> None:
    p = Price(100.5, 1, bid, ask)
    assert (p.to_open(1), p.to_open(-1)) == (buys_at, sells_at)
    assert (p.to_close(1), p.to_close(-1)) == (sells_at, buys_at)


def _bought(h: IndexPaperHarness) -> PaperTrade:
    """A call bought at 101 with the last price at 100: target 131.30, stop 85.85."""
    signal = h.fire()
    h.tick(h.ce, 100.0, quote=(99.0, 101.0))
    trade = h.paper.open(signal.id)
    assert (trade.entry_price, trade.slippage) == (101.0, 1.0)
    assert (trade.target_price, trade.stop_price) == (131.3, 85.85)
    return trade


def _closed(h: IndexPaperHarness, trade: PaperTrade) -> PaperTrade:
    closed = h.paper.store.get(trade.id)
    assert closed is not None
    assert not closed.is_open
    return closed


def test_a_target_waits_for_the_bid_to_reach_it() -> None:
    h = IndexPaperHarness()
    trade = _bought(h)
    h.tick(h.ce, 132.0, quote=(130.5, 132.5))  # the last price is past it, no buyer is
    assert trade.id in h.paper.open_trades
    h.tick(h.ce, 131.5, quote=(131.3, 132.0))
    closed = _closed(h, trade)
    assert (closed.exit_reason, closed.exit_price) == ("TARGET", 131.3)
    assert closed.gross == round(30.3 * h.r.lot_size, 2)


def test_a_stop_goes_off_on_the_last_price_and_sells_at_the_bid() -> None:
    h = IndexPaperHarness()
    trade = _bought(h)
    h.tick(h.ce, 86.5, quote=(85.0, 87.0))  # a low bid alone does not set it off
    assert trade.id in h.paper.open_trades
    h.tick(h.ce, 85.85, quote=(84.5, 86.0))
    closed = _closed(h, trade)
    assert (closed.exit_reason, closed.exit_price) == ("STOP", 84.5)


def test_by_hand_and_at_the_square_off_it_sells_at_the_bid() -> None:
    h = IndexPaperHarness()
    by_hand = _bought(h)
    h.tick(h.ce, 110.0, quote=(109.0, 111.0))
    assert h.paper.close_manual(by_hand.id).exit_price == 109.0

    h = IndexPaperHarness()
    left = _bought(h)
    h.tick(h.ce, 110.0, at(15, 14, 59), quote=(109.0, 111.0))
    h.paper.tick(at(15, 15))
    assert (_closed(h, left).exit_reason, _closed(h, left).exit_price) == ("SQUARE_OFF", 109.0)


def test_a_short_future_sells_at_the_bid_and_buys_back_at_the_ask(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=mcx_at(20, 1, 20))
    h.quote(SILVER_KEY, 170_000.0, (169_950.0, 170_050.0))
    h.evaluate("SILVER", -0.7)
    trade = h.paper.open(h.engine.active["SILVER"].id)
    assert trade.entry_price == 169_950.0
    h.tick(SILVER_KEY, trade.target_price, (trade.target_price - 50, trade.target_price + 50))
    assert trade.id in h.paper.open_trades  # nobody sells at the target yet
    h.tick(SILVER_KEY, trade.target_price - 80, (trade.target_price - 90, trade.target_price))
    assert (h.trades[-1].exit_reason, h.trades[-1].exit_price) == ("TARGET", trade.target_price)


def test_a_typed_level_must_stand_at_the_fill_and_at_the_last_price() -> None:
    h = IndexPaperHarness()
    h.tick(h.ce, 100.0, quote=(99.0, 103.0))
    strike = h.r.atm
    with pytest.raises(PaperError, match="the target 102 must be above the price 103"):
        h.paper.open_manual("NIFTY", "BUY_CE", strike, target=102.0, stop=90.0)
    with pytest.raises(PaperError, match="the stop 101 must be below the price 100"):
        h.paper.open_manual("NIFTY", "BUY_CE", strike, target=130.0, stop=101.0)
    quote = h.paper.quote_manual("NIFTY", "BUY_CE", strike)
    assert (quote.ltp, quote.fill, quote.refusal) == (100.0, 103.0, None)
    assert quote.target == 133.9  # 30 % over the fill, not over the last price


# -- the hours --------------------------------------------------------------------------


def _square_off_set_to(h: IndexPaperHarness, t: time) -> None:
    h.params = h.params.model_copy(
        update={"paper": h.params.paper.model_copy(update={"square_off_time": t})}
    )


@pytest.mark.parametrize(
    ("day", "wanted", "squared_at"),
    [
        (date(2026, 11, 12), time(15, 15), (15, 15)),
        (date(2026, 11, 12), time(15, 45), (15, 35)),  # options trade until 15:45
        (EXPIRY, time(15, 15), (15, 15)),
        (EXPIRY, time(15, 45), (15, 20)),  # and until 15:30 on their expiry day
    ],
)
def test_the_square_off_is_never_later_than_ten_minutes_before_the_contracts_close(
    day: date, wanted: time, squared_at: tuple[int, int]
) -> None:
    h = IndexPaperHarness(day=day)
    _square_off_set_to(h, wanted)
    trade = h.open()
    due = at(*squared_at, day=day)
    h.paper.tick(due - 1)
    assert trade.id in h.paper.open_trades
    h.now = due
    h.paper.tick(due)
    assert _closed(h, trade).exit_reason == "SQUARE_OFF"
    h.tick(h.ce, 100.0)
    with pytest.raises(PaperError, match="past the square-off time"):
        h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm)


def test_the_margin_before_the_close_is_a_parameter() -> None:
    h = IndexPaperHarness()
    _square_off_set_to(h, time(15, 45))
    h.trade = h.trade.model_copy(
        update={"settlement": h.trade.settlement.model_copy(update={"square_off_before_close": 25})}
    )
    trade = h.open()
    h.paper.tick(at(15, 20))
    assert trade.id not in h.paper.open_trades


def test_an_option_trades_by_hand_after_the_index_has_closed() -> None:
    h = IndexPaperHarness()
    _square_off_set_to(h, time(15, 45))
    h.params = h.params.model_copy(
        update={"signal": h.params.signal.model_copy(update={"last_signal_time": time(15, 45)})}
    )
    h.now = at(15, 32)
    h.tick(h.ce, 100.0)
    assert h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm).is_open


def test_bullion_is_squared_off_before_mcx_closes(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=mcx_at(20, 1, 20))  # MCX closes at 23:30 here
    h.bullion(square_off_time=time(23, 58))
    trade = h.short_silver()
    h.paper.tick(mcx_at(23, 19, 59))
    assert trade.id in h.paper.open_trades
    h.paper.tick(mcx_at(23, 20))
    assert h.trades[-1].exit_reason == "SQUARE_OFF"


def test_a_day_mcx_closes_early_squares_off_before_that_close(tmp_path: Path) -> None:
    """1 January: the morning session alone, to 17:00 (enhancement 88)."""
    h = PaperHarness(tmp_path, now=mcx_at(16, 0), closes={MCX_DAY: time(17, 0)})
    trade = h.short_silver()
    h.paper.tick(mcx_at(16, 49, 59))
    assert trade.id in h.paper.open_trades
    h.paper.tick(mcx_at(16, 50))
    assert h.trades[-1].exit_reason == "SQUARE_OFF"


# -- the feed ---------------------------------------------------------------------------


def test_a_contract_is_held_while_any_trade_on_it_is_open() -> None:
    h = IndexPaperHarness()
    h.tick(h.ce, 100.0)
    first = h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm)
    second = h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm)
    assert [(c.add, c.remove) for c in h.holds] == [([h.ce], [])]
    assert h.paper.held_keys() == [h.ce]
    h.paper.close_manual(first.id)
    assert len(h.holds) == 1
    h.paper.close_manual(second.id)
    assert (h.holds[-1].add, h.holds[-1].remove) == ([], [h.ce])
    assert h.paper.held_keys() == []


def test_an_open_trades_strike_stays_on_the_feed_when_the_chain_moves_away(
    client: TestClient,
) -> None:
    hold_option_prices(client)
    s = app_state(client).session
    part = nse(client)
    assert part.chains is not None
    chains = part.chains
    hub = s.hub
    assert hub is not None
    r = client.post("/api/paper-trades", json={"signal_id": fire_index_signal(client)})
    key = r.json()["instrument_key"]
    wait_until(lambda: "nse_held" in hub.owners(key), what="the contract held")
    spot = part.resolved["NIFTY"].spot.instrument_key
    # the index jumps and stays there: its own walk would bring the chain straight back
    assert s.provider is not None
    assert client.portal is not None
    client.portal.call(s.provider.unsubscribe, [spot])
    publish(client, Tick(key=spot, ts=s.clock.now_ms(), ltp=chains.chains["NIFTY"].atm + 1_000))
    assert key not in chains.chains["NIFTY"].key_set
    wait_until(lambda: hub.owners(key) == {"nse_held"}, what="the chain letting go of it")
    assert key in hub.wanted(hub.roles[EXCHANGE_FEED])

    closed = client.post(f"/api/paper-trades/{r.json()['id']}/close")
    assert closed.status_code == 200, closed.text
    wait_until(lambda: not hub.owners(key), what="the contract let go")
    kinds = [row[0] for row in s.feed_log._conn.execute("SELECT detail FROM feed_events")]
    assert not [d for d in kinds if d.startswith("NIFTY +1 -0")]  # a hold is not a re-centre


def test_a_bullion_contract_held_is_recorded_as_bullions(client: TestClient) -> None:
    s = app_state(client).session
    assert s.hub is not None
    s.hub.want("bullion_held", EXCHANGE_FEED, [GOLD_KEY])
    assert s.markets_wanting(GOLD_KEY) == ["bullion"]
