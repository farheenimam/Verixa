"""T-048 Drafting for a pull request: its coverage gaps (T-047) against the Test Library, one checked draft each
(backend/test_drafts.py), saved in test_drafts as pending until a person decides at gate 2 (T-049).

Drafting again for the same commit replaces that commit's pending drafts; approved and rejected ones are kept as the
record of what a person decided. A gap that an approved draft already covers is now covered by the library itself, so
it is not drafted again.
"""
import json
from datetime import datetime, timezone

from sqlalchemy import delete, select

from agents.trace import trace

from .agent_db import TestDraft, _iso
from .coverage_gaps import GapReport, detect
from .db import SessionLocal
from .test_drafts import Draft, draft


def _example(specs: dict[str, str]) -> str | None:
    """One of the project's own specs, so a model can follow its style; the shortest, to keep the prompt small."""
    return min(specs.values(), key=len) if specs else None


async def draft_pr(project_id: int, repo: str, pr_number: int, use_model: bool = True) -> tuple[GapReport, list[TestDraft]]:
    """Detects the gaps of the newest analysis and saves one draft per gap. Returns the report and the saved rows."""
    import asyncio

    from . import test_service  # late: test_service imports this module
    specs, collection = await asyncio.to_thread(test_service.library, project_id)
    head_sha, risk = await asyncio.to_thread(_newest, project_id, pr_number)
    report = detect(risk, specs, collection)
    drafts: list[Draft] = []
    for gap in report.gaps:
        drafts.append(await draft(gap, _example(specs), use_model=use_model))
    rows = await asyncio.to_thread(_save, project_id, repo, pr_number, head_sha, report, drafts)
    trace("tests.drafted", f"{repo}#{pr_number}", gaps=len(report.gaps), drafts=len(rows),
          compiled=sum(1 for r in rows if r.compiled))
    return report, rows


def _newest(project_id: int, pr_number: int):
    from .agent_db import RiskAssessment
    from .test_selection import risk_of
    with SessionLocal() as db:
        row = db.scalar(select(RiskAssessment).where(RiskAssessment.project_id == project_id,
                                                     RiskAssessment.pr_number == pr_number)
                        .order_by(RiskAssessment.created_at.desc(), RiskAssessment.id.desc()))
        return (row.head_sha if row else None), risk_of(row)


def _save(project_id: int, repo: str, pr_number: int, head_sha: str | None, report: GapReport,
          drafts: list[Draft]) -> list[TestDraft]:
    by_area = {g.area: g for g in report.gaps}
    with SessionLocal() as db:
        db.execute(delete(TestDraft).where(TestDraft.project_id == project_id, TestDraft.pr_number == pr_number,
                                           TestDraft.state == "pending"))
        rows = []
        for d in drafts:
            gap = by_area[d.area]
            row = TestDraft(project_id=project_id, repo=repo, pr_number=pr_number, head_sha=head_sha, area=d.area[:200],
                            kind=d.kind.value, priority=gap.priority.value, name=d.name, content=d.content,
                            source=d.source.value, model=d.model, compiled=d.compiled,
                            errors=json.dumps(d.errors) if d.errors else None, reason=gap.reason, state="pending")
            db.add(row)
            rows.append(row)
        db.commit()
        for row in rows:
            db.refresh(row)
            db.expunge(row)
        return rows


def to_json(row: TestDraft) -> dict:
    try:
        errors = json.loads(row.errors) if row.errors else []
    except ValueError:
        errors = []
    return {
        "id": row.id, "pr_number": row.pr_number, "head_sha": row.head_sha, "area": row.area, "kind": row.kind,
        "priority": row.priority, "name": row.name, "content": row.content, "source": row.source, "model": row.model,
        "compiled": row.compiled, "errors": errors, "reason": row.reason, "state": row.state,
        "approval_id": row.approval_id, "decided_by": row.decided_by, "decided_at": _iso(row.decided_at),
        "note": row.note, "created_at": _iso(row.created_at),
    }


def now() -> datetime:
    return datetime.now(timezone.utc)
