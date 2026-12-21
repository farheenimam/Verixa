# Decision Log

## Template
### D-XXX Title (date)
- Context:
- Options:
- Decision:
- Consequences:
- Owner:

### D-001 Config-driven model router, models undecided (2026-10-04)
- Context: free tiers change often, proposal names Gemini + Groq, priority table prefers Groq/OpenRouter.
- Options: hardcode one model; config-driven router with eval-based ordering.
- Decision: router with config.yaml, final order decided after evals.
- Consequences: need eval sets early, need ADK non-Gemini wrapper (T-017).
- Owner: Farheen

### D-002 Three human gates instead of two (2026-10-04)
- Context: proposal text names run and filing gates, proposal diagram also shows test-case approval.
- Decision: implement three gates. Confirm with supervisor.
- Consequences: approvals table has gate column; extra UI step after drafting.
- Owner: Both

### D-003 Dependency gate and mandatory verification (2026-10-04)
- Context: with two people and Kiro, status drifts and work gets built on unfinished parts.
- Decision: a hook blocks code edits unless the active task's dependencies are DONE and verified. DONE needs a PASS written by scripts/verify/run.py. Hooks, runner and verification files are protected from Kiro edits.
- Consequences: slower starts, fewer integration surprises. Bash-based writes are not blocked by the hook, so the rule in KIRO.md and code review cover that gap.
- Owner: Both

### D-004 Version tracking, v1.0 = FYP-1 complete (2026-10-04)
- Context: we need an unambiguous point where FYP-1 is finished and FYP-2 may start.
- Decision: v1.0 is reached only when every FYP-1 task (except recurring T-093) is DONE and verified. FYP-2 tasks are locked by the gate until then. Kiro announces it in bold capitals: FYP-1 IS COMPLETED. NOW FYP-2.
- Consequences: FYP-2 cannot start early even if FYP-1 has leftover small tasks. Close or re-scope them before the demo.
- Owner: Both

### D-005 Manager retry cap is 3 (2026-11-14)
- Context: KIRO.md said default 2, the built Manager in mid uses MAX_ATTEMPTS = 3.
- Decision: keep 3 attempts, then escalate to human review. KIRO.md updated to match.
- Consequences: one extra model call in the worst case before escalation.
- Owner: Farheen

### D-006 Backlog cleanup and work order after the mid consolidation (2026-11-14)
- Context: T-011, T-012, T-016 and T-026 were IN PROGRESS from the mid consolidation while T-002 was also open, breaking "one active task per person". Their code is partial (see BACKLOG consolidation notes).
- Decision: set them back to TODO; the partial code in mid is reused when each task is started in order. Farheen instructed Kiro to work through FYP-1 tasks in numbering order for both people, including Arisha-led tasks (starting with T-010, importing mid without .md files). Ownership in CONTRIBUTIONS.md is unchanged; the owner reviews the work.
- Consequences: Arisha must review the Arisha-led tasks Kiro completes (superseded for now by D-007). Root cause found: `*.log` in .gitignore meant no verification log was ever kept, so every PASS was invalid; fixed with a .gitignore exception and .gitattributes `-text`.
- Owner: Farheen

### D-007 Farheen covers both roles; direct pushes to main for now (2026-11-14)
- Context: Farheen is doing Arisha's tasks as well. The repo is now public.
- Decision: until Farheen says otherwise, finished task branches are pushed straight to main without a second reviewer. The /review step (code-reviewer agent) still runs before each finish.
- Consequences: no human second review for now; Arisha should read the merged history when she returns. Branch protection: see D-008.
- Owner: Farheen

### D-008 Branch protection removed from T-010 (2026-11-14)
- Context: T-010 asked for branch protection on main. While the repo was private GitHub would not enforce it on the free plan. After making it public, three rulesets were created but none took effect ("main" active with no target branch, "main1" and "main2" disabled). The pushing account (farheenimam) has write access, not admin, so a required-PR rule with an admin bypass would block the direct pushes agreed in D-007. Setting this up was slowing the work down.
- Decision: Farheen removed branch protection from T-010's acceptance criteria. scripts/verify/T-010.py no longer checks it. This is a change of requirement by the owner, not a test weakened to pass. Arisha (T-010 lead) should sign off when she returns.
- Consequences: as of today nothing protects main, so anyone with write access can delete or force-push it. Optional safety net later: activate the "main1" ruleset (blocks deletion and force pushes, does not require PRs).
- Owner: Farheen

