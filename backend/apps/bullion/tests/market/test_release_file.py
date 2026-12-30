"""The hand-kept file of US data releases (spec §25): a line that cannot be read is left
out and said, and the others still pause bullion."""

from __future__ import annotations

from pathlib import Path

from tradedisha.testsupport.bullion import bullion_of
from tradedisha.testsupport.clock import ist_ms
from tradedisha.testsupport.mcx_files import TODAY
from tradedisha.testsupport.session import make_session


async def test_a_typo_in_the_release_file_keeps_the_other_pauses_and_is_reported(
    tmp_path: Path,
) -> None:
    releases = tmp_path / "us-events.txt"
    releases.write_text("2026-12-04 19:00 NFP\n2026-12-10 7pm CPI\n")
    s, _ = make_session(
        tmp_path, ist_ms(TODAY, 10, 0), app="bullion", synthetic_mcx=True, us_events_file=releases
    )
    await s.start()
    try:
        part = bullion_of(s)
        assert [e.label for e in part.us_events] == ["NFP"]
        health = part.health_part()["bullion"]
        assert isinstance(health, dict)
        [said] = health["release_errors"]
        assert "us-events.txt line 2" in said
    finally:
        await s.stop()
