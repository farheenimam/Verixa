"""T-104 Verixa and the team's Jira board: `/api/jira`.

A person with the manage_jira permission says how the team works (Kanban or Scrum). Verixa then reads the project's
workflow statuses and every task, and with that person's standing approval:
    a real bug found by a run is filed at once, in the status new work starts in (and, in Scrum, in the active sprint),
    for the project manager to assign in Jira; the same failure is never filed twice while its bug is still open;
    a task moves to Done when its related tests ran and all passed. Any related failure, skip, test that was not run or
    part of the title no test mentions leaves it where it is, with the reason.
Without that approval (both switches off) nothing is written by itself: bugs wait at gate 3 as before.

A task and a test belong together when they share a word that says what they are about ("Discount Module" and "discount
code lowers the total"); a person can set the words of a task. A bug Verixa filed belongs to the test that found it.
Only Jira's platform API is used, so the scopes Verixa already asks for are enough.
"""
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from urllib.parse import quote

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agents.redact import redact
from agents.trace import trace

from . import jira_mcp
from .access import owner_of, project_of
from .accounts import Throttle
from .agent_db import Approval, EvidenceRow, PullRequest, TestResultRow, TestRun, Ticket, _iso
from .api import MAX_INT, can
from .auth import _check_origin
from .db import JiraBoard, JiraTask, Project, SessionLocal, User, get_db, now
from .integrations import _call, _ok, atlassian_access_token
from .jira_filing import adf
from .test_selection import words_of

log = logging.getLogger("verixa.jira")
router = APIRouter(prefix="/api/jira")

SYNC_TTL = timedelta(minutes=2)
MAX_PAGES = 20      # shortcut: the 2000 most recently updated tasks, raise it for a bigger project
MAX_COMMENTS = 20   # comments one run may write about failing tasks
ORDER = {"new": 0, "indeterminate": 1, "done": 2}
SPRINT = "com.pyxis.greenhopper.jira:gh-sprint"
# Words of a task's title that say what kind of work it is, not what it is about
WORK = {"implement", "implementation", "build", "create", "develop", "development", "support", "allow", "enable", "handle",
        "improve", "improvement", "design", "task", "story", "item", "setup", "finish", "complete", "integrate", "integration"}
syncs = Throttle(limit=10, window=60)


class Jira:
    """One Jira site, called as the project's admin."""

    def __init__(self, db: Session, owner: User):
        if not owner.atlassian_token or not owner.jira_cloud_id:
            raise HTTPException(409, "Link Atlassian in Integrations")
        self.owner_id, self.cloud_id = owner.id, owner.jira_cloud_id
        self.base = f"https://api.atlassian.com/ex/jira/{owner.jira_cloud_id}/rest/api/3"
        self.headers = {"Authorization": f"Bearer {atlassian_access_token(db, owner)}", "Accept": "application/json"}

    def __call__(self, method: str, path: str, what: str, **kwargs) -> Any:
        return _ok(_call(method, self.base + path, headers=kwargs.pop("headers", self.headers), **kwargs), what)


# ---------- reading the project ----------

def read_statuses(jira: Jira, key: str) -> list[dict]:
    """Every status of the project's workflows once, in the order a board shows them."""
    found: dict[str, dict] = {}
    for kind in jira("GET", f"/project/{quote(key)}/statuses", "Reading the Jira statuses"):
        for s in kind.get("statuses") or []:
            category = (s.get("statusCategory") or {}).get("key")
            found.setdefault(str(s["id"]), {"id": str(s["id"]), "name": s["name"],
                                            "category": category if category in ORDER else "indeterminate"})
    return sorted(found.values(), key=lambda s: ORDER[s["category"]])  # stable: Jira's own order inside a category


def sprint_field(jira: Jira) -> str | None:
    return next((f["id"] for f in jira("GET", "/field", "Reading the Jira fields")
                 if (f.get("schema") or {}).get("custom") == SPRINT), None)


