"""The built web app's files, and how long a browser may keep them (spec §12.3)."""

from __future__ import annotations

from http import HTTPStatus

from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

HASHED = "assets/"
"""the build's folder of files named by their content's hash: a changed file has a new name"""

KEEP = "public, max-age=31536000, immutable"
ASK = "no-cache"


class PageFiles(StaticFiles):
    """The page's files with a `Cache-Control`: a hashed file is kept for good and never
    asked for again; any other (`index.html`, which names them) is checked at each load, so
    a new release shows at the next one."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        hashed = (
            path.replace("\\", "/").startswith(HASHED) and response.status_code == HTTPStatus.OK
        )
        response.headers["Cache-Control"] = KEEP if hashed else ASK
        return response
