"""T-044 failure classification, with real Playwright runs against the local Demo Shop (T-018) with its bugs on.

Asserts:
  1. tests/test_failure_classifier.py: each rule decides and cites its evidence; a 5xx beats a timeout, a 404 image is
     no server error; the model is asked only about the ambiguous test, with secrets hidden; a model answer outside
     the schema (deployment_pending, extra keys) is asked again up to 3 times (D-005), and then, or with no model,
     the test is left for a human (negative); notes saved in result.json have secrets hidden.
  2. Real run with SHOP_BUGS=cart_total,checkout_500 plus a timeout spec and an ambiguous spec:
     the cart total bug is real_bug by the assertion rule, the checkout 500 is real_bug by the server_error rule
     citing the POST, the missing button is timeout, the passing tests stay unclassified.
  3. The ambiguous test (a thrown error, no rule fits) gets a model class with "model <name>:" in its note, or, when no
     model answers (offline, no keys), no class and "needs human review": never a guessed class.
  4. With the deployment_pending rule of T-043 (staging reports no commit), the missing page stays deployment_pending
     and is not classified again.
"""
import asyncio, os, re, socket, subprocess, sys, time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.deployment_check import run_against_staging  # noqa: E402
from backend.failure_classifier import classify_run  # noqa: E402
from backend.playwright_runner import Classification, TestStatus  # noqa: E402

py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
SPECS = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "staging" / "tests" / "playwright").glob("*.spec.ts")}
EXTRA = ("import { test, expect } from '@playwright/test';\n"
         "test('presses a button that is not there', async ({ page }) => {\n"
         "  await page.goto('/');\n  await page.locator('#no-such-button').click({ timeout: 2000 });\n});\n"
         "test('meets an unexpected state', async ({ page }) => {\n"
         "  await page.goto('/');\n  throw new Error('the page was in a state the test did not plan for');\n});\n"
         "test('opens the coupons page', async ({ page }) => {\n"
         "  await page.goto('/coupons');\n  await expect(page.getByRole('heading', { name: 'Coupons' })).toBeVisible({ timeout: 3000 });\n});\n")
CART, CHECKOUT = "the cart total counts every item and its quantity", "checkout places an order and empties the cart"
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def start(commit: str, bugs: str) -> tuple[subprocess.Popen, str]:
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


r = subprocess.run([py, "-m", "unittest", "-v", "tests.test_failure_classifier"], cwd=ROOT, capture_output=True, text=True, timeout=120)
ran = re.search(r"Ran (\d+) tests", r.stderr)
check("unit: rules with evidence, rule order, model only for ambiguous, secrets hidden, bad answers rejected",
      r.returncode == 0 and ran is not None and int(ran.group(1)) >= 5, r.stderr[-600:])

proc, base = start("local", "cart_total,checkout_500")  # no commit: T-043's 404 rule applies too
try:
    run = run_against_staging({**SPECS, "extra.spec.ts": EXTRA}, base, "abc1234", run_id=f"verify44-{int(time.time())}")
    run = asyncio.run(classify_run(run))
finally:
    proc.kill()
by = {t.title: t for t in run.tests}


def cls(title: str) -> tuple:
    t = by.get(title)
    return (t.classification, t.note) if t else (None, "missing")


c, n = cls(CART)
check("cart total bug: real_bug by the assertion rule", c == Classification.real_bug and (n or "").startswith("rule assertion:"), str((c, n)))
c, n = cls(CHECKOUT)
check("checkout 500: real_bug by the server_error rule, citing the POST",
      c == Classification.real_bug and re.match(r"rule server_error: POST \S+/checkout answered 500", n or "") is not None, str((c, n)))
c, n = cls("presses a button that is not there")
check("missing button: timeout by the timeout rule", c == Classification.timeout and "Timeout 2000ms exceeded" in (n or ""), str((c, n)))
c, n = cls("meets an unexpected state")
check("ambiguous: a model class with the model named, or no class and human review (never a guess)",
      (c in (Classification.real_bug, Classification.timeout) and (n or "").startswith("model "))
      or (c is None and "needs human review" in (n or "")), str((c, n)))
print(f"     (ambiguous test: {n})")
c, n = cls("opens the coupons page")
check("negative: the undeployed page stays deployment_pending, not reclassified", c == Classification.deployment_pending
      and by["opens the coupons page"].status == TestStatus.skipped, str((c, n)))
check("passing tests stay unclassified", all(t.classification is None for t in run.tests if t.status == TestStatus.passed)
      and run.count(TestStatus.passed) == 5, str([(t.title, t.status) for t in run.tests]))
check("result.json carries the classes", '"rule assertion:' in (Path(run.evidence_dir) / "result.json").read_text(encoding="utf-8"))

r = subprocess.run([py, "-m", "ruff", "check", "backend/failure_classifier.py", "tests/test_failure_classifier.py",
                    "scripts/verify/T-044.py"], cwd=ROOT, capture_output=True, text=True)
check("ruff is clean", r.returncode == 0, r.stdout[-300:])
r = subprocess.run([py, "-m", "mypy", "backend/failure_classifier.py"], cwd=ROOT, capture_output=True, text=True, timeout=600)
check("mypy is clean", r.returncode == 0, r.stdout[-300:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
