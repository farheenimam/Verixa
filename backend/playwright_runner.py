"""T-041 Playwright runner: runs TypeScript specs against staging in a subprocess with a timeout and keeps the evidence.

Each run gets its own working folder (deleted afterwards) holding copies of the specs and a config written here, never
the uploader's, and the child process gets a bare environment without the app's secrets. This is not yet a sandbox: a
spec still runs as the server's user and could read files on this machine, so uploads must be trusted until the runner
moves into a container or a separate user (D-018, PRODUCTION_PLAN P2). Evidence is kept on disk (paths only go to the database, later tasks):

  <evidence_root>/<environment>/<run_id>/result.json           the run and every test, as PlaywrightRun
  <evidence_root>/<environment>/<run_id>/<test folder>/         screenshots, trace.zip, verixa-log.json

A small wrapper around '@playwright/test' (written into the working folder, so the specs' own import picks it up)
records for every test: the pages it reached (with a screenshot after each), console errors and warnings, page errors,
failed requests and 4xx/5xx answers. Playwright adds a screenshot at the end (so at a failure) and a trace with every
action before and after. headed=True shows the browser, slowed down so a person can follow it.
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import uuid
from collections.abc import Iterable
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, ValidationError

from .validators import validate_spec

ROOT = Path(__file__).resolve().parent.parent
NODE_MODULES = Path(os.environ.get("PLAYWRIGHT_NODE_MODULES") or ROOT / "tests" / "e2e" / "node_modules")
EVIDENCE_ROOT = (ROOT / (os.environ.get("EVIDENCE_DIR") or "data/evidence")).resolve()  # relative to the app's folder
STAGING_WORDS = ("staging", "stage", "dev", "test", "qa", "preview", "sandbox", "uat")
SAFE_ENV = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LOCALAPPDATA", "USERPROFILE", "HOME", "PLAYWRIGHT_BROWSERS_PATH")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
# T-054: the test itself is at fault, not the app: never a bug, and no model is asked (failure_classifier.py)
TEST_PROBLEM = "Test problem: "


class TestStatus(str, Enum):
    passed = "passed"
    failed = "failed"
    timed_out = "timedOut"
    skipped = "skipped"
    interrupted = "interrupted"


class Classification(str, Enum):
    """Why a test did not pass (ARCHITECTURE.md). deployment_pending is never a failure (T-043); the rest is T-044."""
    real_bug = "real_bug"
    timeout = "timeout"
    deployment_pending = "deployment_pending"


class Deployment(str, Enum):
    """Whether staging runs the pull request's code (backend/deployment_check.py)."""
    deployed = "deployed"
    pending = "pending"
    unknown = "unknown"


class RunStatus(str, Enum):
    completed = "completed"  # finished: every test has a result (passed, failed, or skipped as deployment_pending)
    refused = "refused"      # not started: a production-looking address or a spec that fails the Test Library checks
    timed_out = "timed_out"  # the whole run went past its time limit and was stopped
    error = "error"          # Playwright itself could not run


class TestResult(BaseModel):
    test_id: str
    title: str
    file: str
    line: int
    status: TestStatus
    started_at: str | None = None
    duration_ms: int = 0
    error: str | None = None
    stack: str | None = None
    url: str | None = None  # the last page it was on
    navigations: list[str] = []
    console: list[str] = []
    page_errors: list[str] = []
    failed_requests: list[str] = []
    screenshots: list[str] = []  # relative to the run folder
    trace: str | None = None
    log: str | None = None  # console (all messages), page errors and navigations, as JSON
    network: str | None = None  # T-060: every request with method, status, type and time, as JSON
    classification: Classification | None = None
    note: str | None = None  # why it got its classification
    attempts: int = 1  # T-045: 2 when a timeout was run again
    first_try: "TestResult | None" = None  # T-045: the attempt that timed out, its evidence paths unchanged


class PlaywrightRun(BaseModel):
    run_id: str
    environment: str
    base_url: str
    browser: str = "chromium"
    headed: bool = False
    status: RunStatus
    reason: str | None = None
    started_at: str
    finished_at: str | None = None
    evidence_dir: str
    tests: list[TestResult] = []

    deployment: Deployment | None = None
    staging_commit: str | None = None

    def evidence(self) -> list[tuple[str, str, str]]:
        """T-060: (test id, kind, path relative to the run folder) of every evidence file that exists, kinds as in the
        evidence table (DATA_MODEL.md): screenshot, trace, console, network."""
        out = []
        root = Path(self.evidence_dir).resolve()
        for t in self.tests:
            files = [("screenshot", s) for s in t.screenshots] + [("trace", t.trace), ("network", t.network)]
            if t.log and t.log != t.network:  # a Newman request has one file for both
                files.append(("console", t.log))
            # a path read back from result.json is checked again: never outside the run folder
            out += [(t.test_id, kind, p) for kind, p in files
                    if p and (root / p).resolve().is_relative_to(root) and (root / p).is_file()]
        return out

    def count(self, status: TestStatus) -> int:
        return sum(t.status == status for t in self.tests)

    def failures(self) -> list[TestResult]:
        """Tests that did not pass, except deployment_pending ones (always status skipped), never reported as failures."""
        return [t for t in self.tests if t.status in (TestStatus.failed, TestStatus.timed_out, TestStatus.interrupted)
                and t.classification != Classification.deployment_pending]


