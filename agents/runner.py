"""Drives the Analysis Manager through the ADK runner.

Reused from multi-agents/runner.py. Two changes for the consolidated app:
  * imports come from this package instead of the top-level `manager_agent` module
  * `run_manager` takes the account's GitHub token and seeds it into the agent state, so the
    Analysis Agent reads the pull request as the account that connected the repository
"""
import asyncio
import os
import time

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from sqlalchemy import event, exc

from .analysis import ANALYSES
from .manager import root_agent
from .trace import agent_run, trace

APP = "verixa"
USER = os.getenv("ADK_SESSION_USER", "system")  # checks run their server under their own user, so cleanup touches only theirs


def run_timeout() -> float:
    """Seconds a whole run may take, across every attempt and model, before it is given up as failed."""
    return float(os.getenv("AGENT_RUN_TIMEOUT", "300"))


_service = InMemorySessionService()
_runner = Runner(agent=root_agent, app_name=APP, session_service=_service)


def session_service(url: str):
    """ADK's own session store on the app's PostgreSQL database (tables sessions, events, app_states,
    user_states, adk_internal_metadata, created and managed by ADK).

    Uses asyncpg, ADK's default: psycopg's async mode cannot run on Windows' default event loop. asyncpg reads
    SSL from connect_args instead of `sslmode`, and Neon's pooler cannot keep prepared statements, so both
    caches are off.
    T-083: a small pool. A new SSL connection to Neon took about 2.5 s and ADK opens one for every session read and
    event write, which made a run wait about 30 s before its first step; a reused one takes about 0.8 s. asyncpg
    connections belong to the event loop that opened them: the app runs every analysis on its one loop, and a script
    that calls asyncio.run more than once disposes the engine before its loop ends (scripts/verify/T-016.py).
    Connections are replaced after 4 minutes, before Neon suspends an idle database (5 minutes) and drops them."""
    from google.adk.sessions import DatabaseSessionService
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import create_async_engine
    u = make_url(url)
    ssl = u.query.get("sslmode")  # asyncpg takes libpq's mode names, so verify-full keeps its certificate check
    # The other libpq query options (channel_binding, sslrootcert, options...) are not asyncpg arguments and are dropped
    u = u.set(drivername="postgresql+asyncpg", query={"prepared_statement_cache_size": "0"})
    args = {"statement_cache_size": 0, **({"ssl": ssl} if ssl else {})}
    engine = create_async_engine(u, pool_size=2, max_overflow=3, pool_recycle=240, connect_args=args)
    event.listen(engine.sync_engine, "checkin", mark_idle)
    event.listen(engine.sync_engine, "checkout", refuse_if_idle)
    return DatabaseSessionService(db_engine=engine)


IDLE_MAX = 60.0  # seconds a pooled connection may sit unused before it is replaced instead of trusted


def mark_idle(dbapi_connection, record) -> None:
    record.info["idle_since"] = time.monotonic()


def refuse_if_idle(dbapi_connection, record, proxy) -> None:
    """T-083: a connection that sat unused for a while may be gone (Neon suspended, the laptop slept, the pooler
    dropped it). Raising DisconnectionError makes the pool open a fresh one instead, so the next run does not fail.
    Connections used back to back within a run are kept, which is what saves the time, with no ping round trip."""
    since = record.info.get("idle_since")
    if since is not None and time.monotonic() - since > IDLE_MAX:
        raise exc.DisconnectionError("pooled connection was idle too long")


def use_database(url: str) -> None:
    """Keeps every run's session state and event history in PostgreSQL (T-016), so a restart does not lose it.
    Any other database (the SQLite one the tests use) keeps the in-memory store. Called once by the backend."""
    global _service, _runner
    if not url.startswith("postgresql"):
        return
    _service = session_service(url)
    _runner = Runner(agent=root_agent, app_name=APP, session_service=_service)


RUN_STATES = ("awaiting_run", "running", "results_ready", "failed")  # gate 1's part of ARCHITECTURE.md's run states


async def set_run_state(key: str, state: str, **extra) -> dict:
    """T-046: the pull request's run state in ADK's session store, one session per (project, pull request).
    The analysis ends paused at awaiting_run (gate 1); Run Now resumes the same session to running, then
    results_ready or failed. Kept in PostgreSQL like every ADK session (T-016), so a restart shows a run that
    was cut off as still "running" with no process behind it, which the backend reports as interrupted."""
    from google.adk.events import Event, EventActions
    if state not in RUN_STATES:
        raise ValueError(f"unknown run state {state}")
    session = (await _service.get_session(app_name=APP, user_id=USER, session_id=key)
               or await _service.create_session(app_name=APP, user_id=USER, session_id=key))
    delta = {"run_state": state, **extra}
    await _service.append_event(session, Event(author="manager", actions=EventActions(state_delta=delta)))
    return dict(session.state)


async def run_state(key: str) -> dict:
    """The saved run state of a (project, pull request) session, or {} when it never had one."""
    session = await _service.get_session(app_name=APP, user_id=USER, session_id=key)
    return dict(session.state) if session else {}


async def run_manager(pr_id: str, token: str | None = None) -> dict:
    """Runs the manager -> Analysis Agent loop for one pull request and returns its result dict."""
    ANALYSES.setdefault(pr_id, {})["token"] = token
    started = time.perf_counter()
    with agent_run(pr_id) as run_id:
        trace("run.start")
        try:
            session = await _service.create_session(app_name=APP, user_id=USER)
            msg = types.Content(role="user", parts=[types.Part(text=f"Analyze {pr_id}")])
            async with asyncio.timeout(run_timeout()):
                async for _ in _runner.run_async(user_id=USER, session_id=session.id, new_message=msg):
                    pass
        except TimeoutError as exc:
            message = f"The analysis did not finish within {run_timeout():g} seconds"
            trace("run.timed_out", error=message, ms=round((time.perf_counter() - started) * 1000))
            raise TimeoutError(message) from exc
        except Exception as exc:
            trace("run.crashed", error=f"{type(exc).__name__}: {str(exc)[:300]}", ms=round((time.perf_counter() - started) * 1000))
            raise
        result = (ANALYSES.get(pr_id) or {}).get("result") or {
            "pr_id": pr_id, "status": "needs_human_review", "attempts": 0,
            "errors": ["no result produced"], "analysis": None}
        trace("run.end", status=result["status"], attempts=result["attempts"], ms=round((time.perf_counter() - started) * 1000))
    return {**result, "run_id": run_id}
