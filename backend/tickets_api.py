"""T-072 `/api/tickets`: the Report Agent's ticket drafts, one per real bug, waiting for gate 3.
T-074 gate 3: nothing is filed in Jira until a person approves the ticket here.

    POST /api/tickets/{id}/approve  {title?, summary?}  the approval is written first (approvals, gate "ticket"), then
                                                        the ticket is filed through T-073 (jira_filing.file_approved:
                                                        the account's Atlassian link, else the .env fallback) and the
                                                        Jira key stored. When Jira refuses or cannot be reached the
                                                        approval stands, the error is kept and shown, and
    POST /api/tickets/{id}/file                          files it again (only an approved, unfiled ticket).
    POST /api/tickets/{id}/edit     {title?, summary?}   saves a correction and decides nothing (T-103).
    POST /api/tickets/{id}/reject   {note}               recorded with the reason; nothing is filed.
A person may correct the title and summary before approving; secrets are hidden again in what they wrote.
"""
import json
from contextlib import contextmanager
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.redact import redact
from agents.trace import trace

from .agent_db import Approval, Ticket, TestRun
from .access import owner_of, permissions_of
from .api import can, project_of
from .auth import _check_origin
from .db import Project, User, get_db
from . import jira_board, jira_filing, ticket_service

router = APIRouter(prefix="/api/tickets")
DRAFTING: set[str] = set()  # run ids being drafted in this process
FILING: set[int] = set()     # ticket ids being approved or filed in this process: a double click files once


class RedraftIn(BaseModel):
    run_id: str = Field(min_length=1, max_length=64)


@router.get("")
def tickets(pr_number: int | None = Query(None, ge=1, le=10_000_000), user: User = Depends(can("view_bugs")),
            db: Session = Depends(get_db)):
    """The account's ticket drafts, of one pull request or the whole repository, newest first."""
    project = project_of(db, user)
    if not project:
        return {"items": []}
    q = (select(Ticket, TestRun.run_id).join(TestRun, Ticket.run_id == TestRun.id)
         .where(Ticket.project_id == project.id, Ticket.repo == project.repo))
    if pr_number is not None:
        q = q.where(Ticket.pr_number == pr_number)
    rows = db.execute(q.order_by(Ticket.created_at.desc(), Ticket.id.desc()).limit(100)).all()
    return {"items": [ticket_service.to_json(t, run_id) for t, run_id in rows]}


@router.post("/draft")
async def redraft(body: RedraftIn, request: Request, user: User = Depends(can("create_bugs")), db: Session = Depends(get_db)):
    """Drafts the tickets of one of the account's saved runs again (tickets still in draft are replaced)."""
    _check_origin(request)
    project = project_of(db, user)
    run = db.scalar(select(TestRun).where(TestRun.run_id == body.run_id))
    if not project or not run or run.project_id != project.id:
        raise HTTPException(404, "No such run")
    if body.run_id in DRAFTING:
        raise HTTPException(409, "The tickets of this run are already being drafted")
    DRAFTING.add(body.run_id)
    try:
        rows = await ticket_service.draft_run(body.run_id)
    finally:
        DRAFTING.discard(body.run_id)
    return {"items": [ticket_service.to_json(r, body.run_id) for r in rows]}


def own_ticket(db: Session, user: User, ticket_id: int) -> Ticket:
    project = project_of(db, user)
    row = db.get(Ticket, ticket_id)
    if not project or not row or row.project_id != project.id or row.repo != project.repo:
        raise HTTPException(404, "No such ticket")
    return row


@router.get("/{ticket_id}")
def ticket(ticket_id: int = Path(ge=1, le=2**31 - 1), user: User = Depends(can("view_bugs")), db: Session = Depends(get_db)):
    row = own_ticket(db, user, ticket_id)
    run_id = db.scalar(select(TestRun.run_id).where(TestRun.id == row.run_id))
    return ticket_service.to_json(row, run_id)


class ApproveIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    summary: str | None = Field(default=None, min_length=1, max_length=300)


class RejectIn(BaseModel):
    note: str = Field(min_length=1, max_length=1000)


def _correct(row: Ticket, body: ApproveIn) -> None:
    """The person's correction, cleaned like everything else."""
    data = json.loads(row.draft)
    if body.title is not None:
        data["title"] = " ".join(redact(body.title)[0].split())[:120]
    if body.summary is not None:
        data["summary"] = " ".join(redact(body.summary)[0].split())[:300]
    row.draft, row.title = json.dumps(data), data["title"][:255]


@router.post("/{ticket_id}/edit")
def edit(body: ApproveIn, request: Request, ticket_id: int = Path(ge=1, le=2**31 - 1),
         user: User = Depends(can("edit_bugs")), db: Session = Depends(get_db)):
    _check_origin(request)
    with _one_at_a_time(ticket_id):
        row = own_ticket(db, user, ticket_id)
        if row.state != "draft":
            raise HTTPException(409, f"This ticket was already {row.state}")
        _correct(row, body)
        db.commit()
        return _response(db, row)