def target_problem(base_url: str) -> str | None:
    """Why the runner refuses this address, or None. SECURITY.md: tests run on staging only, never production."""
    parts = urlsplit(base_url)
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not host:
        return f"{base_url!r} is not an http(s) address"
    if host in ("localhost", "::1") or host.startswith("127."):
        return None
    labels = host.split(".")[:-1]  # the top-level domain never counts: myapp.dev or shop.test can be production
    if any(word in re.split(r"[.\-]", ".".join(labels)) for word in STAGING_WORDS):
        return None
    return f"{host} does not look like a staging address (expected localhost or a name with one of: {', '.join(STAGING_WORDS)})"


WRAPPER = r"""// Written by Verixa's runner (backend/playwright_runner.py): records evidence around every test's page.
const real = require(%(real)s);
const fs = require('fs');
const test = real.test.extend({
  page: async ({ page }, use, testInfo) => {
    const log = { navigations: [], console: [], console_all: [], page_errors: [], failed_requests: [], screenshots: [] };
    const network = [];  // T-060: every request the page made, kept apart from the log
    const pending = [];
    const note = (r, status, error) => {
      if (network.length >= 500) return;
      const t = r.timing();
      network.push({ method: r.method(), url: r.url(), type: r.resourceType(), status, error,
                     started: t ? t.startTime : null, ms: t && t.responseEnd >= 0 ? Math.round(t.responseEnd) : null });
    };
    let shots = 0;
    page.on('framenavigated', f => { if (f === page.mainFrame()) log.navigations.push(f.url()); });
    page.on('load', () => {
      const file = testInfo.outputPath(`page-${String(++shots).padStart(2, '0')}.png`);
      // T-087: a page that navigates away while it is captured (a form that redirects at once) can leave a screenshot
      // waiting for ever, and the teardown below with it, so each evidence screenshot gets its own time limit
      pending.push(page.screenshot({ path: file, timeout: 5000 }).then(() => log.screenshots.push(file), () => {}));
    });
    page.on('console', m => {
      if (log.console_all.length < 300) log.console_all.push(`${m.type()}: ${m.text()}`);
      if (m.type() === 'error' || m.type() === 'warning') log.console.push(`${m.type()}: ${m.text()}`);
    });
    page.on('requestfinished', r => pending.push(r.response().then(res => note(r, res ? res.status() : null, null), () => note(r, null, 'response unavailable'))));
    page.on('pageerror', e => log.page_errors.push(String(e && e.stack || e)));
    page.on('requestfailed', r => {
      log.failed_requests.push(`${r.method()} ${r.url()} failed: ${r.failure() && r.failure().errorText}`);
      note(r, null, r.failure() && r.failure().errorText);
    });
    page.on('response', r => { if (r.status() >= 400) log.failed_requests.push(`${r.request().method()} ${r.url()} answered ${r.status()}`); });
    try {
      await use(page);
    } finally {
      const until = Date.now() + 10000;  // T-087: evidence never holds a finished test past 10 s
      while (pending.length && Date.now() < until)  // also what finished while waiting
        await Promise.race([Promise.allSettled(pending.splice(0)), new Promise(r => setTimeout(r, Math.max(0, until - Date.now())))]);
      log.url = page.url();
      const file = testInfo.outputPath('verixa-log.json');
      fs.writeFileSync(file, JSON.stringify(log, null, 1));
      await testInfo.attach('verixa-log', { path: file, contentType: 'application/json' });
      const net = testInfo.outputPath('verixa-network.json');
      fs.writeFileSync(net, JSON.stringify(network, null, 1));
      await testInfo.attach('verixa-network', { path: net, contentType: 'application/json' });
    }
  },
});
module.exports = { ...real, test };
"""


