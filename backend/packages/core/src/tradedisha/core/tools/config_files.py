"""The default files an app reads from its home's `config/` (E77.10): its parameter
sections' seeds and the files its settings name, as paths relative to the home.

    cd backend && uv run python -m tradedisha.core.tools.config_files bullion

`scripts/build.sh` copies them into the bundle's `config/`, and `run.sh` copies each into
a home that lacks it. Macro reads `config/nse/nse-holidays.txt` (the NSE currency futures'
calendar), so the bullion app carries that one NSE file.
"""

from __future__ import annotations

import sys
from pathlib import Path

from tradedisha.core.appsettings import settings_models
from tradedisha.core.modules import app_modules, param_sections, seed_file, select_app


def config_files(app: str) -> list[str]:
    """Each file under `config/` the app reads, sorted."""
    sections = param_sections(app_modules(select_app(app)))
    out = {seed_file(Path(), s.name).as_posix() for s in sections}
    for model in settings_models(app):
        for field in model.model_fields.values():
            default = field.default
            if isinstance(default, Path) and default.parts[:1] == ("config",):
                out.add(default.as_posix())
    return sorted(out)


def main() -> None:
    sys.stdout.write("".join(f"{f}\n" for f in config_files(sys.argv[1])))


if __name__ == "__main__":
    main()
