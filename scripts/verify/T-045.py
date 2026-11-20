"""T-045 timeout retry once, with real Playwright runs against a small local staging page.

The page is served by this script on a free localhost port: /flaky is slow on its first request only (a passing
glitch), /stuck is always slow (a real failure), /ok answers at once.

Asserts:
  1. tests/test_timeout_retry.py: only files with a timeout run again, evidence paths point into retry/1/, the first
     try is kept, a second timeout is real_bug, another failure goes through the rules, never a third run, nothing to
     retry runs nothing (negative), a retry that did not run the test says so.
  2. Real run -> classify_run -> retry_timeouts:
     - /flaky first times out and is classified timeout, then passes on the retry: passed, attempts 2, not a failure
     - /stuck times out twice: real_bug, "timed out on both tries", attempts 2, both attempts' screenshots exist
     - the failed assertion is real_bug at once and is not run again (negative: only timeouts are retried)
     - the passing test is not run again; the retry ran only the spec file with timeouts
  3. result.json holds the final state; ruff and mypy are clean.
"""
import asyncio, json, socket, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.failure_classifier import classify_run  # noqa: E402
from backend.playwright_runner import Classification, TestStatus, run_playwright  # noqa: E402
from backend.timeout_retry import retry_timeouts  # noqa: E402

py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
fails: list[str] = []
hits: dict[str, int] = {}


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?")[0]
        hits[path] = hits.get(path, 0) + 1
        if path == "/stuck" or (path == "/flaky" and hits[path] == 1):
            time.sleep(6)  # longer than the test's 2 s wait
        body = f"<!doctype html><title>{path}</title><h1>Ready {path}</h1><p id='total'>$10.00</p>".encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass  # the browser gave up waiting

    def log_message(self, *args):
        pass


r = subprocess.run([py, "-m", "unittest", "tests.test_timeout_retry", "-v"], cwd=ROOT, capture_output=True, text=True, timeout=300)
print(r.stderr[-1200:])
check("tests/test_timeout_retry.py passes", r.returncode == 0, r.stderr[-400:])

with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
server = ThreadingHTTPServer(("127.0.0.1", port), Page)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{port}"
SPECS = {
    "slow.spec.ts": ("import { test, expect } from '@playwright/test';\n"
                     "test('opens a page that was slow once', async ({ page }) => {\n"
                     "  await page.goto('/flaky', { timeout: 2000 });\n"
                     "  await expect(page.getByRole('heading', { name: 'Ready /flaky' })).toBeVisible();\n});\n"
                     "test('opens a page that is always slow', async ({ page }) => {\n"
                     "  await page.goto('/stuck', { timeout: 2000 });\n});\n"),
    "fast.spec.ts": ("import { test, expect } from '@playwright/test';\n"
                     "test('shows the total', async ({ page }) => {\n"
                     "  await page.goto('/ok');\n  await expect(page.locator('#total')).toHaveText('$10.00');\n});\n"
                     "test('total is wrong on purpose', async ({ page }) => {\n"
                     "  await page.goto('/ok');\n  await expect(page.locator('#total')).toHaveText('$12.00', { timeout: 1000 });\n});\n"),
}
try:
    run = run_playwright(SPECS, base, run_id=f"t045-{int(time.time())}")
    first = {t.title: (t.status, t.classification) for t in run.tests}
    run = asyncio.run(classify_run(run))
    classes = {t.title: t.classification for t in run.tests}
    print("  first try:", {k: v[0].value for k, v in first.items()})
    check("first try: both slow tests are classified timeout",
          classes.get("opens a page that was slow once") == Classification.timeout
          and classes.get("opens a page that is always slow") == Classification.timeout, str(classes))
    check("first try: the wrong total is real_bug", classes.get("total is wrong on purpose") == Classification.real_bug)
    before = dict(hits)
    run = asyncio.run(retry_timeouts(run, SPECS))
    t = {x.title: x for x in run.tests}
    for x in run.tests:
        print(f"  {x.title}: {x.status.value} {x.classification.value if x.classification else '-'} "
              f"attempts={x.attempts} note={x.note}")
    flaky, stuck = t["opens a page that was slow once"], t["opens a page that is always slow"]
    check("the once-slow test passes on the retry and is not a failure",
          flaky.status == TestStatus.passed and flaky.classification is None and flaky.attempts == 2 and flaky not in run.failures())
    check("its first try is kept as timed out", flaky.first_try is not None and flaky.first_try.classification == Classification.timeout)
    check("the always-slow test is real_bug after timing out twice",
          stuck.classification == Classification.real_bug and stuck.attempts == 2
          and (stuck.note or "").startswith("timed out on both tries"), str(stuck.note))
    run_dir = Path(run.evidence_dir)
    check("evidence of both attempts exists",
          bool(stuck.screenshots) and all((run_dir / p).is_file() for p in stuck.screenshots)
          and all(p.startswith("retry/1/") for p in stuck.screenshots)
          and stuck.first_try is not None and all((run_dir / p).is_file() for p in stuck.first_try.screenshots),
          f"{stuck.screenshots} {stuck.first_try.screenshots if stuck.first_try else None}")
    wrong, shown = t["total is wrong on purpose"], t["shows the total"]
    check("the real bug and the passing test are not run again",
          wrong.attempts == 1 and shown.attempts == 1 and hits.get("/ok", 0) == before.get("/ok", 0),
          f"/ok hits {before.get('/ok')} -> {hits.get('/ok')}")
    check("the retry reran the slow spec only once", hits.get("/stuck") == 2 and hits.get("/flaky") == 2, str(hits))
    saved = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    check("result.json holds the final state",
          {x["title"]: x["attempts"] for x in saved["tests"]}["opens a page that is always slow"] == 2)
    check("only real bugs remain as failures", sorted(x.title for x in run.failures())
          == ["opens a page that is always slow", "total is wrong on purpose"], str([x.title for x in run.failures()]))
finally:
    server.shutdown()

files = ["backend/timeout_retry.py", "backend/playwright_runner.py"]
r = subprocess.run([py, "-m", "ruff", "check", *files, "tests/test_timeout_retry.py", "scripts/verify/T-045.py"],
                   cwd=ROOT, capture_output=True, text=True, timeout=120)
check("ruff is clean", r.returncode == 0, r.stdout[-300:])
r = subprocess.run([py, "-m", "mypy", *files], cwd=ROOT, capture_output=True, text=True, timeout=900)
check("mypy is clean", r.returncode == 0, r.stdout[-300:])

print("\nRESULT:", "PASS" if not fails else f"FAIL ({len(fails)}): {fails}")
sys.exit(1 if fails else 0)
