# Data Model (draft, update when migrations change)

| Table | Key columns | Notes |
|---|---|---|
| users | id, github_id, jira_account_id | one login for both |
| projects | id, user_id, repo_full_name, jira_project_key, webhook_id | |
| test_files | id, project_id, kind(playwright/postman), path, parsed_ok | uploaded files |
| test_cases | id, test_file_id, name, module, source(uploaded/drafted), approved | Test Library |
| pull_requests | id, project_id, number, title, head_sha, files_changed, lines_changed | |
| risk_assessments | id, pr_id, label(low/med/high), score, basis(history/size), confidence, model_used | |
| module_defect_history | id, project_id, module, defect_count, last_defect_at | feeds risk. Not stored yet: T-032 computes it live from GitHub (fix commits on the folder + bug issues); a cache table can come later |
| test_runs | id, pr_id, status, started_at, finished_at, triggered_by | one run object |
| test_results | id, run_id, test_case_id, status(pass/fail/deployment_pending), classification(real_bug/timeout/deployment_pending), retries | |
| evidence | id, result_id, kind(screenshot/trace/console/network), path, redacted | paths only |
| tickets | id, run_id, result_id, draft_json, status(draft/approved/filed), jira_key | |
| approvals | id, run_id, gate(run/tests/ticket), approved_by, at | audit of human gates |
| agent_runs | id, run_id, agent, attempt, output_valid, error | retries and escalations |
| model_calls | id, agent, model, provider, tokens, latency_ms, ok, error, run_id, at | quota tracking and evals; built in T-026 (migration 0002), one row per model attempt |
| sessions, events, app_states, user_states, adk_internal_metadata | managed by ADK's DatabaseSessionService (T-016) | agent session state and event history; not in the Alembic migrations |
| memory_embeddings | id, ticket_id, embedding vector | FYP-II |

## In the database now (T-012, 2026-11-14)
Created by Alembic migration `backend/migrations/versions/0001_baseline_the_eight_tables_from_mid.py` on the Neon
database in .env (D-009). These are mid's eight tables, unchanged; the planned tables above arrive with their tasks.

