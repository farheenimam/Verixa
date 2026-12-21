"""T-086 `/api/workflow`: one pull request's way through the agents and the three human gates, as the Agent Workflow
page draws it. Built only from what the agents and the people recorded: the analysis row and its saved agent steps
(agent_steps, T-094), the approvals of the three gates, the test runs, the drafted tests and the tickets. Nothing is
inferred that was not recorded; a stage nobody has reached is "pending".

    received -> analysis -> manager -> scored -> gate1 (Run Now) -> test -> gate2 (drafted tests) -> report
             -> gate3 (ticket) -> jira

Stage states: done, running, waiting (a person's turn), warn (finished but needs a person, or a retry happened),
failed (with the reason), skipped (nothing to do, with why), pending (not reached yet).
"""
import json

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from .agent_db import AgentStep, Approval, RiskAssessment, TestDraft, Ticket, TestRun, _iso
from .api import current_user, project_of
from .db import User, get_db
from . import test_service

router = APIRouter(prefix="/api/workflow")
STEPS = 40  # newest saved agent steps sent with the picture


def _stage(key: str, agent: str, label: str, state: str, detail: str = "", **extra) -> dict:
    return {"key": key, "agent": agent, "label": label, "state": state, "detail": detail, **extra}


def _errors(raw: str | None) -> list[str]:
    try:
        data = json.loads(raw or "[]")
    except ValueError:
        return []
    return [str(x) for x in data] if isinstance(data, list) else []


