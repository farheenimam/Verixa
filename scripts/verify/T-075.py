"""T-075 Report Agent eval set (tests/test_report_eval.py).

Asserts:
  1. 26 labelled cases (20-30, TESTING.md) reach the 80% target and only listed known misses fail: 14 root cause
     answers accepted or rejected by the Report Agent's checks exactly as labelled, and 12 real-bug bundles whose
     evidence-only ticket has the right severity, expected and actual values and citations. Negatives inside the set:
     unknown citations, screenshot- or trace-only claims, uncited claims, extra keys and bad shapes are rejected; a key
     in the logs and an instruction planted in a console line never reach the ticket.
  2. The score is printed for the log and recorded in docs/TESTING.md's eval log.
  3. The Report Agent and ticket unit tests still pass; ruff and mypy are clean.
"""
import subprocess

import _verify_common as v

v.unit("tests.test_report_eval", at_least=2, label="report eval: target met, only known misses")
r = subprocess.run([v.PY, "-m", "tests.test_report_eval"], cwd=v.ROOT, capture_output=True, text=True, timeout=300)
score = next((ln for ln in r.stdout.splitlines() if ln.startswith("Report eval:")), "")
print("     " + score)
v.check("the score is printed and is at least 80% over 20+ cases", score != "" and
        float(score.split("=")[1].split("%")[0]) >= 80 and int(score.split("/")[1].split()[0]) >= 20, r.stdout + r.stderr[-300:])
v.check("the result is in TESTING.md's eval log", "T-075, tests/test_report_eval.py" in (v.ROOT / "docs/TESTING.md").read_text(encoding="utf-8"))
v.unit("tests.test_report_agent", "tests.test_tickets", at_least=25, label="Report Agent and ticket tests still pass")
v.lint(["tests/test_report_eval.py", "scripts/verify/T-075.py"], ["agents/report.py", "agents/ticket.py"])
v.done()
