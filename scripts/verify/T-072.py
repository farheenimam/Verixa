"""T-072 Ticket schema and draft (KIRO.md "Every claim in a ticket cites a log line or artifact"; TESTING.md D5).

Asserts (offline, models faked):
  1. tests/test_ticket_agent.py: the strict schema (summary, description, severity, labels), retry with feedback (cap
     3, D-005), a split or unavailable judgment goes to a person with the draft kept, no model answering goes to a
     person, every task the report flow asks has a model chain; the data cannot close its prompt block.
  2. tests/test_ticket_service.py DraftAllTests: after a run, each real_bug gets a ticket draft row, an uncertain root
     cause or a failure still gets a row for a person, a run with no real bug gets none.
  3. Secrets: a key planted in the root cause and the bundle never reaches the ticket prompt.
  4. Negative: only real bugs get a draft; a timeout, a deployment_pending and a passing test get none.
Asserts (live, the report and ticket chains + their judgment calls, free tier):
  5. For a cart-total bug bundle, the Report Agent's root cause becomes a schema-valid ticket whose description cites
     only references that exist in the bundle and names the wrong total.
  6. ruff and mypy are clean. Nothing here writes to Neon.
"""
import asyncio, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _p in (".venv/Scripts/python.exe", ".venv/bin/python"):  # run.py uses the system python; the app needs .venv
    _venv = os.path.join(ROOT, _p)
    if os.path.exists(_venv) and os.path.normcase(os.path.abspath(sys.executable)) != os.path.normcase(_venv):
        sys.exit(subprocess.run([_venv, os.path.abspath(__file__)]).returncode)
sys.path.insert(0, ROOT)
os.chdir(ROOT)
os.environ.update({"AGENT_TRACE_CONSOLE": "0"})
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def unit(*mods: str) -> tuple[bool, str, int]:
    r = subprocess.run([sys.executable, "-m", "unittest", *mods], cwd=ROOT, capture_output=True, text=True, timeout=900)
    ran = re.search(r"Ran (\d+) tests?\b", r.stderr)
    return r.returncode == 0, r.stderr[-800:], int(ran.group(1)) if ran else 0


ok, out, n = unit("tests.test_ticket_agent")
check(f"ticket agent: schema, retry cap 3, split/unavailable -> person, model chains, closed prompt block ({n} tests)",
      ok and n >= 28, out)
ok, out, n = unit("tests.test_ticket_service.DraftAllTests")
check(f"after a run each real bug gets a draft row; uncertain or failed -> a row for a person ({n} tests)", ok and n >= 5, out)

import backend  # noqa: E402,F401  (loads .env, as the app does)
from agents.report import root_cause  # noqa: E402
from agents.ticket import Status, TicketDraft, draft_ticket, user_prompt  # noqa: E402

KEY = "gsk_" + "Vf9QeR2mXk7LpT4sWz8NcB1yHd6JuA3oGi5Ke0Mn"
BUNDLE = {
    "run_id": "verify-t072", "kind": "playwright", "repo": "demo/shop", "pr_number": None, "test_id": "checkout.spec.ts:24",
    "title": "the cart total counts every item and its quantity", "file": "checkout.spec.ts", "line": 24,
    "note": "rule assertion: Error: expect(locator).toHaveText(expected) failed", "attempts": 1,
    "lines": [
        {"ref": "error:1", "source": "error", "text": "Error: expect(locator).toHaveText(expected) Expected: \"Total: $13.50\" "
                                                      "Received: \"Total: $9.00\" at checkout.spec.ts:31"},
        {"ref": "network:1", "source": "network", "text": "POST http://localhost:8030/api/cart -> 200 (fetch, 5 ms)"},
        {"ref": "network:2", "source": "network", "text": "GET http://localhost:8030/api/cart -> 200 (fetch, 3 ms) body: "
                                                          "{\"items\":[{\"sku\":\"notebook\",\"price\":4.5,\"qty\":2},"
                                                          "{\"sku\":\"pens\",\"price\":4.5,\"qty\":1}],\"total\":9.0}"},
        {"ref": "console:1", "source": "console", "text": f"debug: cart service token {KEY}"},
    ],
    "artifacts": [{"ref": "screenshot:1", "kind": "screenshot", "path": "t24/cart.png", "redacted": False}],
    "secrets_hidden": 0, "trimmed": False,
}

planted = {"summary": "The cart total is wrong", "hypothesis": f"The service with token {KEY} drops quantities.",
           "claims": [{"text": f"key {KEY} was used", "cites": ["console:1"]}], "confidence": "medium"}
prompt = user_prompt(planted, BUNDLE, "High")
check("secrets: a key planted in the root cause and the bundle never reaches the ticket prompt", KEY not in prompt)
check("the prompt carries the claims with their citations", "[console:1]" in prompt)

# Negative: only real bugs reach the Report and Ticket Agents (the bundler, T-064, is the gate)
ok, out, n = unit("tests.test_evidence_bundle.Bundles.test_only_real_bugs_reach_the_report_agent")
check("negative: a timeout, deployment_pending, passing or unclassified test gets no bundle, so no ticket", ok and n == 1, out)

report = asyncio.run(root_cause(BUNDLE))
rc = report.root_cause
print(f"     live report: {report.status.value} after {report.attempts} attempt(s), model {report.model}")
check("live: the Report Agent returned a root cause to draft from", rc is not None, "; ".join(report.errors))
if rc:
    t = asyncio.run(draft_ticket(rc.model_dump(), BUNDLE, "High"))
    d = t.draft
    print(f"     live ticket: {t.status.value} after {t.attempts} attempt(s), model {t.model}" +
          (f" - {d.summary}" if d else f" - {t.errors}"))
    check("live: a schema-valid ticket draft came back, approved or kept for a person", isinstance(d, TicketDraft),
          "; ".join(t.errors))
    if d:
        refs = {"error:1", "network:1", "network:2", "console:1", "screenshot:1"}
        cited = set(re.findall(r"\b[a-z_]{1,20}:\d{1,3}\b", d.description)) - {"spec.ts:24", "spec.ts:31"}
        cited = {c for c in cited if c.split(":")[0] in {"error", "network", "console", "screenshot", "trace", "page_error"}}
        check("live: the description cites at least one log line", bool(cited), d.description[:300])
        check("live: every reference the description cites exists in the bundle", cited <= refs, str(cited - refs))
        text = (d.summary + " " + d.description).lower()
        check("live: the ticket is about the wrong cart total", "total" in text and ("9" in text or "13.5" in text
                                                                                  or "quantit" in text), text[:300])
        check("live: the secret is not in the ticket", KEY not in d.summary + d.description)
        check("live: approved, or kept for a person by the judges (never silently filed)",
              t.status == Status.approved or bool(t.errors), "; ".join(t.errors))

r2 = subprocess.run([sys.executable, "-m", "ruff", "check", "."], cwd=ROOT, capture_output=True, text=True, timeout=300)
check("ruff is clean", r2.returncode == 0, (r2.stdout + r2.stderr)[-400:])
r2 = subprocess.run([sys.executable, "-m", "mypy", "agents/ticket.py", "backend/ticket_service.py"], cwd=ROOT,
                    capture_output=True, text=True, timeout=600)
check("mypy is clean on the ticket files", r2.returncode == 0, r2.stdout[-300:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
