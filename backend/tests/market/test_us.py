"""US prices for bullion (E30): the tracker and the session's per-metal US read."""

from __future__ import annotations

from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from tests.test_bullion_minis import M, _contracts
from tests.test_bullion_trading import GOLD_KEY, _rising, at
from tradedisha.app_state import AppState
from tradedisha.engine.bullion_bias import BullionBiasEngine
from tradedisha.feed.alpaca import Bar
from tradedisha.feed.bus import StampedTick
from tradedisha.feed.provider import Tick
from tradedisha.indicators import IndicatorResult
from tradedisha.market.bullion import BullionTracker
from tradedisha.market.candles import MINUTE_MS
from tradedisha.market.us import UsTracker
from tradedisha.parameters.model import ParameterSet
from tradedisha.store.db import connect

M0 = 1_796_828_400_000 - 1_796_828_400_000 % MINUTE_MS


def _tick(key: str, ts: int, ltp: float, **kw: float) -> StampedTick:
    return StampedTick(Tick(key=key, ts=ts, ltp=ltp, **kw), ts)  # type: ignore[arg-type]


def test_the_tracker_keeps_its_symbols_only_with_quotes_and_the_previous_close() -> None:
    us = UsTracker({"gold": "GLD", "silver": "SLV", "dollar": "UUP", "bogus": "X"})
    assert us.keys == frozenset({"US|GLD", "US|SLV", "US|UUP"})
    us.on_tick(_tick("US|GLD", M0 + 1_000, 250.0, close_prev=248.0))
    us.on_tick(_tick("MCX_FO|1", M0 + 2_000, 1.0))
    quotes = {q.name: q for q in us.quotes()}
    assert (quotes["gold"].ltp, quotes["gold"].prev_close) == (250.0, 248.0)
    assert quotes["silver"].ltp is None
    us.set_prev_close("silver", 29.5)
    assert {q.name: q for q in us.quotes()}["silver"].prev_close == 29.5


def test_the_series_has_seeded_and_live_closes_and_goes_stale() -> None:
    us = UsTracker({"gold": "GLD"})
    us.seed("gold", [Bar(M0 - (2 - i) * MINUTE_MS, 1, 1, 1, 100.0 + i, 10) for i in range(2)])
    us.on_tick(_tick("US|GLD", M0 + 5_000, 102.0))
    s = us.series("gold", upto_minute_ts=M0, now_ms=M0 + 10_000, max_age_ms=180_000)
    assert s is not None
    assert s.closes == (100.0, 101.0, 102.0)
    assert s.fresh
    later = us.series("gold", upto_minute_ts=M0, now_ms=M0 + 600_000, max_age_ms=180_000)
    assert later is not None
    assert not later.fresh
    assert us.series("silver", upto_minute_ts=M0, now_ms=M0, max_age_ms=1) is None


def test_each_metal_and_its_mini_read_their_own_us_etf(client: TestClient) -> None:
    td: AppState = client.app.state.td  # type: ignore[attr-defined]
    s = td.session
    assert client.portal is not None
    assert s.bullion_us("GOLD", M0) == []  # no US prices on the synthetic feed
    us = UsTracker({"gold": "GLD", "silver": "SLV", "dollar": "UUP"})
    client.portal.call(s.attach_us, us)
    now = s.clock.now_ms()
    minute = now - now % MINUTE_MS
    for name, base in (("GLD", 250.0), ("SLV", 30.0), ("UUP", 28.0)):
        us.seed(
            "gold" if name == "GLD" else "silver" if name == "SLV" else "dollar",
            [Bar(minute - (20 - i) * MINUTE_MS, 1, 1, 1, base, 1) for i in range(20)],
        )
    # GLD up 0.15 % in the window, SLV down 0.6 %, the dollar flat
    client.portal.call(s.tick_bus.publish, _tick("US|GLD", now, 250.375))
    client.portal.call(s.tick_bus.publish, _tick("US|SLV", now, 29.82))
    client.portal.call(s.tick_bus.publish, _tick("US|UUP", now, 28.0))
    gold = {r.name: r for r in s.bullion_us("GOLDM", minute)}
    silver = {r.name: r for r in s.bullion_us("SILVERM", minute)}
    assert gold["us_metal"].note.startswith("US GLD +0.15%")
    assert gold["us_metal"].score > 0
    assert silver["us_metal"].note.startswith("US SLV -0.60%")
    assert silver["us_metal"].score == -1.0
    assert gold["us_dollar"].quality == "ok"
    assert gold["us_dollar"].score == 0.0


