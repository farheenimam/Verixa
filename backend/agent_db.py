"""The one table the Analysis Agent owns: `risk_assessments`.

New in this consolidated app. It lives in the same database and on the same engine as the five
tables backend/db.py owns, and it does not add a single column to any of them, which is the rule
the Official UI README sets for agent work.

It carries its own declarative base so `init_db()` (app tables) and `init_agent_db()` (agent
tables) stay separate and obvious.

Mapping to docs/DATA_MODEL.md: that document splits this into `pull_requests` and
`risk_assessments`. The consolidated scope is risk scoring only, so the handful of pull request
facts the dashboard shows (title, author, url, head sha) are folded into this one row. When the
Test Agent lands in Deliverable 3 and needs a real run object, split it then.
"""
import json
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .db import Project, User, engine, now

# How far a pull request has got. `scored` and `needs_human_review` are terminal and come straight
# from the Analysis Manager's own verdict; `failed` means the agent could not run at all.
STATES = ("queued", "running", "scored", "needs_human_review", "failed")

# The column the foreign key points at, as the real Column object rather than the string
# "projects.id". A string is looked up inside the declaring base's own MetaData, and this base has
# its own, so the string would never resolve. Pointing at the column directly keeps the two sets of
# tables in separate metadata while still emitting REFERENCES projects (id).
PROJECT_ID = Project.__table__.c.id


class AgentBase(DeclarativeBase):
    """Separate from backend.db.Base on purpose: the app's five tables and the agent's table are
    created, dropped and fingerprinted independently."""