def _config(out: Path, report: Path, base_url: str, headed: bool, test_timeout_ms: int,
            run_limit_s: float) -> str:
    use = {"baseURL": base_url, "browserName": "chromium", "headless": not headed, "screenshot": "on", "trace": "on",
           "launchOptions": {"slowMo": 400} if headed else {}}
    timeout = test_timeout_ms * (3 if headed else 1)  # a shown browser is slowed on purpose and opens a window first
    cfg = {"testDir": "./specs", "outputDir": str(out), "workers": 1, "retries": 0, "timeout": timeout,
           "globalTimeout": int(run_limit_s * 1000),  # T-054: Playwright stops itself, so finished tests keep their results
           "reporter": [["json", {"outputFile": str(report)}]], "use": use}
    return "module.exports = " + json.dumps(cfg, indent=1) + ";\n"


def _kill_tree(proc: subprocess.Popen) -> None:
    if sys.platform == "win32":  # the browser is a grandchild: kill the whole tree
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
    else:  # started in its own session, so the group is node and every browser it opened
        os.killpg(proc.pid, signal.SIGKILL)
    proc.communicate()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _rel(path: str | None, run_dir: Path) -> str | None:
    if not path:
        return None
    try:
        return Path(path).resolve().relative_to(run_dir.resolve()).as_posix()
    except ValueError:
        return None  # outside the run folder: never point at it


def _results(report: dict[str, Any], run_dir: Path) -> list[TestResult]:
    out: list[TestResult] = []

    def walk(suite: dict[str, Any]) -> None:
        for spec in suite.get("specs", []):
            for test in spec.get("tests", []):
                res = (test.get("results") or [{}])[-1]
                status = res.get("status") or ("skipped" if test.get("status") == "skipped" else "failed")
                err = res.get("error") or {}
                note, expected = None, test.get("expectedStatus")
                if expected == "failed" and status == "failed":  # T-054: test.fail() marks a bug the team already knows
                    status, err, note = "passed", {}, "known bug: marked test.fail() and still failing, as expected"
                elif expected == "failed" and status == "passed":
                    status = "failed"
                    err = {"message": TEST_PROBLEM + "marked test.fail() but it passes now. If the bug is fixed, remove the mark"}
                elif status == "skipped" and expected not in (None, "skipped"):
                    note = "did not run: an earlier failure or the run's time limit stopped it"
                files = {a["name"]: a.get("path") for a in res.get("attachments", []) if a.get("path")}
                shots = [a["path"] for a in res.get("attachments", []) if a.get("name") == "screenshot" and a.get("path")]
                log: dict[str, Any] = {}
                if (rel := _rel(files.get("verixa-log"), run_dir)) and (run_dir / rel).is_file():
                    loaded = json.loads((run_dir / rel).read_text(encoding="utf-8"))
                    log = loaded if isinstance(loaded, dict) else {}
                out.append(TestResult(
                    test_id=spec.get("id") or f'{spec.get("file")}:{spec.get("line")}', title=spec.get("title", ""),
                    file=spec.get("file", ""), line=spec.get("line", 0), status=TestStatus(status),
                    started_at=res.get("startTime"), duration_ms=res.get("duration", 0),
                    error=ANSI.sub("", err["message"]) if err.get("message") else None,
                    stack=ANSI.sub("", err["stack"]) if err.get("stack") else None,
                    url=log.get("url"), navigations=log.get("navigations", []), console=log.get("console", []),
                    page_errors=log.get("page_errors", []), failed_requests=log.get("failed_requests", []),
                    screenshots=[p for p in (_rel(s, run_dir) for s in log.get("screenshots", []) + shots) if p],
                    trace=_rel(files.get("trace"), run_dir), log=_rel(files.get("verixa-log"), run_dir),
                    network=_rel(files.get("verixa-network"), run_dir), note=note))
        for child in suite.get("suites", []):
            walk(child)

    for suite in report.get("suites", []):
        walk(suite)
    return out


def _broken(report: dict[str, Any], specs: Iterable[str]) -> dict[str, str]:
    """T-054: {spec file: error} for the files Playwright could not load. One of them keeps every other file from running."""
    out: dict[str, str] = {}
    for err in report.get("errors") or []:
        name = re.split(r"[\\/]", str((err.get("location") or {}).get("file", "")))[-1]
        if name in specs:
            out.setdefault(name, ANSI.sub("", str(err.get("message", ""))).split("\nRequire stack:")[0])
    return out


