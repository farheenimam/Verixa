"""T-050: the Test Agent eval set. Labelled cases for test selection (T-040) and failure classification (T-044, the
rules), scored by the real code, with a recorded accuracy.

The expected answers are what a QA engineer would say, written down BEFORE running the code, and the code was not
changed to fit them. They are a draft for the team to review. Selection cases use the real Fernway test content
(staging/startup/tests). Classification "model" means no rule should decide: the case is ambiguous and goes to the
model (or a person), never guessed by a rule.

KNOWN_MISSES are real gaps, kept visible. See the score with:  python -m tests.test_test_agent_eval
"""
import unittest
from pathlib import Path

from backend.playwright_runner import TestResult, TestStatus
from backend.failure_classifier import by_rules
from backend.test_selection import RiskInput, select

ROOT = Path(__file__).resolve().parent.parent
SPECS = {p.name: p.read_text(encoding="utf-8") for p in sorted((ROOT / "staging/startup/tests/playwright").glob("*.spec.ts"))}
COL = ("fernway.postman_collection.json", (ROOT / "staging/startup/tests/postman/fernway.postman_collection.json").read_text(encoding="utf-8"))
ALL = set(SPECS) | {COL[0]}


def failed(error="", status=TestStatus.failed, **kw) -> TestResult:
    return TestResult(test_id="t", title="t", file="t.spec.ts", line=1, status=status, error=error, **kw)


# (case, the failed test, the class a QA engineer would give: real_bug, timeout or model)
CLASSIFY = [
    ("checkout answers 500", failed("Error: expect(page).toHaveURL failed", failed_requests=["POST http://s/checkout answered 500"]), "real_bug"),
    ("uncaught TypeError on the page", failed("Error: expect(locator).toBeVisible() failed", page_errors=["TypeError: x is undefined"]), "real_bug"),
    ("the test ran out of time", failed("Test timeout of 30000ms exceeded.", status=TestStatus.timed_out), "timeout"),
    ("a click waited past its limit", failed("locator.click: Timeout 5000ms exceeded."), "timeout"),
    ("wrong total on the page", failed("Error: expect(locator).toHaveText(expected) failed\nExpected: \"$80.10\"\nReceived: \"$71.20\""), "real_bug"),
    ("API status check failed", failed("status 200: AssertionError: expected response to have status code 200 but got 404"), "real_bug"),
    ("staging did not answer in time", failed("page.goto: net::ERR_TIMED_OUT at http://s/"), "timeout"),
    ("service unavailable", failed("Error: expect(locator).toBeVisible() failed", failed_requests=["GET http://s/api/cart answered 503"]), "real_bug"),
    ("a 500 during a timed-out test", failed("Test timeout of 30000ms exceeded.", status=TestStatus.timed_out,
                                              failed_requests=["POST http://s/pay answered 500"]), "real_bug"),
    ("the browser could not start", failed("browserType.launch: Executable doesn't exist at C:\\ms-playwright\\chromium"), "model"),
    ("the page was closed under the test", failed("locator.fill: Target page, context or browser has been closed"), "model"),
    ("staging refused the connection", failed("request error ECONNREFUSED: connect ECONNREFUSED 127.0.0.1:8040"), "model"),
    ("console error and a failed assertion", failed("Error: expect(locator).toHaveCount(expected) failed",
                                                    console=["error: Failed to load resource"]), "real_bug"),
    ("a JSON field had the wrong value", failed("one order: AssertionError: expected [] to have a length of 1 but got 0"), "real_bug"),
]

