"""T-076 Redaction hardening from the attack test (agents/redact.py, built in T-070).

Asserts (tests/test_redaction.py, realistic fake secrets):
  1. Every leak the attack test of 2026-11-22 found is hidden: URL-encoded keys, a zero-width space inside a key, a key
     written with a JSON escape, unquoted YAML and .env passwords, psql --password and mysql -p, Slack and Discord webhook
     addresses, a URL password holding an @; card numbers (Luhn checked) are hidden as personal data, not counted as
     secrets. All T-070 cases still pass.
  2. Negatives: password = getPassword(1) in code, a templated ${DB_PASSWORD}, a card-like number failing Luhn,
     millisecond timestamps and build numbers, mysql -p with no value, --password <secret>, %2E in a price, a Slack docs
     address are left alone and not counted.
  3. Each new pattern stays linear: 1 MB runs of config lines, URL passwords, @, mysql -p, card digits, escapes and
     webhook prefixes are redacted in under 2 s each.
  4. Every test module that reaches a redaction call site still passes; ruff and mypy are clean. No model call, nothing
     written to Neon.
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
check("redaction: T-070 cases plus every T-076 attack-test leak hidden, lookalikes untouched, linear on 1 MB (12+ tests)",
      ok and n >= 12, out)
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
