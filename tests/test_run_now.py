"""T-046 Run Now (gate 1): only a signed-in tester's click starts a test run, the press is recorded in approvals before
anything runs, and the pull request's ADK session goes awaiting_run -> running -> results_ready."""
import asyncio
from unittest import mock

from sqlalchemy import select

from agents import runner
from backend import test_service
from backend.agent_db import Approval, EvidenceRow, RiskAssessment, TestResultRow, TestRun
from backend.db import Project, SessionLocal
from backend.settings import settings

from .test_analysis_integration import AnalysisTestCase, payload
from .test_crud import count, row

SPEC = "import { test, expect } from '@playwright/test';\ntest('home opens', async ({ page }) => {\n  await page.goto('/');\n});\n"


class RunNowCase(AnalysisTestCase):
    def setUp(self):
        super().setUp()
        test_service.RUNNING.clear()
        test_service.STEPS.clear()
        self.uid = self.connected_user(repo="ada/shop")
        with self.fake_manager():
            self.assertEqual(self.deliver(payload()).status_code, 202)
        self.assertEqual(row(RiskAssessment, pr_number=4).state, "scored")
        self.project_id = row(Project, repo="ada/shop").id
        self.started = mock.patch.object(test_service, "start").start()  # the runners are covered by scripts/verify/T-046.py
        mock.patch.object(settings, "staging_base_url", "http://localhost:8031").start()

    def tearDown(self):
        # runs left behind would be counted by tests that do not reset the agent tables (test_run_store)
        with SessionLocal() as db:
            for model in (EvidenceRow, TestResultRow, TestRun, Approval):
                db.query(model).delete()
            db.commit()
        super().tearDown()

    def press(self, number=4, client=None):
        return (client or self.client).post("/api/runs", json={"pr_number": number})

    def upload(self):
        res = self.apply(specs=[{"name": "home.spec.ts", "text": SPEC}])
        self.assertEqual(res.status_code, 200, res.text)


class RunNowTests(RunNowCase):
    def test_an_analysis_alone_runs_nothing_and_pauses_at_gate_1(self):
        self.assertEqual(count(TestRun), 0)
        self.assertEqual(count(Approval), 0)
        state = asyncio.run(runner.run_state(test_service.session_key(self.project_id, 4)))
        self.assertEqual(state.get("run_state"), "awaiting_run")

    def test_the_press_is_recorded_before_anything_runs(self):
        self.upload()
        res = self.press()
        self.assertEqual(res.status_code, 202, res.text)
        a = row(Approval, id=res.json()["approval_id"])
        self.assertEqual((a.gate, a.approved_by, a.pr_number, a.state), ("run", self.uid, 4, "running"))
        self.assertEqual(a.head_sha, "a" * 40)
        self.started.assert_called_once()
        self.assertEqual(self.started.call_args.args[-1], "http://localhost:8031")

    def test_a_second_press_while_running_is_refused(self):
        self.upload()
        self.assertEqual(self.press().status_code, 202)
        res = self.press()
        self.assertEqual(res.status_code, 409)
        self.assertIn("already running", res.json()["detail"])
        self.assertEqual(count(Approval), 1)

    def test_refusals_write_no_approval(self):
        self.assertEqual(self.press(client=self.new_client()).status_code, 401)  # not signed in
        self.assertEqual(self.press().status_code, 409)                          # empty Test Library
        self.upload()
        self.assertEqual(self.press(number=99).status_code, 409)                 # never analysed
        with mock.patch.object(settings, "staging_base_url", ""):
            self.assertIn("STAGING_BASE_URL", self.press().json()["detail"])
        with mock.patch.object(settings, "staging_base_url", "https://shop.example.com"):
            res = self.press()
            self.assertEqual(res.status_code, 409)
            self.assertIn("does not look like a staging address", res.json()["detail"])
        self.assertEqual(count(Approval), 0)
        self.started.assert_not_called()

    def test_another_account_cannot_see_the_runs(self):
        self.upload()
        self.assertEqual(self.press().status_code, 202)
        other = self.new_client()
        self.connected_user("bob@example.com", repo="bob/shop", client=other)
        self.assertEqual(other.get("/api/runs?pr_number=4").json()["items"], [])
        self.assertEqual(len(self.client.get("/api/runs?pr_number=4").json()["items"]), 1)

    def test_a_run_resumes_the_session_and_ends_results_ready(self):
        """execute() for real, with nothing in the library: no runner starts, the states still move."""
        with SessionLocal() as db:
            a = Approval(project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha="a" * 40, gate="run",
                         approved_by=self.uid, state="running")
            db.add(a)
            db.commit()
            aid = a.id
        test_service.RUNNING.add((self.project_id, 4))
        asyncio.run(test_service.execute(aid, self.project_id, "ada/shop", 4, "a" * 40, self.uid, "http://localhost:8031"))
        self.assertEqual(row(Approval, id=aid).state, "results_ready")
        self.assertNotIn((self.project_id, 4), test_service.RUNNING)
        state = asyncio.run(runner.run_state(test_service.session_key(self.project_id, 4)))
        self.assertEqual((state["run_state"], state["approval_id"]), ("results_ready", aid))

    def test_a_run_cut_off_by_a_restart_reads_interrupted(self):
        with SessionLocal() as db:
            db.add(Approval(project_id=self.project_id, repo="ada/shop", pr_number=4, gate="run", approved_by=self.uid,
                            state="running"))
            db.commit()
            a = db.scalar(select(Approval))
            self.assertEqual(test_service.summary(db, a)["state"], "interrupted")  # nothing in RUNNING for it

    def test_unknown_run_state_is_refused(self):
        with self.assertRaises(ValueError):
            asyncio.run(runner.set_run_state("gate1-x", "done"))