### D-009 Neon PostgreSQL instead of docker compose for T-011 (2026-11-14)
- Context: Docker is not installed on Farheen's machine. Farheen created a new, empty Neon project and put its connection string in .env (DATABASE_URL).
- Decision: T-011 uses that Neon database (PostgreSQL 18, SSL required, pgvector enabled). docker-compose.yml stays as an optional local fallback. Tests keep using SQLite by default (tests/__init__.py), never the .env database.
- Consequences: the shared database is in the cloud, so anything a check writes must clean up after itself. The older Neon database used by mid is no longer the app's database.
- Owner: Farheen

### D-010 The LLM router stays in agents/llm.py; config at backend/llm/config.yaml (2026-11-14)
- Context: ARCHITECTURE.md and backend/KIRO.md plan backend/llm/router.py. The working router came from mid as agents/llm.py (chains, fallback, ask()), and the agents package does not import the backend.
- Decision: keep the router in agents/llm.py and move only the model names into backend/llm/config.yaml (T-026). model_calls rows are written by backend/model_calls.py from the agents' trace, so the agents still never touch the database.
- Consequences: "llm/router.py" in the docs means agents/llm.py. Changing models means editing config.yaml (or <TASK>_MODELS in .env), never code.
- Owner: Farheen

### D-011 Risk questions can only raise the rule label (2026-11-14)
- Context: PROMPTS.md plans yes/no risk questions that "feed the rule score", and MODELS.md a majority vote of 3. P-D7 says the rules decide the label and the model only explains, and a model answer that could lower a label would let text in a PR talk its own risk down.
- Decision: T-034 asks 4 yes/no questions (auth, money, validation, data), 3 times on the first working model at temperature 0.7, answers checked against a strict pydantic schema. A question with at least 2 of 3 yes (all 3 answers usable) raises the label to that question's minimum (auth/money High, validation/data Medium). "No" never lowers. A 2-1 split is shown as low confidence. Every vote is listed in risk_factors. RISK_QUESTIONS=0 turns it off.
- Consequences: about 3 extra small model calls per PR, run at the same time. Disguised risky changes the keyword rules miss can still reach High (TC-15). When the chains have 3 working models, the vote can move to one answer per model.
- Owner: Farheen

### D-012 Manager judgment check deferred to its own task, T-039 (2026-11-14)
- Context: MODELS.md and TESTING.md describe a Manager "judgment check": a model asked twice whether a claim is supported by evidence, disagreement routed to a human. It is not built, and T-035's title covers validation, retry cap and escalation only. Its real use is the Report Agent's root-cause claims (D5), which do not exist yet.
- Decision: T-035 closes on validation (now with a pydantic answer schema), the retry cap of 3 and escalation. The judgment check becomes T-039, after T-035, to be built when the Report Agent gives it claims to judge.
- Consequences: until T-039, no second-opinion check runs; every Analysis answer still passes the plain-code validation. The TESTING.md safety check "disagreement routes to human" is open until then.
- Owner: Farheen

