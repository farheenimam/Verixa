"""T-077 Guide for new users (frontend/src/dashboard/Guide.tsx, guideSteps.ts, GuideAvatar.tsx; guides_seen in
backend/db.py, migration 0010; POST /api/account/guides).

Asserts:
  1. tests/test_guide.py: a new account has seen nothing; each page is remembered per account, also after signing out;
     deleted with the account. Negatives: signed out 401, an unknown page 422, another site 403, another account unaffected.
  2. tests/e2e/guide.spec.ts in the browser: a first visit goes through all five pages with Next, Back and the highlight;
     after a reload, a sign out and on a new device it does not start again, and the character replays it; the page stays
     usable while it talks; a locked page is not counted as seen; on phone, laptop and wide screens the character covers
     no control, the card is wholly on the screen and the page never scrolls sideways.
  3. The migration chain ends at 0010 or later; the frontend builds; ruff and mypy are clean.
"""
import _verify_common as v

v.unit("tests.test_guide", at_least=4)
v.build_frontend()
v.e2e("guide", "browser: the guide on a first visit, remembered, replayed, on three screen sizes (guide.spec.ts)", {})
heads = v.subprocess.run([v.PY, "-m", "alembic", "history"], cwd=v.ROOT, capture_output=True, text=True)
v.check("migration 0010 follows 0009", "0009 -> 0010" in heads.stdout, heads.stdout + heads.stderr[-300:])
v.lint(["backend/db.py", "backend/api.py", "backend/profile.py", "tests/test_guide.py", "tests/e2e/server.py",
        "scripts/verify/T-077.py", "backend/migrations/versions/0010_guides_seen_t_077.py"],
       ["backend/profile.py", "backend/api.py"])
v.done()
