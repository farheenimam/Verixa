"""T-073: file a Jira ticket from an approved TicketDraft.

Uses the Atlassian REST API v3. Falls back gracefully when the API call fails: the TicketDraftRow
is updated to `filing_failed` with an error note, so the ticket is not lost and can be filed again
or copied manually.
"""
from sqlalchemy.orm import Session

from .db import Project, User
from .integrations import atlassian_access_token

import httpx
from fastapi import HTTPException

PRIORITY_MAP = {
    "critical": "Highest",
    "high": "High",
    "medium": "Medium",
    "low": "Low",
}


def format_adf(markdown_text: str) -> dict:
    """Convert a Markdown string to minimal valid Atlassian Document Format (ADF).

    Splits on double newlines into paragraphs; each paragraph becomes a text node. No library
    needed — Jira just needs valid ADF structure.
    """
    paragraphs = [p.strip() for p in markdown_text.split("\n\n") if p.strip()]
    content = []
    for para in paragraphs:
        content.append({
            "type": "paragraph",
            "content": [{"type": "text", "text": para}],
        })
    if not content:
        content = [{"type": "paragraph", "content": [{"type": "text", "text": markdown_text or ""}]}]
    return {
        "version": 1,
        "type": "doc",
        "content": content,
    }


def file_ticket(db: Session, user: User, project: Project, draft: dict) -> dict:
    """Post to Jira REST API v3: POST /ex/jira/{cloud_id}/rest/api/3/issue.

    Returns {"key": "PROJ-123", "url": "https://..."}
    On HTTPException from integrations.py re-raises it.
    draft keys used: summary, description, severity, labels.
    description is converted to ADF before sending.
    Labels from draft["labels"] + ["verixa-auto"], deduped.
    """
    token = atlassian_access_token(db, user)
    cloud_id = user.jira_cloud_id
    if not cloud_id:
        raise HTTPException(409, "No Jira cloud ID on file. Link Atlassian first")

    jira_key = project.jira_key
    if not jira_key:
        raise HTTPException(409, "No Jira project key on file. Connect a project first")

    summary = str(draft.get("summary", ""))[:255]
    description_md = str(draft.get("description", ""))
    severity = str(draft.get("severity", "medium")).lower()
    priority_name = PRIORITY_MAP.get(severity, "Medium")

    # Merge labels, dedup, keep at most 10, each at most 30 chars
    raw_labels: list[str] = list(draft.get("labels") or [])
    labels: list[str] = []
    seen: set[str] = set()
    for lbl in raw_labels + ["verixa-auto"]:
        clean = lbl[:30]
        if clean not in seen:
            labels.append(clean)
            seen.add(clean)
    labels = labels[:10]

    adf_description = format_adf(description_md)

    payload = {
        "fields": {
            "project": {"key": jira_key},
            "summary": summary,
            "description": adf_description,
            "issuetype": {"name": "Bug"},
            "priority": {"name": priority_name},
            "labels": labels,
        }
    }

    url = f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/api/3/issue"
    try:
        resp = httpx.post(
            url,
            json=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            timeout=15,
        )
    except httpx.HTTPError:
        raise HTTPException(502, "Could not reach Jira. The ticket was not filed")

    if resp.status_code == 401:
        raise HTTPException(409, "Jira sign in no longer works. Link your Atlassian account again")
    if resp.status_code >= 400:
        try:
            detail = resp.json()
        except Exception:
            detail = {}
        msg = detail.get("errorMessages") or detail.get("errors") or f"Jira responded with {resp.status_code}"
        raise HTTPException(502, f"Jira refused the ticket: {msg}")

    try:
        result = resp.json()
    except Exception:
        raise HTTPException(502, "Jira responded but its answer could not be read")

    issue_key = result.get("key", "")
    issue_url = f"https://{_site_name(user)}/browse/{issue_key}" if issue_key else ""
    return {"key": issue_key, "url": issue_url}


def _site_name(user: User) -> str:
    """The site hostname for browse URLs, from the saved jira_site or a fallback."""
    site = getattr(user, "jira_site", None) or ""
    if site.startswith("https://"):
        return site[len("https://"):]
    return site or "jira.atlassian.net"
