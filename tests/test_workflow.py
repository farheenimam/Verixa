"""T-086 /api/workflow: one pull request's way through the agents and the three gates, built only from what was
recorded. Each test sets up the records of one moment of a run and checks the stages the page would draw."""
import asyncio

from backend import ticket_service
from backend.agent_db import Approval, RiskAssessment, TestDraft, TestRun, Ticket
from backend.db import SessionLocal

from .test_tickets import TicketRunCase

ORDER = ["received", "analysis", "manager", "scored", "gate1", "test", "gate2", "report", "gate3", "jira"]


class WorkflowTests(TicketRunCase):
    def flow(self, pr=4, client=None):
        res = (client or self.client).get(f"/api/workflow?pr_number={pr}")
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        return body, {s["key"]: s for s in body["stages"]}

    def press(self, state="results_ready"):  # gate 1 as Run Now records it, with the saved run linked to it
        with SessionLocal() as db:
            a = Approval(project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha="a" * 40, gate="run",
                         approved_by=self.uid, state=state)
            db.add(a)
            db.commit()
            return a.id

    def link(self, approval_id, run_id):
        with SessionLocal() as db:
            db.query(TestRun).filter(TestRun.run_id == run_id).update({"approval_id": approval_id})
            db.commit()

    def tearDown(self):
        with SessionLocal() as db:
            db.query(TestDraft).delete()
            db.commit()
        super().tearDown()

    def test_a_scored_pull_request_waits_at_gate_1_and_nothing_after_it_has_happened(self):
        body, s = self.flow()
        self.assertEqual([x["key"] for x in body["stages"]], ORDER)
        self.assertEqual((s["analysis"]["state"], s["manager"]["state"], s["scored"]["state"]), ("done", "done", "done"))
        self.assertEqual(s["gate1"]["state"], "waiting")
        self.assertEqual({s[k]["state"] for k in ORDER[5:]}, {"pending"})
        self.assertEqual(body["outcome"], "waiting_for_you")

    def test_manager_retries_are_shown_as_a_loop_and_a_review_case_as_needing_a_person(self):
        with SessionLocal() as db:
            db.query(RiskAssessment).filter(RiskAssessment.pr_number == 4).update({"attempts": 3, "state": "needs_human_review",
                                                                                    "errors": '["score does not match the factors"]'})
            db.commit()
        _, s = self.flow()
        self.assertEqual((s["manager"]["state"], s["manager"]["retries"]), ("warn", 2))
        self.assertIn("sent to a person", s["manager"]["detail"])
        self.assertIn("score does not match", s["manager"]["detail"])

    def test_a_failed_analysis_names_the_stage_and_the_reason(self):
        with SessionLocal() as db:
            db.query(RiskAssessment).filter(RiskAssessment.pr_number == 4).update({"state": "failed", "errors": '["GitHub answered 502"]'})
            db.commit()
        body, s = self.flow()
        self.assertEqual((s["analysis"]["state"], s["analysis"]["detail"]), ("failed", "GitHub answered 502"))
        self.assertEqual((s["manager"]["state"], s["gate1"]["state"]), ("skipped", "pending"))
        self.assertEqual(body["outcome"], "failed")

    def test_a_running_test_agent(self):
        self.press(state="running")
        from backend import test_service
        test_service.RUNNING.add((self.project_id, 4))
        _, s = self.flow()
        self.assertEqual((s["gate1"]["state"], s["test"]["state"]), ("done", "running"))

    def test_real_bugs_reach_the_report_agent_and_gate_3_waits_then_jira_shows_the_key(self):
        run_id = self.save_run()
        self.link(self.press(), run_id)
        _, s = self.flow()
        self.assertEqual((s["test"]["state"], s["test"]["bugs"]), ("warn", 1))
        self.assertEqual(s["gate2"]["state"], "skipped")
        self.assertEqual(s["report"]["state"], "failed")  # a real bug without a ticket is a failure the page names
        t = asyncio.run(ticket_service.draft_run(run_id, use_model=False))[0]
        body, s = self.flow()
        self.assertEqual((s["report"]["state"], s["gate3"]["state"], s["jira"]["state"]), ("warn", "waiting", "pending"))
        self.assertEqual(body["outcome"], "waiting_for_you")
        with SessionLocal() as db:
            db.query(Ticket).filter(Ticket.id == t.id).update({"state": "filed", "jira_key": "VX-9"})
            db.commit()
        body, s = self.flow()
        self.assertEqual((s["gate3"]["state"], s["jira"]["state"], s["jira"]["keys"]), ("done", "done", ["VX-9"]))
        self.assertEqual(body["outcome"], "done")

    def test_an_approved_but_unfiled_ticket_is_a_failed_jira_stage_with_the_reason(self):
        run_id = self.save_run()
        self.link(self.press(), run_id)
        t = asyncio.run(ticket_service.draft_run(run_id, use_model=False))[0]
        with SessionLocal() as db:
            db.query(Ticket).filter(Ticket.id == t.id).update({"state": "approved", "note": "Approved, but not filed: Jira answered 503"})
            db.commit()
        body, s = self.flow()
        self.assertEqual((s["jira"]["state"], s["jira"]["detail"]), ("failed", "Approved, but not filed: Jira answered 503"))
        self.assertEqual(body["outcome"], "failed")

    def test_no_real_bugs_means_nothing_to_report_and_drafts_wait_at_gate_2(self):
        run_id = self.save_run(bug=False)
        self.link(self.press(), run_id)
        with SessionLocal() as db:
            db.add(TestDraft(project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha="a" * 40, kind="ui",
                             area="cart", priority="medium", compiled=True, name="verixa-cart.spec.ts", content="x", source="template", state="pending"))
            db.commit()
        _, s = self.flow()
        self.assertEqual((s["gate2"]["state"], s["gate2"]["detail"]), ("waiting", "1 waiting"))
        self.assertEqual((s["report"]["state"], s["gate3"]["state"], s["jira"]["state"]), ("skipped", "skipped", "skipped"))

    def test_unknown_pull_request_and_other_accounts(self):
        body, _ = self.flow(pr=999)
        self.assertEqual((body["found"], body["stages"]), (False, []))
        other = self.new_client()
        self.connected_user(email="bob@example.com", repo="bob/other", client=other)
        body, _ = self.flow(client=other)  # bob's repository has no PR #4: ada's records are not his
        self.assertFalse(body["found"])
        self.assertEqual(self.new_client().get("/api/workflow?pr_number=4").status_code, 401)
        self.assertEqual(self.client.get("/api/workflow?pr_number=0").status_code, 422)
        self.assertEqual(self.client.get("/api/workflow?pr_number=abc").status_code, 422)
