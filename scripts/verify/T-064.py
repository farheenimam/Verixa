"""T-064 evidence bundler: real runs go through the whole Test Agent chain and only real bugs reach the Report Agent.

Chain checked: run_against_staging (T-043) -> classify_run (T-044) -> retry_timeouts (T-045) -> save_run (T-061, a
throwaway SQLite database: verify scripts do not write to Neon) -> bundle_run (T-064).
Staging is the local Demo Shop with SHOP_BUGS=cart_total,checkout_500 and no SHOP_COMMIT (deployment unknown), plus one
spec for a page that is not deployed yet (/coupons answers 404 -> deployment_pending).

Asserts:
  1. tests/test_evidence_bundle.py passes (only real_bug, trimming, cited lines, secrets removed, strict schema).
  2. Playwright: the bundles are exactly the real_bug results (cart total, checkout); passing tests and the
     deployment_pending one are never bundled (negative).
  3. The checkout bundle cites the POST that answered 500 in a network line, starts with its error line, and lists a
     screenshot and the trace as artifacts that exist; every line has a unique reference.
  4. Newman: the checkout request and the cart request are bundled with their status and failed assertion; nothing else.
  5. report-input.json is written in the run folder. A spec makes the page log a fake API key and fails: the raw console
     log on disk holds the key, its bundle holds the console line with the key removed (secrets_hidden > 0), and no
     bundle holds the key, the shop's login token or the demo password.
  6. ruff and mypy are clean.
"""
import asyncio, json, os, socket, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
os.environ["DATABASE_URL"] = "sqlite:///" + (Path(tempfile.mkdtemp()) / "t064.db").as_posix()
subprocess.run([py, "-m", "alembic", "upgrade", "head"], cwd=ROOT, capture_output=True, text=True, timeout=300, check=True)

import httpx  # noqa: E402

from backend import evidence_bundle, run_store  # noqa: E402
from backend.deployment_check import run_against_staging  # noqa: E402
from backend.failure_classifier import classify_run  # noqa: E402
from backend.newman_runner import run_newman  # noqa: E402
from backend.playwright_runner import Classification  # noqa: E402
from backend.timeout_retry import retry_timeouts  # noqa: E402

fails: list[str] = []
FAKE_KEY = "sk-" + "Vf7Qp2Lm9Xr4Tb8Nc3Kw6Hd1Zy5Ja0Ue"
LEAK = ("import { test, expect } from '@playwright/test';\n"
        "test('a page that logs a key', async ({ page }) => {\n"
        "  await page.goto('/');\n"
        f"  await page.evaluate(() => console.error('payment api key {FAKE_KEY} rejected'));\n"
        "  await expect(page.locator('#no-such-banner')).toBeVisible({ timeout: 1000 });\n});\n")
COUPONS = ("import { test, expect } from '@playwright/test';\n"
           "test('opens the coupons page', async ({ page }) => {\n"
           "  await page.goto('/coupons');\n"
           "  await expect(page.getByRole('heading', { name: 'Coupons' })).toBeVisible({ timeout: 3000 });\n});\n")


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


r = subprocess.run([py, "-m", "unittest", "tests.test_evidence_bundle", "-v"], cwd=ROOT, capture_output=True, text=True,
                   timeout=300, env={k: v for k, v in os.environ.items() if k != "DATABASE_URL"})
check("tests/test_evidence_bundle.py passes", r.returncode == 0, r.stderr[-400:])

