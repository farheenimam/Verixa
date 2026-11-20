"""T-060 evidence capture: screenshots, trace, console and network logs for every test, checked on real runs.

Asserts, on a real Playwright run of staging/tests/playwright against the local Demo Shop with SHOP_BUGS=checkout_500:
  1. every test has at least one screenshot (a real PNG), a trace (a real zip), a console log (valid JSON with all
     console messages, page errors and navigations) and a network log (valid JSON, one entry per request with method,
     URL, type, status and time), all inside the run folder
  2. the failing checkout's network log holds the POST that answered 500; the passing tests' logs hold their pages' 200s
  3. run.evidence() lists the four kinds for the failed test, each path existing under the run folder
  4. a Newman run of the collection lists one network evidence file per request
  5. Negative: a deleted screenshot is no longer listed by evidence(), and a path outside the run folder is never
     recorded (_rel refuses it); ruff and mypy are clean.
"""
import json, os, socket, subprocess, sys, tempfile, time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.newman_runner import run_newman  # noqa: E402
from backend.playwright_runner import TestStatus, _rel, run_playwright  # noqa: E402

py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
SPECS = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "staging" / "tests" / "playwright").glob("*.spec.ts")}
NAME = "demo-shop.postman_collection.json"
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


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
    run = run_playwright(SPECS, base, run_id=f"t060-{int(time.time())}")
    rd = Path(run.evidence_dir)
    print(f"  {run.status.value}: {run.count(TestStatus.passed)} passed of {len(run.tests)}")
    check("the run completed with tests", run.status.value == "completed" and len(run.tests) >= 7, str(run.reason))
    for t in run.tests:
        shots = [rd / p for p in t.screenshots]
        ok_shots = bool(shots) and all(p.is_file() and p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" for p in shots)
        ok_trace = bool(t.trace) and (rd / t.trace).is_file() and (rd / t.trace).read_bytes()[:2] == b"PK"
        log = json.loads((rd / t.log).read_text(encoding="utf-8")) if t.log else {}
        net = json.loads((rd / t.network).read_text(encoding="utf-8")) if t.network else []
        ok_log = {"console_all", "page_errors", "navigations"} <= set(log)
        ok_net = bool(net) and all({"method", "url", "type", "status", "ms", "started"} <= set(e) for e in net)
        check(f"[{t.status.value}] {t.title}: screenshot, trace, console and network logs",
              ok_shots and ok_trace and ok_log and ok_net, f"shots={ok_shots} trace={ok_trace} log={ok_log} net={ok_net}")
    failed = [t for t in run.tests if t.status != TestStatus.passed]
    check("the checkout bug fails a test", len(failed) >= 1, str([t.title for t in run.tests]))
    if failed:
        f = failed[0]
        net = json.loads((rd / f.network).read_text(encoding="utf-8"))
        check("its network log holds the POST that answered 500",
              any(e["method"] == "POST" and e["status"] == 500 for e in net), str(net)[:300])
        kinds = {k for tid, k, p in run.evidence() if tid == f.test_id}
        check("evidence() lists screenshot, trace, console and network for the failed test",
              kinds == {"screenshot", "trace", "console", "network"}, str(kinds))
        check("every evidence path exists inside the run folder",
              all((rd / p).resolve().is_relative_to(rd.resolve()) and (rd / p).is_file() for _, _, p in run.evidence()))
        passed = next(t for t in run.tests if t.status == TestStatus.passed)
        pnet = json.loads((rd / passed.network).read_text(encoding="utf-8"))
        check("a passing test's network log holds its pages' 200 answers",
              any(e["type"] == "document" and e["status"] == 200 for e in pnet), str(pnet)[:300])
        # negative: a removed file is no longer listed
        gone = rd / f.screenshots[0]
        gone.unlink()
        check("a deleted screenshot is no longer listed", all(p != f.screenshots[0] for _, _, p in run.evidence()))
        f.trace, f.network = "../../../../.env", str(ROOT / "README.md")  # as if result.json had been edited
        check("evidence() never lists a path outside the run folder",
              all(p not in (f.trace, f.network) for _, _, p in run.evidence()), str(run.evidence()[:4]))

    nrun = run_newman(NAME, (ROOT / "staging" / "tests" / "postman" / NAME).read_text(encoding="utf-8"), base,
                      run_id=f"t060-newman-{int(time.time())}")
    nev = nrun.evidence()
    check("Newman: one network evidence file per request, no duplicate console entry",
          len(nev) == len(nrun.tests) > 0 and {k for _, k, _ in nev} == {"network"}, str(nev[:3]))
finally:
    proc.kill()

outside = Path(tempfile.gettempdir()) / "elsewhere.png"
check("a path outside the run folder is never recorded", _rel(str(outside), ROOT / "data" / "evidence" / "x") is None)

files = ["backend/playwright_runner.py", "backend/newman_runner.py"]
r = subprocess.run([py, "-m", "ruff", "check", *files, "scripts/verify/T-060.py"], cwd=ROOT, capture_output=True, text=True, timeout=120)
check("ruff is clean", r.returncode == 0, r.stdout[-300:])
r = subprocess.run([py, "-m", "mypy", *files], cwd=ROOT, capture_output=True, text=True, timeout=900)
check("mypy is clean", r.returncode == 0, r.stdout[-300:])

print("\nRESULT:", "PASS" if not fails else f"FAIL ({len(fails)}): {fails}")
sys.exit(1 if fails else 0)
