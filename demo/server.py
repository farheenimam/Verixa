"""The real Verixa app with a sample company, for the product demo video. Local only, throwaway SQLite, port 8050.

Real: the app, the risk rules, the Manager, the test runners, evidence, coverage gaps, drafts, tickets, all three gates.
Stand-ins: GitHub's answers (no such repository exists), the model's wording of the explanation, and the Jira server.
"""
import asyncio
import json
import os
import random
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
PORT, SHOP, JIRA = 8050, 8040, 8051
TMP = Path(tempfile.gettempdir())
DB, TRACE = TMP / "verixa-demo.db", TMP / "verixa-demo-trace.jsonl"
for p in (DB, TRACE):
    p.unlink(missing_ok=True)
for name in ("GROQ_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GITHUB_TOKEN", "SELECT_MODELS",
             "CLASSIFY_MODELS", "DRAFT_MODELS", "REPORT_MODELS", "HIGH_RISK_KEYWORDS", "MEDIUM_RISK_KEYWORDS"):
    os.environ[name] = ""
os.environ.update({
    "DATABASE_URL": "sqlite:///" + str(DB).replace("\\", "/"), "PUBLIC_URL": f"http://localhost:{PORT}",
    "SECRET_KEY": "demo-video-only-secret-key-0123456789", "WEBHOOK_SECRET": "demo-video-only-webhook-0123456789",
    "AGENT_TRACE_FILE": str(TRACE), "AGENT_TRACE_CONSOLE": "0", "AGENT_CI_CHECK": "0", "AGENT_IMPACT_CHECK": "0",
    "AGENT_MODEL_TIMEOUT": "60", "ANALYSIS_MODELS": "demo/sample-model", "STAGING_BASE_URL": f"http://localhost:{SHOP}",
    "JIRA_BASE_URL": f"http://127.0.0.1:{JIRA}", "JIRA_EMAIL": "qa@team.test", "JIRA_API_TOKEN": "api-token",
    "EVIDENCE_DIR": str(TMP / "verixa-demo-evidence")})
sys.path.insert(0, str(APP))
os.chdir(APP)

import uvicorn  # noqa: E402
from backend.accounts import hash_password  # noqa: E402
from backend.agent_db import AgentBase, RiskAssessment, dump, init_agent_db  # noqa: E402
from backend.db import Base, GuideSeen, Project, SessionLocal, User, engine, init_db  # noqa: E402
from backend.security import seal  # noqa: E402
from agents.risk_rules import assess, module_of  # noqa: E402

REPO, HERO = "fernway/storefront", 148
SHA = "c41f7be2" + "9d03a6e58b7714f0c2ad91e36b5087fa"
NOW = datetime.now(timezone.utc)

def changed(name, add, rem=0, patch="", status="modified"):
    return {"filename": name, "additions": add, "deletions": rem, "patch": patch, "status": status}

