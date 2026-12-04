"""Postman requests follow the same deployment rule as Playwright tests: staging on another commit than the pull
request runs nothing, and every request is deployment_pending (never passed, never failed)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend import deployment_check as dc
from backend.playwright_runner import Classification, PlaywrightRun, RunStatus, TestStatus

from .test_deployment_check import staging

SCHEMA = "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
COLLECTION = json.dumps({"info": {"name": "Shop", "schema": SCHEMA}, "item": [
    {"name": "Health", "item": [{"name": "Health check", "request": {"method": "GET", "url": "{{baseUrl}}/api/health"},
                                 "event": [{"listen": "test", "script": {"exec": ["pm.test('ok', () => {});"]}}]}]},
    {"name": "Log in", "request": {"method": "POST", "url": "{{baseUrl}}/api/login"},
     "event": [{"listen": "test", "script": {"exec": ["pm.test('ok', () => {});"]}}]},
]})
HEAD = "e186af5a8251" + "0" * 28


class NewmanDeployment(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def run_it(self, answer):
        server, base = staging(answer)
        self.addCleanup(server.shutdown)
        with mock.patch("backend.newman_runner.run_newman") as real:
            real.return_value = PlaywrightRun(run_id="r", environment="staging", base_url=base, browser="newman",
                                              status=RunStatus.completed, started_at="x", evidence_dir=str(self.root / "r"))
            (self.root / "r").mkdir()
            run = dc.newman_against_staging("shop.json", COLLECTION, base, HEAD, run_id="r", evidence_root=self.root)
        return run, real

    def test_staging_on_another_commit_sends_no_request(self):
        run, real = self.run_it({"commit": "7abfc3a961e8"})
        real.assert_not_called()
        self.assertEqual(run.deployment.value, "pending")
        self.assertEqual([t.title for t in run.tests], ["Health / Health check", "Log in"])
        self.assertTrue(all(t.status == TestStatus.skipped and t.classification == Classification.deployment_pending
                            for t in run.tests))
        self.assertIn("staging runs 7abfc3a961e8", run.tests[0].note)
        self.assertTrue((self.root / "staging" / "r" / "result.json").exists())

    def test_staging_on_the_pull_requests_commit_runs_the_collection(self):
        run, real = self.run_it({"commit": HEAD[:7]})
        real.assert_called_once()
        self.assertEqual(run.deployment.value, "deployed")

    def test_staging_that_does_not_say_runs_the_collection(self):
        run, real = self.run_it({"app": "shop"})
        real.assert_called_once()
        self.assertEqual(run.deployment.value, "unknown")


if __name__ == "__main__":
    unittest.main()
