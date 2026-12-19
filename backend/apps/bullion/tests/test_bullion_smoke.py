"""The bullion app's smoke test (decision 14): `create_app` on the synthetic feed loads the
app's own packages and nothing else. The app gate (`make gate APP=bullion`) runs it in an
environment holding only those packages, where the last test also runs."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tradedisha.core.main import create_app, startup_summary
from tradedisha.testsupport.app import app_state, feed_session
from tradedisha.testsupport.apps import (
    app_settings,
    depends_on,
    first_frame,
    installed,
    left_out,
    route_packages,
)

APP = "bullion"


@pytest.fixture
def smoke_client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(app_settings(APP, tmp_path, synthetic_mcx=True))) as c:
        yield c


def test_it_loads_its_modules_and_routes(smoke_client: TestClient) -> None:
    assert [m.name for m in feed_session(smoke_client).modules] == ["bullion", "macro", "trade"]
    assert route_packages(smoke_client) <= depends_on(APP)


def test_its_startup_line_names_its_packages(smoke_client: TestClient) -> None:
    line = startup_summary(app_state(smoke_client))
    assert line.startswith(f"starting app={APP} packages=")
    versions = dict(p.split("=") for p in line.split()[2].removeprefix("packages=").split(","))
    assert set(versions) == depends_on(APP)
    assert "?" not in versions.values()  # each one installed


def test_it_sends_a_hello_then_a_market_frame(smoke_client: TestClient) -> None:
    assert first_frame(smoke_client, "bullion")["payload"]


@pytest.mark.skipif(
    any(installed(p) for p in left_out(APP)), reason="runs in the app gate (left-out installed)"
)
def test_no_left_out_package_is_installed_or_loaded(smoke_client: TestClient) -> None:
    assert feed_session(smoke_client).modules  # the app ran
    loaded = {m.split(".")[1] for m in sys.modules if m.startswith("tradedisha.")}
    assert not loaded & left_out(APP)
