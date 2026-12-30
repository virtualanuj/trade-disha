"""One paper bank for every market (spec §29.1): each market's margins beside the opening balance,
and an app that lists another market's trades. The bank itself: `apps/nse/tests/test_bank.py` and
`apps/bullion/tests/test_bank.py`."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tradedisha.bullion.parameters import BULLION_SECTION, BullionParams
from tradedisha.core.main import create_app
from tradedisha.core.parameters.schema import describe
from tradedisha.testsupport.app import accept_disclaimer
from tradedisha.testsupport.bullion import gold_signal
from tradedisha.testsupport.settings import FullSettings, full_params
from tradedisha.trade.parameters import TRADE_SECTION, TradeParams

# -- parameters -------------------------------------------------------------------------------


def test_opening_balance_and_margins_are_editable_parameters() -> None:
    p = full_params()
    assert p.section(TradeParams).bank.opening_balance == 2_500_000
    b = p.section(BullionParams).bullion
    assert (b.gold_margin_pct, b.silver_margin_pct) == (10.0, 12.0)
    specs = {s.path: s for s in describe(p, [TRADE_SECTION, BULLION_SECTION])}
    for path in (
        "trade.bank.opening_balance",
        "bullion.bullion.gold_margin_pct",
        "bullion.bullion.silver_margin_pct",
    ):
        assert specs[path].kind == "number"
        assert specs[path].help


# -- the statement -----------------------------------------------------------------------


def test_another_markets_trades_are_plain_rows_and_the_balance_still_adds_up(
    settings: FullSettings,
) -> None:
    """One account per database: the NSE-only app lists the gold trade, marked as not its
    own (a plain ledger row, without its detail), and its figures are the full app's."""
    with TestClient(create_app(settings)) as full:
        accept_disclaimer(full)
        r = full.post("/api/paper-trades", json={"signal_id": gold_signal(full)})
        assert r.status_code == 201, r.text
        seen = full.get("/api/bank/statement").json()["rows"]
    assert [(row["kind"], row["own"]) for row in seen] == [("OPEN", True), ("MARGIN", True)]

    with TestClient(create_app(settings.model_copy(update={"app": "nse"}))) as nse:
        rows = nse.get("/api/bank/statement").json()["rows"]
    assert [(row["kind"], row["index"], row["own"]) for row in rows] == [
        ("OPEN", None, True),
        ("MARGIN", "GOLD", False),
    ]
    assert rows[-1]["available"] == seen[-1]["available"]
