"""T-048 `/api/drafts`: the tests the Test Agent drafted for a pull request's coverage gaps.
T-049 gate 2: a drafted test joins the Test Library only when a person approves it here.

    POST /api/drafts/{id}/approve   {content?}  the approval (approvals, gate "tests") and the library change are one
                                                transaction: a spec file is added under the draft's name, a request goes
                                                into a "Verixa drafts" folder of the project's collection (or becomes
                                                the collection when there is none). An edited draft is checked again
                                                (compiled or parsed) and refused if it fails.
    POST /api/drafts/{id}/reject    {note}      recorded with the reason; nothing reaches the library.
A draft is decided once: a decided draft cannot be approved or rejected again.
"""
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.trace import trace

from .agent_db import Approval, RiskAssessment, TestDraft
from .api import ApplyIn, CollectionIn, SpecIn, _apply, can, project_of
from .auth import _check_origin
from .coverage_gaps import Kind
from .db import Collection, User, get_db
from .test_drafts import check
from . import draft_service

DRAFTS_FOLDER = "Verixa drafts"

router = APIRouter(prefix="/api/drafts")
DRAFTING: set[tuple[int, int]] = set()  # (project_id, pr_number) being drafted in this process
FINISHED = ("scored", "needs_human_review")


class DraftIn(BaseModel):
    pr_number: int = Field(strict=True, ge=1, le=10_000_000)


@router.get("")
def drafts(pr_number: int = Query(ge=1, le=10_000_000), user: User = Depends(can("view_tests")), db: Session = Depends(get_db)):
    """This pull request's drafts, newest first: pending ones wait for gate 2."""
    project = project_of(db, user)
    if not project:
        return {"items": []}
    rows = db.scalars(select(TestDraft).where(TestDraft.project_id == project.id, TestDraft.repo == project.repo,
                                              TestDraft.pr_number == pr_number)
                      .order_by(TestDraft.created_at.desc(), TestDraft.id.desc()).limit(50)).all()
    return {"items": [draft_service.to_json(r) for r in rows]}


@router.post("")
async def draft_now(body: DraftIn, request: Request, user: User = Depends(can("manage_tests")), db: Session = Depends(get_db)):
    """Drafts a test for every coverage gap of the newest analysis. Replaces this pull request's pending drafts."""
    _check_origin(request)
    project = project_of(db, user)
    if not project:
        raise HTTPException(409, "Connect a repository first")
    analysis = db.scalar(select(RiskAssessment).where(
        RiskAssessment.project_id == project.id, RiskAssessment.repo == project.repo,
        RiskAssessment.pr_number == body.pr_number).order_by(RiskAssessment.created_at.desc(), RiskAssessment.id.desc()))
    if not analysis or analysis.state not in FINISHED:
        raise HTTPException(409, "This pull request has no finished analysis yet, so there are no gaps to draft for")
    key = (project.id, body.pr_number)
    if key in DRAFTING:
        raise HTTPException(409, "Tests are already being drafted for this pull request")
    DRAFTING.add(key)
    try:
        report, rows = await draft_service.draft_pr(project.id, project.repo, body.pr_number)
    finally:
        DRAFTING.discard(key)
    return {"gaps": report.model_dump(mode="json"), "items": [draft_service.to_json(r) for r in rows]}


class ApproveIn(BaseModel):
    content: str | None = Field(default=None, max_length=50_000)  # the draft as the person edited it, if they did


class RejectIn(BaseModel):
    note: str = Field(min_length=1, max_length=1000)


def _own_draft(db: Session, user: User, draft_id: int) -> TestDraft:
    project = project_of(db, user)
    row = db.get(TestDraft, draft_id)
    if not project or not row or row.project_id != project.id or row.repo != project.repo:
        raise HTTPException(404, "No such draft")
    if row.state != "pending":
        raise HTTPException(409, f"This draft was already {row.state}")
    return row


