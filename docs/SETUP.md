# Work on Verixa's code
To install Verixa for a team, see [DEPLOYMENT.md](DEPLOYMENT.md). This page is for the people who change it.

1. Install as in DEPLOYMENT.md, with `requirements-dev.txt` instead of `requirements.txt`. The team's database is on Neon
   (`DATABASE_URL`); `sqlite:///./data/verixa-local.db` works on your own. The tests always use their own SQLite file.
2. While you work: `.venv\Scripts\python -m uvicorn backend.main:app --reload --port 8000`, and `npm run dev` in `frontend` (port 5173).
3. Staging apps to test against: Demo Shop `--app-dir staging/shop --port 8030`, Fernway `--app-dir staging/startup --port 8040`
   (see staging/README.md). `start.bat` starts everything on Windows.
4. Checks, as CI runs them: `ruff check .`, `mypy`, `python -m unittest discover -s tests -t .`, and in `frontend`
   `npm run typecheck && npm run build`. Browser tests: `cd tests/e2e && npx playwright test --project=<name>`.
5. Before editing code: `python .kiro/hooks/dependency_gate.py --activate T-xxx`. A task's proof:
   `python scripts/verify/run.py T-xxx`.

Accounts you need: GitHub (OAuth app and a test repository), Atlassian Cloud (a Jira project and an API token), and one of Groq,
OpenRouter or Gemini.
