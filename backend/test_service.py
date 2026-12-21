"""T-046 Run Now (gate 1): the tester's click is the only thing that starts a test run.

Flow
    POST /api/runs {pr_number}        approvals row (gate "run", who, which commit) written before anything runs
      -> ADK session of the pull request resumed from awaiting_run to running (agents/runner.py set_run_state)
      -> background task, off the event loop:
           Playwright specs of the Test Library: run_against_staging (T-043) -> classify_run (T-044) -> retry_timeouts (T-045)
           Postman collection: run_newman (T-042) -> classify_run
           each saved with save_run (T-061), linked to the approval, then write_bundles (T-064) for the Report Agent
      -> approval and session marked results_ready (or failed, with the reason)
"""
import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select

from agents.trace import mask, trace

from . import coverage_gaps, draft_service, evidence_bundle, jira_board, run_store, ticket_service
from .agent_db import Approval, RiskAssessment, TestRun, _iso
from .db import Collection, SessionLocal, SpecFile
from .deployment_check import run_against_staging, run_api_against_staging, staging_down
from .failure_classifier import classify_run
from .playwright_runner import PlaywrightRun
from .settings import settings
from .test_selection import collection_words, risk_of, select as select_tests, spec_words
from .timeout_retry import retry_timeouts

log = logging.getLogger(__name__)


class CannotRun(Exception):
    """T-054: nothing could run. The message is written for the person who pressed Run Now."""


# shortcut: in-process only, so one server; a second server would need a database lock on the approval row
RUNNING: set[tuple[int, int]] = set()   # (project_id, pr_number) with a run going in this process
_TASKS: set[asyncio.Task] = set()        # keeps the background tasks alive until they finish
# T-062: each press's steps in words, shown while it runs. shortcut: memory only, lost on restart (the run then reads
# interrupted and its saved results are the record); save them in a table if steps must outlive the server
STEPS: dict[int, list[dict]] = {}


def step(approval_id: int, text: str, level: str = "info") -> None:
    STEPS.setdefault(approval_id, []).append({"at": datetime.now(timezone.utc).isoformat(), "text": text, "level": level})
    del STEPS[approval_id][:-50]


def session_key(project_id: int, pr_number: int) -> str:
    return f"gate1-{project_id}-{pr_number}"


async def set_state(project_id: int, pr_number: int, state: str, **extra) -> None:
    """The ADK session's run state. Never stops a run: the approval row is the record the dashboard reads."""
    try:
        from .analysis_service import load_runner
        await load_runner()  # imports the agents and points ADK at the app's database, once
        from agents import runner
        await runner.set_run_state(session_key(project_id, pr_number), state, **extra)
    except Exception as exc:
        log.warning("run state %s for %s#%s not saved: %s", state, project_id, pr_number, type(exc).__name__)


def library(project_id: int) -> tuple[dict[str, str], tuple[str, str] | None]:
    """The project's uploaded Playwright specs and Postman collection, as the runners take them."""
    with SessionLocal() as db:
        specs = {s.name: s.content for s in db.scalars(select(SpecFile).where(SpecFile.project_id == project_id))}
        col = db.scalar(select(Collection).where(Collection.project_id == project_id))
        return specs, (col.name, col.content) if col else None


def risk_for(project_id: int, pr_number: int, head_sha: str):
    """T-040: the newest saved analysis of this commit (or, failing that, of the pull request) as selection input."""
    with SessionLocal() as db:
        q = select(RiskAssessment).where(RiskAssessment.project_id == project_id, RiskAssessment.pr_number == pr_number)
        row = db.scalar(q.where(RiskAssessment.head_sha == head_sha).order_by(RiskAssessment.id.desc()))             or db.scalar(q.order_by(RiskAssessment.id.desc()))
        return risk_of(row)


def _finish(approval_id: int, state: str, note: str | None) -> None:
    with SessionLocal() as db:
        row = db.get(Approval, approval_id)
        if row:
            row.state, row.note, row.finished_at = state, note, datetime.now(timezone.utc)
            db.commit()


