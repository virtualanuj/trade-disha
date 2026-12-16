"""The bullion app's declaration matches its package's dependencies."""

from tradedisha.testsupport.apps import check_declaration


def test_declaration_matches_dependencies() -> None:
    check_declaration("bullion")