# (case, the risk output, files that must run, files that must not run)
SELECT = [
    ("High risk login change", RiskInput(risk_label="High", modules_touched=["src/auth"], title="New login"), ALL, set()),
    ("checkout shipping change", RiskInput(risk_label="Medium", modules_touched=["src/checkout"], test_areas=["shipping and tax at checkout"],
                                           title="Charge express shipping"), {"checkout.spec.ts"}, {"auth.spec.ts", "catalog.spec.ts"}),
    ("coupon rules in the cart", RiskInput(risk_label="Low", modules_touched=["src/cart"], test_areas=["coupon codes"], title="Stack coupons"),
     {"cart.spec.ts"}, {"auth.spec.ts"}),
    ("search ranking", RiskInput(risk_label="Low", modules_touched=["src/catalog"], test_areas=["search results"], title="Search ignores accents"),
     {"catalog.spec.ts"}, {"checkout.spec.ts", "auth.spec.ts"}),
    ("remember me on login", RiskInput(risk_label="Medium", modules_touched=["src/auth"], title="Remember me on login"),
     {"auth.spec.ts"}, {"catalog.spec.ts", "cart.spec.ts"}),
    ("a README typo", RiskInput(risk_label="Low", modules_touched=["docs"], title="Fix typo"), ALL, set()),
    ("star rating rounding", RiskInput(risk_label="Low", modules_touched=["src/reviews"], title="Round the star rating"),
     {"product.spec.ts"}, {"auth.spec.ts"}),
    ("order history", RiskInput(risk_label="Medium", modules_touched=["src/orders"], title="Order history paging"),
     {"account.spec.ts", COL[0]}, {"catalog.spec.ts"}),
    ("team plan price", RiskInput(risk_label="Low", modules_touched=["src/billing"], test_areas=["plan changes"], title="Team plan price"),
     {"account.spec.ts"}, {"catalog.spec.ts"}),
    ("newsletter sign up", RiskInput(risk_label="Medium", modules_touched=["src/newsletter"], title="Double opt-in for the newsletter"),
     {"landing.spec.ts"}, {"checkout.spec.ts"}),
    ("analysis failed", RiskInput(risk_label=None, state="failed", modules_touched=["src/cart"]), ALL, set()),
    ("quantity above stock", RiskInput(risk_label="Low", modules_touched=["src/cart"], test_areas=["stock limits"], title="Quantity above stock"),
     {"product.spec.ts", "cart.spec.ts"}, {"auth.spec.ts"}),
]

# What the code gets wrong today: (case, what it answered)
KNOWN_MISSES: dict[str, str] = {
    "team plan price": "ran catalog.spec.ts",  # one shared word ("price") is enough to match; plan prices are not catalog prices
}
TARGET = 0.8


def classify_answer(test: TestResult) -> str:
    decided = by_rules(test)
    return decided[0].value if decided else "model"


def select_answer(risk: RiskInput, must: set[str], must_not: set[str]) -> str | None:
    """None when the choice is right, else what was wrong."""
    chosen = {c.name for c in select(risk, SPECS, COL).choices if c.run}
    wrong = [f"missed {n}" for n in sorted(must - chosen)] + [f"ran {n}" for n in sorted(must_not & chosen)]
    return "; ".join(wrong) or None


def score() -> tuple[float, dict]:
    misses = {}
    for name, test, want in CLASSIFY:
        got = classify_answer(test)
        if got != want:
            misses[name] = got
    for name, risk, must, must_not in SELECT:
        wrong = select_answer(risk, must, must_not)
        if wrong:
            misses[name] = wrong
    return 1 - len(misses) / (len(CLASSIFY) + len(SELECT)), misses


class TestAgentEvalTests(unittest.TestCase):
    def test_the_set_is_the_size_the_backlog_asks_for(self):
        self.assertTrue(20 <= len(CLASSIFY) + len(SELECT) <= 30)
        self.assertEqual({w for *_, w in CLASSIFY}, {"real_bug", "timeout", "model"})
        names = [c[0] for c in CLASSIFY] + [c[0] for c in SELECT]
        self.assertEqual(len(set(names)), len(names))

    def test_accuracy_meets_the_target(self):
        self.assertGreaterEqual(score()[0], TARGET)

    def test_the_only_misses_are_the_known_ones(self):
        self.assertEqual(score()[1], KNOWN_MISSES)


if __name__ == "__main__":
    accuracy, missed = score()
    total = len(CLASSIFY) + len(SELECT)
    print(f"{total - len(missed)} of {total} correct: {accuracy:.0%} (target {TARGET:.0%})")
    for name, got in missed.items():
        print(f"  missed: {name}: {got}")
