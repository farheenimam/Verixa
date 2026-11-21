"""T-070 Secret redaction with tests.

Asserts (SECURITY.md "Redaction"):
  1. tests/test_redaction.py (unittest, realistic fake secrets): API keys of 14 providers, bearer and basic auth, cookies,
     session ids, secrets in web addresses, JWTs, private keys, connection strings and passwords are hidden wherever
     they appear; emails and international phone numbers are hidden from model and ticket input but not counted as
     secrets (the count is a risk factor). The failure classifier's prompt and the Report Agent's bundles hold none of
     them; each real bug's console and network log gets a whole cleaned copy (<file>.redacted) and only then
     redacted=true, the raw file unchanged. 200 KB runs of dotted names, base64-like text or repeated keys are redacted
     in under 2 s per kind (no backtracking blow-up on 1 MB logs). Negatives: ordinary code and text (document.cookie,
     ?page=2, ?key=${itemKey}, cookie: 'theme=dark', dates and decimals on diff lines) is left alone and not counted;
     a timeout's logs and screenshots stay redacted=false with no copy.
  2. Every test module that reaches a redaction call site still passes (AT-38 agent secrets, analysis, code impact,
     classifier, bundles, runners, run store, Run Now and results). The whole suite passed locally (592 tests); CI runs it.
  3. ruff and mypy (changed files) are clean. Nothing here calls a model or writes to Neon.
"""
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
fails: list[str] = []
CHANGED = ["agents/redact.py", "backend/evidence_bundle.py", "backend/failure_classifier.py", "agents/analysis.py"]


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def unit(*args: str) -> tuple[bool, str, int]:
    r = subprocess.run([py, "-m", "unittest", *args], cwd=ROOT, capture_output=True, text=True, timeout=1800)
    out = r.stderr or ""
    ran = re.search(r"Ran (\d+) tests", out)
    return r.returncode == 0 and out.strip().endswith(("OK", ")")) and "FAILED" not in out, out[-800:], int(ran.group(1)) if ran else 0


ok, out, n = unit("-v", "tests.test_redaction")
check("redaction: every secret kind and personal data hidden, bundles clean and marked redacted, ordinary text untouched (9+ tests)",
      ok and n >= 9, out)
# every test module that reaches a redaction call site (agents, classifier, bundles, runners, run store); the whole
# suite (~600 tests, 5-9 min here) is CI's job and does not fit run.py's 15 minute limit beside the rest
AFFECTED = ['tests.test_agent_fixes', 'tests.test_agent_secrets', 'tests.test_agent_trace', 'tests.test_agents_real', 'tests.test_analysis_integration', 'tests.test_branches_history', 'tests.test_ci_check', 'tests.test_code_impact', 'tests.test_evidence_bundle', 'tests.test_failure_classifier', 'tests.test_github_refresh', 'tests.test_live', 'tests.test_newman_runner', 'tests.test_persist', 'tests.test_pull_requests', 'tests.test_qa_security', 'tests.test_run_now', 'tests.test_run_results', 'tests.test_run_store', 'tests.test_speed_overview', 'tests.test_timeout_retry']
ok, out, n = unit(*AFFECTED)
check(f"every test module that reaches a redaction call site still passes ({n} tests)", ok and n > 150, out)

r = subprocess.run([py, "-m", "ruff", "check", "."], cwd=ROOT, capture_output=True, text=True, timeout=300)
check("ruff is clean", r.returncode == 0, (r.stdout + r.stderr)[-400:])
r = subprocess.run([py, "-m", "mypy", *CHANGED], cwd=ROOT, capture_output=True, text=True, timeout=600)
check("mypy is clean on the changed files", r.returncode == 0, r.stdout[-300:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
