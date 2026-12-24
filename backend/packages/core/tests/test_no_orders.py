"""No real-order code path, in any connector or in the paper trades (CLAUDE.md's hard rule).

Every connector installed (`core:connections.py:installed_connectors`) is scanned: no
identifier or string in its code names an order, position or trade call, and every Upstox
URL it holds is a market-data or login one. Prose (docstrings, comments) may say there is
no order path; code may not have one. cTrader's own check of the messages it may send is
`ctrader/tests/feed/test_ctrader.py` (`SENDABLE`), and Coinbase's of its addresses and
channels `coinbase/tests/` (`CHANNELS`, public prices only).

The `trade` package holds paper trades only: it is scanned for the same names, and imports
no connector and nothing that can open a connection.
"""

from __future__ import annotations

import ast
import importlib
import re
from pathlib import Path

from tradedisha.core.connections import installed_connectors

GENERATED = "/feed/proto/"  # protoc output: the market-data feed's messages only

# order, position and trade calls, in any broker's spelling
FORBIDDEN = re.compile(
    r"(place|modify|cancel|amend|new|exit|square)_?orders?"
    r"|close_?position|/orders?\b|/portfolio|/trade/|/charges|/margins?\b|/gtt"
    r"|ProtoOA(NewOrder|AmendOrder|AmendPositionSLTP|CancelOrder|ClosePosition)",
    re.IGNORECASE,
)
UPSTOX_HOSTS = ("https://api.upstox.com", "https://assets.upstox.com")
UPSTOX_ALLOWED = (
    "https://api.upstox.com/v2/login/",
    "https://api.upstox.com/v2/logout",
    "https://api.upstox.com/v2/market-quote/",
    "https://api.upstox.com/v3/market-quote/",
    "https://api.upstox.com/v2/option/chain",
    "https://api.upstox.com/v2/news",
    "https://api.upstox.com/v2/market/holidays",
    "https://api.upstox.com/v2/market/fii",
    "https://api.upstox.com/v2/market/dii",
    "https://api.upstox.com/v2/fundamentals/",
    "https://api.upstox.com/v3/historical-candle/",
    "https://api.upstox.com/v2/expired-instruments/historical-candle/",
    "https://api.upstox.com/v3/feed/market-data-feed/authorize",
    "https://assets.upstox.com/market-quote/instruments/",
)


TRADE = Path(__file__).resolve().parents[2] / "trade" / "src" / "tradedisha" / "trade"
# what reaches a network or starts a program that could, in the standard library and ours
NETWORK = {
    *("httpx", "requests", "aiohttp", "urllib", "urllib3", "http", "websockets", "websocket"),
    *("socket", "ssl", "asyncio", "socketserver", "ftplib", "smtplib", "xmlrpc", "subprocess"),
}


def _package_dirs() -> dict[str, Path]:
    out: dict[str, Path] = {}
    for name, decl in installed_connectors().items():
        module = importlib.import_module(decl.open.__module__)
        assert module.__file__ is not None
        out[name] = Path(module.__file__).parent
    return out


def _code_text(path: Path) -> list[tuple[int, str]]:
    """Identifiers and string literals, docstrings left out, with their lines."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                docstrings.add(id(body[0].value))
    out: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in docstrings:
                out.append((node.lineno, node.value))
        elif isinstance(node, ast.Name):
            out.append((node.lineno, node.id))
        elif isinstance(node, ast.Attribute):
            out.append((node.lineno, node.attr))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.append((node.lineno, node.name))
    return out


def _sources(root: Path) -> list[Path]:
    return [f for f in sorted(root.rglob("*.py")) if GENERATED not in f.as_posix()]


def test_every_connector_is_scanned() -> None:
    assert {"upstox", "ctrader", "coinbase"} <= set(_package_dirs())


def test_no_connector_names_an_order_position_or_trade_call() -> None:
    found = [
        f"{f.name}:{line}: {text!r}"
        for root in _package_dirs().values()
        for f in _sources(root)
        for line, text in _code_text(f)
        if FORBIDDEN.search(text)
    ]
    assert found == []


def test_paper_trades_name_no_order_position_or_trade_call() -> None:
    sources = _sources(TRADE)
    assert len(sources) > 5  # the scan sees them
    found = [
        f"{f.name}:{line}: {text!r}"
        for f in sources
        for line, text in _code_text(f)
        if FORBIDDEN.search(text) or text.startswith(("http://", "https://", "wss://"))
    ]
    assert found == []


def test_paper_trades_reach_no_connector_and_no_network() -> None:
    bad = []
    for f in _sources(TRADE):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module, *(f"{node.module}.{a.name}" for a in node.names)]
            bad += [
                (f.name, n)
                for n in names
                if n.split(".")[0] in NETWORK
                or n.startswith(tuple(f"tradedisha.{c}" for c in _package_dirs()))
                or n == "tradedisha.core.connections"
            ]
    assert bad == []


def test_every_upstox_url_is_market_data_or_login() -> None:
    root = _package_dirs()["upstox"]
    urls = [
        (f.name, text)
        for f in _sources(root)
        for _, text in _code_text(f)
        if text.startswith(UPSTOX_HOSTS)
    ]
    assert urls  # the scan sees them
    bad = [
        (name, u)
        for name, u in urls
        if u.rstrip("/") not in UPSTOX_HOSTS and not u.startswith(UPSTOX_ALLOWED)
    ]
    assert bad == []


def test_the_scan_catches_an_order_call() -> None:
    """The patterns themselves: what a real-order path would have to contain."""
    for text in (
        "place_order",
        "https://api.upstox.com/v2/order/place",
        "/v3/order/modify",
        "ProtoOANewOrderReq",
        "cancelOrder",
        "/v2/portfolio/positions",
    ):
        assert FORBIDDEN.search(text), text
    for text in ("ORDER BY id DESC", "in file order", "market-quote/ltp"):
        assert not FORBIDDEN.search(text), text
