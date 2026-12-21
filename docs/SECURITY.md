# Security and Privacy

## Secrets
- All keys in .env, never committed. .env.example lists names only.
- Coding assistants must never read .env.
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
- Jira filing only after an approval row exists for gate 3. The Jira Board's automatic filing writes one per bug, in the name of the person who allowed it (D-027).
- Members (T-103, backend/access.py): every project route names the permission it needs (`can("run_tests")`) and is refused with 403 without it; tests/test_access.py calls every route as a member without permissions, so a new route cannot forget. Members work through the admin's GitHub and Jira links and never see the tokens. An invitation only matches an email Verixa verified or a linked GitHub account, and gives nothing until it is accepted.

## Execution safety
- Tests run on staging only. Refuse to run if STAGING_BASE_URL looks like production.
- Subprocesses (Newman, Playwright) have timeouts and no access to secrets beyond what the test needs.
- Uploaded spec files are untrusted code: run in an isolated working directory.
- Postman collections (T-042, D-021): every request must target {{baseUrl}} or a staging address and may not upload files; Newman runs with --no-insecure-file-read in a temporary folder. Collection scripts are not sandboxed beyond Newman's own vm (D-018, D-021).
- Trace Viewer (T-063, D-023): Playwright's viewer runs on Verixa's origin, so its snapshot sanitizer is all that stands between a hostile spec's recorded page and the signed-in session; trusted specs only until it moves to its own origin. Traces are not redacted and are shown only to the run's account.

## Web delivery (backend/main.py, 2026-12-12)
Every answer carries: `Content-Security-Policy` (scripts, styles, fonts, images and media from this site only; no
third-party origin at all since the fonts are self-hosted; `object-src 'none'`, `frame-ancestors 'none'`),
`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, a `Permissions-Policy`
that switches off camera, microphone, geolocation, payment, USB, serial, Bluetooth, motion sensors and Topics,
`Cross-Origin-Resource-Policy: same-origin`, and on HTTPS `Strict-Transport-Security: max-age=31536000;
includeSubDomains`. `Cross-Origin-Opener-Policy: same-origin` is on every page except the public landing, privacy and
terms pages (they hold nothing to protect, and Lighthouse/PageSpeed cannot trace a page load across the process swap it
causes). Account answers (`/api/`, `/auth/`) are `no-store`; built files are `immutable` for a year (content-hashed
names); public pages are `no-cache` (always revalidated). The only inline `<script>` is JSON-LD structured data, which
the browser never executes; a test refuses any executable inline script.