def file_ticket(db: Session, owner: User, row: Ticket, approval: Approval) -> None:
    """Files the approved ticket and stores the key, or keeps Jira's refusal on the ticket. Never raises for Jira."""
    from agents.ticket import TicketDraft, description
    project = db.get(Project, row.project_id)
    t = TicketDraft.model_validate_json(row.draft)
    try:
        issue = jira_filing.JiraIssue(project_key=project.jira_key if project else "", summary=t.title,
                                      description=description(t), labels=t.labels)
        filed = jira_filing.file_approved(approval, issue, jira_filing.filer_for(db, owner))
    except (jira_filing.JiraError, ValueError, httpx.HTTPError) as exc:  # ValueError: a key Jira would refuse anyway
        reason = str(exc) if not isinstance(exc, httpx.HTTPError) else f"could not reach Atlassian ({type(exc).__name__})"
        row.note = redact(f"Approved, but not filed: {reason}")[0][:1000]
        trace("gate.ticket_filing_failed", f"{row.repo}#{row.pr_number}", ticket_id=row.id, error=row.note)
    else:
        row.state, row.jira_key, row.jira_url, row.filed_by = "filed", filed.key, filed.url, filed.filed_by
        row.filed_at, row.note = datetime.now(timezone.utc), None
        trace("gate.ticket_filed", f"{row.repo}#{row.pr_number}", ticket_id=row.id, jira_key=filed.key)
        if project:
            jira_board.place(db, owner, project, filed.key)
            jira_board.attach_screenshot(db, owner, filed.key, row)  # what the failing page looked like, on the bug itself


@contextmanager
def _one_at_a_time(ticket_id: int):
    if ticket_id in FILING:
        raise HTTPException(409, "This ticket is already being filed")
    FILING.add(ticket_id)
    try:
        yield
    finally:
        FILING.discard(ticket_id)


def _response(db: Session, row: Ticket) -> dict:
    db.refresh(row)
    run_id = db.scalar(select(TestRun.run_id).where(TestRun.id == row.run_id))
    return ticket_service.to_json(row, run_id)


@router.post("/{ticket_id}/approve")
def approve(body: ApproveIn, request: Request, ticket_id: int = Path(ge=1, le=2**31 - 1),
            user: User = Depends(can("manage_bugs")), db: Session = Depends(get_db)):
    _check_origin(request)
    with _one_at_a_time(ticket_id):
        return _approve(body, user, db, ticket_id)


def _approve(body: ApproveIn, user: User, db: Session, ticket_id: int) -> dict:
    row = own_ticket(db, user, ticket_id)
    if row.state != "draft":
        raise HTTPException(409, f"This ticket was already {row.state}")
    if body.title is not None or body.summary is not None:
        if "edit_bugs" not in permissions_of(db, user):
            raise HTTPException(403, "You do not have permission to edit bug reports in this project")
        _correct(row, body)
    when = datetime.now(timezone.utc)
    approval = Approval(project_id=row.project_id, repo=row.repo, pr_number=row.pr_number or 0, head_sha=row.head_sha,
                        gate="ticket", approved_by=user.id, state="approved", note=f"ticket {row.id}: {row.title}"[:1000],
                        finished_at=when)
    db.add(approval)
    db.flush()
    row.state, row.approval_id, row.decided_by, row.decided_at = "approved", approval.id, user.id, when
    db.commit()  # the approval is on record before anything leaves Verixa
    trace("gate.ticket_approved", f"{row.repo}#{row.pr_number}", ticket_id=row.id, approval_id=approval.id)
    file_ticket(db, owner_of(db, user), row, approval)
    db.commit()
    return _response(db, row)


@router.post("/{ticket_id}/file")
def file_again(request: Request, ticket_id: int = Path(ge=1, le=2**31 - 1), user: User = Depends(can("manage_bugs")),
               db: Session = Depends(get_db)):
    _check_origin(request)
    with _one_at_a_time(ticket_id):
        row = own_ticket(db, user, ticket_id)
        approval = db.get(Approval, row.approval_id) if row.approval_id else None
        if row.state != "approved" or approval is None:
            raise HTTPException(409, "Only an approved ticket that is not filed yet can be filed" if row.state != "filed"
                                else f"This ticket is already filed as {row.jira_key}")
        file_ticket(db, owner_of(db, user), row, approval)
        db.commit()
        return _response(db, row)


@router.post("/{ticket_id}/reject")
def reject(body: RejectIn, request: Request, ticket_id: int = Path(ge=1, le=2**31 - 1),
           user: User = Depends(can("manage_bugs")), db: Session = Depends(get_db)):
    _check_origin(request)
    row = own_ticket(db, user, ticket_id)
    if row.state != "draft":
        raise HTTPException(409, f"This ticket was already {row.state}")
    when = datetime.now(timezone.utc)
    note = " ".join(redact(body.note)[0].split())[:1000]
    approval = Approval(project_id=row.project_id, repo=row.repo, pr_number=row.pr_number or 0, head_sha=row.head_sha,
                        gate="ticket", approved_by=user.id, state="rejected", note=f"ticket {row.id}: {note}"[:1000],
                        finished_at=when)
    db.add(approval)
    db.flush()
    row.state, row.note, row.approval_id, row.decided_by, row.decided_at = "rejected", note, approval.id, user.id, when
    db.commit()
    trace("gate.ticket_rejected", f"{row.repo}#{row.pr_number}", ticket_id=row.id)
    return _response(db, row)
