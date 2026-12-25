"""A NIFTY option carried overnight and to its expiry (spec §8.10): paid for
when bought, so no evening settlement or margin call; settled in cash at expiry against the
index's average over its last half hour."""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING

import pytest

from tradedisha.core.clock import MarketClock
from tradedisha.core.market.candles import Candle, CandleStore
from tradedisha.testsupport.app import app_state, on_loop
from tradedisha.testsupport.clock import M
from tradedisha.testsupport.nse import hold_option_prices, nse_of
from tradedisha.testsupport.paper import BankHarness, at
from tradedisha.trade.paper_trade import PaperError, PaperTrade

if TYPE_CHECKING:
    from fastapi.testclient import TestClient

THURSDAY = date(2026, 11, 12)
FRIDAY = date(2026, 11, 13)
MONDAY = date(2026, 11, 16)


def _buy(h: BankHarness, direction: str = "BUY_CE", price: float = 100.0) -> PaperTrade:
    call = direction == "BUY_CE"
    h.tick(h.ce if call else h.pe, price)
    return h.paper.open_manual(
        "NIFTY",
        "BUY_CE" if call else "BUY_PE",
        h.r.atm,
        target=price * 50,
        stop=1.0,
        product="CARRY",
    )


def _expiry(t: PaperTrade) -> date:
    return date.fromisoformat(t.expiry)


def _stored(h: BankHarness, t: PaperTrade) -> PaperTrade:
    got = h.paper.store.get(t.id)
    assert got is not None
    return got


def _entry_charges(t: PaperTrade) -> float:
    return t.charge_terms()[0]


def test_a_carried_option_has_no_evening_settlement() -> None:
    h = BankHarness()
    t = _buy(h)
    paid = h.bank.summary()
    h.now = at(15, 46)
    h.tick(h.ce, 80.0, ts=at(15, 44))
    h.paper.tick(h.now)
    assert _stored(h, t).is_open
    assert h.paper.store.marks(t.id) == []
    assert h.bank.summary() == paid
    assert h.paper.last_day(t) == _expiry(t)


@pytest.mark.parametrize(
    ("direction", "away", "worth"),
    [
        ("BUY_CE", 120.0, 120.0),
        ("BUY_CE", -50.0, 0.0),
        ("BUY_PE", -50.0, 50.0),
        ("BUY_PE", 120.0, 0.0),
    ],
)
def test_at_expiry_it_is_settled_against_the_index(
    direction: str, away: float, worth: float
) -> None:
    h = BankHarness()
    t = _buy(h, direction)
    day = _expiry(t)
    h.expiry_prices[("NIFTY", day)] = h.r.atm + away
    h.now = at(15, 29, day=day)
    h.paper.tick(h.now)
    assert _stored(h, t).is_open
    h.now = at(15, 31, day=day)
    h.paper.tick(h.now)
    closed = _stored(h, t)
    assert (closed.exit_reason, closed.exit_price) == ("EXPIRY", worth)
    assert (closed.exit_ts, closed.exit_fill_quality) == (at(15, 30, day=day), "live")
    # nothing is sold, so the one charge is the tax on what it pays
    tax = round(0.15 / 100 * worth * t.qty, 2)
    assert closed.cost == round(_entry_charges(t) + tax, 2)
    assert closed.net == round((worth - 100.0) * t.qty - closed.cost, 2)
    assert dict(closed.charge_lines()).keys().isdisjoint({"Square-off fee"})
    payout = round(worth * t.qty - tax, 2)
    assert (closed.closing_cash, closed.arriving) == (0.0, payout)
    assert (closed.arrives_on is None) == (payout == 0)
    h.now = at(9, 0, day=day + timedelta(days=7))
    assert h.bank.summary().balance == round(100_000.0 + (closed.net or 0.0), 2)


