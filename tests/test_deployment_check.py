"""T-043: deployment_pending. The real browser runs are in scripts/verify/T-043.py; these need no browser."""
import json
import tempfile
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from backend import deployment_check as dc
from backend.playwright_runner import Classification, PlaywrightRun, RunStatus, TestResult, TestStatus

SPEC = "import { test, expect } from '@playwright/test';\ntest('opens home', async ({ page }) => { await page.goto('/'); expect(1).toBe(1); });\n" \
       "test('opens cart', async ({ page }) => { await page.goto('/cart'); expect(1).toBe(1); });\n"


def staging(answer: object, status: int = 200) -> tuple[ThreadingHTTPServer, str]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps(answer).encode()
            self.send_response(status if self.path == "/api/version" else 404)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"


class CommitTest(unittest.TestCase):
    def test_deployment_compares_full_and_short_hashes(self):
        self.assertEqual(dc.deployment_of("abc1234", "ABC1234def5678"), dc.Deployment.deployed)
        self.assertEqual(dc.deployment_of("abc1234def5678", "abc1234"), dc.Deployment.deployed)
        self.assertEqual(dc.deployment_of("abc1234", "fff9999"), dc.Deployment.pending)
        self.assertEqual(dc.deployment_of(None, "abc1234"), dc.Deployment.unknown)
        self.assertEqual(dc.deployment_of("abc1234", "main"), dc.Deployment.unknown)  # negative: a branch name is no commit

    def test_staging_commit_is_read_from_api_version(self):
        server, url = staging({"commit": "ABC1234"})
        try:
            self.assertEqual(dc.staging_commit(url), "abc1234")
        finally:
            server.shutdown()

    def test_negative_no_hash_or_no_endpoint_or_production_is_unknown(self):
        for answer, status in (({"commit": "local"}, 200), ({"x": 1}, 200), ({"commit": "abc1234"}, 404), (["abc1234"], 200)):
            server, url = staging(answer, status)
            try:
                self.assertIsNone(dc.staging_commit(url), answer)
            finally:
                server.shutdown()
        with mock.patch.object(dc.httpx, "get") as get:
            self.assertIsNone(dc.staging_commit("https://shop.example.com"))
        get.assert_not_called()  # never asked at all
        self.assertIsNone(dc.staging_commit("http://127.0.0.1:9"))  # nothing listening


class PendingRunTest(unittest.TestCase):
    def test_pending_runs_nothing_and_reports_every_test_as_deployment_pending(self):
        server, url = staging({"commit": "1111111"})
        try:
            with tempfile.TemporaryDirectory() as tmp:
                run = dc.run_against_staging({"a.spec.ts": SPEC}, url, "2222222", run_id="p1", evidence_root=Path(tmp))
                saved = json.loads((Path(tmp) / "staging" / "p1" / "result.json").read_text(encoding="utf-8"))
                files = sorted(p.name for p in (Path(tmp) / "staging" / "p1").iterdir())
        finally:
            server.shutdown()
        self.assertEqual((run.status, run.deployment, run.staging_commit), (RunStatus.completed, dc.Deployment.pending, "1111111"))
        self.assertEqual([(t.title, t.status, t.classification) for t in run.tests],
                         [("opens home", TestStatus.skipped, Classification.deployment_pending),
                          ("opens cart", TestStatus.skipped, Classification.deployment_pending)])
        self.assertIn("staging runs 1111111", run.tests[0].note or "")
        self.assertEqual(run.failures(), [])  # never a failure
        self.assertEqual((saved["deployment"], files), ("pending", ["result.json"]))  # no browser evidence

    def test_negative_a_bad_spec_is_still_refused_when_pending(self):
        server, url = staging({"commit": "1111111"})
        try:
            with tempfile.TemporaryDirectory() as tmp:
                run = dc.run_against_staging({"a.spec.ts": SPEC + "require('child_process');\n"}, url, "2222222",
                                             run_id="p2", evidence_root=Path(tmp))
        finally:
            server.shutdown()
        self.assertEqual(run.status, RunStatus.refused)


class PageNotThereTest(unittest.TestCase):
    def test_only_the_tests_own_page_answering_404_counts(self):
        base = dict(test_id="x", title="t", file="a.spec.ts", line=1, status=TestStatus.failed)
        own = TestResult(**base, navigations=["http://s/coupons"], failed_requests=["GET http://s/coupons answered 404"])
        image = TestResult(**base, navigations=["http://s/"], failed_requests=["GET http://s/logo.png answered 404"])
        server = TestResult(**base, navigations=["http://s/cart"], failed_requests=["GET http://s/cart answered 500"])
        moved_on = TestResult(**base, navigations=["http://s/coupons", "http://s/cart"],
                              failed_requests=["GET http://s/coupons answered 404"])
        self.assertTrue(dc.page_not_there(own))
        self.assertFalse(dc.page_not_there(moved_on))  # negative: it failed on a later page, so the 404 excuses nothing
        self.assertFalse(dc.page_not_there(image))   # negative: a missing image is not a missing page
        self.assertFalse(dc.page_not_there(server))  # negative: a 500 is a bug, not an undeployed page

    def test_failures_leave_out_deployment_pending(self):
        base = dict(file="a.spec.ts", line=1, status=TestStatus.failed)
        run = PlaywrightRun(run_id="r", environment="staging", base_url="http://localhost", status=RunStatus.completed,
                            started_at="now", evidence_dir=".", tests=[
                                TestResult(test_id="1", title="bug", **base),
                                TestResult(test_id="2", title="pending", classification=Classification.deployment_pending, **base)])
        self.assertEqual([t.title for t in run.failures()], ["bug"])


if __name__ == "__main__":
    unittest.main()