def _active_sprint(fields: dict, field_id: str | None) -> dict | None:
    value = fields.get(field_id) if field_id else None
    return next((s for s in value if isinstance(s, dict) and s.get("state") == "active"), None) if isinstance(value, list) else None


def read_tasks(jira: Jira, key: str, field_id: str | None) -> list[dict]:
    wanted = ["summary", "status", "issuetype", "assignee", "components", "parent"] + ([field_id] if field_id else [])
    out: list[dict] = []
    params: dict[str, Any] = {"jql": f'project = "{key}" ORDER BY updated DESC', "fields": ",".join(wanted), "maxResults": 100}
    for _ in range(MAX_PAGES):
        page = jira("GET", "/search/jql", "Reading the Jira tasks", params=params)
        for issue in page.get("issues") or []:
            f = issue["fields"]
            status, kind = f["status"], f.get("issuetype") or {}
            parts = f.get("components") or []
            module = parts[0]["name"] if parts else ((f.get("parent") or {}).get("fields") or {}).get("summary")
            category = (status.get("statusCategory") or {}).get("key")
            sprint = _active_sprint(f, field_id)
            out.append({"key": issue["key"], "summary": (f.get("summary") or "")[:300], "kind": (kind.get("name") or "Task")[:60],
                        "is_epic": (kind.get("hierarchyLevel") or 0) > 0, "module": (module or "")[:200] or None,
                        "status_id": str(status["id"]), "status": status["name"][:100],
                        "category": category if category in ORDER else "indeterminate",
                        "assignee": ((f.get("assignee") or {}).get("displayName") or "")[:200] or None,
                        "sprint": (sprint.get("name") or "")[:200] or None if sprint else None})
        if not page.get("nextPageToken"):
            break
        params["nextPageToken"] = page["nextPageToken"]
    return out


def _trouble(exc: Exception) -> str | None:
    """What to tell a person when Jira could not be read or changed, or None when it is a fault of Verixa's own."""
    if isinstance(exc, HTTPException):
        return str(exc.detail)[:500]
    if isinstance(exc, InvalidToken):
        return "The saved sign in cannot be read. Link your account again"
    if isinstance(exc, (AttributeError, KeyError, TypeError, ValueError)):  # an answer of another shape
        return "Jira sent an answer Verixa could not read"
    return None


def sync(db: Session, owner: User, project: Project) -> str | None:
    """Reads the statuses and every task, and makes the saved ones equal to them. A failed read keeps what was there and
    returns why. Commits."""
    project_id, key = project.id, project.jira_key
    board = db.get(JiraBoard, project_id)
    if not board:
        return None
    error, statuses, tasks = None, [], []
    try:
        jira = Jira(db, owner)
        statuses, tasks = read_statuses(jira, key), read_tasks(jira, key, board.sprint_field)
    except Exception as exc:
        error = _trouble(exc)
        if error is None:
            raise
        log.warning("reading the Jira tasks of project %s failed: %s", project_id, type(exc).__name__)
    # The lock makes two reads save one after the other; Jira was read without holding it.
    current = db.scalar(select(Project).where(Project.id == project_id).with_for_update().execution_options(populate_existing=True))
    board = db.get(JiraBoard, project_id, populate_existing=True)
    if not current or not board or current.jira_key != key:
        db.rollback()  # disconnected, or another Jira project was chosen meanwhile
        return "The Jira project changed while it was being read"
    board.tried_at, board.error = now(), error
    if error is None:
        board.synced_at = board.tried_at
        if statuses:
            board.statuses = json.dumps(statuses)
        rows = {t.key: t for t in db.scalars(select(JiraTask).where(JiraTask.project_id == project_id))}
        seen = {t["key"]: t for t in tasks}  # a task that moved between two pages while reading is listed twice
        for task_key, data in seen.items():
            row = rows.get(task_key) or JiraTask(project_id=project_id, key=task_key)
            for name, value in data.items():
                setattr(row, name, value)
            db.add(row)
        for task_key, row in rows.items():
            if task_key not in seen:
                db.delete(row)
    try:
        db.commit()
    except IntegrityError:  # SQLite has no row lock, so two first reads can race; the other one's rows stand
        db.rollback()
    return error


