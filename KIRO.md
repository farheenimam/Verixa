# Verixa — Kiro Project Configuration

This project uses **Kiro** as its AI-assisted development environment.

## Configuration layout

| Path | Purpose |
|------|---------|
| `.kiro/steering/project.md` | Core project rules, dependency gate, session protocol, hard product rules |
| `.kiro/steering/security.md` | Security rules: secrets, redaction, evidence handling |
| `.kiro/steering/conventions.md` | Coding conventions: Python, TypeScript, Git, file layout, docs |
| `.kiro/agents/code-reviewer.md` | Sub-agent: reviews diffs before a PR is opened |
| `.kiro/agents/verifier.md` | Sub-agent: writes and runs verification scripts |
| `.kiro/agents/test-writer.md` | Sub-agent: writes pytest, Playwright, and eval cases |
| `.kiro/agents/prompt-engineer.md` | Sub-agent: designs and tunes agent prompts and schemas |
| `.kiro/hooks/session-start.md` | Hook: prints version status at session start |
| `.kiro/hooks/pre-edit-gate.md` | Hook: blocks file edits unless active task dependencies are met |
| `.kiro/hooks/post-edit-tracking-guard.md` | Hook: guards BACKLOG.md against unverified DONE status |
| `.kiro/hooks/dependency_gate.py` | Python: dependency gate logic |
| `.kiro/hooks/version_status.py` | Python: version/milestone progress tracking |
| `.kiro/hooks/tracking_guard.py` | Python: BACKLOG tracking integrity guard |
| `.kiro/hooks/common.py` | Python: shared helpers for all hooks |
| `.kiro/settings/mcp.json` | Workspace MCP server config (Playwright MCP) |

## Slash commands

| Command | What it does |
|---------|-------------|
| `/start-session` | Load project state; identify who is working; run version check |
| `/start-task T-xxx` | Check dependency gate; set task IN PROGRESS |
| `/next-task <person>` | Show the earliest unblocked task for Farheen or Arisha |
| `/verify T-xxx` | Run `python3 scripts/verify/run.py T-xxx`; report PASS or FAIL |
| `/finish-task T-xxx` | Close a task after PASS: update BACKLOG, STATUS, CHANGELOG |
| `/review` | Run the code-reviewer agent on the current diff |
| `/status` | Print version + counts per status + WORKING/BROKEN features |
| `/version` | Print current version progress from `python3 .kiro/hooks/version_status.py --show` |
| `/decision <topic>` | Record a decision in `docs/DECISIONS.md` |
| `/eval-agent <agent>` | Run the eval set for one agent and record results |
| `/end-session` | Update all tracking files; write a session note |

## Stack

Google ADK (Python) · FastAPI · React + TypeScript · PostgreSQL + pgvector · Playwright · Newman · GitHub · Jira

## Project status

Run `python3 .kiro/hooks/version_status.py --show` for current progress.
