"""T-083 Analysis speed and Overview clarity.

Asserts:
  1. tests/test_speed_overview.py (unittest): loading the agents runs in a worker thread, so the event loop keeps
     turning while it loads (the first analysis after a start used to freeze the whole server); the server warms the
     agents up in a background thread; the ADK session store on Neon has a small pool (2 + 3 overflow) recycled after
     4 minutes, before Neon's 5-minute idle suspend.
     Negatives: loading on the loop would stop the ticker; a failed warm-up is logged, never raised; the store is no
     longer NullPool.
  2. Neon, read-only (SELECT 1 only, nothing written): a reused pooled connection answers faster than a new connection
     each time, which is what the session store did for every read and write.
  3. tests/e2e/speed_overview.spec.ts (Playwright, real app): the step-by-step log is on the Pull Requests page only;
     an Overview row says in words what the run is doing (as a status) and, once it ends, why it needs review or
     failed; a stage with nothing to look up is a grey dash, a step that went wrong a red cross with its message, the
     steps that worked stay green. Negatives: a scored row has no note; one model not answering while the next one does
     is not a failed step; a finished run with no saved steps shows every stage grey, never "waiting".
  4. The earlier browser tests still pass (agents, with the live steps now read on the Pull Requests page; branches
     and defect history; refinements; Pull Requests; UI; layout; views), ruff is clean, the frontend
     builds, and the T-099, T-096 and analysis service unit tests still pass. mypy runs in CI.
"""
import os, re, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
E2E = os.path.join(ROOT, "tests", "e2e")
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


py = next((os.path.join(ROOT, p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if os.path.exists(os.path.join(ROOT, p))), sys.executable)


def unit(*modules: str) -> tuple[bool, str]:
    r = subprocess.run([py, "-m", "unittest", *modules], cwd=ROOT, capture_output=True, text=True, timeout=900)
    return r.returncode == 0 and (r.stderr or "").strip().endswith("OK"), (r.stderr or "")[-600:]


ok, out = unit("-v", "tests.test_speed_overview")
ran = re.search(r"Ran (\d+) tests", out)
check("backend: agents load off the event loop, warm-up at start, pooled Neon session store, idle connections replaced (6 tests)",
      ok and ran is not None and int(ran.group(1)) == 6, out)
ok, out = unit("tests.test_branches_history", "tests.test_pull_requests", "tests.test_analysis_integration")
check("backend: the T-099, T-096 and analysis service tests still pass", ok, out)

# mypy runs in CI on every push (T-019); here it can take longer than the runner's 15 minutes on a low-memory machine
r = subprocess.run([py, "-m", "ruff", "check", "."], cwd=ROOT, capture_output=True, text=True, timeout=300)
check("ruff is clean", r.returncode == 0, (r.stdout + r.stderr)[-400:])

# read-only: SELECT 1 over a new connection each time (the old store) and over one pooled connection (the new store)
probe = r'''
import asyncio, time
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from agents import runner
from backend.settings import settings
pooled = runner.session_service(settings.database_url).db_engine
from sqlalchemy.engine import make_url
ssl = make_url(settings.database_url).query.get("sslmode")  # the same SSL mode the store uses (agents/runner.py)
fresh = create_async_engine(pooled.url, poolclass=NullPool, connect_args={"statement_cache_size": 0, **({"ssl": ssl} if ssl else {})})
async def timed(engine):
    out = []
    for _ in range(3):
        t = time.perf_counter()
        async with engine.connect() as c:
            await c.execute(text("select 1"))
        out.append(time.perf_counter() - t)
    await engine.dispose()
    return out
async def main():
    a, b = await timed(fresh), await timed(pooled)
    print("fresh", " ".join(f"{x:.2f}" for x in a))
    print("pooled", " ".join(f"{x:.2f}" for x in b))
asyncio.run(main())
'''
r = subprocess.run([py, "-c", probe], cwd=ROOT, capture_output=True, text=True, timeout=180)
times = {line.split()[0]: [float(x) for x in line.split()[1:]] for line in r.stdout.splitlines() if line.split()[:1] in (["fresh"], ["pooled"])}
print("     " + " | ".join(f"{k}: {v}" for k, v in times.items()))
fresh_reuse, pooled_reuse = (min(times.get("fresh", [0])[1:] or [0]), max(times.get("pooled", [99])[1:] or [99]))
check("Neon (read-only): a reused pooled connection answers faster than a new connection each time",
      len(times) == 2 and pooled_reuse < fresh_reuse, (r.stdout + r.stderr)[-400:])

npm, npx = shutil.which("npm"), shutil.which("npx")
r = subprocess.run([npm, "run", "build"], cwd=os.path.join(ROOT, "frontend"), capture_output=True, text=True, timeout=600)
check("frontend type-checks and builds (tsc && vite build)", r.returncode == 0, (r.stdout + r.stderr)[-300:])

# one project at a time: they share the seeded server's data
for project, label in (("overview", "log on Pull Requests only, Overview status and error, grey and red stages (speed_overview.spec.ts)"),
                       ("controlled", "agent browser tests, live steps read on the Pull Requests page (agents.spec.ts)"),
                       ("branches", "defect history and branch filter still pass (branches_history.spec.ts)"),
                       ("refine", "tab indicator and live layout still pass (refinements.spec.ts)"),
                       ("prs", "Pull Requests section still passes (pull_requests.spec.ts)"),
                       ("ui", "UI consistency still passes (ui_consistency.spec.ts)"),
                       ("layout", "page layout still passes (risk_layout.spec.ts)"),
                       ("views", "graph and live views still pass (risk_views.spec.ts)")):
    # risk_charts.spec.ts (about 4 minutes) is left out: T-083 does not touch the charts, and the runner allows 15 minutes
    r = subprocess.run([npx, "playwright", "test", f"--project={project}", "--reporter=line"], cwd=E2E,
                       capture_output=True, text=True, timeout=1200)
    out = r.stdout + r.stderr
    print("     " + " | ".join(line.strip() for line in out.splitlines() if re.search(r"\d+ (passed|failed|flaky|skipped)", line))[:300])
    check(label, r.returncode == 0 and re.search(r"(\d+) passed", out) is not None and not re.search(r"^\s*\d+ failed", out, re.M), out[-500:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
