"""T-102: hands this project's risk, test results and team to Jira, where the Verixa Ship Check app (forge/) reads them.

They are kept as one Jira project property, `verixa.ship-check`, written with the account's own Atlassian link. So the
Forge app needs no connection to Verixa's server and no permission to send data out of Atlassian. Everybody who can open
the Jira project can read a project property, so it holds no code, no e-mail address and no secret, and it is only
written when a person presses the button.
"""
import json
import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agents.redact import redact

from .agent_db import PullRequest, RiskAssessment, TestResultRow, TestRun, _iso
from .db import Project, User, now
from .integrations import _call, _ok, atlassian_access_token

PROPERTY = "verixa.ship-check"
MAX_BYTES = 32_000  # Jira refuses a property over 32768 characters
MAX_PRS, MAX_MEMBERS = 40, 60


def _short(text: str | None, limit: int) -> str:
    return " ".join(redact(text)[0].split())[:limit]


def _tests(db: Session, project: Project, pr: PullRequest) -> dict | None:
    """The results for the pull request's present commit, or None when it was never tested. Only the last Run Now
    counts, so a rerun that passes replaces the one that failed."""
    of_commit = (TestRun.project_id == project.id, TestRun.repo == project.repo, TestRun.pr_number == pr.number,
                 TestRun.head_sha == pr.head_sha)
    last = db.scalar(select(TestRun).where(*of_commit).order_by(TestRun.id.desc()).limit(1))
    if not last or not pr.head_sha:
        return None
    runs = db.scalars(select(TestRun).where(*of_commit, TestRun.approval_id == last.approval_id)).all() if last.approval_id else [last]
    out = {"passed": 0, "failed": 0, "not_run": 0, "complete": all(r.status == "completed" for r in runs)}
    for status, kind, count in db.execute(
            select(TestResultRow.status, TestResultRow.classification, func.count())
            .where(TestResultRow.run_id.in_([r.id for r in runs])).group_by(TestResultRow.status, TestResultRow.classification)):
        out["not_run" if status == "skipped" or kind == "deployment_pending" else "passed" if status == "passed" else "failed"] += count
    return out


def build(db: Session, project: Project, members: list[dict]) -> dict:
    key = re.compile(rf"(?<![A-Za-z0-9]){re.escape(project.jira_key)}-\d+(?!\d)", re.IGNORECASE)
    prs = []
    for pr in db.scalars(select(PullRequest).where(PullRequest.project_id == project.id, PullRequest.repo == project.repo)
                         .order_by(PullRequest.state != "open", PullRequest.gh_updated_at.desc()).limit(MAX_PRS)):
        # Only an analysis of the present commit speaks for it: a score of older code says nothing about the new one
        risk = db.scalar(select(RiskAssessment).where(
            RiskAssessment.project_id == project.id, RiskAssessment.repo == project.repo,
            RiskAssessment.pr_number == pr.number, RiskAssessment.head_sha == pr.head_sha))
        factors = json.loads(risk.risk_factors or "[]") if risk else []
        prs.append({
            "number": pr.number, "title": _short(pr.title, 120), "url": pr.html_url, "author": pr.author, "state": pr.state,
            "issues": sorted({k.upper() for k in key.findall(f"{pr.title or ''} {(pr.head_ref or '').replace('_', ' ')}")}),
            "risk": risk.risk_label if risk else None, "score": risk.score if risk else None,
            "why": [_short(str(f), 140) for f in factors[:2]], "tests": _tests(db, project, pr),
        })
    out: dict[str, Any] = {"version": 1, "sent_at": _iso(now()), "repo": project.repo, "prs": prs,
           "team": [{"name": _short(m["name"], 80), "github": m["github"] and m["github"]["role"],
                     "jira": m["jira"] and m["jira"]["role"][:80]} for m in members[:MAX_MEMBERS]]}
    while len(json.dumps(out)) > MAX_BYTES and (out["prs"] or out["team"]):
        (out["prs"] if len(out["prs"]) > 5 else out["team"] or out["prs"]).pop()
    return out


def publish(db: Session, user: User, project: Project, members: list[dict]) -> dict:
    value = build(db, project, members)
    token = atlassian_access_token(db, user)
    _ok(_call("PUT", f"https://api.atlassian.com/ex/jira/{user.jira_cloud_id}/rest/api/3/project/{project.jira_key}/properties/{PROPERTY}",
              headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}, json=value),
        "Sending the ship check to Jira", "Your Jira account must administer this project.")
    return {"sent_at": value["sent_at"], "prs": len(value["prs"]), "members": len(value["team"])}
