"""A request that cannot be read: the 422 that says what is wrong with it (spec §10.1)."""

from __future__ import annotations

import math

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


def sayable(value: object) -> object:
    """`value` as JSON can carry it: an infinite number, or one that is no number, as text
    (`inf`, `-inf`, `nan`), at any depth."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {k: sayable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [sayable(v) for v in value]
    return value


async def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
    """FastAPI's own answer, each error with its place and what was sent, made sayable: the
    refusal of an infinite price quotes it, and would otherwise fail as a server error."""
    return JSONResponse(
        status_code=422, content={"detail": sayable(jsonable_encoder(exc.errors()))}
    )
