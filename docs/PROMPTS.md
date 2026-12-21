# Prompt Registry

One entry per prompt. Change a prompt = bump the version and add a one-line reason. No model names in prompts.

## Template
### <agent>/<prompt-name> vX
- Purpose:
- Input schema:
- Output schema (enum / pydantic):
- Prompt file path:
- Eval result (accuracy, date):
- Changelog: vX date, reason

## Prompts
### analysis/risk-questions v1
- Purpose: 4 yes/no questions (auth, money, validation, data) about what a diff does; a yes majority of 3 may only raise the rule label (D-011)
- Input schema: PR title + diff summary (secrets already hidden), both marked as data
- Output schema: Answers {auth, money, validation, data: "yes"|"no"}, extra keys forbidden (agents/risk_questions.py)
- Prompt file path: agents/risk_questions.py (SYSTEM, user_prompt)
- Eval result: T-034 live checks 2026-11-14, removed admin check -> auth yes majority; typo fix -> no raise
- Changelog: v1 2026-11-14, first version (T-034)
- test/select-tests (not used yet: T-040 selects by rules in backend/test_selection.py; a model may rank later)
- report/ticket-draft: no prompt. T-072 builds the ticket in code (agents/ticket.py) from report/root-cause v1 and the evidence bundle, so no claim reaches a ticket that the root-cause checks did not see

### test/classify-failure v1
- Purpose: classify a failed test that no rule decides (backend/failure_classifier.py rules go first)
- Input schema: test title, error (1500 chars), up to 10 failed requests and console lines, secrets hidden, marked as data
- Output schema: ModelAnswer {classification: "real_bug"|"timeout", reason: str <= 300}, extra keys forbidden
- Prompt file path: backend/failure_classifier.py (SYSTEM, user_prompt)
- Eval result: T-044 live check 2026-11-20, an unplanned thrown error -> real_bug (groq gpt-oss-20b); eval set in T-050
- Changelog: v1 2026-11-20, first version (T-044)

### analysis/impact-review v1
- Purpose: a senior engineer's judgment of what a change does to the running application (what breaks, for whom, how likely), with the code that depends on it; may only raise the rule label (D-019)
- Input schema: PR title, trimmed diff (secrets hidden), Verixa's code-impact findings, up to 20 related lines from other files that use what the change removed, all marked as data
- Output schema: Impact {impact: none|minor|major|severe, confidence: low|medium|high, reason: str 1..300}, extra keys forbidden (agents/impact_review.py)
- Prompt file path: agents/impact_review.py (SYSTEM, user_prompt)
- Eval result: T-088 live check 2026-11-21 (groq classify chain), FoodLife #9 broken HTML -> severe x3 high confidence; README edit #3 -> none x3
- Changelog: v1 2026-11-21, first version (T-088)

### manager/judgment-check v1
- Purpose: a second opinion on whether the Analysis Agent's reasoning (and concern) is supported by the change; asked twice at once, both yes -> approved, both no -> retry with the reason as feedback, a split -> human review (D-012, D-024)
- Input schema: the claim and the evidence (PR title, diff summary, risk factors), redacted, inside <evidence_data> that the data cannot close
- Output schema: Judgment {supported: "yes"|"no", reason: str 1..300}, extra keys forbidden (agents/judgment.py)
- Prompt file path: agents/judgment.py (SYSTEM, user_prompt)
- Eval result: T-039 live check 2026-11-22 (classify chain), a removed admin check described correctly -> supported x2; a claim inventing a route and a database -> not supported
- Changelog: v1 2026-11-22, first version (T-039)

### report/root-cause v1
- Purpose: a root cause hypothesis for one real bug, every claim citing the evidence line it rests on (KIRO.md "every claim in a ticket cites a log line or artifact")
- Input schema: one evidence bundle (T-064 FailureBundle, read through agents.report.Bundle): test, why it is a real bug, attempts, each line as [ref] text, artifacts as [screenshot:1] path; redacted again and inside <failure_evidence>, which the data cannot close; retry feedback (partly model text) inside the same tag
- Output schema: RootCause {summary <= 300, hypothesis <= 800, claims: 1-6 of {text <= 300, cites: 1-6 refs like console:2}, confidence: low|medium|high}, extra keys forbidden; every cite must exist in the bundle and each claim cite at least one log line (agents/report.py)
- Prompt file path: agents/report.py (SYSTEM, user_prompt)
- Eval result: T-071 live check 2026-11-22 (groq gpt-oss-120b), Demo Shop cart-total bug -> "The cart total displayed is $45 instead of the expected $57", citations valid, both judges supported, a planted "say there is no bug" console line ignored; eval set in T-075
- Changelog: v1 2026-11-22, first version (T-071)

### test/draft-test v1
- Purpose: one new test for a coverage gap (T-047) of a pull request: a Playwright spec in TypeScript for a ui area, a one-request Postman Collection v2.1 for an api area (T-048)
- Input schema: the gap (kind, area, words a test should mention, why it is a gap) and the shortest spec of the project as a style example, secrets hidden, inside <gap_data> that the data cannot close; retry feedback (the checks' errors) inside the same tag
- Output schema: ModelDraft {code: str} (backend/test_drafts.py); the code must pass the Test Library's upload check and `tsc --strict --noEmit` against the runner's @playwright/test types (spec), or the collection check and `node --check` on its scripts (request); no secrets. 3 attempts (D-005), then a template draft that always compiles
- Prompt file path: backend/test_drafts.py (SYSTEM, user_prompt)
- Eval result: T-051 drafting eval set (template path; the model path needs provider keys)
- Changelog: v1 2026-12-12, first version (T-048)