def test_it_waits_for_the_index_price() -> None:
    h = BankHarness()
    t = _buy(h)
    day = _expiry(t)
    h.now = at(15, 31, day=day)
    h.paper.tick(h.now)
    assert _stored(h, t).is_open
    assert h.paper.expired() == [("NIFTY", day)]
    h.expiry_prices[("NIFTY", day)] = h.r.atm + 10.0
    h.now += 60_000
    h.paper.tick(h.now)
    assert _stored(h, t).exit_price == 10.0
    assert h.paper.expired() == []


def test_with_no_index_price_it_closes_at_its_own_last_one() -> None:
    h = BankHarness()
    t = _buy(h)
    day = _expiry(t)
    h.tick(h.ce, 42.0, ts=at(15, 20, day=day))
    for minute in (31, 40, 47):
        h.now = at(15, minute, day=day)
        h.paper.tick(h.now)
    closed = _stored(h, t)
    assert (closed.exit_reason, closed.exit_price) == ("EXPIRY", 42.0)
    assert (closed.exit_fill_quality, closed.exit_price_age_ms) == ("stale", 10 * M)


def test_an_expiry_missed_while_the_app_was_off_is_settled_at_the_next_start() -> None:
    h = BankHarness()
    t = _buy(h)
    day = _expiry(t)
    h.expiry_prices[("NIFTY", day)] = h.r.atm + 75.0
    h.now = at(9, 20, day=day + timedelta(days=2))
    h.restart()
    closed = _stored(h, t)
    assert (closed.exit_reason, closed.exit_price) == ("EXPIRY", 75.0)
    assert closed.exit_ts == at(15, 30, day=day)
    assert closed.arrives_on == (day + timedelta(days=1)).isoformat()


def test_an_option_may_be_carried_into_its_expiry_day_but_not_past_it() -> None:
    h = BankHarness()
    t = _buy(h)
    assert h.paper.quote_manual("NIFTY", "BUY_CE", h.r.atm).carry_until == t.expiry
    day = _expiry(t)
    h.now = at(15, 25, day=day)  # past the intraday square-off of an expiry day
    h.tick(h.ce, 60.0)
    h.paper.tick(h.now)
    assert _stored(h, t).is_open
    with pytest.raises(PaperError, match="square-off"):
        h.paper.set_product(t.id, "INTRADAY")


def test_a_replay_leaves_carried_trades_alone() -> None:
    h = BankHarness()
    t = _buy(h)
    h.carry = False
    h.now = at(9, 20, day=MONDAY)
    h.restart()
    assert h.paper.open_trades == {}
    assert _stored(h, t) == t
    h.now = at(10, 0, day=MONDAY)
    h.tick(h.ce, 101.0)
    q = h.paper.quote_manual("NIFTY", "BUY_CE", h.r.atm)
    assert "replay" in (q.carry_refusal or "")
    with pytest.raises(PaperError, match="replay"):
        _buy(h)


def test_carried_trades_wait_out_a_restart_with_their_levels() -> None:
    h = BankHarness()
    h.tick(h.ce, 100.0)
    t = h.paper.open_manual("NIFTY", "BUY_CE", h.r.atm, target=130, stop=80, product="CARRY")
    h.now = at(9, 10, day=FRIDAY)
    h.restart()
    h.tick(h.ce, 140.0)  # a price sent before the open is yesterday's
    assert _stored(h, t).is_open
    h.now = at(9, 15, day=FRIDAY)
    h.tick(h.ce, 150.0)
    closed = _stored(h, t)
    assert (closed.exit_reason, closed.exit_price) == ("TARGET", 150.0)
    assert closed.exit_fill_quality == "after_gap"


# -- the market's side: NIFTY's average ---------------------------------------------------


