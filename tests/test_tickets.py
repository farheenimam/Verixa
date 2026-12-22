"""T-072 Ticket schema and draft: one ticket per real bug, every claim citing a line of its evidence, secrets hidden,
the Report Agent's root cause used only as far as its checks confirmed it, saved as a draft that waits for gate 3."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agents import report as report_agent
from agents.report import Claim as RcClaim, Confidence, Report, RootCause, Status
from agents.ticket import Basis, Severity, TicketContext, description, draft
from backend import run_store, ticket_service
from backend.agent_db import Ticket
from backend.playwright_runner import Classification, PlaywrightRun, RunStatus, TestResult, TestStatus

from .test_crud import count, row
from .test_run_now import RunNowCase

KEY = "sk-" + "Zx9Yw8Vu7Ts6Rq5Po4Nm3Lk2Jh1Gf0Ed"
BUNDLE = {
    "run_id": "r1", "kind": "playwright", "repo": "ada/shop", "pr_number": 4, "test_id": "cart.spec.ts:9",
    "title": "the cart total is the sum of its items", "file": "cart.spec.ts", "line": 9,
    "note": "assertion failed on a page that loaded (rule)", "attempts": 1,
    "lines": [
        {"ref": "error:1", "source": "error", "text": 'Error: expect(locator).toHaveText(expected) Expected: "Total: $57.00" '
                                                      'Received: "Total: $45.00" at cart.spec.ts:16'},
        {"ref": "network:1", "source": "network", "text": "GET http://localhost:8030/api/cart -> 200 (fetch, 3 ms)"},
        {"ref": "console:1", "source": "console", "text": "warning: slow image"},
    ],
    "artifacts": [{"ref": "screenshot:1", "kind": "screenshot", "path": "t1/cart.png", "redacted": False},
                  {"ref": "trace:1", "kind": "trace", "path": "t1/trace.zip", "redacted": False}],
    "secrets_hidden": 0, "trimmed": False,
}
CTX = TicketContext(repo="ada/shop", pr_number=4, head_sha="a" * 40, base_url="http://localhost:8031", risk_label="Medium")


def with_lines(*lines) -> dict:
    return {**BUNDLE, "lines": [{"ref": r, "source": r.split(":")[0], "text": t} for r, t in lines]}


def rc_report(status=Status.approved, cites=("error:1",), errors=()) -> Report:
    rc = RootCause(summary="The cart total leaves out the first item", hypothesis="The sum starts at index 1.",
                   claims=[RcClaim(text="The page showed $45.00 instead of $57.00", cites=list(cites))],
                   confidence=Confidence.medium)
    return Report(test_id="cart.spec.ts:9", status=status, attempts=1, errors=list(errors), root_cause=rc, model="fake/model")


class TicketDraftTests(unittest.TestCase):
    def test_evidence_only_claims_each_cite_their_own_line(self):
        t = draft(BUNDLE, None, CTX)
        self.assertEqual(t.basis, Basis.evidence_only)
        self.assertEqual((t.expected, t.actual), ('"Total: $57.00"', '"Total: $45.00"'))
        refs = {e.ref for e in t.evidence}
        self.assertTrue(all(c.cites and set(c.cites) <= refs for c in t.claims))
        self.assertIsNone(t.hypothesis)  # no root cause is invented
        self.assertIn("No root cause hypothesis", t.review_notes[0])
        self.assertIn("shows \"Total: $45.00\"", t.title)

    def test_an_approved_root_cause_is_used(self):
        t = draft(BUNDLE, rc_report(), CTX)
        self.assertEqual((t.basis, t.title, t.confidence), (Basis.agent_approved, "The cart total leaves out the first item", "medium"))
        self.assertEqual(t.review_notes, [])

    def test_an_unconfirmed_root_cause_says_so(self):
        t = draft(BUNDLE, rc_report(Status.needs_human_review, errors=["two judgment checks disagreed"]), CTX)
        self.assertEqual(t.basis, Basis.needs_human_review)
        self.assertIn("could not be confirmed", t.review_notes[0])
        self.assertIn("not confirmed by a person", description(t))

    def test_a_claim_citing_a_line_the_evidence_lacks_is_refused(self):
        with self.assertRaises(ValueError):
            draft(BUNDLE, rc_report(cites=("network:9",)), CTX)

    def test_secrets_are_hidden_in_every_field(self):
        b = with_lines(("error:1", f"Error: login failed with token {KEY}"), ("network:1", f"POST http://s/pay?key={KEY} -> 500 (fetch, 2 ms)"))
        b["title"] = f"pays with {KEY}"
        t = draft(b, None, CTX)
        self.assertNotIn(KEY, t.model_dump_json())
        self.assertNotIn(KEY, description(t))

    def test_severity(self):
        five = with_lines(("error:1", "Error: failed"), ("network:1", "POST http://s/checkout -> 500 (fetch, 9 ms)"))
        crash = with_lines(("error:1", "Error: failed"), ("page_error:1", "TypeError: x is undefined"))
        plain = with_lines(("error:1", "Error: failed"))
        self.assertEqual(draft(five, None, CTX.model_copy(update={"risk_label": "Low"})).severity, Severity.high)
        self.assertEqual(draft(crash, None, CTX.model_copy(update={"risk_label": "Low"})).severity, Severity.high)
        self.assertEqual(draft(plain, None, CTX.model_copy(update={"risk_label": "High"})).severity, Severity.high)
        self.assertEqual(draft(plain, None, CTX).severity, Severity.medium)
        self.assertEqual(draft(plain, None, CTX.model_copy(update={"risk_label": "Low"})).severity, Severity.low)

    def test_failed_requests_page_errors_and_assertions_become_cited_claims(self):
        b = with_lines(("error:1", "Error: failed"), ("network:1", "GET http://s/a -> 200 (fetch, 1 ms)"),
                       ("network:2", "POST http://s/b -> 503 (fetch, 1 ms)"), ("page_error:1", "TypeError: boom"),
                       ("assertion:1", "status is 200: expected 200 got 503"))
        cites = [c.cites[0] for c in draft(b, None, CTX).claims]
        self.assertEqual(cites, ["error:1", "page_error:1", "assertion:1", "network:2"])  # the 200 is not a failure

    def test_playwrights_timeout_line_is_not_part_of_the_actual_value(self):
        b = with_lines(("error:1", 'Error: expect(locator).toHaveText(expected) failed Locator: #total Expected: "Total: $8.25" '
                                   'Received: "Total: $6.75" Timeout: 5000ms Call log: - waiting'))
        t = draft(b, None, CTX)
        self.assertEqual((t.expected, t.actual), ('"Total: $8.25"', '"Total: $6.75"'))
        self.assertTrue(t.title.endswith('shows "Total: $6.75"'), t.title)

    def test_postman_assertions_state_expected_and_actual(self):
        from agents.ticket import expected_actual
        self.assertEqual(expected_actual("total counts the quantity: AssertionError: expected 4.5 to deeply equal 9"), ("9", "4.5"))
        self.assertEqual(expected_actual("status 200: AssertionError: expected response to have status code 200 but got 500"),
                         ("200", "500"))
        self.assertEqual(expected_actual("status 200: AssertionError: expected response to have status code 200 but got 500 "
                                         "order id: AssertionError: Unexpected token 'I'"), ("200", "500"))
        self.assertEqual(expected_actual("name: expected 'Mug' to equal 'Blue mug'"), ("'Blue mug'", "'Mug'"))
        self.assertEqual(expected_actual("Error: something else broke"), (None, None))

    def test_the_raw_trace_is_linked_never_attached(self):
        att = {a.kind: a.attach for a in draft(BUNDLE, None, CTX).attachments}
        self.assertEqual(att, {"screenshot": True, "trace": False})

    def test_an_api_bug_gets_request_steps(self):
        b = {**BUNDLE, "kind": "newman", "file": "shop.postman_collection.json", "line": 3, "title": "Check out"}
        self.assertIn("Send the request", draft(b, None, CTX).steps[0])

    def test_the_description_cites_and_quotes_the_evidence(self):
        text = description(draft(BUNDLE, None, CTX))
        self.assertIn("[error:1]", text)
        self.assertIn("```", text)
        self.assertIn("Steps to reproduce", text)

    def test_a_bundle_with_no_lines_cannot_make_a_ticket(self):
        with self.assertRaises(ValueError):
            draft({**BUNDLE, "lines": []}, None, CTX)


class TicketRunCase(RunNowCase):
    """A connected account with a saved run whose one test is a real bug (or a timeout), evidence on disk."""
    def save_run(self, run_id="a1-ui-1", *, bug=True, shot=False) -> str:
        folder = Path(tempfile.mkdtemp())
        (folder / "t1").mkdir()
        (folder / "t1" / "log.json").write_text(json.dumps({"console_all": ["error: total mismatch"], "page_errors": []}), encoding="utf-8")
        (folder / "t1" / "net.json").write_text(json.dumps([{"method": "GET", "url": "http://localhost:8031/api/cart",
                                                              "type": "fetch", "status": 500, "ms": 4}]), encoding="utf-8")
        result = TestResult(test_id="cart.spec.ts:9", title="the cart total is right", file="cart.spec.ts", line=9,
                            status=TestStatus.failed, classification=Classification.real_bug if bug else Classification.timeout,
                            note="rule", error=f'Error: Expected: "$57" Received: "$45" token {KEY}', log="t1/log.json",
                            network="t1/net.json")
        if shot:
            (folder / "t1" / "shot.png").write_bytes(b"\x89PNG fake")
            result.screenshots = ["t1/shot.png"]
        run = PlaywrightRun(run_id=run_id, environment="staging", base_url="http://localhost:8031", browser="chromium",
                            status=RunStatus.completed, started_at="2026-12-12T00:00:00+00:00", evidence_dir=str(folder),
                            tests=[result])
        run_store.save_run(run, project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha="a" * 40)
        return run_id

    def tearDown(self):
        from backend.db import SessionLocal
        with SessionLocal() as db:
            db.query(Ticket).delete()
            db.commit()
        super().tearDown()


class TicketServiceTests(TicketRunCase):
    def test_one_draft_per_real_bug_with_the_root_cause_when_the_agent_confirms_it(self):
        run_id = self.save_run()

        async def fake_root_cause(data):
            r = rc_report()
            return r.model_copy(update={"root_cause": r.root_cause.model_copy(update={"claims": [
                RcClaim(text="The cart API answered 500", cites=["network:1"])]})})
        with mock.patch.object(report_agent, "root_cause", fake_root_cause):
            rows = asyncio.run(ticket_service.draft_run(run_id))
        self.assertEqual(len(rows), 1)
        t = row(Ticket, id=rows[0].id)
        self.assertEqual((t.state, t.basis, t.severity, t.model), ("draft", "agent_approved", "high", "fake/model"))
        self.assertNotIn(KEY, t.draft)

    def test_no_model_gives_an_evidence_only_draft(self):
        rows = asyncio.run(ticket_service.draft_run(self.save_run()))  # tests/__init__ blanks every provider key
        self.assertEqual(row(Ticket, id=rows[0].id).basis, "evidence_only")

    def test_only_real_bugs_get_tickets(self):
        self.assertEqual(asyncio.run(ticket_service.draft_run(self.save_run(bug=False), use_model=False)), [])
        self.assertEqual(count(Ticket), 0)

    def test_redrafting_replaces_a_draft_but_keeps_a_decided_ticket(self):
        run_id = self.save_run()
        first = asyncio.run(ticket_service.draft_run(run_id, use_model=False))[0]
        self.assertEqual(asyncio.run(ticket_service.draft_run(run_id, use_model=False))[0].id, first.id)
        from backend.db import SessionLocal
        with SessionLocal() as db:
            db.get(Ticket, first.id).state = "rejected"
            db.commit()
        self.assertEqual(asyncio.run(ticket_service.draft_run(run_id, use_model=False)), [])
        self.assertEqual(count(Ticket), 1)

    def test_the_api_lists_this_accounts_tickets_only(self):
        run_id = self.save_run()
        asyncio.run(ticket_service.draft_run(run_id, use_model=False))
        items = self.client.get("/api/tickets?pr_number=4").json()["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual((items[0]["run_id"], items[0]["state"]), (run_id, "draft"))
        self.assertTrue(items[0]["draft"]["claims"])
        self.assertEqual(self.client.get(f"/api/tickets/{items[0]['id']}").status_code, 200)
        other = self.new_client()
        self.connected_user(email="bob@example.com", repo="bob/other", client=other)
        self.assertEqual(other.get("/api/tickets").json()["items"], [])
        self.assertEqual(other.get(f"/api/tickets/{items[0]['id']}").status_code, 404)
        self.assertEqual(self.new_client().get("/api/tickets").status_code, 401)

    def test_redraft_endpoint_is_per_account(self):
        run_id = self.save_run()
        self.assertEqual(self.client.post("/api/tickets/draft", json={"run_id": run_id}).status_code, 200)
        other = self.new_client()
        self.connected_user(email="bob@example.com", repo="bob/other", client=other)
        self.assertEqual(other.post("/api/tickets/draft", json={"run_id": run_id}).status_code, 404)
