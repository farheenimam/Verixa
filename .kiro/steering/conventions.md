# Coding Conventions

## Python
- Type hints on every function signature.
- Pydantic models for all agent input and output schemas.
- Enums for all label/status fields — no bare strings.
- Lint with `ruff`, type-check with `mypy`. Both must pass clean before a task is DONE.
- No hardcoded model names anywhere in Python code. All model references go through `backend/llm/config.yaml`.

## TypeScript / React
- Strict mode enabled in `tsconfig.json`.
- No `any` types without an explicit comment explaining why.
- Component files in `frontend/src/dashboard/` and `frontend/src/auth/`.

## Git
- One branch per task: `feat/T-041-playwright-runner`.
- Commit message starts with the task ID, e.g. `T-041 Playwright runner: staging-only subprocess`.
- Lead writes the code; the other person reviews the PR before merge.
- Never force-push to `main`. Never push directly to `origin/main`.

## File layout
- Agent logic: `agents/`
- Backend API and services: `backend/`
- Frontend: `frontend/src/`
- Verification scripts: `scripts/verify/T-xxx.(py|sh|spec.ts)`
- Staging demo app: `staging/`
- Tests: `tests/`

## Docs
- Update `docs/DATA_MODEL.md` when any database table or column changes.
- Update `docs/INTEGRATIONS.md` when any external service integration changes.
- Update `docs/PROMPTS.md` with a versioned entry whenever an agent prompt changes.
- Update `CHANGELOG.md` in every `/finish-task` run.