### D-013 Save analysis artifacts in Postgres; no Redis or GraphQL for now (2026-11-15)
- Context: the Dependency graph called GitHub up to ~71 times on every open, run logs lived only in a log file that rotates at 5 MB, the agents' in-memory caches grew without limit, and the Risk feed had no index matching its query. Farheen asked for data to be saved so a refresh never redoes work, and asked about Redis and GraphQL.
- Options: Redis cache; GraphQL API; Postgres tables + indexes.
- Decision: T-094 adds pr_file_snapshots (one per analysed commit, immutable, served from the database after the first read) and agent_steps (every run step, indexed by repo, PR and time), a composite index on risk_assessments, and a size cap on the agents' in-memory caches. No Redis (one app server, no Docker, memory is tight; Postgres rows survive restarts) and no GraphQL (the REST routes already return one screen's data each). Approved by Farheen.
- Consequences: a shared schema change through Alembic migration 0003; Arisha must be told. Redis can come back if the app runs on more than one server.
  - The first graph read decides: a PR still on its analysed commit is saved and always shown at that commit; one that had already moved on is shown at its newer commit and read again each time. Snapshots carry a rules version (SNAPSHOT_VERSION) and are read again when the rules change.
  - Once a PR has steps in agent_steps, its log shows only those; runs from before T-094 stay in the rotating trace file. Reading both would re-read the file on every open.
  - agent_steps has no retention and no link to a project, so steps stay after a project is deleted. Fine at FYP size; add cleanup if it grows.
- Owner: Farheen

### D-014 Pull requests saved in Postgres; Risk screens cached in the browser tab (2026-11-15)
- Context: Farheen's prompt asked for a Pull Requests section listing every pull request of the repository with its author saved in Neon, and for logs and the dependency graph to show at once on tab switches and reloads.
- Decision: T-096 adds the pull_requests table (migration 0004, a shared schema change: Arisha must be told), filled from GitHub's list when the saved one is older than 5 minutes and from each webhook delivery. In the browser, every Risk view stays mounted, and what it read is kept in memory and in the tab's sessionStorage, cleared on sign out and on a lost session. Authors are shown as initials: the page loads no images from GitHub (frontend/KIRO.md, CSP img-src 'self').
- Consequences:
  - The graph is cached per analysis. A PR that had moved past its analysed commit (D-013 reads it live each time) is now kept as first read until the tab closes or the user signs out; a new analysis is a new key.
  - The browser cache is per tab, not per account: signing in as someone else in another tab leaves this tab's lists until its next 401 or reload.
  - rows_json reads all of a project's analyses to find the latest per PR; fine at FYP size, a DISTINCT ON query later.
- Owner: Farheen

### D-015 Defect history apart from run status; branch filter matches source or target (2026-11-16)
- Context: Farheen's prompt: new pull requests showed "Waiting" under Defect history, and Pull Requests should be viewable by branch with source and target saved in Neon.
- Decision: T-099. When a change has nothing to look up (a new module or a root change), the Analysis agent logs github.defects_none, so the history stage reports. The result is a separate field (defect_history: none, found, unknown, pending), shown as a chip under the stage; "waiting" is shown only while a run is going. A failed lookup stays "unknown", never "none". pull_requests gets head_ref and base_ref (migration 0005, a shared schema change: Arisha must be told). A branch filter matches a pull request coming from or going into the branch, compared exactly. Analyses, logs and graphs stay keyed by pull request, so a branch view never mixes them.
- Consequences: rows saved before 0005 have no branch until the next list read (within 5 minutes of opening Pull Requests) or delivery, and appear only under All branches until then. The branch list is computed from the saved rows on each read; fine at FYP size.
- Owner: Farheen