def test_the_expiry_price_is_the_average_of_the_last_half_hour(client: TestClient) -> None:
    td = app_state(client)
    nse = nse_of(td.session)
    key = nse.resolved["NIFTY"].spot.instrument_key
    day = THURSDAY
    start = at(15, 0, day=day)
    closes = [25_000.0 + i for i in range(30)]
    candles = [Candle(key, start + i * M, c, c, c, c, 0) for i, c in enumerate(closes)]
    candles += [Candle(key, start - M, 1.0, 1.0, 1.0, 1.0, 0)]
    candles += [Candle(key, start + 30 * M, 9.0, 9.0, 9.0, 9.0, 0)]
    on_loop(client, CandleStore(td.conn).write_many, candles)
    assert nse.expiry_price("NIFTY", day) == 25_014.5
    assert nse.expiry_price("NIFTY", FRIDAY) is None


@pytest.mark.parametrize("recorded", ["one minute", "filler for an outage"])
def test_missing_expiry_minutes_are_fetched(client: TestClient, recorded: str) -> None:
    """With only part of the half hour recorded, or minutes carried forward over an outage, the
    live feed's history fills it in first."""
    td = app_state(client)
    nse = nse_of(td.session)
    key = nse.resolved["NIFTY"].spot.instrument_key
    start = at(15, 0)

    class Rest:
        asked: list[tuple[str, date]] = []  # noqa: RUF012 -- a test stand-in

        async def day(self, key: str, day: date) -> list[Candle]:
            self.asked.append((key, day))
            return [Candle(key, start + i * M, 5.0, 5.0, 5.0, 100.0, 0) for i in range(30)]

    minutes = [Candle(key, start, 1.0, 1.0, 1.0, 1.0, 0)]
    if recorded == "filler for an outage":
        minutes += [
            Candle(key, start + i * M, 1.0, 1.0, 1.0, 1.0, 0, synthetic=True) for i in range(1, 30)
        ]
    on_loop(client, CandleStore(td.conn).write_many, minutes)
    td.session.rest = Rest  # type: ignore[assignment, method-assign]
    assert nse.expiry_price("NIFTY", THURSDAY) is None  # more may come
    assert client.portal is not None
    client.portal.call(nse.fetch_expiry, "NIFTY", THURSDAY)
    assert Rest.asked == [(key, THURSDAY)]
    assert nse.expiry_price("NIFTY", THURSDAY) == 100.0


# -- the API ----------------------------------------------------------------------------


def _open_carried(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    td = app_state(client)
    # in the morning, so it passes on an evening when the contract has just expired
    morning = td.clock.now().replace(hour=10, minute=0)
    monkeypatch.setattr(td.clock, "_source", lambda: morning)
    hold_option_prices(client)
    strike = nse_of(td.session).resolved["NIFTY"].atm
    body = {"index": "NIFTY", "direction": "BUY_CE", "strike": strike, "product": "CARRY"}
    r = client.post("/api/paper-trades/manual", json=body)
    assert r.status_code == 201, r.text
    return dict(r.json())


def test_the_api_opens_switches_and_shows_a_carried_trade(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    trade = _open_carried(client, monkeypatch)
    assert (trade["product"], trade["last_day"]) == ("CARRY", trade["expiry"])
    url = f"/api/paper-trades/{trade['id']}"
    switched = client.patch(f"{url}/product", json={"product": "INTRADAY"}).json()
    assert switched["product"] == "INTRADAY"
    assert switched["last_day"] == app_state(client).clock.today().isoformat()
    assert client.patch(f"{url}/product", json={"product": "SWING"}).status_code == 422
    assert client.get(url).json()["marks"] == []
    missing = client.patch("/api/paper-trades/nope/product", json={"product": "CARRY"})
    assert missing.status_code == 404
    client.post(f"{url}/close")
    assert client.patch(f"{url}/product", json={"product": "CARRY"}).status_code == 409
    assert client.get("/api/bank").json()["call"] is None


def test_the_clock_finds_the_trading_day_before(client: TestClient) -> None:
    clock: MarketClock = app_state(client).clock
    assert clock.trading_day_before(MONDAY) == FRIDAY
