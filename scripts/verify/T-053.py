"""T-053 The Overview hero shows days while every analysis is from the last 7 days.

Asserts, in a real browser against the real app (premium.spec.ts): on a fixed Monday, analyses from the weekend show as
"Analyses per day"; the other Overview and pull request checks of T-089 still pass; the frontend type-checks and builds.
Negative: with one analysis older than 7 days the hero shows weeks, so nothing is hidden.
"""
import _verify_common as v

v.build_frontend()
v.e2e("premium", "browser: days on a Monday, weeks once an analysis is older, T-089's screens unchanged (premium.spec.ts)")
v.e2e("analytics", "browser: the Overview analytics still pass (analytics.spec.ts)")
v.done()
