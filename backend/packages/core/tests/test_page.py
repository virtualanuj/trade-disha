"""The page's files: what a browser may keep, and what is sent compressed (spec §12.3)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.testclient import TestClient

from tradedisha.core.api.page import ASK, KEEP, PageFiles
from tradedisha.core.main import COMPRESS_FROM


@pytest.fixture
def page(tmp_path: Path) -> TestClient:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>TradeDisha</html>")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    (tmp_path / "assets" / "index-abc123.js").write_text("let a = 1;\n" * 2000)
    app = FastAPI()
    app.add_middleware(GZipMiddleware, minimum_size=COMPRESS_FROM)
    app.mount("/", PageFiles(directory=tmp_path, html=True))
    return TestClient(app)


def test_a_hashed_file_is_kept_for_good(page: TestClient) -> None:
    assert page.get("/assets/index-abc123.js").headers["cache-control"] == KEEP


@pytest.mark.parametrize("path", ["/", "/index.html", "/favicon.svg"])
def test_any_other_file_is_checked_at_each_load(page: TestClient, path: str) -> None:
    assert page.get(path).headers["cache-control"] == ASK


def test_a_missing_hashed_file_is_not_kept(page: TestClient) -> None:
    r = page.get("/assets/index-gone.js")
    assert r.status_code == 404
    assert r.headers.get("cache-control") != KEEP


def test_a_large_file_is_sent_compressed_and_a_small_one_as_it_is(page: TestClient) -> None:
    big = page.get("/assets/index-abc123.js", headers={"Accept-Encoding": "gzip"})
    assert big.headers["content-encoding"] == "gzip"
    assert big.text.startswith("let a = 1;")
    small = page.get("/favicon.svg", headers={"Accept-Encoding": "gzip"})
    assert "content-encoding" not in small.headers
