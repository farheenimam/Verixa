"""T-041 Playwright runner (subprocess, timeout), against the local Demo Shop (T-018).

TESTING.md: "run a known pass, known fail, and an undeployed endpoint". Asserts:
  1. tests/test_playwright_runner.py (10): staging addresses allowed, production-looking ones refused (the top-level
     domain never counts); a spec failing the Test Library checks, a spec name with a path, no specs, and a run id or
     environment that would leave the evidence folder are refused; an earlier run's evidence is never overwritten;
     Playwright's JSON report is read into results, colour codes removed, files outside the run folder never read.
  2. Known pass: the shop's 7 specs pass; every test has its pages, at least one screenshot, a trace and a log on disk
     under data/evidence/staging/<run id>/, and result.json there holds the same run.
  3. Known fail (SHOP_BUGS=cart_total,checkout_500): exactly the cart total and checkout tests fail, each with the
     assertion message, a stack, a screenshot on disk, and the checkout one with "answered 500" in its failed requests.
  4. Undeployed endpoint: a spec opening a page the shop does not have fails, and its log records the 404 and the URL.
     A page with a console error, an uncaught page error and a request to a closed port has all three in its log.
  5. Timeout: a hanging spec is stopped at the run limit (run status timed_out), within seconds of it, and no
     browser process from it is left running.
  6. Negatives: a production address is refused with no browser started; the spec process cannot see the app's
     environment (a secret set in the parent is undefined inside the test).
  7. Headed: one test run with the browser shown (Farheen's choice: per-run option, one headed check) passes.
  8. ruff and mypy are clean on the runner.
"""
import json, os, re, socket, subprocess, sys, time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.playwright_runner import EVIDENCE_ROOT, RunStatus, TestStatus, run_playwright  # noqa: E402

py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
SPECS = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "staging" / "tests" / "playwright").glob("*.spec.ts")}
HEAD = "import { test, expect } from '@playwright/test';\n"
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def start(bugs: str = "") -> tuple[subprocess.Popen, str]:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([py, "-m", "uvicorn", "app:app", "--app-dir", str(ROOT / "staging" / "shop"), "--port", str(port)],
                            env={**os.environ, "SHOP_BUGS": bugs}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            if httpx.get(base + "/api/health", timeout=1).status_code == 200:
                return proc, base
        except httpx.HTTPError:
            time.sleep(0.5)
    proc.kill()
    raise SystemExit("FAIL the demo shop did not start")


def run_id(name: str) -> str:
    return f"verify-{name}-{int(time.time())}"


def on_disk(run_dir: Path, rel: str | None) -> bool:
    return bool(rel) and (run_dir / rel).is_file()


def chromes() -> set[str]:
    """PIDs of headless Chromium processes Playwright started (its own build lives under ms-playwright)."""
    if sys.platform != "win32":
        out = subprocess.run(["ps", "-eo", "pid,args"], capture_output=True, text=True).stdout
        return {line.split()[0] for line in out.splitlines() if "ms-playwright" in line}
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like '*ms-playwright*' } | ForEach-Object { $_.ProcessId }"],
                         capture_output=True, text=True).stdout
    return set(out.split())


r = subprocess.run([py, "-m", "unittest", "-v", "tests.test_playwright_runner"], cwd=ROOT, capture_output=True, text=True, timeout=300)
ran = re.search(r"Ran (\d+) tests", r.stderr)
check("unit: staging-only targets, refusals, report reading (10 tests)",
      r.returncode == 0 and ran is not None and int(ran.group(1)) == 10, r.stderr[-600:])

