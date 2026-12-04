"""T-074 Ticket approval, backend and UI (gate 3; TESTING.md D5 "nothing filed without approval, Jira key stored").

Asserts:
  1. tests/test_ticket_service.py TicketGate3ApiTests (API, SQLite): list and one draft, filtered by pull request;
     approve files to Jira and stores the key; approving twice files once; a Jira error is filing_failed and 502;
     reject stores the reason and never calls Jira. Negatives: another account sees none; signed out is 401.
  2. In a real browser (tests/e2e/gate3_check.js) on the real app, with Jira replaced by a recorder: two drafts wait
     with their cited claims; nothing is filed before a press; reject needs a reason and is never filed; approve files
     exactly that ticket, in the connected project, with its evidence, and its key is stored after a reload.
     Negatives: a reject without a reason is refused; approving a filed ticket again files nothing; signed out, 401.
  3. ruff, mypy and the frontend type check are clean.
"""
import os, re, subprocess, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _p in (".venv/Scripts/python.exe", ".venv/bin/python"):
    _venv = os.path.join(ROOT, _p)
    if os.path.exists(_venv) and os.path.normcase(os.path.abspath(sys.executable)) != os.path.normcase(_venv):
        sys.exit(subprocess.run([_venv, os.path.abspath(__file__)]).returncode)
os.chdir(ROOT)
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


r = subprocess.run([sys.executable, "-m", "unittest", "tests.test_ticket_service.TicketGate3ApiTests"], cwd=ROOT,
                   capture_output=True, text=True, timeout=900)
ran = re.search(r"Ran (\d+) tests?\b", r.stderr)
n = int(ran.group(1)) if ran else 0
check(f"gate 3 API: list, approve stores the Jira key, once only, Jira error kept, reject never files, owner only, "
      f"signed out 401 ({n} tests)", r.returncode == 0 and n >= 12, r.stderr[-600:])

server = subprocess.Popen([sys.executable, os.path.join(ROOT, "scripts", "showcase_server.py")], cwd=ROOT,
                          env={**os.environ, "SHOWCASE_FAKE_JIRA": "1"}, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
try:
    for _ in range(90):
        try:
            urllib.request.urlopen("http://localhost:8013/login", timeout=2)
            break
        except OSError:
            time.sleep(1)
    e2e = os.path.join(ROOT, "tests", "e2e")
    b = subprocess.run(["node", os.path.join(e2e, "gate3_check.js")], cwd=e2e, capture_output=True, text=True, timeout=300)
    print(b.stdout.rstrip())
    check("gate 3 in a real browser: every check above passed", b.returncode == 0, (b.stdout + b.stderr)[-600:])
finally:
    server.terminate()
    server.wait(timeout=20)

r2 = subprocess.run([sys.executable, "-m", "ruff", "check", "."], cwd=ROOT, capture_output=True, text=True, timeout=300)
check("ruff is clean", r2.returncode == 0, (r2.stdout + r2.stderr)[-400:])
r2 = subprocess.run([sys.executable, "-m", "mypy", "backend/runs_api.py", "backend/ticket_service.py"], cwd=ROOT,
                    capture_output=True, text=True, timeout=600)
check("mypy is clean on the gate 3 backend", r2.returncode == 0, r2.stdout[-300:])
npm = "npm.cmd" if os.name == "nt" else "npm"
r2 = subprocess.run([npm, "run", "typecheck"], cwd=os.path.join(ROOT, "frontend"), capture_output=True, text=True, timeout=300)
check("frontend type check is clean", r2.returncode == 0, (r2.stdout + r2.stderr)[-400:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
