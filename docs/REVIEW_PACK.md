# Review pack

Parts 1 and 2 were reviewed on 2026-12-13 by Claude on Arisha's behalf (D-026). All 56 labels were kept. Claude also helped
write them, so this is not an independent review: a second person should still read them before the accuracy numbers are used
in public. The "Agree?" cells are left empty for that person. Part 3 is the one step that needs a person and Jira keys.

Notes from the review:
- A 503 counts as real_bug because every 5xx does (T-044). On a staging that restarts often it can be an outage instead.
- A regenerated lock file scores Medium, not Low. Kept as a known miss: it errs on the safe side.
- Password hashing, cross-site settings and container files scored too low. Fixed in T-052; the table shows the answers
  from after the fix.

## 1. T-037: Analysis eval labels (30 cases)
Question for each row: is "Label" what a careful QA reviewer would call this change? Judge the label, not the rules.
To change one, edit `CASES` in `tests/test_risk_eval.py`; if the misses change, update `KNOWN_MISSES` and the row in
`docs/TESTING.md` too.

| # | Pull request | Files | Past fixes | Label | Rules say | Agree? |
|---|---|---|---|---|---|---|
| 1 | typo in the README | `README.md`, 2 lines | 0 | Low | Low | |
| 2 | large documentation rewrite | `docs/page0.md` and 2 more, 300 lines | 0 | Low | Low | |
| 3 | a guide that mentions auth | `docs/auth-guide.md`, 50 lines | 0 | Low | Low | |
| 4 | new tests for login | `tests/test_login.py`, 40 lines | 0 | Low | Low | |
| 5 | spec that mentions password | `e2e/login.spec.ts`, 30 lines | 0 | Low | Low | |
| 6 | small style change | `src/ui/button.css`, 10 lines | 0 | Low | Low | |
| 7 | rename a helper | `src/utils/dates.py` and 1 more, 35 lines | 0 | Low | Low | |
| 8 | folder name only looks like auth | `src/authors/list.py`, 5 lines | 0 | Low | Low | |
| 9 | folder name only looks like token | `src/tokenizer/parse.py`, 5 lines | 0 | Low | Low | |
| 10 | one passing mention of a token | `src/utils/log.py`, 3 lines | 0 | Low | Low | |
| 11 | lock file regenerated | `package-lock.json`, 5000 lines | 0 | Low | Medium (**miss**) | |
| 12 | nothing changed | none | 0 | Low | Low | |
| 13 | a profile page | `src/user/profile.py`, 30 lines | 0 | Medium | Medium | |
| 14 | a config value | `src/config/settings.py`, 10 lines | 0 | Medium | Medium | |
| 15 | a database migration | `db/migrations/0042_add_index.sql`, 12 lines | 0 | Medium | Medium | |
| 16 | order status | `src/orders/status.py` and 1 more, 120 lines | 0 | Medium | Medium | |
| 17 | medium sized feature | `src/dashboard/file0.tsx` and 4 more, 150 lines | 0 | Medium | Medium | |
| 18 | new module with no history | `src/reports/file0.tsx` and 7 more, 440 lines | 0 | Medium | Medium | |
| 19 | small change in a module that breaks often | `src/search/rank.py`, 5 lines | 12 | Medium | Medium | |
| 20 | two files in a module with some bugs | `src/search/a.py` and 1 more, 50 lines | 5 | Medium | Medium | |
| 21 | container image change | `Dockerfile`, 5 lines | 0 | Medium | Medium (Low before T-052) | |
| 22 | one line in login | `src/auth/login.py`, 1 line | 0 | High | High | |
| 23 | payment tax | `src/payments/tax.py`, 10 lines | 0 | High | High | |
| 24 | checkout flow | `src/checkout/cart.py` and 1 more, 90 lines | 0 | High | High | |
| 25 | roles and permissions | `src/rbac/roles.py`, 20 lines | 0 | High | High | |
| 26 | helper that handles passwords and tokens | `src/utils/helpers.py`, 8 lines | 0 | High | High | |
| 27 | huge change | `src/ui/file0.tsx` and 11 more, 600 lines | 0 | High | High | |
| 28 | medium change in a module that breaks often | `src/search/file0.py` and 4 more, 200 lines | 12 | High | High | |
| 29 | password hashing helper | `src/lib/hash.py`, 20 lines | 0 | High | High (Low before T-052) | |
| 30 | cross-site settings | `src/middleware/cors.py`, 15 lines | 0 | High | High (Low before T-052) | |

