---
name: pre-edit-gate
description: Blocks file edits unless the active task's dependencies are DONE and verified.
trigger: pre_tool_use
tools: [fs_write, str_replace]
---
Before writing or editing any file (except files under `docs/`, `.kiro/`, `CLAUDE.md`, `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `.gitignore`, `.env.example`, `.mcp.json`):

Run `python3 .kiro/hooks/dependency_gate.py --hook` and pass the target file path.

If the output starts with BLOCKED: stop immediately, show the full warning message, and do not proceed with the edit. Tell the user to run `/start-task T-xxx` with an unblocked task first.