# ---------- which tests speak for a task ----------

@dataclass
class Seen:
    """One test of a run: what it is about and how it ended (passed, failed or not_run)."""
    title: str
    words: set[str]
    outcome: str
    test_id: str = ""


@dataclass
class Verdict:
    verdict: str          # passed, failed, partial or none
    note: str
    sure: bool = False    # every word of the task is covered, so the result is about this task and not a neighbour
    tests: list[str] = field(default_factory=list)


def task_words(task: JiraTask) -> set[str]:
    return words_of(task.link or task.summary) - (set() if task.link else WORK)


def judge(words: set[str], tests: list[Seen], left_out: list[set[str]], complete: bool, exact: set[str] | None = None) -> Verdict:
    """What one run says about a task. `exact` are the tests that found the bug this task is, and then only they count."""
    related = [t for t in tests if (t.test_id in exact if exact else words & t.words)]
    if not related:
        return Verdict("none", "No test of the last run is about this task")
    covered: set[str] = set().union(*(t.words for t in related))
    sure = bool(exact) or words <= covered
    names = [t.title for t in related]
    if failed := [t.title for t in related if t.outcome == "failed"]:
        return Verdict("failed", f"{len(failed)} of {len(related)} related tests failed: {', '.join(failed[:3])}", sure, names)
    if waiting := sum(1 for t in related if t.outcome != "passed"):
        return Verdict("partial", f"{waiting} of {len(related)} related tests did not run", sure, names)
    if not complete:
        return Verdict("partial", "The run did not finish, so passing tests are not enough", sure, names)
    if exact:
        return Verdict("passed", "The test that found this bug passes now", True, names)
    if any(words & w for w in left_out):
        return Verdict("partial", "Some related tests were not part of this run", sure, names)
    if not sure:
        return Verdict("partial", f"No test mentions: {', '.join(sorted(words - covered))}", False, names)
    return Verdict("passed", f"All {len(related)} related tests passed" if len(related) > 1 else "The related test passed", True, names)


def _seen(run: TestRun, r: TestResultRow) -> Seen:
    outcome = "not_run" if r.classification == "deployment_pending" or r.status == "skipped" else "passed" if r.status == "passed" else "failed"
    about = r.title if run.kind == "newman" else f"{r.file.rsplit('/', 1)[-1].rsplit('.spec.', 1)[0]} {r.title}"
    return Seen(r.title, words_of(about), outcome, r.test_id)


# ---------- writing to Jira ----------

def _comment(jira: Jira, key: str, text: str) -> None:
    if jira_mcp.comment(jira.owner_id, jira.cloud_id, key, redact(text)[0]):  # T-105: through Atlassian's MCP when linked
        return
    jira("POST", f"/issue/{quote(key)}/comment", "Commenting in Jira", json={"body": adf(redact(text)[0])})


def _move(jira: Jira, key: str, status_id: str) -> bool:
    """Moves an issue to exactly this status. False when its workflow has no step there from where it is now."""
    steps = jira("GET", f"/issue/{quote(key)}/transitions", "Reading the workflow steps").get("transitions") or []
    step = next((t for t in steps if str((t.get("to") or {}).get("id")) == status_id), None)
    if not step:
        return False
    if not jira_mcp.move(jira.owner_id, jira.cloud_id, key, str(step["id"])):  # T-105: through Atlassian's MCP when linked
        jira("POST", f"/issue/{quote(key)}/transitions", "Moving the task in Jira", json={"transition": {"id": step["id"]}})
    return True


