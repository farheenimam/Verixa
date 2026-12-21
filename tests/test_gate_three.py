"""T-074 gate 3: nothing is filed in Jira until a person approves the ticket. The approval is recorded first
(approvals, gate "ticket"), then the ticket is filed through T-073 and its Jira key stored; a refusal keeps the approval
and can be filed again; a rejection files nothing. Filing goes over a real socket to a Jira-compatible server."""
import asyncio
import json
from unittest import mock

from backend import ticket_service
from backend.agent_db import Approval, Ticket
from backend.db import Project, SessionLocal
from backend.settings import settings

from .test_crud import count, row
from .test_jira_filing import FakeJira
from .test_tickets import KEY, TicketRunCase


class GateThreeCase(TicketRunCase):
    def setUp(self):
        super().setUp()
        with SessionLocal() as db:  # the fake Jira knows project VX
            db.get(Project, self.project_id).jira_key = "VX"
            db.commit()
        self.jira = FakeJira()
        base = self.jira.start()
        self.addCleanup(self.jira.stop)
        for name, value in (("jira_base_url", base), ("jira_email", "qa@team.test"), ("jira_api_token", "api-token")):
            mock.patch.object(settings, name, value).start()
        mock.patch("backend.jira_filing.RETRY_PAUSE", 0).start()
        self.ticket = asyncio.run(ticket_service.draft_run(self.save_run(), use_model=False))[0]

    def approve(self, tid=None, client=None, **edits):
        return (client or self.client).post(f"/api/tickets/{tid or self.ticket.id}/approve", json=edits)


class GateThreeTests(GateThreeCase):
    def test_nothing_is_filed_before_approval(self):
        self.assertEqual(self.jira.got, [])
        self.assertEqual(count(Approval), 0)
        self.assertEqual(row(Ticket, id=self.ticket.id).state, "draft")

    def test_approving_records_the_approval_files_it_and_stores_the_key(self):
        res = self.approve()
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual((body["state"], body["jira_key"], body["filed_by"]), ("filed", "VX-101", "api_token"))
        self.assertTrue(body["jira_url"].endswith("/browse/VX-101"))
        a = row(Approval, gate="ticket")
        self.assertEqual((a.state, a.approved_by, a.pr_number), ("approved", self.uid, 4))
        sent = json.dumps(self.jira.got[0]["body"])
        self.assertIn("[error:1]", sent)        # the claims cite their lines in Jira too
        self.assertNotIn(KEY, sent)             # secrets never leave Verixa
        self.assertEqual(self.jira.got[0]["body"]["fields"]["labels"][:2], ["verixa", "bug"])

    def test_the_persons_correction_is_filed_and_cleaned(self):
        res = self.approve(title=f"Cart total wrong   {KEY}", summary="The cart misses the first item")
        self.assertEqual(res.status_code, 200)
        fields = self.jira.got[0]["body"]["fields"]
        self.assertTrue(fields["summary"].startswith("Cart total wrong"))
        self.assertNotIn(KEY, fields["summary"])
        self.assertIn("The cart misses the first item", json.dumps(fields["description"]))

    def test_a_refusal_keeps_the_approval_and_filing_again_works(self):
        self.jira.fail_next = [503, 503]  # both tries of the first filing
        res = self.approve()
        self.assertEqual((res.json()["state"], res.json()["jira_key"]), ("approved", None))
        self.assertIn("not filed", res.json()["note"])
        self.assertEqual(count(Approval), 1)
        again = self.client.post(f"/api/tickets/{self.ticket.id}/file")
        self.assertEqual((again.json()["state"], again.json()["jira_key"]), ("filed", "VX-101"))
        self.assertIsNone(again.json()["note"])
        self.assertEqual(count(Approval), 1)    # filing again is not a second approval

    def test_jira_not_connected_is_a_clear_note_not_a_crash(self):
        with mock.patch.object(settings, "jira_base_url", ""):
            res = self.approve()
        self.assertEqual(res.status_code, 200)
        self.assertIn("Jira is not connected", res.json()["note"])

    def test_a_decided_ticket_cannot_be_decided_again(self):
        self.assertEqual(self.approve().status_code, 200)
        self.assertEqual(self.approve().status_code, 409)
        self.assertEqual(self.client.post(f"/api/tickets/{self.ticket.id}/reject", json={"note": "x"}).status_code, 409)
        self.assertEqual(self.client.post(f"/api/tickets/{self.ticket.id}/file").json()["detail"],
                         "This ticket is already filed as VX-101")
        self.assertEqual(len(self.jira.got), 1)

    def test_a_draft_cannot_be_filed_without_approval(self):
        res = self.client.post(f"/api/tickets/{self.ticket.id}/file")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(self.jira.got, [])

    def test_rejecting_files_nothing_and_keeps_the_reason(self):
        res = self.client.post(f"/api/tickets/{self.ticket.id}/reject", json={"note": "  known issue, VX-12  "})
        self.assertEqual((res.json()["state"], res.json()["note"]), ("rejected", "known issue, VX-12"))
        self.assertEqual(row(Approval, gate="ticket").state, "rejected")
        self.assertEqual(self.jira.got, [])
        self.assertEqual(self.client.post(f"/api/tickets/{self.ticket.id}/reject", json={"note": ""}).status_code, 422)

    def test_another_account_cannot_approve_reject_or_file(self):
        other = self.new_client()
        self.connected_user(email="bob@example.com", repo="bob/other", client=other)
        self.assertEqual(self.approve(client=other).status_code, 404)
        self.assertEqual(other.post(f"/api/tickets/{self.ticket.id}/reject", json={"note": "x"}).status_code, 404)
        self.assertEqual(other.post(f"/api/tickets/{self.ticket.id}/file").status_code, 404)
        self.assertEqual(self.approve(client=self.new_client()).status_code, 401)
        self.assertEqual(self.jira.got, [])
        self.assertEqual(count(Approval), 0)
