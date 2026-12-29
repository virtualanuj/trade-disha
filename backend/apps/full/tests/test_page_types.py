"""The page's types (`types.ts`) are a hand-written mirror of the API's models: the same
fields, and null where the model allows it. Read from the source as Prettier lays it out: an
interface closes at column 0 and each of its fields starts a line indented by two."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import get_args

import pytest
from pydantic import BaseModel

from tradedisha.core.config import REPO_ROOT
from tradedisha.core.connections.connector import installed_connectors
from tradedisha.core.modules import select_app
from tradedisha.testsupport.apps import declaration

# a model the page has under another name
RENAMED = {
    "ConnectionOut": "ConnectionHealth",
    "EvidenceInfoOut": "EvidenceInfo",
    "FeedHealthOut": "FeedHealth",
    "LedgerEntryOut": "BankLedgerEntryOut",
    "ParameterFieldOut": "ParameterField",
    "SectionOut": "ParamSectionRef",
    "TradeOut": "SignalTradeOut",
}
# models with no type on the page: requests it builds in place, and what it does not read
NOT_ON_THE_PAGE = {
    "DisclaimerIn",
    "FactorIn",
    "HoldingIn",
    "LevelsRequest",
    "ManualOpenRequest",
    "OpenRequest",
    "ParametersIn",
    "ProductRequest",
    "PruneRequest",
    "ReloadError",
    "RevertIn",
    "RollbackIn",
    "ShareLevelsIn",
    "ShareOrderChange",
    "ShareOrderIn",
    "SignInIn",
    "ScoreRowOut",
    "TradeStatsOut",
    "TradeSummaryOut",
    "UpOut",
    "UpgradeIn",
    "WatchlistIn",
    "WatchlistMoveIn",
}
# what other modules add to a core type: HealthResponse carries each market's own health
ADDED_BY = {"HealthResponse": ("SharesHealth", "BullionHealth")}

INTERFACE = re.compile(r"^export interface (\w+)(?: extends ([\w, ]+))? \{\n(.*?)^\}", re.M | re.S)
FIELD = re.compile(r"^  (\w+)\??:(.*?)(?=^  \w|\Z)", re.M | re.S)
COMMENT = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)
INNER = re.compile(r"\([^()]*\)|\{[^{}]*\}|<[^<>]*>")  # a null in here is an element's


def page_types() -> dict[str, dict[str, bool]]:
    """Every interface in the page's `types.ts` files: its fields, and whether each may be
    null, those of the interfaces it extends included."""
    own: dict[str, dict[str, bool]] = {}
    bases: dict[str, list[str]] = {}
    for path in sorted((REPO_ROOT / "frontend" / "src").rglob("types.ts")):
        source = COMMENT.sub("", path.read_text(encoding="utf-8"))
        for name, extends, body in INTERFACE.findall(source):
            bases[name] = [b.strip() for b in extends.split(",") if b.strip()]
            own[name] = {field: _nullable(text) for field, text in FIELD.findall(body)}

    def whole(name: str) -> dict[str, bool]:
        out: dict[str, bool] = {}
        for base in bases.get(name, []):
            out |= whole(base)
        return out | own.get(name, {})

    return {name: whole(name) for name in own}


def _nullable(text: str) -> bool:
    while (shorter := INNER.sub("", text)) != text:
        text = shorter
    return re.search(r"\bnull\b", text) is not None


def api_models() -> dict[str, type[BaseModel]]:
    """Every model of the full app's API: those its packages' `api` modules define."""
    select_app(declaration("full").name)  # imports every module's routers
    installed_connectors()  # and every connector's

    def below(cls: type[BaseModel]) -> Iterator[type[BaseModel]]:
        for sub in cls.__subclasses__():
            yield sub
            yield from below(sub)

    return {
        m.__name__: m for m in below(BaseModel) if re.match(r"tradedisha\.\w+\.api\.", m.__module__)
    }


PAGE = page_types()
MODELS = api_models()


def test_every_model_has_its_type_on_the_page() -> None:
    missing = {name for name in MODELS if RENAMED.get(name, name) not in PAGE}
    assert missing == NOT_ON_THE_PAGE


@pytest.mark.parametrize("name", sorted(set(MODELS) - NOT_ON_THE_PAGE))
def test_the_page_type_has_the_models_fields(name: str) -> None:
    typed = dict(PAGE[RENAMED.get(name, name)])
    for extra in ADDED_BY.get(name, ()):
        typed |= PAGE[extra]
    fields = MODELS[name].model_fields
    assert set(typed) == set(fields)
    if name.endswith("In"):
        return  # a request: the page leaves a field out rather than send null
    assert {f: typed[f] for f in typed} == {
        f: type(None) in get_args(info.annotation) for f, info in fields.items()
    }
