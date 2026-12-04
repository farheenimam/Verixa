"""The real Verixa app with a realistic demo dataset, for the README screenshots (scripts/readme_screenshots.py).

Runs on port 8013 with its own throwaway SQLite file: it never touches the database in .env. Every screen is the real
app reading real rows; only the rows are made up (pull requests of the Demo Shop, one test run, its ticket drafts),
and GitHub is never called.
    python scripts/showcase_server.py
Log in as showcase@verixa.dev / Verixa-Demo-2026.
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8013
DB = Path(tempfile.gettempdir()) / "verixa-showcase.db"
DB.unlink(missing_ok=True)
os.environ.update({
    "DATABASE_URL": "sqlite:///" + str(DB).replace("\\", "/"),
    "PUBLIC_URL": f"http://localhost:{PORT}",
    "SECRET_KEY": "showcase-only-secret-key-0123456789",
    "WEBHOOK_SECRET": "showcase-only-webhook-secret-0123456789",
    "AGENT_TRACE_FILE": str(Path(tempfile.gettempdir()) / "verixa-showcase-trace.jsonl"),
    "AGENT_TRACE_CONSOLE": "0",
    "AGENT_CI_CHECK": "0",
    "STAGING_BASE_URL": "",
})
for name in ("GROQ_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "GITHUB_TOKEN"):
    os.environ[name] = ""  # no model or GitHub call can leave this machine
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import uvicorn  # noqa: E402

from backend.accounts import hash_password  # noqa: E402
from backend.agent_db import (AgentBase, Approval, EvidenceRow, PullRequest, RiskAssessment, TestResultRow,  # noqa: E402
                              TestRun, TicketDraftRow, dump, init_agent_db)
from backend.db import Base, Project, SessionLocal, User, engine, init_db  # noqa: E402
from backend.security import seal  # noqa: E402

EMAIL, PASSWORD = "showcase@verixa.dev", "Verixa-Demo-2026"
REPO = "Arisha004/verixa-demo-shop"
NOW = datetime.now(timezone.utc)

# number, title, author, label, base, hours ago, module, files, lines, reasons, explanation, test areas
PRS = [
    (12, "Apply coupon before tax at checkout", "arisha", "High", "Medium", 2, "checkout", 3, 86,
     ["size: 3 file(s), 86 lines changed (3 pts)", "defect history: 2 past fix(es) in this module (1 pts)",
      "sensitive area: high - shop/checkout.py (checkout, coupon, price) (2 pts)",
      "score 6 gives Medium, raised to High: sensitive security or payment code is touched"],
     "The change moves the coupon discount ahead of tax in the checkout total, so every order's price changes. "
     "A wrong order here charges customers the wrong amount.",
     ["a 10% coupon on a 30.00 cart totals 29.70 with tax", "an expired coupon is refused at checkout",
      "two coupons cannot be stacked"]),
    (11, "Add login and logout routes", "farheen", "High", "Medium", 5, "auth", 1, 17,
     ["size: 1 file(s), 17 lines changed (2 pts)", "defect history: none found",
      "sensitive area: high - shop/app.py (code mentions login, logout, password, session) (2 pts)",
      "score 4 gives Medium, raised to High: sensitive security or payment code is touched",
      "impact review: major: logout reads a sessions dictionary that is never defined, so signing out fails"],
     "The patch adds a logout route that reads an undefined sessions dictionary, and a second login handler. "
     "Signing in or out can fail for every user.",
     ["logging out ends the session and returns to the home page", "a wrong password keeps the user signed out"]),
    (10, "Limit cart quantity to 10", "arisha", "Medium", "Low", 9, "cart", 1, 4,
     ["size: 1 file(s), 4 lines changed (2 pts)", "defect history: none found",
      "sensitive area: medium - shop/cart.py (cart) (1 pts)",
      "score 3 gives Low, raised to Medium: user, data or config code is touched"],
     "Adding more than ten of one item is now refused in the cart service. Existing carts above the limit are not "
     "migrated, so their checkout behaviour should be checked.",
     ["adding an 11th notebook shows the limit message", "a cart with 10 items still checks out"]),
    (9, "Cache product listing for 60 seconds", "farheen", "Medium", "Medium", 20, "products", 2, 48,
     ["size: 2 file(s), 48 lines changed (2 pts)", "defect history: 4 past fix(es) in this module (2 pts)",
      "sensitive area: none (0 pts)", "score 4 gives Medium"],
     "Product pages are now served from a 60-second cache. A price change can take up to a minute to show.",
     ["a price change shows on the product page within 60 seconds", "the listing still paginates"]),
    (8, "Fix formatting in login.py", "farheen", "Low", "Low", 30, "auth", 1, 2,
     ["size: 1 file(s), 2 lines changed (2 pts)", "defect history: none found", "sensitive area: none (0 pts)",
      "only comments or formatting changed in shop/login.py, so it does not count as touching sensitive code",
      "score 2 gives Low"],
     "Only spacing inside a condition in login.py changes; the code does the same as before.",
     ["login still accepts the demo account", "a wrong password is still refused"]),
    (7, "Fix spelling in README", "arisha", "Low", "Low", 46, "root", 1, 2,
     ["size: 1 file(s), 2 lines changed (2 pts)", "defect history: none found", "sensitive area: none (0 pts)",
      "score 2 gives Low"],
     "A documentation-only change: one word in README.md is corrected and no code is touched.",
     ["the README renders", "no application file changed"]),
    (6, "Show order history on the account page", "farheen", "Medium", "Medium", 70, "account", 4, 132,
     ["size: 4 file(s), 132 lines changed (3 pts)", "defect history: none found",
      "sensitive area: medium - shop/account.py (account, order) (1 pts)", "score 4 gives Medium"],
     "A new section lists a user's past orders on the account page, reading orders by user id.",
     ["a user sees only their own orders", "an account with no orders shows an empty state"]),
    (5, "Rotate session signing key", "arisha", "High", "High", 96, "auth", 2, 210,
     ["size: 2 file(s), 210 lines changed (4 pts)", "defect history: 1 past fix(es) in this module (1 pts)",
      "sensitive area: high - shop/session.py (secret, session, token) (2 pts)", "score 7 gives High"],
     "Session cookies are signed with a new key, so every signed-in user is signed out once.",
     ["existing sessions are signed out once and can sign in again", "an old cookie is refused"]),
]


def seed() -> None:
    assert engine.dialect.name == "sqlite"
    AgentBase.metadata.drop_all(engine)
    Base.metadata.drop_all(engine)
    init_db()
    init_agent_db()
    with SessionLocal() as db:
        user = User(email=EMAIL, name="Arisha Mumtaz", password_hash=hash_password(PASSWORD), github_token=seal("demo"),
                    atlassian_token=seal("demo"), github_login="arisha", jira_site="verixa.atlassian.net",
                    atlassian_expires_at=4102444800)
        db.add(user)
        db.flush()
        project = Project(user_id=user.id, repo=REPO, jira_key="SHOP", jira_name="Demo Shop", hook_id=1,
                          webhook_verified_at=NOW)
        db.add(project)
        db.flush()
        for n, title, author, label, base, hours, module, files, lines, reasons, why, areas in PRS:
            at = NOW - timedelta(hours=hours)
            head = f"{n:02d}c0ffee{n:02d}" + "a" * 28
            db.add(RiskAssessment(project_id=project.id, repo=REPO, pr_number=n, head_sha=head, title=title,
                                  pr_url=f"https://github.com/{REPO}/pull/{n}", author=author, state="scored",
                                  risk_label=label, base_label=base, score=0, module=module, files_changed=files,
                                  lines_changed=lines, past_defects=0, risk_factors=dump(reasons), reasoning=why,
                                  test_areas=dump(areas), model_used="groq/openai/gpt-oss-20b", attempts=1,
                                  created_at=at, updated_at=at + timedelta(seconds=40)))
            db.add(PullRequest(project_id=project.id, repo=REPO, number=n, title=title, author=author, state="open",
                               html_url=f"https://github.com/{REPO}/pull/{n}", head_sha=head,
                               head_ref=f"feature/{module}-{n}", base_ref="main", gh_created_at=at, gh_updated_at=at,
                               listed_at=NOW))
        db.flush()
        tickets = run_for(db, project, user, 12, NOW - timedelta(minutes=35), bugs=True)
        run_for(db, project, user, 10, NOW - timedelta(hours=8), bugs=False)
        drafts(db, tickets)
        db.commit()


def result(run: TestRun, n: int, title: str, file: str, status: str, cls: str | None, ms: int, note: str | None = None,
           error: str | None = None, attempts: int = 1) -> TestResultRow:
    return TestResultRow(run_id=run.id, test_id=f"{file}:{n}", title=title, file=file, line=n, status=status,
                         classification=cls, note=note, error=error, attempts=attempts, duration_ms=ms)


def run_for(db, project: Project, user: User, pr: int, at: datetime, bugs: bool) -> tuple[int, str, str]:
    head = f"{pr:02d}c0ffee{pr:02d}" + "a" * 28
    approval = Approval(project_id=project.id, repo=REPO, pr_number=pr, head_sha=head, gate="run", approved_by=user.id,
                        state="results_ready", created_at=at, finished_at=at + timedelta(seconds=41))
    db.add(approval)
    db.flush()
    ui = TestRun(run_id=f"a{approval.id}-ui", project_id=project.id, repo=REPO, pr_number=pr, head_sha=head,
                 kind="playwright", environment="staging", base_url="http://localhost:8030", status="completed",
                 deployment="deployed", staging_commit=head, evidence_dir=f"staging/a{approval.id}-ui",
                 triggered_by=user.id, approval_id=approval.id, started_at=at, finished_at=at + timedelta(seconds=28))
    api = TestRun(run_id=f"a{approval.id}-api", project_id=project.id, repo=REPO, pr_number=pr, head_sha=head,
                  kind="newman", environment="staging", base_url="http://localhost:8030", status="completed",
                  deployment="deployed", staging_commit=head, evidence_dir=f"staging/a{approval.id}-api",
                  triggered_by=user.id, approval_id=approval.id, started_at=at, finished_at=at + timedelta(seconds=6))
    db.add_all([ui, api])
    db.flush()
    cart_error = 'Error: expect(locator).toHaveText(expected) failed\n\nExpected: "Total: $13.50"\nReceived: "Total: $9.00"'
    rows = [
        result(ui, 4, "home links lead to the products page", "navigation.spec.ts", "passed", None, 1840),
        result(ui, 12, "the main menu reaches every section", "navigation.spec.ts", "passed", None, 2210),
        result(ui, 20, "the cart asks a signed out visitor to log in", "navigation.spec.ts", "passed", None, 1430),
        result(ui, 6, "a wrong password shows an error and stays on the login page", "checkout.spec.ts", "passed", None,
               1990),
        result(ui, 15, "logging in lands on the products page", "checkout.spec.ts", "passed", None, 2470,
               note="passed on the second try; the first try timed out (rule timeout: page.goto: Timeout 2000ms exceeded.)",
               attempts=2),
        result(ui, 24, "the cart total counts every item and its quantity", "checkout.spec.ts",
               "failed" if bugs else "passed", "real_bug" if bugs else None, 3120,
               note="rule assertion: Error: expect(locator).toHaveText(expected) failed" if bugs else None,
               error=cart_error if bugs else None),
        result(ui, 33, "checkout places an order and empties the cart", "checkout.spec.ts", "passed", None, 2880),
    ]
    names = ["Health / Health check", "Health / Deployed version", "Shopping / Log in with a wrong password",
             "Shopping / Log in", "Shopping / List products", "Shopping / Add two notebooks to the cart",
             "Shopping / Add an unknown product", "Shopping / Check out"]
    for i, name in enumerate(names, 1):
        broken = bugs and name == "Shopping / Check out"
        rows.append(result(api, i, name, "demo-shop.postman_collection.json", "failed" if broken else "passed",
                           "real_bug" if broken else None, 40 if i == 1 else 6,
                           note="rule server_error: POST http://localhost:8030/api/checkout answered 500" if broken else None,
                           error="AssertionError: expected response to have status code 200 but got 500" if broken else None))
    db.add_all(rows)
    db.flush()
    for r in rows:
        if r.run_id == ui.id:
            db.add_all([EvidenceRow(result_id=r.id, kind=k, path=f"{r.line}/{k}.{ext}")
                        for k, ext in (("screenshot", "png"), ("trace", "zip"), ("console", "json"), ("network", "json"))])
        else:
            db.add(EvidenceRow(result_id=r.id, kind="network", path=f"requests/{r.line}.json"))
    return approval.id, ui.run_id, api.run_id


def drafts(db, ids: tuple[int, str, str]) -> None:
    approval_id, ui_run, api_run = ids
    cart = {"summary": "The cart total ignores item quantities.",
            "hypothesis": "The total adds each product's price once instead of price times quantity, so two notebooks "
                          "are charged as one. The coupon change in this pull request rewrote the total calculation.",
            "claims": [{"text": "The cart showed $9.00 where $13.50 was due for two notebooks and one pen set",
                        "cites": ["error:1"]},
                       {"text": "The cart API answered 200 with the wrong total", "cites": ["network:3"]}],
            "confidence": "high"}
    checkout = {"summary": "Checkout fails with a server error.",
                "hypothesis": "POST /api/checkout answers 500 for a valid cart, so no order can be placed. The coupon "
                              "is applied before the order is created and raises on the tax step.",
                "claims": [{"text": "POST /api/checkout answered 500", "cites": ["network:8"]},
                           {"text": "The test expected 200 and received 500", "cites": ["error:1"]}],
                "confidence": "medium"}
    desc_cart = ("## What failed\nThe cart total ignores quantities: two notebooks and one pen set showed $9.00 instead of "
                 "$13.50 [error:1].\n\n## Likely cause\nThe total adds each price once instead of price times quantity.\n\n"
                 "## Evidence\n- error:1 expected \"Total: $13.50\", received \"Total: $9.00\"\n- network:3 GET /api/cart 200"
                 "\n- screenshot and trace attached in Verixa")
    desc_checkout = ("## What failed\nPOST /api/checkout answers 500 for a valid cart [network:8].\n\n## Likely cause\n"
                     "The coupon step raises during tax calculation.\n\n## Evidence\n- network:8 POST /api/checkout 500\n"
                     "- error:1 expected status 200, got 500")
    db.add_all([
        TicketDraftRow(approval_id=approval_id, test_id="checkout.spec.ts:24", run_id=ui_run,
                       summary="Cart total ignores item quantities after the coupon change", description=desc_cart,
                       severity="critical", labels=json.dumps(["verixa-auto", "cart", "checkout"]),
                       root_cause_json=json.dumps(cart), report_model="groq/openai/gpt-oss-120b", report_attempts=1,
                       state="pending_approval", created_at=NOW - timedelta(minutes=33)),
        TicketDraftRow(approval_id=approval_id, test_id="demo-shop.postman_collection.json:8", run_id=api_run,
                       summary="Checkout answers 500 for a valid cart", description=desc_checkout, severity="high",
                       labels=json.dumps(["verixa-auto", "checkout", "api"]), root_cause_json=json.dumps(checkout),
                       report_model="groq/openai/gpt-oss-120b", report_attempts=2, state="filed", jira_key="SHOP-42",
                       jira_url="https://verixa.atlassian.net/browse/SHOP-42", filed_at=NOW - timedelta(minutes=20),
                       created_at=NOW - timedelta(minutes=33)),
    ])


FILED = Path(tempfile.gettempdir()) / "verixa-showcase-filed.jsonl"


def fake_jira() -> None:
    """SHOWCASE_FAKE_JIRA=1 (scripts/verify/T-074.py): a second ticket to reject, and Jira replaced by a recorder, so
    the browser check can prove what reaches Jira and when. Every other line between the button and Jira is real."""
    from backend import jira_client
    with SessionLocal() as db:
        approval = db.query(Approval).filter(Approval.pr_number == 12).first()
        db.add(TicketDraftRow(approval_id=approval.id, test_id="navigation.spec.ts:20", run_id=f"a{approval.id}-ui",
                              summary="Login redirect loops for a signed out visitor", severity="medium",
                              description="## What failed\nThe cart page redirected to login twice [network:2].",
                              labels=json.dumps(["verixa-auto"]),
                              root_cause_json=json.dumps({"summary": "Login redirect loops", "hypothesis": "A stale cookie.",
                                                          "claims": [{"text": "two redirects", "cites": ["network:2"]}],
                                                          "confidence": "low"}),
                              report_model="groq/openai/gpt-oss-120b", report_attempts=1, state="pending_approval",
                              created_at=NOW - timedelta(minutes=30)))
        db.commit()
    FILED.unlink(missing_ok=True)
    FILED.touch()

    def file_ticket(db, user, project, draft):
        with FILED.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"project": project.jira_key, **draft}) + "\n")
        return {"key": "SHOP-43", "url": "https://verixa.atlassian.net/browse/SHOP-43"}
    jira_client.file_ticket = file_ticket


if __name__ == "__main__":
    seed()
    if os.environ.get("SHOWCASE_FAKE_JIRA") == "1":
        fake_jira()
    from backend import pull_requests
    pull_requests.list_pulls = lambda repo, token=None: []  # never call GitHub; the saved list is fresh
    print(f"showcase server on {PORT}, database {DB}", flush=True)
    uvicorn.run("backend.main:app", host="127.0.0.1", port=PORT, log_level="warning")