HERO_FILES = [
    changed("src/checkout/applyCoupon.ts", 46, 18, "@@ -12,9 +12,14 @@ export function applyCoupon(cart, code) {\n-  const discount = percentOff(cart.subtotal, coupon);\n+  const discount = percentOff(cart.subtotal, coupon);\n+  cart.discounts.push(discount);\n+  cart.total = cart.subtotal - sum(cart.discounts);\n"),
    changed("src/checkout/total.ts", 31, 12, "@@ -4,6 +4,11 @@ export function orderTotal(cart) {\n+  const price = cart.total - cart.discount;\n+  return withTax(price, cart.shipping);\n"),
    changed("src/checkout/placeOrder.ts", 24, 9, "@@ -20,7 +20,12 @@\n+  const payment = await charge(orderTotal(cart));\n"),
    changed("src/cart/cartStore.ts", 22, 6, "@@ -8,5 +8,9 @@\n+  discounts: [],\n"),
    changed("src/cart/CartSummary.tsx", 28, 7, "@@ -30,6 +30,13 @@\n+  {cart.discounts.map(d => <Row key={d.code} label={d.code} value={d.amount} />)}\n"),
    changed("src/shared/money.ts", 8, 2, "@@ -1,4 +1,8 @@\n+export const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);\n"),
    changed("src/orders/receipt.ts", 12, 3, "@@ -9,4 +9,9 @@\n+  lines.push(...order.discounts);\n"),
    changed("tests/checkout/coupon.test.ts", 18, 2, "@@ -1,4 +1,9 @@\n+it('applies one code', () => {\n"),
]
IMPORTS = {  # what each changed file imports, for the Dependency graph
    "src/checkout/applyCoupon.ts": "import { sum } from '../shared/money';\nimport { cart } from '../cart/cartStore';",
    "src/checkout/total.ts": "import { applyCoupon } from './applyCoupon';\nimport { sum } from '../shared/money';",
    "src/checkout/placeOrder.ts": "import { orderTotal } from './total';\nimport { receipt } from '../orders/receipt';",
    "src/cart/CartSummary.tsx": "import { cart } from './cartStore';\nimport { orderTotal } from '../checkout/total';",
    "src/orders/receipt.ts": "import { sum } from '../shared/money';",
    "tests/checkout/coupon.test.ts": "import { applyCoupon } from '../../src/checkout/applyCoupon';",
}
HERO_ANSWER = {
    "reasoning": "applyCoupon.ts now keeps a list of discounts and total.ts also subtracts cart.discount, so one code could be "
                 "taken off twice. This is checkout code with a history of bugs, so a mistake changes what customers pay.",
    "suggested_test_areas": ["a single coupon is taken off the cart total once", "two coupon codes at checkout give the right total",
                             "an unknown coupon is refused in the cart", "placing an order charges the discounted total",
                             "the receipt itemises stacked codes"]}

ROOT_CAUSE = {
    "summary": "The WELCOME10 coupon is taken off twice in the cart, so the customer pays too little.",
    "hypothesis": "applyCoupon.ts now subtracts the discount from the cart total, and total.ts subtracts it again. "
                  "One code is therefore applied two times.",
    "claims": [{"text": "The discount was taken off twice: -$17.80 instead of -$8.90", "cites": ["error:1"]}],
    "confidence": "high"}

DRAFT = """import { test, expect } from '@playwright/test';

test('the receipt itemises stacked codes', async ({ page }) => {
  await page.goto('/shop/oak-monitor-stand');
  await page.getByLabel('Quantity').fill('2');
  await page.getByRole('button', { name: 'Add to cart' }).click();

  for (const code of ['WELCOME10', 'SAVE15']) {
    await page.getByLabel('Coupon code').fill(code);
    await page.getByRole('button', { name: 'Apply' }).click();
  }
  await page.getByRole('link', { name: 'Checkout' }).click();

  const receipt = page.getByRole('region', { name: 'Receipt' });
  await expect(receipt.getByText('WELCOME10')).toBeVisible();
  await expect(receipt.getByText('SAVE15')).toBeVisible();
});
"""

