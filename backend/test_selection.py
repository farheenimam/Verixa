"""T-040 Test selection from the Analysis Agent's risk output: which parts of the Test Library Run Now runs.

Rules first, no model (the select chain in backend/llm/config.yaml is kept for a later ranking step; PROMPTS.md
test/select-tests). Granularity is what the runners take: a Playwright spec file, and the Postman collection as a whole.

    High risk, no saved analysis, or an analysis that is not scored   -> the whole library (mode "all")
    Medium or Low                                                      -> the spec files whose name or test titles
                                                                          share a word with the change (mode "matched")
    Medium or Low with nothing matched                                 -> the whole library (mode "fallback"): a weak
                                                                          match never silently skips tests

The change's words come from the modules it touched (folder names), the test areas the agent suggested and the pull
request's title. Common words ("test", "page", "update"...) and words under 4 letters never match, so a vague title
cannot select everything. Every spec gets a reason, chosen or not, and the reasons are shown in Run Now's steps.
"""
import json
import re
from enum import Enum

from pydantic import BaseModel

from .validators import analyse_collection, validate_spec

STOP = {
    "test", "tests", "testing", "spec", "specs", "page", "pages", "file", "files", "code", "change", "changes", "changed",
    "update", "updates", "updated", "make", "makes", "with", "from", "into", "that", "this", "them", "they", "when",
    "then", "than", "have", "has", "should", "would", "could", "does", "done", "more", "less", "some", "only", "also",
    "after", "before", "check", "checks", "verify", "ensure", "works", "work", "flow", "flows", "user", "users", "case",
    "cases", "edge", "data", "value", "values", "src", "lib", "app", "apps", "main", "index", "utils", "util", "helpers",
    "helper", "common", "shared", "core", "components", "component", "frontend", "backend", "server", "client", "fix",
    "fixes", "small", "large", "new", "old", "add", "adds", "added", "remove", "removed", "refactor", "rename", "minor",
    "bump", "chore", "docs", "readme", "typo", "style", "styles", "every", "each", "both", "none", "still", "again",
    "properly", "correctly", "behaviour", "behavior", "logic", "feature", "features", "module", "modules", "function",
}
WORD = re.compile(r"[a-z][a-z0-9]+")


class Mode(str, Enum):
    all = "all"
    matched = "matched"
    fallback = "fallback"


class RiskInput(BaseModel):
    """What selection reads from a saved risk assessment (risk_assessments)."""
    risk_label: str | None = None
    state: str = "scored"
    title: str | None = None
    modules_touched: list[str] = []
    test_areas: list[str] = []


class Choice(BaseModel):
    name: str
    kind: str  # "spec" or "collection"
    run: bool
    reason: str
    matched: list[str] = []  # the words it shared with the change


class Selection(BaseModel):
    mode: Mode
    reason: str
    words: list[str]
    choices: list[Choice]

    def specs(self, library: dict[str, str]) -> dict[str, str]:
        keep = {c.name for c in self.choices if c.kind == "spec" and c.run}
        return {name: text for name, text in library.items() if name in keep}

    def runs_collection(self) -> bool:
        return any(c.kind == "collection" and c.run for c in self.choices)

    def summary(self) -> str:
        chosen = [c.name for c in self.choices if c.run]
        skipped = [c.name for c in self.choices if not c.run]
        text = f"Test selection ({self.mode.value}): {self.reason}. Running {len(chosen)} of {len(self.choices)}"
        if chosen and self.mode == Mode.matched:
            text += ": " + ", ".join(chosen)
        if skipped:
            text += f"; not run: {', '.join(skipped)}"
        return text


def stem(word: str) -> str:
    """A plain singular, so "payments" meets "payment" and "categories" meets "category"."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("es") and word[-3] in "sxz":
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def words_of(text: str) -> set[str]:
    out = set()
    for w in WORD.findall(re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower().replace("_", " ").replace("-", " ")):
        w = stem(w)
        if len(w) >= 4 and w not in STOP and stem(w) not in STOP:
            out.add(w)
    return out


def change_words(risk: RiskInput) -> set[str]:
    words: set[str] = set()
    for module in risk.modules_touched:
        words |= words_of(module.replace("/", " ").replace(".", " "))
    for area in risk.test_areas:
        words |= words_of(area)
    words |= words_of(risk.title or "")
    return words


def spec_words(name: str, text: str) -> set[str]:
    titles = " ".join(str(t.get("title", "")) for t in validate_spec(name, text).get("tests", []))
    return words_of(name.rsplit(".spec.", 1)[0] + " " + titles)


def collection_words(text: str) -> set[str]:
    info = analyse_collection(text)
    parts = [f"{r.get('folder') or ''} {r.get('name', '')} {r.get('url', '')}" for r in info.get("requests", [])]
    return words_of(" ".join(parts).replace("{{baseUrl}}", " "))


def select(risk: RiskInput | None, specs: dict[str, str], collection: tuple[str, str] | None) -> Selection:
    """Which spec files and whether the collection run for this pull request, each with its reason."""
    items = [(name, "spec", text) for name, text in sorted(specs.items())]
    if collection:
        items.append((collection[0], "collection", collection[1]))

    def everything(mode: Mode, reason: str, words: set[str]) -> Selection:
        return Selection(mode=mode, reason=reason, words=sorted(words),
                         choices=[Choice(name=n, kind=k, run=True, reason=reason) for n, k, _ in items])

    if risk is None or risk.state != "scored" or not risk.risk_label:
        return everything(Mode.all, "no scored risk assessment for this commit, so the whole library runs", set())
    words = change_words(risk)
    if risk.risk_label == "High":
        return everything(Mode.all, "High risk, so the whole library runs", words)

    choices = []
    for name, kind, text in items:
        theirs = spec_words(name, text) if kind == "spec" else collection_words(text)
        shared = sorted(words & theirs)
        choices.append(Choice(name=name, kind=kind, run=bool(shared), matched=shared,
                              reason=f"shares {', '.join(shared)} with the change" if shared
                              else "nothing in it matches the changed modules, test areas or title"))
    if not any(c.run for c in choices):
        return everything(Mode.fallback, f"{risk.risk_label} risk but no test matched the change, so the whole library runs",
                          words)
    return Selection(mode=Mode.matched, reason=f"{risk.risk_label} risk: only the tests that match the change",
                     words=sorted(words), choices=choices)


def risk_of(row) -> RiskInput | None:
    """RiskInput from a risk_assessments row (lists are stored as JSON text)."""
    if row is None:
        return None

    def listed(value: str | None) -> list[str]:
        try:
            data = json.loads(value or "[]")
        except ValueError:
            return []
        return [str(x) for x in data] if isinstance(data, list) else []
    return RiskInput(risk_label=row.risk_label, state=row.state, title=row.title,
                     modules_touched=listed(row.modules_touched), test_areas=listed(row.test_areas))
