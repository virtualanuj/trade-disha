"""How the paper bank words an amount in a refusal."""

from __future__ import annotations

import pytest

from tradedisha.trade.bank import rupees


@pytest.mark.parametrize(
    ("amount", "text"),
    [
        (0.0, "₹0"),
        (999.4, "₹999"),
        (91_186.0, "₹91,186"),
        (1_127_406.0, "₹11,27,406"),
        (123_456_789.0, "₹12,34,56,789"),
        (-10_155.2, "−₹10,155"),  # noqa: RUF001 -- the page's minus sign
        (-0.3, "₹0"),
    ],
)
def test_an_amount_reads_as_on_the_page(amount: float, text: str) -> None:
    assert rupees(amount) == text
