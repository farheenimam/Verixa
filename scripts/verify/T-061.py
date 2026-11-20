"""T-061 evidence storage: real runs saved to the database with paths to their evidence on disk.

Verify scripts do not write to Neon (not approved), so the runs are saved in a throwaway SQLite database built by the
real Alembic migrations; Neon is only read, to confirm migration 0006 is applied there.

Asserts:
  1. tests/test_run_store.py passes (paths outside the run folder and missing files never stored, saving again replaces).
  2. Alembic upgrade head builds test_runs, test_results and evidence; the models match the migrations (alembic check).
  3. A real Playwright run (Demo Shop, SHOP_BUGS=checkout_500), deployment-checked, classified and retried, is saved:
     one test_results row per test with its status and classification, one evidence row per file run.evidence() lists,
     every stored path opens a real file through evidence_path, nothing but paths is stored (no file contents).
  4. A real Newman run is saved as kind newman with network evidence per request.
  5. Saving the same run again leaves the same row counts. Negative: evidence_path refuses ../ paths.
  6. Neon (read only): alembic version 0006 and the three tables exist. ruff and mypy are clean.
"""
import asyncio, os, socket, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


# 6 first, before this process points at SQLite: Neon, read only
neon = subprocess.run([py, "-c", (
    "from sqlalchemy import inspect, text\nfrom backend.db import engine\n"
    "names = set(inspect(engine).get_table_names())\n"
    "with engine.connect() as c: v = c.execute(text('select version_num from alembic_version')).scalar()\n"
    "print(engine.dialect.name, v, all(t in names for t in ('test_runs', 'test_results', 'evidence')))")],
    cwd=ROOT, capture_output=True, text=True, timeout=120)
print("  neon:", neon.stdout.strip()[-60:])
check("Neon is at migration 0006 with test_runs, test_results and evidence", neon.stdout.strip().endswith("postgresql 0006 True"),
      neon.stderr[-300:])

r = subprocess.run([py, "-m", "alembic", "check"], cwd=ROOT, capture_output=True, text=True, timeout=300)  # compares only
check("Neon's schema matches the models (alembic check, read only)", "No new upgrade operations" in r.stdout + r.stderr,
      (r.stdout + r.stderr)[-300:])

db_file = Path(tempfile.mkdtemp()) / "t061.db"
os.environ["DATABASE_URL"] = "sqlite:///" + db_file.as_posix()
r = subprocess.run([py, "-m", "alembic", "upgrade", "head"], cwd=ROOT, capture_output=True, text=True, timeout=300)
check("alembic upgrade head builds the database", r.returncode == 0, r.stderr[-300:])
r = subprocess.run([py, "-m", "alembic", "check"], cwd=ROOT, capture_output=True, text=True, timeout=300)
check("the models match the migrations (alembic check)", r.returncode == 0 and "No new upgrade operations" in r.stdout + r.stderr,
      (r.stdout + r.stderr)[-300:])

import httpx  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from backend import run_store  # noqa: E402
from backend.agent_db import EvidenceRow, TestResultRow, TestRun  # noqa: E402
from backend.db import SessionLocal  # noqa: E402
from backend.deployment_check import run_against_staging  # noqa: E402
from backend.failure_classifier import classify_run  # noqa: E402
from backend.newman_runner import run_newman  # noqa: E402
from backend.timeout_retry import retry_timeouts  # noqa: E402

r = subprocess.run([py, "-m", "unittest", "tests.test_run_store", "-v"], cwd=ROOT, capture_output=True, text=True, timeout=300,
                   env={k: v for k, v in os.environ.items() if k != "DATABASE_URL"})
check("tests/test_run_store.py passes", r.returncode == 0, r.stderr[-400:])


def counts() -> tuple[int, int, int]:
    with SessionLocal() as db:
        return tuple(db.scalar(select(func.count()).select_from(m)) for m in (TestRun, TestResultRow, EvidenceRow))  # type: ignore[return-value]


