"""T-105 Moves cards on the real Jira board through Atlassian's own MCP server (the Rovo MCP Server).

    GET  /api/jira/mcp/connect    the project's admin signs in at Atlassian (OAuth 2.1: this app registers itself, PKCE)
    GET  /api/jira/mcp/callback
    POST /api/jira/mcp/disconnect

Verixa still decides in code what may move and where to (backend/jira_board.py); MCP only carries the move out, with the
one tool transitionJiraIssue. Without this link, or when the MCP server cannot be reached, the move uses Jira's REST API.
"""
import base64
import hashlib
import json
import logging
import secrets
import time
import urllib.parse as up
from typing import Any

import httpx
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from .access import owner_of
from .api import can
from .auth import _check_origin, _state_ok
from .db import JiraMcpLink, SessionLocal, User, get_db
from .integrations import _ok
from .security import seal, unseal
from .settings import settings

log = logging.getLogger("verixa.jira")
router = APIRouter(prefix="/api/jira/mcp")

SERVER = "https://mcp.atlassian.com/v2/mcp"
ABOUT = "https://mcp.atlassian.com/.well-known/oauth-protected-resource/v2/mcp"
SCOPES = "read:me read:account offline_access read:jira:agent-interface write:jira:agent-interface"
PROTOCOL = "2025-06-18"
BOARD = "/verixa_prototype.html#jira"


def _http(method: str, url: str, **kwargs) -> httpx.Response:
    host = up.urlparse(url).hostname or ""
    if not url.startswith("https://") or not host.endswith(".atlassian.com"):  # addresses come from Atlassian's answers
        raise HTTPException(502, "Atlassian's MCP server named an address that is not Atlassian's")
    try:
        return httpx.request(method, url, timeout=30, **kwargs)
    except httpx.HTTPError:
        raise HTTPException(502, "Could not reach Atlassian's MCP server")


def _callback() -> str:
    return f"{settings.public_url}/api/jira/mcp/callback"


def _load(db: Session, user_id: int) -> dict | None:
    row = db.get(JiraMcpLink, user_id)
    return json.loads(unseal(row.data)) if row else None


def _save(db: Session, user_id: int, data: dict) -> None:
    row = db.get(JiraMcpLink, user_id) or JiraMcpLink(user_id=user_id)
    row.data = seal(json.dumps(data))
    db.add(row)
    db.commit()


def connected(db: Session, user_id: int) -> bool:
    return db.get(JiraMcpLink, user_id) is not None


# ---------- signing in ----------

