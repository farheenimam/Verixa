"""T-072/T-073/T-074: ticket draft creation from real bugs, Jira filing, and gate 3 (approve/reject).

ticket_service.draft_all runs the Report Agent (faked) and the Ticket Agent (faked) for each
real_bug result of a saved run, then writes TicketDraftRows.
approve_ticket posts to Jira (faked at the HTTP boundary) and marks the row filed.
reject_ticket marks the row rejected without filing.
The /api/tickets routes are tested end-to-end through the FastAPI TestClient.
"""
import asyncio
import json
import unittest
from unittest import mock

from sqlalchemy import select

from backend import ticket_service
from backend.agent_db import AgentBase, Approval, EvidenceRow, TestResultRow, TestRun, TicketDraftRow
from backend.db import Base, Project, SessionLocal

from .test_analysis_integration import AnalysisTestCase, payload
from .test_crud import CrudTestCase, row
from .test_evidence_bundle import BundleCase
from .test_run_now import RunNowCase
from .test_redaction import SECRETS
from backend.playwright_runner import Classification, TestStatus


# --- helpers ----

def _root_cause(status="approved", root_cause_dict=None):
    """Minimal approved Report Agent result dict."""
    from agents.report import Report, Status, RootCause
    rc = RootCause.model_validate(root_cause_dict or {
        "summary": "Cart shows $20 instead of $30",
        "hypothesis": "Price cache stale for item 2.",
        "claims": [{"text": "Total was $20", "cites": ["error:1"]}],
        "confidence": "medium",
    })
    return Report(test_id="cart:1", status=Status(status), attempts=1, errors=[], root_cause=rc, model="fake-model")


def _ticket_report(status="approved", draft_dict=None):
    from agents.ticket import TicketReport, Status, TicketDraft, Severity
    draft = TicketDraft.model_validate(draft_dict or {
        "summary": "Cart total excludes item 2 when price cache is stale",
        "description": "## What Failed\nCart shows $20.00 [error:1].\n\n## Hypothesis\nPrice cache stale [error:1].",
        "severity": "medium",
        "labels": ["verixa-auto"],
    })
    return TicketReport(test_id="cart:1", status=Status(status), attempts=1, errors=[], draft=draft, model="fake-model")


class DraftAllTests(BundleCase):
    """ticket_service.draft_all writes TicketDraftRows for each real_bug."""

    def setUp(self):
        # Full table reset to avoid cross-test pollution in the shared SQLite file
        from backend.db import Base, engine
        from backend.agent_db import AgentBase
        from backend.db import init_db
        from backend.agent_db import init_agent_db
        AgentBase.metadata.drop_all(engine)
        Base.metadata.drop_all(engine)
        init_db()
        init_agent_db()
        # Now BundleCase setUp (creates tables if needed, sets up tmp dir)
        import tempfile
        from pathlib import Path
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        with SessionLocal() as db:
            db.query(TicketDraftRow).delete()
            db.query(Approval).delete()
            for model in (EvidenceRow, TestResultRow, TestRun):
                db.query(model).delete()
            db.commit()

    def _approval(self):
        from backend.db import Project as P, User as U
        with SessionLocal() as db:
            user = U(email="drafttest@example.com", name="DraftUser")
            db.add(user)
            db.flush()
            p = P(repo="ada/shop", user_id=user.id, jira_key="SHOP", jira_name="Shop")
            db.add(p)
            db.flush()
            a = Approval(project_id=p.id, repo="ada/shop", pr_number=3, head_sha="a" * 40,
                         gate="run", approved_by=None, state="running")
            db.add(a)
            db.commit()
            return a.id, p.id

    def _run_draft_all(self, run_id, approval_id):
        asyncio.run(ticket_service.draft_all(approval_id, [run_id]))

    def test_a_real_bug_gets_a_pending_approval_draft_row(self):
        run_id = self.save(self.result(1, TestStatus.failed, Classification.real_bug,
                                       console=["error: cart total wrong"]))
        approval_id, _ = self._approval()
        with mock.patch("agents.report.root_cause", return_value=_root_cause()) as mock_rc, \
             mock.patch("agents.ticket.draft_ticket", return_value=_ticket_report()) as mock_dt:
            self._run_draft_all(run_id, approval_id)
        mock_rc.assert_called_once()
        mock_dt.assert_called_once()
        with SessionLocal() as db:
            drafts = db.scalars(select(TicketDraftRow).where(TicketDraftRow.approval_id == approval_id)).all()
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0].state, "pending_approval")
        self.assertEqual(drafts[0].severity, "medium")
        self.assertIn("Cart total", drafts[0].summary)

    def test_a_needs_human_review_root_cause_saves_needs_review_row(self):
        run_id = self.save(self.result(1, TestStatus.failed, Classification.real_bug,
                                       console=["error: boom"]))
        approval_id, _ = self._approval()
        with mock.patch("agents.report.root_cause",
                        return_value=_root_cause(status="needs_human_review")):
            self._run_draft_all(run_id, approval_id)
        with SessionLocal() as db:
            draft = db.scalar(select(TicketDraftRow).where(TicketDraftRow.approval_id == approval_id))
        self.assertIsNotNone(draft)
        self.assertEqual(draft.state, "needs_human_review")

    def test_no_real_bugs_means_no_drafts(self):
        run_id = self.save(self.result(1, TestStatus.passed, None))
        approval_id, _ = self._approval()
        self._run_draft_all(run_id, approval_id)
        with SessionLocal() as db:
            count = db.query(TicketDraftRow).where(TicketDraftRow.approval_id == approval_id).count()
        self.assertEqual(count, 0)

    def test_a_root_cause_exception_saves_needs_review_row(self):
        run_id = self.save(self.result(1, TestStatus.failed, Classification.real_bug))
        approval_id, _ = self._approval()
        with mock.patch("agents.report.root_cause", side_effect=RuntimeError("model unavailable")):
            self._run_draft_all(run_id, approval_id)
        with SessionLocal() as db:
            draft = db.scalar(select(TicketDraftRow).where(TicketDraftRow.approval_id == approval_id))
        self.assertIsNotNone(draft)
        self.assertEqual(draft.state, "needs_human_review")

    def test_nonexistent_approval_is_a_no_op(self):
        """draft_all does not raise on a missing approval, it just logs a warning."""
        run_id = self.save(self.result(1, TestStatus.failed, Classification.real_bug))
        self._run_draft_all(run_id, approval_id=99999)  # should not raise


