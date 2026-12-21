"""T-047 Coverage gap detection (backend/coverage_gaps.py, GET /api/runs/gaps, a Run Now step).

Asserts:
  1. tests/test_coverage_gaps.py: an area no test mentions is a gap, a matched one is covered (with the files that
     cover it); a gap is exactly an area test selection would find no test for; suggested test areas are checked and
     listed first; api areas are drafted as requests, the rest as UI specs; the collection covers api areas; priority
     follows the risk label; the endpoint reads the newest analysis, is per account and refuses signed-out callers.
     Negatives: vague areas ("src", "lib/utils") are listed and never drafted; no scored analysis checks nothing.
  2. Run Now (T-046) and selection (T-040) tests still pass with the gap step in place.
  3. Worked example on the real Fernway library: a checkout change has no gap; a new wishlist module and a refunds API
     are gaps, ui and api; a Low docs change's vague folder is not a gap.
  4. ruff and mypy are clean.
"""
import _verify_common as v

v.unit("tests.test_coverage_gaps", at_least=14)
v.unit("tests.test_run_now", "tests.test_test_selection", at_least=17, label="Run Now and selection still pass")

from backend.coverage_gaps import Kind, detect  # noqa: E402
from backend.test_selection import RiskInput  # noqa: E402

specs, col = v.fernway()
checkout = detect(RiskInput(risk_label="Medium", modules_touched=["src/checkout"], test_areas=["shipping and tax at checkout"]), specs, col)
print("     checkout change:", checkout.summary())
v.check("Fernway: a checkout change is covered, no gap", checkout.gaps == [] and checkout.covered)
new = detect(RiskInput(risk_label="High", modules_touched=["src/wishlist", "api/refunds"]), specs, col)
print("     wishlist + refunds:", new.summary())
kinds = {g.area: g.kind for g in new.gaps}
v.check("Fernway: a new wishlist module is a ui gap and a refunds API an api gap",
        kinds.get("src/wishlist") == Kind.ui and kinds.get("api/refunds") == Kind.api, str(kinds))
v.check("Fernway: High risk gaps are high priority", all(g.priority.value == "high" for g in new.gaps))
docs = detect(RiskInput(risk_label="Low", modules_touched=["docs"]), specs, col)
v.check("negative: a vague folder is never a gap", docs.gaps == [] and docs.vague == ["docs"], docs.summary())

v.lint(["backend/coverage_gaps.py", "backend/runs_api.py", "backend/test_service.py", "tests/test_coverage_gaps.py",
        "scripts/verify/T-047.py", "scripts/verify/_verify_common.py"],
       ["backend/coverage_gaps.py", "backend/runs_api.py", "backend/test_service.py"])
v.done()