@router.get("/connect")
def connect(request: Request, user: User = Depends(can("manage_jira")), db: Session = Depends(get_db)):
    if owner_of(db, user).id != user.id:
        raise HTTPException(403, "Only the project's admin can connect Jira MCP")
    issuer = _ok(_http("GET", ABOUT), "Reading Atlassian's MCP sign in")["authorization_servers"][0]
    about = _ok(_http("GET", f"{issuer}/.well-known/oauth-authorization-server"), "Reading Atlassian's MCP sign in")
    client = _ok(_http("POST", about["registration_endpoint"], json={
        "client_name": "Verixa", "redirect_uris": [_callback()], "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"], "token_endpoint_auth_method": "none"}), "Registering with Atlassian's MCP server")
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    request.session["oauth_state"] = state
    request.session["mcp"] = seal(json.dumps({"client_id": client["client_id"], "token_url": about["token_endpoint"], "verifier": verifier}))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return RedirectResponse(about["authorization_endpoint"] + "?" + up.urlencode({
        "response_type": "code", "client_id": client["client_id"], "redirect_uri": _callback(), "scope": SCOPES, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256", "resource": SERVER}, quote_via=up.quote))


@router.get("/callback")
def callback(request: Request, code: str | None = None, state: str | None = None,
             user: User = Depends(can("manage_jira")), db: Session = Depends(get_db)):
    started = request.session.pop("mcp", None)
    if not _state_ok(request, state) or not started or not code:
        return RedirectResponse("/verixa_prototype.html?mcp=failed#jira")
    start = json.loads(unseal(started))
    try:
        tokens = _ok(_http("POST", start["token_url"], data={
            "grant_type": "authorization_code", "client_id": start["client_id"], "code": code, "redirect_uri": _callback(),
            "code_verifier": start["verifier"], "resource": SERVER}), "Signing in to Jira MCP")
        _save(db, user.id, _with_tokens({"client_id": start["client_id"], "token_url": start["token_url"]}, tokens))
    except (HTTPException, KeyError) as exc:
        log.warning("Jira MCP sign in failed: %s", getattr(exc, "detail", type(exc).__name__))
        return RedirectResponse("/verixa_prototype.html?mcp=failed#jira")
    return RedirectResponse(BOARD)


@router.post("/disconnect", status_code=204)
def disconnect(request: Request, user: User = Depends(can("manage_jira")), db: Session = Depends(get_db)):
    _check_origin(request)
    if row := db.get(JiraMcpLink, user.id):
        db.delete(row)
        db.commit()


def _with_tokens(data: dict, tokens: dict) -> dict:
    return {**data, "access": tokens["access_token"], "refresh": tokens.get("refresh_token") or data.get("refresh"),
            "until": int(time.time()) + int(tokens.get("expires_in", 3600)) - 60}


def _token(user_id: int) -> str | None:
    """The admin's MCP token, renewed when it is about to expire. In its own session: a refresh token works only once, so
    the new one is saved straight away and never undone by the caller."""
    with SessionLocal() as db:
        row = db.get(JiraMcpLink, user_id, with_for_update=True)
        if not row:
            return None
        data = json.loads(unseal(row.data))
        if time.time() >= data["until"]:
            if not data.get("refresh"):
                raise HTTPException(409, "Jira MCP sign in expired. Connect it again on the Jira Board")
            data = _with_tokens(data, _ok(_http("POST", data["token_url"], data={
                "grant_type": "refresh_token", "client_id": data["client_id"], "refresh_token": data["refresh"]}), "Renewing the Jira MCP sign in"))
            _save(db, user_id, data)
        return data["access"]


# ---------- calling a tool ----------

def _answer(response: httpx.Response) -> Any:
    """The JSON-RPC answer, sent as JSON or as one event of a stream."""
    _raise = _ok if response.headers.get("content-type", "").startswith("application/json") or response.status_code >= 400 else None
    if _raise:
        body = _raise(response, "Jira MCP")
    else:
        events = [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]
        body = next((e for e in events if "result" in e or "error" in e), {})
    if "result" not in body:
        raise HTTPException(502, f"Jira MCP refused: {str((body.get('error') or {}).get('message') or 'no answer')[:200]}")
    return body["result"]


def call_tool(token: str, name: str, arguments: dict) -> dict:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}
    hello = _http("POST", SERVER, headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "Verixa", "version": "1.0"}}})
    headers["MCP-Protocol-Version"] = _answer(hello).get("protocolVersion", PROTOCOL)
    if session := hello.headers.get("mcp-session-id"):
        headers["Mcp-Session-Id"] = session
    _http("POST", SERVER, headers=headers, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    result = _answer(_http("POST", SERVER, headers=headers, json={
        "jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": arguments}}))
    if result.get("isError"):
        said = " ".join(c.get("text", "") for c in result.get("content") or [])
        raise HTTPException(502, f"Jira MCP refused: {said[:200] or 'no reason given'}")
    return result


def _try(user_id: int, name: str, arguments: dict) -> dict | None:
    """One tool call. None when MCP is not connected or the call did not work, so the caller uses the REST API."""
    try:
        token = _token(user_id)
        return call_tool(token, name, arguments) if token else None
    except (HTTPException, InvalidToken, KeyError, TypeError, ValueError, AttributeError) as exc:
        log.warning("%s on %s did not work through Jira MCP: %s", name, arguments.get("issueIdOrKey") or arguments.get("projectKey"),
                    getattr(exc, "detail", type(exc).__name__))
        return None


def move(user_id: int, cloud_id: str, key: str, transition_id: str) -> bool:
    return _try(user_id, "transitionJiraIssue", {"cloudId": cloud_id, "issueIdOrKey": key, "transition": {"id": transition_id}}) is not None


def comment(user_id: int, cloud_id: str, key: str, text: str) -> bool:
    return _try(user_id, "addOrEditJiraIssueComment", {"cloudId": cloud_id, "issueIdOrKey": key, "commentBody": text}) is not None


def create(user_id: int, cloud_id: str, project_key: str, summary: str, issue_type: str, description: str, labels: list[str]) -> str | None:
    """The new issue's key, or None."""
    result = _try(user_id, "createJiraIssue", {"cloudId": cloud_id, "projectKey": project_key, "summary": summary,
                                               "issueType": issue_type, "description": description, "labels": labels})
    if result is None:
        return None
    found = result.get("structuredContent")
    for c in result.get("content") or []:
        try:
            found = found or json.loads(c.get("text") or "")
        except ValueError:
            pass
    while isinstance(found, dict) and "key" not in found and isinstance(found.get("data", found.get("issue")), dict):
        found = found.get("data", found.get("issue"))
    key = found.get("key") if isinstance(found, dict) else None
    if not key:
        log.warning("Jira MCP created an issue in %s but its key was not in the answer", project_key)
    return key
