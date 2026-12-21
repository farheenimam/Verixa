"""T-101 Team Collaboration: one team per project, made of everybody on its GitHub repository and its Jira project.

GitHub gives the repository's collaborators, Jira gives the people and groups in the project's roles. Each source is read
whole and then replaces its own saved rows, so a person added, changed or removed there is added, changed or removed here.
A source that cannot be read keeps its last known members and says why: an outage never empties a team.

The list is read again when it is older than TEAM_TTL and somebody opens the Team page, when a person presses Refresh, and
when GitHub's `member` webhook says a collaborator changed.
"""
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .accounts import Throttle
from .agent_db import PullRequest, _iso
from .access import owner_of
from .api import can, current_user, project_of
from .auth import _check_origin
from .db import Project, SessionLocal, TeamMember, TeamSource, User, get_db, now
from .integrations import _call, _gh, _ok, atlassian_access_token, github_access_token
from .ship_check import publish

log = logging.getLogger("verixa.team")
router = APIRouter(prefix="/api/team")

TEAM_TTL = timedelta(minutes=2)
MAX_PAGES = 5  # shortcut: 500 collaborators, raise it for a bigger repository
GITHUB_ROLES = {"admin": "Admin", "maintain": "Maintainer", "write": "Write", "triage": "Triage", "read": "Read"}
REFUSED = (401, 403, 404)  # Jira answers any of these to somebody who does not administer the project
APP_ROLE = "atlassian-addons-project-access"  # Jira's own role for installed apps, never people
refreshes = Throttle(limit=10, window=60)


# ---------- reading the two sources ----------

def github_team(token: str, repo: str, known: dict[str, str | None]) -> list[dict]:
    """Every collaborator with their role. `known` holds the names already saved, so a profile is read once."""
    people: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        batch = _ok(_call("GET", f"https://api.github.com/repos/{repo}/collaborators", headers=_gh(token),
                          params={"per_page": 100, "page": page}),
                    "Reading the GitHub team", "Your GitHub account needs write access to this repository.")
        people += [p for p in batch if p.get("login")]
        if len(batch) < 100:
            break
    else:
        raise HTTPException(502, f"This repository has more than {MAX_PAGES * 100} collaborators, which Verixa cannot list yet")

    def name_of(login: str) -> str | None:
        try:
            return _ok(_call("GET", f"https://api.github.com/users/{quote(login)}", headers=_gh(token)), "Profile").get("name")
        except HTTPException:
            return None  # a profile that cannot be read costs the person's name, not the team

    unknown = [p["login"] for p in people if not known.get(p["login"])]
    with ThreadPoolExecutor(max_workers=8) as pool:
        names = {**known, **dict(zip(unknown, pool.map(name_of, unknown)))}
    return [{"external_id": p["login"], "name": names.get(p["login"]), "is_group": False,
             "role": GITHUB_ROLES.get(p.get("role_name") or "", p.get("role_name") or "Collaborator")} for p in people]


def jira_team(token: str, cloud_id: str, key: str) -> tuple[list[dict], str | None]:
    """Everybody in the project's roles, and the Atlassian account id the token belongs to. Somebody who does not
    administer the project may not read its roles; then the people who can be assigned its work are the team."""
    base = f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/api/3"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    def get(path: str, **params):
        return _call("GET", base + path, headers=headers, params=params)

    me = _ok(get("/myself"), "Reading your Jira profile").get("accountId")
    found: dict[str, dict] = {}

    def add(external_id: str, name: str | None, role: str, is_group: bool = False) -> None:
        row = found.setdefault(external_id, {"external_id": external_id, "name": name,
                                             "is_group": is_group, "roles": []})
        if role not in row["roles"]:
            row["roles"].append(role)

    roles = get(f"/project/{quote(key)}/role")
    refused = roles.status_code in REFUSED
    if not refused:
        for role, url in _ok(roles, "Reading the Jira project roles").items():
            role_id = str(url).rstrip("/").rsplit("/", 1)[-1]
            if role == APP_ROLE or not role_id.isdigit():
                continue
            answer = get(f"/project/{quote(key)}/role/{role_id}")
            if answer.status_code in REFUSED:
                refused = True
                break
            for actor in _ok(answer, "Reading the Jira project roles").get("actors") or []:
                if user := actor.get("actorUser"):
                    if user.get("accountId"):
                        add(user["accountId"], actor.get("displayName"), role)
                elif group := actor.get("actorGroup"):
                    add(f"group:{group.get('groupId') or group.get('name')}", group.get("displayName") or actor.get("displayName"),
                        role, is_group=True)
    if refused:
        found.clear()  # a half read list would look like people were removed
        for start in range(0, MAX_PAGES * 100, 100):
            page = _ok(get("/user/assignable/search", project=key, startAt=start, maxResults=100), "Reading the Jira team",
                       "Your Jira account needs access to this project.")
            for user in page:
                if user.get("accountId") and user.get("accountType", "atlassian") == "atlassian":
                    add(user["accountId"], user.get("displayName"), "Can be assigned")
            if not page:  # Jira filters after paging, so a short page is not the last one
                break
    return [{**{k: v for k, v in p.items() if k != "roles"}, "role": ", ".join(p["roles"])} for p in found.values()], me


