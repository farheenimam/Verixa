"""T-103 `/api/members`: the project's admin adds people, gives each a role and permissions, and removes them.

    GET  /api/members                    the people of the open project; the admin also sees how each was invited
    POST /api/members                    {who, role, permissions?}  who: an email or a GitHub username
    POST /api/members/{id}               {role, permissions?}       changes them; they count from the next request on
    POST /api/members/{id}/remove        access ends at once
    GET  /api/members/workspaces         this account's own project, the ones it is in, and invitations waiting for it
    POST /api/members/{id}/join, /leave  the invited person accepts, or declines or leaves
    POST /api/members/open               {member_id | null}         switches to that project, or back to the own one

An invitation is matched to an account by an email Verixa has verified or the GitHub account it is linked to, and gives
nothing until that person accepts it.
"""
import json
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .access import NEEDS, PERMISSIONS, ROLES, membership, own_project, owner_of, project_of, with_needed
from .accounts import email_problem, normalize_email
from .agent_db import _iso
from .api import MAX_INT, current_user
from .auth import _check_origin, account_json
from .db import Project, ProjectMember, User, get_db, now

router = APIRouter(prefix="/api/members")
MAX_MEMBERS = 100
GITHUB_NAME = re.compile(r"[a-z\d](?:[a-z\d-]{0,38})")
Role = Literal["developer", "tester", "project_manager", "viewer"]


class AccessIn(BaseModel):
    role: Role
    permissions: list[str] | None = Field(default=None, max_length=len(PERMISSIONS))  # None: the role's own

    @field_validator("permissions")
    @classmethod
    def known(cls, value: list[str] | None) -> list[str] | None:
        if value and (unknown := set(value) - set(PERMISSIONS)):
            raise ValueError(f"Unknown permission: {sorted(unknown)[0][:40]}")
        return value

    def stored(self) -> str:
        return json.dumps(with_needed(ROLES[self.role] if self.permissions is None else self.permissions))


class InviteIn(AccessIn):
    who: str = Field(min_length=1, max_length=254)


class OpenIn(BaseModel):
    member_id: int | None = Field(default=None, ge=1, le=MAX_INT)


def _admin_project(db: Session, user: User) -> Project:
    project = project_of(db, user)
    if not project:
        raise HTTPException(409, "Connect a repository first")
    if project.user_id != user.id:
        raise HTTPException(403, f"Only {account_json(owner_of(db, user))['name']}, the admin, can manage members")
    return project


def _names(user: User) -> list[str]:
    return [n.lower() for n in (user.email, user.github_login) if n]


def _json(db: Session, m: ProjectMember, viewer: User, admin: bool) -> dict:
    person = db.get(User, m.user_id) if m.user_id else None
    return {"id": m.id, "name": account_json(person)["name"] if person else m.invitee if admin else "Invited person",
            "who": m.invitee if admin else None, "role": m.role, "permissions": json.loads(m.permissions),
            "joined": m.joined_at is not None, "is_you": m.user_id == viewer.id, "added_at": _iso(m.created_at)}


