"""T-043 deployment_pending check, with real Playwright runs against the local Demo Shop (T-018) and its commit.

TESTING.md D3: "undeployed target is deployment_pending". Asserts:
  1. tests/test_deployment_check.py (7): short and full hashes compared, a branch name is no commit; staging's commit
     read from /api/version over a real local server; no hash, no endpoint, a non-object answer, an unreachable or a
     production-looking address give unknown; a pending run starts no browser and reports every test as
     deployment_pending (skipped, never a failure, with both commits in the note); a bad spec is still refused; only
     the page the test ended on answering 404 counts (not an image, not a 500, not a 404 page it then left). The T-041 runner tests still pass.
  2. Pending (shop runs abc1234, PR head 9999999): the shop's 7 tests are reported deployment_pending, nothing runs
     (only result.json in the evidence folder), the run has no failures.
  3. Deployed (shop runs the PR head): the 7 tests run and pass; with the cart_total bug switched on the cart total
     test fails and stays a failure (negative: deployed code is never excused as pending, even with a 404 page).
  4. Unknown (shop reports no hash): a test opening a page that is not there is deployment_pending, while the
     cart total bug in the same run stays a failure; the excused test is reported as skipped, so no count of failed
     tests includes it.
"""
import os, re, socket, subprocess, sys, time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.deployment_check import run_against_staging  # noqa: E402
from backend.playwright_runner import Classification, Deployment, TestStatus  # noqa: E402

py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
SPECS = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "staging" / "tests" / "playwright").glob("*.spec.ts")}
COUPONS = ("import { test, expect } from '@playwright/test';\ntest('opens the coupons page', async ({ page }) => {\n"
           "  await page.goto('/coupons');\n  await expect(page.getByRole('heading', { name: 'Coupons' })).toBeVisible({ timeout: 3000 });\n});\n")
CART = "the cart total counts every item and its quantity"
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def start(commit: str, bugs: str = "") -> tuple[subprocess.Popen, str]:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([py, "-m", "uvicorn", "app:app", "--app-dir", str(ROOT / "staging" / "shop"), "--port", str(port)],
                            env={**os.environ, "SHOP_COMMIT": commit, "SHOP_BUGS": bugs}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            if httpx.get(base + "/api/health", timeout=1).status_code == 200:
                return proc, base
        except httpx.HTTPError:
            time.sleep(0.5)
    proc.kill()
    raise SystemExit("FAIL the demo shop did not start")


def rid(name: str) -> str:
    return f"verify43-{name}-{int(time.time())}"


r = subprocess.run([py, "-m", "unittest", "-v", "tests.test_deployment_check", "tests.test_playwright_runner"], cwd=ROOT,
                   capture_output=True, text=True, timeout=300)
ran = re.search(r"Ran (\d+) tests", r.stderr)
check("unit: commit compare and read, unknown cases, pending run, own-page 404 only + the runner's tests",
      r.returncode == 0 and ran is not None and int(ran.group(1)) >= 17, r.stderr[-600:])

# ---------- 2. pending ----------
proc, base = start("abc1234")
try:
    run = run_against_staging(SPECS, base, "9999999", run_id=rid("pending"))
    check("pending: every shop test is deployment_pending and skipped, none a failure",
          run.deployment == Deployment.pending and run.staging_commit == "abc1234" and len(run.tests) == 7
          and all(t.status == TestStatus.skipped and t.classification == Classification.deployment_pending for t in run.tests)
          and run.failures() == [], f"{run.deployment} {[(t.status, t.classification) for t in run.tests]}")
    check("pending: no browser ran (only result.json in the evidence folder)", os.listdir(run.evidence_dir) == ["result.json"])

    # ---------- 3. deployed ----------
    run = run_against_staging(SPECS, base, "abc1234" + "0" * 33, run_id=rid("deployed"))
    check("deployed: the 7 tests run and pass", run.deployment == Deployment.deployed and run.count(TestStatus.passed) == 7,
          f"{run.deployment} {run.status} {run.reason}")
finally:
    proc.kill()

proc, base = start("abc1234", "cart_total")
try:
    run = run_against_staging({**SPECS, "coupons.spec.ts": COUPONS}, base, "abc1234", run_id=rid("deployed-bug"))
    failed = sorted(t.title for t in run.failures())
    check("negative: deployed code is never excused: the cart bug and the missing page both stay failures",
          run.deployment == Deployment.deployed and failed == ["opens the coupons page", CART]
          and all(t.classification is None for t in run.tests), str(failed))
finally:
    proc.kill()

# ---------- 4. unknown ----------
proc, base = start("local", "cart_total")
try:
    run = run_against_staging({**SPECS, "coupons.spec.ts": COUPONS}, base, "abc1234", run_id=rid("unknown"))
    by = {t.title: t for t in run.tests}
    coupons = by.get("opens the coupons page")
    check("unknown: the test opening a page that is not there is deployment_pending, with why",
          run.deployment == Deployment.unknown and run.staging_commit is None and coupons is not None
          and coupons.classification == Classification.deployment_pending and coupons.status == TestStatus.skipped
          and "answered 404" in (coupons.note or "") and run.count(TestStatus.failed) == 1,
          str(coupons and (coupons.classification, coupons.note)))
    check("unknown: the cart total bug in the same run stays a failure",
          [t.title for t in run.failures()] == [CART], str([t.title for t in run.failures()]))
finally:
    proc.kill()

r = subprocess.run([py, "-m", "ruff", "check", "backend/deployment_check.py", "backend/playwright_runner.py",
                    "tests/test_deployment_check.py", "scripts/verify/T-043.py"], cwd=ROOT, capture_output=True, text=True)
check("ruff is clean", r.returncode == 0, r.stdout[-300:])
r = subprocess.run([py, "-m", "mypy", "backend/deployment_check.py", "backend/playwright_runner.py"], cwd=ROOT,
                   capture_output=True, text=True, timeout=600)
check("mypy is clean", r.returncode == 0, r.stdout[-300:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
