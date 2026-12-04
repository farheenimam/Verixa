"""T-040 Test selection from risk output (accuracy first: a missed bug costs more than a minute of tests).

Asserts:
  1. tests/test_test_selection.py on the real spec files of both staging apps: High or unscored runs the full
     regression suite; a Low coupon change runs checkout and cart but not the landing page; a Medium login change runs
     every spec that signs in; an unrecognised change runs everything; selection never returns nothing.
  2. The Run Now flow still passes (tests/test_run_now.py), and a run reads the risk at the tested commit: a label that
     is not "scored" counts as no label (negative: a pull request waiting for a person gets the full suite).
  3. Real Playwright runs against the Demo Shop on staging (deployment check included): a Low menu change runs only
     navigation.spec.ts (3 tests, all passing); the same change at High runs all 7 tests.
  4. ruff and mypy are clean.
"""
import os, re, socket, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _p in (".venv/Scripts/python.exe", ".venv/bin/python"):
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


# the database rows below go to a throwaway SQLite file, never the database in .env (set before backend is imported)
import tempfile  # noqa: E402
_DB = os.path.join(tempfile.gettempdir(), "verixa-verify-t040.db")
if os.path.exists(_DB):
    os.remove(_DB)
os.environ["DATABASE_URL"] = "sqlite:///" + _DB.replace("\\", "/")

ok, out, n = unit("tests.test_test_selection")
check(f"selection on both staging apps' real specs: High full, Low/Medium by area, unknown full, never empty ({n} tests)",
      ok and n >= 9, out)
ok, out, n = unit("tests.test_run_now")
check(f"the Run Now flow still passes ({n} tests)", ok and n > 5, out)

import httpx  # noqa: E402

from backend.deployment_check import run_against_staging  # noqa: E402
from backend.test_selection import select  # noqa: E402

# negative: the risk is read only from a scored analysis of the tested commit
from backend.agent_db import AgentBase, RiskAssessment, dump  # noqa: E402
from backend.db import Base, Project, SessionLocal, User, engine  # noqa: E402
from backend import test_service  # noqa: E402

if engine.dialect.name == "sqlite":
    Base.metadata.create_all(engine)
    AgentBase.metadata.create_all(engine)
    with SessionLocal() as db:
        u = User(email=f"t040-{time.time_ns()}@example.com", name="T040")
        db.add(u)
        db.flush()
        p = Project(user_id=u.id, repo="t040/shop", jira_key="T", jira_name="T")
        db.add(p)
        db.flush()
        for n_, state in ((1, "scored"), (2, "needs_human_review")):
            db.add(RiskAssessment(project_id=p.id, repo=p.repo, pr_number=n_, head_sha="c" * 40, state=state,
                                  risk_label="Low", module="navigation", modules_touched=dump(["navigation"]),
                                  title="Reorder the main menu", test_areas=dump(["menu links"])))
        db.commit()
        pid = p.id
    label1, sig1 = test_service.risk_of(pid, 1, "c" * 40)
    label2, _ = test_service.risk_of(pid, 2, "c" * 40)
    label3, _ = test_service.risk_of(pid, 1, "d" * 40)
    check("a run reads the scored risk of the tested commit, with its modules, title and test areas",
          label1 == "Low" and "navigation" in sig1 and "Reorder the main menu" in sig1, f"{label1} {sig1}")
    check("negative: a pull request waiting for a person, or another commit, counts as no label (full suite)",
          label2 is None and label3 is None, f"{label2} {label3}")
else:
    check("the risk-reading check runs on the test database only", False, "DATABASE_URL is not SQLite")

STAGING = os.path.join(ROOT, "staging")
SPECS = {name: open(os.path.join(STAGING, "tests", "playwright", name), encoding="utf-8").read()
         for name in ("checkout.spec.ts", "navigation.spec.ts")}
COMMIT = "abc1234" + "0" * 33


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


port = free_port()
shop = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--app-dir", os.path.join(STAGING, "shop"),
                         "--port", str(port)], env={**os.environ, "SHOP_COMMIT": COMMIT, "SHOP_BUGS": ""},
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
base = f"http://127.0.0.1:{port}"
try:
    for _ in range(60):
        try:
            if httpx.get(base + "/api/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.5)
    signals = ["navigation", "Reorder the main menu links", "menu links reach every section"]
    for label, want_files, want_tests in (("Low", {"navigation.spec.ts"}, 3), ("High", set(SPECS), 7)):
        chosen, why = select(SPECS, label, signals)
        run = run_against_staging(chosen, base, COMMIT, run_id=f"t040-{label.lower()}-{int(time.time())}")
        ran = {t.file for t in run.tests}
        passed = sum(t.status.value == "passed" for t in run.tests)
        print(f"     {label}: {why} -> ran {len(run.tests)} test(s) in {sorted(ran)}, {passed} passed")
        check(f"real run, {label}: ran {sorted(want_files)} ({want_tests} tests), all passing on the clean shop",
              run.status.value == "completed" and ran == want_files and len(run.tests) == want_tests
              and passed == want_tests, f"{run.status.value} {run.reason} {sorted(ran)} {len(run.tests)}")
finally:
    shop.terminate()
    shop.wait(timeout=20)

r2 = subprocess.run([sys.executable, "-m", "ruff", "check", "."], cwd=ROOT, capture_output=True, text=True, timeout=300)
check("ruff is clean", r2.returncode == 0, (r2.stdout + r2.stderr)[-400:])
r2 = subprocess.run([sys.executable, "-m", "mypy", "backend/test_selection.py", "backend/test_service.py"], cwd=ROOT,
                    capture_output=True, text=True, timeout=600)
check("mypy is clean", r2.returncode == 0, r2.stdout[-300:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
