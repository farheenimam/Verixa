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
import re
from collections.abc import Callable
from typing import Any

import httpx

from .playwright_runner import (Classification, Deployment, PlaywrightRun, RunStatus, TestResult, TestStatus,
                                run_playwright, save, target_problem)
from .newman_runner import run_newman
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


def staging_down(base_url: str, timeout: float = 30) -> str | None:
    """T-054: why nothing can run, when staging does not answer at all. Any answer counts, also an error page.
    Asked twice, because a staging that sleeps when idle can drop the first request."""
    error = ""
    for _ in range(2):
        try:
            httpx.get(base_url, timeout=timeout, follow_redirects=False)
            return None
        except httpx.HTTPError as exc:
            error = type(exc).__name__
    return (f"Staging did not answer at {base_url} ({error}), so no test ran and nothing was reported as a bug. "
            "Start it, or check STAGING_BASE_URL, and press Run Now again")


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
    checked = [(name, validate_spec(name, text)) for name, text in specs.items()]
    planned = None if not checked or any(res["errors"] for _, res in checked) else \
        [(name, t["line"], str(t["title"])) for name, res in checked for t in res["tests"]]
    return _against(base_url, pr_head, planned, lambda: run_playwright({}, base_url, **kwargs),
                    lambda: run_playwright(specs, base_url, **kwargs))


def run_api_against_staging(name: str, text: str, base_url: str, pr_head: str, **kwargs: Any) -> PlaywrightRun:
    """T-054: the same for the Postman collection. Same arguments as run_newman, plus the PR's head commit."""
    checked = validate_collection(name, text)
    planned = None if checked.get("errors") else \
        [(name, n, " / ".join(filter(None, (r["folder"], r["name"])))) for n, r in enumerate(checked["requests"], 1)]
    return _against(base_url, pr_head, planned, lambda: run_newman(name, "", base_url, **kwargs),
                    lambda: run_newman(name, text, base_url, **kwargs))


def _against(base_url: str, pr_head: str, planned: list[tuple[str, int, str]] | None,
             record: Callable[[], PlaywrightRun], execute: Callable[[], PlaywrightRun]) -> PlaywrightRun:
    """planned: (file, line, title) of every test, None when the library checks refuse them. record saves a run without
    starting anything; execute really runs the tests."""
    commit = staging_commit(base_url)
    deployment = deployment_of(commit, pr_head)
    if deployment == Deployment.pending and planned:
        note = f"staging runs {(commit or '')[:12]}, the pull request's head is {pr_head.strip()[:12]}"
        tests = [TestResult(test_id=f"{file}:{line}", title=title, file=file, line=line, status=TestStatus.skipped,
                            classification=Classification.deployment_pending, note=note) for file, line, title in planned]
        run = record().model_copy(update={"status": RunStatus.completed, "reason": "not run: " + note, "tests": tests})
    else:  # also a pending run with a bad file: the runner refuses it with the reason
        run = execute()
        if deployment == Deployment.unknown:
            for t in run.tests:
                if t.status != TestStatus.passed and page_not_there(t):
                    t.status, t.classification = TestStatus.skipped, Classification.deployment_pending
                    t.note = f"{t.navigations[-1]} answered 404 and staging does not say which commit it runs"
    run.deployment, run.staging_commit = deployment, commit
    save(run)
    return run