def build(db: Session, project_id: int, repo: str, pr_number: int) -> dict:
    a = db.scalar(select(RiskAssessment).where(RiskAssessment.project_id == project_id, RiskAssessment.repo == repo,
                                               RiskAssessment.pr_number == pr_number)
                  .order_by(RiskAssessment.created_at.desc(), RiskAssessment.id.desc()))
    if a is None:
        return {"pr_number": pr_number, "found": False, "stages": [], "steps": [], "outcome": "none"}
    steps = db.scalars(select(AgentStep).where(AgentStep.repo == repo, AgentStep.pr_number == pr_number)
                       .order_by(AgentStep.at.desc(), AgentStep.id.desc()).limit(STEPS)).all()[::-1]
    retries = sum(1 for s in steps if s.event == "manager.retry")
    rejected = sum(1 for s in steps if s.event == "manager.validated" and "rejected" in s.text)
    errors = _errors(a.errors)
    out = [_stage("received", "github", "Pull request received", "done", f"#{pr_number} at {a.head_sha[:7]}")]

    # the Analysis Agent and the Manager reviewing it (D-005: up to 3 attempts, then a person)
    if a.state in ("queued", "running"):
        out.append(_stage("analysis", "analysis", "Analysis Agent", "running", "reading the change and scoring the risk"))
        out.append(_stage("manager", "manager", "Manager review", "running" if rejected else "pending",
                          f"rejected {rejected} answer(s) so far, asked again" if rejected else "waits for the Analysis Agent"))
    elif a.state == "failed":
        out.append(_stage("analysis", "analysis", "Analysis Agent", "failed", errors[0] if errors else "the analysis could not finish"))
        out.append(_stage("manager", "manager", "Manager review", "skipped", "nothing to review"))
    else:
        attempts = max(a.attempts or 1, 1)
        out.append(_stage("analysis", "analysis", "Analysis Agent", "done", f"answered in {attempts} attempt(s)",
                          model=a.model_used))
        if a.state == "needs_human_review":
            out.append(_stage("manager", "manager", "Manager review", "warn", "could not approve after "
                              f"{attempts} attempt(s): sent to a person" + (f" ({errors[-1][:160]})" if errors else ""),
                              retries=max(attempts - 1, retries)))
        else:
            out.append(_stage("manager", "manager", "Manager review", "warn" if attempts > 1 else "done",
                              f"approved after {attempts - 1} retr{'y' if attempts == 2 else 'ies'}" if attempts > 1
                              else "approved on the first answer", retries=max(attempts - 1, retries)))
    finished = a.state in ("scored", "needs_human_review")
    out.append(_stage("scored", "analysis", "Risk scored", "done" if finished else "failed" if a.state == "failed" else "pending",
                      f"{a.risk_label} risk, {a.score} points" if finished and a.risk_label else "", label_value=a.risk_label))

    # gate 1 and the Test Agent
    press = db.scalar(select(Approval).where(Approval.project_id == project_id, Approval.repo == repo,
                                             Approval.pr_number == pr_number, Approval.gate == "run")
                      .order_by(Approval.created_at.desc(), Approval.id.desc()))
    if not finished:
        out.append(_stage("gate1", "person", "Run Now (gate 1)", "pending"))
    elif press is None:
        out.append(_stage("gate1", "person", "Run Now (gate 1)", "waiting", "nothing runs until a tester presses Run Now"))
    else:
        out.append(_stage("gate1", "person", "Run Now (gate 1)", "done", "pressed", at=_iso(press.created_at)))
    summary = test_service.summary(db, press) if press else None
    if summary is None:
        out.append(_stage("test", "test", "Test Agent", "pending"))
    elif summary["state"] == "running":
        out.append(_stage("test", "test", "Test Agent", "running", "selecting and running the tests on staging"))
    elif summary["state"] in ("failed", "interrupted"):
        out.append(_stage("test", "test", "Test Agent", "failed", (summary["note"] or summary["state"])[:200]))
    else:
        c = summary["counts"]
        out.append(_stage("test", "test", "Test Agent", "warn" if c["real_bug"] else "done",
                          f"{c['passed']} passed, {c['failed']} failed ({c['real_bug']} real bug{'' if c['real_bug'] == 1 else 's'}), "
                          f"{c['deployment_pending']} deployment pending", bugs=c["real_bug"]))
    ran = summary is not None and summary["state"] == "results_ready"

    # gate 2: the drafted tests
    drafts = db.scalars(select(TestDraft).where(TestDraft.project_id == project_id, TestDraft.repo == repo,
                                                TestDraft.pr_number == pr_number)).all()
    pending = sum(1 for d in drafts if d.state == "pending")
    if drafts:
        approved = sum(1 for d in drafts if d.state == "approved")
        out.append(_stage("gate2", "person", "Approve drafted tests (gate 2)", "waiting" if pending else "done",
                          f"{pending} waiting" if pending else f"{approved} approved, {len(drafts) - approved} rejected"))
    else:
        out.append(_stage("gate2", "person", "Approve drafted tests (gate 2)", "skipped" if ran else "pending",
                          "no coverage gaps to draft for" if ran else ""))

    # the Report Agent, gate 3 and Jira (only real bugs reach the Report Agent, D-020)
    run_ids = [r["run_id"] for r in summary["runs"]] if summary else []
    tickets = db.scalars(select(Ticket).join(TestRun, Ticket.run_id == TestRun.id)
                         .where(TestRun.run_id.in_(run_ids))).all() if run_ids else []
    bugs = summary["counts"]["real_bug"] if summary else 0
    if not ran:
        out.append(_stage("report", "report", "Report Agent", "pending"))
    elif not bugs:
        out.append(_stage("report", "report", "Report Agent", "skipped", "no real bugs, so nothing to report"))
    elif not tickets:
        out.append(_stage("report", "report", "Report Agent", "failed", f"{bugs} real bug(s) but no ticket was drafted"))
    else:
        checked = sum(1 for t in tickets if t.basis == "agent_approved")
        out.append(_stage("report", "report", "Report Agent", "done" if checked == len(tickets) else "warn",
                          f"{len(tickets)} ticket draft(s); {checked} root cause(s) confirmed by the checks"))
    if not tickets:
        out.append(_stage("gate3", "person", "Approve ticket (gate 3)", "skipped" if ran and not bugs else "pending"))
        out.append(_stage("jira", "jira", "Filed in Jira", "skipped" if ran and not bugs else "pending"))
    else:
        waiting = sum(1 for t in tickets if t.state == "draft")
        unfiled = [t for t in tickets if t.state == "approved"]
        filed = [t.jira_key for t in tickets if t.state == "filed" and t.jira_key]
        out.append(_stage("gate3", "person", "Approve ticket (gate 3)", "waiting" if waiting else "done",
                          f"{waiting} waiting" if waiting else "every ticket decided"))
        jira = "failed" if unfiled else "done" if filed else "pending" if waiting else "skipped"
        out.append(_stage("jira", "jira", "Filed in Jira", jira,
                          (unfiled[0].note or "approved, not filed")[:200] if unfiled else ", ".join(filed) if filed
                          else "waits for gate 3" if waiting else "every ticket was rejected", keys=filed))

    states = [s["state"] for s in out]
    outcome = ("failed" if "failed" in states else "running" if "running" in states
               else "waiting_for_you" if "waiting" in states else "done")
    return {
        "pr_number": pr_number, "found": True, "head_sha": a.head_sha, "title": a.title, "outcome": outcome,
        "stages": out,
        "steps": [{"at": _iso(s.at), "event": s.event, "stage": s.stage, "level": s.level, "text": s.text} for s in steps],
    }


@router.get("")
def workflow(pr_number: int = Query(ge=1, le=10_000_000), user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = project_of(db, user)
    if not project:
        raise HTTPException(409, "Connect a repository first")
    return build(db, project.id, project.repo, pr_number)
