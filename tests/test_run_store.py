"""T-061: runs, results and evidence paths saved in the database (SQLite here, as all unit tests)."""
import tempfile
import unittest
from pathlib import Path

from sqlalchemy import func, select

from backend import run_store
from backend.agent_db import AgentBase, EvidenceRow, TestResultRow, TestRun
from backend.db import Base, SessionLocal, engine
from backend.playwright_runner import Classification, PlaywrightRun, RunStatus, TestResult, TestStatus


class Store(unittest.TestCase):
    def setUp(self):
        Base.metadata.create_all(engine)
        AgentBase.metadata.create_all(engine)
        self.dir = Path(tempfile.mkdtemp())
        for name in ("a/shot.png", "a/trace.zip", "a/log.json", "a/net.json"):
            (self.dir / name).parent.mkdir(parents=True, exist_ok=True)
            (self.dir / name).write_bytes(b"x")

    def tearDown(self):
        with SessionLocal() as db:
            for model in (EvidenceRow, TestResultRow, TestRun):
                db.query(model).delete()
            db.commit()

    def run_of(self, run_id="r-store-1", cls=Classification.timeout):
        tests = [TestResult(test_id="a.spec.ts:1", title="slow", file="a.spec.ts", line=1, status=TestStatus.timed_out,
                            classification=cls, note="rule timeout: x", screenshots=["a/shot.png", "a/missing.png"],
                            trace="a/trace.zip", log="a/log.json", network="../../outside.json"),
                 TestResult(test_id="a.spec.ts:9", title="ok", file="a.spec.ts", line=9, status=TestStatus.passed,
                            network="a/net.json")]
        return PlaywrightRun(run_id=run_id, environment="staging", base_url="http://localhost:8030",
                             status=RunStatus.completed, started_at="2026-11-21T00:00:00+00:00",
                             finished_at="2026-11-21T00:01:00+00:00", evidence_dir=str(self.dir), tests=tests)

    def count(self, model):
        with SessionLocal() as db:
            return db.scalar(select(func.count()).select_from(model))

    def test_run_results_and_existing_evidence_paths_are_saved(self):
        run_store.save_run(self.run_of(), repo="ada/shop", pr_number=7, head_sha="abc")
        saved = run_store.load_run("r-store-1")
        self.assertEqual((saved["kind"], saved["status"], saved["pr_number"]), ("playwright", "completed", 7))
        slow, ok = saved["results"]
        self.assertEqual((slow["status"], slow["classification"]), ("timedOut", "timeout"))
        kinds = sorted((e["kind"], e["path"]) for e in slow["evidence"])
        # the missing screenshot and the path outside the run folder are not stored
        self.assertEqual(kinds, [("console", "a/log.json"), ("screenshot", "a/shot.png"), ("trace", "a/trace.zip")])
        self.assertEqual(ok["evidence"], [{"kind": "network", "path": "a/net.json", "redacted": False}])

    def test_saving_again_replaces_results_instead_of_adding(self):
        run_store.save_run(self.run_of())
        later = self.run_of(cls=Classification.real_bug)
        later.tests[0].attempts = 2
        run_store.save_run(later)
        self.assertEqual((self.count(TestRun), self.count(TestResultRow), self.count(EvidenceRow)), (1, 2, 4))
        slow = run_store.load_run("r-store-1")["results"][0]
        self.assertEqual((slow["classification"], slow["attempts"]), ("real_bug", 2))

    def test_a_failed_save_keeps_the_old_rows(self):
        run_store.save_run(self.run_of())
        broken = self.run_of(cls=Classification.real_bug)
        broken.tests[1].line = None  # NOT NULL: the save fails part way
        with self.assertRaises(Exception):
            run_store.save_run(broken)
        self.assertEqual(run_store.load_run("r-store-1")["results"][0]["classification"], "timeout")
        self.assertEqual(self.count(TestResultRow), 2)

    def test_a_run_id_too_long_for_the_column_is_refused(self):
        with self.assertRaises(ValueError):
            run_store.save_run(self.run_of("r" * 65))

    def test_newman_runs_are_marked_as_such(self):
        run = self.run_of("r-store-2").model_copy(update={"browser": "newman"})
        run_store.save_run(run)
        self.assertEqual(run_store.load_run("r-store-2")["kind"], "newman")

    def test_unknown_run_and_paths_outside_the_folder(self):
        self.assertIsNone(run_store.load_run("nope"))
        row = TestRun(run_id="x", kind="playwright", environment="staging", base_url="", status="completed", evidence_dir="staging/x")
        self.assertTrue(str(run_store.evidence_path(row, "a/shot.png")).endswith("shot.png"))
        for bad in ("../../.env", "/etc/passwd", "a/../../y"):
            with self.assertRaises(ValueError):
                run_store.evidence_path(row, bad)


if __name__ == "__main__":
    unittest.main()