def place(db: Session, owner: User, project: Project, key: str) -> None:
    """Puts a bug that was just filed where the team sees new work: the active sprint in Scrum, and the chosen first
    status. The bug is already in Jira, so trouble here is logged and never undoes or hides that."""
    board = db.get(JiraBoard, project.id)
    if not board:
        return
    board.tried_at = None  # the next look at the board reads Jira again and shows the new bug
    try:
        jira = Jira(db, owner)
        if board.methodology == "scrum" and board.sprint_field:
            page = jira("GET", "/search/jql", "Finding the active sprint", params={
                "jql": f'project = "{project.jira_key}" AND sprint in openSprints()', "fields": board.sprint_field, "maxResults": 1})
            sprint = next((_active_sprint(i["fields"], board.sprint_field) for i in page.get("issues") or []), None)
            if sprint:
                jira("PUT", f"/issue/{quote(key)}", "Adding the bug to the sprint", json={"fields": {board.sprint_field: sprint["id"]}})
        status = jira("GET", f"/issue/{quote(key)}", "Reading the new bug", params={"fields": "status"})["fields"]["status"]
        if str(status["id"]) != board.initial_status:
            _move(jira, key, board.initial_status)
    except Exception as exc:
        log.warning("%s was filed but not placed on the board: %s", key, _trouble(exc) or type(exc).__name__)


MAX_SHOT = 10 * 1024 * 1024


def attach_screenshot(db: Session, owner: User, key: str, ticket: Ticket) -> bool:
    """The failing test's last screenshot (the moment it failed) on the Jira bug, so it shows what the tester would have seen. False when there is none."""
    from .run_store import evidence_path
    found = db.execute(select(EvidenceRow.path, TestRun).join(TestResultRow, EvidenceRow.result_id == TestResultRow.id)
                       .join(TestRun, TestResultRow.run_id == TestRun.id)
                       .where(TestResultRow.run_id == ticket.run_id, TestResultRow.test_id == ticket.test_id, EvidenceRow.kind == "screenshot")
                       .order_by(EvidenceRow.id.desc())).first()  # the last one is taken when the test failed
    if not found:
        return False
    try:
        file = evidence_path(found[1], found[0])
        if not file.is_file() or file.stat().st_size > MAX_SHOT:
            return False
        jira = Jira(db, owner)
        jira("POST", f"/issue/{quote(key)}/attachments", "Attaching the screenshot", headers={**jira.headers, "X-Atlassian-Token": "no-check"},
                        files={"file": (f"{key}-screenshot{file.suffix}", file.read_bytes(), "image/png")})
        return True
    except Exception as exc:  # the bug is filed already; a missing screenshot must not undo that
        log.warning("no screenshot on %s: %s", key, _trouble(exc) or type(exc).__name__)
        return False


