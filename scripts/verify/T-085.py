"""T-085 Analyse box removed from the Overview; Re-Analyze on each pull request of the Pull Requests board.

Asserts:
  1. tests/test_analysis_integration.py: the analyse API still scores on demand, refuses bad input, no project and an
     unreadable pull request; new: a second request for a pull request being analysed is refused (409, nothing saved),
     another pull request is not, and the pull request is free again after a success or a failure.
  2. tests/e2e/reanalyze.spec.ts (Playwright, real app and agents, GitHub and model scripted): no Analyse box on the
     Overview; Re-Analyze on analysed and never-analysed pull requests; one press calls POST /api/analysis/analyse once
     and the board's risk and the Overview's status refresh; while it runs the button is off and a second request is
     refused (negative, 409); a GitHub error is shown on that pull request and the button works again.
  3. The specs that used the Analyse box now use Re-Analyze and still pass (agents.spec.ts, every agent scenario),
     with the Overview layout, Pull Requests and branches specs; the frontend builds; ruff and mypy
     are clean. SQLite only, no GitHub or model call, nothing written to Neon.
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


r = subprocess.run([py, "-m", "unittest", "-v", "tests.test_analysis_integration.AnalysisApiTests"], cwd=ROOT, capture_output=True, text=True, timeout=900)
ran = re.search(r"Ran (\d+) tests", r.stderr or "")
check("backend: analyse API tests incl. one request at a time per pull request",
      r.returncode == 0 and "waits_its_turn" in r.stderr and ran is not None and int(ran.group(1)) >= 10, (r.stderr or "")[-600:])

npm, npx = shutil.which("npm"), shutil.which("npx")
r = subprocess.run([npm, "run", "build"], cwd=ROOT / "frontend", capture_output=True, text=True, timeout=600)
check("frontend type-checks and builds (tsc && vite build)", r.returncode == 0, (r.stdout + r.stderr)[-300:])

src = (ROOT / "frontend/src/dashboard/RiskView.tsx").read_text(encoding="utf-8")
check("the Overview's Analyse box is gone from the code", "Analyse a pull request" not in src and "Analyse now" not in src)

# one project per run: each gets a freshly seeded server
for project, label in (("reanalyze", "Re-Analyze in the browser (reanalyze.spec.ts)"),
                       ("controlled", "every agent scenario through Re-Analyze still passes (agents.spec.ts)"),
                       ("layout", "Overview layout still passes (risk_layout.spec.ts)"),
                       ("prs", "Pull Requests board still passes (pull_requests.spec.ts)"),
                       ("branches", "branches and history still pass (branches_history.spec.ts)")
):  # within run.py's 900 s; analytics and charts do not use the box and are run apart
    r = subprocess.run([npx, "playwright", "test", f"--project={project}", "--reporter=line"], cwd=E2E,
                       capture_output=True, text=True, timeout=900)
    out = r.stdout + r.stderr
    print("     " + " | ".join(line.strip() for line in out.splitlines() if re.search(r"\d+ (passed|failed|flaky|skipped)", line))[:300])
    check(label, r.returncode == 0 and re.search(r"(\d+) passed", out) is not None and not re.search(r"^\s*\d+ (failed|flaky)", out, re.M), out[-800:])

r = subprocess.run([py, "-m", "ruff", "check", "."], cwd=ROOT, capture_output=True, text=True, timeout=300)
check("ruff is clean", r.returncode == 0, (r.stdout + r.stderr)[-400:])
r = subprocess.run([py, "-m", "mypy", "backend/analysis_api.py", "backend/analysis_service.py"], cwd=ROOT, capture_output=True, text=True, timeout=600)
check("mypy is clean on the changed files", r.returncode == 0, r.stdout[-300:])

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
