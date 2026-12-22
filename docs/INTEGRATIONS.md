# Integrations

| System | How | Owner | Notes |
|---|---|---|---|
| GitHub | Official integration + OAuth App, webhook for PR opened/updated | Arisha | verify webhook signature, rate limits |
| Jira / Confluence | Official Atlassian integration (the account's OAuth token, api.atlassian.com/ex/jira/{cloud id}); fallback: one site with JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN (basic auth) | Arisha | backend/jira_filing.py (T-073): one JiraFiler interface, filer_for picks the linked account then the fallback; files only for an approved gate-3 approval; secrets hidden first; 5xx retried once, 4xx not; description in Atlassian Document Format |
| Playwright | Official Microsoft integration, accessibility snapshots; test runs through backend/playwright_runner.py (T-041); failed tests' traces open in Playwright's own Trace Viewer, served by Verixa at /trace-viewer/ from the same installed playwright-core (T-063, D-023: after a Playwright upgrade, check its snapshot sanitizer again) | Arisha | TS specs only; runs use the @playwright/test installed in tests/e2e (PLAYWRIGHT_NODE_MODULES to change it), staging addresses only, evidence in data/evidence/<environment>/<run id>/. Staging contract (T-043): GET /api/version answers {"commit": "<git sha>"}; without it every run is "unknown" and only a test whose last page answered 404 counts as deployment_pending |
| Newman | CLI subprocess (no official integration): backend/newman_runner.py (T-042), newman 6.2.1 pinned in tests/e2e | Arisha | staging addresses only, {{baseUrl}} set by Verixa, per-request and per-run time limits, JSON report parsed into one result per request, evidence in data/evidence/<environment>/<run id>/requests/ |
| LLM providers | Via llm/router.py: Groq, OpenRouter, Gemini | Farheen | see MODELS.md |
| PostgreSQL | pgvector extension | Farheen | docker compose for local |

Team (T-101, backend/team.py): GitHub `GET /repos/{repo}/collaborators` and the `member` webhook; Jira
`GET /project/{key}/role` and each role's actors, or `/user/assignable/search` without administrator rights.
Ship check (T-102, backend/ship_check.py): `PUT /project/{key}/properties/verixa.ship-check`, read by the Forge app in forge/.

Jira Board (T-104, backend/jira_board.py): `GET /project/{key}/statuses`, `/field` (the Sprint field) and `/search/jql`; writes with
`POST /issue/{key}/transitions`, `/comment` and `PUT /issue/{key}`. Only the platform API, so the classic scopes are enough: the
Agile board API would need more, which is why columns are the workflow's statuses. All calls use the admin's Atlassian link.

Jira MCP (T-105, backend/jira_mcp.py): Atlassian's Rovo MCP Server at https://mcp.atlassian.com/v2/mcp, OAuth 2.1 with dynamic
client registration and PKCE. Tools: `createJiraIssue` (new bugs), `transitionJiraIssue` (moves), `addOrEditJiraIssueComment`
(comments, including who fixed it). Each falls back to the REST API when the call does not work. The rules that decide a move stay in backend/jira_board.py.

## Per-integration checklist
- Credentials in .env, listed in .env.example
- Interface in backend/integrations/, mockable in tests
- Failure behaviour defined (retry, fallback, surface to dashboard)
- Rate limits noted here

## Rate limits and quotas
(fill in after checking dashboards: Gemini ~1500 req/day free per proposal, Groq and OpenRouter limits TBD)
- GitHub pull request list (T-096): up to 3 calls (100 pull requests each) per read, made only when the saved list is older than 5 minutes and the Pull Requests view is opened, or when someone presses Refresh from GitHub (at most 6 a minute per account). Webhook deliveries update the list without any call.
- GitHub contents API (T-038): opening the Dependency graph for one PR makes up to about 71 GitHub calls (1 PR read, up to 30 file-list pages, up to 40 file reads to find imports). Since T-094 it is read once per analysed commit and saved; since T-096 the browser tab keeps it too.
- Code-impact check (T-088): each analysed commit adds 1 tree read, up to 2 reads per changed text file (before and after) and up to 60 reads of other text files. Off with AGENT_IMPACT_CHECK=0 (follows AGENT_CI_CHECK when unset).
