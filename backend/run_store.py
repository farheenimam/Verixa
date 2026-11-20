"""Test runs in the database (T-061). A run's evidence files stay on disk (data/evidence/<environment>/<run id>/); the
database holds the run, one row per test or request, and one row per evidence file with its kind and relative path.

save_run is called again after a later step changes the run (deployment check, classification, the timeout retry):
it replaces that run's results and evidence rows, so the database always matches result.json."""
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .agent_db import EvidenceRow, TestResultRow, TestRun
from .db import SessionLocal
from .playwright_runner import EVIDENCE_ROOT, PlaywrightRun


def _when(iso: str | None) -> datetime | None:
    return datetime.fromisoformat(iso) if iso else None


def _stored_dir(evidence_dir: str) -> str:
    """Relative to data/evidence when inside it, so the database does not depend on where the repository lives."""
    path = Path(evidence_dir).resolve()
    try:
        return path.relative_to(EVIDENCE_ROOT.resolve()).as_posix()
    except ValueError:
        return str(path)


def evidence_path(run: TestRun, relative: str) -> Path:
    """The file on disk for an evidence row's path, never outside the run's folder."""
    root = (EVIDENCE_ROOT / run.evidence_dir).resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError("evidence path outside the run folder")
    return path


def save_run(run: PlaywrightRun, *, project_id: int | None = None, repo: str | None = None, pr_number: int | None = None,
             head_sha: str | None = None, triggered_by: int | None = None, session: Session | None = None) -> int:
    """Writes (or rewrites) the run with its results and evidence paths. Returns test_runs.id.
    With a session passed in, it commits (or rolls back) that session."""
    if len(run.run_id) > 64:
        raise ValueError("run id longer than 64 characters")
    db = session or SessionLocal()
    try:
        row = db.scalar(select(TestRun).where(TestRun.run_id == run.run_id))
        if row is None:
            row = TestRun(run_id=run.run_id, project_id=project_id, repo=repo, pr_number=pr_number, head_sha=head_sha,
                          triggered_by=triggered_by)
            db.add(row)
        row.kind = "newman" if run.browser == "newman" else "playwright"
        row.environment, row.base_url, row.status, row.reason = run.environment, run.base_url, run.status.value, run.reason
        row.deployment = run.deployment.value if run.deployment else None
        row.staging_commit = run.staging_commit
        row.evidence_dir = _stored_dir(run.evidence_dir)
        row.started_at, row.finished_at = _when(run.started_at), _when(run.finished_at)
        db.flush()
        old = select(TestResultRow.id).where(TestResultRow.run_id == row.id)
        db.execute(delete(EvidenceRow).where(EvidenceRow.result_id.in_(old)))
        db.execute(delete(TestResultRow).where(TestResultRow.run_id == row.id))
        files: dict[str, list[tuple[str, str]]] = {}
        for test_id, kind, path in run.evidence():  # only files that exist inside the run folder
            files.setdefault(test_id, []).append((kind, path))
        results = [TestResultRow(run_id=row.id, test_id=t.test_id[:300], title=t.title[:500], file=t.file[:300],
                                 line=t.line, status=t.status.value,
                                 classification=t.classification.value if t.classification else None,
                                 note=t.note, error=t.error, attempts=t.attempts, duration_ms=t.duration_ms)
                   for t in run.tests]
        db.add_all(results)
        db.flush()  # one batch for all results (each round trip to Neon costs about 0.8 s, D-016)
        db.add_all(EvidenceRow(result_id=result.id, kind=kind, path=path)
                   for t, result in zip(run.tests, results) for kind, path in files.get(t.test_id, [])
                   if len(path) <= 500)  # longer paths do not fit the column; Postgres would refuse the whole save
        db.commit()
        return row.id
    except Exception:
        db.rollback()
        raise
    finally:
        if session is None:
            db.close()


def load_run(run_id: str, session: Session | None = None) -> dict | None:
    """The run as saved, with its results and evidence paths, or None."""
    db = session or SessionLocal()
    try:
        row = db.scalar(select(TestRun).where(TestRun.run_id == run_id))
        if row is None:
            return None
        results = db.scalars(select(TestResultRow).where(TestResultRow.run_id == row.id).order_by(TestResultRow.id)).all()
        ids = [r.id for r in results]
        evidence = db.scalars(select(EvidenceRow).where(EvidenceRow.result_id.in_(ids)).order_by(EvidenceRow.id)).all() if ids else []
        by_result: dict[int, list[dict]] = {}
        for e in evidence:
            by_result.setdefault(e.result_id, []).append({"kind": e.kind, "path": e.path, "redacted": e.redacted})
        return {
            "run_id": row.run_id, "kind": row.kind, "status": row.status, "reason": row.reason, "repo": row.repo,
            "pr_number": row.pr_number, "head_sha": row.head_sha, "deployment": row.deployment,
            "environment": row.environment, "base_url": row.base_url, "staging_commit": row.staging_commit,
            "evidence_dir": row.evidence_dir, "started_at": row.started_at.isoformat() if row.started_at else None,
            "finished_at": row.finished_at.isoformat() if row.finished_at else None,
            "results": [{"test_id": r.test_id, "title": r.title, "file": r.file, "line": r.line, "status": r.status,
                         "classification": r.classification, "note": r.note, "error": r.error, "attempts": r.attempts,
                         "duration_ms": r.duration_ms,
                         "evidence": by_result.get(r.id, [])} for r in results],
        }
    finally:
        if session is None:
            db.close()
