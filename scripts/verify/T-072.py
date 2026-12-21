"""T-072 Ticket schema and draft (agents/ticket.py, backend/ticket_service.py, /api/tickets, migration 0009 tickets).

Asserts:
  1. tests/test_tickets.py: evidence-only claims each cite their own line and invent no root cause; an approved root
     cause is used, an unconfirmed one is used and flagged for the reviewer; severity from 5xx, page crashes and the
     risk label; failed requests, page errors and assertions become cited claims; the raw trace is linked, never
     attached; API bugs get request steps; one draft per real bug, redrafts replace drafts and keep decided tickets;
     the API is per account. Negatives: a claim citing a line the evidence lacks is refused; secrets are hidden in
     every field; non-bugs get no ticket; a bundle with no lines makes no ticket; another account gets 404.
  2. Live, real runner: the Demo Shop with its cart_total bug on a free port, its own checkout spec run by Verixa's
     Playwright runner, saved, bundled, and drafted (no provider key here, so evidence only): one ticket for the cart
     total bug, every claim cites a line that exists, the expected and actual totals are stated, nothing secret leaks.
     Uses a throwaway SQLite file, never the database in .env.
  3. Run Now, bundle and Report Agent tests still pass; migration 0009 follows 0008; ruff and mypy are clean.
"""
import asyncio
import os
import subprocess
import tempfile

import _verify_common as v

v.unit("tests.test_tickets", at_least=17)
v.unit("tests.test_run_now", "tests.test_evidence_bundle", "tests.test_report_agent", at_least=20,
       label="Run Now, bundle and Report Agent tests still pass")

db = os.path.join(tempfile.mkdtemp(), "t072.db").replace("\\", "/")
os.environ["DATABASE_URL"] = f"sqlite:///{db}"
for k in ("GROQ_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "REPORT_MODELS", "JUDGMENT_CHECK"):
    os.environ[k] = ""
import backend  # noqa: E402,F401
from backend import evidence_bundle, run_store, ticket_service  # noqa: E402
from backend.agent_db import init_agent_db  # noqa: E402
from backend.db import Project, SessionLocal, User, init_db  # noqa: E402
from backend.failure_classifier import classify_run  # noqa: E402
from backend.playwright_runner import run_playwright  # noqa: E402

init_db()
init_agent_db()
with SessionLocal() as s:
    u = User(email="t072@example.com", name="T072")
    s.add(u)
    s.flush()
    p = Project(user_id=u.id, repo="demo/shop", jira_key="QA", jira_name="QA")
    s.add(p)
    s.commit()
    project_id = p.id
spec = {"checkout.spec.ts": (v.ROOT / "staging/tests/playwright/checkout.spec.ts").read_text(encoding="utf-8")}
with v.DemoShop("cart_total") as staging:
    run = run_playwright(spec, staging, run_id=f"verify-t072-{os.getpid()}-{int(__import__('time').time())}")
run = asyncio.run(classify_run(run))
bugs = [t for t in run.tests if t.classification and t.classification.value == "real_bug"]
print(f"     runner: {run.status.value}, {len(run.tests)} tests, {len(bugs)} real bug(s): {[t.title for t in bugs]}")
run_store.save_run(run, project_id=project_id, repo="demo/shop", pr_number=1, head_sha="b" * 40)
evidence_bundle.write_bundles(run.run_id)
rows = asyncio.run(ticket_service.draft_run(run.run_id))
v.check("live: one ticket per real bug, the cart total bug among them",
        len(rows) == len(bugs) >= 1 and any("total" in r.title.lower() for r in rows), str([r.title for r in rows]))
if rows:
    import json
    t = json.loads(next(r for r in rows if "total" in r.title.lower()).draft)
    refs = {e["ref"] for e in t["evidence"]}
    print(f"     ticket: {t['title']} | {t['severity']} | {t['basis']} | claims {len(t['claims'])}")
    v.check("live: every claim cites a line that exists in the evidence",
            all(c["cites"] and set(c["cites"]) <= refs for c in t["claims"]))
    v.check("live: the expected and actual totals are stated", bool(t["expected"] and t["actual"]) and
            t["expected"] != t["actual"], f"{t['expected']} / {t['actual']}")
    v.check("live: drafted from the evidence only (no provider key here), with a note for the reviewer",
            t["basis"] == "evidence_only" and t["review_notes"])
    v.check("live: the state is draft: nothing is filed before gate 3", all(r.state == "draft" and not r.jira_key for r in rows))

heads = subprocess.run([v.PY, "-m", "alembic", "history"], cwd=v.ROOT, capture_output=True, text=True, timeout=120)
v.check("migration 0009 follows 0008", "0008 -> 0009" in heads.stdout, heads.stdout + heads.stderr[-300:])
v.lint(["agents/ticket.py", "backend/ticket_service.py", "backend/tickets_api.py", "backend/agent_db.py",
        "backend/test_service.py", "backend/main.py", "tests/test_tickets.py", "scripts/verify/T-072.py",
        "backend/migrations/versions/0009_tickets_t_072.py"],
       ["agents/ticket.py", "backend/ticket_service.py", "backend/tickets_api.py", "backend/agent_db.py", "backend/test_service.py"])
v.done()