def _file_bugs(db: Session, jira: Jira, owner: User, project: Project, board: JiraBoard, run_ids: list[int]) -> list[tuple[str, str]]:
    """Files this run's bug drafts under the board's standing approval, each with its own approval on record."""
    from .tickets_api import file_ticket  # imported here: tickets_api places what it files through this module
    drafts = db.scalars(select(Ticket).where(Ticket.run_id.in_(run_ids), Ticket.state == "draft").order_by(Ticket.id)).all()
    open_keys = set(db.scalars(select(JiraTask.key).where(JiraTask.project_id == project.id, JiraTask.category != "done")))
    filed, again, failed = [], [], 0
    for row in drafts:
        earlier = db.scalar(select(Ticket).where(Ticket.project_id == project.id, Ticket.repo == project.repo, Ticket.test_id == row.test_id,
                                                 Ticket.state == "filed", Ticket.jira_key.in_(open_keys)).order_by(Ticket.id.desc()).limit(1))
        when = datetime.now(timezone.utc)
        approval = Approval(project_id=row.project_id, repo=row.repo, pr_number=row.pr_number or 0, head_sha=row.head_sha, gate="ticket",
                            approved_by=board.set_by, state="approved", finished_at=when,
                            note=f"ticket {row.id}: filed automatically, as set on the Jira board"[:1000])
        db.add(approval)
        db.flush()
        row.state, row.approval_id, row.decided_by, row.decided_at = "approved", approval.id, board.set_by, when
        db.commit()
        if earlier and earlier.jira_key:
            try:
                _comment(jira, earlier.jira_key, f"Verixa: this still fails on {_where(row.pr_number, row.head_sha)}.\n\n{row.title}")
            except Exception as exc:
                log.warning("no comment on %s: %s", earlier.jira_key, _trouble(exc) or type(exc).__name__)
            row.state, row.jira_key, row.jira_url, row.filed_by, row.filed_at = "filed", earlier.jira_key, earlier.jira_url, earlier.filed_by, when
            again.append(earlier.jira_key)
        else:
            file_ticket(db, owner, row, approval)
            filed.append(row.jira_key) if row.jira_key else None
            failed += not row.jira_key
        db.commit()
    lines = []
    if filed:
        lines.append((f"Filed in Jira for the project manager to assign: {', '.join(filed)}", "ok"))
    if again:
        lines.append((f"Already open in Jira, so commented there: {', '.join(sorted(set(again)))}", "info"))
    if failed:
        lines.append((f"{failed} bug{' was' if failed == 1 else 's were'} not taken by Jira: see Tickets to try again", "warn"))
    return lines


def _where(pr_number: int | None, sha: str | None) -> str:
    return " at ".join(p for p in (f"pull request #{pr_number}" if pr_number else "", (sha or "")[:7]) if p) or "staging"


def after_run(project_id: int, approval_id: int, left_out: list[set[str]]) -> list[tuple[str, str]]:
    """Brings Jira up to date with one Run Now press and returns what happened, in words, for the run's steps."""
    with SessionLocal() as db:
        board, project = db.get(JiraBoard, project_id), db.get(Project, project_id)
        owner = db.get(User, project.user_id) if project else None
        if not board or not project or not owner:
            return []
        if error := sync(db, owner, project):
            return [(f"Jira was not updated: {error}", "warn")]
        jira = Jira(db, owner)
        runs = db.scalars(select(TestRun).where(TestRun.approval_id == approval_id)).all()
        lines = _file_bugs(db, jira, owner, project, board, [r.id for r in runs]) if board.auto_file else []

        kinds = {r.id: r for r in runs}
        tests = [_seen(kinds[r.run_id], r) for r in db.scalars(select(TestResultRow).where(TestResultRow.run_id.in_(kinds)))]
        if not tests:
            return lines
        complete = all(r.status == "completed" for r in runs)
        where, sha = _where(runs[0].pr_number, runs[0].head_sha), runs[0].head_sha
        found_by: dict[str, set[str]] = {}
        for key, test_id in db.execute(select(Ticket.jira_key, Ticket.test_id).where(
                Ticket.project_id == project_id, Ticket.repo == project.repo, Ticket.state == "filed", Ticket.jira_key.is_not(None))):
            found_by.setdefault(str(key), set()).add(test_id)
        author = db.scalar(select(PullRequest.author).where(PullRequest.project_id == project_id, PullRequest.number == runs[0].pr_number))
        by = f" by {author}" if author else ""  # who opened the pull request that made the tests pass, written in Jira
        moved, stuck, comments = [], [], 0
        for task in db.scalars(select(JiraTask).where(JiraTask.project_id == project_id, JiraTask.is_epic.is_(False)).order_by(JiraTask.id)).all():
            v = judge(task_words(task), tests, left_out, complete, found_by.get(task.key))
            repeated = (task.verdict, task.checked_sha) == (v.verdict, sha)
            task.verdict, task.note, task.checked_sha, task.checked_at = v.verdict, v.note[:500], sha, now()
            if task.category == "done" or v.verdict not in ("passed", "failed"):
                continue
            listed = "\n".join(f"- {t}" for t in v.tests[:15])
            try:
                if v.verdict == "passed" and board.auto_done:
                    if _move(jira, task.key, board.done_status):
                        done = next((s for s in json.loads(board.statuses) if s["id"] == board.done_status), None)
                        task.status_id, task.category, task.moved_at = board.done_status, "done", now()
                        task.status = done["name"] if done else "Done"
                        moved.append(task.key)
                        db.commit()  # what Jira already did is kept even if the next task fails
                        fixer = f" {'Fixed' if task.kind.lower() == 'bug' else 'Done'}{by}." if by else ""
                        task.note = f"{v.note} on {where}.{fixer}"[:500]
                        _comment(jira, task.key, f"Verixa moved this to {task.status}. {v.note} on {where}.{fixer}\n{listed}")
                    else:
                        stuck.append(task.key)
                        task.note = f"{v.note}, but this Jira workflow has no direct step to the done status from {task.status}"[:500]
                elif v.verdict == "failed" and v.sure and task.key not in found_by and not repeated and comments < MAX_COMMENTS:
                    comments += 1
                    _comment(jira, task.key, f"Verixa: not done yet. {v.note} on {where}.")
            except Exception as exc:
                reason = _trouble(exc)
                if reason is None:
                    raise
                if task.key not in moved:
                    stuck.append(task.key) if v.verdict == "passed" else None
                    task.note = f"{v.note}. Jira was not updated: {reason}"[:500]
        db.commit()
        if moved:
            lines.append((f"Related tests passed, moved to Done in Jira: {', '.join(moved[:10])}{' and more' if len(moved) > 10 else ''}", "ok"))
        if stuck:
            lines.append((f"Related tests passed, but Jira did not move: {', '.join(stuck[:10])}", "warn"))
        if comments:
            lines.append((f"{comments} Jira task{'' if comments == 1 else 's'} kept open because related tests failed", "warn"))
        trace("jira.after_run", project.repo, approval_id=approval_id, moved=moved, stuck=stuck, comments=comments)
        return lines


