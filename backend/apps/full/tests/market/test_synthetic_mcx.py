"""The synthetic feed plays MCX bullion and macro beside NIFTY, or leaves them out, each on its
own hours."""

from __future__ import annotations

from datetime import time

from fastapi.testclient import TestClient

from tradedisha.bullion.market.tracker import MARKETS
from tradedisha.core.main import create_app
from tradedisha.testsupport.app import feed_session, wait_until
from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.macro import macro_of
from tradedisha.testsupport.nse import nse_of
from tradedisha.testsupport.settings import FullSettings


def test_bullion_and_macro_load_from_generated_contracts(mcx_client: TestClient) -> None:
    s = feed_session(mcx_client)
    b, m, chains = bullion_of(s).tracker, macro_of(s).tracker, bullion_of(s).chains
    assert b is not None
    assert m is not None
    assert tuple(b.contracts) == MARKETS
    assert set(m.contracts) == {"usdinr", "crude", "gold", "silver"}
    assert m.contracts["gold"].instrument_key == b.near_key("GOLD")
    assert chains is not None
    assert set(chains.chains) == {"GOLD", "SILVER"}
    assert nse_of(s).gift is None  # GIFT Nifty is fetched live only
    keys = s.subscription_keys()
    assert len(keys) == len(set(keys))


def test_with_hours_enforced_mcx_is_quiet_outside_them(settings: FullSettings) -> None:
    """MCX never opens (open = close), so its walks stay quiet while NIFTY ticks."""
    shut = settings.model_copy(
        update={
            "synthetic_mcx": True,
            "enforce_signal_hours": True,
            "mcx_open": time(0, 0),
            "mcx_close": time(0, 0),
        }
    )
    with TestClient(create_app(shut)) as c:
        s = feed_session(c)
        b = bullion_of(s).tracker
        assert b is not None
        wait_until(lambda: nse_of(s).last_index_tick_ts is not None, what="NIFTY ticks")
        first = nse_of(s).last_index_tick_ts
        wait_until(
            lambda: (nse_of(s).last_index_tick_ts or 0) > (first or 0) + 200, what="more ticks"
        )
        assert bullion_of(s).gaps.last_tick_ts is None
        status = bullion_of(s).status()
        assert status is not None
        assert status[0] in ("closed", "holiday")


def test_off_the_synthetic_feed_is_nifty_alone(client: TestClient) -> None:
    s = feed_session(client)
    assert bullion_of(s).tracker is None
    assert macro_of(s).tracker is None
