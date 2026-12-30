"""When the earlier days are moved: the settings' time, or the configuration's when it has
one (spec §8.4)."""

from __future__ import annotations

from datetime import time

import pytest

from tradedisha.core.config import CoreSettings
from tradedisha.core.main import move_time
from tradedisha.core.parameters.model import CORE_SECTION, CoreParams, ParameterSet, Storage
from tradedisha.core.parameters.schema import describe


def params(saved: time | None) -> ParameterSet:
    return ParameterSet({"core": CoreParams(storage=Storage(move_time=saved))})


def test_the_settings_time_is_eight_in_the_morning_unless_set() -> None:
    assert CoreSettings(_env_file=None).move_market_data_time == time(8, 0)


def test_the_configuration_has_no_time_until_one_is_saved() -> None:
    assert CoreParams().storage.move_time is None
    assert CoreParams.model_validate({"news": {"poll_seconds": 900}}).storage.move_time is None


def test_the_settings_time_applies_while_the_configuration_has_none() -> None:
    cfg = CoreSettings(_env_file=None, move_market_data_time=time(7, 30))
    assert move_time(cfg, params(None)) == time(7, 30)


def test_the_configurations_time_wins_over_the_settings() -> None:
    cfg = CoreSettings(_env_file=None, move_market_data_time=time(7, 30))
    assert move_time(cfg, params(time(0, 15))) == time(0, 15)


@pytest.mark.parametrize(
    ("typed", "held"),
    [("06:45", time(6, 45)), ("06:45:00", time(6, 45)), ("", None), ("  ", None), (None, None)],
)
def test_a_time_is_stored_as_typed_and_an_empty_box_as_none(
    typed: str | None, held: time | None
) -> None:
    stored = CoreParams.model_validate({"storage": {"move_time": typed}})
    assert stored.storage.move_time == held
    again = CoreParams.model_validate(stored.model_dump(mode="json"))
    assert again.storage.move_time == held


def test_a_time_not_set_is_not_stored() -> None:
    assert "storage" not in CoreParams().model_dump(mode="json")
    set_ = CoreParams(storage=Storage(move_time=time(6, 45))).model_dump(mode="json")
    assert set_["storage"] == {"move_time": "06:45:00"}


def test_a_time_that_is_none_is_refused() -> None:
    with pytest.raises(ValueError, match="move_time"):
        CoreParams.model_validate({"storage": {"move_time": "soon"}})


def test_the_editor_is_told_it_may_be_empty_and_what_applies_then() -> None:
    empty = {"core.storage.move_time": "08:00"}
    specs = describe(params(None), [CORE_SECTION], when_empty=empty)
    (spec,) = [s for s in specs if s.path == "core.storage.move_time"]
    assert (spec.kind, spec.optional, spec.when_empty) == ("time", True, "08:00")
    assert ".env" in spec.help
    (other,) = [s for s in specs if s.path == "core.news.poll_seconds"]
    assert (other.optional, other.when_empty) == (False, None)
