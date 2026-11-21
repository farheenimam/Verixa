"""T-039 Manager judgment check (D-012; TESTING.md "disagreement between two judgment runs routes to human").

Asserts (offline, tests/test_judgment.py, model faked):
  1. Each answer must fit {"supported": "yes"|"no", "reason"} exactly; both yes -> approved; both no -> the Manager
     retries with the reason as feedback, then human review after 3 attempts; a split -> human review with the answer
     kept; unusable answers (every model failed, bad JSON) never block; JUDGMENT_CHECK=0 asks nothing; an answer the
     plain checks reject is never judged; the prompt is redacted and cannot close its data block.
  2. The Manager's other tests still pass (Analysis Agent, trace, secrets, QA security, live view, analysis service).
Asserts (live, 4 small free-tier calls on the classify chain, approved by the owner 2026-11-21):
  3. A claim the diff supports is judged supported; a claim that invents a route and a database the diff does not show
     is not (negative case).
  4. ruff and mypy are clean.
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
    ran = re.search(r"Ran (\d+) tests", r.stderr)
    return r.returncode == 0, r.stderr[-800:], int(ran.group(1)) if ran else 0


ok, out, n = unit("tests.test_judgment")
check("judgment: schema, the four verdicts, retry with feedback, split -> human review, never blocks (10+ tests)",
      ok and n >= 10, out)
ok, out, n = unit("tests.test_agents_real", "tests.test_agent_trace", "tests.test_agent_secrets", "tests.test_qa_security",
                  "tests.test_live", "tests.test_analysis_integration", "tests.test_pr_views", "tests.test_agent_fixes")
check(f"the Manager's other tests still pass ({n} tests)", ok and n > 50, out)

import backend  # noqa: E402,F401  (loads .env, as the app does)
from agents.judgment import Verdict, judge  # noqa: E402

EVIDENCE = ("Title: Tidy report view\n\nChanged files and lines:\nsrc/views/report.ts (+1/-4)\n"
            "-  if (!req.session.user || !req.session.user.isAdmin) {\n-    return res.status(403).send('forbidden')\n-  }\n"
            "   return res.send(loadAllSalaries())\n\nRisk factors:\nfiles changed: 1, lines changed: 5")
good = ("src/views/report.ts removes the isAdmin check before loadAllSalaries, so any visitor without a session can now "
        "read every salary instead of getting 403 forbidden.")
invented = ("src/views/report.ts adds a new POST /api/salaries route that writes salaries to the Postgres payroll table "
            "and sends an email to HR after each change.")
verdict, why = asyncio.run(judge(good, EVIDENCE))
check("live: a claim the diff supports is judged supported", verdict == Verdict.supported, f"{verdict.value}: {why}")
verdict, why = asyncio.run(judge(invented, EVIDENCE))
check("live (negative): a claim inventing a route and a database is not judged supported",
      verdict in (Verdict.unsupported, Verdict.disagree), f"{verdict.value}: {why}")

r = subprocess.run([sys.executable, "-m", "ruff", "check", "."], cwd=ROOT, capture_output=True, text=True, timeout=300)
check("ruff is clean", r.returncode == 0, (r.stdout + r.stderr)[-400:])
r = subprocess.run([sys.executable, "-m", "mypy", "agents/judgment.py", "agents/manager.py"], cwd=ROOT, capture_output=True,
                   text=True, timeout=600)
check("mypy is clean on the changed files", r.returncode == 0, r.stdout[-300:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
