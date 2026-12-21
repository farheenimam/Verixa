"""T-037 Analysis eval set (20-30 labelled cases) with its accuracy recorded.

Asserts:
  1. tests/test_risk_eval.py holds 20 to 30 labelled pull requests, every label (Low, Medium, High) used, names unique,
     and its unit tests pass: accuracy at or above the target, and the only misses are the documented KNOWN_MISSES.
  2. The accuracy and every miss are printed here, so the log records them, and docs/TESTING.md's Eval log has a row
     for this set with the same accuracy and case count.
  3. Each label is scored by the real rules (agents/risk_rules.assess), the same function the Analysis Agent uses to
     set the label (the model can only raise it, D-011): no model, no network.
  Negative: the eval catches a wrong answer. A copy of the set with one expected label flipped scores lower and its
  misses include that case, so the set is not a rubber stamp.
"""
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests import test_risk_eval as ev  # noqa: E402

py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


labels = [c[-1] for c in ev.CASES]
check("20 to 30 labelled cases, every label used, names unique",
      20 <= len(ev.CASES) <= 30 and set(labels) == {"Low", "Medium", "High"} and len({c[0] for c in ev.CASES}) == len(ev.CASES),
      f"{len(ev.CASES)} cases, labels {sorted(set(labels))}")
print("     " + ", ".join(f"{lab}: {labels.count(lab)}" for lab in ("Low", "Medium", "High")))

r = subprocess.run([py, "-m", "unittest", "-v", "tests.test_risk_eval"], cwd=ROOT, capture_output=True, text=True, timeout=300)
check("the eval's unit tests pass (accuracy target, only the known misses)",
      r.returncode == 0 and "Ran 3 tests" in r.stderr, r.stderr[-500:])

accuracy, missed = ev.score()
right = len(ev.CASES) - len(missed)
print(f"     accuracy {right}/{len(ev.CASES)} = {accuracy:.1%} (target {ev.TARGET:.0%})")
for name, got in missed.items():
    want = next(c[-1] for c in ev.CASES if c[0] == name)
    print(f"     miss: {name}: expected {want}, rules said {got}")
check("accuracy meets the target", accuracy >= ev.TARGET, f"{accuracy:.1%}")

log = (ROOT / "docs" / "TESTING.md").read_text(encoding="utf-8")
row = re.search(r"^\|[^|\n]*\|\s*Analysis \(rules\)\s*\|[^|\n]*\|\s*(\d+)\s*\|\s*([\d.]+)%\s*\|", log, re.M)
check("TESTING.md Eval log records this set: same case count and accuracy",
      row is not None and int(row.group(1)) == len(ev.CASES) and abs(float(row.group(2)) - accuracy * 100) < 0.05,
      row.group(0) if row else "no 'Analysis (rules)' row")

# negative: flip one label the rules get right; the eval must notice
name, files, defects, want = next(c for c in ev.CASES if c[0] not in missed)
flipped = {"Low": "High", "Medium": "Low", "High": "Low"}[want]
original = list(ev.CASES)
ev.CASES[:] = [(n, f, d, flipped if n == name else lab) for n, f, d, lab in original]
try:
    acc2, missed2 = ev.score()
finally:
    ev.CASES[:] = original
check(f"negative: flipping '{name}' to {flipped} is caught (lower accuracy, listed as a miss)",
      acc2 < accuracy and name in missed2 and missed2 != ev.KNOWN_MISSES, f"{acc2:.1%} {sorted(missed2)}")

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
