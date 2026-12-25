"""Upstox's corporate actions as core's company events (spec §8.13). The rows are as Upstox
answered on 24/12/2026: Bosch's bonus and split of one day, and two dividends."""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx
import pytest

from tradedisha.core.connections.sources import LoginNeededError
from tradedisha.core.engine.share_book import CompanyEvent
from tradedisha.testsupport.upstox import upstox_rest
from tradedisha.upstox.market.company import parse_company_events

BOSCH = "NSE_EQ|INE323A01034"


def _row(
    name: str, ex_date: str, ratio: str | None = None, amount: float = 0.0, **details: str
) -> dict[str, Any]:
    said = {"Announcement date": "06 Nov 2026", "Record date": ex_date}
    said |= {k.replace("_", " "): v for k, v in details.items()}
    return {
        "name": name,
        "expiry_date": ex_date,
        "amount": amount,
        "ratio": ratio,
        "event_details": [{"name": k, "value": v} for k, v in said.items()],
    }


BONUS = _row(
    "Bonus",
    "23 Dec 2026",
    "3:1",
    Ratio="3:1",
    Details="Bonus issue of equity shares in the ratio of 3:1 of Rs. 2/-.",
)
SPLIT = _row(
    "Split",
    "23 Dec 2026",
    "2:10",
    Ratio="2:10",
    Old_face_value="10.0",
    New_face_value="2.0",
    Details="Stock split from Rs. 10/- to Rs. 2/-.",
)
DIVIDEND = _row(
    "Dividend",
    "04 Aug 2026",
    amount=270.0,
    Dividend_type="Final",
    Details="Rs.270.0000 per share(2700%)Final Dividend",
)
EX = date(2026, 12, 23)


def _without(row: dict[str, Any], *names: str) -> dict[str, Any]:
    return {**row, "event_details": [d for d in row["event_details"] if d["name"] not in names]}


async def test_a_share_is_asked_for_by_its_isin() -> None:
    seen: list[httpx.Request] = []

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json={"status": "success", "data": [BONUS, SPLIT, DIVIDEND]})

    got = await upstox_rest(handle).company_events(BOSCH)

    assert got == [
        CompanyEvent("BONUS", EX, "Bonus", BONUS["event_details"][-1]["value"], gives=4, per=1),
        CompanyEvent("SPLIT", EX, "Split", SPLIT["event_details"][-1]["value"], gives=5, per=1),
        CompanyEvent(
            "DIVIDEND",
            date(2026, 8, 4),
            "Final",
            "Rs.270.0000 per share(2700%)Final Dividend",
            amount=270.0,
        ),
    ]
    assert [r.url.path for r in seen] == ["/v2/fundamentals/INE323A01034/corporate-actions"]
    assert seen[0].headers["Authorization"] == "Bearer tok"


async def test_a_refused_token_is_a_login_needed() -> None:
    with pytest.raises(LoginNeededError):
        await upstox_rest(lambda _: httpx.Response(401)).company_events(BOSCH)


def test_a_share_with_no_events() -> None:
    assert parse_company_events([]) == []


@pytest.mark.parametrize("data", [None, {}, "no", [1], [{"name": "Bonus"}]])
def test_an_answer_of_another_shape_is_refused(data: Any) -> None:  # noqa: ANN401
    """So it reads as a failure to ask, never as a share without events."""
    with pytest.raises(ValueError, match="not understood"):
        parse_company_events(data)


@pytest.mark.parametrize(
    ("ratio", "gives", "per"), [("1:1", 2, 1), ("1:2", 3, 2), ("2:4", 3, 2), ("1:10", 11, 10)]
)
def test_a_bonus_is_so_many_new_for_so_many_held(ratio: str, gives: int, per: int) -> None:
    [e] = parse_company_events([{**BONUS, "ratio": ratio}])
    assert (e.kind, e.gives, e.per) == ("BONUS", gives, per)


@pytest.mark.parametrize(
    ("old", "new", "gives", "per"),
    [("10.0", "1.0", 10, 1), ("5.0", "2.0", 5, 2), ("1.0", "10.0", 1, 10), ("2.5", "0.5", 5, 1)],
)
def test_a_split_is_the_old_face_value_over_the_new(
    old: str, new: str, gives: int, per: int
) -> None:
    """A consolidation gives fewer: the book leaves it to the trader."""
    [e] = parse_company_events(
        [_row("Split", "23 Dec 2026", "2:10", Old_face_value=old, New_face_value=new)]
    )
    assert (e.kind, e.gives, e.per) == ("SPLIT", gives, per)


def test_a_split_without_face_values_is_read_from_its_ratio() -> None:
    [e] = parse_company_events([_without(SPLIT, "Old face value", "New face value")])
    assert (e.kind, e.gives, e.per) == ("SPLIT", 5, 1)


@pytest.mark.parametrize(
    "row",
    [
        _row("Rights", "23 Dec 2026", "1:4", Details="Rights issue"),
        {**BONUS, "ratio": None},
        {**BONUS, "ratio": "three for one"},
        {**BONUS, "ratio": "0:1"},
        {**BONUS, "ratio": "1:0"},
        _row("Bonus", "23 Dec 2026", "1:1", Details="Bonus issue of preference shares"),
        _row("Bonus", "23 Dec 2026", "1:1", Details="Bonus Debentures in the ratio of 1:1"),
        _without({**SPLIT, "ratio": None}, "New face value"),
        _row("Split", "23 Dec 2026", None, Old_face_value="10.0", New_face_value="0"),
        {**DIVIDEND, "amount": 0.0},
        {**DIVIDEND, "amount": None},
    ],
)
def test_what_is_not_understood_is_left_to_the_trader(row: dict[str, Any]) -> None:
    [e] = parse_company_events([row])
    assert (e.kind, e.label, e.gives, e.per, e.amount) == ("OTHER", row["name"], 1, 1, 0.0)


def test_an_event_without_a_date_is_left_out(caplog: pytest.LogCaptureFixture) -> None:
    got = parse_company_events([{**BONUS, "expiry_date": None}, SPLIT])
    assert [e.kind for e in got] == ["SPLIT"]
    assert "no ex-date" in caplog.text


def test_two_dividends_of_one_day_stay_two() -> None:
    special = _row("Dividend", "04 Aug 2026", amount=5.0, Dividend_type="Special")
    again = {**DIVIDEND, "amount": 12.0}
    got = parse_company_events([DIVIDEND, special, again, DIVIDEND, again])
    assert [(e.label, e.amount) for e in got] == [
        ("Final", 270.0),
        ("Special", 5.0),
        ("Final 2", 12.0),
    ]
