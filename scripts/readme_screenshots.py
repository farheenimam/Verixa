"""Regenerates the README screenshots in docs/media: starts scripts/showcase_server.py (its own SQLite file, port 8013),
captures the screens with tests/e2e/readme_shots.js, and stops the server.
    python scripts/readme_screenshots.py
Needs the built frontend (cd frontend && npm run build) and Playwright (cd tests/e2e && npm ci)."""
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
E2E = ROOT / "tests" / "e2e"

server = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "showcase_server.py")], cwd=ROOT)
try:
    for _ in range(90):
        try:
            urllib.request.urlopen("http://localhost:8013/login", timeout=2)
            break
        except OSError:
            time.sleep(1)
    else:
        sys.exit("the showcase server did not start")
    result = subprocess.run(["node", str(E2E / "readme_shots.js")], cwd=E2E)
    sys.exit(result.returncode)
finally:
    server.terminate()
    server.wait(timeout=20)
