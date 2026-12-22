"""T-073 Jira filing through an interface with a fallback.

    JiraFiler                    the interface: file(issue) -> FiledIssue
      AtlassianFiler             official Atlassian integration: the account's OAuth token (linked in T-020) and its Jira
                                 cloud id, https://api.atlassian.com/ex/jira/{cloud id}/rest/api/3/issue
      ApiTokenFiler              fallback: a Jira site address with an email and API token from .env (JIRA_BASE_URL,
                                 JIRA_EMAIL, JIRA_API_TOKEN), https://<site>/rest/api/3/issue with basic auth
    filer_for(db, user)          the account's Atlassian link when it has one, else the fallback when it is configured

file_approved() is the only way in from the app. It files nothing unless the approval is gate 3 ("ticket") and
approved (project rules: nothing is filed without approval; the approval itself is T-074), hides secrets in the summary and
description first (SECURITY.md), and returns the Jira key, which the caller stores. The ticket's own schema and draft
are T-072; this module takes the Jira fields only.

A 5xx answer or a dropped connection is tried once more; a 4xx is not (it would fail the same way) and its Jira error
messages are passed on. Nothing here logs the token or the auth header.
"""
import base64
import time
from typing import Protocol

import httpx
from pydantic import BaseModel, Field, field_validator

from agents.redact import hide_secrets

from .settings import settings

TIMEOUT = 20
RETRY_PAUSE = 1.0


