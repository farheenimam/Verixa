"""T-072/T-074: drives the Report Agent for each real_bug after a run, creates TicketDraftRows,
and handles gate 3 approval (file to Jira or reject).
"""
import json
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .agent_db import Approval, TestRun, TicketDraftRow
from .db import SessionLocal, User
from . import jira_client

log = logging.getLogger(__name__)


async def draft_all(approval_id: int, run_ids: list[str]) -> None:
    """Called by test_service after all runs are saved and classified.

    For each real_bug in the runs: call agents.report.root_cause, then agents.ticket.draft_ticket,
    save a TicketDraftRow. needs_human_review results still get a row (state=needs_human_review).
    """
    from agents.report import root_cause
    from agents.ticket import draft_ticket
    from backend.evidence_bundle import bundle_run

    with SessionLocal() as db:
        approval = db.get(Approval, approval_id)
        if not approval:
            log.warning("ticket_service.draft_all: approval %s not found", approval_id)
            return

    for run_id in run_ids:
        try:
            bundles = bundle_run(run_id)
        except Exception as exc:
            log.warning("ticket_service.draft_all: bundle_run(%s) failed: %s", run_id, exc)
            continue

        for bundle in bundles:
            bundle_dict = bundle.model_dump()
            test_id = bundle.test_id
            try:
                report = await root_cause(bundle_dict)
            except Exception as exc:
                log.warning("ticket_service.draft_all: root_cause for %s/%s failed: %s",
                            run_id, test_id, exc)
                _save_draft_row(
                    approval_id=approval_id,
                    run_id=run_id,
                    test_id=test_id,
                    summary="Root cause analysis failed",
                    description=f"The Report Agent could not produce a root cause: {exc}",
                    severity="medium",
                    labels=["verixa-auto"],
                    root_cause_json="{}",
                    report_model=None,
                    report_attempts=1,
                    state="needs_human_review",
                    errors=[str(exc)],
                )
                continue

            # Determine risk label for severity mapping
            with SessionLocal() as db:
                run_row = db.scalar(select(TestRun).where(TestRun.run_id == run_id))
                risk_label: str | None = None
                if run_row and run_row.pr_number:
                    from .agent_db import RiskAssessment
                    risk_row = db.scalar(
                        select(RiskAssessment)
                        .where(RiskAssessment.project_id == run_row.project_id,
                               RiskAssessment.pr_number == run_row.pr_number)
                        .order_by(RiskAssessment.created_at.desc())
                    )
                    risk_label = risk_row.risk_label if risk_row else None

            if report.root_cause is None or report.status.value == "needs_human_review":
                _save_draft_row(
                    approval_id=approval_id,
                    run_id=run_id,
                    test_id=test_id,
                    summary=f"[Needs review] {bundle.title[:220]}",
                    description=(report.root_cause.hypothesis if report.root_cause else
                                 "; ".join(report.errors) or "Root cause needs human review"),
                    severity="medium",
                    labels=["verixa-auto", "needs-review"],
                    root_cause_json=json.dumps(report.root_cause.model_dump() if report.root_cause else {}),
                    report_model=report.model,
                    report_attempts=report.attempts,
                    state="needs_human_review",
                    errors=report.errors,
                )
                continue

            # Draft the ticket
            root_cause_dict = report.root_cause.model_dump()
            try:
                ticket_report = await draft_ticket(root_cause_dict, bundle_dict, risk_label)
            except Exception as exc:
                log.warning("ticket_service.draft_all: draft_ticket for %s/%s failed: %s",
                            run_id, test_id, exc)
                _save_draft_row(
                    approval_id=approval_id,
                    run_id=run_id,
                    test_id=test_id,
                    summary=f"[Draft failed] {bundle.title[:220]}",
                    description=f"The Ticket Agent could not produce a draft: {exc}",
                    severity="medium",
                    labels=["verixa-auto"],
                    root_cause_json=json.dumps(root_cause_dict),
                    report_model=report.model,
                    report_attempts=report.attempts,
                    state="needs_human_review",
                    errors=[str(exc)],
                )
                continue

            if ticket_report.draft is None or ticket_report.status.value == "needs_human_review":
                state = "needs_human_review"
                draft = ticket_report.draft
                labels_val = json.dumps(draft.labels if draft else ["verixa-auto"])
                _save_draft_row(
                    approval_id=approval_id,
                    run_id=run_id,
                    test_id=test_id,
                    summary=(draft.summary if draft else f"[Needs review] {bundle.title[:220]}"),
                    description=(draft.description if draft else "; ".join(ticket_report.errors)),
                    severity=(draft.severity.value if draft else "medium"),
                    labels=(json.loads(labels_val) if draft else ["verixa-auto"]),
                    root_cause_json=json.dumps(root_cause_dict),
                    report_model=ticket_report.model,
                    report_attempts=ticket_report.attempts,
                    state=state,
                    errors=ticket_report.errors,
                )
            else:
                d = ticket_report.draft
                _save_draft_row(
                    approval_id=approval_id,
                    run_id=run_id,
                    test_id=test_id,
                    summary=d.summary,
                    description=d.description,
                    severity=d.severity.value,
                    labels=d.labels,
                    root_cause_json=json.dumps(root_cause_dict),
                    report_model=ticket_report.model,
                    report_attempts=ticket_report.attempts,
                    state="pending_approval",
                    errors=[],
                )


