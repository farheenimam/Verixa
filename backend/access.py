"""T-103 Who may do what in a project.

The account that connected a project is its admin and may do everything. The admin adds other accounts (members.py), each
with a role that is only a starting point: the permissions themselves are kept per person and can be changed one by one.
A member works in the admin's project through the admin's GitHub and Jira links, so what a member may do is decided here,
on the server, never by the screen. The project's settings, its connection and its members stay with the admin.
"""
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Project, ProjectMember, User

PERMISSIONS = {
    "view_analysis": "see the risk analysis",
    "run_analysis": "analyse pull requests",
    "view_tests": "see the tests and their results",
    "run_tests": "run the tests",
    "manage_tests": "change the Test Library and decide on drafted tests",
    "view_bugs": "see bug reports",
    "create_bugs": "create bug reports",
    "edit_bugs": "edit bug reports",
    "manage_bugs": "approve, file and reject bug reports",
    "view_jira": "see the Jira board",
    "manage_jira": "change the Jira settings and links",
}
VIEWS = ("view_analysis", "view_tests", "view_bugs", "view_jira")
ROLES: dict[str, tuple[str, ...]] = {
    "developer": (*VIEWS, "run_analysis", "run_tests"),
    "tester": (*VIEWS, "run_analysis", "run_tests", "manage_tests", "create_bugs", "edit_bugs"),
    "project_manager": (*VIEWS, "create_bugs", "edit_bugs", "manage_bugs", "manage_jira"),
    "viewer": VIEWS,
}
# A bug report shows its test's evidence, so seeing it needs seeing the tests
NEEDS = {"view_bugs": "view_tests", "run_analysis": "view_analysis", "run_tests": "view_tests", "manage_tests": "view_tests", "create_bugs": "view_bugs",
         "edit_bugs": "view_bugs", "manage_bugs": "view_bugs", "manage_jira": "view_jira"}


def with_needed(permissions) -> list[str]:
    """Acting on something needs seeing it, so the matching view permission is always part of the set."""
    chosen = set(permissions)
    while missing := {NEEDS[p] for p in chosen if p in NEEDS} - chosen:
        chosen |= missing
    return [p for p in PERMISSIONS if p in chosen]


def own_project(db: Session, user: User) -> Project | None:
    return db.scalar(select(Project).where(Project.user_id == user.id))


def membership(db: Session, user: User) -> ProjectMember | None:
    """The other account's project this person has open, or None when they are in their own. Read once per request."""
    memo = db.info.setdefault("membership", {})
    if user.id not in memo:
        memo[user.id] = db.scalar(select(ProjectMember).where(
            ProjectMember.user_id == user.id, ProjectMember.joined_at.is_not(None), ProjectMember.is_open).limit(1))
    return memo[user.id]


def project_of(db: Session, user: User) -> Project | None:
    """The project this person is working in now: one they were added to and opened, or their own."""
    member = membership(db, user)
    return db.get(Project, member.project_id) if member else own_project(db, user)


def owner_of(db: Session, user: User) -> User:
    """Whose GitHub and Jira links the open project uses: its admin's."""
    member = membership(db, user)
    project = db.get(Project, member.project_id) if member else None
    return (db.get(User, project.user_id) if project else None) or user


def permissions_of(db: Session, user: User) -> list[str]:
    member = membership(db, user)
    return list(PERMISSIONS) if member is None else [p for p in json.loads(member.permissions) if p in PERMISSIONS]
