"""Shared by T-024 and T-025: runs tests/e2e/library.spec.ts (the specs depend on each other in order, so all of it)."""
import re, shutil, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def library_spec(check) -> None:
    npm, npx = shutil.which("npm"), shutil.which("npx")
    r = subprocess.run([npm, "run", "build"], cwd=ROOT / "frontend", capture_output=True, text=True, timeout=600)
    check("frontend type-checks and builds (tsc && vite build)", r.returncode == 0, (r.stdout + r.stderr)[-300:])
    r = subprocess.run([npx, "playwright", "test", "--project=library", "--reporter=line"], cwd=ROOT / "tests" / "e2e",
                       capture_output=True, text=True, timeout=600)
    out = r.stdout + r.stderr
    print("     " + " | ".join(line.strip() for line in out.splitlines() if re.search(r"\d+ (passed|failed|flaky|skipped)", line))[:300])
    check("Test Library in the browser (library.spec.ts, 3 tests)",
          r.returncode == 0 and re.search(r"\b3 passed", out) is not None and not re.search(r"^\s*\d+ (failed|flaky)", out, re.M), out[-800:])
