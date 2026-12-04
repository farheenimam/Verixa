"""T-046 Run Now (gate 1): `/api/runs`. Only a signed-in tester's click starts a test run; the press is recorded in
approvals before anything runs.
T-074: `/api/tickets` — gate 3 ticket draft approval, rejection and listing.
"""
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.redact import hide_secrets

from .agent_db import Approval, EvidenceRow, RiskAssessment, TestResultRow, TestRun
from .api import current_user, project_of
from .auth import _check_origin
from .db import Collection, SpecFile, User, get_db
from .playwright_runner import target_problem
from .settings import settings
from .run_store import evidence_path
from . import test_service

router = APIRouter(prefix="/api/runs")
tickets_router = APIRouter(prefix="/api/tickets")
FINISHED = ("scored", "needs_human_review")  # an analysis that reached gate 1


class RunIn(BaseModel):
    pr_number: int = Field(strict=True, ge=1, le=10_000_000)


@router.post("", status_code=202)
async def run_now(body: RunIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _check_origin(request)
    project = project_of(db, user)
    if not project:
        raise HTTPException(409, "Connect a repository first")
    base = settings.staging_base_url.strip().rstrip("/")
    if not base:
        raise HTTPException(409, "No staging address is set (STAGING_BASE_URL), so there is nowhere to run the tests")
    if problem := target_problem(base):
        raise HTTPException(409, f"Refused to run: {problem}")
    analysis = db.scalar(select(RiskAssessment).where(
        RiskAssessment.project_id == project.id, RiskAssessment.repo == project.repo,
        RiskAssessment.pr_number == body.pr_number).order_by(RiskAssessment.created_at.desc(), RiskAssessment.id.desc()))
    if not analysis or analysis.state not in FINISHED or not analysis.head_sha:
        raise HTTPException(409, "This pull request has no finished analysis yet, so it is not waiting for Run Now")
    has_tests = db.scalar(select(SpecFile.id).where(SpecFile.project_id == project.id).limit(1)) or \
        db.scalar(select(Collection.id).where(Collection.project_id == project.id))
    if not has_tests:
        raise HTTPException(409, "The Test Library is empty. Upload Playwright specs or a Postman collection first")
    key = (project.id, body.pr_number)
    if key in test_service.RUNNING:
        raise HTTPException(409, "Tests are already running for this pull request")
    test_service.RUNNING.add(key)  # no await since the check, so a double click cannot start two runs
    try:
        approval = Approval(project_id=project.id, repo=project.repo, pr_number=body.pr_number,
                            head_sha=analysis.head_sha, gate="run", approved_by=user.id, state="running")
        db.add(approval)
        db.commit()
        test_service.start(approval.id, project.id, project.repo, body.pr_number, analysis.head_sha, user.id, base)
    except Exception:
        test_service.RUNNING.discard(key)
        raise
    return {"approval_id": approval.id, "state": "running"}


@router.get("")
def runs(pr_number: int | None = Query(None, ge=1, le=10_000_000), limit: int = Query(5, ge=1, le=50),
         user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The newest Run Now presses, of one pull request or (T-062) of the whole repository, newest first, with results."""
    project = project_of(db, user)
    if not project:
        return {"items": []}
    where = [Approval.project_id == project.id, Approval.repo == project.repo, Approval.gate == "run"]
    if pr_number is not None:
        where.append(Approval.pr_number == pr_number)
    rows = db.scalars(select(Approval).where(*where).order_by(Approval.created_at.desc(), Approval.id.desc()).limit(limit)).all()
    return {"items": [test_service.summary(db, r) for r in rows]}


@router.get("/staging")
def staging_status(pr_number: int = Query(ge=1, le=10_000_000), user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    """Before Run Now: which commit staging runs and whether it is this pull request's analysed head. Tests sent to
    another commit can only come back deployment_pending, so the button says so before anything runs."""
    from .deployment_check import deployment_of, staging_commit
    project = project_of(db, user)
    base = settings.staging_base_url.strip().rstrip("/")
    if not project or not base or target_problem(base):
        return {"configured": False, "deployment": "unknown", "staging_commit": None, "head_sha": None}
    head = db.scalar(select(RiskAssessment.head_sha).where(
        RiskAssessment.project_id == project.id, RiskAssessment.pr_number == pr_number)
        .order_by(RiskAssessment.created_at.desc(), RiskAssessment.id.desc()).limit(1))
    commit = staging_commit(base, timeout=3)  # short: this only informs the button
    return {"configured": True, "deployment": deployment_of(commit, head or "").value,
            "staging_commit": commit, "head_sha": head}


TEXT_KINDS = ("console", "network")
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
MAX_LOG = 1_000_000  # characters of a log shown; the whole file stays on disk


@router.get("/{run_id}/evidence")
def evidence(run_id: str = Path(max_length=64), path: str = Query(max_length=500),
             user: User = Depends(current_user), db: Session = Depends(get_db)):
    """T-062: one evidence file of this account's run. Only files saved as evidence rows of that run, never outside its
    folder; 404 for anything else, including another account's run. Logs are shown with secrets hidden."""
    project = project_of(db, user)
    run = db.scalar(select(TestRun).where(TestRun.run_id == run_id))
    if not project or not run or run.project_id != project.id:
        raise HTTPException(404, "No such evidence")
    kind = db.scalar(select(EvidenceRow.kind).join(TestResultRow, EvidenceRow.result_id == TestResultRow.id)
                     .where(TestResultRow.run_id == run.id, EvidenceRow.path == path).limit(1))
    try:
        file = evidence_path(run, path)
    except ValueError:
        raise HTTPException(404, "No such evidence")
    if kind is None or not file.is_file():
        raise HTTPException(404, "No such evidence")
    if kind in TEXT_KINDS:
        with file.open(encoding="utf-8", errors="replace") as f:
            return PlainTextResponse(hide_secrets(f.read(MAX_LOG))[0])
    if kind == "screenshot" and file.suffix.lower() in IMAGES:
        return FileResponse(file, media_type=IMAGES[file.suffix.lower()])
    # anything else (a trace, or a spec's attachment named "screenshot" that is really .html or .js) is only ever a
    # download: served inline from this origin it could run script with the tester's session
    return FileResponse(file, media_type="application/octet-stream", filename=f"{run_id}-{file.name}")


# ------------------------- T-074: gate 3, ticket drafts -------------------------

@tickets_router.get("")
def list_ticket_drafts(pr_number: int | None = Query(None, ge=1, le=10_000_000),
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The account's ticket drafts, newest first, optionally filtered by pull request."""
    project = project_of(db, user)
    if not project:
        return {"items": []}
    from . import ticket_service
    return {"items": ticket_service.list_drafts(db, project.id, pr_number)}


@tickets_router.get("/{draft_id}")
def ticket_draft(draft_id: int = Path(ge=1), user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = project_of(db, user)
    if not project:
        raise HTTPException(404, "Ticket draft not found")
    from . import ticket_service
    draft = ticket_service.get_draft(db, project.id, draft_id)
    if not draft:
        raise HTTPException(404, "Ticket draft not found")
    return draft


class RejectIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@tickets_router.post("/{draft_id}/approve", status_code=200)
def approve_ticket_draft(request: Request, draft_id: int = Path(ge=1),
                         user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Gate 3: file the draft to Jira. Only a signed-in tester of this project can press it."""
    _check_origin(request)
    from . import ticket_service
    return ticket_service.approve_ticket(db, user, draft_id)


@tickets_router.post("/{draft_id}/reject", status_code=204)
def reject_ticket_draft(body: RejectIn, request: Request, draft_id: int = Path(ge=1),
                        user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Gate 3: refuse the draft; the ticket is never filed. A reason is required, so the audit says why."""
    _check_origin(request)
    from . import ticket_service
    ticket_service.reject_ticket(db, user, draft_id, body.reason)
    return PlainTextResponse("", status_code=204)
