"""T-062 Results and evidence screen, with the Run Now steps (Test Runs, the Test & Execution Agent's page).

Asserts:
  1. tests/test_run_results.py (unittest): a run's results list their evidence; screenshot, console log and trace are
     served to the owner; a key in a raw console log is hidden when shown; the run list needs no PR number; Run Now
     steps come back in order. Negatives: a path outside the run folder, a file in it that is not saved evidence, a
     missing file, another account's run (404), not signed in (401), an unknown run. The T-046 tests still pass.
  2. tests/e2e/run_results.spec.ts (Playwright, real app, real runners) against the local Demo Shop with SHOP_BUGS
     cart_total,checkout_500 and no SHOP_COMMIT: Test Runs uses the Risk Analysis template (its tab bar, page head, four
     stat tiles, the same card shading); Run Now from the page shows its steps in order while it runs; then failures
     come first, the cart total failure shows its error, a screenshot that loads, network log and a trace that
     downloads; the undeployed coupons page reads Deployment pending; a key the page logged is shown hidden.
     Negatives: ../../../.env and an unknown run give 404.
  3. Run Now (T-046), the Pull Requests section and the Risk tab bar (now shared) still pass in the browser; the frontend
     builds; ruff and mypy (changed files) are clean. Nothing here writes to Neon (SQLite only).
"""
import os, re, shutil, socket, subprocess, sys, time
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


ok, out = unit("-v", "tests.test_run_results")
ran = re.search(r"Ran (\d+) tests", out)
check("backend: results with evidence, served to the owner only, logs with secrets hidden, steps in order (4+ tests)",
      ok and ran is not None and int(ran.group(1)) >= 4, out)
ok, out = unit("tests.test_run_now", "tests.test_run_store", "tests.test_pull_requests")
check("backend: the Run Now, run store and Pull Requests tests still pass", ok, out)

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
    for project, label in (("results", "Test Runs: Risk template, Run Now steps in order, failed tests with screenshot, logs and trace (run_results.spec.ts)"),
                           ("runnow", "Run Now still passes (run_now.spec.ts)"),
                           ("prs", "Pull Requests section still passes (pull_requests.spec.ts)"),
                           ("refine", "Risk tab bar, now shared, still passes (refinements.spec.ts)")):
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
