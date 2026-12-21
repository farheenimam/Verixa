"""Evidence bundler (T-064): the Report Agent's input, one bundle per real bug of a saved run.

Only results classified real_bug are bundled. Passing tests, deployment_pending ones, timeouts and failures nobody could
classify never reach the Report Agent (project rules, D-020). Each bundle is read from the database (backend/run_store.py)
and the evidence files on disk, trimmed to what explains the failure, and has secrets removed: it is what a model and a
ticket will see, so the raw files never leave the run folder.

Every line carries a reference ("error:1", "console:2", "network:5") so a ticket claim can cite the line it rests on;
screenshots and the trace are listed as artifacts (paths only, with a reference too)."""
import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from agents.redact import redact

from .run_store import evidence_path, load_run
from .agent_db import EvidenceRow, TestResultRow, TestRun
from .db import SessionLocal

from sqlalchemy import select

MAX_LINES = 40       # per bundle
LINE_CHARS = 300
ERROR_CHARS = 1500
LAST_REQUESTS = 5    # requests just before the failure, kept even when they succeeded


class LogLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ref: str        # what a ticket cites, unique in the bundle
    source: Literal["error", "page_error", "console", "network", "assertion", "response"]
    text: str


class Artifact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ref: str
    kind: Literal["screenshot", "trace"]
    path: str       # relative to the run folder
    redacted: bool  # False: the raw capture (a trace holds request headers and bodies), not safe to attach as it is


class FailureBundle(BaseModel):
    """One real bug, as the Report Agent receives it."""
    model_config = ConfigDict(extra="forbid")
    run_id: str
    kind: Literal["playwright", "newman"]
    repo: str | None
    pr_number: int | None
    test_id: str
    title: str
    file: str
    line: int
    note: str | None          # why it was classified real_bug (T-044 rule or model)
    attempts: int
    lines: list[LogLine]
    artifacts: list[Artifact]
    secrets_hidden: int       # how many values were removed from this bundle
    trimmed: bool             # True when lines were left out to stay within MAX_LINES


def _clip(text: str, limit: int = LINE_CHARS) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _read_json(row: TestRun, path: str) -> Any:
    try:
        return json.loads(evidence_path(row, path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _playwright_lines(row: TestRun, files: dict[str, list[str]]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    log = next((x for x in (_read_json(row, p) for p in files.get("console", [])) if isinstance(x, dict)), {})
    out += [("page_error", e) for e in log.get("page_errors", [])]
    out += [("console", c) for c in log.get("console_all", log.get("console", []))
            if str(c).startswith(("error", "warning"))]
    listed = next((x for x in (_read_json(row, p) for p in files.get("network", [])) if isinstance(x, list)), [])
    network = [e for e in listed if isinstance(e, dict)]
    last = len(network) - LAST_REQUESTS
    for i, e in enumerate(network):  # failed requests, and the last few before the failure even when they succeeded
        if not ((e.get("status") or 0) >= 400 or e.get("error") or i >= last):
            continue
        status = e.get("status") if e.get("status") is not None else f"failed: {e.get('error')}"
        out.append(("network", f"{e.get('method')} {e.get('url')} -> {status} ({e.get('type')}, {e.get('ms')} ms)"))
    return out


def _newman_lines(row: TestRun, files: dict[str, list[str]]) -> list[tuple[str, str]]:
    data = next((x for x in (_read_json(row, p) for p in files.get("network", [])) if isinstance(x, dict)), {})
    req, res = data.get("request") or {}, data.get("response") or {}
    out = [("network", f"{req.get('method')} {req.get('url')} -> {res.get('code')} {res.get('status') or ''} "
                       f"({res.get('time_ms')} ms)")]
    out += [("assertion", f"{a.get('name')}: {a.get('error')}") for a in data.get("assertions") or [] if not a.get("passed")]
    if data.get("request_error"):
        out.append(("network", f"request error: {data['request_error']}"))
    if res.get("body"):
        out.append(("response", f"body: {res['body']}"))
    return out


def bundle_run(run_id: str) -> list[FailureBundle]:
    """One bundle per real_bug result of the saved run, in result order. [] for an unknown run or no real bug."""
    with SessionLocal() as db:
        saved = load_run(run_id, session=db)
        row = db.scalar(select(TestRun).where(TestRun.run_id == run_id))
    if saved is None or row is None:
        return []
    bundles = []
    for r in saved["results"]:
        if r["classification"] != "real_bug":
            continue
        files: dict[str, list[str]] = {}
        redacted: dict[str, bool] = {}
        for e in r["evidence"]:
            files.setdefault(e["kind"], []).append(e["path"])
            redacted[e["path"]] = e["redacted"]
        raw = [("error", r["error"])] if r.get("error") else []
        raw += _newman_lines(row, files) if saved["kind"] == "newman" else _playwright_lines(row, files)
        trimmed = len(raw) > MAX_LINES
        if trimmed:  # what explains a failure best goes first: the error, page errors, assertions; then the latest rest
            first = [x for x in raw if x[0] in ("error", "page_error", "assertion")][:MAX_LINES // 2]
            rest = [x for x in raw if x not in first]
            raw = first + rest[-(MAX_LINES - len(first)):]
        hidden, lines = 0, []
        counts: dict[str, int] = {}
        for source, text in raw:
            # secrets first, then the cut: a cut inside a key would leave a part no pattern recognises
            clean, n = redact(str(text))
            clean = _clip(clean, ERROR_CHARS if source == "error" else LINE_CHARS)
            hidden += n
            counts[source] = counts.get(source, 0) + 1
            lines.append(LogLine(ref=f"{source}:{counts[source]}", source=source, text=clean))
        artifacts = [Artifact(ref=f"{kind}:{i}", kind=kind, path=p, redacted=redacted.get(p, False))  # type: ignore[arg-type]
                     for kind in ("screenshot", "trace") for i, p in enumerate(files.get(kind, []), 1)
                     if evidence_path(row, p).is_file()]
        note, n = redact(r["note"] or "")
        named = [redact(r[k]) for k in ("test_id", "title", "file")]  # a Newman request name is the user's text
        bundles.append(FailureBundle(
            run_id=run_id, kind=saved["kind"], repo=saved["repo"], pr_number=saved["pr_number"], test_id=named[0][0],
            title=named[1][0], file=named[2][0], line=r["line"], note=note or None, attempts=r["attempts"],
            lines=lines, artifacts=artifacts, secrets_hidden=hidden + n + sum(x[1] for x in named), trimmed=trimmed))
    return bundles


def write_bundles(run_id: str) -> Path | None:
    """Saves the bundles as report-input.json in the run folder (the copy with secrets removed) and returns its path."""
    with SessionLocal() as db:
        row = db.scalar(select(TestRun).where(TestRun.run_id == run_id))
    if row is None:
        return None
    bundles = bundle_run(run_id)
    # read from disk by convention (T-071), not listed in the evidence table: it is derived, not captured
    path = evidence_path(row, "report-input.json")
    path.write_text(json.dumps([b.model_dump() for b in bundles], indent=1), encoding="utf-8")
    # T-070: each real bug's console and network log gets a whole copy with secrets and personal data removed beside the
    # raw file (redacted_copy), and only then redacted=True. Screenshots and traces cannot be cleaned and stay False.
    with SessionLocal() as db:
        bugs = select(TestResultRow.id).where(TestResultRow.run_id == row.id, TestResultRow.classification == "real_bug")
        for e in db.scalars(select(EvidenceRow).where(EvidenceRow.result_id.in_(bugs), EvidenceRow.kind.in_(("console", "network")))):
            raw = evidence_path(row, e.path)
            if raw.is_file():
                redacted_copy(raw).write_text(redact(raw.read_text(encoding="utf-8", errors="replace"))[0], encoding="utf-8")
                e.redacted = True
        db.commit()
    return path


def redacted_copy(raw: Path) -> Path:
    """Where the cleaned copy of an evidence file is kept (the one a ticket may attach); the raw file stays as captured."""
    return raw.with_name(raw.name + ".redacted")
