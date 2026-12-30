"""Upstox's corporate actions (`/v2/fundamentals/{isin}/corporate-actions`) as core's company
events (spec §30.2).

As it answered on 24/12/2026: `expiry_date` is the ex-date; a bonus of 3:1 is three new shares
for each one held, but a split of 2:10 is the new face value over the old. A share whose ISIN
changed has its events under the new one alone. About a year is listed, and an event still to
come is not always there.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from fractions import Fraction
from typing import Any

import httpx

from tradedisha.core.engine.share_book import CompanyEvent
from tradedisha.upstox.rest import bearer, data_of

log = logging.getLogger(__name__)

URL = "https://api.upstox.com/v2/fundamentals/{isin}/corporate-actions"
NOT_SHARES = ("preference", "debenture")  # a bonus may be of these: no more shares


async def fetch_company_events(
    client: httpx.AsyncClient, token: str, isin: str
) -> list[CompanyEvent]:
    resp = await client.get(URL.format(isin=isin), headers=bearer(token))
    return parse_company_events(data_of(resp, f"company events of {isin}"))


def parse_company_events(data: Any) -> list[CompanyEvent]:  # noqa: ANN401 -- the broker's JSON
    """Raises ValueError for an answer of another shape, so it never reads as no events. An
    event that is not understood is an OTHER, which the trader sees to."""
    out: list[CompanyEvent] = []
    seen: set[CompanyEvent] = set()
    try:
        if not isinstance(data, list):
            raise TypeError(type(data).__name__)
        for row in data:
            ex_day = _day(row["expiry_date"])
            if ex_day is None:
                log.warning("a company event has no ex-date: %s", row["name"])
                continue
            event = _event(row, ex_day)
            if event not in seen:
                seen.add(event)
                out.append(_told_apart(event, out))
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"company events not understood: {exc!r}") from exc
    return out


def _day(text: str | None) -> date | None:
    try:
        return datetime.strptime(text or "", "%d %b %Y").date()  # noqa: DTZ007 (a day, no time)
    except ValueError:
        return None


def _told_apart(e: CompanyEvent, others: list[CompanyEvent]) -> CompanyEvent:
    """Two dividends of one type on one day are numbered, as the label tells events apart."""
    same = {x.label for x in others if (x.kind, x.ex_day) == (e.kind, e.ex_day)}
    label, n = e.label, 1
    while label in same:
        n += 1
        label = f"{e.label} {n}"
    return CompanyEvent(e.kind, e.ex_day, label, e.note, e.amount, e.gives, e.per)


def _event(row: dict[str, Any], ex_day: date) -> CompanyEvent:
    name = str(row["name"])
    said = {str(d["name"]): str(d["value"]) for d in row["event_details"] or ()}
    note = said.get("Details", name)
    if name == "Dividend" and (amount := row["amount"] or 0.0) > 0:
        label = said.get("Dividend type") or name
        return CompanyEvent("DIVIDEND", ex_day, label, note, amount=float(amount))
    if name == "Bonus" and not any(word in note.lower() for word in NOT_SHARES):
        new_for_held = _ratio(*_sides(row["ratio"]))
        if new_for_held is not None:
            by = new_for_held + 1
            return CompanyEvent("BONUS", ex_day, name, note, gives=by.numerator, per=by.denominator)
    if name == "Split":
        new, old = _sides(row["ratio"])
        by_face = _ratio(said.get("Old face value", old), said.get("New face value", new))
        if by_face is not None:
            return CompanyEvent(
                "SPLIT", ex_day, name, note, gives=by_face.numerator, per=by_face.denominator
            )
    return CompanyEvent("OTHER", ex_day, name, note)


def _sides(ratio: str | None) -> tuple[str, str]:
    a, _, b = (ratio or "").partition(":")
    return a, b


def _ratio(a: str, b: str) -> Fraction | None:
    """a / b, exact; None unless both are above zero."""
    try:
        above, below = Fraction(a.strip()), Fraction(b.strip())
    except (ValueError, ZeroDivisionError):
        return None
    return above / below if above > 0 and below > 0 else None