class JiraIssue(BaseModel):
    project_key: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,9}$")
    summary: str = Field(min_length=1, max_length=255)
    description: str = ""
    issue_type: str = "Bug"
    labels: list[str] = ["verixa"]

    @field_validator("summary")
    @classmethod
    def one_line(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("labels")
    @classmethod
    def no_spaces(cls, value: list[str]) -> list[str]:  # Jira refuses a label with a space in it
        return [label.replace(" ", "-") for label in value if label.strip()]


class FiledIssue(BaseModel):
    key: str
    url: str
    filed_by: str  # "atlassian" or "api_token"


class JiraError(Exception):
    """Filing failed. status is Jira's HTTP status (0 when it could not be reached)."""
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


class JiraFiler(Protocol):
    name: str

    def file(self, issue: JiraIssue) -> FiledIssue: ...


def adf(text: str) -> dict:
    """Plain text as an Atlassian Document Format document: blank lines split paragraphs, ``` fences make code blocks."""
    content: list[dict] = []
    para: list[str] = []
    code: list[str] | None = None

    def flush() -> None:
        if para:
            lines = [ln for ln in para]
            nodes: list[dict] = []
            for i, ln in enumerate(lines):
                if i:
                    nodes.append({"type": "hardBreak"})
                if ln:
                    nodes.append({"type": "text", "text": ln})
            content.append({"type": "paragraph", "content": nodes})
            para.clear()
    for line in text.splitlines():
        if line.strip().startswith("```"):
            if code is None:
                flush()
                code = []
            else:
                content.append({"type": "codeBlock", "content": [{"type": "text", "text": "\n".join(code) or " "}]})
                code = None
            continue
        if code is not None:
            code.append(line)
        elif line.strip():
            para.append(line.rstrip())
        else:
            flush()
    if code is not None:  # an unclosed fence is still code
        content.append({"type": "codeBlock", "content": [{"type": "text", "text": "\n".join(code) or " "}]})
    flush()
    return {"type": "doc", "version": 1, "content": content or [{"type": "paragraph", "content": []}]}


def payload(issue: JiraIssue) -> dict:
    return {"fields": {"project": {"key": issue.project_key}, "summary": issue.summary, "issuetype": {"name": issue.issue_type},
                       "labels": issue.labels, "description": adf(issue.description)}}


def _post(url: str, headers: dict, body: dict) -> httpx.Response:
    last: Exception | None = None
    for attempt in range(2):
        try:
            r = httpx.post(url, headers=headers, json=body, timeout=TIMEOUT)
        except httpx.HTTPError as exc:
            last = exc
        else:
            if r.status_code < 500:
                return r
            last = JiraError(f"Jira answered {r.status_code}", r.status_code)
        if attempt == 0:
            time.sleep(RETRY_PAUSE)
    if isinstance(last, JiraError):
        raise last
    raise JiraError(f"Could not reach Jira ({type(last).__name__})")


def _answer(r: httpx.Response) -> dict:
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code in (401, 403):
        raise JiraError("Jira refused the credentials. Link Jira again, or check the API token", r.status_code)
    if r.status_code >= 400:
        msgs = list((data.get("errorMessages") or [])) + [f"{k}: {v}" for k, v in (data.get("errors") or {}).items()]
        raise JiraError(f"Jira refused the issue ({r.status_code}): " + ("; ".join(map(str, msgs)) or "no reason given"),
                        r.status_code)
    if not isinstance(data, dict) or not data.get("key"):
        raise JiraError("Jira answered without an issue key", r.status_code)
    return data


class AtlassianFiler:
    """The official integration: the account's own OAuth token, so the issue is filed as that person."""
    name = "atlassian"

    def __init__(self, token: str, cloud_id: str, site: str, api: str = "https://api.atlassian.com", mcp_user: int | None = None):
        self.token, self.cloud_id, self.site, self.api = token, cloud_id, site.rstrip("/"), api.rstrip("/")
        self.mcp_user = mcp_user  # T-105: the account whose Atlassian MCP sign in creates the issue

    def file(self, issue: JiraIssue) -> FiledIssue:
        site = self.site if self.site.startswith("http") else f"https://{self.site}"
        if self.mcp_user is not None:
            from . import jira_mcp
            if key := jira_mcp.create(self.mcp_user, self.cloud_id, issue.project_key, issue.summary, issue.issue_type, issue.description, issue.labels):
                return FiledIssue(key=key, url=f"{site}/browse/{key}", filed_by="jira_mcp")
        r = _post(f"{self.api}/ex/jira/{self.cloud_id}/rest/api/3/issue",
                  {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}, payload(issue))
        key = _answer(r)["key"]
        return FiledIssue(key=key, url=f"{site}/browse/{key}", filed_by=self.name)


class ApiTokenFiler:
    """The fallback: one Jira site with an email and API token from .env, for when no account has Jira linked."""
    name = "api_token"

    def __init__(self, base_url: str, email: str, token: str):
        self.base = base_url.rstrip("/")
        self.auth = "Basic " + base64.b64encode(f"{email}:{token}".encode()).decode()

    def file(self, issue: JiraIssue) -> FiledIssue:
        r = _post(f"{self.base}/rest/api/3/issue", {"Authorization": self.auth, "Accept": "application/json"}, payload(issue))
        key = _answer(r)["key"]
        return FiledIssue(key=key, url=f"{self.base}/browse/{key}", filed_by=self.name)


def fallback() -> ApiTokenFiler | None:
    if settings.jira_base_url and settings.jira_email and settings.jira_api_token:
        return ApiTokenFiler(settings.jira_base_url, settings.jira_email, settings.jira_api_token)
    return None


def filer_for(db, user) -> JiraFiler:
    """The account's Atlassian link first, the .env fallback second."""
    if user is not None and user.atlassian_token and user.jira_cloud_id:
        from .integrations import atlassian_access_token
        from .jira_mcp import connected
        return AtlassianFiler(atlassian_access_token(db, user), user.jira_cloud_id, user.jira_site or "",
                              mcp_user=user.id if db is not None and connected(db, user.id) else None)
    filer = fallback()
    if filer is None:
        raise JiraError("Jira is not connected: link Jira in Integrations, or set JIRA_BASE_URL, JIRA_EMAIL and JIRA_API_TOKEN")
    return filer


def clean(issue: JiraIssue) -> tuple[JiraIssue, int]:
    """The issue with secrets hidden in its summary and description, and how many were hidden."""
    summary, n1 = hide_secrets(issue.summary)
    description, n2 = hide_secrets(issue.description)
    return issue.model_copy(update={"summary": summary[:255], "description": description}), n1 + n2


def file_approved(approval, issue: JiraIssue, filer: JiraFiler) -> FiledIssue:
    """Files the issue only for an approved gate 3 (ticket) approval. Secrets are hidden before it leaves Verixa."""
    if approval is None or getattr(approval, "gate", None) != "ticket" or getattr(approval, "state", None) != "approved":
        raise PermissionError("Nothing is filed in Jira without an approved ticket (gate 3)")
    cleaned, _ = clean(issue)
    try:
        return filer.file(cleaned)
    except JiraError as exc:
        # Jira's own Kanban and Scrum templates may have no Bug type (only Task, Story, Epic): file it as a Task labelled bug
        if cleaned.issue_type != "Bug" or exc.status != 400 or "issuetype" not in str(exc).lower():
            raise
        return filer.file(cleaned.model_copy(update={"issue_type": "Task", "labels": [*cleaned.labels, "bug"]}))