# ---------- saving ----------

def _store(db: Session, project: Project, source: str, people: list[dict], owner: str | None) -> None:
    """Makes the saved rows of this source equal to `people`: new ones in, changed ones updated, missing ones out."""
    rows = {m.external_id: m for m in db.scalars(select(TeamMember).where(TeamMember.project_id == project.id,
                                                                          TeamMember.source == source))}
    seen = set()
    for p in people:
        external_id = p["external_id"][:200]
        if external_id in seen:
            continue
        seen.add(external_id)
        row = rows.get(external_id) or TeamMember(project_id=project.id, source=source, external_id=external_id)
        row.name = (p["name"] or "")[:200] or None
        row.role, row.is_group, row.is_owner = p["role"][:300], p["is_group"], external_id == owner
        db.add(row)
    for external_id, row in rows.items():
        if external_id not in seen:
            db.delete(row)


def sync(db: Session, user: User, project: Project, sources: tuple[str, ...] = ("github", "jira")) -> None:
    """Reads the sources and saves them, each on its own: one failing never touches the other. Commits."""
    for source in sources:
        repo, key, project_id = project.repo, project.jira_key, project.id
        error = None
        people: list[dict] = []
        owner = None
        try:
            if source == "github":
                if not user.github_token:
                    raise HTTPException(409, "Link GitHub in Integrations")
                known = {m.external_id: m.name for m in db.scalars(select(TeamMember).where(
                    TeamMember.project_id == project_id, TeamMember.source == "github"))}
                people, owner = github_team(github_access_token(db, user), repo, known), user.github_login
            else:
                if not user.atlassian_token or not user.jira_cloud_id:
                    raise HTTPException(409, "Link Atlassian in Integrations")
                people, owner = jira_team(atlassian_access_token(db, user), user.jira_cloud_id, key)
        except HTTPException as exc:
            error = str(exc.detail)[:500]
        except InvalidToken:
            error = "The saved sign in cannot be read. Link your account again"
        except (AttributeError, KeyError, TypeError, ValueError) as exc:  # an answer of another shape
            log.warning("reading the %s team of %s failed: %s", source, repo, type(exc).__name__)
            error = f"{'GitHub' if source == 'github' else 'Jira'} sent an answer Verixa could not read"

        # The lock makes two refreshes write one after the other; the reading above was done without holding it.
        project_now = db.scalar(select(Project).where(Project.id == project_id).with_for_update()
                                .execution_options(populate_existing=True))
        if not project_now or (project_now.repo, project_now.jira_key) != (repo, key):
            db.rollback()  # disconnected or switched to another repository while reading: this team is not its team
            return
        if error is None:
            _store(db, project_now, source, people, owner)
        state = db.get(TeamSource, (project_id, source)) or TeamSource(project_id=project_id, source=source)
        state.tried_at, state.error = now(), error
        if error is None:
            state.synced_at = state.tried_at
        db.add(state)
        try:
            db.commit()
        except IntegrityError:  # SQLite has no row lock, so the first two reads can race; the other one's rows stand
            db.rollback()


def is_stale(db: Session, project: Project) -> bool:
    tried = db.scalars(select(TeamSource.tried_at).where(TeamSource.project_id == project.id)).all()
    if len(tried) < 2:
        return True
    oldest = min(t if t.tzinfo else t.replace(tzinfo=timezone.utc) for t in tried)  # SQLite drops the time zone
    return datetime.now(timezone.utc) - oldest > TEAM_TTL


def collaborators_changed(repo: str) -> None:
    """GitHub's `member` webhook: a collaborator was added, changed or removed."""
    with SessionLocal() as db:
        for project_id in db.scalars(select(Project.id).where(Project.repo == repo)).all():
            project = db.get(Project, project_id)
            user = db.get(User, project.user_id) if project else None
            if not project or not user:
                continue
            try:
                sync(db, user, project, ("github",))
            except Exception:  # one project's trouble never costs the others their update
                db.rollback()
                log.exception("could not refresh the team of project %s", project_id)


# ---------- one person, two accounts ----------

