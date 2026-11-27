# Security Rules

- Never read, print, or log the contents of `.env` or any `.env.*` file.
- Never commit secrets, tokens, passwords, or API keys to the repository.
- Add every new secret variable to `.env.example` with a placeholder value.
- Strip secrets from all logs before any LLM call or ticket attachment. Use `agents/redact.py`.
- Raw evidence files stay on disk. Only file paths go into Postgres — never blobs.
- Do not expose internal stack traces or database errors in API responses.
- Validate and sanitise all inputs at trust boundaries (API endpoints, webhook receivers).
- Personal data in evidence must be redacted before the bundle reaches the Report Agent.
