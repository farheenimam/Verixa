# Security and Privacy

## Secrets
- All keys in .env, never committed. .env.example lists names only.
- Claude Code is denied reading .env (see .claude/settings.json).
- Rotate any key that ever appears in a commit, log, or chat.

## Redaction (evidence/redaction.py)
Remove before any LLM call, storage in a ticket, or screenshot of logs:
API keys, bearer tokens, passwords, cookies, session IDs, JWTs, private keys, connection strings, emails and phone numbers where not needed.
Redaction needs tests with realistic fake secrets. Record `redacted=true` on evidence rows. Built in T-070: agents/redact.py (redact = hide_secrets + hide_personal) on every model and ticket input, tests/test_redaction.py; redacted=true only once a whole cleaned copy (<file>.redacted) exists, the raw file stays as captured.

## LLM data handling
- Free tiers may train on inputs. Gemini free tier: sample/fake repos only.
- Send the minimum context (diff + needed log lines), not whole repos.

## Webhooks and auth
- Verify GitHub webhook signature on every request.
- Store OAuth tokens encrypted. Least-privilege scopes.
- Jira filing only after an approval row exists for gate 3.

## Execution safety
- Tests run on staging only. Refuse to run if STAGING_BASE_URL looks like production.
- Subprocesses (Newman, Playwright) have timeouts and no access to secrets beyond what the test needs.
- Uploaded spec files are untrusted code: run in an isolated working directory.
- Postman collections (T-042, D-021): every request must target {{baseUrl}} or a staging address and may not upload files; Newman runs with --no-insecure-file-read in a temporary folder. Collection scripts are not sandboxed beyond Newman's own vm (D-018, D-021).
- Trace Viewer (T-063, D-023): Playwright's viewer runs on Verixa's origin, so its snapshot sanitizer is all that stands between a hostile spec's recorded page and the signed-in session; trusted specs only until it moves to its own origin. Traces are not redacted and are shown only to the run's account.
