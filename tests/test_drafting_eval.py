"""T-051: the Test Agent drafting eval set. Labelled cases for coverage gap detection (T-047) and the drafts made for
the gaps (T-048), scored by the real code on the real Test Libraries (Fernway, staging/startup/tests, and the Demo Shop,
staging/tests), with a recorded accuracy.

A case is right only when ALL of these hold:
  - the gaps found are exactly the areas a QA engineer would call untested (no missing, no extra),
  - each gap has the right kind (ui spec / api request),
  - each draft compiles (tsc --strict) or parses (collection + node --check), and
  - each draft starts where a tester would start: the page (ui) or the endpoint (api) named below.

The expected answers were written down BEFORE running the code and were not changed afterwards. They are a draft for
the team to review. The first run (2026-12-12) scored 23/25 and found one real defect, fixed in backend/coverage_gaps.py:
an area named twice ("src/wishlist" and the suggested area "wishlist") gave two gaps and two drafts of the same test. KNOWN_MISSES are real gaps, kept visible. The model path of drafting needs provider keys
and is not scored here; the template path is what every gap gets when no model answers.

See the score with:  python -m tests.test_drafting_eval
"""
import asyncio
import json
import unittest
from pathlib import Path

from backend.coverage_gaps import detect
from backend.test_drafts import draft
from backend.test_selection import RiskInput

ROOT = Path(__file__).resolve().parent.parent


def library(folder: str, collection: str) -> tuple[dict[str, str], tuple[str, str]]:
    specs = {p.name: p.read_text(encoding="utf-8") for p in sorted((ROOT / folder / "playwright").glob("*.spec.ts"))}
    path = ROOT / folder / "postman" / collection
    return specs, (path.name, path.read_text(encoding="utf-8"))


LIBS = {
    "fernway": library("staging/startup/tests", "fernway.postman_collection.json"),
    "shop": library("staging/tests", "demo-shop.postman_collection.json"),
    "empty": ({}, None),
}


def risk(label="Medium", modules=(), areas=(), state="scored") -> RiskInput:
    return RiskInput(risk_label=label, state=state, modules_touched=list(modules), test_areas=list(areas))


# (case, library, risk output, {gap area: (kind, where its draft should start)})
CASES = [
    ("new wishlist page", "fernway", risk(modules=["src/wishlist"]), {"src/wishlist": ("ui", "/wishlist")}),
    ("new refunds API", "fernway", risk(modules=["api/refunds"]), {"api/refunds": ("api", "/api/refund")}),
    ("checkout shipping change is covered", "fernway", risk(modules=["src/checkout"], areas=["shipping and tax at checkout"]), {}),
    ("cart coupon change is covered", "fernway", risk(modules=["src/cart"], areas=["coupon codes"]), {}),
    ("catalog search change is covered", "fernway", risk(modules=["src/catalog"], areas=["search results"]), {}),
    ("README typo has nothing to test", "fernway", risk("Low", modules=["docs"]), {}),
    ("new gift cards page", "fernway", risk(modules=["src/giftcards"]), {"src/giftcards": ("ui", "/giftcards")}),
    ("loyalty points endpoint", "fernway", risk(modules=["backend/routes/loyalty"]),
     {"backend/routes/loyalty": ("api", "/api/loyalty")}),
    ("product page change is covered", "fernway", risk(modules=["src/product"]), {}),
    ("account page change is covered", "fernway", risk(modules=["src/account"]), {}),
    ("landing page change is covered", "fernway", risk(modules=["src/landing"]), {}),
    ("new admin area", "fernway", risk("High", modules=["src/admin"]), {"src/admin": ("ui", "/admin")}),
    ("invoice download API", "fernway", risk(modules=["api/invoices"]), {"api/invoices": ("api", "/api/invoice")}),
    ("inventory sync service", "fernway", risk(modules=["services/inventory"]),
     {"services/inventory": ("api", "/api/inventory")}),
    ("a suggested area nothing tests", "fernway", risk(modules=["src/cart"], areas=["gift wrapping option"]),
     {"gift wrapping option": ("ui", "/")}),
    ("empty library, payments page", "empty", risk("High", modules=["src/payments"]), {"src/payments": ("ui", "/payments")}),
    ("empty library, orders API", "empty", risk(modules=["api/orders"]), {"api/orders": ("api", "/api/order")}),
    ("demo shop, new wishlist", "shop", risk(modules=["src/wishlist"]), {"src/wishlist": ("ui", "/wishlist")}),
    ("demo shop, checkout is covered", "shop", risk(modules=["src/checkout"]), {}),
    ("demo shop, cart API is covered by the collection", "shop", risk(modules=["api/cart"]), {}),
    ("demo shop, new reviews page", "shop", risk(modules=["src/reviews"]), {"src/reviews": ("ui", "/reviews")}),
    ("hostile text in a suggested area", "fernway", risk(areas=["<img src=x onerror=alert(1)>"]),
     {"<img src=x onerror=alert(1)>": ("ui", "/")}),
    ("unscored analysis drafts nothing", "fernway", risk(modules=["src/wishlist"], state="needs_human_review"), {}),
    ("one area named twice is one gap", "fernway", risk(modules=["src/wishlist"], areas=["wishlist"]),
     {"src/wishlist": ("ui", "/wishlist")}),
    ("a page and its API, both new", "fernway", risk(modules=["src/returns", "api/returns"]),
     {"src/returns": ("ui", "/returns"), "api/returns": ("api", "/api/return")}),
]
# real misses, kept visible (case name: why)
KNOWN_MISSES: dict[str, str] = {
    "a page and its API, both new": "a Fernway test title uses the verb 'returns', so word matching calls a new returns "
                                    "page and API covered (the same matching as selection; one shared word is enough)",
}