class TicketGate3ApiTests(RunNowCase):
    """Gate 3: /api/tickets list, approve (Jira call faked), reject."""

    def _make_draft(self, state="pending_approval"):
        """Write a TicketDraftRow and return its id."""
        with SessionLocal() as db:
            project = db.scalar(select(Project).where(Project.repo == "ada/shop"))
            a = db.scalar(select(Approval).where(Approval.project_id == project.id).limit(1))
            if not a:
                a = Approval(project_id=project.id, repo="ada/shop", pr_number=4, head_sha="a" * 40,
                             gate="run", approved_by=None, state="results_ready")
                db.add(a)
                db.flush()
            draft = TicketDraftRow(
                approval_id=a.id,
                test_id="cart:1",
                run_id="r-test-1",
                summary="Cart total excludes item 2 when cache is stale",
                description="## What Failed\nCart shows $20.00 [error:1].",
                severity="medium",
                labels=json.dumps(["verixa-auto"]),
                root_cause_json=json.dumps({"summary": "x", "hypothesis": "x", "claims": [], "confidence": "medium"}),
                report_model="fake-model",
                report_attempts=1,
                state=state,
                errors=None,
            )
            db.add(draft)
            db.commit()
            return draft.id

    def test_list_drafts_returns_all_project_drafts(self):
        self._make_draft()
        self._make_draft()
        res = self.client.get("/api/tickets")
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(len(res.json()["items"]), 2)

    def test_list_drafts_filtered_by_pr_number(self):
        self._make_draft()
        res = self.client.get("/api/tickets?pr_number=4")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.json()["items"]), 1)

    def test_list_drafts_for_wrong_pr_is_empty(self):
        self._make_draft()
        res = self.client.get("/api/tickets?pr_number=99")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["items"], [])

    def test_get_one_draft(self):
        draft_id = self._make_draft()
        res = self.client.get(f"/api/tickets/{draft_id}")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["id"], draft_id)
        self.assertIn("summary", res.json())

    def test_get_nonexistent_draft_is_404(self):
        res = self.client.get("/api/tickets/99999")
        self.assertEqual(res.status_code, 404)

    def test_another_account_cannot_see_drafts(self):
        self._make_draft()
        other = self.new_client()
        self.connected_user("bob@example.com", repo="bob/shop", client=other)
        res = other.get("/api/tickets")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["items"], [])

    def test_approve_files_the_ticket_to_jira(self):
        draft_id = self._make_draft()
        fake_jira = {"key": "SHOP-42", "url": "https://shop.atlassian.net/browse/SHOP-42"}
        with mock.patch("backend.ticket_service.jira_client.file_ticket", return_value=fake_jira):
            res = self.client.post(f"/api/tickets/{draft_id}/approve")
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["jira_key"], "SHOP-42")
        with SessionLocal() as db:
            draft = db.get(TicketDraftRow, draft_id)
        self.assertEqual(draft.state, "filed")
        self.assertEqual(draft.jira_key, "SHOP-42")

    def test_approve_twice_is_idempotent(self):
        draft_id = self._make_draft()
        fake_jira = {"key": "SHOP-42", "url": "https://x/browse/SHOP-42"}
        with mock.patch("backend.ticket_service.jira_client.file_ticket", return_value=fake_jira):
            self.client.post(f"/api/tickets/{draft_id}/approve")
            res = self.client.post(f"/api/tickets/{draft_id}/approve")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["jira_key"], "SHOP-42")

    def test_jira_error_returns_502_and_marks_filing_failed(self):
        draft_id = self._make_draft()
        from fastapi import HTTPException
        with mock.patch("backend.ticket_service.jira_client.file_ticket",
                        side_effect=HTTPException(502, "Jira refused")):
            res = self.client.post(f"/api/tickets/{draft_id}/approve")
        self.assertEqual(res.status_code, 502)
        with SessionLocal() as db:
            draft = db.get(TicketDraftRow, draft_id)
        self.assertEqual(draft.state, "filing_failed")

    def test_reject_marks_draft_rejected_without_filing(self):
        draft_id = self._make_draft()
        with mock.patch("backend.ticket_service.jira_client.file_ticket") as jira_mock:
            res = self.client.post(f"/api/tickets/{draft_id}/reject",
                                   json={"reason": "Not a real bug, flaky test"})
        self.assertEqual(res.status_code, 204)
        jira_mock.assert_not_called()
        with SessionLocal() as db:
            draft = db.get(TicketDraftRow, draft_id)
        self.assertEqual(draft.state, "rejected")
        self.assertIn("flaky", json.loads(draft.errors)[0])

    def test_unauthenticated_approve_is_refused(self):
        draft_id = self._make_draft()
        res = self.new_client().post(f"/api/tickets/{draft_id}/approve")
        self.assertEqual(res.status_code, 401)

    def test_unauthenticated_reject_is_refused(self):
        draft_id = self._make_draft()
        res = self.new_client().post(f"/api/tickets/{draft_id}/reject",
                                     json={"reason": "nope"})
        self.assertEqual(res.status_code, 401)


