"""T-047 Coverage gap detection: which parts of a pull request's change no test in the Test Library covers.

Rules only, no model, and the same word matching as test selection (backend/test_selection.py), so "a gap" means
exactly "an area of the change that selection would find no test for". An area is one module the change touched or one
test area the Analysis Agent suggested (risk_assessments.modules_touched, test_areas). For each area:

    covered     a spec file or the Postman collection shares at least one word with it (the files are named)
    gap         nothing in the library shares a word with it: T-048 drafts a test for it
    too vague   the area has no word selection can match on ("src/", "misc"), so no test could be chosen for it either;
                listed so a person sees it, never drafted (a drafted test for "src" would test nothing)

A gap is "api" when its words or path point at an endpoint (api, route, endpoint, handler, controller...), else "ui";
the draft (T-048) is a Postman request or a Playwright spec accordingly. Priority follows the risk label. Nothing here
touches the database, a model or the network.
"""
import re
from enum import Enum

from pydantic import BaseModel

from .test_selection import RiskInput, collection_words, spec_words, words_of

MAX_GAPS = 8  # a draft per gap is reviewed by a person (gate 2): more than this is noise, the rest are listed as more
API_HINTS = {"api", "apis", "route", "routes", "router", "endpoint", "endpoints", "handler", "handlers", "controller",
             "controllers", "rest", "graphql", "webhook", "webhooks", "server", "backend", "view", "views", "service",
             "services", "middleware", "serializer", "serializers", "schema", "schemas"}
PATH_PART = re.compile(r"[A-Za-z0-9_]+")


class Kind(str, Enum):
    ui = "ui"
    api = "api"


class Priority(str, Enum):
    high = "high"
    medium = "medium"
    low = "low"


class Gap(BaseModel):
    area: str              # the module or test area as the analysis wrote it
    source: str            # "module" or "test_area"
    kind: Kind
    priority: Priority
    words: list[str]       # what a test would have to mention to cover it
    reason: str


class Covered(BaseModel):
    area: str
    source: str
    by: list[str]          # the spec files (and the collection) that share a word with it
    words: list[str]


class GapReport(BaseModel):
    state: str             # "checked", or "no_analysis" when there is no scored analysis to read
    reason: str
    gaps: list[Gap]
    covered: list[Covered]
    vague: list[str]       # areas with no matchable word
    more: int = 0          # gaps past MAX_GAPS, not listed

    def summary(self) -> str:
        if self.state != "checked":
            return f"Coverage gaps not checked: {self.reason}"
        if not self.gaps:
            return f"Coverage: every area of the change has a test ({len(self.covered)} covered)"
        names = ", ".join(g.area for g in self.gaps)
        more = f" and {self.more} more" if self.more else ""
        return f"Coverage gaps: {len(self.gaps) + self.more} area(s) with no test: {names}{more}"


def _kind(area: str, words: set[str]) -> Kind:
    parts = {p.lower() for p in PATH_PART.findall(area)}
    return Kind.api if (parts | words) & API_HINTS else Kind.ui


def _priority(label: str | None) -> Priority:
    return {"High": Priority.high, "Medium": Priority.medium}.get(label or "", Priority.low)


def areas_of(risk: RiskInput) -> list[tuple[str, str, set[str]]]:
    """(area, source, words) for every module and test area, in the analysis' order, without repeats."""
    seen: set[str] = set()
    out = []
    for source, values in (("module", risk.modules_touched), ("test_area", risk.test_areas)):
        for value in values:
            area = " ".join(str(value).split())[:200]
            if not area or area.lower() in seen:
                continue
            seen.add(area.lower())
            text = area.replace("/", " ").replace(".", " ") if source == "module" else area
            out.append((area, source, words_of(text)))
    return out


def detect(risk: RiskInput | None, specs: dict[str, str], collection: tuple[str, str] | None) -> GapReport:
    """The coverage gaps of one analysed change against the project's Test Library."""
    if risk is None or risk.state != "scored" or not risk.risk_label:
        return GapReport(state="no_analysis", reason="no scored analysis for this pull request", gaps=[], covered=[],
                         vague=[])
    library = [(name, spec_words(name, text)) for name, text in sorted(specs.items())]
    if collection:
        library.append((collection[0], collection_words(collection[1])))

    gaps: list[Gap] = []
    covered: list[Covered] = []
    vague: list[str] = []
    for area, source, words in areas_of(risk):
        if not words:
            vague.append(area)
            continue
        by = [name for name, theirs in library if words & theirs]
        if by:
            covered.append(Covered(area=area, source=source, by=by, words=sorted(words)))
            continue
        if any(set(g.words) == words for g in gaps):  # "src/wishlist" and "wishlist": one untested area, one draft
            continue
        kind = _kind(area, words)
        gaps.append(Gap(area=area, source=source, kind=kind, priority=_priority(risk.risk_label), words=sorted(words),
                        reason=f"no {'request in the collection' if kind == Kind.api else 'spec'} or test title mentions "
                               f"{', '.join(sorted(words)[:4])}" if library else "the Test Library is empty"))
    # a suggested test area is more specific than a folder name, so it goes first when there are too many
    gaps.sort(key=lambda g: g.source != "test_area")
    more = max(0, len(gaps) - MAX_GAPS)
    reason = f"{risk.risk_label} risk change checked against {len(specs)} spec file(s)" + (
        " and a Postman collection" if collection else "")
    return GapReport(state="checked", reason=reason, gaps=gaps[:MAX_GAPS], covered=covered, vague=vague, more=more)
