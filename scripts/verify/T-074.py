"""T-074 Ticket approval: backend and UI (gate 3). /api/tickets/{id}/approve, /file, /reject; the Tickets tab of Test
Runs (frontend/src/dashboard/TicketsPanel.tsx). Filing goes through T-073 (backend/jira_filing.py).

Asserts:
  1. tests/test_gate_three.py over a real socket to a Jira-compatible server: nothing is filed before approval;
     approving records the approval (approvals, gate "ticket") before filing, files the ticket with its claims citing
     their lines, and stores the Jira key and link; the tester's corrected title and summary are filed, cleaned; a Jira
     outage keeps the approval and filing again works without a second approval. Negatives: a draft cannot be filed
     without approval; a decided ticket cannot be decided again; a rejection files nothing and needs a reason; Jira not
     connected is a clear note, not a crash; another account gets 404 and not one request reaches Jira.
  2. tests/e2e/tickets.spec.ts in the browser, real app and real runners: Run Now on the Demo Shop (cart_total,
     checkout_500) finds the real bugs and the Report Agent drafts a ticket for each; nothing reaches Jira by itself;
     the ticket shows facts with the lines they cite, expected against actual and the steps; with Jira down the
     approval stands and "Try filing again" files it under the corrected title; a rejected ticket files nothing;
     another account sees none of the tickets.
  3. Test Runs with its new tab still passes (run_results.spec.ts); ticket, Jira filing and Run Now unit tests still
     pass; the frontend builds; ruff and mypy are clean.
"""
import _verify_common as v

v.unit("tests.test_gate_three", at_least=9)
v.unit("tests.test_tickets", "tests.test_jira_filing", "tests.test_run_now", at_least=35,
       label="ticket, Jira filing and Run Now tests still pass")
v.build_frontend()
with v.DemoShop() as staging, v.FakeJiraServer() as jira:
    v.e2e("tickets", "browser: real bugs -> cited ticket drafts -> only an approved one filed, outage then retry (tickets.spec.ts)",
          {"STAGING_BASE_URL": staging, "FAKE_JIRA_URL": jira, "JIRA_BASE_URL": jira, "JIRA_EMAIL": "qa@team.test",
           "JIRA_API_TOKEN": "api-token"})
with v.DemoShop() as staging:
    v.e2e("results", "browser: Test Runs with the Tickets tab, real runners (run_results.spec.ts)", {"STAGING_BASE_URL": staging})
v.lint(["backend/tickets_api.py", "agents/ticket.py", "tests/test_gate_three.py", "tests/test_tickets.py",
        "tests/e2e/fake_jira.py", "scripts/verify/T-074.py", "scripts/verify/_verify_common.py"],
       ["backend/tickets_api.py", "agents/ticket.py"])
v.done()
