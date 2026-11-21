"""T-084 Overview analytics from saved data only (one backend aggregation endpoint, /api/analysis/overview).

Asserts:
  1. tests/test_overview_analytics.py (unittest): risk by developer, module and file risk, score distribution, the
     risk trend by day, analysis status (success rate, median duration) and the high-risk leaderboard all come from
     saved rows; a PR pushed twice counts once (latest analysis) except in the trend; the period (7/30/90) limits every
     section. Negatives: another period (422), not signed in (401), another account's rows and rows of a repository
     connected before are not shown; no project gives an empty answer. The analysis API tests still pass.
  2. tests/e2e/analytics.spec.ts (Playwright, real app, seeded demo data): the developer bar names its counts, a click
     lists its pull requests and one opens in the table; sort and filter; module bars; 30 then 7 trend columns with the
     right counts; score bars; the leaderboard opens #4 (highest score) first; status shows 75% and "1 review, 1 failed";
     the hostile title never runs. Negative: an account with nothing analysed sees no analytics.
  3. The Overview's other browser checks still pass (charts, layout, UI consistency, Analyse now); the frontend builds;
     ruff and mypy are clean. No GitHub or model call, nothing written to Neon (SQLite only).
"""
import re, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "tests" / "e2e"
py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def unit(*modules: str) -> tuple[bool, str, int]:
    r = subprocess.run([py, "-m", "unittest", *modules], cwd=ROOT, capture_output=True, text=True, timeout=900)
    ran = re.search(r"Ran (\d+) tests", r.stderr or "")
    return r.returncode == 0, (r.stderr or "")[-600:], int(ran.group(1)) if ran else 0


ok, out, n = unit("-v", "tests.test_overview_analytics")
check("backend: every section from saved rows, latest per PR, period limits, refusals and isolation (4+ tests)", ok and n >= 4, out)
ok, out, n = unit("tests.test_analysis_integration", "tests.test_pr_views", "tests.test_speed_overview")
check(f"backend: the analysis API tests still pass ({n} tests)", ok and n > 30, out)

npm, npx = shutil.which("npm"), shutil.which("npx")
r = subprocess.run([npm, "run", "build"], cwd=ROOT / "frontend", capture_output=True, text=True, timeout=600)
check("frontend type-checks and builds (tsc && vite build)", r.returncode == 0, (r.stdout + r.stderr)[-300:])

# one project per run: each gets a freshly seeded server (agents.spec adds pull requests the others would count)
for project, label in (("analytics", "Overview analytics in the browser (analytics.spec.ts)"),
                       ("risk", "Risk charts still pass (risk_charts.spec.ts)"),
                       ("layout", "Overview layout and tiles still pass (risk_layout.spec.ts)"),
                       ("ui", "UI consistency still passes (ui_consistency.spec.ts)"),
                       ("controlled", "Analyse now and the agents' views still pass (agents.spec.ts)")):
    r = subprocess.run([npx, "playwright", "test", f"--project={project}", "--reporter=line"], cwd=E2E,
                       capture_output=True, text=True, timeout=900)
    out = r.stdout + r.stderr
    print("     " + " | ".join(line.strip() for line in out.splitlines() if re.search(r"\d+ (passed|failed|flaky|skipped)", line))[:300])
    check(label, r.returncode == 0 and re.search(r"(\d+) passed", out) is not None and not re.search(r"^\s*\d+ failed", out, re.M), out[-800:])

r = subprocess.run([py, "-m", "ruff", "check", "."], cwd=ROOT, capture_output=True, text=True, timeout=300)
check("ruff is clean", r.returncode == 0, (r.stdout + r.stderr)[-400:])
r = subprocess.run([py, "-m", "mypy", "backend/analysis_api.py"], cwd=ROOT, capture_output=True, text=True, timeout=600)
check("mypy is clean on the changed file", r.returncode == 0, r.stdout[-300:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
