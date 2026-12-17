"""Write an app's `.env.example` from the settings models of its packages.

    cd backend && uv run python -m tradedisha.core.tools.env_example [app] > ../.env.example

`make env-example` writes the repository's (the full app's); a test checks it is current.
"""

from __future__ import annotations

import sys

from tradedisha.core.appsettings import env_example


def main() -> None:
    sys.stdout.write(env_example(sys.argv[1] if len(sys.argv) > 1 else "full"))


if __name__ == "__main__":
    main()
