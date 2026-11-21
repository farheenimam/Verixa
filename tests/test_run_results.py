"""T-062 Results and evidence: a run's results with their evidence files, served only to the account that owns the run,
only files saved as evidence, never outside the run folder, and logs with secrets hidden. Run Now steps in words."""
import tempfile
from pathlib import Path

from backend import run_store, test_service
from backend.playwright_runner import Classification, PlaywrightRun, RunStatus, TestResult, TestStatus

from .test_crud import row
from .test_run_now import RunNowCase
from backend.agent_db import TestRun

KEY = "sk-" + "Vf7Qp2Lm9Xr4Tb8Nc3Kw6Hd1Zy5Ja0Ue"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


class RunResultsTests(RunNowCase):
    def setUp(self):
        super().setUp()
        self.upload()
        self.aid = self.press().json()["approval_id"]
        folder = Path(tempfile.mkdtemp()) / "run"
        (folder / "shots").mkdir(parents=True)
        (folder / "shots" / "fail.png").write_bytes(PNG)
        (folder / "console.json").write_text(f'{{"console": ["payment api key {KEY} rejected"]}}', encoding="utf-8")
        (folder / "trace.zip").write_bytes(b"PK\x03\x04zip")
        (folder / "shots" / "page.html").write_text("<script>alert(1)</script>", encoding="utf-8")
        (folder.parent / "outside.txt").write_text("not evidence", encoding="utf-8")
        (folder / "result.json").write_text("{}", encoding="utf-8")  # in the folder, but not an evidence file
        run = PlaywrightRun(run_id="t062-run", environment="staging", base_url="http://localhost:8031",
                            status=RunStatus.completed, started_at="2026-11-21T10:00:00+00:00", evidence_dir=str(folder),
                            tests=[TestResult(test_id="a:1", title="cart total", file="a.spec.ts", line=1, status=TestStatus.failed,
                                              error="expected 30", screenshots=["shots/fail.png"], log="console.json",
                                              trace="trace.zip"),
                                   # D-020: timed out on both tries, so a real bug; its status stays timedOut
                                   TestResult(test_id="a:9", title="slow checkout", file="a.spec.ts", line=9,
                                              status=TestStatus.timed_out, classification=Classification.real_bug,
                                              attempts=2, screenshots=["shots/page.html"])])
        run_store.save_run(run, project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha="a" * 40, triggered_by=self.uid)
        test_service._link("t062-run", self.aid)

    def get(self, path, client=None):
        return (client or self.client).get("/api/runs/t062-run/evidence", params={"path": path})

    def test_results_list_their_evidence(self):
        item = self.client.get("/api/runs").json()["items"][0]  # T-062: every run of the repository, no PR number needed
        results = item["runs"][0]["results"]
        self.assertEqual([r["title"] for r in results], ["cart total", "slow checkout"])
        self.assertEqual({e["kind"] for e in results[0]["evidence"]}, {"screenshot", "console", "trace"})
        self.assertEqual((item["counts"]["failed"], item["counts"]["real_bug"]), (2, 1))  # a timeout twice is a failure

    def test_screenshot_log_and_trace_are_served(self):
        shot = self.get("shots/fail.png")
        self.assertEqual((shot.status_code, shot.headers["content-type"]), (200, "image/png"))
        log = self.get("console.json")
        self.assertEqual(log.status_code, 200)
        self.assertIn("payment api key", log.text)
        self.assertNotIn(KEY, log.text)  # the raw file holds it; the screen never does
        trace = self.get("trace.zip")
        self.assertEqual(trace.status_code, 200)
        self.assertIn("attachment", trace.headers["content-disposition"])

    def test_a_screenshot_that_is_not_an_image_is_only_a_download(self):
        res = self.get("shots/page.html")  # a spec can attach any file as "screenshot"
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers["content-type"], "application/octet-stream")
        self.assertIn("attachment", res.headers["content-disposition"])

    def test_only_saved_evidence_of_the_owner(self):
        for path in ("../outside.txt", "result.json", "missing.png", "..\\outside.txt"):
            self.assertEqual(self.get(path).status_code, 404, path)
        other = self.new_client()
        self.connected_user("bob@example.com", repo="bob/shop", client=other)
        self.assertEqual(self.get("shots/fail.png", client=other).status_code, 404)  # another account: as if it did not exist
        self.assertEqual(self.get("shots/fail.png", client=self.new_client()).status_code, 401)
        self.assertEqual(self.client.get("/api/runs/no-such-run/evidence", params={"path": "x"}).status_code, 404)

    def test_steps_are_returned_in_order(self):
        test_service.step(self.aid, "first")
        test_service.step(self.aid, "second", "ok")
        steps = self.client.get("/api/runs?pr_number=4").json()["items"][0]["steps"]
        self.assertEqual([(s["text"], s["level"]) for s in steps], [("first", "info"), ("second", "ok")])
        self.assertIsNotNone(row(TestRun, run_id="t062-run").approval_id)