class RiskAssessment(AgentBase):
    """One row per (project, pull request, head commit). A new push to the same PR is a new row,
    so the history of how the risk moved is kept rather than overwritten."""
    __tablename__ = "risk_assessments"
    __table_args__ = (UniqueConstraint("project_id", "pr_number", "head_sha", name="uq_risk_pr_head"),
                      Index("ix_risk_feed", "project_id", "repo", "created_at"))  # T-094: the Risk feed's own query

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey(PROJECT_ID), index=True)
    repo: Mapped[str] = mapped_column(String(200), index=True)
    pr_number: Mapped[int]
    head_sha: Mapped[str] = mapped_column(String(64))

    # Pull request facts, taken from the webhook payload so the row is useful before the agent runs
    title: Mapped[str | None] = mapped_column(String(500))
    pr_url: Mapped[str | None] = mapped_column(String(500))
    author: Mapped[str | None] = mapped_column(String(100))
    delivery_id: Mapped[str | None] = mapped_column(String(100))  # X-GitHub-Delivery, to spot repeats

    state: Mapped[str] = mapped_column(String(24), default="queued")

    # Rule output (risk_rules.assess). The label is decided in code, never by a model.
    risk_label: Mapped[str | None] = mapped_column(String(10))
    base_label: Mapped[str | None] = mapped_column(String(10))  # before the minimum-label floors
    score: Mapped[int | None]
    module: Mapped[str | None] = mapped_column(String(200))
    modules_touched: Mapped[str | None] = mapped_column(Text)   # JSON list
    files_changed: Mapped[int | None]
    lines_changed: Mapped[int | None]
    past_defects: Mapped[int | None]
    sensitivity: Mapped[str | None] = mapped_column(String(10))
    scoring_basis: Mapped[str | None] = mapped_column(String(200))
    risk_factors: Mapped[str | None] = mapped_column(Text)      # JSON list

    # Model output, written only after the Manager accepted it
    reasoning: Mapped[str | None] = mapped_column(Text)
    test_areas: Mapped[str | None] = mapped_column(Text)        # JSON list
    model_used: Mapped[str | None] = mapped_column(String(120))
    concern: Mapped[str | None] = mapped_column(Text)            # the model's doubt about the rule label, if any

    # Manager bookkeeping (T-035): how many attempts it took, and why it gave up
    attempts: Mapped[int] = mapped_column(default=0)
    errors: Mapped[str | None] = mapped_column(Text)            # JSON list

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class ModelCall(AgentBase):
    """One row per model attempt (T-026): which model answered or failed, how fast, how many tokens. Written from
    the agents' trace by backend/model_calls.py; used for quota tracking and model evals (docs/MODELS.md)."""
    __tablename__ = "model_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    agent: Mapped[str] = mapped_column(String(40))          # the chain's task: analysis, select, classify, draft
    model: Mapped[str] = mapped_column(String(120))         # provider/model, as in backend/llm/config.yaml
    provider: Mapped[str] = mapped_column(String(40))       # groq, openrouter, gemini
    tokens: Mapped[int | None]
    latency_ms: Mapped[int | None]
    ok: Mapped[bool]
    error: Mapped[str | None] = mapped_column(Text)          # masked, first 300 characters
    run_id: Mapped[str | None] = mapped_column(String(40), index=True)  # the agents' trace run, when there is one
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class PrFileSnapshot(AgentBase):
    """T-094: a pull request's changed files at one analysed commit, with a risk each and the imports between them
    (backend/pr_files.py). A commit never changes, so it is read from GitHub once and served from here afterwards."""
    __tablename__ = "pr_file_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    assessment_id: Mapped[int] = mapped_column(ForeignKey(RiskAssessment.__table__.c.id, ondelete="CASCADE"), unique=True)
    head_sha: Mapped[str] = mapped_column(String(64))
    data: Mapped[str] = mapped_column(Text)                 # the /files answer as JSON, with its rules version
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AgentStep(AgentBase):
    """T-094: one step of an agent run, as the live view shows it (backend/live.py describe). Written from the trace
    by backend/model_calls.py (record_step), so a run's history outlives the rotating trace file."""
    __tablename__ = "agent_steps"
    __table_args__ = (Index("ix_agent_steps_pr", "repo", "pr_number", "at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    repo: Mapped[str] = mapped_column(String(200))
    pr_number: Mapped[int]
    run_id: Mapped[str | None] = mapped_column(String(40))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    event: Mapped[str] = mapped_column(String(60))
    stage: Mapped[str] = mapped_column(String(20))
    level: Mapped[str] = mapped_column(String(10))
    text: Mapped[str] = mapped_column(Text)
    done: Mapped[bool]



class PullRequest(AgentBase):
    """T-096: every pull request of a connected repository, analysed or not, as GitHub lists it. Filled by
    backend/pull_requests.py from GitHub's pull request list and from each webhook delivery, so the Pull Requests
    screen reads the database and GitHub is only asked again when the list is stale."""
    __tablename__ = "pull_requests"
    __table_args__ = (UniqueConstraint("project_id", "number", name="uq_pull_requests_project_number"),
                      Index("ix_pull_requests_feed", "project_id", "gh_updated_at"),
                      Index("ix_pull_requests_head", "project_id", "head_ref"),
                      Index("ix_pull_requests_base", "project_id", "base_ref"))

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey(PROJECT_ID, ondelete="CASCADE"))
    repo: Mapped[str] = mapped_column(String(200))
    number: Mapped[int]
    title: Mapped[str | None] = mapped_column(String(500))
    author: Mapped[str | None] = mapped_column(String(100))          # GitHub login of who opened it
    state: Mapped[str] = mapped_column(String(10))                   # open, closed or merged
    draft: Mapped[bool] = mapped_column(default=False)
    html_url: Mapped[str | None] = mapped_column(String(500))
    head_sha: Mapped[str | None] = mapped_column(String(64))
    head_ref: Mapped[str | None] = mapped_column(String(255))         # T-099: source branch (None until read again)
    base_ref: Mapped[str | None] = mapped_column(String(255))         # T-099: target branch
    gh_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    gh_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    listed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # last seen in GitHub's list; staleness

class Approval(AgentBase):
    """T-046: the audit of the three human gates (run, tests, ticket): who approved what, for which pull request and
    commit, and when. Gate 1 writes one row per Run Now press, before anything runs; its test runs point back at it."""
    __tablename__ = "approvals"
    __table_args__ = (Index("ix_approvals_pr", "project_id", "pr_number", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey(PROJECT_ID, ondelete="CASCADE"))
    repo: Mapped[str] = mapped_column(String(200))
    pr_number: Mapped[int]
    head_sha: Mapped[str | None] = mapped_column(String(64))
    gate: Mapped[str] = mapped_column(String(10))            # run, tests, ticket
    approved_by: Mapped[int | None] = mapped_column(ForeignKey(User.__table__.c.id, ondelete="SET NULL"))  # the audit outlives the account
    state: Mapped[str] = mapped_column(String(20), default="running")  # gate 1: running, results_ready, failed
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TestRun(AgentBase):
    """T-061: one Playwright or Newman run (backend/playwright_runner.py, backend/newman_runner.py). The evidence files
    stay on disk in evidence_dir; only their paths are in the database (project rules)."""
    __tablename__ = "test_runs"
    __test__ = False  # not a test class, for pytest
    __table_args__ = (Index("ix_test_runs_pr", "project_id", "pr_number", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True)  # the runner's run id, also the evidence folder name
    project_id: Mapped[int | None] = mapped_column(ForeignKey(PROJECT_ID, ondelete="CASCADE"))
    repo: Mapped[str | None] = mapped_column(String(200))
    pr_number: Mapped[int | None]
    head_sha: Mapped[str | None] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(20))            # playwright or newman
    environment: Mapped[str] = mapped_column(String(32))
    base_url: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20))          # completed, refused, timed_out, error
    reason: Mapped[str | None] = mapped_column(Text)
    deployment: Mapped[str | None] = mapped_column(String(20))
    staging_commit: Mapped[str | None] = mapped_column(String(64))
    evidence_dir: Mapped[str] = mapped_column(String(500))   # relative to data/evidence when inside it
    triggered_by: Mapped[int | None]                          # users.id of who pressed Run Now (gate 1), None for scripts
    approval_id: Mapped[int | None] = mapped_column(ForeignKey(Approval.__table__.c.id, ondelete="CASCADE", name="fk_test_runs_approval_id"), index=True)  # T-046
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class TestResultRow(AgentBase):
    """T-061: one test (Playwright) or request (Newman) of a run, with its classification (T-043, T-044, T-045)."""
    __tablename__ = "test_results"
    __test__ = False

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey(TestRun.__table__.c.id, ondelete="CASCADE"), index=True)
    test_id: Mapped[str] = mapped_column(String(300))
    title: Mapped[str] = mapped_column(String(500))
    file: Mapped[str] = mapped_column(String(300))
    line: Mapped[int]
    status: Mapped[str] = mapped_column(String(20))
    classification: Mapped[str | None] = mapped_column(String(24))  # real_bug, timeout, deployment_pending
    note: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(default=1)
    duration_ms: Mapped[int] = mapped_column(default=0)


