import functools
import json
import logging
import os
import re
import urllib.parse as up
from contextlib import asynccontextmanager
from pathlib import Path

from cryptography.fernet import InvalidToken
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.sessions import SessionMiddleware

from agents.trace import add_listener

from . import (analysis_api, analysis_service, api, auth, drafts_api, email_verify, jira_board, jira_mcp, live, members, model_calls, password_reset,
               profile, runs_api, team, tickets_api, twofactor, workflow_api)
from .agent_db import init_agent_db
from .analysis_service import HANDLED_ACTIONS, analyse_pull_request, apply_check_suite
from .db import Project, SessionLocal, get_db, init_db, now
from .playwright_runner import NODE_MODULES
from .security import valid_signature
from .settings import settings

# The React frontend, built with `npm run build` in the frontend folder
FRONTEND = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if not FRONTEND.is_dir():
    raise RuntimeError(f"{FRONTEND} is missing. Build the frontend first: cd frontend, npm install, npm run build")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()        # the five tables this app owns
    init_agent_db()  # risk_assessments, owned by the Analysis Agent
    add_listener(live.hub.publish)  # agent steps are pushed to the dashboard over a WebSocket
    add_listener(model_calls.record)  # T-026: one model_calls row per model attempt
    add_listener(model_calls.record_step)  # T-094: every run step kept in agent_steps
    if settings.database_url.startswith(("postgresql", "postgres:")):  # T-083: the real app; tests and e2e (SQLite) load on use
        analysis_service.warm_up()
    yield


HTTPS = settings.public_url.startswith("https")
# The API description is a map for attackers, so it is only there on a developer's own machine.
app = FastAPI(title="Verixa", lifespan=lifespan, docs_url=None if HTTPS else "/docs", redoc_url=None,
              openapi_url=None if HTTPS else "/openapi.json")
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    same_site="lax",
    https_only=HTTPS,
    max_age=60 * 60 * 24 * 14,
)
# Text answers (pages, scripts, styles, JSON) travel compressed; media and archives are compressed already, and a range
# request for the intro video must get the bytes it asked for.
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6,
                   exclude_content_types=("text/event-stream", "video/", "image/png", "image/jpeg", "image/webp",
                                          "application/zip", "application/octet-stream"))
MAX_BODY_BYTES = 32 * 1024 * 1024  # 50 specs at 500 KB plus a 5 MB collection, with room to spare

# The browser features no page of Verixa uses are switched off for every page and anything framed in one.
PERMISSIONS = ("camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), bluetooth=(), "
               "magnetometer=(), gyroscope=(), accelerometer=(), browsing-topics=()")
# Vite's content hash in a built file's name, and font files (a new version of a font gets a new name)
HASHED = re.compile(r"(?:-[A-Za-z0-9_-]{8}\.(?:js|css)|\.woff2)$")
# Even if a script ever got into a page, the browser refuses to run it: only script files from this site are allowed.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "font-src 'self'; img-src 'self' data:; media-src 'self'; "
       # The live status WebSocket. Older browsers do not count ws:// and wss:// as 'self', so the address is named.
       f"connect-src 'self' {'wss' if settings.public_url.startswith('https') else 'ws'}://{up.urlsplit(settings.public_url).netloc}; "
       "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
SWAGGER_PAGE = "/docs"  # loads its scripts from a CDN, and never exists on a public address
# T-063: Playwright's Trace Viewer from the installed playwright-core (the version that recorded the traces)
TRACE_VIEWER = NODE_MODULES / "playwright-core" / "lib" / "vite" / "traceViewer"
TRACE_VIEWER_PATH = "/trace-viewer"
TRACE_CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
             "font-src 'self' data:; connect-src 'self'; frame-src 'self'; worker-src 'self'; object-src 'none'; "
             "base-uri 'self'; form-action 'none'; frame-ancestors 'self'")


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError):
    """FastAPI's default answer repeats what was sent, which echoes passwords and crashes on text that cannot be encoded."""
    errors = [{"type": e["type"], "loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]
    return JSONResponse({"detail": errors}, status_code=422)


@app.exception_handler(InvalidToken)
async def unreadable_secret(request: Request, exc: InvalidToken):
    """A stored token or two-step secret encrypted under a key this server does not have."""
    return JSONResponse({"detail": "Your saved sign in details could not be read. Link your account again"}, status_code=409)


@app.middleware("http")
async def limit_body_size(request: Request, call_next):
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_BODY_BYTES:
        return JSONResponse({"detail": "Request is too large"}, status_code=413)
    # A chunked body declares no size and could be endless. Browsers and GitHub always send a length.
    if not length and "transfer-encoding" in request.headers:
        return JSONResponse({"detail": "Send the request with a Content-Length"}, status_code=411)
    return await call_next(request)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(TRACE_VIEWER_PATH + "/"):
        # Playwright's viewer frames its own page snapshots; its service worker serves them without scripts
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Content-Security-Policy", TRACE_CSP)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")  # nobody can frame the log in page to steal clicks
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Permissions-Policy", PERMISSIONS)
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    if request.url.path not in PUBLIC_PATHS:  # the public pages hold nothing to protect, and PageSpeed's trace breaks on it
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if request.url.path != SWAGGER_PAGE:
        response.headers.setdefault("Content-Security-Policy", CSP)
    if HTTPS:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if request.url.path.startswith(("/api/", "/auth/")):
        response.headers.setdefault("Cache-Control", "no-store")  # answers about the account stay out of every cache
    elif request.url.path.startswith("/assets/") and response.status_code in (200, 206):
        # Vite names every built file after its content, so it can be kept for a year; the rest (logo, video, loader)
        # keep the same name when they change, so browsers check again after a day.
        response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable"
                                    if HASHED.search(request.url.path) else "public, max-age=86400")
    return response


