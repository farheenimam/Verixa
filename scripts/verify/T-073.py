"""T-073 Jira filing via the official integration, with a fallback interface (backend/jira_filing.py).

Asserts:
  1. tests/test_jira_filing.py, against a local HTTP server answering like Jira Cloud's REST API v3 (real requests over
     a socket): the fallback (site + email + API token) and the official integration (the account's Atlassian OAuth
     token and cloud id) both file an issue and return its key and link; the description is an Atlassian Document with
     the log as a code block; secrets are hidden before anything leaves Verixa; a 5xx is tried once more, a 4xx is not;
     Jira's own error messages are passed on; filer_for picks the linked account, then the fallback.
     Negatives: nothing is filed without an approved gate 3 (ticket) approval, and not one request reaches Jira then;
     bad credentials are refused (401) without a retry; no Jira configured at all is a clear error.
  2. .env.example lists JIRA_BASE_URL, JIRA_EMAIL and JIRA_API_TOKEN; the settings read them; none has a value in code.
  3. ruff and mypy are clean on the new files.
The live check against the team's real Jira site is a human's, after this passes:
  python3 scripts/verify/run.py T-073 --manual --by <name> --note "filed VX-.. from Verixa, seen in Jira"
"""
import pathlib, re, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


r = subprocess.run([py, "-m", "unittest", "-v", "tests.test_jira_filing"], cwd=ROOT, capture_output=True, text=True, timeout=600)
ran = re.search(r"Ran (\d+) tests", r.stderr or "")
check(f"tests.test_jira_filing: {ran.group(1) if ran else '?'} tests pass against the local Jira-compatible server",
      r.returncode == 0 and ran is not None and int(ran.group(1)) >= 11, (r.stderr or "")[-800:])

example = (ROOT / ".env.example").read_text(encoding="utf-8")
settings_src = (ROOT / "backend/settings.py").read_text(encoding="utf-8")
check(".env.example lists the fallback's three settings, empty",
      all(re.search(rf"^{n}=\s*$", example, re.M) for n in ("JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN")))
check("settings read them with empty defaults (no value in code)",
      all(f'{n}: str = ""' in settings_src for n in ("jira_base_url", "jira_email", "jira_api_token")))

files = ["backend/jira_filing.py", "backend/settings.py", "tests/test_jira_filing.py", "scripts/verify/T-073.py"]
r = subprocess.run([py, "-m", "ruff", "check", *files], cwd=ROOT, capture_output=True, text=True, timeout=300)
check("ruff is clean", r.returncode == 0, r.stdout[-400:])
r = subprocess.run([py, "-m", "mypy", "backend/jira_filing.py"], cwd=ROOT, capture_output=True, text=True, timeout=600)
check("mypy is clean", r.returncode == 0, r.stdout[-400:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