with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
proc = subprocess.Popen([py, "-m", "uvicorn", "app:app", "--app-dir", str(ROOT / "staging" / "shop"), "--port", str(port)],
                        env={**{k: v for k, v in os.environ.items() if k != "SHOP_COMMIT"}, "SHOP_BUGS": "cart_total,checkout_500"},
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
base = f"http://127.0.0.1:{port}"
for _ in range(80):
    try:
        httpx.get(base + "/api/health", timeout=1)
        break
    except httpx.HTTPError:
        time.sleep(0.5)
try:
    token = httpx.post(base + "/api/login", json={"email": "demo@shop.test", "password": "shop-demo-pass"}).json().get("token", "")
    specs = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "staging" / "tests" / "playwright").glob("*.spec.ts")}
    specs["coupons.spec.ts"] = COUPONS
    specs["leak.spec.ts"] = LEAK
    run = run_against_staging(specs, base, "abc123", run_id=f"t064-{int(time.time())}")
    run = asyncio.run(retry_timeouts(asyncio.run(classify_run(run)), specs))
    run_store.save_run(run, repo="ada/demo-shop", pr_number=1, head_sha="abc123")
    classes = {t.title: t.classification for t in run.tests}
    print("  classes:", {k: (v.value if v else "-") for k, v in classes.items()})
    bundles = evidence_bundle.bundle_run(run.run_id)
    bugs = sorted(t.title for t in run.tests if t.classification == Classification.real_bug)
    check("Playwright: bundles are exactly the real bugs", sorted(b.title for b in bundles) == bugs and len(bugs) == 3,
          f"{[b.title for b in bundles]} vs {bugs}")
    check("the not-deployed page is deployment_pending and never bundled",
          classes.get("opens the coupons page") == Classification.deployment_pending
          and all(b.title != "opens the coupons page" for b in bundles), str(classes.get("opens the coupons page")))
    check("passing tests are never bundled", all(classes.get(b.title) == Classification.real_bug for b in bundles))
    out = next((b for b in bundles if "checkout" in b.title), None)
    if out:
        for x in out.lines[:6]:
            print(f"    {x.ref}: {x.text[:120]}")
        check("the checkout bundle starts with its error line", out.lines[0].ref == "error:1")
        check("it cites the POST that answered 500", any(x.source == "network" and "POST" in x.text and "-> 500" in x.text
                                                          for x in out.lines))
        rd = Path(run.evidence_dir)
        check("screenshot and trace artifacts exist", {a.kind for a in out.artifacts} == {"screenshot", "trace"}
              and all((rd / a.path).is_file() for a in out.artifacts))
        check("every line reference is unique", len({x.ref for x in out.lines}) == len(out.lines))
    else:
        check("a checkout bundle exists", False, str([b.title for b in bundles]))
    written = evidence_bundle.write_bundles(run.run_id)
    check("report-input.json is written in the run folder", written is not None and written.is_file()
          and len(json.loads(written.read_text(encoding="utf-8"))) == len(bundles))

    name = "demo-shop.postman_collection.json"
    nrun = asyncio.run(classify_run(run_newman(name, (ROOT / "staging" / "tests" / "postman" / name).read_text(encoding="utf-8"),
                                               base, run_id=f"t064-newman-{int(time.time())}")))
    run_store.save_run(nrun, repo="ada/demo-shop", pr_number=1)
    nb = evidence_bundle.bundle_run(nrun.run_id)
    for b in nb:
        print(f"  newman bundle {b.title}: {[x.ref for x in b.lines]}")
    check("Newman: the checkout and cart requests are bundled, nothing else",
          sorted(b.title.split(" / ")[-1] for b in nb) == ["Add two notebooks to the cart", "Check out"], str([b.title for b in nb]))
    check("Newman bundles show the status and the failed assertion",
          all(any(x.source == "network" and "->" in x.text for x in b.lines) for b in nb)
          and any(x.source == "assertion" for b in nb for x in b.lines))
    leak = next((b for b in bundles if b.title == "a page that logs a key"), None)
    check("a key logged by the page is in the bundle's console line, removed",
          leak is not None and leak.secrets_hidden > 0 and FAKE_KEY not in leak.model_dump_json()
          and any(x.source == "console" and "payment api key" in x.text for x in leak.lines),
          str(leak and [x.text[:80] for x in leak.lines]))
    raw_logs = "".join(p.read_text(encoding="utf-8") for p in Path(run.evidence_dir).rglob("verixa-log.json"))
    check("the raw console log on disk does hold the key (so the check above means something)", FAKE_KEY in raw_logs)
    everything = "".join(b.model_dump_json() for b in bundles + nb)
    check("no bundle holds the planted key, the shop's login token or the demo password",
          len(token) > 8 and FAKE_KEY not in everything and token not in everything and "shop-demo-pass" not in everything)
finally:
    proc.kill()

files = ["backend/evidence_bundle.py"]
r = subprocess.run([py, "-m", "ruff", "check", *files, "tests/test_evidence_bundle.py", "scripts/verify/T-064.py"],
                   cwd=ROOT, capture_output=True, text=True, timeout=120)
check("ruff is clean", r.returncode == 0, r.stdout[-300:])
r = subprocess.run([py, "-m", "mypy", *files], cwd=ROOT, capture_output=True, text=True, timeout=900)
check("mypy is clean", r.returncode == 0, r.stdout[-300:])

print("\nRESULT:", "PASS" if not fails else f"FAIL ({len(fails)}): {fails}")
sys.exit(1 if fails else 0)