# ---------- routes ----------

class SettingsIn(BaseModel):
    methodology: Literal["kanban", "scrum"]
    auto_file: bool
    auto_done: bool
    initial_status: str | None = Field(default=None, max_length=40)
    done_status: str | None = Field(default=None, max_length=40)


class LinkIn(BaseModel):
    words: str = Field(max_length=200)


def _project(db: Session, user: User) -> Project:
    project = project_of(db, user)
    if not project:
        raise HTTPException(409, "Connect a repository first")
    return project


def board_json(db: Session, owner: User, project: Project) -> dict:
    board = db.get(JiraBoard, project.id)
    if not board:
        return {"configured": False, "jira_key": project.jira_key, "jira_name": project.jira_name, "tasks": []}
    site = owner.jira_site or ""
    site = site if site.startswith("http") else f"https://{site}"
    bugs = {t.jira_key: t.test_id for t in db.scalars(select(Ticket).where(Ticket.project_id == project.id, Ticket.jira_key.is_not(None)))}
    return {
        "configured": True, "jira_key": project.jira_key, "jira_name": project.jira_name, "methodology": board.methodology,
        "statuses": json.loads(board.statuses), "initial_status": board.initial_status, "done_status": board.done_status,
        "auto_file": board.auto_file, "auto_done": board.auto_done, "synced_at": _iso(board.synced_at), "error": board.error,
        "mcp": jira_mcp.connected(db, owner.id),
        "tasks": [{"id": t.id, "key": t.key, "url": f"{site}/browse/{t.key}", "summary": t.summary, "kind": t.kind, "is_epic": t.is_epic,
                   "module": t.module, "status_id": t.status_id, "assignee": t.assignee, "sprint": t.sprint, "link": t.link,
                   "words": sorted(task_words(t)), "bug_of": bugs.get(t.key), "verdict": t.verdict, "note": t.note,
                   "checked_at": _iso(t.checked_at), "moved_at": _iso(t.moved_at)}
                  for t in db.scalars(select(JiraTask).where(JiraTask.project_id == project.id).order_by(JiraTask.id))],
    }


