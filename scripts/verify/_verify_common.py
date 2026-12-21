"""Shared helpers for the verification scripts written from T-047 on: one check() line per criterion, unit test modules
run in the project's .venv, ruff and mypy on the touched files. The runner (run.py) decides PASS from the exit code."""
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("AGENT_TRACE_CONSOLE", "0")
PY = next((str(ROOT / p) for p in (".venv/Scripts/python.exe", ".venv/bin/python") if (ROOT / p).exists()), sys.executable)
if os.path.normcase(os.path.abspath(sys.executable)) != os.path.normcase(PY):  # run.py uses the system python
    sys.exit(subprocess.run([PY, os.path.abspath(sys.argv[0]), *sys.argv[1:]]).returncode)
fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)
    return ok


def unit(*modules: str, at_least: int = 1, label: str = "") -> None:
    r = subprocess.run([PY, "-m", "unittest", *modules], cwd=ROOT, capture_output=True, text=True, timeout=1800)
    ran = re.search(r"Ran (\d+) tests", r.stderr or "")
    n = int(ran.group(1)) if ran else 0
    check(f"{label or ', '.join(modules)}: {n} tests pass", r.returncode == 0 and n >= at_least, (r.stderr or "")[-900:])


def lint(files: list[str], typed: list[str]) -> None:
    r = subprocess.run([PY, "-m", "ruff", "check", *files], cwd=ROOT, capture_output=True, text=True, timeout=300)
    check("ruff is clean on the new and changed files", r.returncode == 0, r.stdout[-400:])
    r = subprocess.run([PY, "-m", "mypy", *typed], cwd=ROOT, capture_output=True, text=True, timeout=900)
    check("mypy is clean on the new and changed files", r.returncode == 0, r.stdout[-400:])


def fernway() -> tuple[dict[str, str], tuple[str, str]]:
    """The real Fernway Test Library (T-087): its Playwright specs and Postman collection."""
    specs = {p.name: p.read_text(encoding="utf-8") for p in sorted((ROOT / "staging/startup/tests/playwright").glob("*.spec.ts"))}
    col = ROOT / "staging/startup/tests/postman/fernway.postman_collection.json"
    return specs, (col.name, col.read_text(encoding="utf-8"))


def done() -> None:
    print(f"\n{'PASS' if not fails else 'FAIL'}: {len(fails)} failed" + (f" ({', '.join(fails)})" if fails else ""))
    sys.exit(1 if fails else 0)


def build_frontend() -> None:
    import shutil
    r = subprocess.run([shutil.which("npm") or "npm", "run", "build"], cwd=ROOT / "frontend", capture_output=True, text=True,
                       timeout=600)
    check("frontend type-checks and builds (tsc && vite build)", r.returncode == 0, (r.stdout + r.stderr)[-400:])


def e2e(project: str, label: str, env: dict | None = None) -> None:
    """One Playwright project of tests/e2e against the real app (its own server and throwaway SQLite)."""
    import shutil
    import socket
    import time
    for _ in range(60):  # the previous project's server may still be letting go of its port
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", 8011)) != 0:
                break
        time.sleep(1)
    r = subprocess.run([shutil.which("npx") or "npx", "playwright", "test", f"--project={project}", "--reporter=line"],
                       cwd=ROOT / "tests" / "e2e", env={**os.environ, **(env or {})}, capture_output=True, text=True,
                       timeout=1500)
    out = r.stdout + r.stderr
    print("     " + " | ".join(ln.strip() for ln in out.splitlines() if re.search(r"\d+ (passed|failed|flaky|skipped)", ln))[:300])
    check(label, r.returncode == 0 and re.search(r"(\d+) passed", out) is not None
          and not re.search(r"^\s*\d+ failed", out, re.M),
          out[max(out.find("Error:"), 0):][:1500] + "\n" + out[-300:])  # what failed, not only that it did


class DemoShop:
    """The T-018 Demo Shop on a free port, with known bugs, as staging (with: ... as base_url)."""
    def __init__(self, bugs: str = "cart_total,checkout_500"):
        self.bugs = bugs

    def __enter__(self) -> str:
        import socket
        import time

        import httpx
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env = {**{k: v for k, v in os.environ.items() if k != "SHOP_COMMIT"}, "SHOP_BUGS": self.bugs}
        self.proc = subprocess.Popen([PY, "-m", "uvicorn", "app:app", "--app-dir", str(ROOT / "staging" / "shop"),
                                      "--port", str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(80):
            try:
                httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.5)
        return f"http://localhost:{port}"  # localhost: the app refuses to run tests on an address that is not staging-like

    def __exit__(self, *exc) -> None:
        self.proc.kill()


class FakeJiraServer:
    """tests/e2e/fake_jira.py on a free port (with: ... as url); the app files to it through the .env fallback."""
    def __enter__(self) -> str:
        import socket
        import time

        import httpx
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.proc = subprocess.Popen([PY, str(ROOT / "tests" / "e2e" / "fake_jira.py"), str(port)],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        url = f"http://127.0.0.1:{port}"
        for _ in range(80):
            try:
                httpx.get(f"{url}/_issues", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.25)
        return url

    def __exit__(self, *exc) -> None:
        self.proc.kill()
