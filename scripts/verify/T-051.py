"""T-051 Test Agent eval set: drafting (tests/test_drafting_eval.py).

Asserts:
  1. 25 labelled cases (20-30 per agent, TESTING.md) on the real Fernway and Demo Shop libraries reach the 80% target;
     only the listed known misses fail, and they still fail (the record stays true). A case is right only when the
     gaps are exactly the untested areas, of the right kind, every draft compiles (tsc --strict) or parses, and starts
     at the right page or endpoint. Negatives inside the set: covered changes, a README typo and an unscored analysis
     draft nothing; hostile text in an area still gives a compiling draft.
  2. The accuracy is recorded in docs/TESTING.md's eval log.
  3. The gap and drafting unit tests still pass (with the duplicate-area fix the eval found); ruff and mypy are clean.
"""
import subprocess

import _verify_common as v

v.unit("tests.test_drafting_eval", at_least=2, label="drafting eval: target met, only known misses")
r = subprocess.run([v.PY, "-m", "tests.test_drafting_eval"], cwd=v.ROOT, capture_output=True, text=True, timeout=900)
score = next((ln for ln in r.stdout.splitlines() if ln.startswith("Drafting eval:")), "")
print("     " + score)
v.check("the score is printed for the log and is at least 80%", score != "" and
        float(score.split("=")[1].strip().rstrip("%")) >= 80, r.stdout[-300:] + r.stderr[-300:])
v.check("the result is in TESTING.md's eval log",
        "T-051, tests/test_drafting_eval.py" in (v.ROOT / "docs/TESTING.md").read_text(encoding="utf-8"))
v.unit("tests.test_coverage_gaps", "tests.test_test_drafts", at_least=32, label="gap and drafting tests still pass")
v.lint(["backend/coverage_gaps.py", "tests/test_drafting_eval.py", "tests/test_coverage_gaps.py", "scripts/verify/T-051.py"],
       ["backend/coverage_gaps.py"])
v.done()