class EvidenceRow(AgentBase):
    """T-061: one evidence file of a result. path is relative to the run's evidence_dir. redacted is set when a copy with
    secrets removed is made for a model or a ticket (T-064, T-070): console and network logs of a real bug get one beside
    the raw file, evidence_bundle.redacted_copy(<file>) = <file>.redacted; the file at path stays the raw capture."""
    __tablename__ = "evidence"

    id: Mapped[int] = mapped_column(primary_key=True)
    result_id: Mapped[int] = mapped_column(ForeignKey(TestResultRow.__table__.c.id, ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))   # screenshot, trace, console, network
    path: Mapped[str] = mapped_column(String(500))
    redacted: Mapped[bool] = mapped_column(default=False)


class TestDraft(AgentBase):
    """T-048: a test the Test Agent drafted for a coverage gap (T-047) of one analysed commit, checked before anyone
    sees it (backend/test_drafts.py: TypeScript compiled, or the Postman request validated). It joins the Test Library
    only when a person approves it at gate 2 (T-049), which records the approval and the version they approved."""
    __tablename__ = "test_drafts"
    __test__ = False
    __table_args__ = (Index("ix_test_drafts_pr", "project_id", "pr_number", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey(PROJECT_ID, ondelete="CASCADE"))
    repo: Mapped[str] = mapped_column(String(200))
    pr_number: Mapped[int]
    head_sha: Mapped[str | None] = mapped_column(String(64))
    area: Mapped[str] = mapped_column(String(200))            # the gap, as the analysis named it
    kind: Mapped[str] = mapped_column(String(10))             # ui (Playwright spec) or api (Postman request)
    priority: Mapped[str] = mapped_column(String(10))         # high, medium, low (from the risk label)
    name: Mapped[str] = mapped_column(String(255))            # the file name it would have in the Test Library
    content: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(10))           # model or template
    model: Mapped[str | None] = mapped_column(String(120))
    compiled: Mapped[bool]
    errors: Mapped[str | None] = mapped_column(Text)          # JSON list, the checks that failed
    reason: Mapped[str | None] = mapped_column(Text)          # why it is a gap
    state: Mapped[str] = mapped_column(String(12), default="pending")  # pending, approved, rejected
    approval_id: Mapped[int | None] = mapped_column(ForeignKey(Approval.__table__.c.id, ondelete="SET NULL"))  # gate 2
    decided_by: Mapped[int | None] = mapped_column(ForeignKey(User.__table__.c.id, ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)            # the reviewer's reason for a rejection
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Ticket(AgentBase):
    """T-072: the Jira ticket draft for one real bug of a saved run (agents/ticket.py), with the Report Agent's root
    cause when it had one. Filed only after a person approves it at gate 3 (T-074); jira_key is stored then (T-073)."""
    __tablename__ = "tickets"
    __table_args__ = (UniqueConstraint("run_id", "test_id", name="uq_tickets_run_test"),
                      Index("ix_tickets_pr", "project_id", "pr_number", "created_at"))

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey(PROJECT_ID, ondelete="CASCADE"))
    repo: Mapped[str] = mapped_column(String(200))
    pr_number: Mapped[int | None]
    head_sha: Mapped[str | None] = mapped_column(String(64))
    run_id: Mapped[int] = mapped_column(ForeignKey(TestRun.__table__.c.id, ondelete="CASCADE"), index=True)
    test_id: Mapped[str] = mapped_column(String(300))
    title: Mapped[str] = mapped_column(String(255))
    severity: Mapped[str] = mapped_column(String(10))
    basis: Mapped[str] = mapped_column(String(24))           # agent_approved, needs_human_review, evidence_only
    draft: Mapped[str] = mapped_column(Text)                  # the TicketDraft as JSON
    model: Mapped[str | None] = mapped_column(String(120))
    state: Mapped[str] = mapped_column(String(12), default="draft")  # draft, rejected, approved, filed
    approval_id: Mapped[int | None] = mapped_column(ForeignKey(Approval.__table__.c.id, ondelete="SET NULL"))  # gate 3
    decided_by: Mapped[int | None] = mapped_column(ForeignKey(User.__table__.c.id, ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)            # a rejection's reason, or the last filing error
    jira_key: Mapped[str | None] = mapped_column(String(40))
    jira_url: Mapped[str | None] = mapped_column(String(500))
    filed_by: Mapped[str | None] = mapped_column(String(20))  # atlassian or api_token
    filed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


def init_agent_db() -> None:
    """Creates agent tables if they are not there, and adds columns introduced later. Never drops anything."""
    AgentBase.metadata.create_all(engine)
    columns = {c["name"] for c in inspect(engine).get_columns("risk_assessments")}
    if "concern" not in columns:  # added 7 November 2026, for the model's doubt about a rule label
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE risk_assessments ADD COLUMN concern TEXT"))
    # evidence.kind was added when T-061 landed; older SQLite test databases may be missing it
    present_tables = set(inspect(engine).get_table_names())
    if "evidence" in present_tables:
        ev_cols = {c["name"] for c in inspect(engine).get_columns("evidence")}
        if "kind" not in ev_cols and "path" in ev_cols:  # Verixa's own evidence table only, never a foreign one
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE evidence ADD COLUMN kind VARCHAR(20) NOT NULL DEFAULT 'screenshot'"))


def agent_tables() -> list[str]:
    """The agent-owned tables that exist right now. scripts/check_database.py uses this."""
    present = set(inspect(engine).get_table_names())
    return [t for t in ("risk_assessments", "test_runs", "test_results", "evidence", "test_drafts", "tickets") if t in present]


def _load(raw: str | None, fallback):
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except ValueError:
        return fallback


def dump(value) -> str | None:
    """Stores a list as JSON text. SQLite and PostgreSQL both take it unchanged."""
    return None if value is None else json.dumps(value)


def _iso(at: datetime | None) -> str | None:
    """SQLite loses the timezone, and a browser reads a time without one as local. Every time here is UTC."""
    if at is None:
        return None
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).isoformat()


