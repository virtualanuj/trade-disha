"""An app's name and its name in files, for the scripts (`TRADEDISHA_APP`, spec §2.2).

    cd backend && uv run python -m tradedisha.core.tools.app_name bullion,nse
    nse,bullion nse-bullion

A list of apps is put in its one order. An unknown app, or a list that cannot run, is
refused with the reason.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence

from tradedisha.core.apps import UnknownAppError, app_file_name
from tradedisha.core.modules import select_app


def main(argv: Sequence[str]) -> int:
    try:
        app = select_app(argv[0] if argv else "full").name
    except UnknownAppError as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    sys.stdout.write(f"{app} {app_file_name(app)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
