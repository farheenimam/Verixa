"""T-025 Test Library storage and listing.

Asserts:
  1. tests/test_library.py (34 tests): new, updated, unchanged and deleted specs and the collection are stored per
     project with a revision; a file changed or deleted elsewhere is a conflict that blocks every change; size and count
     limits; duplicate and case-only names; one bad file blocks the whole import (negatives).
  2. tests/test_crud.py: the library belongs to the signed-in account's project only.
  3. tests/e2e/library.spec.ts in a real browser: a confirmed spec is listed as In library after a reload with its tests,
     a delete is saved only on Confirm import and is gone after a reload, and the collection is stored and listed.
"""
import re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _library_common import library_spec  # noqa: E402

py = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


r = subprocess.run([py, "-m", "unittest", "tests.test_library", "tests.test_crud"], cwd=ROOT, capture_output=True, text=True, timeout=600)
ran = re.search(r"Ran (\d+) tests", r.stderr or "")
check(f"storage, revisions, conflicts, limits and ownership ({ran.group(1) if ran else 0} unit tests)",
      r.returncode == 0 and ran is not None and int(ran.group(1)) >= 80, (r.stderr or "")[-600:])
library_spec(check)
print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
