"""T-040 test selection from the risk output: which Playwright spec files of the Test Library a Run Now press runs.

Accuracy first, speed second. A missed bug costs more than a minute of tests, so selection only ever narrows a run when
the change is lower risk and the evidence for what it touches is clear:
  - High risk, or no label (failed, not analysed): the full regression suite.
  - Medium or Low: the spec files whose file name or test titles share an area with the change (its modules, title
    and suggested test areas). Words are grouped by area, so "log in", "logout" and "password" all mean auth.
  - Nothing matches: the full suite. An unrecognised change is never taken as touching nothing.
The Postman collection is not selected here: it always runs (a few seconds, and it covers the whole API).
"""
import re

from agents.risk_rules import tokens

from .validators import validate_spec

# Areas of an application. A word in one group matches every other word in it.
AREAS = {
    "auth": {"auth", "authentication", "authorization", "login", "logout", "signin", "signout", "signup", "session",
             "password", "credential", "token", "account", "register", "registration"},
    "cart": {"cart", "basket", "quantity", "qty", "total", "item"},
    "checkout": {"checkout", "order", "payment", "pay", "coupon", "discount", "tax", "invoice", "billing", "refund",
                 "charge"},
    "product": {"product", "catalog", "catalogue", "listing", "inventory", "stock", "search", "category", "price"},
    "plans": {"pricing", "plan", "subscription", "tier"},
    "navigation": {"menu", "nav", "navigation", "home", "link", "header", "footer", "section"},
    "profile": {"profile", "user", "settings", "avatar"},
}
WORD_AREA = {w: area for area, words in AREAS.items() for w in words}
# Words that say nothing about which part of the app a change or a test is about
STOP = {"add", "added", "fix", "fixed", "update", "updated", "remove", "removed", "refactor", "change", "changed", "new",
        "test", "tests", "spec", "page", "the", "and", "for", "with", "when", "that", "this", "from", "into", "every",
        "each", "still", "shows", "show", "lead", "lands", "reaches", "stays", "asks", "places", "counts", "works",
        "should", "does", "not", "can", "root", "src", "app", "lib", "shop", "main", "file", "code", "readme", "doc",
        "spelling", "typo", "comment", "visitor", "wrong", "error", "right", "one", "two", "it", "its", "of", "to", "in", "on", "a", "an"}
_PHRASES = [(re.compile(r"\blog(?:ging|ged|s)?\s+(in|out)\b", re.I), r"log\1"),
            (re.compile(r"\bsign(?:ing|ed|s)?\s+(in|out|up)\b", re.I), r"sign\1")]


def areas(text: str) -> set[str]:
    """The areas and other telling words a text mentions."""
    for pattern, repl in _PHRASES:
        text = pattern.sub(repl, text)
    return {WORD_AREA.get(t, t) for t in tokens(text) if len(t) > 2 and t not in STOP}


def select(specs: dict[str, str], risk_label: str | None, signals: list[str]) -> tuple[dict[str, str], str]:
    """(the spec files to run, why) for a pull request with this risk label and these signals (its modules, title and
    suggested test areas)."""
    total = len(specs)
    if risk_label not in ("Low", "Medium"):
        return specs, f"{risk_label or 'Unscored'} risk: the full regression suite ({total} spec file{'' if total == 1 else 's'})"
    change = areas(" ".join(signals))
    chosen: dict[str, str] = {}
    hits: dict[str, set[str]] = {}
    for name, text in specs.items():
        titles = " ".join(str(t["title"]) for t in validate_spec(name, text).get("tests", []))
        common = change & areas(name.rsplit(".spec.", 1)[0] + " " + titles)
        if common:
            chosen[name], hits[name] = text, common
    if not chosen:
        return specs, (f"{risk_label} risk, but no spec file matches what the change touches, so the full suite runs "
                       f"({total} spec file{'' if total == 1 else 's'})")
    if len(chosen) == total:
        return specs, f"{risk_label} risk: every spec file matches the change, so all {total} run"
    why = "; ".join(f"{name} ({', '.join(sorted(hits[name])[:4])})" for name in chosen)
    return chosen, f"{risk_label} risk: {len(chosen)} of {total} spec files match the change: {why}"
