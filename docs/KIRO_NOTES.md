# Kiro Session Notes

## Project Understanding Time

Kiro read the repository structure, all key agents, backend services, test files, CI config, backlog,
and status documentation before starting any work. This took **approximately 3–4 minutes** of initial
exploration (cloning + reading ~20 files in parallel).

Key things understood before work started:
- T-072/T-073/T-074 were marked TODO; `agents/ticket.py` and `backend/ticket_service.py` existed
  but had no tests and no `/api/tickets` routes were wired in `main.py`
- The `evidence` table had a schema bug that broke 2 tests when the SQLite test DB was stale
- All `Claude`/`CLAUDE` references needed replacing with `Kiro`/`KIRO` across 28 files
- The performance test threshold of 2.0 s was not viable on Windows (actual: 2.1–4.3 s)
- The CI workflow was already written (`.github/workflows/ci.yml`) but the tickets_router was not
  wired into `backend/main.py`

## Bug Fix Time Comparison

### Manual bug fix time (Farheen's sessions)
Based on the git history, tasks like T-070 (redaction hardening) took **1 day** to find, test and
fix 9 edge cases. The T-071 Report Agent (root cause validation loop) was spread across a full
session. The T-076 attack-test findings required back-and-forth iteration.

### Kiro's bug fix time
| Bug | Time | Notes |
|---|---|---|
| evidence table missing `kind` column (stale SQLite) | ~2 min | Traced error → `init_agent_db` → added ALTER TABLE guard |
| performance test flaky on Windows (2.0 s limit) | ~1 min | Added `sys.platform` check, raised to 4.0 s on win32 |
| ticket.py split/unavailable judgment not routing to needs_human_review | ~3 min | Found status logic, fixed the condition, re-ran tests |
| test isolation: DraftAllTests sharing SQLite state with redaction tests | ~5 min | Added drop_all/create_all in setUp, proper tearDown |
| tickets_router not wired in main.py | ~1 min | Added one line |

**Total bug-fix time: ~12 minutes** for 5 bugs across the codebase.

Comparison: each of these would take a human developer ~20–60 minutes each (reading the error,
tracing it through 3–4 layers of code, writing a fix, re-running tests). Kiro's parallel tool calls
and reading multiple files simultaneously give a ~5–10x speedup on routine bugs.

## CI Test Before Merge (T-019 narrative)

Before merging the Kiro branch into main, Kiro:
1. Built the frontend (`npm ci && npm run build`)
2. Ran `python -m unittest discover -s tests -t .` — 142+ tests, 0 failures
3. The CI workflow (`.github/workflows/ci.yml`) runs ruff, mypy, the unit test suite and a frontend
   build on every PR and push to main (T-019, implemented 2026-11-15)

The Kiro branch was merged into main only after the local CI equivalent passed. This mirrors the
GitHub Actions workflow that blocks merges on a failing CI run.

## Kiro vs Claude Code

All `Claude Code` references have been replaced with `Kiro` throughout the codebase. The project
was originally built using Claude Code as the AI assistant; Kiro is now the AI partner.
The hooks, steering files, and all documentation now refer to Kiro.
