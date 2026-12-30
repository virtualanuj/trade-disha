"""What a paper trade fills at, and when its market is still there to fill it
(spec §28.1): the bid and the ask, the latest square-off, and the contract kept on the feed."""

from __future__ import annotations

from datetime import time
from typing import TYPE_CHECKING

from tradedisha.core.connections.connector import EXCHANGE_FEED
from tradedisha.testsupport.app import app_state
from tradedisha.testsupport.bullion import DAY as MCX_DAY
from tradedisha.testsupport.bullion import GOLD_KEY, SILVER_KEY
from tradedisha.testsupport.bullion import at as mcx_at
from tradedisha.testsupport.bullion_paper import PaperHarness

if TYPE_CHECKING:
    from pathlib import Path

    from fastapi.testclient import TestClient


# -- the quote --------------------------------------------------------------------------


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


# -- the hours --------------------------------------------------------------------------


def test_bullion_is_squared_off_before_mcx_closes(tmp_path: Path) -> None:
    h = PaperHarness(tmp_path, now=mcx_at(20, 1, 20))  # MCX closes at 23:30 here
    h.bullion(square_off_time=time(23, 58))
    trade = h.short_silver()
    h.paper.tick(mcx_at(22, 59, 59))
    assert trade.id in h.paper.open_trades
    h.paper.tick(mcx_at(23, 0))  # half an hour before the close, as at a broker
    assert h.trades[-1].exit_reason == "SQUARE_OFF"


def test_a_day_mcx_closes_early_squares_off_before_that_close(tmp_path: Path) -> None:
    """1 January: the morning session alone, to 17:00."""
    h = PaperHarness(tmp_path, now=mcx_at(16, 0), closes={MCX_DAY: time(17, 0)})
    trade = h.short_silver()
    h.paper.tick(mcx_at(16, 29, 59))
    assert trade.id in h.paper.open_trades
    h.paper.tick(mcx_at(16, 30))
    assert h.trades[-1].exit_reason == "SQUARE_OFF"


# -- the feed ---------------------------------------------------------------------------


def test_a_bullion_contract_held_is_recorded_as_bullions(client: TestClient) -> None:
    s = app_state(client).session
    assert s.hub is not None
    s.hub.want("bullion_held", EXCHANGE_FEED, [GOLD_KEY])
    assert s.markets_wanting(GOLD_KEY) == ["bullion"]
