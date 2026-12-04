# Built with Kiro

How Kiro is used to develop Verixa: the setup in `.kiro/`, the workflow every task follows, and a record of the work
Kiro did, with the bugs it found and how each was proven fixed. Every item below links to a commit or a test you can
run.

## 1. The setup

| Kiro feature | In this repo | What it changes |
|---|---|---|
| **Steering** | [`.kiro/steering/`](../.kiro/steering) | Kiro reads the project rules on every task: backlog order, "no feature is finished without a script that proves it", security rules, conventions |
| **Hooks** | [`.kiro/hooks/`](../.kiro/hooks) | A pre-edit hook blocks edits for a task whose dependencies are not verified; a post-edit hook blocks a task marked DONE without a PASS; a session hook reports progress |
| **Custom agents** | [`.kiro/agents/`](../.kiro/agents) | `verifier`, `test-writer`, `code-reviewer` and `prompt-engineer` take the specialist parts of a task |
| **MCP** | [`.kiro/settings/mcp.json`](../.kiro/settings/mcp.json) | The Playwright MCP server gives Kiro a real browser |

## 2. The workflow every task follows

```
/start-task T-xxx   ->  dependency gate (hook): blocked unless every dependency is DONE and verified
build               ->  steering rules apply: secrets never read, models never decide a label, pydantic for agent I/O
verify              ->  scripts/verify/T-xxx.py asserts each acceptance criterion and a negative case
/verify T-xxx       ->  scripts/verify/run.py writes the log and a PASS/FAIL row with the log's SHA-256
/finish-task T-xxx  ->  DONE only after PASS (the tracking guard hook enforces it)
```

Because the runner stores each log's SHA-256 in [`VERIFICATION.md`](VERIFICATION.md), editing a log after the fact
invalidates its PASS, and the dependency gate then blocks every task that depends on it.

## 3. What Kiro built and fixed

### Report and Jira pipeline (T-072, T-073, T-074) · commit `432f165`

- **Ticket Agent** ([`agents/ticket.py`](../agents/ticket.py)): turns a cited root cause into a Jira-ready draft,
  validated against a strict schema and judged against the evidence.
- **Gate 3 API**: `GET /api/tickets`, `POST /api/tickets/{id}/approve`, `POST /api/tickets/{id}/reject`.
- **47 tests**: [`tests/test_ticket_agent.py`](../tests/test_ticket_agent.py),
  [`tests/test_ticket_service.py`](../tests/test_ticket_service.py).

| Bug Kiro found | Effect | Fix, and the test that proves it |
|---|---|---|
| A split or unavailable judgment still **approved** the ticket | A ticket whose claims no one could check would reach Jira | Both now go to human review; `test_split_judgment_keeps_draft_and_routes_to_human` |
| The ticket routes existed but were **never registered** in the app | Approve and reject answered 404 | Router included in `backend/main.py`; `TicketGate3ApiTests` |
| A stale test database lacked `evidence.kind` | Saving a run's evidence failed | Startup adds the column when missing |

### Frontend redesign merged without losing features · commit `432f61a`

The T-089 redesign branch was older than several features. A plain merge would have silently removed them, so Kiro
merged it file by file and put each one back:

- **Run Now** button on each pull request, the **Overview analytics**, the **Test Runs** screen and its tab bar.
- **Jira Sync** screen (new): ticket drafts with their cited claims, approve and file, or reject with a reason.
- **No "coming soon" left**: every sidebar entry opens a working screen.

| Bug Kiro found | Effect | Fix, and the test that proves it |
|---|---|---|
| After Run Now, the Report and Ticket Agents were **never called** | The log said bugs were "sent to the Report Agent"; no ticket was ever drafted | `test_service.execute` now drafts tickets for every real bug |
| The Ticket Agent's model chain **did not exist** in `config.yaml` | Every real ticket would have failed with a KeyError; the tests could not see it, because they fake the model | Chain added; `test_every_task_the_report_flow_asks_has_a_chain` |
| A **third-party** script answering 5xx counted as a real bug | A CDN outage would file a bug against your app | Only the app under test's 5xx counts; `test_only_the_app_under_tests_5xx_is_a_server_error` |

### Accuracy fixes from real pull requests · commit `b96b676`

Kiro read the saved results of the real pull requests analysed so far and found where the labels were wrong.

| Problem found in real data | Fix, and the test that proves it |
|---|---|
| A **comment-only** change to `login.py` or `plans.py` was labelled **High** (for example "Fix formatting issues in login.py") | A change that is only comments, blank lines or formatting no longer counts as sensitive code; `CosmeticChangeTests` (8 cases, including code hidden behind a comment and a change Verixa cannot see, which both stay High) |
| Postman requests **passed** while staging ran another commit | They now follow the same deployment check as Playwright: no request is sent, each is deployment pending; `tests/test_deployment_newman.py` |
| Run Now could start a run that could only return "deployment pending" | The button now shows which commit staging runs and warns before the press |

Also added: search and filters on Test Runs (risk, outcome, newest or oldest), and the rule points hidden from the
Risk Analysis screens (the label and its reasons stay).

### Database clash found in production data · commit `e61d204`

Run Now failed on the shared Neon database with `column test_runs.id does not exist`. Kiro traced it to tables left by
an older app with the same names. It moved them aside to `legacy_*`, without deleting a row, so Verixa could create
its own, and made the startup check touch only Verixa's tables.

## 4. Proof

| Check | Result |
|---|---|
| Unit and integration tests | 683 pass (`python -m unittest discover -s tests -t .`) |
| Lint | `ruff check .`: all checks passed |
| Types | `mypy`: no issues in 61 source files |
| Live verification against real staging | T-018 (Demo Shop), T-044 (classification), T-045 (timeout retry): PASS, logs in [`verification-logs/`](verification-logs) |
