"""T-078 Test Runs tables (frontend/src/dashboard/TestsView.tsx, test-runs.css, DraftsPanel.tsx).

Asserts, in the browser on the real app:
  1. tests/e2e/run_results.spec.ts with the real runners on the Demo Shop: the pass rate is the one its own rows give,
     each outcome shows only its tests, deployment pending stays apart from failures, a failed test opens with what was
     expected; the evidence, its downloads and the redaction work as before.
  2. tests/e2e/drafts.spec.ts: the Drafted tests table still drafts, approves and rejects.
  3. tests/e2e/pull_requests.spec.ts and ui_consistency.spec.ts: the Pull Requests page and the shared cards are as they were.
  4. The frontend builds.
"""
import _verify_common as v

v.build_frontend()
with v.DemoShop() as staging:
    v.e2e("results", "browser: results table, pass rate, outcome filter, evidence (run_results.spec.ts)",
          {"STAGING_BASE_URL": staging})
v.e2e("drafts", "browser: Drafted tests table (drafts.spec.ts)")
v.e2e("prs", "browser: Pull Requests unchanged (pull_requests.spec.ts)")
v.e2e("ui", "browser: shared cards unchanged (ui_consistency.spec.ts)")
v.lint(["scripts/verify/T-078.py"], [])
v.done()
