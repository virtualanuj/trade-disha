"""Every § citation names a section that exists.

Code comments, tests, the page's sources, the build scripts and the living docs cite spec.md
and signal.md by section number (`spec §8.5`, `signal.md §6.2`). A citation belongs to
signal.md when the text since the citation before it names signal.md, to spec.md when it
names spec; one separated from the citation before it only by a list separator (`, `,
` and `, ` to `, a line break) is in that one's document (`signal.md §7, §13`). Any other
bare citation is spec.md's in code and in spec.md itself, and its own document's elsewhere
(dd.md's `§1a`). plan.md and tdv2.md are history and cite the numbering of their day, so
they are not read.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
CODE = (".py", ".ts", ".tsx")
DOCS = (
    "docs/spec.md",
    "docs/signal.md",
    "docs/developer.md",
    "docs/dd.md",
    "docs/strike_ladder_analysis.md",
    "docs/bias_research.md",
    "docs/signal_accuracy.md",
    "docs/enhancements.md",
    "README.md",
    "CLAUDE.md",
)
CITE = re.compile(r"(§\s?|\{SPEC\}|\{SIG\})(\d+[a-z]?(?:\.\d+)*)")
SEP = re.compile(r"^[\s,\u2013-]*(?:and|to|or)?[\s,\u2013-]*$")
MARKS = {"{SIG}": "signal.md", "{SPEC}": "spec.md"}  # the parameter guides' f-strings
HEADING = re.compile(r"^#{2,4} (\d+[a-z]?(?:\.\d+)*)\.? ", re.MULTILINE)


@cache
def sections(doc: str) -> frozenset[str]:
    return frozenset(HEADING.findall((REPO / "docs" / doc).read_text(encoding="utf-8")))


def citations(text: str, default: str) -> list[tuple[int, str, str]]:
    """(line, document, section) of each citation in `text`; bare ones are `default`'s."""
    out: list[tuple[int, str, str]] = []
    prev: str | None = None
    carry = ""  # the previous line after its last citation, read with the next line's start
    for n, line in enumerate(text.splitlines(), 1):
        pos = 0
        for m in CITE.finditer(line):
            gap = carry + line[pos : m.start()]
            if m.group(1) in MARKS:
                doc = MARKS[m.group(1)]
            elif "signal.md" in gap:
                doc = "signal.md"
            elif re.search("spec", gap, re.IGNORECASE):
                doc = "spec.md"
            elif prev and SEP.match(gap):
                doc = prev
            else:
                doc = default
            out.append((n, doc, m.group(2)))
            prev, pos, carry = doc, m.end(), ""
        carry = line[pos:] + "\n"
    return out


def _files() -> list[tuple[Path, str]]:
    out: list[tuple[Path, str]] = []
    for base in (
        REPO / "backend" / "packages",
        REPO / "backend" / "apps",
        REPO / "frontend" / "src",
    ):
        for p in sorted(base.rglob("*")):
            parts = p.relative_to(REPO).parts
            if (
                p.suffix in CODE
                and p != Path(__file__).resolve()
                and not any(x.startswith(".venv") or x in ("proto", "node_modules") for x in parts)
            ):
                out.append((p, "spec.md"))
    # the build and gate scripts and the page's build config cite spec.md too
    for p in [*sorted((REPO / "scripts").glob("*.sh")), REPO / "Makefile"]:
        out.append((p, "spec.md"))
    for p in sorted((REPO / "frontend").glob("*.[jt]s")):
        out.append((p, "spec.md"))
    for name in DOCS:
        own = Path(name).name
        out.append((REPO / name, "spec.md" if own == "spec.md" else own))
    return out


def _text(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    if path.name == "enhancements.md":
        return text[text.index("## Open") :]  # the Open and Deferred items; the rest is history
    return text


def unknown(text: str, default: str, known: dict[str, frozenset[str]]) -> list[str]:
    bad = []
    for n, doc, number in citations(text, default):
        if number not in known.get(
            doc, sections(doc) if (REPO / "docs" / doc).exists() else frozenset()
        ):
            bad.append(f"{n}: {doc} §{number}")
    return bad


def test_every_citation_names_a_section_that_exists() -> None:
    known = {doc: sections(doc) for doc in ("spec.md", "signal.md", "dd.md", "developer.md")}
    bad = []
    for path, default in _files():
        rel = path.relative_to(REPO).as_posix()
        bad += [f"{rel}:{b}" for b in unknown(_text(path), default, known)]
    assert bad == []


def test_a_made_up_section_is_caught() -> None:
    known = {"spec.md": frozenset({"8.5"}), "signal.md": frozenset({"6.2"})}
    assert unknown("see spec §8.5 and §99.9", "spec.md", known) == ["1: spec.md §99.9"]
    assert unknown("signal.md §6.2, §99.9", "spec.md", known) == ["1: signal.md §99.9"]


def test_a_list_keeps_its_document_across_a_line_break() -> None:
    text = "Spec §9, §9a; signal.md §7,\n§13. Then §8."
    assert citations(text, "spec.md") == [
        (1, "spec.md", "9"),
        (1, "spec.md", "9a"),
        (1, "signal.md", "7"),
        (2, "signal.md", "13"),
        (2, "spec.md", "8"),
    ]


def test_a_bare_citation_outside_code_is_its_own_documents() -> None:
    assert citations("MCX keeps its own calendar (§1a).", "dd.md") == [(1, "dd.md", "1a")]
