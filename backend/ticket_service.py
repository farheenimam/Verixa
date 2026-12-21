"""T-072 Ticket drafts for a saved run: one per real bug (only real bugs reach the Report Agent, D-020).

    evidence_bundle.bundle_run(run)      trimmed, cited, redacted evidence per real bug (T-064)
      -> agents.report.root_cause        the Report Agent's checked root cause (T-071); never raises for a model failure
      -> agents.ticket.draft             the ticket, every claim cited, secrets hidden
      -> tickets                         state "draft", waiting for gate 3 (T-074)

Drafting again replaces a ticket still in draft; an approved, filed or rejected one is the record of a decision and is
kept as it is.
"""
import asyncio
import json
import logging

from sqlalchemy import select

from agents.trace import trace

from . import evidence_bundle
from .agent_db import RiskAssessment, Ticket, TestRun, _iso
from .db import SessionLocal

log = logging.getLogger(__name__)


def _context(run_id: str):
    from agents.ticket import TicketContext
    with SessionLocal() as db:
        run = db.scalar(select(TestRun).where(TestRun.run_id == run_id))
        if run is None or run.project_id is None:
            return None, None
        risk = db.scalar(select(RiskAssessment.risk_label).where(
            RiskAssessment.project_id == run.project_id, RiskAssessment.pr_number == run.pr_number,
            RiskAssessment.head_sha == run.head_sha).order_by(RiskAssessment.id.desc()).limit(1))
        ctx = TicketContext(repo=run.repo, pr_number=run.pr_number, head_sha=run.head_sha, base_url=run.base_url,
                            risk_label=risk)
        return (run.id, run.project_id, run.repo or "", run.pr_number, run.head_sha), ctx


async def draft_run(run_id: str, use_model: bool = True) -> list[Ticket]:
    """Drafts (or redrafts) the tickets of one saved run. Returns the saved draft rows."""
    from agents.report import root_cause
    from agents.ticket import draft
    facts, ctx = await asyncio.to_thread(_context, run_id)
    if facts is None or ctx is None:
        return []
    bundles = await asyncio.to_thread(evidence_bundle.bundle_run, run_id)
    made = []
    for bundle in bundles:
        data = bundle.model_dump()
        report = None
        if use_model:
            try:
                report = await root_cause(data)
            except Exception as exc:  # a broken bundle or agent never costs the other bugs their tickets
                log.warning("root cause for %s failed: %s", bundle.test_id, type(exc).__name__)
        try:
            made.append((bundle.test_id, draft(data, report, ctx), report.model if report else None))
        except ValueError as exc:
            log.warning("ticket for %s not drafted: %s", bundle.test_id, exc)
    rows = await asyncio.to_thread(_save, facts, made)
    trace("report.tickets_drafted", f"{facts[2]}#{facts[3]}", run_id=run_id, bugs=len(bundles), tickets=len(rows))
    return rows


def _save(facts, made) -> list[Ticket]:
    run_pk, project_id, repo, pr_number, head_sha = facts
    with SessionLocal() as db:
        rows = []
        for test_id, t, model in made:
            row = db.scalar(select(Ticket).where(Ticket.run_id == run_pk, Ticket.test_id == test_id[:300]))
            if row is not None and row.state != "draft":
                continue  # a person already decided on it
            row = row or Ticket(project_id=project_id, repo=repo, pr_number=pr_number, head_sha=head_sha, run_id=run_pk,
                                test_id=test_id[:300], state="draft")
            row.title, row.severity, row.basis = t.title[:255], t.severity.value, t.basis.value
            row.draft, row.model = t.model_dump_json(), model
            db.add(row)
            rows.append(row)
        db.commit()
        for row in rows:
            db.refresh(row)
            db.expunge(row)
        return rows


def to_json(row: Ticket, run_id: str | None = None) -> dict:
    try:
        draft = json.loads(row.draft)
    except ValueError:
        draft = {}
    return {
        "id": row.id, "pr_number": row.pr_number, "head_sha": row.head_sha, "run_id": run_id, "test_id": row.test_id,
        "title": row.title, "severity": row.severity, "basis": row.basis, "model": row.model, "state": row.state,
        "draft": draft, "approval_id": row.approval_id, "decided_by": row.decided_by, "decided_at": _iso(row.decided_at),
        "note": row.note, "jira_key": row.jira_key, "jira_url": row.jira_url, "filed_by": row.filed_by,
        "filed_at": _iso(row.filed_at), "created_at": _iso(row.created_at),
    }
