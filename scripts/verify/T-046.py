"""T-046 Run Now (gate 1): a tester's click is the only thing that runs tests, and it runs UI and API tests together.

Asserts:
  1. tests/test_run_now.py (unittest, SQLite): an analysis alone starts no run and leaves the pull request's ADK session
     at awaiting_run; a press writes the approvals row (gate run, who, which commit) before anything runs; the session
     resumes to running and ends results_ready; a run cut off by a restart reads interrupted.
     Negatives: not signed in -> 401; empty Test Library, no finished analysis, no STAGING_BASE_URL and a
     production-looking address -> 409 with no approval written; a second press while running -> 409; another account
     sees none of the runs; an unknown run state is refused.
  2. Migration 0007 on a throwaway SQLite database: upgrade adds approvals and test_runs.approval_id, downgrade removes them.
  3. tests/e2e/run_now.spec.ts (Playwright, real app, real runners) against the local Demo Shop with SHOP_BUGS
     cart_total,checkout_500 and no SHOP_COMMIT: nothing ran before the click; Run Now runs the Playwright specs and the
     Postman collection on staging, the button shows Running then the counts; results are saved with who pressed it;
     the undeployed /coupons page is deployment_pending, never failed. Negatives: a second press while running -> 409;
     a pull request whose analysis failed has no Run Now button.
  4. The Pull Requests section and the analysis service tests still pass, the frontend builds, ruff and mypy (new files)
     are clean. Nothing here writes to Neon (SQLite only).
"""
import os, re, shutil, socket, subprocess, sys, tempfile, time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "tests" / "e2e"
py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
fails: list[str] = []
NEW = ["backend/test_service.py", "backend/runs_api.py"]


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def unit(*modules: str) -> tuple[bool, str]:
    r = subprocess.run([py, "-m", "unittest", *modules], cwd=ROOT, capture_output=True, text=True, timeout=900)
    return r.returncode == 0 and (r.stderr or "").strip().endswith("OK"), (r.stderr or "")[-600:]


ok, out = unit("-v", "tests.test_run_now")
ran = re.search(r"Ran (\d+) tests", out)
check("backend: gate 1 recorded before running, ADK session paused and resumed, refusals write nothing (8+ tests)",
      ok and ran is not None and int(ran.group(1)) >= 8, out)
ok, out = unit("tests.test_pull_requests", "tests.test_analysis_integration", "tests.test_run_store")
check("backend: the Pull Requests, analysis service and run store tests still pass", ok, out)

# migration 0007, up and down, on its own SQLite file
db = "sqlite:///" + (Path(tempfile.mkdtemp()) / "t046.db").as_posix()
env = {**os.environ, "DATABASE_URL": db}
probe = ("import sqlalchemy as sa, os; i = sa.inspect(sa.create_engine(os.environ['DATABASE_URL']));"
         "print('approvals' in i.get_table_names(), 'approval_id' in [c['name'] for c in i.get_columns('test_runs')])")
up = subprocess.run([py, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
after_up = subprocess.run([py, "-c", probe], cwd=ROOT, env=env, capture_output=True, text=True).stdout.strip()
down = subprocess.run([py, "-m", "alembic", "downgrade", "0006"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
after_down = subprocess.run([py, "-c", probe], cwd=ROOT, env=env, capture_output=True, text=True).stdout.strip()
check("migration 0007 adds approvals and test_runs.approval_id, and its downgrade removes them",
      up.returncode == 0 and down.returncode == 0 and after_up == "True True" and after_down == "False False",
      f"{after_up} / {after_down} {up.stderr[-200:]} {down.stderr[-200:]}")

npm, npx = shutil.which("npm"), shutil.which("npx")
r = subprocess.run([npm, "run", "build"], cwd=ROOT / "frontend", capture_output=True, text=True, timeout=600)
check("frontend type-checks and builds (tsc && vite build)", r.returncode == 0, (r.stdout + r.stderr)[-300:])

with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
shop = subprocess.Popen([py, "-m", "uvicorn", "app:app", "--app-dir", str(ROOT / "staging" / "shop"), "--port", str(port)],
                        env={**{k: v for k, v in os.environ.items() if k != "SHOP_COMMIT"}, "SHOP_BUGS": "cart_total,checkout_500"},
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(80):
        try:
            httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1)
            break
        except httpx.HTTPError:
            time.sleep(0.5)
    # localhost, not 127.0.0.1: the e2e server must see a staging-looking address
    e2e_env = {**os.environ, "STAGING_BASE_URL": f"http://localhost:{port}"}
    for project, label in (("runnow", "Run Now runs UI + API on staging after the click only, deployment pending kept apart (run_now.spec.ts)"),
                           ("prs", "Pull Requests section still passes (pull_requests.spec.ts)")):
        r = subprocess.run([npx, "playwright", "test", f"--project={project}", "--reporter=line"], cwd=E2E, env=e2e_env,
                           capture_output=True, text=True, timeout=900)
        out = r.stdout + r.stderr
        print("     " + " | ".join(line.strip() for line in out.splitlines() if re.search(r"\d+ (passed|failed|flaky|skipped)", line))[:300])
        check(label, r.returncode == 0 and re.search(r"(\d+) passed", out) is not None and not re.search(r"^\s*\d+ failed", out, re.M), out[-800:])
finally:
    shop.kill()

r = subprocess.run([py, "-m", "ruff", "check", "."], cwd=ROOT, capture_output=True, text=True, timeout=300)
check("ruff is clean", r.returncode == 0, (r.stdout + r.stderr)[-400:])
r = subprocess.run([py, "-m", "mypy", *NEW], cwd=ROOT, capture_output=True, text=True, timeout=600)
check("mypy is clean on the new files", r.returncode == 0, r.stdout[-300:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
