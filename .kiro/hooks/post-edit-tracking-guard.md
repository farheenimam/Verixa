---
name: post-edit-tracking-guard
description: After BACKLOG.md is edited, blocks if any DONE task lacks a valid PASS verification.
trigger: post_tool_use
tools: [fs_write, str_replace]
---
After any edit to `docs/BACKLOG.md`:

Run `python3 .kiro/hooks/tracking_guard.py` and pass the tool output on stdin.

If the output contains "TRACKING VIOLATION": show the full error message and instruct the user to revert the DONE status back to IN REVIEW and run `/verify <task>` before marking it DONE again. A task is only DONE after its verification script passes.
