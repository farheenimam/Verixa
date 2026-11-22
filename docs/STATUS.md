# Project Status

Last updated: 2026-11-14 by: Farheen (via Claude)
Version: v0.0 (FYP-1 in progress). **v1.0 = FYP-1 COMPLETE.** Check with /version.
Phase: D1 built, D2 risk scoring built and consolidated. Next: a verification run with real
credentials, then the T-037 eval set.

## State legend
- NOT STARTED
- IN PROGRESS
- BUILT, UNVERIFIED : code exists, not yet run end to end
- WORKING : verified by scripts/verify/run.py with a PASS row in docs/VERIFICATION.md. Record date and command.
- BROKEN : was working or built, now failing. Add note.

## Consolidation, 2026-11-02

D1 and the completed part of D2 now live as one working application in the **`mid/`** folder,
outside this repository. The two source folders (`official_ui-main`, `multi-agents`) were treated
as read-only and are byte-identical to before the merge (SHA256 over 87 and 40 files).

Nothing is marked WORKING below, because **WORKING needs a PASS row in docs/VERIFICATION.md** and
no verification script has been run for any of this work. "BUILT, UNVERIFIED" here is stronger than
usual: the code exists, has 190 passing tests of its own, and has been exercised live against the
shared Neon database, the real GitHub API and a real model — it simply has not been through
`scripts/verify/run.py`. Writing `scripts/verify/T-0xx.py` for T-030 to T-033 and T-035 is the next
step, and most of the assertions can be lifted from `mid/tests/` and `mid/scripts/live_check.py`.

Live checks run on 2026-11-02 from `mid/`:
- `python -m unittest tests.*` — 190 passed (SQLite)
- `python -m scripts.check_database` — all checks passed on the shared Neon database; the Test
  Agent's 8 runs / 195 results / 3 drafts fingerprinted unchanged
- `python scripts/live_check.py` — 20/20 passed: signed webhook -> Analysis Agent -> Neon ->
  dashboard API, then cleaned up. Wrong signature refused with 401 before any processing
- a live analysis of `psf/requests#6500`: rules scored it Medium (5) using 21 real bug-fix commits
  found in the touched module, and `groq/openai/gpt-oss-20b` wrote the reasoning and five test
  areas, accepted by the Manager on attempt 1