with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
proc = subprocess.Popen([py, "-m", "uvicorn", "app:app", "--app-dir", str(ROOT / "staging" / "shop"), "--port", str(port)],
                        env={**os.environ, "SHOP_BUGS": "checkout_500", "SHOP_COMMIT": "local"},
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
base = f"http://127.0.0.1:{port}"
for _ in range(80):
    try:
        httpx.get(base + "/api/health", timeout=1)
        break
    except httpx.HTTPError:
        time.sleep(0.5)
try:
    specs = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "staging" / "tests" / "playwright").glob("*.spec.ts")}
    run = run_against_staging(specs, base, "local", run_id=f"t061-{int(time.time())}")
    run = asyncio.run(retry_timeouts(asyncio.run(classify_run(run)), specs))
    run_store.save_run(run, repo="ada/demo-shop", pr_number=1, head_sha="local")
    saved = run_store.load_run(run.run_id)
    check("the Playwright run is saved", saved is not None and saved["kind"] == "playwright" and saved["status"] == run.status.value)
    if saved:
        check("one result row per test with status and classification",
              [(x["title"], x["status"], x["classification"]) for x in saved["results"]]
              == [(t.title, t.status.value, t.classification.value if t.classification else None) for t in run.tests])
        stored = sorted((x["test_id"], e["kind"], e["path"]) for x in saved["results"] for e in x["evidence"])
        check("one evidence row per evidence file", stored == sorted(run.evidence()) and len(stored) >= 4 * len(run.tests),
              f"{len(stored)} rows, {len(run.evidence())} files")
        with SessionLocal() as db:
            row = db.scalar(select(TestRun).where(TestRun.run_id == run.run_id))
            assert row is not None
            opened = [run_store.evidence_path(row, p).is_file() for _, _, p in stored]
            longest = db.scalar(select(func.max(func.length(EvidenceRow.path))))
        check("every stored path opens a real file on disk", all(opened) and bool(opened))
        check("only paths are stored, never file contents", (longest or 0) < 300, str(longest))
        failed = [x for x in saved["results"] if x["classification"] == "real_bug"]
        check("the checkout bug is stored as real_bug", bool(failed), str([x["classification"] for x in saved["results"]]))
        try:
            run_store.evidence_path(row, "../../../.env")
            check("evidence_path refuses a path outside the run folder", False)
        except ValueError:
            check("evidence_path refuses a path outside the run folder", True)

    name = "demo-shop.postman_collection.json"
    nrun = asyncio.run(classify_run(run_newman(name, (ROOT / "staging" / "tests" / "postman" / name).read_text(encoding="utf-8"),
                                               base, run_id=f"t061-newman-{int(time.time())}")))
    run_store.save_run(nrun, repo="ada/demo-shop", pr_number=1)
    nsaved = run_store.load_run(nrun.run_id)
    check("the Newman run is saved as newman with network evidence per request",
          nsaved is not None and nsaved["kind"] == "newman" and len(nsaved["results"]) == len(nrun.tests)
          and all([e["kind"] for e in x["evidence"]] == ["network"] for x in nsaved["results"]))
    before = counts()
    run_store.save_run(run)
    check("saving a run again keeps the same row counts", counts() == before, f"{before} -> {counts()}")
finally:
    proc.kill()

files = ["backend/run_store.py", "backend/agent_db.py"]
r = subprocess.run([py, "-m", "ruff", "check", *files, "tests/test_run_store.py", "scripts/verify/T-061.py",
                    "backend/migrations/versions/0006_test_runs_results_evidence_t_061.py"],
                   cwd=ROOT, capture_output=True, text=True, timeout=120)
check("ruff is clean", r.returncode == 0, r.stdout[-300:])
r = subprocess.run([py, "-m", "mypy", *files], cwd=ROOT, capture_output=True, text=True, timeout=900)
check("mypy is clean", r.returncode == 0, r.stdout[-300:])

print("\nRESULT:", "PASS" if not fails else f"FAIL ({len(fails)}): {fails}")
sys.exit(1 if fails else 0)
