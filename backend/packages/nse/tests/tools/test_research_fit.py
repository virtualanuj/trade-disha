"""The research tool's `fit`: weights from the rebuilt days, at the app's own firing rate."""

from __future__ import annotations

import json
import random
from datetime import date
from pathlib import Path

import pytest

from tradedisha.core.store.db import connect
from tradedisha.nse.parameters import Bias, NseParams
from tradedisha.nse.research.pull import SPOT_KEY
from tradedisha.nse.research.stats import Minute, read_minutes
from tradedisha.nse.tools import research
from tradedisha.testsupport.clock import M, ist_ms

DAYS = [date(2026, 11, 16), date(2026, 11, 17), date(2026, 11, 18)]
LATER = date(2026, 11, 19)
MINUTES = 90
HORIZON = 5


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The research folder of a home of the test's own."""
    monkeypatch.setenv("TRADEDISHA_HOME", str(tmp_path))
    monkeypatch.delenv("TRADEDISHA_DATA_DIR", raising=False)
    monkeypatch.setattr(research, "_set_up_log", lambda: None)
    return tmp_path / "data" / "research"


def rebuilt(folder: Path, day: date) -> None:
    """A rebuilt day as `rebuild` leaves it: `ema_cross` says where the spot is five minutes
    on, `supertrend` says nothing, and the parameters are stored by section."""
    (folder / "rebuilt").mkdir(parents=True, exist_ok=True)
    conn = connect(folder / "rebuilt" / f"{day.isoformat()}.sqlite")
    chance = random.Random(day.isoformat())
    start = ist_ms(day, 10, 0)
    spot = [25_000.0]
    for _ in range(MINUTES + HORIZON):
        spot.append(spot[-1] + chance.uniform(-10, 10))
    for i, close in enumerate(spot):
        conn.execute(
            "INSERT INTO candles_1m (key, minute_ts, o, h, l, c, v) VALUES (?, ?, ?, ?, ?, ?, 0)",
            (SPOT_KEY, start + i * M, *[close] * 4),
        )
    for i in range(MINUTES):
        knows = (spot[i + HORIZON] - spot[i]) / 50 + chance.uniform(-0.2, 0.2)
        scores = {"ema_cross": knows, "supertrend": chance.uniform(-1, 1)}
        indicators = [{"name": k, "quality": "ok", "score": v} for k, v in scores.items()]
        conn.execute(
            "INSERT INTO bias_minutes (idx, minute_ts, bias, label, strength, breakdown_json)"
            " VALUES ('NIFTY', ?, ?, '', 0, ?)",
            (start + i * M, 0.8 * chance.uniform(-1, 1), json.dumps({"indicators": indicators})),
        )
    nse = NseParams(bias=Bias(entry_threshold=0.6, setup_threshold=0.3, neutral_band=0.1))
    sections = {
        "core": {},
        "nse": nse.model_dump(mode="json"),
        "bullion": {"bias": {"entry_threshold": 0.9, "neutral_band": 0.8}},  # not NIFTY's
    }
    conn.execute(
        "INSERT INTO config_versions (version, tag, created_ts, source, params_json)"
        " VALUES (3, 'tuned', 0, 'edit', ?)",
        (json.dumps(sections),),
    )
    conn.close()


def fit(until: date) -> None:
    research.main(["fit", "--train-until", until.isoformat(), "--horizon", str(HORIZON)])


def test_a_fit_writes_a_challenger_that_fires_as_often_as_the_app(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for day in (*DAYS, LATER):
        rebuilt(folder, day)

    fit(DAYS[-1])

    out = capsys.readouterr().out
    assert "trained on 3 days to 2026-11-18, 5-minute horizon" in out
    path = folder / "challenger.json"
    written = json.loads(path.read_text())
    assert written["weights"] == {"ema_cross": 1.0}
    assert written["train_until"] == "2026-11-18"
    challenger = research.load_challenger(path)  # as `rebuild --challenger` reads it
    minutes: list[Minute] = []
    for day in DAYS:
        with research.read_only(folder / "rebuilt" / f"{day}.sqlite") as conn:
            minutes += read_minutes(conn, "NIFTY")
    app_fires = sum(abs(m.bias) >= 0.6 for m in minutes)  # NIFTY's own, as it was replayed
    fires = sum(abs(m.factors["ema_cross"]) >= challenger.entry_threshold for m in minutes)
    assert f"# reached in {fires} of 270 minutes; the app's 0.6 in {app_fires} of 270\n" in out
    for app, mine in (
        (0.6, challenger.entry_threshold),
        (0.1, challenger.neutral_band),
    ):
        fired = sum(abs(m.bias) >= app for m in minutes)
        assert 0 < fired < len(minutes)
        assert sum(abs(m.factors["ema_cross"]) >= mine for m in minutes) == pytest.approx(
            fired, abs=1
        )


def test_a_fit_with_nothing_rebuilt_says_so(folder: Path) -> None:
    with pytest.raises(SystemExit, match="no rebuilt day to 2026-11-18: rebuild first"):
        fit(DAYS[-1])
    rebuilt(folder, LATER)
    with pytest.raises(SystemExit, match="no rebuilt day to 2026-11-18: rebuild first"):
        fit(DAYS[-1])
