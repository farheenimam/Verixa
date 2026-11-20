"""T-042 Newman runner, with real Newman runs against the local Demo Shop (T-018) and a slow local page.

Asserts:
  1. tests/test_newman_runner.py: one result per request with folder titles, rules read the results (5xx, timeout,
     AssertionError), evidence is valid JSON with tokens and cookies hidden, production address and bad file refused.
  2. Clean Demo Shop: every request of staging/tests/postman passes, one evidence file per request.
  3. SHOP_BUGS=cart_total,checkout_500: the checkout is real_bug by the server_error rule citing the POST, the cart
     request is real_bug by the assertion rule, the other requests still pass.
  4. A request to a page slower than the request time limit is timed_out and classified timeout.
  5. Negative: a production address is refused and starts nothing; a request inside the collection that goes to another
     host, and one that uploads a local file (.env), are refused before Newman starts; the login token the shop really
     returned is not in any evidence file. Titles keep their folders for a real export without item ids.
  6. ruff and mypy are clean.
"""
import asyncio, json, os, socket, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.failure_classifier import classify_run  # noqa: E402
from backend.newman_runner import run_newman  # noqa: E402
from backend.playwright_runner import Classification, RunStatus, TestStatus  # noqa: E402

py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
NAME = "demo-shop.postman_collection.json"
COLLECTION = (ROOT / "staging" / "tests" / "postman" / NAME).read_text(encoding="utf-8")
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def shop(bugs: str):
    port = free_port()
    proc = subprocess.Popen([py, "-m", "uvicorn", "app:app", "--app-dir", str(ROOT / "staging" / "shop"), "--port", str(port)],
                            env={**os.environ, "SHOP_BUGS": bugs, "SHOP_COMMIT": "local"},
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(80):
        try:
            httpx.get(base + "/api/health", timeout=1)
            break
        except httpx.HTTPError:
            time.sleep(0.5)
    return proc, base


r = subprocess.run([py, "-m", "unittest", "tests.test_newman_runner", "-v"], cwd=ROOT, capture_output=True, text=True, timeout=300)
print(r.stderr[-800:])
check("tests/test_newman_runner.py passes", r.returncode == 0, r.stderr[-400:])

# 2. clean shop
proc, base = shop("")
try:
    token = httpx.post(base + "/api/login", json={"email": "demo@shop.test", "password": "shop-demo-pass"}).json().get("token", "")
    run = asyncio.run(classify_run(run_newman(NAME, COLLECTION, base, run_id=f"t042-clean-{int(time.time())}")))
    print(f"  clean: {run.status.value}, {run.count(TestStatus.passed)}/{len(run.tests)} passed")
    check("clean run completes with every request passing",
          run.status == RunStatus.completed and len(run.tests) >= 8 and run.count(TestStatus.passed) == len(run.tests),
          str([(t.title, t.status.value, t.error) for t in run.tests if t.status != TestStatus.passed]))
    logs = [Path(run.evidence_dir, t.log) for t in run.tests if t.log]
    check("one valid JSON evidence file per request", len(logs) == len(run.tests) and all(json.loads(p.read_text(encoding="utf-8")) for p in logs))
    titles = [t.title for t in run.tests]
    check("titles keep their folders although the export has no item ids",
          any(" / " in t for t in titles) and len(set(titles)) == len(titles), str(titles))
    clean_dir = Path(run.evidence_dir)
finally:
    proc.kill()

# 3. shop with bugs
proc, base = shop("cart_total,checkout_500")
try:
    run = asyncio.run(classify_run(run_newman(NAME, COLLECTION, base, run_id=f"t042-bugs-{int(time.time())}")))
    for t in run.tests:
        print(f"  {t.title}: {t.status.value} {t.classification.value if t.classification else '-'} {t.note or ''}"[:160])
    by = {t.title.split(" / ")[-1]: t for t in run.tests}
    out = by.get("Check out")
    check("checkout 500 is real_bug by the server_error rule citing the POST",
          out is not None and out.classification == Classification.real_bug
          and (out.note or "").startswith("rule server_error: POST") and "answered 500" in (out.note or ""), str(out and out.note))
    cart = [t for t in run.tests if "cart" in t.title.lower() and t.status == TestStatus.failed]
    check("the cart total bug is real_bug by the assertion rule",
          bool(cart) and all(t.classification == Classification.real_bug and (t.note or "").startswith("rule assertion") for t in cart),
          str([(t.title, t.note) for t in cart]))
    check("requests without a bug still pass", by.get("Health check") is not None and by["Health check"].status == TestStatus.passed)
    bug_dir = Path(run.evidence_dir)
finally:
    proc.kill()


# 4. a request slower than its time limit
class Slow(BaseHTTPRequestHandler):
    def do_GET(self):
        time.sleep(4)
        try:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"late")
        except OSError:
            pass

    def log_message(self, *args):
        pass