@router.get("")
def show(user: User = Depends(can("view_jira")), db: Session = Depends(get_db)):
    project, owner = _project(db, user), owner_of(db, user)
    board = db.get(JiraBoard, project.id)
    tried = board.tried_at if board else None
    if tried and not tried.tzinfo:
        tried = tried.replace(tzinfo=timezone.utc)  # SQLite drops the time zone
    if board and (not tried or now() - tried > SYNC_TTL):
        sync(db, owner, project)
    return board_json(db, owner, project)


@router.post("/sync")
def sync_now(request: Request, user: User = Depends(can("view_jira")), db: Session = Depends(get_db)):
    _check_origin(request)
    project, owner = _project(db, user), owner_of(db, user)
    if wait := syncs.retry_after(str(user.id)):
        raise HTTPException(429, f"Too many refreshes in a row. Try again in {wait} seconds", headers={"Retry-After": str(wait)})
    syncs.fail(str(user.id))
    sync(db, owner, project)
    return board_json(db, owner, project)


@router.post("/settings")
def settings(body: SettingsIn, request: Request, user: User = Depends(can("manage_jira")), db: Session = Depends(get_db)):
    """Connects the board, or changes how it works. The statuses are read now, so a choice is never of one that is gone."""
    _check_origin(request)
    project, owner = _project(db, user), owner_of(db, user)
    board = db.get(JiraBoard, project.id) or JiraBoard(project_id=project.id)
    try:
        jira = Jira(db, owner)
        statuses, field_id = read_statuses(jira, project.jira_key), sprint_field(jira)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(502, _trouble(exc))
    named = {s["id"]: s for s in statuses}
    first = body.initial_status or next((s["id"] for s in statuses if s["category"] == "new"), None)
    finished = [s for s in statuses if s["category"] == "done"]
    # "Won't do" also counts as done in Jira, so a status that is simply called Done is the better guess
    done = body.done_status or next((s["id"] for s in finished if s["name"].casefold() == "done"), finished[0]["id"] if finished else None)
    if not first or not done:
        raise HTTPException(409, "This Jira project needs a status to start in and one that counts as done")
    if first not in named or named[first]["category"] == "done":
        raise HTTPException(400, "Choose a status for new bugs that is not a done status")
    if done not in named or named[done]["category"] != "done":
        raise HTTPException(400, "Choose a done status for finished tasks")
    board.methodology, board.auto_file, board.auto_done = body.methodology, body.auto_file, body.auto_done
    board.statuses, board.initial_status, board.done_status, board.sprint_field = json.dumps(statuses), first, done, field_id
    board.set_by = user.id
    db.add(board)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Somebody else connected the board at the same moment. Reload the page")
    sync(db, owner, project)
    return board_json(db, owner, project)


@router.post("/tasks/{task_id}/link")
def link(body: LinkIn, request: Request, task_id: int = Path(ge=1, le=MAX_INT), user: User = Depends(can("manage_jira")),
         db: Session = Depends(get_db)):
    """The words that decide which tests are about this task; empty goes back to its title."""
    _check_origin(request)
    project = _project(db, user)
    task = db.get(JiraTask, task_id)
    if not task or task.project_id != project.id:
        raise HTTPException(404, "No such task")
    words = " ".join(body.words.split())
    if words and not words_of(words):
        raise HTTPException(400, "Use at least one word of four letters or more that appears in the names of the tests")
    task.link = words or None
    task.verdict = task.note = task.checked_sha = task.checked_at = None  # said about other tests
    db.commit()
    return board_json(db, owner_of(db, user), project)