@router.get("")
def members(user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = project_of(db, user)
    if not project:
        raise HTTPException(409, "Connect a repository first")
    admin = project.user_id == user.id
    rows = db.scalars(select(ProjectMember).where(ProjectMember.project_id == project.id).order_by(ProjectMember.id))
    return {"can_manage": admin, "admin": account_json(owner_of(db, user))["name"], "permissions": PERMISSIONS, "needs": NEEDS,
            "roles": ROLES, "members": [_json(db, m, user, admin) for m in rows if admin or m.joined_at]}


@router.post("", status_code=201)
def invite(body: InviteIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _check_origin(request)
    project = _admin_project(db, user)
    who = normalize_email(body.who).lstrip("@") if "@" in body.who.strip()[1:] else body.who.strip().lstrip("@").lower()
    if "@" in who:
        if problem := email_problem(who):
            raise HTTPException(400, problem)
    elif not GITHUB_NAME.fullmatch(who):
        raise HTTPException(400, "Enter an email address or a GitHub username")
    if who in _names(user):
        raise HTTPException(400, "You are already the admin of this project")
    if len(db.scalars(select(ProjectMember.id).where(ProjectMember.project_id == project.id)).all()) >= MAX_MEMBERS:
        raise HTTPException(409, f"A project can have at most {MAX_MEMBERS} members")
    row = ProjectMember(project_id=project.id, invitee=who, role=body.role, permissions=body.stored())
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, f"{who} is already in this project")
    return _json(db, row, user, True)


@router.get("/workspaces")
def workspaces(user: User = Depends(current_user), db: Session = Depends(get_db)):
    open_now, own = membership(db, user), own_project(db, user)
    out: list[dict] = [{"member_id": None, "repo": own.repo if own else None, "admin": None, "role": "admin", "joined": True, "open": open_now is None}]
    rows = db.scalars(select(ProjectMember).where(
        (ProjectMember.user_id == user.id) | (ProjectMember.user_id.is_(None) & ProjectMember.invitee.in_(_names(user))))
        .order_by(ProjectMember.id))
    for m in rows:
        project = db.get(Project, m.project_id)
        admin = db.get(User, project.user_id) if project else None
        if project and admin and admin.id != user.id:
            out.append({"member_id": m.id, "repo": project.repo, "admin": account_json(admin)["name"], "role": m.role,
                        "joined": m.joined_at is not None, "open": open_now is not None and open_now.id == m.id})
    return {"items": out}


def _open(db: Session, user: User, row: ProjectMember | None) -> None:
    db.execute(update(ProjectMember).where(ProjectMember.user_id == user.id).values(is_open=False))
    if row:
        row.is_open = True
    db.commit()


def _mine(db: Session, user: User, member_id: int) -> ProjectMember:
    row = db.get(ProjectMember, member_id, with_for_update=True)
    if not row or not (row.user_id == user.id or (row.user_id is None and row.invitee in _names(user))):
        raise HTTPException(404, "This invitation is no longer there")
    return row


@router.post("/open", status_code=204)
def open_workspace(body: OpenIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _check_origin(request)
    row = _mine(db, user, body.member_id) if body.member_id else None
    if row and not row.joined_at:
        raise HTTPException(409, "Accept the invitation first")
    _open(db, user, row)
    return Response(status_code=204)


@router.post("/{member_id}/join", status_code=204)
def join(request: Request, member_id: int = Path(ge=1, le=MAX_INT), user: User = Depends(current_user), db: Session = Depends(get_db)):
    _check_origin(request)
    row = _mine(db, user, member_id)
    if db.scalar(select(ProjectMember.id).where(ProjectMember.project_id == row.project_id, ProjectMember.user_id == user.id,
                                                ProjectMember.id != row.id)):
        raise HTTPException(409, "You are already in this project")  # invited by email and by GitHub username
    row.user_id, row.joined_at = user.id, row.joined_at or now()
    db.flush()
    _open(db, user, row)
    return Response(status_code=204)


@router.post("/{member_id}/leave", status_code=204)
def leave(request: Request, member_id: int = Path(ge=1, le=MAX_INT), user: User = Depends(current_user), db: Session = Depends(get_db)):
    _check_origin(request)
    db.delete(_mine(db, user, member_id))
    db.commit()
    return Response(status_code=204)


def _managed(db: Session, user: User, member_id: int) -> ProjectMember:
    project = _admin_project(db, user)
    row = db.get(ProjectMember, member_id)
    if not row or row.project_id != project.id:
        raise HTTPException(404, "No such member")
    return row


@router.post("/{member_id}")
def change(body: AccessIn, request: Request, member_id: int = Path(ge=1, le=MAX_INT), user: User = Depends(current_user),
           db: Session = Depends(get_db)):
    _check_origin(request)
    row = _managed(db, user, member_id)
    row.role, row.permissions = body.role, body.stored()
    db.commit()
    return _json(db, row, user, True)


@router.post("/{member_id}/remove", status_code=204)
def remove(request: Request, member_id: int = Path(ge=1, le=MAX_INT), user: User = Depends(current_user), db: Session = Depends(get_db)):
    _check_origin(request)
    db.delete(_managed(db, user, member_id))
    db.commit()
    return Response(status_code=204)