def start_of(kind: str, content: str) -> str:
    if kind == "api":
        raw = json.loads(content)["item"][0]["request"]["url"]
        return (raw["raw"] if isinstance(raw, dict) else raw).replace("{{baseUrl}}", "")
    marker = "page.goto("
    at = content.find(marker)
    return json.loads(content[at + len(marker): content.index(")", at)]) if at >= 0 else ""


def score(case) -> tuple[bool, str]:
    name, lib, r, want = case
    specs, col = LIBS[lib]
    report = detect(r, specs, col)
    got = {g.area: g for g in report.gaps}
    if set(got) != set(want):
        return False, f"gaps {sorted(got)} != {sorted(want)}"
    for area, (kind, where) in want.items():
        g = got[area]
        if g.kind.value != kind:
            return False, f"{area}: kind {g.kind.value} != {kind}"
        d = asyncio.run(draft(g, use_model=False))
        if not d.compiled:
            return False, f"{area}: draft did not compile: {d.errors[:2]}"
        if start_of(kind, d.content) != where:
            return False, f"{area}: draft starts at {start_of(kind, d.content)!r}, want {where!r}"
    return True, ""


def run_all() -> tuple[int, int, list[tuple[str, str]]]:
    misses = []
    for case in CASES:
        ok, why = score(case)
        if not ok:
            misses.append((case[0], why))
    return len(CASES) - len(misses), len(CASES), misses


class DraftingEval(unittest.TestCase):
    def test_accuracy_meets_the_target_and_only_known_misses_fail(self):
        right, total, misses = run_all()
        unexpected = [(n, w) for n, w in misses if n not in KNOWN_MISSES]
        self.assertEqual(unexpected, [], f"{right}/{total}")
        self.assertGreaterEqual(right / total, 0.8, f"{right}/{total}")
        self.assertGreaterEqual(total, 20)

    def test_the_known_misses_still_miss(self):
        # if one starts passing, move it out of KNOWN_MISSES so the record stays true
        _, _, misses = run_all()
        self.assertEqual(sorted(n for n, _ in misses if n in KNOWN_MISSES), sorted(KNOWN_MISSES))


if __name__ == "__main__":
    right, total, misses = run_all()
    print(f"Drafting eval: {right}/{total} = {right / total:.1%}")
    for n, why in misses:
        print(f"  MISS {n}: {why}")
