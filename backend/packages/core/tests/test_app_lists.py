"""Apps in a list (`TRADEDISHA_APP=nse,bullion`, spec §2.2): joined into one app, the same one
whatever the order typed."""

from __future__ import annotations

import pytest

from tradedisha.core.apps import AppDeclaration, UnknownAppError, app_file_name, find_app

ONE = AppDeclaration("one", ("m1", "shared"), ("feed",), {"prices": "feed"}, ("extra",), position=1)
TWO = AppDeclaration(
    "two",
    ("m2", "shared"),
    ("feed", "metals"),
    {"prices": "feed", "spot": "metals"},
    ("extra",),
    position=2,
)
THREE = AppDeclaration("three", ("m3",), ("feed",), {"prices": "feed"}, position=3)
WHOLE = AppDeclaration("whole", ("m1", "m2", "m3", "shared"), ("feed", "metals"))
APPS = {a.name: a for a in (WHOLE, THREE, TWO, ONE)}


def test_one_name_is_that_app_itself() -> None:
    assert find_app("one", APPS) is ONE
    assert find_app("whole", APPS) is WHOLE


@pytest.mark.parametrize("typed", ["one,two", "two,one", " two , one ", "one,two,one", "two,one,"])
def test_a_list_is_one_app_whatever_the_order_typed(typed: str) -> None:
    app = find_app(typed, APPS)
    assert app.name == "one,two"
    # each app's own market first, then what they read, each once
    assert app.markets == ("m1", "m2", "shared")
    assert app.features == ("extra",)
    assert app.connectors == ("feed", "metals")
    assert app.bindings == {"prices": "feed", "spot": "metals"}


@pytest.mark.parametrize(
    ("typed", "markets"),
    [
        ("three,one", ("m1", "m3", "shared")),  # a market others read is never before one's own
        ("three,two,one", ("m1", "m2", "m3", "shared")),
    ],
)
def test_the_markets_others_read_come_last(typed: str, markets: tuple[str, ...]) -> None:
    assert find_app(typed, APPS).markets == markets


@pytest.mark.parametrize("typed", ["one,", "one,one", " one "])
def test_a_list_of_one_app_is_that_app(typed: str) -> None:
    assert find_app(typed, APPS) is ONE


def test_an_unknown_name_in_a_list_is_named() -> None:
    with pytest.raises(UnknownAppError, match=r"no app 'nope'; installed: one, three, two, whole"):
        find_app("one,nope", APPS)


@pytest.mark.parametrize("typed", ["", ",", " "])
def test_no_name_at_all_is_refused(typed: str) -> None:
    with pytest.raises(UnknownAppError, match="installed: one"):
        find_app(typed, APPS)


@pytest.mark.parametrize("typed", ["whole,one", "one,whole"])
def test_an_app_that_holds_them_all_is_refused_in_a_list(typed: str) -> None:
    with pytest.raises(UnknownAppError, match="'whole' has every app in it already"):
        find_app(typed, APPS)


def test_apps_that_bind_a_role_differently_are_refused() -> None:
    other = AppDeclaration("other", ("m4",), ("rival",), {"prices": "rival"}, position=4)
    with pytest.raises(UnknownAppError, match="prices: feed in one, rival in other"):
        find_app("one,other", {**APPS, "other": other})


def test_a_file_name_has_a_dash_for_the_comma() -> None:
    assert app_file_name("nse") == "nse"
    assert app_file_name("nse,bullion") == "nse-bullion"