# number, title, author, branch, days ago, past fixes, files. Labels are not written here: the real rules decide them.
P = "src/"
HISTORY = [
    (147, "Remember shipping address", "tomas-r", "feature/saved-address", 0.3, 2, [changed(P+"account/address.ts", 42, 8), changed(P+"account/AddressForm.tsx", 55, 12)]),
    (146, "Retry failed card payments once", "lena-ortiz", "feature/payment-retry", 0.9, 7, [changed(P+"payments/retry.ts", 64, 11), changed(P+"payments/charge.ts", 22, 9)]),
    (145, "Compress product images", "jonas-w", "perf/images", 1.4, 0, [changed(P+"media/resize.ts", 38, 4)]),
    (144, "Fix typo on the delivery page", "aisha-k", "fix/delivery-copy", 1.9, 0, [changed(P+"pages/Delivery.tsx", 1, 1)]),
    (143, "Filter products by rating", "priya-n", "feature/rating-filter", 2.6, 1, [changed(P+"catalog/filter.ts", 48, 6), changed(P+"catalog/FilterBar.tsx", 61, 9), changed(P+"catalog/query.ts", 19, 3)]),
    (142, "Session expires after 30 days", "tomas-r", "security/session-length", 3.4, 4, [changed(P+"auth/session.ts", 16, 7)]),
    (141, "Order history paging", "priya-n", "feature/order-paging", 4.2, 3, [changed(P+"orders/history.ts", 52, 14), changed(P+"orders/HistoryTable.tsx", 70, 22)]),
    (140, "Update onboarding copy", "aisha-k", "copy/onboarding", 5.1, 0, [changed(P+"pages/Welcome.tsx", 14, 12)]),
    (139, "Express shipping at checkout", "lena-ortiz", "feature/express", 6.3, 9, [changed(P+"checkout/shipping.ts", 73, 20), changed(P+"checkout/ShippingStep.tsx", 88, 31)]),
    (138, "Faster search index", "jonas-w", "perf/search", 8.2, 5, [changed(P+"search/index.ts", 120, 64), changed(P+"search/rank.ts", 45, 18)]),
    (137, "Newsletter double opt-in", "aisha-k", "feature/opt-in", 9.1, 0, [changed(P+"newsletter/confirm.ts", 34, 2)]),
    (136, "Stock levels on product pages", "priya-n", "feature/stock", 10.4, 2, [changed(P+"inventory/levels.ts", 41, 8), changed(P+"catalog/StockBadge.tsx", 26, 0)]),
    (135, "Rotate API signing keys", "tomas-r", "security/rotate-keys", 11.6, 1, [changed(P+"security/keys.ts", 29, 17)]),
    (134, "Tidy footer links", "aisha-k", "chore/footer", 13.0, 0, [changed(P+"layout/Footer.tsx", 9, 15)]),
    (133, "Refunds from the order page", "lena-ortiz", "feature/refunds", 14.7, 6, [changed(P+"payments/refund.ts", 96, 12), changed(P+"orders/RefundDialog.tsx", 74, 0)]),
    (132, "Dark mode for the store", "jonas-w", "feature/dark", 16.2, 0, [changed(P+f"theme/part{i}.css", 30, 8) for i in range(5)]),
    (131, "Email receipts", "priya-n", "feature/receipts", 18.5, 2, [changed(P+"email/receipt.ts", 58, 5)]),
    (130, "Two-step login", "tomas-r", "security/two-step", 20.1, 4, [changed(P+"auth/twoStep.ts", 110, 6), changed(P+"auth/LoginForm.tsx", 44, 19)]),
    (129, "Gift wrap option", "aisha-k", "feature/gift-wrap", 22.8, 1, [changed(P+"gifts/wrap.ts", 33, 0, status="added")]),
    (128, "Product review photos", "jonas-w", "feature/review-photos", 25.3, 0, [changed(P+"reviews/upload.ts", 67, 4), changed(P+"reviews/Gallery.tsx", 81, 2)]),
    (127, "Price shown with tax", "lena-ortiz", "feature/tax-display", 28.9, 5, [changed(P+"pricing/tax.ts", 37, 21)]),
    (126, "Clean up old scripts", "priya-n", "chore/scripts", 31.5, 0, [changed("scripts/old.sh", 0, 88, status="removed")]),
    (125, "Wishlist sharing", "aisha-k", "feature/wishlist", 34.2, 1, [changed(P+"wishlist/share.ts", 49, 3)]),
]
FILES = {HERO: HERO_FILES, **{h[0]: h[6] for h in HISTORY}}
FIXES = {"checkout": 9, "src/checkout": 9}


def pull(number, title, author, branch, when, state="open"):
    iso = when.isoformat().replace("+00:00", "Z")
    return {"number": number, "title": title, "user": {"login": author}, "state": state, "merged_at": iso if state == "closed" else None,
            "draft": False, "html_url": f"https://github.com/{REPO}/pull/{number}", "head": {"sha": sha_of(number), "ref": branch},
            "base": {"ref": "main", "sha": "b" * 40}, "created_at": iso, "updated_at": iso}


def sha_of(n):
    return SHA if n == HERO else random.Random(n).randbytes(20).hex()