def _merged_collection(db: Session, project_id: int, draft_text: str) -> CollectionIn:
    """The project's collection with the drafted request added to the drafts folder, or the draft as the collection."""
    current = db.scalar(select(Collection).where(Collection.project_id == project_id))
    drafted = json.loads(draft_text)
    if current is None:
        return CollectionIn(name="verixa-drafts.postman_collection.json", text=draft_text)
    data = json.loads(current.content)
    items = data.setdefault("item", [])
    folder = next((i for i in items if isinstance(i, dict) and i.get("name") == DRAFTS_FOLDER and "item" in i), None)
    if folder is None:
        folder = {"name": DRAFTS_FOLDER, "item": []}
        items.append(folder)
    names = {i.get("name") for i in folder["item"] if isinstance(i, dict)}
    for item in drafted.get("item", []):
        if item.get("name") in names:
            raise HTTPException(409, f'The collection already has a drafted request named "{item.get("name")}"')
        folder["item"].append(item)
    return CollectionIn(name=current.name, text=json.dumps(data, indent=2), revision=current.revision)


@router.post("/{draft_id}/approve")
def approve(body: ApproveIn, request: Request, draft_id: int = Path(ge=1, le=2**31 - 1),
            user: User = Depends(can("manage_tests")), db: Session = Depends(get_db)):
    _check_origin(request)
    row = _own_draft(db, user, draft_id)
    content = row.content if body.content is None else body.content.replace("\r\n", "\n")
    if body.content is not None or not row.compiled:
        result = check(Kind(row.kind), row.name, content)
        if not result.ok:
            raise HTTPException(422, {"errors": result.errors})
    when = datetime.now(timezone.utc)
    approval = Approval(project_id=row.project_id, repo=row.repo, pr_number=row.pr_number, head_sha=row.head_sha,
                        gate="tests", approved_by=user.id, state="approved", note=f"draft {row.id}: {row.name}"[:1000],
                        finished_at=when)
    db.add(approval)
    db.flush()
    row.state, row.content, row.approval_id, row.decided_by, row.decided_at = "approved", content, approval.id, user.id, when
    row.compiled, row.errors = True, None
    # one commit for the approval, the draft and the library: _apply commits, or rolls all of it back on a refusal
    if row.kind == Kind.ui.value:
        try:
            summary = _apply(db, user, ApplyIn(specs=[SpecIn(name=row.name, text=content)]))
        except HTTPException as exc:
            if exc.status_code == 409:
                raise HTTPException(409, f'The Test Library already has a file named "{row.name}"')
            raise
    else:
        summary = _apply(db, user, ApplyIn(collection=_merged_collection(db, row.project_id, content)))
    trace("gate.tests_approved", f"{row.repo}#{row.pr_number}", draft_id=row.id, approval_id=approval.id, kind=row.kind)
    db.refresh(row)
    return {"draft": draft_service.to_json(row), "library": summary}


@router.post("/{draft_id}/reject")
def reject(body: RejectIn, request: Request, draft_id: int = Path(ge=1, le=2**31 - 1),
           user: User = Depends(can("manage_tests")), db: Session = Depends(get_db)):
    _check_origin(request)
    row = _own_draft(db, user, draft_id)
    when = datetime.now(timezone.utc)
    note = " ".join(body.note.split())[:1000]
    approval = Approval(project_id=row.project_id, repo=row.repo, pr_number=row.pr_number, head_sha=row.head_sha,
                        gate="tests", approved_by=user.id, state="rejected", note=f"draft {row.id}: {note}"[:1000],
                        finished_at=when)
    db.add(approval)
    db.flush()
    row.state, row.note, row.approval_id, row.decided_by, row.decided_at = "rejected", note, approval.id, user.id, when
    db.commit()
    trace("gate.tests_rejected", f"{row.repo}#{row.pr_number}", draft_id=row.id, approval_id=approval.id)
    db.refresh(row)
    return {"draft": draft_service.to_json(row)}