def _save_draft_row(
    approval_id: int,
    run_id: str,
    test_id: str,
    summary: str,
    description: str,
    severity: str,
    labels: list[str],
    root_cause_json: str,
    report_model: str | None,
    report_attempts: int,
    state: str,
    errors: list[str],
) -> None:
    with SessionLocal() as db:
        row = TicketDraftRow(
            approval_id=approval_id,
            test_id=test_id,
            run_id=run_id,
            summary=summary[:255],
            description=description[:3000],
            severity=severity,
            labels=json.dumps([lbl[:30] for lbl in labels[:5]]),
            root_cause_json=root_cause_json,
            report_model=report_model,
            report_attempts=report_attempts,
            state=state,
            errors=json.dumps(errors) if errors else None,
        )
        db.add(row)
        db.commit()


def approve_ticket(db: Session, user: User, draft_id: int) -> dict:
    """Gate 3: file the ticket to Jira.

    Returns {"jira_key": ..., "jira_url": ...}.
    Updates the TicketDraftRow to `filed` on success, `filing_failed` on error.
    """
    from .api import project_of

    draft_row = db.get(TicketDraftRow, draft_id)
    if not draft_row:
        from fastapi import HTTPException
        raise HTTPException(404, "Ticket draft not found")

    # Confirm ownership via the approval
    approval = db.get(Approval, draft_row.approval_id)
    if not approval:
        from fastapi import HTTPException
        raise HTTPException(404, "Approval not found")

    project = project_of(db, user)
    if not project or approval.project_id != project.id:
        from fastapi import HTTPException
        raise HTTPException(404, "Ticket draft not found")

    if draft_row.state == "filed":
        return {"jira_key": draft_row.jira_key or "", "jira_url": draft_row.jira_url or ""}

    # Build the draft dict for jira_client
    draft_dict: dict = {
        "summary": draft_row.summary,
        "description": draft_row.description,
        "severity": draft_row.severity,
        "labels": json.loads(draft_row.labels or "[]"),
    }

    try:
        result = jira_client.file_ticket(db, user, project, draft_dict)
    except Exception as exc:
        draft_row.state = "filing_failed"
        note = str(exc)[:500]
        draft_row.errors = json.dumps([note])
        db.commit()
        from fastapi import HTTPException
        raise HTTPException(502, f"Filing to Jira failed: {note}")

    draft_row.state = "filed"
    draft_row.jira_key = result.get("key", "")
    draft_row.jira_url = result.get("url", "")
    draft_row.filed_at = datetime.now(timezone.utc)
    draft_row.filed_by = user.id
    db.commit()

    return {"jira_key": draft_row.jira_key, "jira_url": draft_row.jira_url}


def reject_ticket(db: Session, user: User, draft_id: int, reason: str) -> None:
    """Gate 3: mark draft rejected. The ticket is NOT filed."""
    from .api import project_of
    from fastapi import HTTPException

    draft_row = db.get(TicketDraftRow, draft_id)
    if not draft_row:
        raise HTTPException(404, "Ticket draft not found")

    approval = db.get(Approval, draft_row.approval_id)
    if not approval:
        raise HTTPException(404, "Approval not found")

    project = project_of(db, user)
    if not project or approval.project_id != project.id:
        raise HTTPException(404, "Ticket draft not found")

    draft_row.state = "rejected"
    draft_row.errors = json.dumps([reason[:500]]) if reason else draft_row.errors
    db.commit()


def _draft_to_dict(row: TicketDraftRow) -> dict:
    return {
        "id": row.id,
        "approval_id": row.approval_id,
        "test_id": row.test_id,
        "run_id": row.run_id,
        "summary": row.summary,
        "description": row.description,
        "severity": row.severity,
        "labels": json.loads(row.labels or "[]"),
        "root_cause": json.loads(row.root_cause_json or "{}"),
        "report_model": row.report_model,
        "report_attempts": row.report_attempts,
        "state": row.state,
        "jira_key": row.jira_key,
        "jira_url": row.jira_url,
        "filed_at": row.filed_at.isoformat() if row.filed_at else None,
        "errors": json.loads(row.errors or "[]"),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def list_drafts(db: Session, project_id: int, pr_number: int | None = None) -> list[dict]:
    """Return all TicketDraftRows for the project (optionally filtered by PR), newest first."""
    q = (
        select(TicketDraftRow)
        .join(Approval, TicketDraftRow.approval_id == Approval.id)
        .where(Approval.project_id == project_id)
        .order_by(TicketDraftRow.created_at.desc(), TicketDraftRow.id.desc())
    )
    if pr_number is not None:
        q = q.where(Approval.pr_number == pr_number)
    rows = db.scalars(q).all()
    return [_draft_to_dict(r) for r in rows]


def get_draft(db: Session, project_id: int, draft_id: int) -> dict | None:
    """One draft, only if it belongs to the project."""
    row = db.get(TicketDraftRow, draft_id)
    if not row:
        return None
    approval = db.get(Approval, row.approval_id)
    if not approval or approval.project_id != project_id:
        return None
    return _draft_to_dict(row)
