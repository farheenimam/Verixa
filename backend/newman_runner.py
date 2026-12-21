"""Newman runner (T-042): runs a Postman collection against staging, like backend/playwright_runner.py runs specs.

One run object for UI and API tests (ARCHITECTURE.md): the result is a PlaywrightRun with browser "newman", and each
request is one TestResult, so failure classification (T-044), deployment_pending (T-043) and the timeout retry rules
read API results the same way:
- title = the request's folder path and name, file = the collection, line = its position in the run
- error = the failed assertions ("AssertionError: ..."), or the request error (refused, timed out)
- failed_requests = "METHOD url answered CODE" for 4xx/5xx, so the server_error rule and the 404 check apply as they are
- log = data/evidence/<environment>/<run id>/requests/<n>.json: request, response status, headers and the first 4000
  characters of the body, secrets hidden

Same safety as the Playwright runner: staging-only addresses, the Test Library collection check, a bare child
environment, a per-request and a whole-run time limit that stops the process tree, evidence inside the run folder."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from agents.redact import hide_secrets

from .playwright_runner import (ANSI, EVIDENCE_ROOT, NODE_MODULES, SAFE_ENV, PlaywrightRun, RunStatus, TestResult, TestStatus,
                                _finish, _kill_tree, _now, target_problem)
from .validators import validate_collection

NEWMAN = NODE_MODULES / "newman" / "bin" / "newman.js"
BODY_CHARS = 4000
TIMED_OUT = {"ETIMEDOUT", "ESOCKETTIMEDOUT"}  # a dropped connection (ECONNRESET) is a server fault, not slowness


def _url(u: Any) -> str:
    if isinstance(u, str):
        return u
    host = u.get("host") or []
    host = host if isinstance(host, str) else ".".join(host)
    port = f":{u['port']}" if u.get("port") else ""
    path = u.get("path") or []
    path = path if isinstance(path, str) else "/".join(path)
    query = "&".join(f"{q.get('key')}={q.get('value', '')}" for q in u.get("query") or [] if not q.get("disabled"))
    return f"{u.get('protocol', 'http')}://{host}{port}/{path}" + (f"?{query}" if query else "")


def _body(response: dict) -> str:
    stream = response.get("stream") or {}
    data = stream.get("data") if isinstance(stream, dict) else None
    try:
        return bytes(data or []).decode("utf-8", errors="replace")[:BODY_CHARS]
    except (TypeError, ValueError):
        return ""


SECRET_HEADERS = {"authorization", "cookie", "set-cookie", "proxy-authorization", "x-api-key", "postman-token"}


def _headers(items: Any) -> dict[str, str]:
    return {str(h.get("key")): "[HIDDEN]" if str(h.get("key")).lower() in SECRET_HEADERS else str(h.get("value"))
            for h in items or [] if isinstance(h, dict)}


def _clean(value: Any) -> Any:
    """Secrets hidden in every string of the evidence, value by value, so the file stays valid JSON."""
    if isinstance(value, str):
        return hide_secrets(value)[0]
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def prepare(collection: dict) -> tuple[dict[str, str], list[str]]:
    """Gives every request an id (Postman exports often have none, and Newman would invent random ones), and checks
    each request before anything runs. Returns (item id -> "Folder / Request", problems). Changes collection in place.
    A request must go to {{baseUrl}} or a staging-looking address, and may not upload local files."""
    titles: dict[str, str] = {}
    problems: list[str] = []

    def walk(items: list, path: list[str]) -> None:
        for it in items or []:
            if not isinstance(it, dict):
                continue
            name = str(it.get("name", ""))
            if "item" in it:
                walk(it["item"], path + [name])
                continue
            it.setdefault("id", uuid.uuid4().hex)
            title = " / ".join(path + [name])
            titles[str(it["id"])] = title
            req = it.get("request") or {}
            url = req if isinstance(req, str) else req.get("url") or ""
            if isinstance(url, dict) and not url.get("raw") and _url(url).startswith("http://{{baseUrl}}"):
                url = "{{baseUrl}}" + _url(url).removeprefix("http://{{baseUrl}}")  # an export with parts and no raw
            raw = (url if isinstance(url, str) else url.get("raw") or _url(url)).strip()
            rest = raw[len("{{baseUrl}}"):] if raw.startswith("{{baseUrl}}") else None
            # only a path may follow: "{{baseUrl}}@prod.example.com" would make staging a user name on another host
            if rest is None or (rest and rest[0] not in "/?#"):
                problem = target_problem(raw) if "{{" not in raw else "it uses a variable other than {{baseUrl}} for the address"
                if problem:
                    problems.append(f'request "{title}" does not go to staging: {problem}')
            body = req.get("body") if isinstance(req, dict) else None
            if isinstance(body, dict) and (body.get("mode") == "file" or any(
                    isinstance(f, dict) and f.get("type") == "file" for f in body.get("formdata") or [])):
                problems.append(f'request "{title}" uploads a local file, which Verixa does not allow')
    walk(collection.get("item") or [], [])
    return titles, problems


def _results(report: dict, collection_name: str, titles: dict[str, str], run_dir: Path) -> list[TestResult]:
    out: list[TestResult] = []
    (run_dir / "requests").mkdir(parents=True, exist_ok=True)
    for n, ex in enumerate((report.get("run") or {}).get("executions") or [], 1):
        item, req, res = ex.get("item") or {}, ex.get("request") or {}, ex.get("response") or {}
        method, url = str(req.get("method", "GET")), _url(req.get("url") or "")
        code, err = res.get("code"), ex.get("requestError") or {}
        failed = [f"{a.get('assertion')}: AssertionError: {(a.get('error') or {}).get('message', '')}"
                  for a in ex.get("assertions") or [] if a.get("error")]
        # T-054: a script that stops halfway never reaches its checks, so the request did not pass
        failed += [f"{kind} script error: {e.get('name', 'Error')}: {e.get('message', '')}"
                   for kind, key in (("pre-request", "prerequestScript"), ("test", "testScript"))
                   for s in ex.get(key) or [] if (e := s.get("error"))]
        note = None
        if not failed and not ex.get("assertions") and isinstance(code, int) and code >= 400:
            note = f"answered {code}, and no test script checks this request"
            if code >= 500:  # nobody expects a broken server: a test that wants a 5xx says so
                failed = [note]
        status = TestStatus.passed
        error = None
        if err:
            status = TestStatus.timed_out if err.get("code") in TIMED_OUT else TestStatus.failed
            error = f"request error {err.get('code', '')}: {err.get('message', '')}".strip()
            if status == TestStatus.timed_out:
                error = f"TimeoutError: {error}"
        elif failed:
            status, error = TestStatus.failed, "\n".join(failed)
        log = {"request": {"method": method, "url": url, "headers": _headers(req.get("header"))},
               "response": {"code": code, "status": res.get("status"), "time_ms": res.get("responseTime"),
                            "headers": _headers(res.get("header")), "body": _body(res)},
               "assertions": [{"name": a.get("assertion"), "passed": not a.get("error"),
                               "error": (a.get("error") or {}).get("message")} for a in ex.get("assertions") or []],
               "request_error": err.get("message")}
        rel = f"requests/{n:03d}.json"
        (run_dir / rel).write_text(json.dumps(_clean(log), indent=1), encoding="utf-8")
        out.append(TestResult(
            test_id=f"{collection_name}:{n}", title=titles.get(str(item.get("id")), str(item.get("name", ""))),
            file=collection_name, line=n, status=status, duration_ms=int(res.get("responseTime") or 0),
            error=hide_secrets(error)[0] if error else None, url=hide_secrets(url)[0], navigations=[hide_secrets(url)[0]],
            failed_requests=[hide_secrets(f"{method} {url} answered {code}")[0]] if isinstance(code, int) and code >= 400 else [],
            note=note, log=rel, network=rel))  # the request and its response are the network evidence (T-060)
    return out


def run_newman(collection_name: str, collection_text: str, base_url: str, *, run_id: str | None = None,
               environment: str = "staging", timeout_s: float = 300, request_timeout_ms: int = 15_000,
               evidence_root: Path = EVIDENCE_ROOT) -> PlaywrightRun:
    """Runs the collection with {{baseUrl}} set to base_url and returns every request's result and evidence."""
    run_id = run_id or uuid.uuid4().hex[:12]
    run_dir = Path(evidence_root) / environment / run_id
    if run_dir.exists():
        raise ValueError(f"run {run_id} already has evidence")
    run = PlaywrightRun(run_id=run_id, environment=environment, base_url=base_url, browser="newman",
                        status=RunStatus.completed, started_at=_now(), evidence_dir=str(run_dir))
    problems = [p for p in [target_problem(base_url)] if p]
    checked = validate_collection(collection_name, collection_text)
    problems += [f"{collection_name}: {e}" for e in checked.get("errors", [])]
    if not NEWMAN.exists():
        problems.append("newman is not installed (npm install in tests/e2e)")
    collection: dict = {}
    if not checked.get("errors"):
        collection = json.loads(collection_text)
        titles, request_problems = prepare(collection)
        problems += request_problems
    if problems:
        return _finish(run.model_copy(update={"status": RunStatus.refused, "reason": "; ".join(problems)}), run_dir)

    with tempfile.TemporaryDirectory(prefix="verixa-newman-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        (work / "collection.json").write_text(json.dumps(collection), encoding="utf-8")  # with the ids prepare() added
        report_path = work / "report.json"
        env = {k: os.environ[k] for k in SAFE_ENV if k in os.environ}
        node = shutil.which("node") or "node"
        cmd = [node, str(NEWMAN), "run", str(work / "collection.json"), "--env-var", f"baseUrl={base_url.rstrip('/')}",
               "--reporters", "json", "--reporter-json-export", str(report_path),
               "--timeout-request", str(request_timeout_ms), "--timeout", str(int(timeout_s * 1000)),
               "--disable-unicode", "--color", "off",
               # no reading files outside the run folder (Newman 6 allows it by default): a collection could upload .env
               "--working-dir", str(work), "--no-insecure-file-read"]
        proc = subprocess.Popen(cmd, cwd=work, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", start_new_session=sys.platform != "win32")
        started = time.monotonic()
        try:
            output, _ = proc.communicate(timeout=timeout_s + 30)
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            run = run.model_copy(update={"status": RunStatus.timed_out, "reason": f"stopped after {timeout_s:g} s"})
            output = ""
        if time.monotonic() - started >= timeout_s:  # T-054: Newman stops itself at the limit and still writes its report
            run = run.model_copy(update={"status": RunStatus.timed_out, "reason": f"stopped after {timeout_s:g} s"})
        if report_path.exists():
            try:  # the report holds what staging answered: bad data ends the run, not the server
                report = json.loads(report_path.read_text(encoding="utf-8"))
                run.tests = _results(report, collection_name, titles, run_dir)
                failure = (report.get("run") or {}).get("failures") or []
                if not run.tests and failure:
                    run = run.model_copy(update={"status": RunStatus.error,
                                                 "reason": str((failure[0].get("error") or {}).get("message", ""))[:800]})
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                run = run.model_copy(update={"status": RunStatus.error, "reason": f"unreadable newman report: {type(exc).__name__}"})
        elif run.status == RunStatus.completed:
            run = run.model_copy(update={"status": RunStatus.error, "reason": ANSI.sub("", output)[-800:] or "no report"})
    return _finish(run, run_dir)
