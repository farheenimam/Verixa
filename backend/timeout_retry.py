"""Timeout retry (T-045). A test classified timeout (backend/failure_classifier.py) is run once more, never twice.

Only the spec files that hold a timed-out test are run again, against the same staging address, with the evidence in
the same run folder under retry/1/ (paths in the result are made relative to the run folder, so both attempts' evidence
stays reachable). For each retried test:
- passes the second time: passed, with a note that the first try timed out (a passing glitch, not a bug)
- times out again: real_bug, because a test that runs out of time on both tries fails every time (D-020)
- fails another way: classified by the rules (or the model) like any failure
The first attempt is kept on the result (first_try) with its own evidence."""
import asyncio
from pathlib import Path
from typing import Any

from agents.redact import hide_secrets
from backend.failure_classifier import by_model, by_rules
from backend.playwright_runner import Classification, PlaywrightRun, TestResult, TestStatus, run_playwright, save

RETRY_DIR = ("retry", "1")  # environment folder and run id of the retry, inside the first run's folder


def _moved(r: TestResult, prefix: str) -> TestResult:
    """The retry's result with its evidence paths made relative to the first run's folder."""
    return r.model_copy(update={"screenshots": [f"{prefix}/{s}" for s in r.screenshots],
                                "trace": f"{prefix}/{r.trace}" if r.trace else None,
                                "log": f"{prefix}/{r.log}" if r.log else None,
                                "network": f"{prefix}/{r.network}" if r.network else None})


async def retry_timeouts(run: PlaywrightRun, specs: dict[str, str], **kwargs: Any) -> PlaywrightRun:
    """Runs every test classified timeout once more and updates the run in place, then saves it.
    kwargs go to run_playwright (headed, timeout_s, test_timeout_ms)."""
    timed = [i for i, t in enumerate(run.tests) if t.classification == Classification.timeout and t.attempts == 1]
    if not timed:
        return run
    firsts = {i: run.tests[i].model_copy() for i in timed}
    for i in timed:  # marked before running, so a crash below can never lead to a third run
        run.tests[i].attempts = 2
    # shortcut: the whole spec file runs again, so its other tests repeat too (their results are dropped);
    # add a title filter to run_playwright when specs with side effects (orders, sign-ups) share a file with slow tests
    files = {run.tests[i].file for i in timed}
    again = await asyncio.to_thread(run_playwright, {n: s for n, s in specs.items() if n in files}, run.base_url,
                                    run_id=RETRY_DIR[1], environment=RETRY_DIR[0],
                                    evidence_root=Path(run.evidence_dir), **kwargs)
    prefix = "/".join(RETRY_DIR)
    found = {(r.file, r.line, r.title): r for r in again.tests}  # same spec text, so lines match; titles can repeat
    for i in timed:
        first = firsts[i]
        r = found.get((first.file, first.line, first.title))
        if r is None or r.status == TestStatus.skipped:  # not run again: refused, stopped, or skipped by the spec
            why = again.reason or again.status.value if r is None else "the spec skipped it"
            run.tests[i].note = hide_secrets(f"{first.note}; the retry did not run it: {why}")[0]
            continue
        cls: Classification | None
        if r.status == TestStatus.passed:
            cls, note = None, f"passed on the second try; the first try timed out ({first.note})"
        else:
            cls, note = by_rules(r) or await by_model(r)
            if cls == Classification.timeout:
                cls, note = Classification.real_bug, f"timed out on both tries, so it fails every time: {note}"
        run.tests[i] = _moved(r, prefix).model_copy(update={
            "test_id": first.test_id, "attempts": 2, "first_try": first,
            "classification": cls, "note": hide_secrets(note)[0]})
    save(run)
    return run