class TicketServiceHelpers(unittest.TestCase):
    """Unit tests for ticket_service helper functions."""

    def setUp(self):
        from backend.db import Base, engine
        from backend.agent_db import AgentBase
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        AgentBase.metadata.drop_all(engine)
        AgentBase.metadata.create_all(engine)

    def tearDown(self):
        from backend.db import Base, engine
        from backend.agent_db import AgentBase
        Base.metadata.drop_all(engine)
        AgentBase.metadata.drop_all(engine)

    def test_draft_to_dict_shape(self):
        from backend.db import Project as P, User as U
        with SessionLocal() as db:
            user = U(email="helper-unique-99@example.com", name="Helper")
            db.add(user)
            db.flush()
            p = P(repo="helper-test-repo-distinct", user_id=user.id, jira_key="HELP", jira_name="Helper")
            db.add(p)
            db.flush()
            a = Approval(project_id=p.id, repo="helper-test-repo-distinct", pr_number=1, head_sha="x" * 40,
                         gate="run", state="results_ready")
            db.add(a)
            db.flush()
            draft = TicketDraftRow(
                approval_id=a.id, test_id="t:1", run_id="r-helper",
                summary="Test summary", description="Test description",
                severity="low", labels=json.dumps(["tag1"]),
                root_cause_json=json.dumps({}),
                report_model="m", report_attempts=1, state="pending_approval",
            )
            db.add(draft)
            db.commit()
            draft_id = draft.id

            items = ticket_service.list_drafts(db, p.id)
            self.assertEqual(len(items), 1)
            item = items[0]
            for key in ("id", "summary", "description", "severity", "labels",
                        "state", "jira_key", "jira_url", "created_at"):
                self.assertIn(key, item)
            single = ticket_service.get_draft(db, p.id, draft_id)
            self.assertEqual(single["id"], draft_id)
            # a different project cannot see it
            user2 = U(email="helper2-unique@example.com", name="Helper2")
            db.add(user2)
            db.flush()
            p2 = P(repo="other-repo-distinct", user_id=user2.id, jira_key="OTH", jira_name="Other")
            db.add(p2)
            db.commit()
            self.assertIsNone(ticket_service.get_draft(db, p2.id, draft_id))


if __name__ == "__main__":
    unittest.main()
