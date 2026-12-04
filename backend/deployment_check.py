"""T-043 deployment_pending: a test aimed at code that is not on staging yet is never reported as a failure.

Staging says which commit it runs at GET <base>/api/version ({"commit": "<sha>"}, the Demo Shop's contract, T-018).
  - deployed: staging runs the PR's head commit. The tests run, and a failure stays a failure (classified in T-044).
  - pending:  staging runs another commit. Nothing runs (the browser is never started); every test is reported as
              deployment_pending, with the two commits in its note.
  - unknown:  staging does not say (no endpoint, or no commit hash). The tests run, and a failed test whose last page
              (the one it failed on) answered 404 is deployment_pending (the page is not there yet) and reported as
              skipped; any other failure stays a failure, also one after an earlier 404 page.
Known limits: any 7 to 40 character hex value counts as a commit, so a staging that reports a hex build number makes
every run pending; a page opened with a #fragment or by a form POST is not matched, so its 404 stays a failure.
"""
import json
import re
import uuid
from pathlib import Path
from typing import Any

import httpx

from .playwright_runner import (EVIDENCE_ROOT, Classification, Deployment, PlaywrightRun, RunStatus, TestResult,
                                TestStatus, _finish, _now, run_playwright, save, target_problem)
from .validators import validate_collection, validate_spec

SHA = re.compile(r"[0-9a-f]{7,40}")


def staging_commit(base_url: str, timeout: float = 10) -> str | None:
    """The commit staging says it runs, or None when it does not say (or cannot be reached)."""
    if target_problem(base_url):
        return None  # never ask a production-looking address anything
    try:
        r = httpx.get(base_url.rstrip("/") + "/api/version", timeout=timeout, follow_redirects=False)
        commit = str(r.json().get("commit", "")).strip().lower() if r.status_code == 200 else ""
    except (httpx.HTTPError, ValueError, AttributeError):
        return None
    return commit if SHA.fullmatch(commit) else None


def deployment_of(commit: str | None, pr_head: str) -> Deployment:
    head = pr_head.strip().lower()
    if not commit or not SHA.fullmatch(head):
        return Deployment.unknown
    short = min(len(commit), len(head))  # staging may report a short hash
    return Deployment.deployed if commit[:short] == head[:short] else Deployment.pending


def page_not_there(test: TestResult) -> bool:
    """The page the test ended on (its last main-frame navigation) answered 404."""
    return bool(test.navigations) and f"GET {test.navigations[-1]} answered 404" in test.failed_requests


def run_against_staging(specs: dict[str, str], base_url: str, pr_head: str, **kwargs: Any) -> PlaywrightRun:
    """Checks what staging runs, then runs the specs (or not) and marks deployment_pending tests. Same arguments as
    run_playwright, plus the PR's head commit."""
    commit = staging_commit(base_url)
    deployment = deployment_of(commit, pr_head)
    checked = [(name, validate_spec(name, text)) for name, text in specs.items()]
    if deployment == Deployment.pending and checked and not any(res["errors"] for _, res in checked):
        run = run_playwright({}, base_url, **kwargs)  # refused for "no specs": records the run, starts no browser
        note = f"staging runs {(commit or '')[:12]}, the pull request's head is {pr_head.strip()[:12]}"
        tests = [TestResult(test_id=f"{name}:{t['line']}", title=str(t["title"]), file=name, line=t["line"],
                            status=TestStatus.skipped, classification=Classification.deployment_pending, note=note)
                 for name, res in checked for t in res["tests"]]
        run = run.model_copy(update={"status": RunStatus.completed, "reason": "not run: " + note, "tests": tests})
    else:  # also a pending run with a bad spec: run_playwright refuses it with the reason
        run = run_playwright(specs, base_url, **kwargs)
        if deployment == Deployment.unknown:
            for t in run.tests:
                if t.status != TestStatus.passed and page_not_there(t):
                    t.status, t.classification = TestStatus.skipped, Classification.deployment_pending
                    t.note = f"{t.navigations[-1]} answered 404 and staging does not say which commit it runs"
    run.deployment, run.staging_commit = deployment, commit
    save(run)
    return run


def newman_against_staging(collection_name: str, collection_text: str, base_url: str, pr_head: str, *,
                           run_id: str | None = None, **kwargs: Any) -> PlaywrightRun:
    """The same check for the Postman collection: staging on another commit runs no request, and every request is
    deployment_pending. Requests sent to the wrong code would pass or fail for reasons that say nothing about the
    pull request."""
    from .newman_runner import prepare, run_newman  # newman_runner imports this module's neighbours, not this one
    commit = staging_commit(base_url)
    deployment = deployment_of(commit, pr_head)
    if deployment == Deployment.pending and not validate_collection(collection_name, collection_text).get("errors"):
        titles, problems = prepare(json.loads(collection_text))
        if not problems:  # a collection with problems is refused by run_newman below, with the reason
            run_id = run_id or uuid.uuid4().hex[:12]
            run_dir = Path(kwargs.get("evidence_root", EVIDENCE_ROOT)) / kwargs.get("environment", "staging") / run_id
            note = f"staging runs {(commit or '')[:12]}, the pull request's head is {pr_head.strip()[:12]}"
            tests = [TestResult(test_id=f"{collection_name}:{n}", title=title, file=collection_name, line=n,
                                status=TestStatus.skipped, classification=Classification.deployment_pending, note=note)
                     for n, title in enumerate(titles.values(), 1)]
            run = PlaywrightRun(run_id=run_id, environment=kwargs.get("environment", "staging"), base_url=base_url,
                                browser="newman", status=RunStatus.completed, started_at=_now(),
                                evidence_dir=str(run_dir), reason="not run: " + note, tests=tests,
                                deployment=deployment, staging_commit=commit)
            return _finish(run, run_dir)
    run = run_newman(collection_name, collection_text, base_url, run_id=run_id, **kwargs)
    run.deployment, run.staging_commit = deployment, commit
    save(run)
    return run