def defect_history(state: str, past_defects: int | None) -> str:
    """T-099: what is known about the module's past defects, apart from how the run went.
    "pending" while the analysis is queued or running (a re-run keeps the old count, which is not this run's yet);
    a new module or root change saves 0, so it reads "none"; None after a finished run means every lookup failed,
    which is "unknown", never "none"."""
    if state in ("queued", "running"):
        return "pending"
    if past_defects is None:
        return "unknown"
    return "found" if past_defects > 0 else "none"


def to_json(row: RiskAssessment) -> dict:
    """The shape the dashboard reads. Keys are snake_case, like the rest of the API."""
    return {
        "id": row.id,
        "repo": row.repo,
        "pr_number": row.pr_number,
        "head_sha": row.head_sha,
        "title": row.title,
        "pr_url": row.pr_url,
        "author": row.author,
        "state": row.state,
        "risk_label": row.risk_label,
        "base_label": row.base_label,
        "score": row.score,
        "module": row.module,
        "modules_touched": _load(row.modules_touched, []),
        "files_changed": row.files_changed,
        "lines_changed": row.lines_changed,
        "past_defects": row.past_defects,
        "defect_history": defect_history(row.state, row.past_defects),
        "sensitivity": row.sensitivity,
        "scoring_basis": row.scoring_basis,
        "risk_factors": _load(row.risk_factors, []),
        "reasoning": row.reasoning,
        "test_areas": _load(row.test_areas, []),
        "model_used": row.model_used,
        "concern": row.concern or None,
        "attempts": row.attempts,
        "errors": _load(row.errors, []),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }
