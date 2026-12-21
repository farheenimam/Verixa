"""Report Agent, part 2 (T-072): the Jira ticket draft for one real bug, built from its evidence bundle (T-064) and the
Report Agent's root cause (T-071, agents/report.py).

Rules the draft keeps (project rules, SECURITY.md):
  - every claim cites the evidence line it rests on, and every citation exists in the bundle (checked here, again,
    whatever wrote the claim);
  - secrets and personal data are hidden in every field (redact), even though the bundle is already clean;
  - nothing is filed from here: the draft waits for a person at gate 3 (T-074), and only then does T-073 file it.

Where the claims come from
    agent_approved     the root cause passed the Report Agent's checks and both judges (Report.status approved): its
                       summary, hypothesis and claims are used
    needs_human_review the root cause came back but a check could not confirm it: used, and the ticket says so
    evidence_only      no root cause (no model answered, or every answer was rejected): the claims are the facts the
                       evidence states, each citing its line (the error, expected against received, failed requests,
                       page errors, failed assertions). No hypothesis is invented.

Severity: a server error (5xx) or a page crash makes a bug high; otherwise it follows the pull request's risk label
(High -> high, Medium -> medium, Low -> low), and is never below medium for a bug on a High-risk change.
This module never touches the database (D-010).
"""
import re
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from .redact import redact
from .report import Bundle, Report, Status, references

MAX_CLAIMS = 6
EXPECTED = re.compile(r"Expected(?: string| pattern| value)?:\s*(.+?)\s+Received(?: string| value)?:\s*(.+?)(?:\s+at\s|\s+Call log|\s+Timeout:|$)",
                      re.I | re.S)
STATUS = re.compile(r"->\s*(\d{3})\b")
# Postman (chai) assertions: "expected 4.5 to deeply equal 9", "expected response to have status code 200 but got 500"
VALUE = r"('[^']*'|\"[^\"]*\"|\[[^\]]*\]|\{[^}]*\}|[^\s,;]+)"  # one quoted string, list, object or word
CHAI_EQUAL = re.compile(rf"expected {VALUE} to (?:deeply |strictly )?(?:equal|be|eql) {VALUE}", re.I)
CHAI_BUT = re.compile(rf"expected [^.]*?{VALUE} but got {VALUE}", re.I)


class Severity(str, Enum):
    high = "high"
    medium = "medium"
    low = "low"


class Basis(str, Enum):
    agent_approved = "agent_approved"
    needs_human_review = "needs_human_review"
    evidence_only = "evidence_only"


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=300)
    cites: list[str] = Field(min_length=1, max_length=6)


class Cited(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ref: str
    text: str


class Attachment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ref: str
    kind: str
    path: str
    attach: bool       # False for a raw trace: it holds request headers and bodies, so it is linked, never attached
    why: str


class TicketContext(BaseModel):
    """What the draft knows besides the bundle: where it ran and how risky the change was."""
    model_config = ConfigDict(extra="forbid")
    repo: str | None = None
    pr_number: int | None = None
    head_sha: str | None = None
    base_url: str | None = None
    risk_label: str | None = None


class TicketDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=120)
    summary: str = Field(min_length=1, max_length=300)
    severity: Severity
    basis: Basis
    test: str                                  # title (file:line)
    environment: dict[str, str]
    steps: list[str] = Field(min_length=1, max_length=8)
    expected: str | None = None
    actual: str | None = None
    hypothesis: str | None = None              # labelled a hypothesis, never stated as fact
    confidence: str | None = None
    claims: list[Claim] = Field(min_length=1, max_length=MAX_CLAIMS)
    evidence: list[Cited]                      # every line a claim cites, as the bundle has it
    attachments: list[Attachment]
    labels: list[str]
    review_notes: list[str]                    # what the person approving should know (unconfirmed root cause...)


def _clean(text: str | None, limit: int) -> str:
    out = " ".join(redact(str(text or ""))[0].split())
    return out if len(out) <= limit else out[: limit - 1] + "…"


def _evidence_claims(bundle: Bundle) -> list[Claim]:
    """The facts the evidence states, each citing its own line. No guesses."""
    claims: list[Claim] = []
    by_source: dict[str, list] = {}
    for line in bundle.lines:
        by_source.setdefault(line.ref.split(":")[0], []).append(line)
    for line in by_source.get("error", [])[:1]:
        first = line.text.split(" at ")[0]
        claims.append(Claim(text=_clean(f"The test failed: {first}", 300), cites=[line.ref]))
        want, got = expected_actual(line.text)
        if want and got:
            claims.append(Claim(text=_clean(f"Expected {want}, but the application gave {got}", 300), cites=[line.ref]))
    for line in by_source.get("page_error", [])[:2]:
        claims.append(Claim(text=_clean(f"The page threw an uncaught error: {line.text}", 300), cites=[line.ref]))
    for line in by_source.get("assertion", [])[:2]:
        claims.append(Claim(text=_clean(f"A check on the response failed: {line.text}", 300), cites=[line.ref]))
    failing = [ln for ln in by_source.get("network", []) if (m := STATUS.search(ln.text)) and int(m.group(1)) >= 400
               or "failed" in ln.text.lower() or "request error" in ln.text.lower()]
    for line in failing[:3]:
        claims.append(Claim(text=_clean(f"A request failed: {line.text}", 300), cites=[line.ref]))
    if not claims and bundle.lines:  # nothing recognisable: the first line is still a cited fact
        claims.append(Claim(text=_clean(f"Evidence of the failure: {bundle.lines[0].text}", 300), cites=[bundle.lines[0].ref]))
    return claims[:MAX_CLAIMS]


def expected_actual(error: str) -> tuple[str | None, str | None]:
    """Expected and actual values from a Playwright or Postman assertion message, when it states them."""
    for pattern, swap in ((EXPECTED, False), (CHAI_BUT, False), (CHAI_EQUAL, True)):
        m = pattern.search(error)
        if m:
            first, second = m.group(1).strip(" .,;"), m.group(2).strip(" .,;")
            return (second, first) if swap else (first, second)  # chai: "expected <actual> to equal <expected>"
    return None, None


def _severity(bundle: Bundle, risk_label: str | None) -> Severity:
    server_error = any((m := STATUS.search(ln.text)) and int(m.group(1)) >= 500 for ln in bundle.lines
                       if ln.ref.startswith("network"))
    if server_error or any(ln.ref.startswith("page_error") for ln in bundle.lines) or risk_label == "High":
        return Severity.high
    return Severity.medium if risk_label in ("Medium", None) else Severity.low


def _steps(bundle: Bundle, base_url: str | None) -> list[str]:
    where = f" against {base_url}" if base_url else " against staging"
    if bundle.file.endswith(".json") or ".postman" in bundle.file or bundle.line == 0:
        return [_clean(f"Send the request \"{bundle.title}\"{where} (Postman collection {bundle.file})", 300),
                "Compare the response with the checks the evidence below cites"]
    return [_clean(f"Run the Playwright test \"{bundle.title}\" ({bundle.file}:{bundle.line}){where}", 300),
            "Follow its steps in the browser, or open its trace from Verixa's Test Runs page",
            "Compare what the page shows with the expected result below"]


def draft(bundle_in: dict, report: Report | None, ctx: TicketContext) -> TicketDraft:
    """The ticket draft for one real bug. Raises ValueError if a claim cites a line the bundle does not have."""
    bundle = Bundle.model_validate(bundle_in)
    refs = references(bundle)
    rc = report.root_cause if report else None
    notes: list[str] = []
    if rc is not None and report is not None and report.status == Status.approved:
        basis = Basis.agent_approved
    elif rc is not None and report is not None:
        basis = Basis.needs_human_review
        notes.append("The root cause could not be confirmed by the Report Agent's checks: "
                     + _clean("; ".join(report.errors) or "unconfirmed", 250))
    else:
        basis = Basis.evidence_only
        notes.append("No root cause hypothesis: " + _clean("; ".join(report.errors) if report and report.errors
                                                            else "the Report Agent was not asked", 250)
                     + ". The claims are the facts the evidence states.")

    claims = ([Claim(text=_clean(c.text, 300), cites=list(c.cites)) for c in rc.claims] if rc else _evidence_claims(bundle))
    if not claims:
        raise ValueError("a ticket needs at least one cited claim, and this bundle has no evidence lines")
    unknown = sorted({c for claim in claims for c in claim.cites if c not in refs})
    if unknown:
        raise ValueError(f"claims cite lines the evidence does not have: {', '.join(unknown)}")
    cited = sorted({c for claim in claims for c in claim.cites}, key=lambda r: (r.split(":")[0], int(r.split(":")[1])))

    error = next((ln.text for ln in bundle.lines if ln.ref.startswith("error")), "")
    want, got = expected_actual(error)
    expected, actual = (_clean(want, 300), _clean(got, 300)) if want and got else (None, None)
    first_fact = claims[0].text.removeprefix("The test failed: ")
    summary = _clean(rc.summary if rc else f"{bundle.title}: {first_fact}", 300)
    title = _clean(rc.summary if rc else f"{bundle.title} fails: {actual and f'shows {actual}' or first_fact}", 120)
    env = {k: _clean(v, 200) for k, v in {
        "repository": ctx.repo, "pull request": f"#{ctx.pr_number}" if ctx.pr_number else None,
        "commit": (ctx.head_sha or "")[:12] or None, "staging": ctx.base_url}.items() if v}
    attachments = [Attachment(ref=a.ref, kind=a.kind, path=a.path, attach=a.kind == "screenshot",
                              why="screenshot of the failure" if a.kind == "screenshot"
                              else "raw trace (holds request headers and bodies): linked from Verixa, not attached")
                   for a in bundle.artifacts]
    return TicketDraft(
        title=title, summary=summary, severity=_severity(bundle, ctx.risk_label), basis=basis,
        test=_clean(f"{bundle.title} ({bundle.file}:{bundle.line})", 300), environment=env,
        steps=_steps(bundle, ctx.base_url), expected=expected, actual=actual,
        hypothesis=_clean(rc.hypothesis, 800) if rc else None, confidence=rc.confidence.value if rc else None,
        claims=claims, evidence=[Cited(ref=r, text=_clean(refs[r], 400)) for r in cited], attachments=attachments,
        labels=["verixa", "bug"] + ([f"pr-{ctx.pr_number}"] if ctx.pr_number else []), review_notes=notes)


def description(t: TicketDraft) -> str:
    """The ticket as Jira text (agents never import backend; T-073's adf() turns it into an Atlassian Document)."""
    parts = [t.summary, "", f"Severity: {t.severity.value}    Test: {t.test}"]
    if t.environment:
        parts.append("Environment: " + ", ".join(f"{k} {v}" for k, v in t.environment.items()))
    parts += ["", "Steps to reproduce:"] + [f"{i}. {s}" for i, s in enumerate(t.steps, 1)]
    if t.expected or t.actual:
        parts += ["", f"Expected: {t.expected or 'see the evidence'}", f"Actual: {t.actual or 'see the evidence'}"]
    parts += ["", "What the evidence shows (each fact cites its log line):"]
    parts += [f"- {c.text} [{', '.join(c.cites)}]" for c in t.claims]
    if t.hypothesis:
        parts += ["", f"Root cause hypothesis ({t.confidence} confidence, not confirmed by a person): {t.hypothesis}"]
    parts += ["", "Cited evidence (secrets removed):", "```"] + [f"[{e.ref}] {e.text}" for e in t.evidence] + ["```"]
    shots = [a.path for a in t.attachments if a.attach]
    if shots:
        parts += ["", "Screenshots: " + ", ".join(shots)]
    parts += ["", "Drafted by Verixa and approved by a person before filing."]
    return redact("\n".join(parts))[0]