## Feature status (FYP-I)
| Feature | State | Tasks | Last verified | Verify with | Notes |
|---|---|---|---|---|---|
| Repo layout + mid import | WORKING | T-010 | 2026-11-14 | `python3 scripts/verify/run.py T-010` | 169 mid files byte-identical, 455 tests pass, frontend builds. Branch protection dropped (D-008) |
| Database: Neon PostgreSQL 18 + pgvector | WORKING | T-011 | 2026-11-14 | `python3 scripts/verify/run.py T-011` | New empty Neon project from .env, SSL required, pgvector enabled (D-009). Tables come in T-012 |
| Schema + migrations: mid's 8 tables on Neon | WORKING | T-012 | 2026-11-14 | `python3 scripts/verify/run.py T-012` | Alembic baseline 0001, live schema matches the models, real-app check (sign-up to delete) passes on Neon |
| API scaffold + /health + config | WORKING | T-013 | 2026-11-14 | `python3 scripts/verify/run.py T-013` | Real server answers /health (200, 503 when the DB is down), weak SECRET_KEY refused, API routes need a session |
| Agent session state in PostgreSQL (ADK) | WORKING | T-016 | 2026-11-14 | `python3 scripts/verify/run.py T-016` | DatabaseSessionService on Neon via asyncpg; state survives a restart; hello smoke agent; real Manager + Analysis agents run through it |
| ADK with Groq + OpenRouter (LiteLLM) | WORKING | T-017 | 2026-11-14 | `python3 scripts/verify/run.py T-017` | Live calls through the ADK Runner on both providers; fallback chain skips failing models. Two OpenRouter chain models are gone (Known issues) |
| Environment (DB, API, CI) | IN PROGRESS | T-014..T-019 | | | FastAPI and the schema are built. No Alembic migrations, no CI, ADK session state is in memory not Postgres |
| GitHub PR diff fetch | WORKING | T-030 | 2026-11-14 | `python3 scripts/verify/run.py T-030` | Live: 1-file and 137-file public PRs fetched complete across pages; files without a patch still scored; 404/401 raised |
| Analysis Agent: rule-based risk score | WORKING | T-031 | 2026-11-14 | `python3 scripts/verify/run.py T-031` | End to end on the real server: signed PR webhook -> rule label (equal to the rules alone) + live Groq explanation approved by the Manager; no keys -> same label, 3 attempts, needs human review |
| Module defect history | WORKING | T-032 | 2026-11-14 | `python3 scripts/verify/run.py T-032` | Live: fix commits on the folder (paged, up to 1000) + bug issues; unsafe module names refused (search injection); unknown when lookups fail |
| New-module size-based scoring | WORKING | T-033 | 2026-11-14 | `python3 scripts/verify/run.py T-033` | A module whose files are all new skips history lookups and is scored by size (Low/Medium/High by files + lines); basis and a factor say so |
| Risk questions + majority vote of 3 | WORKING | T-034 | 2026-11-14 | `python3 scripts/verify/run.py T-034` | 4 yes/no questions, strict schema, 3 answers per commit (cached across Manager retries); a yes majority only raises the label (D-011). Live: removed admin check -> High |
| Run Now (gate 1) | WORKING | T-046 | 2026-11-21 | `python3 scripts/verify/run.py T-046` | A Run Now button under each analysed pull request (Pull Requests page) is the only thing that starts tests. The press is written to approvals (who, which commit) before anything runs; the Test Library's Playwright specs (deployment check, classification, timeout retry) and Postman collection then run on STAGING_BASE_URL in the background, are saved linked to the press and bundled for the Report Agent. The pull request's ADK session waits at awaiting_run after the analysis and moves to running, then results_ready or failed (D-022). The button shows Running, then passed, failed, real bugs, deployment pending and skipped |
| Analysis speed, Overview status, stage signs | WORKING | T-083 | 2026-11-21 | `python3 scripts/verify/run.py T-083` | The agents load in a background thread at start and off the event loop (the first analysis no longer freezes the server and its live socket); the ADK session store on Neon reuses pooled connections (about 0.8 s instead of 2.5 s per read or write). The step log is on the Pull Requests page only; each Overview row says what its analysis is doing, or why it needs review or failed. Stages: grey dash for skipped, red cross with the message for a step that went wrong (D-016). A skipped stage (no defect history) has no connector line into it or out of it, so no green line touches it |
| Overview analytics | WORKING | T-084 | 2026-11-22 | `python3 scripts/verify/run.py T-084` | One endpoint, GET /api/analysis/overview?days=7, 30 or 90, from saved analyses only (no GitHub or model call), scoped to the account's connected repository. Status (analyses, success rate = scored of finished, median duration), risk trend per UTC day, risk by developer with sort, filter and click-through to the pull request, module risk, file risk (only commits whose files were read for the Dependency graph), score distribution, High-risk leaderboard. Each pull request counts once at its latest analysis of the period (one still running or failed is left out of those sections); bad saved values are skipped. Reads every row of the project (fine at FYP size; shortcut noted in code). No test execution analytics yet |
| Code-impact evidence + impact review | WORKING | T-088 | 2026-11-21 | `python3 scripts/verify/run.py T-088` | Each changed file is read before and after the change: a file that stops parsing (Python, JSON, JavaScript via node --check, HTML tag balance), a removed id, function or class that other files still use, or a deleted file still pointed to gives a minimum label with the file and line cited. A model impact review (3 answers, middle one counts, strict schema) sees the diff plus the dependent lines and can only raise the label (D-019); low confidence raises at most to Medium and says Uncertain. Files that could not be read are reported as "incomplete", never as safe. Live on FoodLife: #9, #8, #7, #5, #2 Low -> High; README-only #3 stays Low. Not covered: direct pushes to main (only pull requests are analysed), defect history for root files |
| Manager Agent: validation, retry cap, escalation | WORKING | T-035, T-039 | 2026-11-22 | `python3 scripts/verify/run.py T-035`, `python3 scripts/verify/run.py T-039` | Real Manager loop: pydantic answer schema + content checks, feedback reaches the prompt, cap 3 then human review, unreadable PR not retried. Judgment check (T-039, D-024): an answer that passes asks a model twice if the reasoning is supported by the diff; both no -> retry with feedback, a split -> human review with the answer kept, no usable answer never blocks |
| PR and risk dashboard (charts + history) | WORKING | T-036 | 2026-11-14 | `python3 scripts/verify/run.py T-036` | Risk distribution and status donuts, analyses per day (hover + table), issues by type, per-PR history; real API data only; browser-tested with the 33 existing Risk screen tests |
| Dependency graph + live runs and logs | WORKING | T-038 | 2026-11-15 | `python3 scripts/verify/run.py T-038` | Risk Analysis tabs: black-canvas file graph (per-file risk, imports, search, focus, Hide Low) read from GitHub on request; live stage stepper, run log with filters, checks, decision; past runs from the trace log. Not built: minimap, group-by-folder toggle |
| Saved analysis artifacts (D-013) | WORKING | T-094 | 2026-11-15 | `python3 scripts/verify/run.py T-094` | Graph files read from GitHub once per analysed commit (pr_file_snapshots); every run step saved in agent_steps; Risk feed index; agents' in-memory caches capped at 256. Migration 0003 applied on Neon. No Redis/GraphQL (D-013) |
| CI: lint, type check, tests | WORKING | T-019 | 2026-11-15 | `python3 scripts/verify/run.py T-019` | GitHub Actions on every PR and push to main: ruff, mypy (agents, backend), 470 unit tests on SQLite with .env keys blanked, frontend tsc + build. 66 mypy errors fixed. GitHub Actions green from 110a9ad (the first run failed: tests need the built frontend) |
| Risk Analysis dashboard layout | WORKING | T-095 | 2026-11-15 | `python3 scripts/verify/run.py T-095` | View tabs in a sticky pill bar at the top of the Risk page (arrow keys, Home/End); overview as cards: KPIs, Analyse, live runs, charts, PR table. Verixa header, rail and palette unchanged; numbers from the saved feed only. Fixed: donut charts were shrunk to 16px by the global icon rule |
| Pull Requests section, saved authors, tab cache | WORKING | T-096 | 2026-11-15 | `python3 scripts/verify/run.py T-096` | Pull requests view first: every repo PR with its author (pull_requests, migration 0004 on Neon), search, expand, Refresh from GitHub (list re-read only when older than 5 min). Central 3D processing view with the real agent steps while a PR is analysed (comes back after a reload). Views stay mounted and the graph, log, feed and list are cached in the tab: no refetch on switch or reload. Multi-line test names and Tests chips wrap. Card entry transitions. Authors shown as initials (no GitHub images) |
| UI consistency and Analyses per day | WORKING | T-097 | 2026-11-15 | `python3 scripts/verify/run.py T-097` | Dashboard uses the landing page wording (Pull Requests, Pull request / Risk / Status, Agent activity). One card surface in frontend/src/shared/cards.css for the landing page and the dashboard, with layered 3D depth in light and dark. Analyses per day is its own full-width section (grouped bars, gridlines); View as table expands it into the full table with day and week totals, animated open and closed (off with reduced motion) |
| Failure classification | WORKING | T-044 | 2026-11-20 | `python3 scripts/verify/run.py T-044` | backend/failure_classifier.py classifies each failed test: rules first (a 5xx response or a page error is real_bug, a timed-out wait is timeout, a failed expect() is real_bug), the note citing the evidence line; only what no rule decides goes to the classify model chain with secrets hidden, its answer schema-checked (real_bug or timeout) and asked again up to 3 times; with no usable answer the test stays unclassified for human review. deployment_pending is kept as it is. Not yet called by a run (T-046) |
| Timeout retry once | WORKING | T-045 | 2026-11-21 | `python3 scripts/verify/run.py T-045` | backend/timeout_retry.py: a test classified timeout is run once more (only its spec files, evidence under retry/1/ in the same run folder, the first try kept with its own evidence). Passes the second time -> passed with a note, never a failure; times out again -> real_bug (D-020); fails another way -> classified by the rules. Never a third run. Not yet called by a run (T-046) |
| Newman runner | WORKING | T-042 | 2026-11-21 | `python3 scripts/verify/run.py T-042` | backend/newman_runner.py runs a Postman collection with Newman 6.2.1 (tests/e2e) against staging only, {{baseUrl}} set to the staging address, a time limit per request and per run. Each request is one result in the same run object as Playwright, so the T-044 rules classify it (5xx -> real_bug server_error, failed pm.test -> real_bug assertion, request timeout -> timeout). Evidence: one JSON per request (status, time, headers, first 4000 body characters) with auth and cookie headers and secrets hidden. Not yet: deployment_pending and the timeout retry for API runs, Run Now (T-046) |
| Evidence capture | WORKING | T-060 | 2026-11-21 | `python3 scripts/verify/run.py T-060` | Every Playwright test keeps screenshots (after each page and at the end), a trace, a console log (all messages, page errors, navigations) and a network log (every request: method, URL, type, status, time; up to 500) in its run folder; each Newman request keeps its request/response file. run.evidence() lists (test, kind, path) for kinds screenshot, trace, console, network, only for files that exist inside the run folder. Evidence on disk is raw: secrets are removed before a model or a ticket sees it (T-064, T-070). Not yet stored in the database (T-061) or shown (T-062) |
| Test runs and evidence in the database | WORKING | T-061 | 2026-11-21 | `python3 scripts/verify/run.py T-061` | Migration 0006 (applied on Neon 2026-11-21, approved by Farheen) adds test_runs, test_results and evidence. backend/run_store.py save_run writes a Playwright or Newman run with one row per test and one per evidence file (paths only, inside the run folder); saving again after classification or the retry replaces the rows; load_run reads it back. Not yet called by a run (T-046) or shown (T-062) |
| Evidence bundles for the Report Agent | WORKING | T-064 | 2026-11-21 | `python3 scripts/verify/run.py T-064` | backend/evidence_bundle.py builds one FailureBundle (pydantic, strict) per real_bug result of a saved run, never for passing, deployment_pending, timeout or unclassified tests: the error, console errors and page errors, failed requests and the last 5 before the failure (Newman: status, failed assertions, body), at most 40 lines of 300 characters, each with a reference such as network:4 for ticket citations; screenshot and trace as artifact paths; secrets removed and counted. Saved as report-input.json in the run folder. Checked end to end: staging run -> deployment check -> classification -> retry -> database -> bundles. The Report Agent itself is T-071 |
| deployment_pending check | WORKING | T-043 | 2026-11-19 | `python3 scripts/verify/run.py T-043` | backend/deployment_check.py asks staging which commit it runs (GET /api/version). Staging on another commit than the PR head: nothing runs and every test is reported deployment_pending (skipped, never a failure). On the PR head: failures stay failures. Staging that does not say: a failed test whose last page answered 404 is deployment_pending; any other failure stays one |
| Playwright runner | WORKING | T-041 | 2026-11-19 | `python3 scripts/verify/run.py T-041` | backend/playwright_runner.py runs TypeScript specs against staging in a subprocess with a time limit (whole process tree stopped), in an isolated folder with its own config and a bare environment; refuses production-looking addresses and specs that fail the Test Library checks. Per test: status, error and stack, pages reached with a screenshot after each, console errors, page errors, failed requests and 4xx/5xx answers, end screenshot, trace and a JSON log, under data/evidence/staging/<run id>/ with result.json. Optional shown (headed) browser. Not yet saved to the database or started from the dashboard (T-046) |
| Demo Shop staging app and test repo | WORKING | T-018 | 2026-11-19 | `python3 scripts/verify/run.py T-018` | A local staging app (staging/, port 8030, D-017) with pages and an API, /api/version reporting its commit, and switchable known bugs; 7 Playwright navigation and checkout specs and an 8-request Postman collection that pass Verixa's Test Library checks, pass on the clean shop and catch the switched-on bugs |
| Test Runs: results, evidence and Run Now steps | WORKING | T-062 | 2026-11-21 | `python3 scripts/verify/run.py T-062` | A Test Runs page (rail, #tests) on the Risk Analysis template: its tab bar, page head, stat tiles, cards and rows. Test runs: Run Now by number and every press with its counts. Results and evidence: failures first, each with its error, screenshots, console and network logs (secrets hidden) and a trace download; deployment pending kept apart. Run steps: what the run is doing, in words, while it runs (kept in memory, D-022). Evidence is served only to the run's account, only files saved as its evidence, never outside its folder |
| Trace Viewer | WORKING | T-063 | 2026-11-21 | `python3 scripts/verify/run.py T-063` | Open trace (not redacted) on a failed test of Test Runs opens Playwright's Trace Viewer in a new tab, served by Verixa at /trace-viewer/ from the installed playwright-core and fed by the owner-only evidence route. Its pages may frame each other (SAMEORIGIN, own CSP); the rest of the app still refuses frames. Snapshots show the recorded page without running its scripts, handlers, javascript: links, srcdoc frames or meta refresh; a remote trace is never fetched. Same origin as the session: trusted specs only (D-023) |
| Defect history and branch-based Pull Requests | WORKING | T-099 | 2026-11-16 | `python3 scripts/verify/run.py T-099` | The Defect history stage shows "No defect history", "N past defects" or "History unknown" from the saved result, apart from the run status; a finished run never shows a stage as waiting, and a new module or root change now logs its history step. Each pull request's source and target branch is saved in Neon (migration 0005) and shown as source → target; the Branch select filters through GET /api/analysis/repo-pulls?branch= (D-015) |
| Glass tab indicator, compact Live runs and logs | WORKING | T-098 | 2026-11-15 | `python3 scripts/verify/run.py T-098` | The selected Risk view tab has a translucent frosted accent indicator that glides between tabs (keyboard too, none with reduced motion). Live runs and logs: log beside its checks at one height (the log keeps its room while a run streams in), result beside tests; the whole view fits 1440x900. Fixed: the run status dot was pinned to the card corner by the change list .dot rule |
| Webhook receiver + signature check | WORKING | T-022 | 2026-11-14 | `python3 scripts/verify/run.py T-022` | Real server on Neon: signed deliveries accepted, unsigned/wrong/tampered refused 401, bad bodies 400, unconnected repos start no analysis. No body size cap yet (put one at the proxy) |
| D1 Connect GitHub + Jira, webhook | BUILT, UNVERIFIED | T-020..T-022 | 2026-11-02 live | mid: scripts/live_check.py | Signature check verified live. OAuth client credentials missing, so real webhook creation and GitHub/Atlassian sign-in are untested |
| D1 Upload + Test Library | BUILT, UNVERIFIED | T-023..T-025 | 2026-11-02 live | mid: -m scripts.check_database | Strict checks, live preview, create/update/conflict/delete all verified on real PostgreSQL |
| D1 Accounts + 2FA | BUILT, UNVERIFIED | (not in backlog) | 2026-11-02 live | mid: -m scripts.check_database | Email/password sign-in, password rotation, authenticator enrolment with an encrypted secret and 10 hashed recovery codes, cascading delete. GitHub sign-in untested (no OAuth app) |
| LLM router + fallback + model_calls | WORKING | T-026 | 2026-11-14 | `python3 scripts/verify/run.py T-026` | Chains in backend/llm/config.yaml (D-010), live fallback verified, one model_calls row per attempt (tokens, latency, errors masked) |
| D2 Analysis Agent (risk) | BUILT, UNVERIFIED | T-030..T-037 | 2026-11-02 live | mid: scripts/live_check.py | T-030..T-033 built and verified live against real GitHub. T-034 and T-037 not implemented. T-036 still Arisha's |
| Manager Agent (built in wk 5-6) | BUILT, UNVERIFIED | T-035 | 2026-11-02 live | mid: tests/test_analysis_integration.py | Validation, feedback retry, cap at 3, escalation asserted end to end; a live run was accepted on attempt 1 |
| D3 Test selection | NOT STARTED | T-040 | | | |
| D3 Runners (Playwright, Newman) | IN PROGRESS | T-041, T-042 | 2026-11-19 | | Playwright runner done (T-041, row above); Newman runner (T-042) waits for approval of the newman dependency |
| D3 Failure classification | WORKING | T-043..T-045 | 2026-11-21 | `python3 scripts/verify/run.py T-045` | deployment_pending, rules-first classification and the timeout retry are each verified; not yet wired into Run Now (T-046) |
| D3 One-click run (gate 1) | NOT STARTED | T-046 | | | |
| D3 Coverage gap drafting + gate 2 | NOT STARTED | T-047..T-049 | | | |
| D4 Evidence capture + view | WORKING | T-060..T-064 | 2026-11-21 | | Capture (T-060), storage (T-061), results screen (T-062), Trace Viewer (T-063) and Report bundles (T-064) done |
| Redaction (built in wk 12-13) | WORKING | T-070, T-076 | 2026-11-22 | `python3 scripts/verify/run.py T-070`, `python3 scripts/verify/run.py T-076` | agents/redact.py: hide_secrets finds API keys of 14 providers, bearer, basic and token auth, cookies, session ids, secrets in web addresses, JWTs, private keys, connection strings and passwords; since T-076 also unquoted YAML/.env passwords (export, set and list lines, Windows line ends; not paths or hash fields), psql --password and mysql -p (quoted too), Slack, Discord and Teams webhooks, URL passwords holding an @, and keys disguised with a zero-width space, a JSON escape or URL encoding (undone before matching; only key characters are decoded, so cleaned JSON logs stay JSON). hide_personal finds emails, international phone numbers and Luhn-valid card numbers; redact does both for every model call and the Report Agent's bundles, and counts only secrets. Linear on 1 MB logs, under 1.5 s per MB on the worst adversarial input (name patterns run only when a name such as password or token is in the text; digit lookaheads bounded). Each real bug's console and network log gets a whole cleaned copy (<file>.redacted). Known gaps: a secret with no known format and no telling name, base64-wrapped keys, local phone formats and CNICs |
| D5 Report Agent | NOT STARTED | T-071, T-072 | | | |
| D5 Jira filing + gate 3 | NOT STARTED | T-073, T-074 | | | |
| Full loop PR -> ticket | NOT STARTED | T-080 | | | |

## Components health
| Component | State | Notes |
|---|---|---|
| PostgreSQL + pgvector | BUILT, UNVERIFIED | Shared Neon database, connected to and exercised live. Holds 3 users, 1 project, and the Test Agent's 8 runs / 195 results / 3 drafts. `risk_assessments` created, additive, empty. Still no Alembic migrations |
| FastAPI backend | BUILT, UNVERIFIED | Boots, serves the API and the built frontend, 401 on protected routes, 401 on an unsigned webhook |
| React dashboard | BUILT, UNVERIFIED | Integrations, Test Library, Security and the new Risk Analysis screen. typecheck and build clean. Not yet driven by Playwright |
| Risk Analysis screen | BUILT, UNVERIFIED | New in `mid/`. Renders real stored agent output; no hardcoded risk values. The API behind it is verified live; the rendering itself has no UI test yet |
| GitHub webhook | BUILT, UNVERIFIED | Signature verified first (wrong signature -> 401 before processing, verified live), 202 immediately, analysis in a background task, repeat deliveries filtered by (project, PR, head sha) |
| Jira connection | BUILT, UNVERIFIED | OAuth and project listing in code. Client credentials missing, so never exercised for real |
| Analysis Agent | BUILT, UNVERIFIED | Rule-based label verified by 24 unit tests and one live run on a real pull request. The model step ran live on Groq and was accepted on attempt 1 |
| Playwright runner | NOT STARTED | |
| Newman runner | NOT STARTED | |
| Groq / OpenRouter / Gemini keys | BUILT, UNVERIFIED | Groq and OpenRouter keys are configured in `mid/.env` and a live Groq call succeeded. Free-tier limits still unchecked (INTEGRATIONS.md). Gemini deliberately unset |
| GitHub / Atlassian OAuth apps | WORKING | GitHub OAuth App (T-014, manual PASS by Farheen 2026-11-21) and Jira Cloud project with API token (T-015, manual PASS 2026-11-14); Farheen tested both connections |

## Progress counts
Run /status to compute from BACKLOG.md.
DONE and verified: T-001, T-002, T-010, T-011, T-012, T-013, T-016, T-017, T-022, T-026, T-030, T-031, T-032, T-033, T-034, T-035, T-019, T-036, T-038, T-094, T-095, T-096, T-097, T-098, T-099, T-018, T-041, T-043 (2026-11-14/19, `python3 scripts/verify/run.py T-xxx`). Thirteen are IN REVIEW
(code exists in mid, awaiting /verify and /finish-task); the rest are TODO.

## Known issues
- Uploaded Playwright specs are not sandboxed yet (D-018): they run as the server's user with a bare environment, but could still read files on this machine. Run only trusted specs until the runner moves into a container or a separate user (PRODUCTION_PLAN P2). Specs can also open absolute addresses; only the base address is checked as staging.
- Run evidence (traces, console text, request URLs, verixa-log.json) is kept raw in data/evidence. Since T-070 a model or ticket gets only redacted text (bundles, <file>.redacted copies of real bugs' logs); traces and screenshots cannot be redacted and must not be attached as they are.
- PLAYWRIGHT_NODE_MODULES (optional, T-041) is not in .env.example yet: Claude is not allowed to read that file. Add a commented line: where @playwright/test is installed, default tests/e2e/node_modules.
- Done (2026-11-15): the T-010 full re-run after T-036 and T-038 passed.
- Open (T-031, 2026-11-14): reading a public PR with a stored GitHub token returned 401, anonymous reads work. Likely an expired GITHUB_TOKEN in .env or gh login; the app falls back to GITHUB_TOKEN when an account has no linked token. Farheen to check (Claude may not inspect credentials).
- Open (T-031 review): the Manager validates agent output with dict checks, not pydantic models (CLAUDE.md convention), carried over from mid.
- Open (T-030 review, 2026-11-14): GitHub fetch has no retry on 403/429 rate limits and no overall deadline (up to 31 calls of 20 s); a truncated (3000-file) diff is not flagged. Agent I/O for fetch_pr and score_pr is plain dicts, not pydantic (CLAUDE.md convention), carried over from mid. The GitHub client lives in agents/github_client.py, not backend/integrations/.
- Open (found 2026-11-14 in T-017): OpenRouter removed two models in our chains, `qwen/qwen3-8b` (analysis, select,
  classify) and `deepseek/deepseek-v4` (draft). Calls to them fail and the chain moves on to the next model, so Groq
  answers. No OpenRouter replacement is free any more. Farheen will choose replacements later (candidates priced on
  2026-11-14: qwen/qwen3-14b, deepseek/deepseek-v4-flash). Record the choice in DECISIONS.md and config.yaml (T-026).
- Fixed 2026-11-14: `*.log` in .gitignore meant no verification log was ever kept, so every PASS
  row was invalid and the whole backlog was blocked. T-001 re-verified by hand, T-002 re-run (D-006).
- The GitHub and Atlassian OAuth client credentials are missing, so the one-login flow and
  automatic webhook creation cannot be exercised. Everything else in D1 is verified live.
- The existing account's GitHub/Atlassian token and two-step secret were encrypted with the
  original official_ui-main SECRET_KEY and TOTP_ENCRYPTION_KEY, which were never committed. With
  the newly generated keys in `mid/.env` that account must re-link and re-enrol. No data is lost,
  only unreadable. Needs a DECISIONS.md entry.
- No Alembic migrations (T-012). `risk_assessments` references `projects`, so from now on dropping
  the app tables requires dropping the agent table first.
- ADK session state is in memory, so a crash loses an in-flight analysis (T-016).
- `/api/analysis/analyse` runs the agent inline and holds the request open for the length of the
  model chain.

## Open questions
- Final model choice per agent (T-090): a Groq key works; needs the T-037 eval set first
- Staging app and test repo (T-018): the local Demo Shop for now (D-017); a hosted copy and its own GitHub repo still to approve
- Confirm three human gates with supervisor (T-092)
- T-036: does Arisha's dashboard design replace the Risk Analysis screen built in `mid/`, or build
  on it?