def seed():
    AgentBase.metadata.drop_all(engine); Base.metadata.drop_all(engine); init_db(); init_agent_db()
    with SessionLocal() as db:
        user = User(email="maya@fernway.test", name="Maya Chen", password_hash=hash_password("Verixa-Demo-2026"), github_token=seal("demo"),
                    github_login="maya-chen", atlassian_token=seal("demo"), jira_site="fernway.atlassian.net", atlassian_expires_at=4102444800)
        db.add(user); db.flush()
        project = Project(user_id=user.id, repo=REPO, jira_key="SHOP", jira_name="Fernway Storefront", hook_id=1, webhook_verified_at=NOW - timedelta(days=36))
        db.add(project); db.flush()
        db.add_all(GuideSeen(user_id=user.id, page=p) for p in ("connect", "library", "risk", "tests", "agents", "security", "profile"))
        for number, title, author, branch, ago, fixes, files in HISTORY:
            a = assess(files, fixes)
            module = module_of(max(files, key=lambda x: x["additions"] + x["deletions"])["filename"])[0]
            when = NOW - timedelta(days=ago)
            db.add(RiskAssessment(project_id=project.id, repo=REPO, pr_number=number, head_sha=sha_of(number), state="scored", title=title,
                author=author, pr_url=f"https://github.com/{REPO}/pull/{number}", risk_label=a["risk_label"], base_label=a["base_label"], score=a["score"],
                module=module, modules_touched=dump(sorted({module_of(x["filename"])[0] for x in files})), files_changed=len(files),
                lines_changed=a["lines_changed"], past_defects=fixes, sensitivity=a["sensitivity"], risk_factors=dump(a["risk_factors"]),
                scoring_basis="size + defect history + sensitive areas, with minimum labels", attempts=1, created_at=when,
                updated_at=when + timedelta(seconds=9 + number % 7)))
        db.commit()


def stand_ins():
    from google.adk.models.base_llm import BaseLlm
    from google.adk.models.llm_response import LlmResponse
    from google.genai import types
    from agents import analysis
    from backend import pr_files, pull_requests

    class Writer(BaseLlm):
        model: str = "demo"
        async def generate_content_async(self, llm_request, stream=False):
            await asyncio.sleep(4.5)
            yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=json.dumps(HERO_ANSWER))]))

    meta = {h[0]: h for h in HISTORY}

    def fetch_pr(repo, number, token=None):
        if number == HERO:
            time.sleep(2.2)
            pr = pull(HERO, "Stack coupon codes at checkout", "lena-ortiz", "feature/stack-coupons", NOW)
        else:
            h = meta[number]; pr = pull(number, h[1], h[2], h[3], NOW - timedelta(days=h[4]))
        pr["base"]["repo"] = {"id": 1}; pr["changed_files"] = len(FILES[number])
        return pr, FILES[number]

    def lookup(repo, arg, token=None):
        time.sleep(1.6)
        return FIXES.get(arg, 0)

    analysis.fetch_pr, analysis.count_fix_commits, analysis.count_defects = fetch_pr, lookup, lookup
    pr_files.fetch_pr = fetch_pr
    pr_files._read = lambda repo, path, sha, token: IMPORTS.get(path, "")
    pull_requests.list_pulls = lambda repo, token=None: [pull(h[0], h[1], h[2], h[3], NOW - timedelta(days=h[4]), "closed" if h[4] > 4 else "open") for h in HISTORY]
    analysis._has_key = lambda name: True
    for w in analysis.analysis_agent.writers:
        w.model = Writer()

    from agents import llm
    from backend import api as backend_api
    real_ask = llm.ask

    async def ask(task, *args, **kwargs):
        prompt = args[1] if len(args) > 1 else ""
        if task == "report" and "WELCOME10" in prompt and "cart.spec.ts" in prompt:  # still checked by the app's own rules
            return ROOT_CAUSE, "demo/sample-model"
        if task == "classify" and "taken off twice" in prompt:
            return {"supported": "yes", "reason": "The cited line shows the discount at twice the expected amount."}, "demo/sample-model"
        if task != "draft":
            return await real_ask(task, *args, **kwargs)  # no keys: the app uses its own rules
        await asyncio.sleep(1.5)
        return {"code": DRAFT}, "demo/sample-model"

    from agents import judgment, report
    llm.ask = judgment.ask = report.ask = ask
    backend_api.list_repos = lambda token: [REPO, "fernway/mobile-app", "fernway/warehouse"]
    backend_api.list_jira_projects = lambda db, user: [{"key": "SHOP", "name": "Fernway Storefront"}]


if __name__ == "__main__":
    seed(); stand_ins()
    print("demo ready", flush=True)
    uvicorn.run("backend.main:app", host="127.0.0.1", port=PORT, log_level="warning")
