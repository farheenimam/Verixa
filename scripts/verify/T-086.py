"""T-086 Agent workflow visualization driven by real agent events. GET /api/workflow (backend/workflow_api.py) and the
Agent Workflow page (frontend/src/dashboard/AgentsView.tsx, agents.css; the rail's former "Agent Logs, coming soon").

Asserts:
  1. tests/test_workflow.py: the stages are built only from what was recorded (analysis, saved agent steps, the three
     gates' approvals, runs, drafts, tickets): a scored PR waits at gate 1 with every later stage "pending"; the
     Manager's retries are counted and a review case needs a person; a failed analysis names its stage and reason; a
     running Test Agent; real bugs reach the Report Agent, gate 3 waits, Jira shows the key; an approved but unfiled
     ticket is a failed Jira stage with the reason; no real bugs means nothing to report. Negatives: an unknown PR is not
     drawn, another account sees nothing of it, signed out is 401, bad numbers are 422.
  2. tests/e2e/agent_workflow.spec.ts in the browser: every card shows the state and detail the server recorded, the current
     stage is raised, the page survives a reload, no browser dialogs, no console errors; under reduced motion nothing on
     the workflow animates and the 3D tilt is off.
  3. The frontend builds; ruff and mypy are clean.
"""
import _verify_common as v

v.unit("tests.test_workflow", at_least=8)
v.build_frontend()
v.e2e("workflow", "browser: Agent Workflow from recorded stages, reload, reduced motion (agent_workflow.spec.ts)", {})
v.lint(["backend/workflow_api.py", "backend/main.py", "tests/test_workflow.py", "scripts/verify/T-086.py"],
       ["backend/workflow_api.py"])
v.done()
