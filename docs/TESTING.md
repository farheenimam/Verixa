# Testing, Evals and Acceptance

## Verification protocol (required for every task)
1. /start-task passes the dependency gate.
2. Write scripts/verify/T-xxx.(py|sh|spec.ts). It must assert results, cover each acceptance criterion below, and include one negative case.
3. Run `python3 scripts/verify/run.py T-xxx`. It saves a log in docs/verification-logs/ and appends a row to docs/VERIFICATION.md with a SHA256 of the log.
4. Only PASS allows /finish-task. A later FAIL cancels an earlier PASS.
5. Manual-only checks use `--manual`, run by a human in a real terminal.

## CI (T-019)
`.github/workflows/ci.yml` runs on every pull request and every push to main: `ruff check .`, `mypy` (files listed in
mypy.ini), `python -m unittest discover -s tests -t .` (SQLite; tests/__init__.py blanks the .env provider keys and
model overrides so a local run matches CI), then `npm ci`, `npm run typecheck` and `npm run build` in frontend/.
Dev tools are pinned in requirements-dev.txt. Run the same commands locally before pushing.

## Tool per layer
| What | Tool |
|---|---|
| Rules, parsers, redaction, schemas | pytest |
| FastAPI endpoints, webhook (signed fixture payload) | pytest + httpx or curl |
| Database, migrations, pgvector | psql or pytest against docker db |
| Dashboard and the three gates | Playwright (`.spec.ts`), Playwright MCP to explore |
| Postman collection runner | Newman, check exit code and JSON report |
| Playwright runner against staging | run a known pass, known fail, and an undeployed endpoint |
| Agents | eval set (20-30 cases) + schema validity + retry cap behavior |
| GitHub / Jira | mocked first, then one real call on the test repo and test project, clean up after |
| Full loop | Playwright e2e on the demo repo + staging app |

## Test layers
- Unit (pytest, vitest): rules, parsers, redaction, schema validation
- Integration: webhook -> analysis, runner -> evidence, approval -> Jira (mocked and one real)
- Agent evals: 20-30 labeled cases per agent in tests/evals/<agent>/
- End to end: full loop on the demo repo and staging app

## Acceptance criteria per deliverable
| Deliverable | Accept when |
|---|---|
| D1 Connect + upload | Connecting repo creates webhook automatically; bad spec shows an error in preview before import |
| D2 Risk scoring | Label appears for a new PR; new-module PR scored by size; eval accuracy recorded |
| D3 Test run + gap drafting | One click runs UI + API; undeployed target is deployment_pending; timeout retried once; drafted test compiles |
| D4 Evidence | Screenshot, trace and logs visible per failed test |
| D5 Report + Jira | Ticket cites log lines, secrets removed, nothing filed without approval, Jira key stored |
| Loop | PR -> ticket works end to end in the demo |

## Eval log
Append results here (date, agent, model, n cases, accuracy, schema validity, latency, notes).

| Date | Agent | Model | Cases | Accuracy | Valid schema | Latency | Notes |
|---|---|---|---|---|---|---|---|
| 2026-12-13 | Analysis (rules) | none (rules decide the label, D-011) | 30 | 96.7% | n/a | < 1 s | T-052, after the label review (D-026): 29 right. Three of the four 2026-12-10 misses fixed in the rules (container files, password hashing, cross-site settings). The rules were changed after seeing these cases, so this is a regression score, not accuracy on unseen changes; 86.7% below is the honest first measurement. 1 known miss: lock file regenerated (Medium, want Low; errs on the safe side) |
| 2026-12-12 | Report (checks + ticket draft) | none (the checks and the evidence-only ticket are code; the report chain is asked first when keys exist) | 26 | 100% | n/a | < 1 s | T-075, tests/test_report_eval.py: 14 root cause answers a model could write, accepted or rejected exactly as labelled (unknown citations, screenshot- or trace-only claims, uncited claims, extra keys, other confidence words, over the cap); 12 real-bug bundles whose ticket has the right severity, expected and actual (Playwright and Postman assertions), cites the lines it must, and never shows a key or a planted instruction. Labels are a draft for the team. The model side (a real model's root cause judged supported) needs provider keys; T-071's live check covers one case |
| 2026-12-12 | Test drafting (gaps + template drafts) | none (rules find the gaps; the draft chain is asked first and the template is the fallback) | 25 | 96.0% | 100% (every draft compiled with tsc --strict or parsed) | ~3 s per ui draft (tsc) | T-051, tests/test_drafting_eval.py on the Fernway and Demo Shop libraries: right gaps (no missing, no extra), right kind, draft compiles, draft starts at the right page or endpoint. The first run (23/25) found a real defect, fixed: an area named twice gave two drafts. 1 known miss: a Fernway title's verb "returns" makes a new returns page look covered (word matching). Labels are a draft for the team. The model drafting path needs provider keys and is not in this row |
| 2026-12-10 | Test (rules) | none (rules decide; the classify model is asked only when no rule fits) | 26 | 96.2% | n/a | < 1 s | T-050, tests/test_test_agent_eval.py: 14 failure classifications (real_bug / timeout / left to the model) and 12 test selections on the real Fernway tests, 25 right. 1 known miss: a plan price change also runs the catalog sorting spec (one shared word, "price"). Labels are a draft for the team to confirm. The model side of classification needs provider keys and is not in this row |
| 2026-12-10 | Analysis (rules) | none (rules decide the label, D-011) | 30 | 86.7% | n/a | < 1 s | T-037, tests/test_risk_eval.py: 12 Low / 9 Medium / 9 High, 26 right. 4 known misses: lock file regenerated (Medium, want Low), container image change (Low, want Medium), password hashing helper and cross-site settings (Low, want High). Labels are a draft for the team to confirm. The model side (risk questions vote, impact review) needs provider keys and is not in this row |

## Safety checks to test explicitly
- Retry cap stops at limit and escalates
- deployment_pending never reaches Report Agent
- Secret fixtures never appear in output
- Disagreement between two judgment runs routes to human (T-039, tests/test_judgment.py)
