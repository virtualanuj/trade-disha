"""The module seam (core:modules.py): the session drives each market's part in the app's
order, takes a failed start back, and an app is chosen only when its markets are there."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, time
from pathlib import Path

import pytest

from tradedisha.core.apps import AppDeclaration, UnknownAppError
from tradedisha.core.clock import IST, MarketClock
from tradedisha.core.config import CoreSettings
from tradedisha.core.engine.trading import NoTrades
from tradedisha.core.events import EventBus
from tradedisha.core.market.session import Session
from tradedisha.core.metrics.latency import LatencyTracker
from tradedisha.core.modules import (
    AppModule,
    MarketPart,
    app_modules,
    parameter_service,
    select_app,
)
from tradedisha.core.store.db import connect
from tradedisha.testsupport.app import eventually


class Recorder(MarketPart):
    """A market that notes each hook it is driven through."""

    def __init__(self, name: str, calls: list[str], *, fail_loads: int = 0) -> None:
        self.name = name
        self.calls = calls
        self.fail_loads = fail_loads
        self.groups: dict[str, str] = {}

    async def load(self, today: date) -> None:
        self.calls.append(f"{self.name}.load")
        if self.fail_loads:
            self.fail_loads -= 1
            raise RuntimeError(f"{self.name} did not load")

    def undo(self) -> None:
        self.calls.append(f"{self.name}.undo")

    def close_minutes(self, now_ms: int) -> None:
        self.calls.append(f"{self.name}.minutes")

    def timers(self, now_ms: int) -> None:
        self.calls.append(f"{self.name}.timers")

    def track_gaps(self) -> None:
        self.calls.append(f"{self.name}.gaps")

    def stop(self) -> None:
        self.calls.append(f"{self.name}.stop")

    def instrument_groups(self) -> dict[str, str]:
        return self.groups

    def group_names(self) -> list[str]:
        return [self.name.upper()]


class FakeModule(AppModule):
    def __init__(self, name: str, make: Callable[[], MarketPart]) -> None:
        self.name = name
        self._make = make

    def market(self, session: Session) -> MarketPart | None:
        return self._make()


def _session(tmp_path: Path, parts: list[Recorder]) -> Session:
    settings = CoreSettings(
        _env_file=None, db_path=tmp_path / "t.sqlite", feed_provider="synthetic"
    )
    conn = connect(settings.db_path)
    params = parameter_service(conn, settings, [])
    params.load()
    clock = MarketClock(
        market_open=time(9, 15),
        market_close=time(15, 30),
        pre_open_start=time(9, 0),
        source=lambda: datetime(2026, 12, 17, 10, 0, tzinfo=IST),
    )
    modules = [FakeModule(p.name, lambda p=p: p) for p in parts]  # type: ignore[misc]
    return Session(
        settings,
        conn,
        clock,
        bus=EventBus(),
        latency=LatencyTracker(),
        params=lambda: params.params,
        modules=modules,
    )


async def test_the_parts_load_and_keep_house_in_the_apps_order(tmp_path: Path) -> None:
    calls: list[str] = []
    session = _session(tmp_path, [Recorder("a", calls), Recorder("b", calls)])
    assert [p.name for p in session.parts] == ["a", "b"]
    assert session.primary() is session.parts[0]
    await session.start()
    try:
        assert calls[:2] == ["a.load", "b.load"]
        await eventually(lambda: "b.gaps" in calls, "a housekeeping pass")
    finally:
        await session.stop()
    one_pass = calls[calls.index("a.minutes") : calls.index("b.gaps") + 1]
    # every market's quiet minutes close before any market's engine reads them
    assert one_pass == ["a.minutes", "b.minutes", "a.timers", "b.timers", "a.gaps", "b.gaps"]
    assert calls[-2:] == ["a.stop", "b.stop"]


async def test_a_failed_load_is_taken_back_and_a_retry_starts_clean(tmp_path: Path) -> None:
    """The app's first market: without it there is no app."""
    calls: list[str] = []
    session = _session(tmp_path, [Recorder("a", calls, fail_loads=1), Recorder("b", calls)])
    consumers = len(session.tick_bus)
    with pytest.raises(RuntimeError, match="a did not load"):
        await session.start()
    assert not session.started
    assert calls == ["a.load", "a.undo", "b.undo"]
    assert len(session.tick_bus) == consumers  # nothing the attempt wired stays
    await session.start()
    try:
        assert session.started_day is not None  # set with `started`
        assert calls[3:5] == ["a.load", "b.load"]
    finally:
        await session.stop()


async def test_a_later_market_that_fails_to_load_is_undone_and_the_app_starts(
    tmp_path: Path,
) -> None:
    calls: list[str] = []
    parts = [Recorder("a", calls), Recorder("b", calls, fail_loads=1), Recorder("c", calls)]
    session = _session(tmp_path, parts)
    await session.start()
    try:
        assert session.started
        assert calls[:4] == ["a.load", "b.load", "b.undo", "c.load"]
    finally:
        await session.stop()


def test_the_first_market_wins_a_key_two_list(tmp_path: Path) -> None:
    calls: list[str] = []
    a, b = Recorder("a", calls), Recorder("b", calls)
    a.groups, b.groups = {"K1": "A"}, {"K1": "B", "K2": "B"}
    session = _session(tmp_path, [a, b])
    assert session.instrument_groups() == {"K1": "A", "K2": "B"}
    assert session.group_names() == ["A", "B"]


def test_an_unknown_app_is_refused_with_the_installed_ones(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    apps = {"one": AppDeclaration("one", ("m",), ())}
    monkeypatch.setattr("tradedisha.core.modules.installed_apps", lambda: apps)
    with pytest.raises(UnknownAppError, match="installed: one"):
        select_app("two")


def test_a_market_without_what_it_requires_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    class Needy(AppModule):
        name = "needy"
        requires = ("base",)

    apps = {"app": AppDeclaration("app", ("needy",), ())}
    monkeypatch.setattr("tradedisha.core.modules.installed_apps", lambda: apps)
    monkeypatch.setattr("tradedisha.core.modules.installed_modules", lambda: {"needy": Needy()})
    with pytest.raises(UnknownAppError, match="requires base"):
        select_app("app")
    monkeypatch.setattr("tradedisha.core.modules.installed_modules", lambda: {})
    with pytest.raises(UnknownAppError, match="not installed: needy"):
        select_app("app")


def test_features_come_after_the_markets_and_must_be_installed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Plain(AppModule):
        def __init__(self, name: str) -> None:
            self.name = name

    app = AppDeclaration("app", ("a", "b"), (), features=("extra",))
    installed: dict[str, AppModule] = {n: Plain(n) for n in ("extra", "b", "a")}
    monkeypatch.setattr("tradedisha.core.modules.installed_apps", lambda: {"app": app})
    monkeypatch.setattr("tradedisha.core.modules.installed_modules", lambda: installed)
    assert [m.name for m in app_modules(select_app("app"))] == ["a", "b", "extra"]
    del installed["extra"]
    with pytest.raises(UnknownAppError, match="features not installed: extra"):
        select_app("app")


def test_a_session_without_a_trade_module_has_no_trades(tmp_path: Path) -> None:
    assert isinstance(_session(tmp_path, [Recorder("a", [])]).trading, NoTrades)