def _words(name: str | None) -> str:
    return " ".join(sorted(re.findall(r"\w+", (name or "").casefold())))


def unify(rows: list[TeamMember]) -> list[dict]:
    """The same person on GitHub and in Jira becomes one member. They are joined when it is the account that connected
    the project (certain), or when exactly one person on each side has the same full name (shown as matched by name)."""
    github = [r for r in rows if r.source == "github"]
    jira = [r for r in rows if r.source == "jira"]
    pairs: dict[int, tuple[TeamMember, str]] = {}
    owners = [r for r in jira if r.is_owner]
    for g in github:
        if g.is_owner and owners:
            pairs[g.id] = (owners[0], "account")
    taken = {j.id for j, _ in pairs.values()}
    by_name: dict[str, tuple[list[TeamMember], list[TeamMember]]] = {}
    for side, people in enumerate((github, jira)):
        for r in people:
            words = _words(r.name)
            if " " in words and not r.is_group and r.id not in pairs and r.id not in taken:  # one word is too common to match on
                by_name.setdefault(words, ([], []))[side].append(r)
    for gs, js in by_name.values():
        if len(gs) == 1 and len(js) == 1:
            pairs[gs[0].id] = (js[0], "name")
    joined = {j.id for j, _ in pairs.values()}

    def member(g: TeamMember | None, j: TeamMember | None, matched_by: str | None) -> dict:
        one = g or j
        assert one is not None
        return {"name": (j and j.name) or (g and g.name) or one.external_id, "is_group": one.is_group,
                "is_you": any(r is not None and r.is_owner for r in (g, j)), "matched_by": matched_by,
                "github": {"login": g.external_id, "role": g.role} if g else None,
                "jira": {"role": j.role} if j else None}

    out = [member(g, *pairs.get(g.id, (None, None))) for g in github]
    out += [member(None, j, None) for j in jira if j.id not in joined]
    return sorted(out, key=lambda m: (m["is_group"], not (m["github"] and m["jira"]), m["name"].casefold()))


def team_json(db: Session, project: Project) -> dict:
    rows = list(db.scalars(select(TeamMember).where(TeamMember.project_id == project.id).order_by(TeamMember.id)))
    states = {s.source: s for s in db.scalars(select(TeamSource).where(TeamSource.project_id == project.id))}
    open_prs: dict[str, int] = {}
    for author, count in db.execute(select(PullRequest.author, func.count()).where(
            PullRequest.project_id == project.id, PullRequest.repo == project.repo, PullRequest.state == "open")
            .group_by(PullRequest.author)):
        open_prs[(author or "").casefold()] = count
    members = unify(rows)
    for m in members:
        m["open_prs"] = open_prs.get(m["github"]["login"].casefold(), 0) if m["github"] else 0
    return {
        "repo": project.repo, "jira_key": project.jira_key, "jira_name": project.jira_name, "members": members,
        "sources": {s: {"synced_at": _iso(states[s].synced_at) if s in states else None,
                        "error": states[s].error if s in states else None} for s in ("github", "jira")},
    }


# ---------- routes ----------

def _connected(db: Session, user: User) -> Project:
    project = project_of(db, user)
    if not project:
        raise HTTPException(409, "Connect a repository first")
    return project


def _answer(db: Session, user: User) -> dict:
    db.expire_all()
    answer = team_json(db, _connected(db, user))
    if owner_of(db, user).id != user.id:  # is_you marks the admin's own accounts, and somebody else is looking
        for m in answer["members"]:
            m["is_you"] = bool(m["github"] and user.github_login and m["github"]["login"].casefold() == user.github_login.casefold())
    return answer


@router.get("")
def team(user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = _connected(db, user)
    if is_stale(db, project):
        sync(db, owner_of(db, user), project)
    return _answer(db, user)


@router.post("/refresh")
def refresh(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _check_origin(request)
    project = _connected(db, user)
    if wait := refreshes.retry_after(str(user.id)):
        raise HTTPException(429, f"Too many refreshes in a row. Try again in {wait} seconds", headers={"Retry-After": str(wait)})
    refreshes.fail(str(user.id))
    sync(db, owner_of(db, user), project)
    return _answer(db, user)


@router.post("/ship-check")
def ship_check(request: Request, user: User = Depends(can("manage_jira")), db: Session = Depends(get_db)):
    """Sends the risk, test results and team of this project to Jira, for the Verixa Ship Check app. Only on a press."""
    _check_origin(request)
    project = _connected(db, user)
    owner = owner_of(db, user)
    if not owner.atlassian_token or not owner.jira_cloud_id:
        raise HTTPException(409, "Link Atlassian in Integrations")
    return publish(db, owner, project, team_json(db, project)["members"])