### D-016 Pooled Neon connections for the ADK session store; agents loaded in the background (2026-11-17)
- Context: a new pull request showed "Analysing pull request #8" with no new step for about two minutes. The trace showed 90 s between the delivery and run.start (the first analysis after a start imported google-adk and litellm on the event loop, freezing the whole server) and 26-33 s between run.start and the first GitHub read on every run since T-016 (each ADK session read and event write opened a new SSL connection to Neon: about 2.5 s each; one round trip is about 0.8 s).
- Options: keep Neon with a connection pool; in-memory sessions (fast, loses run state on restart); fix only the startup freeze.
- Decision: T-083, chosen by Farheen: keep the session store on Neon (T-016's crash recovery stays) with a pool of 2 + 3 overflow, recycled after 4 minutes (Neon suspends an idle database after 5 and drops its connections), no pre-ping (it would add a round trip to every read). The agents load in a worker thread, and the server warms them up in a background thread at start when the database is PostgreSQL.
- Consequences: a pooled connection unused for more than 60 s is replaced on checkout instead of trusted (agents/runner.py refuse_if_idle), so a laptop sleep, a Neon suspend or a dropped pooler connection costs one new connection rather than a failed run; connections used back to back within a run are kept with no ping.
  - In the stages, a step whose latest event went wrong shows a red cross with its message; "CI could not be read" (github.ci_failed) counts as failed, while one model not answering before the next one does (analysis.model_failed) does not.
  - Pooled asyncpg connections belong to the app's one event loop; a script that runs the agents under several asyncio.run calls must dispose the engine before each loop ends (scripts/verify/T-016.py does). Unit tests run on SQLite; pointing them at PostgreSQL with TEST_DATABASE_URL would need runner._service reset between tests. The remaining cost is Neon's distance (about 0.8 s per round trip); a nearer Neon region or in-memory sessions would be the next step.
- Owner: Farheen

### D-017 Local Demo Shop as the staging app; prompt.txt navigation testing maps to the Test Agent (2026-11-19)
- Context: the Test Agent (T-040 onward) needs a staging app and test repo (T-018). Farheen's prompt.txt asks for user-controlled Playwright navigation testing in the "UAE environment" with a visible browser, screenshots, logs and a passed/failed/skipped report; Farheen confirmed "UAE" means Verixa's staging environment.
- Options: hosted staging (Render) with its own GitHub repo; a local app in this repository.
- Decision: chosen by Farheen: the Demo Shop runs locally (staging/, port 8030) and its Playwright specs and Postman collection live in staging/tests until a GitHub test repo is approved. /api/version reports the deployed commit for the deployment_pending check (T-043); SHOP_BUGS switches on known bugs so the runners can be checked against real failures. SHOP_COMMIT and SHOP_BUGS belong to the shop, not to Verixa's .env, so they are documented in staging/README.md instead of .env.example; /api/version also reports environment "staging" so a runner can check it before running. The prompt's Yes/No option becomes Run Now (gate 1, T-046) with "No" reported as skipped; the visible browser is a per-run "Show browser" option (verify scripts run headless plus one headed check); screenshots and logs are the runner's evidence (T-041, T-060..T-064).
- Consequences: tests only reach the shop while it runs on this machine; a hosted copy is needed before a demo from another machine. Not yet approved and still to ask: migration 0006 (test_runs, test_results, evidence), the newman dependency, creating the GitHub test repo, and verify scripts writing to Neon. T-084..T-086 move after the Test Agent tasks.
- Owner: Farheen

### D-018 Playwright runner without an OS sandbox for now (2026-11-19)
- Context: T-041 runs uploaded TypeScript specs. SECURITY.md treats them as untrusted code. The Test Library check (backend/validators.py) is a text denylist that a spec can get around, and a real sandbox (container or a separate low-privilege user) is not available on this Windows machine without Docker.
- Decision: T-041 ships with what can be done here: a fresh working folder per run with a config written by Verixa, a bare child environment (no app secrets), staging-only base addresses (localhost or a staging-like name, the top-level domain never counts), the Test Library check, a time limit that stops the whole process tree, and evidence paths kept inside the run folder. Running only trusted specs is a known issue until the executor sandbox (PRODUCTION_PLAN P2) is built.
- Consequences: a hostile spec could read files the server's user can read, including .env, or open non-staging addresses directly. Fine for the FYP demo with our own specs; must be closed before outside users upload tests.
- Owner: Farheen

### D-019 Risk from code-impact evidence and a model impact review, not more keywords (2026-11-21)
- Context: Farheen pushed pull requests to the FoodLife test repo that break the page on purpose. All scored Low: FoodLife #9 deletes 9 lines of HTML whose ids app.js still uses, so the page throws on load, but the rules saw 1 file, 9 lines and no sensitive words. Farheen asked for reasoning about actual impact rather than more hardcoded rules, and for uncertainty to be said.
- Options: more keywords and patterns; let a model decide the label; evidence from the repository plus a model review that may only raise the label.
- Decision: T-088. agents/code_impact.py reads each changed file at base and head and the 60 nearest other text files of the repository, and reports what the change did: a file that parsed and no longer does, HTML ids and top-level functions, classes and variables removed while code still uses them (strings and comments ignored, Python only with Python, ids only when looked up as ids), deleted files still imported or loaded (paths resolved from the importing file). Each is a minimum label with the file and line cited, secrets hidden: High for a file that stops parsing, a name still used in the same file, an id still looked up by script, a deleted file still imported; Medium for a name used only in another file or a dead link. The /review found five everyday refactors the first version raised to High; they are now unit-tested negatives. agents/impact_review.py asks the classify chain 3 times what the change breaks, with those findings and the dependent lines; the middle rating counts (severe -> High, major -> Medium), low confidence raises at most to Medium. As in D-011, nothing here can lower a label. A check that could not read files says "incomplete ... the real risk may be higher".
- Consequences: per analysed commit, about 2 GitHub reads per changed file plus up to 61 more, and 3 more small model calls (asked at the same time as the risk questions, so no extra wait). AGENT_IMPACT_CHECK=0 and IMPACT_REVIEW=0 turn the parts off; AGENT_IMPACT_CHECK follows AGENT_CI_CHECK when unset, so tests and older verify scripts make no new calls. Known gaps: names are found by pattern per language, not a full parser, so a local variable reused elsewhere can be missed; repositories with more than 60 other text files are searched in part and say so; direct pushes to main are not analysed (webhook is for pull requests); defect history for files at the repository root is still "none".
- Owner: Farheen

### D-020 A test that times out twice is a real bug (2026-11-21)
- Context: KIRO.md says "Timeouts retry once. Only real bugs reach the Report Agent", but not what a second timeout is.
- Options: leave it as timeout (never reported); real_bug; ask a model.
- Decision: T-045. A test that runs out of time on both tries fails every time, so it is real_bug with the note "timed out on both tries" and both attempts' evidence. A pass on the retry is passed with a note that the first try timed out. A different failure on the retry is classified by the T-044 rules.
- Consequences: a staging that is slow for minutes can turn slow tests into real_bug tickets; the tester still approves every ticket (gate 3). The retry adds one run of the affected spec files, and the other tests in those files run again too (their results are dropped): a title filter in run_playwright is needed before specs with side effects share a file with slow tests. A test the retry could not run, and one a model could not classify, stay failures without real_bug, so the Report Agent (T-071) must take only classification real_bug, not run.failures().
- Owner: Farheen

### D-021 Newman added; uploaded collections checked before they run (2026-11-21)
- Context: Farheen approved the newman dependency and migration 0006 on 2026-11-21 (both listed as "still to ask" in D-017). The T-042 review found that an uploaded Postman collection could upload local files (Newman 6 reads files outside its folder by default) and could send requests to any host with a full URL, since only the base address was checked.
- Decision: newman 6.2.1 pinned in tests/e2e beside Playwright. Before Newman starts, every request must go to {{baseUrl}} or a staging-looking address (the same target_problem check as the Playwright runner), may not use another variable as its address, and may not upload a file; any of these refuses the run. Newman runs with --working-dir set to a fresh temporary folder and --no-insecure-file-read, a bare child environment, and time limits per request and per run.
- Consequences: as with D-018 for Playwright, a collection's pre-request and test scripts run in Newman's script sandbox (a Node vm, not a security boundary); a hostile script can still change baseUrl or call pm.sendRequest to another host at run time. Fine for our own collections; an OS-level executor sandbox (PRODUCTION_PLAN P2) is needed before outside users upload collections.
- Owner: Farheen


### D-022 Gate 1 recorded in an approvals table; the ADK session holds the run state (2026-11-21)
- Context: T-046 needs Run Now to be the only start of a test run, an audit of who pressed it, and ADK pause/resume. test_runs.triggered_by existed, but one press makes two runs (Playwright and Newman) and gates 2 and 3 need the same audit.
- Options: test_runs.triggered_by only; a new approvals table for all three gates.
- Decision: chosen by Farheen: migration 0007 adds approvals (project, PR, head sha, gate, approved_by, state, note, times) and test_runs.approval_id. A press is refused (409, nothing written) without a staging address that looks like staging (STAGING_BASE_URL), a finished analysis, or a Test Library, and while a run is going for that pull request. The analysis ends with the pull request's ADK session (gate1-<project>-<pr>) at awaiting_run; Run Now moves it to running, then results_ready or failed. The runs go in the background: run_against_staging -> classify_run -> retry_timeouts for the specs, run_newman -> classify_run for the collection, then save_run and write_bundles.
- Consequences: a shared schema change (Arisha must be told). "A run is going" is kept in the server's memory, so one server only; a run cut off by a restart is shown as interrupted and can be started again. A new push during a run sets the session back to awaiting_run while the run finishes on the commit it started with (the approval keeps that commit); two writes to the same session at once can make ADK refuse one (logged, the approval row stays right). approved_by is SET NULL on account deletion, so the gate audit outlives the account. On Neon, run `alembic upgrade head` before starting the server, or the startup create_all makes approvals without test_runs.approval_id. Run Now steps are not yet in the live step log (its 8 stages are the analysis); the button shows the run's progress and counts instead. Newman runs have no deployment check yet.
- Owner: Farheen

### D-023 Trace Viewer on Verixa's own origin, for trusted specs only (2026-11-21)
- Context: T-063 opens a failed test's trace in Playwright's Trace Viewer. The viewer renders the page snapshots a spec recorded in same-origin iframes; served by Verixa, that origin holds the signed-in session, and uploaded specs are untrusted (D-018). The /review found no way past Playwright's snapshot sanitizer (scripts and on* handlers removed, javascript: links neutralised, nested frames and meta refresh disabled, a nonce-only script-src on every snapshot, sub-requests answered only from the trace), but any future gap in it would be script running as the signed-in user, able to press Run Now or approve a ticket.
- Options: serve the viewer from Verixa's origin; a separate origin with no session (another port or host, the trace handed over by a short-lived signed link and CORS); downloads only.
- Decision: Verixa's origin for now, like D-018: /trace-viewer/ serves the viewer files of the installed playwright-core (the version that recorded the traces) with X-Frame-Options SAMEORIGIN and its own CSP (scripts only from its files, connect-src 'self' so a crafted link cannot load a remote trace); the rest of the app still refuses frames. tests/e2e/trace_viewer.spec.ts records an inline script, an onerror handler, javascript: links (also in SVG), a srcdoc frame and a meta refresh and checks none of them runs, and that a remote trace is never fetched.
- Consequences: fine for the FYP demo with our own specs. Before outside users upload specs, move the viewer to a separate origin (with the executor sandbox, PRODUCTION_PLAN P2). A Playwright upgrade means running T-063's check again. Traces are not redacted (cookies, auth headers, request bodies); the viewer's service worker keeps a loaded trace for that tab.
- Owner: Farheen

### D-024 Judgment check on the Analysis Agent's reasoning, sharing the classify chain (2026-11-22)
- Context: D-012 deferred the Manager's judgment check until there were claims to judge. The Report Agent (T-071) does not exist yet; the Analysis Agent's reasoning is a claim about the diff today.
- Decision: T-039 asks the classify chain twice at once, at temperature 0.7, whether the reasoning and concern are supported by the title, diff summary and risk factors. Both yes: approved. Both no: the reason goes back as feedback and the attempt counts toward the cap of 3. A split: needs_human_review with the analysis kept for the reviewer. Fewer than two usable answers: noted in the trace, never blocks. It can only reject or route to a person, never approve what the plain checks rejected. JUDGMENT_CHECK=0 turns it off.
- Consequences: 2 more small calls per attempt that passes the plain checks (up to 6 per analysis), run at the same time, on the chain the failure classifier, impact review and risk questions also use, so quota pressure grows; model_calls rows show them as task classify. The judge's "no" reason is model text shaped by the pull request and reaches the worker as feedback (300 characters at most); the worker still treats the pull request as data. The positive live check needs 2 of 2 yes at temperature 0.7 and can be flaky. The Report Agent's claims should use the same check when T-071 builds them.
- Owner: Farheen

### D-025 Merging T-089 onto T-083/T-084/T-085: one set of stage signs, Re-Analyze as the only analyse control (2026-12-10)
- Context: T-089 (Arisha, branch front-end-code-update) and T-083..T-085 (Farheen, branch Kiro) were built in parallel from the same base and both redesigned the Overview, the Pull Requests board and the Analysis stages. They disagreed in three places: (1) the stage signs: T-083 uses x for a step that went wrong (red cross with its message) and n for a skipped stage (grey dash), T-089 used x for a grey "not covered" stage; (2) the connector lines: T-083 hides the `::before` line next to a skipped stage, T-089 replaced those lines with an animated segment track on wide screens; (3) analysing on demand: T-085 replaced the Analyse box with Re-Analyze on every pull request (analysed or not), T-089 had moved the box to the Pull Requests tab, added Analyse now inside a never-analysed pull request and showed the live run card on the Overview, which T-083 keeps on the Pull Requests page only.
- Options: keep one branch's design and drop the other's work; keep both side by side (two analyse controls, two meanings for x); unify.
- Decision: unify. T-083's stageState decides every sign; T-089 then greys Defect history and CI that had nothing to cover, as n with the text "not covered" (a finished run with no steps stays "not run"). The segment track (T-089) draws the lines: grey into and out of an n stage, red into an x stage, so no green line touches a skipped stage (T-083's rule). Re-Analyze (T-085) is the only control inside a pull request; T-089's Analyse #N on the missed-commit notice stays. The Overview keeps T-089's hero, rings, trend chart and agent status and T-084's analytics, without the step-by-step run card (T-083). The run-finished toast (T-089) stays quiet for a pull request Re-Analyzed from the same tab, which reports its own result. premium.spec.ts and the connector check in speed_overview.spec.ts were changed to these meanings with the same number of assertions; nothing was dropped.
- Consequences: T-083, T-085 and T-089 are re-verified on the merged code. Anyone reading `.step.x` now always means a failure.
- Owner: Arisha (merge), Farheen to review
- Follow-up (2026-12-10, found by T-085's verification on the merged code): (a) while a run is going, a Defect history or CI lookup that ran is done (T-099); it turns grey "not covered" only once the run is over. (b) On the Pull Requests board a finished run moves straight from T-089's processing card into the finished-runs list with its result (T-083), instead of the card holding it for 8 s next to the same run in the list; T-089's run-finished toast still announces it.

### D-026 Verixa is a startup product; supervisor and proposal tasks dropped; reviews delegated to Claude (2026-12-13)
- Context: Arisha said Verixa is a startup, not a university project, that no supervisor sign-off is needed, and that Claude may do Farheen's part too.
- Decision: by Arisha. T-091 and T-092 are dropped. T-081 becomes product documentation instead of a thesis. The three human gates (D-002) stay as a product rule. Claude did the open reviews (T-037, T-050, T-079) on Arisha's behalf.
- Consequences: those reviews were not done by Farheen, and the eval labels were first drafted with Claude's help, so the label review is not independent. A second person should still read docs/REVIEW_PACK.md before the accuracy numbers are used in public. "FYP-1" and "FYP-2" remain only as names in the version script and older notes.
- Owner: Arisha (Farheen to be told)

### D-027 Gate 3 can be given in advance, per project (2026-12-21)
- Context: Farheen asked that bugs found by tests reach the Jira board by themselves, for the project manager to assign, and that a task moves to Done when its tests pass. D-002 says nothing is filed without a person's approval.
- Decision: a person who may change the Jira settings can allow both on the Jira Board, as two separate switches. That is a standing approval: every bug filed under it still gets its own approvals row with that person's id, and jira_filing.file_approved still refuses anything without one. A project whose board was never connected works as before.
- Consequences: a wrong ticket is now closed in Jira instead of rejected in Verixa. Tasks and tests are matched by the words they share, so a task moves only when every word of its title (or the words a person chose) appears in tests that passed; anything less leaves it and says why. A failing test never moves a task.
- Owner: Farheen