app.include_router(auth.router)
app.include_router(twofactor.router)
app.include_router(profile.router)
app.include_router(password_reset.router)
app.include_router(email_verify.router)
app.include_router(live.router)

# Pages that depend on who is signed in are never cached, so Back after logging out cannot show them again.
NO_STORE = {"Cache-Control": "no-store"}


@app.get("/login")
@app.get("/signup")
@app.get("/forgot-password")
def auth_page(request: Request, db: Session = Depends(get_db)):
    return auth.page_redirect_if_signed_in(request, db) or FileResponse(FRONTEND / "auth.html", headers=NO_STORE)


@app.get("/reset-password")
@app.get("/verify-email")
def reset_page():
    """Open even when signed in: a link from an email must work whichever account this browser is using."""
    return FileResponse(FRONTEND / "auth.html", headers=NO_STORE)


# Public pages search engines may list; the dashboard, sign in and the API are left out (robots.txt, sitemap.xml).
PUBLIC_PAGES = [("/", "1.0", "weekly"), ("/privacy", "0.3", "yearly"), ("/terms", "0.3", "yearly")]
PUBLIC_PATHS = {"/", "/index.html", "/privacy", "/privacy.html", "/terms", "/terms.html"}


@app.get("/robots.txt", include_in_schema=False)
def robots():
    base = settings.public_url.rstrip("/")
    return PlainTextResponse("User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /auth/\nDisallow: /webhooks/\n"
                             f"Disallow: {auth.APP}\nDisallow: {TRACE_VIEWER_PATH}/\nDisallow: /login\nDisallow: /signup\n"
                             "Disallow: /forgot-password\nDisallow: /reset-password\nDisallow: /verify-email\n\n"
                             f"Sitemap: {base}/sitemap.xml\n", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap():
    base = settings.public_url.rstrip("/")
    urls = "".join(f"<url><loc>{base}{path}</loc><changefreq>{freq}</changefreq><priority>{prio}</priority></url>"
                   for path, prio, freq in PUBLIC_PAGES)
    return Response('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                    f"{urls}</urlset>\n", media_type="application/xml", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/llms.txt", include_in_schema=False)
def llms():
    """A plain summary of Verixa for AI assistants (llmstxt.org)."""
    file = FRONTEND / "llms.txt"
    if not file.exists():
        raise HTTPException(404, "Not Found")
    return PlainTextResponse(file.read_text(encoding="utf-8").replace("__PUBLIC_URL__", settings.public_url.rstrip("/")),
                             headers={"Cache-Control": "public, max-age=86400"})


PUBLIC_PAGE_HEADERS = {"Cache-Control": "no-cache"}  # always checked again, so a new build is seen at once
# Small stylesheets every public page needs before its first paint: put in the page itself, one round trip fewer each
INLINE_CSS = {"/assets/loader.css": "/assets/", "/assets/fonts/fonts.css": "/assets/fonts/"}


@functools.lru_cache(maxsize=8)
def _public_html(name: str, mtime: float) -> str:
    html = (FRONTEND / name).read_text(encoding="utf-8").replace("__PUBLIC_URL__", settings.public_url.rstrip("/"))
    for href, base in INLINE_CSS.items():
        tag = f'<link rel="stylesheet" href="{href}">'
        css_file = FRONTEND / href.lstrip("/")
        if tag in html and css_file.exists():
            css = re.sub(r"url\((?!['\"]?(?:/|data:|https?:))['\"]?([^)'\"]+)['\"]?\)", rf"url({base}\1)",
                         css_file.read_text(encoding="utf-8"))
            html = html.replace(tag, f"<style>{css.replace('</', '<\\/')}</style>")
    return html


def public_page(name: str) -> Response:
    """A public page with this server's own address in its canonical link, social cards and structured data."""
    try:
        mtime = (FRONTEND / name).stat().st_mtime
    except FileNotFoundError:
        raise HTTPException(404, "Not Found") from None
    return Response(_public_html(name, mtime), media_type="text/html", headers=PUBLIC_PAGE_HEADERS)


@app.get("/", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def landing_page():
    return public_page("index.html")


@app.get("/privacy")
@app.get("/privacy.html", include_in_schema=False)
def privacy_page():
    return public_page("privacy.html")


@app.get("/terms")
@app.get("/terms.html", include_in_schema=False)
def terms_page():
    return public_page("terms.html")


@app.get(auth.APP)
def dashboard(request: Request, db: Session = Depends(get_db)):
    """The dashboard needs an account. Anyone else goes to log in, and comes back here afterwards."""
    if not auth.signed_in_user(request, db):
        return RedirectResponse(f"{auth.LOGIN}?next={auth.APP}")
    return FileResponse(FRONTEND / "verixa_prototype.html", headers=NO_STORE)


@app.get("/auth.html")
def auth_file():
    return RedirectResponse(auth.LOGIN)
app.include_router(api.router)
app.include_router(analysis_api.router)
app.include_router(runs_api.router)
app.include_router(drafts_api.router)
app.include_router(tickets_api.router)
app.include_router(team.router)
app.include_router(members.router)
app.include_router(jira_mcp.router)
app.include_router(jira_board.router)
app.include_router(workflow_api.router)


@app.get("/health", response_model=None)  # the union return type is for mypy; FastAPI must not build a model from it
def health() -> dict | JSONResponse:
    """For uptime checks and the deploy step (T-013): 200 when the app and its database answer, 503 when the
    database does not. Public, so it says nothing beyond up or down; the reason goes to the server log only."""
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception as exc:
        logging.getLogger(__name__).warning("health check: database unreachable (%s)", type(exc).__name__)
        return JSONResponse({"status": "degraded", "database": "unreachable"}, status_code=503)
    return {"status": "ok", "database": "ok"}


def mark_verified(repo: str) -> None:
    with SessionLocal() as db:
        for project in db.scalars(select(Project).where(Project.repo == repo)):
            if not project.webhook_verified_at:
                project.webhook_verified_at = now()
        db.commit()


@app.post("/webhooks/github", status_code=202)
async def github_webhook(request: Request, background: BackgroundTasks):
    body = await request.body()
    if not valid_signature(body, request.headers.get("x-hub-signature-256")):
        raise HTTPException(401, "Bad signature")
    try:
        payload = json.loads(body or b"{}")
    except ValueError:
        raise HTTPException(400, "Body is not JSON")
    if not isinstance(payload, dict):
        raise HTTPException(400, "Body is not a JSON object")
    repository = payload.get("repository")
    repo = repository.get("full_name") if isinstance(repository, dict) else None
    if repo and isinstance(repo, str):
        await run_in_threadpool(mark_verified, repo)

    # Deliverable 2: a pull_request event with action opened, synchronize or reopened is handed to
    # the Analysis Agent. GitHub gives up after 10 seconds, so the analysis runs in a background
    # task and this answers 202 straight away. Repeat deliveries are filtered in the service, by
    # (project, pull request, head commit).
    event = request.headers.get("x-github-event")
    if event == "pull_request" and str(payload.get("action")) in HANDLED_ACTIONS:
        background.add_task(analyse_pull_request, payload, request.headers.get("x-github-delivery"))
    elif event == "check_suite" and payload.get("action") == "completed":
        # CI finished on a commit: a failing build or test run raises that commit's saved label to High
        background.add_task(apply_check_suite, payload)
    elif event == "member" and isinstance(repo, str):
        background.add_task(team.collaborators_changed, repo)
    return {"received": event}


class PublicFiles(StaticFiles):
    """Serves the frontend folder, except the pages that have their own routes above. Windows file names ignore
    case and trailing dots, so /VERIXA_PROTOTYPE.html would otherwise reach the dashboard without the sign in check."""
    PRIVATE = [FRONTEND / "verixa_prototype.html", FRONTEND / "auth.html"]

    def lookup_path(self, path: str):
        full, stat = super().lookup_path(path)
        if stat and any(p.exists() and os.path.samefile(full, p) for p in self.PRIVATE):
            return "", None
        return full, stat


# check_dir=False: CI has no tests/e2e node_modules; the viewer then answers 404 and Download trace still works
app.mount(TRACE_VIEWER_PATH, StaticFiles(directory=TRACE_VIEWER, check_dir=False), name="trace-viewer")
# Registered last so the routes above win. Serves the landing page and assets.
app.mount("/", PublicFiles(directory=FRONTEND, html=True), name="frontend")