async def execute(approval_id: int, project_id: int, repo: str, pr_number: int, head_sha: str, user_id: int,
                  base_url: str) -> None:
    """Runs everything the Test Library has for this pull request. Never raises: a failure is saved on the approval."""
    pr_id = f"{repo}#{pr_number}"
    key = (project_id, pr_number)
    try:
        await set_state(project_id, pr_number, "running", approval_id=approval_id)
        specs, collection = await asyncio.to_thread(library, project_id)
        # T-040: only what the risk output points at (High risk, no analysis or no match: everything), with the reason
        risk = await asyncio.to_thread(risk_for, project_id, pr_number, head_sha)
        selection = select_tests(risk, specs, collection)
        trace("tests.selected", pr_id, approval_id=approval_id, mode=selection.mode.value,
              run=[c.name for c in selection.choices if c.run], skipped=[c.name for c in selection.choices if not c.run])
        # T-047: what the change touches that no test covers, worked out on the whole library before selection trims it
        gap_report = coverage_gaps.detect(risk, specs, collection)
        trace("tests.gaps", pr_id, approval_id=approval_id, gaps=[g.area for g in gap_report.gaps], more=gap_report.more)
        # T-104: what the tests left out are about, so a Jira task they belong to is not called done without them
        left_out = [spec_words(c.name, specs[c.name]) if c.kind == "spec" else collection_words(collection[1] if collection else "")
                    for c in selection.choices if not c.run]
        specs = selection.specs(specs)
        if collection and not selection.runs_collection():
            collection = None
        trace("tests.start", pr_id, approval_id=approval_id, specs=len(specs), collection=bool(collection))
        step(approval_id, f"Run Now pressed for #{pr_number}: {len(specs)} spec file{'' if len(specs) == 1 else 's'}"
                          f"{' and a Postman collection' if collection else ''} to run on {base_url}")
        step(approval_id, selection.summary())
        step(approval_id, gap_report.summary(), "warn" if gap_report.gaps else "info")
        if (specs or collection) and (down := await asyncio.to_thread(staging_down, base_url)):
            raise CannotRun(down)
        limit = settings.run_time_limit_minutes * 60
        runs: list[PlaywrightRun] = []
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        if specs:
            step(approval_id, "Checking which commit staging runs, then running the UI tests (Playwright)")
            run = await asyncio.to_thread(run_against_staging, specs, base_url, head_sha,
                                          run_id=f"a{approval_id}-ui-{stamp}", timeout_s=limit)
            step(approval_id, _counted("UI tests", run), _tone(run))
            run = await classify_run(run)
            timed = sum(1 for t in run.tests if t.classification and t.classification.value == "timeout")
            if timed:
                step(approval_id, f"Retrying {timed} timed-out test{'' if timed == 1 else 's'} once")
            runs.append(await retry_timeouts(run, specs, timeout_s=limit))
        if collection:
            step(approval_id, f"Running the API tests (Newman, {collection[0]})")
            run = await asyncio.to_thread(run_api_against_staging, collection[0], collection[1], base_url, head_sha,
                                          run_id=f"a{approval_id}-api-{stamp}", timeout_s=limit)
            step(approval_id, _counted("API requests", run), _tone(run))
            runs.append(await classify_run(run))
        for run in runs:
            run_id = run.run_id
            await asyncio.to_thread(run_store.save_run, run, project_id=project_id, repo=repo, pr_number=pr_number,
                                    head_sha=head_sha, triggered_by=user_id)
            await asyncio.to_thread(_link, run_id, approval_id)
            await asyncio.to_thread(evidence_bundle.write_bundles, run_id)
        if gap_report.gaps:  # T-048: a checked draft per gap, waiting for a person at gate 2
            step(approval_id, f"Drafting tests for {len(gap_report.gaps)} coverage gap(s)")
            try:
                _, drafted = await draft_service.draft_pr(project_id, repo, pr_number)
                ok = sum(1 for d in drafted if d.compiled)
                step(approval_id, f"Drafted {len(drafted)} test(s), {ok} compiled; they wait for your approval (gate 2)",
                     "ok" if ok == len(drafted) else "warn")
            except Exception as exc:  # drafting never costs the run its results
                log.warning("drafting for %s failed: %s", pr_id, type(exc).__name__)
                step(approval_id, f"Drafting tests stopped: {mask(type(exc).__name__)}", "warn")
        bugs = sum(1 for r in runs for t in r.tests if t.classification and t.classification.value == "real_bug")
        if bugs:  # T-072: the Report Agent drafts one ticket per real bug, waiting for a person at gate 3
            step(approval_id, f"Report Agent is writing the root cause and a ticket for {bugs} real bug{'' if bugs == 1 else 's'}")
            written = 0
            for run in runs:
                try:
                    written += len(await ticket_service.draft_run(run.run_id))
                except Exception as exc:  # tickets never cost the run its results
                    log.warning("tickets for %s failed: %s", run.run_id, type(exc).__name__)
            step(approval_id, f"{written} ticket draft{'' if written == 1 else 's'} written. Nothing is filed in Jira without your "
                              "approval (gate 3), or the automatic filing allowed on the Jira board", "ok" if written == bugs else "warn")
        try:
            for text, level in await asyncio.to_thread(jira_board.after_run, project_id, approval_id, left_out):
                step(approval_id, text, level)
        except Exception as exc:  # Jira never costs the run its results
            log.exception("updating Jira after %s failed", pr_id)
            step(approval_id, f"Updating Jira stopped: {mask(type(exc).__name__)}", "warn")
        step(approval_id, f"Results saved; {bugs} real bug{'' if bugs == 1 else 's'} sent to the Report Agent",
             "warn" if bugs else "ok")
        refused = [r.reason or r.status.value for r in runs if r.status.value != "completed"]
        note = "; ".join(refused)[:1000] or None
        # T-054: a run stopped by its time limit still has the results of the tests that finished
        state = "failed" if refused and not any(r.tests for r in runs) else "results_ready"
        await asyncio.to_thread(_finish, approval_id, state, mask(note) if note else None)
        await set_state(project_id, pr_number, state, approval_id=approval_id)
        trace("tests.end", pr_id, approval_id=approval_id, state=state, runs=len(runs))
    except Exception as exc:
        log.exception("Run Now %s for %s failed", approval_id, pr_id)
        message = mask(str(exc) if isinstance(exc, CannotRun) else f"{type(exc).__name__}: {exc}")[:500]
        await asyncio.to_thread(_finish, approval_id, "failed", message)
        await set_state(project_id, pr_number, "failed", approval_id=approval_id)
        trace("tests.failed", pr_id, approval_id=approval_id, error=message)
        step(approval_id, f"The run stopped: {message}", "error")
    finally:
        RUNNING.discard(key)


