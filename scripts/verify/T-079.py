"""T-079 Focus stays where the person is typing.

Asserts, in a real browser against the real app:
  1. Sign up: a name typed straight away stays whole in Full name and nothing lands in Work email (SU-NAME-06b), and the
     50 character limit holds at full typing speed (SU-NAME-06).
  2. Profile: the new-user guide opening does not take the cursor (PF-NAME-04, PF-NAME-04b).
  3. Negative: with nothing typed, the page still puts the cursor in the first field (SU-NAME-06c).
  4. The whole signup, profile and guide projects still pass, and the frontend type-checks and builds.
"""
import _verify_common as v

v.build_frontend()
v.e2e("signup", "browser: sign up, typing is never interrupted, first field still focused (signup.spec.ts)")
v.e2e("profile", "browser: profile, the guide never takes the cursor (profile.spec.ts)")
v.e2e("guide", "browser: the new-user guide still works (guide.spec.ts)")
v.done()