# ---------- 2. known pass ----------
proc, base = start()
try:
    run = run_playwright(SPECS, base, run_id=run_id("pass"))
    run_dir = Path(run.evidence_dir)
    check("known pass: all 7 shop tests pass", run.status == RunStatus.completed and run.count(TestStatus.passed) == 7
          and len(run.tests) == 7, f"{run.status} {run.reason} {[t.status.value for t in run.tests]}")
    check("evidence is kept under data/evidence/staging/<run id>/",
          run_dir.resolve() == (EVIDENCE_ROOT / "staging" / run.run_id).resolve())
    missing = [t.title for t in run.tests if not (t.navigations and t.screenshots and all(on_disk(run_dir, s) for s in t.screenshots)
                                                    and on_disk(run_dir, t.trace) and on_disk(run_dir, t.log) and t.started_at)]
    check("every test has its pages, screenshots, a trace and a log on disk", not missing, str(missing))
    saved = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    check("result.json holds the same run", saved["run_id"] == run.run_id and len(saved["tests"]) == 7 and saved["finished_at"])

    # ---------- 4. undeployed endpoint ----------
    spec = HEAD + "test('opens the coupons page', async ({ page }) => {\n  await page.goto('/coupons');\n" \
                  "  await expect(page.getByRole('heading', { name: 'Coupons' })).toBeVisible({ timeout: 3000 });\n});\n"
    run = run_playwright({"coupons.spec.ts": spec}, base, run_id=run_id("undeployed"))
    [t] = run.tests or [None]
    check("undeployed endpoint: the test fails and its log records the 404 and the URL",
          t is not None and t.status == TestStatus.failed and any("/coupons answered 404" in f for f in t.failed_requests)
          and t.url == base + "/coupons", str(t and (t.status, t.failed_requests, t.url)))

    spec = HEAD + "test('a broken page', async ({ page }) => {\n  await page.goto('/');\n" \
                  "  await page.evaluate(() => { console.error('cart widget broke'); setTimeout(() => { throw new Error('widget crashed'); });" \
                  " fetch('http://127.0.0.1:9/x').catch(() => {}); });\n  await page.waitForTimeout(1500);\n});\n"
    run = run_playwright({"broken.spec.ts": spec}, base, run_id=run_id("broken"))
    [t] = run.tests or [None]
    check("a console error, a page error and a failed request are all in the test's log",
          t is not None and any("cart widget broke" in c for c in t.console) and any("widget crashed" in e for e in t.page_errors)
          and any("127.0.0.1:9/x" in f and "failed" in f for f in t.failed_requests), str(t and (t.console, t.page_errors, t.failed_requests)))

    # ---------- 6. negatives ----------
    os.environ["VERIXA_PROBE_SECRET"] = "must-not-leak"
    spec = HEAD + "test('cannot see the app environment', async () => {\n" \
                  "  expect(process.env.VERIXA_PROBE_SECRET).toBeUndefined();\n});\n"
    run = run_playwright({"env.spec.ts": spec}, base, run_id=run_id("env"))
    check("negative: the spec process cannot see the app's environment",
          run.count(TestStatus.passed) == 1, str([(t.status, t.error) for t in run.tests]))
    run = run_playwright(SPECS, "https://shop.example.com", run_id=run_id("prod"))
    check("negative: a production address is refused and nothing runs",
          run.status == RunStatus.refused and not run.tests and os.listdir(run.evidence_dir) == ["result.json"], str(run.reason))

    # ---------- 7. headed ----------
    one = {"navigation.spec.ts": SPECS["navigation.spec.ts"]}
    run = run_playwright(one, base, run_id=run_id("headed"), headed=True)
    check("headed: the navigation tests pass with the browser shown", run.headed and run.count(TestStatus.passed) == 3,
          f"{run.status} {run.reason} {[(t.status.value, t.error) for t in run.tests]}")

    # ---------- 5. timeout ----------
    before = chromes()
    spec = HEAD + "test('waits forever', async ({ page }) => {\n  await page.goto('/');\n  await page.waitForTimeout(600000);\n});\n"
    started = time.time()
    run = run_playwright({"hang.spec.ts": spec}, base, run_id=run_id("timeout"), timeout_s=25, test_timeout_ms=900_000)
    took = time.time() - started
    time.sleep(2)
    left = chromes() - before
    check("timeout: a hanging run is stopped at its limit and marked timed_out",
          run.status == RunStatus.timed_out and 25 <= took < 45, f"{run.status} {took:.1f}s")
    check("timeout: no browser process from it is left running", not left, str(left))
finally:
    proc.kill()

# ---------- 3. known fail ----------
proc, base = start("cart_total,checkout_500")
try:
    run = run_playwright(SPECS, base, run_id=run_id("fail"))
    run_dir = Path(run.evidence_dir)
    failed = {t.title: t for t in run.tests if t.status == TestStatus.failed}
    check("known fail: exactly the cart total and checkout tests fail, the other 5 pass",
          sorted(failed) == ["checkout places an order and empties the cart", "the cart total counts every item and its quantity"]
          and run.count(TestStatus.passed) == 5, str(sorted(failed)))
    check("each failure has its assertion message, stack and a screenshot on disk",
          all(t.error and "expect(" in t.error and t.stack and any(on_disk(run_dir, s) for s in t.screenshots) for t in failed.values()))
    co = failed.get("checkout places an order and empties the cart")
    check("the checkout failure lists the server's 500 answer", co is not None and any("answered 500" in f for f in co.failed_requests),
          str(co and co.failed_requests))
finally:
    proc.kill()

# ---------- 8. lint and types ----------
r = subprocess.run([py, "-m", "ruff", "check", "backend/playwright_runner.py", "tests/test_playwright_runner.py", "scripts/verify/T-041.py"],
                   cwd=ROOT, capture_output=True, text=True)
check("ruff is clean", r.returncode == 0, r.stdout[-300:])
r = subprocess.run([py, "-m", "mypy", "backend/playwright_runner.py"], cwd=ROOT, capture_output=True, text=True, timeout=600)
check("mypy is clean on the runner", r.returncode == 0, r.stdout[-300:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
