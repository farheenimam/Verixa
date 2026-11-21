"""T-046 Run Now (gate 1): `/api/runs`. Only a signed-in tester's click starts a test run; the press is recorded in
approvals before anything runs."""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .agent_db import Approval, RiskAssessment
from .api import current_user, project_of
from .auth import _check_origin
from .db import Collection, SpecFile, User, get_db
from .playwright_runner import target_problem
from .settings import settings
from . import test_service

router = APIRouter(prefix="/api/runs")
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
def runs(pr_number: int = Query(ge=1, le=10_000_000), limit: int = Query(5, ge=1, le=50),
         user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The newest Run Now presses of one pull request, newest first, with their results."""
    project = project_of(db, user)
    if not project:
        return {"items": []}
    rows = db.scalars(select(Approval).where(Approval.project_id == project.id, Approval.repo == project.repo,
                                             Approval.pr_number == pr_number, Approval.gate == "run")
                      .order_by(Approval.created_at.desc(), Approval.id.desc()).limit(limit)).all()
    return {"items": [test_service.summary(db, r) for r in rows]}