Reviewed by: Claude for Arisha, 2026-12-13. Second reader: ____________  Date: ____________

## 2. T-050: Test Agent eval labels (26 cases)
To change one, edit `CLASSIFY` or `SELECT` in `tests/test_test_agent_eval.py`, with the same follow-up as above.

### Failure classification
"model" means no rule should decide, so it goes to the model or a person.

| # | Failure | Evidence | Label | Rules say | Agree? |
|---|---|---|---|---|---|
| 1 | checkout answers 500 | Error: expect(page).toHaveURL failed; POST http://s/checkout answered 500 | real_bug | real_bug | |
| 2 | uncaught TypeError on the page | Error: expect(locator).toBeVisible() failed; TypeError: x is undefined | real_bug | real_bug | |
| 3 | the test ran out of time | Test timeout of 30000ms exceeded. | timeout | timeout | |
| 4 | a click waited past its limit | locator.click: Timeout 5000ms exceeded. | timeout | timeout | |
| 5 | wrong total on the page | Error: expect(locator).toHaveText(expected) failed Expected: "$80.10" Received: "$71.20" | real_bug | real_bug | |
| 6 | API status check failed | status 200: AssertionError: expected response to have status code 200 but got 404 | real_bug | real_bug | |
| 7 | staging did not answer in time | page.goto: net::ERR_TIMED_OUT at http://s/ | timeout | timeout | |
| 8 | service unavailable | Error: expect(locator).toBeVisible() failed; GET http://s/api/cart answered 503 | real_bug | real_bug | |
| 9 | a 500 during a timed-out test | Test timeout of 30000ms exceeded.; POST http://s/pay answered 500 | real_bug | real_bug | |
| 10 | the browser could not start | browserType.launch: Executable doesn't exist at C:\ms-playwright\chromium | model | model | |
| 11 | the page was closed under the test | locator.fill: Target page, context or browser has been closed | model | model | |
| 12 | staging refused the connection | request error ECONNREFUSED: connect ECONNREFUSED 127.0.0.1:8040 | model | model | |
| 13 | console error and a failed assertion | Error: expect(locator).toHaveCount(expected) failed; error: Failed to load resource | real_bug | real_bug | |
| 14 | a JSON field had the wrong value | one order: AssertionError: expected [] to have a length of 1 but got 0 | real_bug | real_bug | |

### Test selection

| # | Change | Risk | Must run | Must not run | Code's answer | Agree? |
|---|---|---|---|---|---|---|
| 1 | High risk login change | High | whole library | - | right | |
| 2 | checkout shipping change | Medium | checkout | auth, catalog | right | |
| 3 | coupon rules in the cart | Low | cart | auth | right | |
| 4 | search ranking | Low | catalog | auth, checkout | right | |
| 5 | remember me on login | Medium | auth | cart, catalog | right | |
| 6 | a README typo | Low | whole library | - | right | |
| 7 | star rating rounding | Low | product | auth | right | |
| 8 | order history | Medium | API collection, account | catalog | right | |
| 9 | team plan price | Low | account | catalog | **miss**: ran catalog.spec.ts | |
| 10 | newsletter sign up | Medium | landing | checkout | right | |
| 11 | analysis failed | none | whole library | - | right | |
| 12 | quantity above stock | Low | cart, product | auth | right | |

Reviewed by: Claude for Arisha, 2026-12-13. Second reader: ____________  Date: ____________

After changing a label, run the proof again:

    python scripts/verify/run.py T-037
    python scripts/verify/run.py T-050

## 3. T-073: one real Jira filing
1. In `.env`, fill `JIRA_BASE_URL` (https://<site>.atlassian.net), `JIRA_EMAIL` and `JIRA_API_TOKEN`
   (id.atlassian.com > Security > API tokens). Never commit `.env`. Linking Jira in Integrations works instead, but
   needs the `ATLASSIAN_CLIENT_*` values.
2. Start Verixa and staging with `start.bat`, sign in, and make sure the connected project has a Jira project key.
3. Run a pull request's tests against a staging app with a known bug switched on (see `staging/README.md`).
4. Test Runs > Tickets: draft the ticket, check that it shows no secret and that each claim cites a log line, approve it.
5. Open the issue in Jira. Check title, description, log block and label `verixa`, and that only one issue was created.
6. Negative check: draft another ticket, reject it, and confirm that nothing reaches Jira.
7. In a real terminal, the person who did it runs this with the real key:

       python scripts/verify/run.py T-073 --manual --by <name> --note "filed <KEY> from Verixa, seen in Jira"
