"""The paper trades' section of the parameters (spec §3.2): the hints and the bank."""

from __future__ import annotations

from tradedisha.testsupport.params import saved_without
from tradedisha.trade.parameters import TradeParams


def test_a_stored_version_without_a_bank_still_loads() -> None:
    p = TradeParams.model_validate(saved_without(TradeParams(), "bank"))
    assert p == TradeParams()
    assert p.bank.opening_balance == 2_500_000


def test_a_stored_version_without_the_charges_still_loads() -> None:
    p = TradeParams.model_validate(saved_without(TradeParams(), "charges"))
    assert p.charges.brokerage_per_order == 20.0


def test_a_stored_version_without_the_share_charges_still_loads() -> None:
    p = TradeParams.model_validate(saved_without(TradeParams(), "share_charges"))
    assert p.share_charges.delivery_brokerage == 20.0
