"""T-024 Upload widget with live preview (Test Library screen).

Asserts (tests/e2e/library.spec.ts, real app in a real browser, files given through the page's own file input):
  1. Dropping specs previews each one at once: a good spec shows New and its 4 tests; a spec with no Playwright import
     and a .js spec show why they are rejected, and the tab counts 2 rejected (D1: "bad spec shows an error in preview
     before import").
  2. Negative: nothing is saved before Confirm import; after it, only the good spec is stored.
  3. A collection that is not JSON shows why and leaves nothing to import (Confirm import disabled); the Demo Shop
     collection previews 8 requests before it is saved.
  4. The frontend type-checks and builds.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _library_common import library_spec  # noqa: E402

fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


library_spec(check)
print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
sys.exit(1 if fails else 0)