def test_the_bias_counts_the_us_vote_unless_its_switch_is_off(tmp_path: Path) -> None:
    t = BullionTracker(_contracts(minis=False))
    t0 = at(20, 1)
    t.seed("GOLD", _rising(GOLD_KEY, t0, 30))
    asked: list[tuple[str, int]] = []

    def us(metal: str, minute_ts: int) -> list[IndicatorResult]:
        asked.append((metal, minute_ts))
        return [IndicatorResult("us_metal", "macro", 1.0, "US GLD +0.30% in 15 min")]

    params = ParameterSet()
    engine = BullionBiasEngine(
        tracker=t, params=lambda: params, conn=connect(tmp_path / "b.sqlite"), us=us
    )
    b = engine.evaluate("GOLD", t0 + 29 * M)
    assert asked == [("GOLD", t0 + 29 * M)]
    vote = next(c for c in b.bias.contributions if c.result.name == "us_metal")
    assert vote.enabled
    assert vote.contribution > 0

    off = params.factors.gold.model_copy(update={"us_metal": "off"})
    params = params.model_copy(update={"factors": params.factors.model_copy(update={"gold": off})})
    b = engine.evaluate("GOLD", t0 + 29 * M)
    vote = next(c for c in b.bias.contributions if c.result.name == "us_metal")
    assert not vote.enabled
    assert vote.contribution == 0


def test_us_symbols_join_the_quotes_with_their_change(client: TestClient) -> None:
    td: AppState = client.app.state.td  # type: ignore[attr-defined]
    s = td.session
    assert client.portal is not None
    assert [q["name"] for q in client.get("/api/quotes").json()] == ["SENSEX"]
    us = UsTracker({"gold": "GLD", "silver": "SLV"})
    us.set_prev_close("gold", 250.0)
    client.portal.call(s.attach_us, us)
    client.portal.call(s.tick_bus.publish, _tick("US|GLD", s.clock.now_ms(), 252.5))
    quotes = {q["name"]: q for q in client.get("/api/quotes").json()}
    assert (quotes["GLD"]["ltp"], quotes["GLD"]["change"], quotes["GLD"]["change_pct"]) == (
        252.5,
        2.5,
        1.0,
    )
    assert quotes["SLV"]["ltp"] is None


def test_a_failing_alpaca_start_still_loads_and_never_raises(client: TestClient) -> None:
    """The REST start-up fails (Alpaca down): the tracker loads empty and the stream is set
    up to keep retrying, so nothing stops the Upstox feed from starting."""
    td: AppState = client.app.state.td  # type: ignore[attr-defined]
    s = td.session
    assert client.portal is not None
    saved = (s.settings, s.http_transport, s._alpaca)
    s.settings = s.settings.model_copy(
        update={"feed_provider": "upstox", "alpaca_key_id": "k", "alpaca_secret_key": "x"}
    )
    s.http_transport = httpx.MockTransport(lambda req: httpx.Response(503))
    try:
        tracker = client.portal.call(s._load_us)
        assert tracker is not None
        assert tracker.keys == frozenset(
            {"US|GLD", "US|SLV", "US|UUP", "US|TIP", "US|GDX", "US|SIL"}
        )
        assert s._alpaca is not None
    finally:
        s.settings, s.http_transport, s._alpaca = saved


def test_no_key_means_no_us_prices(client: TestClient) -> None:
    td: AppState = client.app.state.td  # type: ignore[attr-defined]
    s = td.session
    assert client.portal is not None
    saved = s.settings
    s.settings = s.settings.model_copy(update={"feed_provider": "upstox"})
    try:
        assert client.portal.call(s._load_us) is None
    finally:
        s.settings = saved


def test_real_yields_count_for_every_metal_and_miners_for_their_own(client: TestClient) -> None:
    td: AppState = client.app.state.td  # type: ignore[attr-defined]
    s = td.session
    assert client.portal is not None
    us = UsTracker(
        {"real_yield": "TIP", "gold_miners": "GDX", "silver_miners": "SIL", "gold": "GLD"}
    )
    client.portal.call(s.attach_us, us)
    now = s.clock.now_ms()
    minute = now - now % MINUTE_MS
    for name, base in (("real_yield", 110.0), ("gold_miners", 40.0), ("silver_miners", 30.0)):
        us.seed(name, [Bar(minute - (20 - i) * MINUTE_MS, 1, 1, 1, base, 1) for i in range(20)])
    client.portal.call(s.tick_bus.publish, _tick("US|TIP", now, 110.11))  # +0.10 %
    client.portal.call(s.tick_bus.publish, _tick("US|GDX", now, 40.24))  # +0.60 %
    client.portal.call(s.tick_bus.publish, _tick("US|SIL", now, 29.82))  # -0.60 %
    gold = {r.name: r for r in s.bullion_us("GOLDM", minute)}
    silver = {r.name: r for r in s.bullion_us("SILVERM", minute)}
    assert gold["us_real_yield"].note.startswith("US real yields (TIP) +0.10%")
    assert silver["us_real_yield"].score == gold["us_real_yield"].score > 0
    assert gold["us_miners"].note.startswith("US miners (GDX) +0.60%")
    assert abs(gold["us_miners"].score - 1.0) < 1e-9
    assert silver["us_miners"].note.startswith("US miners (SIL) -0.60%")
    assert abs(silver["us_miners"].score + 1.0) < 1e-9
    assert silver["us_metal"].quality == "warming"  # no SLV symbol in this tracker
