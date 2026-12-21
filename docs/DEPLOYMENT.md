# Install and run Verixa
For the person who installs and looks after Verixa. How to use it is in [USER_GUIDE.md](USER_GUIDE.md). Working on
Verixa's own code is in [SETUP.md](SETUP.md).

## Before you decide
Read these limits first. They are true of this version:
- **Only people you trust may upload tests.** A Playwright spec is a program. It runs as the same system user as Verixa and
  could read that user's files. Run Verixa under its own user, on a machine that holds nothing else of value.
- **One server process.** Do not start several workers: runs in progress are kept in memory.
- A restart ends a run in progress. It then says "interrupted" and can be started again.
- One staging address and one time limit for the whole installation.
- Each account connects one repository. Accounts do not share a Test Library or results.

## What you need
- Python 3.11 or newer, Node.js 20 or newer, Git
- PostgreSQL with pgvector for a team. SQLite is enough to try it
- An address GitHub can reach, with HTTPS
- A staging copy of your product

## Install
Run every command from Verixa's folder. On macOS and Linux write `.venv/bin/python` instead of `.venv\Scripts\python`.

```
git clone https://github.com/verixaoffical-spec/Verixa.git
cd Verixa
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
cd frontend
npm ci
npm run build
cd ../tests/e2e
npm ci
npx playwright install chromium
cd ../..
```

Copy `.env.example` to `.env` and fill it in. The file explains every value. Then create the tables and start:

```
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m uvicorn backend.main:app --port 8000
```

Open http://localhost:8000. `/health` answers `{"status": "ok", "database": "ok"}`.

Without `SMTP_HOST`, the email confirmation link is printed in the server window.

## Connect GitHub and Jira
1. **GitHub**: Settings > Developer settings > OAuth Apps. Callback URL `<PUBLIC_URL>/auth/github/callback`. Put the client ID
   and secret in `.env`. Verixa asks for the `repo` permission: it reads pull requests and creates the webhook.
2. **Jira**, one of two:
   - Each person links their own account: an OAuth 2.0 app on developer.atlassian.com, callback `<PUBLIC_URL>/auth/atlassian/callback`,
     permissions `read:jira-work`, `write:jira-work`, `read:jira-user`.
   - One shared account: `JIRA_BASE_URL`, `JIRA_EMAIL` and `JIRA_API_TOKEN`.
3. Restart Verixa after every change to `.env`.

## Prepare your staging site
1. `STAGING_BASE_URL` must be `localhost` or have one of these words in its name: staging, stage, dev, test, qa, preview,
   sandbox, uat. Anything else is refused, so that tests can never run on production.
2. **Strongly recommended:** let staging say which commit it runs, at `/api/version`:
   ```
   {"commit": "3f9c2a1e..."}
   ```
   Verixa then knows whether the pull request is deployed. Without it, tests run against whatever is there, and old code can
   be reported as bugs in the new pull request.
3. Use test accounts and test payment keys only. Tests create real data on staging.

## AI models
Add at least one of `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `GEMINI_API_KEY`. Parts of the code change and of the logs are sent to
that provider, with secrets removed. Free plans may use what you send for training: use a paid plan for private code.
Which model does what is set in `backend/llm/config.yaml`.

## Production
- Put a web server with HTTPS (nginx, Caddy or your host's) in front of port 8000 and set `PUBLIC_URL` to the public address.
  Pass on WebSocket connections: the live view uses them.
- Run the uvicorn command above as a service that restarts by itself, under its own user.
- Watch `/health`: it answers 503 when the database does not.

## Back up
| What | Why |
|---|---|
| The database | Accounts, tests, results, approvals, tickets |
| `data/evidence` (or `EVIDENCE_DIR`) | Screenshots, traces and logs. The database holds only their paths |
| `.env` | Without the same `SECRET_KEY`, saved GitHub and Jira links cannot be read |

Evidence is never deleted by Verixa. Each test with a trace takes a few MB, so watch the disk. Deleting old folders
under `data/evidence/staging` is safe: the results stay, without their files.

## Upgrade
Back up, then:
```
git pull
.venv\Scripts\python -m pip install -r requirements.txt
cd frontend
npm ci
npm run build
cd ../tests/e2e
npm ci
npx playwright install chromium
cd ../..
.venv\Scripts\python -m alembic upgrade head
```
Restart Verixa.

## Is this installation correct?
`python scripts/verify/T-054.py` answers that in about 15 minutes. It starts Verixa and a sample shop with known bugs on free
ports, uses its own temporary database, and compares every result with plain Playwright and Newman. It needs no keys.

## Problems
| Problem | Solution |
|---|---|
| `secret_key` or `webhook_secret`: "must be a long random string" at start | Fill both in `.env`. The command that makes one is in `.env.example` |
| `connection refused` to port 5432 | Start PostgreSQL (`docker compose up -d db`) or use the SQLite line from `.env.example` |
| The page is empty or 404 | Build the frontend: `npm run build` in `frontend` |
| **Pull requests do not arrive** | In GitHub, open the repository's Settings > Webhooks > Recent Deliveries. A failed delivery means GitHub cannot reach `PUBLIC_URL`. 401 means `WEBHOOK_SECRET` was changed: connect the repository again |
| "No staging address is set" | Fill `STAGING_BASE_URL` and restart |
| Every UI test fails at once | Run `npx playwright install chromium` in `tests/e2e`, as the same user that runs Verixa |
| "newman is not installed" | Run `npm ci` in `tests/e2e` |
