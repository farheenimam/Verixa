---
name: session-start
description: Runs at the start of every Kiro session to report project version and state.
trigger: session_start
---
Run `python3 .kiro/hooks/version_status.py --brief` and print the result at the top of your first reply.

If the output contains "FYP-1 IS COMPLETED" say **FYP-1 IS COMPLETED. NOW FYP-2.** in bold at the very top.

Then read `docs/STATUS.md` and `docs/BACKLOG.md` and ask the user who is working (Farheen or Arisha) if it is not already clear from context.