| Table | Owner (models) | Notes |
|---|---|---|
| users | backend/db.py | email or GitHub sign-in, tokens sealed, TOTP, session_version |
| recovery_codes | backend/db.py | 10 hashed 2FA recovery codes per user |
| team_members | backend/db.py | one person or Jira group of a project's team, as GitHub or Jira lists them (T-101) |
| team_sources | backend/db.py | when each source of a team was last read, and its error (T-101) |
| project_members | backend/db.py | another account's access to a project: role, own permissions, accepted or not (T-103) |
| jira_boards | backend/db.py | Kanban or Scrum, the workflow statuses, and what Verixa may do in Jira by itself (T-104) |
| jira_mcp_links | backend/db.py | an admin's encrypted sign in to Atlassian's MCP server (T-105) |
| jira_tasks | backend/db.py | every task of the Jira project as last read, and what the last run said about it (T-104) |
| guides_seen | backend/db.py | which page guides an account has seen (T-077) |
| password_resets | backend/db.py | hashed reset tokens |
| pending_signups | backend/db.py | email verification before an account exists |
| projects | backend/db.py | one repo + Jira project per user, webhook id |
| spec_files | backend/db.py | Test Library Playwright specs, revision for conflicts |
| collections | backend/db.py | Test Library Postman collection |
| risk_assessments | backend/agent_db.py | one row per (project, PR, head commit); folds in the pull_requests facts |
| model_calls | backend/agent_db.py | added by migration 0002 (T-026): one row per model attempt, written from the agents' trace |
| pr_file_snapshots | backend/agent_db.py | added by migration 0003 (T-094): one per analysed commit (unique assessment_id, cascades), the Dependency graph's files, risks and imports as JSON with a rules version; read from GitHub once |
| agent_steps | backend/agent_db.py | added by migration 0003 (T-094): every run step the live view shows, written from the trace by backend/model_calls.py (record_step); index ix_agent_steps_pr (repo, pr_number, at) |
| test_runs | backend/agent_db.py | added by migration 0006 (T-061): one Playwright or Newman run (kind), unique run_id = the evidence folder name, optional project, repo, PR and head sha, status, deployment, staging commit, evidence_dir (relative to data/evidence; absolute only for a folder outside it, as in unit tests), who pressed Run Now; index ix_test_runs_pr (project_id, pr_number, created_at); cascades with the project |
| approvals | backend/agent_db.py | added by migration 0007 (T-046): the audit of the human gates: project, repo, PR, head sha, gate (run, tests, ticket), approved_by (users.id), state (gate 1: running, results_ready, failed), note, created_at, finished_at; index ix_approvals_pr (project_id, pr_number, created_at); cascades with the project and the user. 0007 also adds test_runs.approval_id (the Run Now press a run belongs to, cascades) |
| test_results | backend/agent_db.py | migration 0006 (T-061): one test or request of a run: status, classification (real_bug, timeout, deployment_pending), note, error, attempts (2 after the timeout retry); cascades with the run. Saving a run again replaces its rows |
| evidence | backend/agent_db.py | migration 0006 (T-061): one evidence file of a result: kind (screenshot, trace, console, network), path relative to the run folder (never outside it), redacted; the file itself stays on disk; cascades with the result. T-070: redacted is true once a whole cleaned copy (secrets and personal data removed) is written beside the raw file as <file>.redacted; only console and network logs of real bugs get one |
| pull_requests | backend/agent_db.py | added by migration 0004 (T-096): every pull request of the connected repository, analysed or not, with its author (GitHub login), state, link and head sha; unique (project_id, number), cascades with the project; filled from GitHub's list (backend/pull_requests.py, re-read when older than 5 minutes) and from each webhook delivery. Analyses with no author get it from here. Index ix_pull_requests_feed (project_id, gh_updated_at). Migration 0005 (T-099) adds head_ref (source branch) and base_ref (target branch), from the same list and webhook payloads, with indexes ix_pull_requests_head and ix_pull_requests_base; rows saved before it get them on the next list read or delivery |
| test_drafts | backend/agent_db.py | added by migration 0008 (T-048): a test the Test Agent drafted for a coverage gap (T-047) of one analysed commit: area, kind (ui spec / api request), priority, file name, content, source (model or template), model, compiled, errors, reason, state (pending, approved, rejected), approval_id (approvals.id, gate 2, SET NULL), decided_by, decided_at, note (a rejection's reason); index ix_test_drafts_pr (project_id, pr_number, created_at); cascades with the project. Joins the Test Library (spec_files, or the "Verixa drafts" folder of collections) only on approval (T-049) |
| tickets | backend/agent_db.py | added by migration 0009 (T-072): the Jira ticket draft per real bug of a saved run (agents/ticket.py): run_id (test_runs.id, cascades), test_id (unique with run_id), title, severity, basis (agent_approved, needs_human_review, evidence_only), draft (the TicketDraft JSON: claims each citing evidence lines, steps, expected and actual, hypothesis, attachments), model, state (draft, rejected, approved, filed), approval_id (gate 3, SET NULL), decided_by, decided_at, note, jira_key, jira_url, filed_by, filed_at; index ix_tickets_pr (project_id, pr_number, created_at); cascades with the project |

risk_assessments.past_defects (T-099): 0 means the module has no defect history (also saved for a new module or a root change), a number means that many, NULL after a finished run means every lookup failed. The API returns it as defect_history: none, found, unknown, or pending while the run is going.

Migration 0003 also adds `ix_risk_feed` on risk_assessments (project_id, repo, created_at), the Risk feed's query (D-013).

Schema changes go through a new Alembic revision (`.venv\Scripts\python.exe -m alembic revision --autogenerate -m "..."`,
then `alembic upgrade head`). The app's startup create_all only fills gaps and never alters a table.
Order matters on a new, empty database: run `alembic upgrade head` before the first app start. A database that the
app's create_all already built (no `alembic_version` row) is adopted with `alembic stamp head` instead.
