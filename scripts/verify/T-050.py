"""T-050 Test Agent eval set: selection (T-040) + failure classification (T-044 rules), accuracy recorded.

Asserts:
  1. tests/test_test_agent_eval.py holds 20 to 30 labelled cases (classification: real_bug, timeout and "model" for
     ambiguous ones; selection on the real Fernway tests), names unique, and its unit tests pass: accuracy at or above
     the target, the only misses the documented KNOWN_MISSES.
  2. Accuracy and every miss are printed for the log, and docs/TESTING.md's Eval log has a "Test (rules)" row with
     the same accuracy and case count.
  3. Scored by the real code (backend/failure_classifier.by_rules, backend/test_selection.select): no model, no network.
  Negative: the eval catches a wrong answer. Flipping one classification label the rules get right lowers the score
  and lists that case as a miss.
"""
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests import test_test_agent_eval as ev  # noqa: E402

py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


total = len(ev.CLASSIFY) + len(ev.SELECT)
check("20 to 30 labelled cases (classification and selection)", 20 <= total <= 30, str(total))
print(f"     classification {len(ev.CLASSIFY)}, selection {len(ev.SELECT)}")

r = subprocess.run([py, "-m", "unittest", "-v", "tests.test_test_agent_eval"], cwd=ROOT, capture_output=True, text=True, timeout=300)
check("the eval's unit tests pass (accuracy target, only the known misses)", r.returncode == 0 and "Ran 3 tests" in r.stderr, r.stderr[-500:])

accuracy, missed = ev.score()
print(f"     accuracy {total - len(missed)}/{total} = {accuracy:.1%} (target {ev.TARGET:.0%})")
for name, got in missed.items():
    print(f"     miss: {name}: {got}")
check("accuracy meets the target", accuracy >= ev.TARGET, f"{accuracy:.1%}")

log = (ROOT / "docs" / "TESTING.md").read_text(encoding="utf-8")
row = re.search(r"^\|[^|\n]*\|\s*Test \(rules\)\s*\|[^|\n]*\|\s*(\d+)\s*\|\s*([\d.]+)%\s*\|", log, re.M)
check("TESTING.md Eval log records this set: same case count and accuracy",
      row is not None and int(row.group(1)) == total and abs(float(row.group(2)) - accuracy * 100) < 0.05,
      row.group(0) if row else "no 'Test (rules)' row")

# negative: flip one classification label the rules get right; the eval must notice
name, test, want = next(c for c in ev.CLASSIFY if c[0] not in missed)
flipped = "timeout" if want != "timeout" else "real_bug"
original = list(ev.CLASSIFY)
ev.CLASSIFY[:] = [(n, t, flipped if n == name else w) for n, t, w in original]
try:
    acc2, missed2 = ev.score()
finally:
    ev.CLASSIFY[:] = original
check(f"negative: flipping '{name}' to {flipped} is caught", acc2 < accuracy and name in missed2, f"{acc2:.1%} {sorted(missed2)}")

print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
