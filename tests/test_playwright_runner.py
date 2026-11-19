"""T-041: the Playwright runner's checks that need no browser (the real runs are in scripts/verify/T-041.py)."""
import json
import tempfile
import unittest
from pathlib import Path

from backend import playwright_runner as pr

GOOD_SPEC = "import { test, expect } from '@playwright/test';\ntest('opens home', async ({ page }) => { await page.goto('/'); expect(1).toBe(1); });\n"


class TargetTest(unittest.TestCase):
    def test_staging_addresses_are_allowed(self):
        for url in ("http://localhost:8030", "http://127.0.0.1:9000/x", "https://staging.shop.io", "https://shop-dev.example.com",
                    "https://qa.example.org"):
            self.assertIsNone(pr.target_problem(url), url)

    def test_negative_production_looking_addresses_are_refused(self):
        for url in ("https://shop.example.com", "https://www.amazon.com", "https://devices.example.com", "ftp://localhost", "localhost:8030",
                    "https://myapp.dev", "https://shop.test"):
            self.assertIsNotNone(pr.target_problem(url), url)  # whole labels only, and never the top-level domain


class RefuseTest(unittest.TestCase):
    def run_it(self, specs, url="http://localhost:1"):
        with tempfile.TemporaryDirectory() as tmp:
            run = pr.run_playwright(specs, url, run_id="r1", evidence_root=Path(tmp))
            saved = json.loads((Path(tmp) / "staging" / "r1" / "result.json").read_text(encoding="utf-8"))
        return run, saved

    def test_negative_production_is_refused_before_anything_runs(self):
        run, saved = self.run_it({"a.spec.ts": GOOD_SPEC}, "https://shop.example.com")
        self.assertEqual(run.status, pr.RunStatus.refused)
        self.assertIn("does not look like a staging address", run.reason)
        self.assertEqual((saved["status"], saved["tests"]), ("refused", []))

    def test_negative_a_spec_that_fails_the_library_checks_is_refused(self):
        bad = GOOD_SPEC + "require('child_process').execSync('whoami');\n"
        run, _ = self.run_it({"a.spec.ts": bad})
        self.assertEqual(run.status, pr.RunStatus.refused)
        self.assertIn("child_process", run.reason)

    def test_negative_no_specs_is_refused(self):
        self.assertEqual(self.run_it({})[0].status, pr.RunStatus.refused)

    def test_negative_run_ids_cannot_leave_the_evidence_folder(self):
        with self.assertRaises(ValueError):
            pr.run_playwright({"a.spec.ts": GOOD_SPEC}, "http://localhost:1", run_id="../../x")
        with self.assertRaises(ValueError):
            pr.run_playwright({"a.spec.ts": GOOD_SPEC}, "http://localhost:1", environment="../prod")

    def test_negative_a_spec_name_with_a_path_is_refused(self):
        run, _ = self.run_it({"../x.spec.ts": GOOD_SPEC})
        self.assertEqual(run.status, pr.RunStatus.refused)

    def test_negative_an_earlier_runs_evidence_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            pr.run_playwright({}, "http://localhost:1", run_id="same", evidence_root=Path(tmp))
            with self.assertRaises(ValueError):
                pr.run_playwright({}, "http://localhost:1", run_id="same", evidence_root=Path(tmp))


class ReportTest(unittest.TestCase):
    def test_results_read_from_playwrights_json_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            (run_dir / "t1").mkdir()
            log = run_dir / "t1" / "verixa-log.json"
            log.write_text(json.dumps({"url": "http://localhost/cart", "navigations": ["http://localhost/cart"], "console": [],
                                       "page_errors": ["Error: boom"], "failed_requests": ["POST /checkout answered 500"],
                                       "screenshots": [str(run_dir / "t1" / "page-01.png")]}), encoding="utf-8")
            report = {"suites": [{"title": "a.spec.ts", "specs": [], "suites": [{"title": "group", "suites": [], "specs": [{
                "id": "abc", "title": "checkout works", "file": "a.spec.ts", "line": 3, "tests": [{"results": [{
                    "status": "failed", "duration": 1200, "startTime": "2026-11-19T10:00:00Z",
                    "error": {"message": "\x1b[31mExpected\x1b[39m 1", "stack": "at a.spec.ts:4"},
                    "attachments": [{"name": "screenshot", "path": str(run_dir / "t1" / "end.png")},
                                    {"name": "trace", "path": str(run_dir / "t1" / "trace.zip")},
                                    {"name": "verixa-log", "path": str(log)},
                                    {"name": "screenshot", "path": "C:/elsewhere/x.png"}]}]}]}]}]}]}
            [t] = pr._results(report, run_dir)
        self.assertEqual((t.test_id, t.title, t.line, t.status, t.duration_ms), ("abc", "checkout works", 3, pr.TestStatus.failed, 1200))
        self.assertEqual(t.error, "Expected 1")  # colour codes removed
        self.assertEqual(t.screenshots, ["t1/page-01.png", "t1/end.png"])  # negative: a path outside the run folder is dropped
        self.assertEqual((t.trace, t.log, t.url), ("t1/trace.zip", "t1/verixa-log.json", "http://localhost/cart"))
        self.assertEqual((t.page_errors, t.failed_requests), (["Error: boom"], ["POST /checkout answered 500"]))

    def test_negative_a_log_outside_the_run_folder_is_not_read(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as other:
            outside = Path(other) / "verixa-log.json"
            outside.write_text(json.dumps({"url": "http://stolen"}), encoding="utf-8")
            report = {"suites": [{"specs": [{"id": "x", "title": "t", "file": "a.spec.ts", "line": 1, "tests": [{"results": [{
                "status": "passed", "attachments": [{"name": "verixa-log", "path": str(outside)}]}]}]}]}]}
            [t] = pr._results(report, Path(tmp))
        self.assertIsNone(t.url)


if __name__ == "__main__":
    unittest.main()
