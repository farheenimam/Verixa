"""T-049 Approve drafted tests: backend and UI (gate 2). /api/drafts/{id}/approve and /reject, the Drafted tests tab
of Test Runs (frontend/src/dashboard/DraftsPanel.tsx).

Asserts:
  1. tests/test_gate_two.py: nothing joins the Test Library before an approval; approving a spec adds it and records
     who approved which commit (approvals, gate "tests") in the same transaction; an edited draft is compiled again and
     the edit is what is saved; a request becomes the collection, or joins its "Verixa drafts" folder. Negatives: an
     edit that does not compile or breaks the upload rules is refused and nothing is saved; a decided draft cannot be
     decided again; a rejection needs a reason and keeps it; a name already in the library is refused without
     overwriting; another account gets 404, a signed-out caller 401.
  2. tests/e2e/drafts.spec.ts in the browser on the real app: gaps listed, a compiled draft per gap, a broken edit
     refused with the compiler's words, an approval that puts the spec in the library, a rejection with its reason,
     decisions that survive a reload, another account that sees nothing; hostile pull request text stays text.
  3. Test Runs with its new tab still passes with the real runners (run_results.spec.ts against the Demo Shop); the
     drafting and Run Now unit tests still pass; the frontend builds; ruff and mypy are clean.
"""
import _verify_common as v

v.unit("tests.test_gate_two", at_least=12)
v.unit("tests.test_test_drafts", "tests.test_run_now", at_least=25, label="drafting and Run Now still pass")
v.build_frontend()
v.e2e("drafts", "browser: gate 2 approve, refuse a broken edit, reject with a reason, per account (drafts.spec.ts)")
with v.DemoShop() as staging:
    v.e2e("results", "browser: Test Runs with the Drafted tests tab, real runners (run_results.spec.ts)",
          {"STAGING_BASE_URL": staging})
v.lint(["backend/drafts_api.py", "tests/test_gate_two.py", "scripts/verify/T-049.py", "scripts/verify/_verify_common.py"],
       ["backend/drafts_api.py"])
v.done()
