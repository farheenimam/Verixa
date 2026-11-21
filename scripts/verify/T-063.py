"""T-063 Playwright Trace Viewer integration.

Asserts:
  1. tests/test_trace_viewer.py (unittest, must not be skipped here): Verixa serves Playwright's own Trace Viewer from
     the installed playwright-core at /trace-viewer/, with frames allowed from the same origin only and scripts only
     from its own files. Negatives: the rest of the app still sends X-Frame-Options DENY and frame-ancestors 'none';
     paths outside the viewer folder and missing files give 404.
  2. tests/e2e/trace_viewer.spec.ts (Playwright, real app, real runner) against the local Demo Shop: Run Now runs an
     uploaded spec that writes hostile markup (an inline script and an onerror handler) and fails; on Test Runs,
     "Open trace" opens the viewer in a new tab, it lists the test's actions and shows the recorded page snapshot.
     Negatives: the snapshot's inline script, onerror handler, javascript: links (also in SVG, clicked), srcdoc frame
     and meta refresh never run in Verixa's origin; a crafted ?trace= link to another host is never fetched; the trace
     is refused without a session (401); the dashboard still refuses frames (D-023).
  3. Test Runs (T-062) still passes in the browser; the frontend builds; ruff and mypy (changed files) are clean.
     Nothing here writes to Neon (SQLite only).
"""
import os, re, shutil, socket, subprocess, sys, time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "tests" / "e2e"
py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
fails: list[str] = []
NEW = ["backend/main.py"]


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


r = subprocess.run([py, "-m", "unittest", "-v", "tests.test_trace_viewer"], cwd=ROOT, capture_output=True, text=True, timeout=600)
out = r.stderr or ""
check("backend: viewer served with same-origin frame rules, the rest of the app still DENY, paths stay inside (2 tests, none skipped)",
      r.returncode == 0 and "Ran 2 tests" in out and "skipped" not in out and out.strip().endswith("OK"), out[-600:])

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
    for project, label in (("trace", "Trace Viewer opens a failed test's trace, snapshot shown, its scripts never run (trace_viewer.spec.ts)"),
                           ("results", "Test Runs still passes (run_results.spec.ts)")):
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
check("mypy is clean on the changed files", r.returncode == 0, r.stdout[-300:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