def _counted(what: str, run: PlaywrightRun) -> str:
    if run.status.value != "completed" and not run.tests:
        return f"{what} did not run: {mask(run.reason or run.status.value)[:300]}"
    pending = sum(1 for t in run.tests if t.classification and t.classification.value == "deployment_pending")
    passed = sum(1 for t in run.tests if t.status.value == "passed")
    skipped = sum(1 for t in run.tests if t.status.value == "skipped") - pending
    failed = len(run.tests) - passed - skipped - pending
    ended = "finished" if run.status.value == "completed" else f"did not finish ({mask(run.reason or run.status.value)[:300]})"
    return f"{what} {ended}: {passed} passed, {failed} failed, {pending} deployment pending, {skipped} skipped"


def _tone(run: PlaywrightRun) -> str:
    return "error" if run.status.value != "completed" else "warn" if any(t.status.value not in ("passed", "skipped") for t in run.tests) else "ok"


def _link(run_id: str, approval_id: int) -> None:
    with SessionLocal() as db:
        row = db.scalar(select(TestRun).where(TestRun.run_id == run_id))
        if row:
            row.approval_id = approval_id
            db.commit()


def start(approval_id: int, project_id: int, repo: str, pr_number: int, head_sha: str, user_id: int, base_url: str) -> None:
    """Starts execute() in the background. The caller has already checked RUNNING and added the key."""
    task = asyncio.get_running_loop().create_task(
        execute(approval_id, project_id, repo, pr_number, head_sha, user_id, base_url))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


def summary(db, approval: Approval) -> dict:
    """One Run Now press as the dashboard shows it: state, counts by outcome, and its saved runs."""
    runs = db.scalars(select(TestRun).where(TestRun.approval_id == approval.id).order_by(TestRun.id)).all()
    loaded = [run_store.load_run(r.run_id, session=db) for r in runs]
    counts = {"passed": 0, "failed": 0, "skipped": 0, "deployment_pending": 0, "real_bug": 0}
    for run in loaded:
        for t in (run or {}).get("results", []):
            if t["classification"] == "deployment_pending":
                counts["deployment_pending"] += 1
            else:  # timedOut and interrupted are failures too (a test that timed out twice is a real bug, D-020)
                counts[t["status"] if t["status"] in ("passed", "skipped") else "failed"] += 1
            if t["classification"] == "real_bug":
                counts["real_bug"] += 1
    state = approval.state
    if state == "running" and (approval.project_id, approval.pr_number) not in RUNNING:
        state = "interrupted"  # the server stopped mid-run; Run Now again starts a new one
    return {
        "approval_id": approval.id, "pr_number": approval.pr_number, "head_sha": approval.head_sha,
        "state": state, "note": approval.note, "approved_by": approval.approved_by,
        "created_at": _iso(approval.created_at),
        "finished_at": _iso(approval.finished_at),
        "counts": counts,
        "steps": list(STEPS.get(approval.id, [])),
        "runs": [{"run_id": r["run_id"], "kind": r["kind"], "status": r["status"], "reason": r["reason"],
                  "deployment": r["deployment"], "results": r["results"]} for r in loaded if r],
    }
