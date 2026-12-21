"""T-048 Draft Playwright/Postman tests for coverage gaps + TypeScript compile check (backend/test_drafts.py,
backend/draft_service.py, /api/drafts, migration 0008 test_drafts).

Asserts:
  1. tests/test_test_drafts.py: the ui template compiles with tsc --strict against the real @playwright/test types; the
     api template is a valid collection whose script parses; a compiling model answer is used; a rejected one is
     retried with its errors as feedback, at most 3 times, then the template is used; no model answering uses the
     template at once; drafts are saved pending, replaced on a redraft, per account; a gap the library now covers is
     not drafted again. Negatives: a type error fails the compile check; pull request text cannot become code; a
     secret in a draft is refused; a request script that does not parse is refused; the prompt hides secrets and its
     data cannot close its block.
  2. Live drafting on the real Fernway library for a change that adds a wishlist page and a refunds API: every draft
     compiled (tsc) or parsed (node --check), and the drafted spec runs under Playwright's own test lister.
  3. The migration chain ends at 0008 and creates test_drafts.
  4. Run Now and gap tests still pass; ruff and mypy are clean.
"""
import asyncio
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import _verify_common as v

v.unit("tests.test_test_drafts", at_least=17)
v.unit("tests.test_coverage_gaps", "tests.test_run_now", at_least=20, label="gap and Run Now tests still pass")

import backend  # noqa: E402,F401
from backend.coverage_gaps import detect  # noqa: E402
from backend.playwright_runner import NODE_MODULES  # noqa: E402
from backend.test_drafts import draft  # noqa: E402
from backend.test_selection import RiskInput  # noqa: E402

specs, col = v.fernway()
report = detect(RiskInput(risk_label="Medium", modules_touched=["src/wishlist", "api/refunds"],
                          test_areas=["saved items stay in the wishlist after logging out"]), specs, col)
drafts = [asyncio.run(draft(g, example=min(specs.values(), key=len), use_model=False)) for g in report.gaps]
for d in drafts:
    print(f"     {d.kind.value:3} {d.name}: {'compiled' if d.compiled else 'FAILED ' + '; '.join(d.errors)} ({d.source.value})")
v.check("Fernway: a draft per gap, ui and api both", len(drafts) == len(report.gaps) >= 2
        and {d.kind.value for d in drafts} == {"ui", "api"})
v.check("every draft compiled (tsc --strict) or parsed (collection + node --check)", all(d.compiled for d in drafts))

ui = next(d for d in drafts if d.kind.value == "ui")
with tempfile.TemporaryDirectory(dir=v.ROOT / "tests" / "e2e") as tmp:  # resolves the runner's @playwright/test
    (Path(tmp) / ui.name).write_text(ui.content, encoding="utf-8")
    cfg = Path(tmp) / "playwright.config.js"
    cfg.write_text("module.exports = { testDir: '.', use: { baseURL: 'http://127.0.0.1:9' } };\n", encoding="utf-8")
    r = subprocess.run([shutil.which("node") or "node", str(NODE_MODULES / "@playwright/test/cli.js"), "test", "--list",
                        "-c", str(cfg)], cwd=tmp, capture_output=True, text=True, timeout=120)
listed = r.stdout.count(ui.name)
v.check("the drafted spec loads in Playwright itself (test --list finds its tests)", r.returncode == 0 and listed >= 2,
        (r.stdout + r.stderr)[-500:])

api = next(d for d in drafts if d.kind.value == "api")
v.check("the drafted request targets {{baseUrl}}", json.loads(api.content)["item"][0]["request"]["url"]["raw"]
        .startswith("{{baseUrl}}/api/"))

heads = subprocess.run([v.PY, "-m", "alembic", "heads"], cwd=v.ROOT, capture_output=True, text=True, timeout=120)
mig = (v.ROOT / "backend/migrations/versions/0008_test_drafts_t_048.py").read_text(encoding="utf-8")
v.check("migration 0008 is the head and creates test_drafts", "0008" in heads.stdout and "'test_drafts'" in mig,
        heads.stdout + heads.stderr[-300:])

v.lint(["backend/test_drafts.py", "backend/draft_service.py", "backend/drafts_api.py", "backend/agent_db.py",
        "backend/test_service.py", "backend/main.py", "tests/test_test_drafts.py", "scripts/verify/T-048.py",
        "backend/migrations/versions/0008_test_drafts_t_048.py"],
       ["backend/test_drafts.py", "backend/draft_service.py", "backend/drafts_api.py", "backend/agent_db.py",
        "backend/test_service.py"])
v.done()