port = free_port()
server = ThreadingHTTPServer(("127.0.0.1", port), Slow)
threading.Thread(target=server.serve_forever, daemon=True).start()
slow = json.dumps({"info": {"name": "slow", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
                   "item": [{"name": "Slow page", "request": {"method": "GET", "url": "{{baseUrl}}/slow"},
                             "event": [{"listen": "test", "script": {"exec": ["pm.test('ok', () => pm.response.to.have.status(200));"]}}]}]})
try:
    run = asyncio.run(classify_run(run_newman("slow.json", slow, f"http://127.0.0.1:{port}", run_id=f"t042-slow-{int(time.time())}",
                                              request_timeout_ms=1000)))
    t = run.tests[0] if run.tests else None
    print(f"  slow: {t and t.status.value} {t and t.classification} {t and t.error}")
    check("a request past its time limit is timed_out and classified timeout",
          t is not None and t.status == TestStatus.timed_out and t.classification == Classification.timeout)
finally:
    server.shutdown()

# 5. negatives
run = run_newman(NAME, COLLECTION, "https://shop.example.com", run_id=f"t042-prod-{int(time.time())}")
check("a production address is refused and runs nothing", run.status == RunStatus.refused and run.tests == [], str(run.reason))
HEADER = {"name": "x", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"}
leave = json.dumps({"info": HEADER, "item": [{"name": "Orders", "request": {"method": "GET", "url": "https://shop.example.com/api/orders"}}]})
run = run_newman("leave.json", leave, "http://127.0.0.1:9", run_id=f"t042-leave-{int(time.time())}")
check("a request inside the collection that leaves staging is refused before anything runs",
      run.status == RunStatus.refused and run.tests == [] and "does not go to staging" in (run.reason or ""), str(run.reason))
upload = json.dumps({"info": HEADER, "item": [{"name": "Upload", "request": {
    "method": "POST", "url": "{{baseUrl}}/up", "body": {"mode": "file", "file": {"src": str(ROOT / ".env")}}}}]})
run = run_newman("upload.json", upload, "http://127.0.0.1:9", run_id=f"t042-upload-{int(time.time())}")
check("a collection that uploads a local file (.env) is refused", run.status == RunStatus.refused
      and "uploads a local file" in (run.reason or ""), str(run.reason))
texts = [p.read_text(encoding="utf-8") for d in (clean_dir, bug_dir) for p in d.rglob("*.json")]
check("the shop's real login token is in no evidence file", bool(token) and len(token) > 8 and not any(token in t for t in texts))
check("no password from the collection is in the evidence", not any("shop-demo-pass" in t for t in texts))

files = ["backend/newman_runner.py", "backend/failure_classifier.py"]
r = subprocess.run([py, "-m", "ruff", "check", *files, "tests/test_newman_runner.py", "scripts/verify/T-042.py"],
                   cwd=ROOT, capture_output=True, text=True, timeout=120)
check("ruff is clean", r.returncode == 0, r.stdout[-300:])
r = subprocess.run([py, "-m", "mypy", *files], cwd=ROOT, capture_output=True, text=True, timeout=900)
check("mypy is clean", r.returncode == 0, r.stdout[-300:])

print("\nRESULT:", "PASS" if not fails else f"FAIL ({len(fails)}): {fails}")
sys.exit(1 if fails else 0)