def run_playwright(specs: dict[str, str], base_url: str, *, run_id: str | None = None, headed: bool = False,
                   environment: str = "staging", timeout_s: float = 600, test_timeout_ms: int = 30_000,
                   evidence_root: Path = EVIDENCE_ROOT) -> PlaywrightRun:
    """Runs the given specs ({file name: TypeScript text}) against base_url and returns every test's result and evidence."""
    run_id = run_id or uuid.uuid4().hex[:12]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", run_id) or not re.fullmatch(r"[a-z0-9_-]{1,32}", environment):
        raise ValueError("run_id and environment must be short plain names")  # they become folder names
    run_dir = Path(evidence_root) / environment / run_id
    if run_dir.exists():
        raise ValueError(f"run {run_id} already has evidence")  # Playwright empties its output folder first
    run = PlaywrightRun(run_id=run_id, environment=environment, base_url=base_url, headed=headed,
                        status=RunStatus.completed, started_at=_now(), evidence_dir=str(run_dir))

    problems = [p for p in [target_problem(base_url)] if p]
    problems += [f"{name}: {err}" for name, text in specs.items() for err in validate_spec(name, text)["errors"]]
    if not specs:
        problems.append("no specs to run")
    if problems:
        return _finish(run.model_copy(update={"status": RunStatus.refused, "reason": "; ".join(problems)}), run_dir)

    real = NODE_MODULES / "@playwright" / "test"
    with tempfile.TemporaryDirectory(prefix="verixa-pw-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        (work / "specs").mkdir()
        for name, text in specs.items():
            (work / "specs" / name).write_text(text, encoding="utf-8")  # names passed validate_spec: no paths
        shim = work / "node_modules" / "@playwright" / "test"
        shim.mkdir(parents=True)
        (shim / "package.json").write_text('{"name": "@playwright/test", "main": "index.js"}', encoding="utf-8")
        (shim / "index.js").write_text(WRAPPER % {"real": json.dumps(str(real / "index.js"))}, encoding="utf-8")
        report_path = work / "report.json"
        (work / "playwright.config.js").write_text(_config(run_dir, report_path, base_url, headed, test_timeout_ms, timeout_s), encoding="utf-8")

        env = {k: os.environ[k] for k in SAFE_ENV if k in os.environ}
        node = shutil.which("node") or "node"
        broken: dict[str, str] = {}
        for _ in range(2):  # T-054: a second time without the files that could not be loaded
            proc = subprocess.Popen([node, str(real / "cli.js"), "test", "-c", str(work / "playwright.config.js")],
                                    cwd=work, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                    encoding="utf-8", errors="replace", start_new_session=sys.platform != "win32")
            try:
                output, _ = proc.communicate(timeout=timeout_s + 30)  # Playwright stops itself at timeout_s
            except subprocess.TimeoutExpired:
                _kill_tree(proc)
                run = run.model_copy(update={"status": RunStatus.timed_out, "reason": f"stopped after {timeout_s:g} s"})
                output = ""
            try:  # the report and logs are written by code the specs can touch: bad data ends the run, not the server
                report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else None
                if report is None:
                    if run.status == RunStatus.completed:
                        run = run.model_copy(update={"status": RunStatus.error, "reason": ANSI.sub("", output)[-800:] or "no report"})
                    break
                run.tests = _results(report, run_dir)
                errors = [ANSI.sub("", str(e.get("message", ""))) for e in report.get("errors") or []]
                unloaded = {} if run.tests or broken else _broken(report, specs)
            except (ValueError, TypeError, KeyError, AttributeError, ValidationError) as exc:
                run = run.model_copy(update={"status": RunStatus.error, "reason": f"unreadable test report: {type(exc).__name__}"})
                break
            if unloaded:
                broken = unloaded
                if len(broken) == len(specs):
                    break
                for name in broken:
                    (work / "specs" / name).unlink()
                report_path.unlink()
                continue
            if any(e.startswith("Timed out waiting") and "test suite to run" in e for e in errors):
                run = run.model_copy(update={"status": RunStatus.timed_out, "reason": f"stopped after {timeout_s:g} s"})
            elif not run.tests:  # nothing ran: never reported as a finished run with nothing wrong
                run = run.model_copy(update={"status": RunStatus.error, "reason": "; ".join(errors)[:800] or "no test ran"})
            break
        run.tests += [TestResult(test_id=f"{name}:0", title=f"{name} could not be loaded, so none of its tests ran", file=name,
                                 line=0, status=TestStatus.failed, error=TEST_PROBLEM + why) for name, why in broken.items()]
    return _finish(run, run_dir)


def save(run: PlaywrightRun) -> None:
    """Writes the run (again) to its result.json, after a later step changed it."""
    Path(run.evidence_dir, "result.json").write_text(run.model_dump_json(indent=1), encoding="utf-8")


def _finish(run: PlaywrightRun, run_dir: Path) -> PlaywrightRun:
    run.finished_at = _now()
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "result.json").write_text(run.model_dump_json(indent=1), encoding="utf-8")
    return run
