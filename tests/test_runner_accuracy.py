"""T-054: a report is never better or worse than what really happened. Each case here was once reported wrongly."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sqlalchemy import select

from backend import deployment_check as dc, newman_runner, playwright_runner as pr, test_service
from backend.agent_db import Approval
from backend.db import SessionLocal
from backend.failure_classifier import by_rules, classify_run
from backend.playwright_runner import Classification, PlaywrightRun, RunStatus, TestResult, TestStatus
from backend.timeout_retry import _moved
from backend.validators import validate_spec

from .test_newman_runner import execution
from .test_run_now import RunNowCase

IMPORT = "import { test, expect } from '@playwright/test';\n"
COLLECTION = json.dumps({"info": {"name": "Shop", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
                         "item": [{"name": "Cart", "item": [{"name": "Get cart", "request": {
                             "method": "GET", "url": {"raw": "{{baseUrl}}/api/cart", "host": ["{{baseUrl}}"], "path": ["api", "cart"]}}}]}]})


def spec(title, expected, *results):
    return {"id": title, "title": title, "file": "a.spec.ts", "line": 2,
            "tests": [{"expectedStatus": expected, "status": "x", "results": list(results)}]}


class FakeNode:
    """Stands in for the Playwright process: writes the next prepared report where the config says."""
    returncode = 1

    def __init__(self, reports):
        self.reports, self.specs_seen = list(reports), []

    def __call__(self, cmd, cwd, **_):
        self.specs_seen.append(sorted(p.name for p in (Path(cwd) / "specs").iterdir()))
        (Path(cwd) / "report.json").write_text(json.dumps(self.reports.pop(0)), encoding="utf-8")
        return self

    def communicate(self, timeout=None):
        return "", None


def run_with(reports, specs, **kwargs):
    node = FakeNode(reports)
    with mock.patch.object(pr.subprocess, "Popen", node):
        run = pr.run_playwright(specs, "http://localhost:1", evidence_root=Path(tempfile.mkdtemp()), **kwargs)
    return asyncio.run(classify_run(run)), node


class PlaywrightReports(unittest.TestCase):
    good = IMPORT + "test('good', async () => {});\n"

    def test_a_spec_that_cannot_load_is_reported_and_the_others_still_run(self):
        load = {"suites": [], "errors": [{"message": "Error: config missing", "location": {"file": "C:\\tmp\\specs\\bad.spec.ts"}}]}
        rest = {"errors": [], "suites": [{"specs": [spec("good", "passed", {"status": "passed"})]}]}
        run, node = run_with([load, rest], {"bad.spec.ts": self.good, "good.spec.ts": self.good})
        self.assertEqual(node.specs_seen, [["bad.spec.ts", "good.spec.ts"], ["good.spec.ts"]])
        good, bad = run.tests
        self.assertEqual((run.status, good.status, bad.status), (RunStatus.completed, TestStatus.passed, TestStatus.failed))
        self.assertIsNone(bad.classification)  # a broken test is not a bug in the app
        self.assertIn("config missing", bad.note)

    def test_negative_a_run_in_which_nothing_ran_is_never_completed(self):
        run, _ = run_with([{"suites": [], "errors": [{"message": "something odd"}]}], {"a.spec.ts": self.good})
        self.assertEqual((run.status, run.reason), (RunStatus.error, "something odd"))

    def test_a_known_bug_is_not_filed_again_and_a_fixed_one_asks_for_its_mark_to_go(self):
        report = {"errors": [], "suites": [{"specs": [
            spec("known", "failed", {"status": "failed", "error": {"message": "expect(received).toBe(expected)"}}),
            spec("fixed", "failed", {"status": "passed"})]}]}
        run, _ = run_with([report], {"a.spec.ts": self.good})
        known, fixed = run.tests
        self.assertEqual((known.status, known.classification, known.error), (TestStatus.passed, None, None))
        self.assertIn("known bug", known.note)
        self.assertEqual((fixed.status, fixed.classification), (TestStatus.failed, None))
        self.assertIn("remove the mark", fixed.note)

    def test_the_time_limit_keeps_finished_results_and_says_what_did_not_run(self):
        report = {"errors": [{"message": "\x1b[31mTimed out waiting 9s for the test suite to run\x1b[39m"}], "suites": [{"specs": [
            spec("done", "passed", {"status": "passed"}), spec("cut", "passed", {"status": "skipped"}), spec("never", "passed"),
            spec("left out", "skipped", {"status": "skipped"})]}]}
        report["suites"][0]["specs"][2]["tests"][0]["status"] = "skipped"
        run, _ = run_with([report], {"a.spec.ts": self.good}, timeout_s=9)
        self.assertEqual((run.status, run.reason), (RunStatus.timed_out, "stopped after 9 s"))
        self.assertEqual([t.status.value for t in run.tests], ["passed", "skipped", "skipped", "skipped"])
        self.assertEqual([bool(t.note and "did not run" in t.note) for t in run.tests], [False, True, True, False])


class Rules(unittest.TestCase):
    def test_a_negated_assertion_is_an_assertion(self):
        for error in ("expect(received).not.toBe(expected)", "expect(locator).not.toBeVisible() failed",
                      "expect(received).resolves.not.toBe(expected)"):
            t = TestResult(test_id="1", title="t", file="a.spec.ts", line=1, status=TestStatus.failed, error=error)
            self.assertEqual(by_rules(t)[0], Classification.real_bug, error)

    def test_a_retried_tests_network_log_stays_reachable(self):
        t = TestResult(test_id="1", title="t", file="a.spec.ts", line=1, status=TestStatus.passed, network="x/net.json")
        self.assertEqual(_moved(t, "retry/1").network, "retry/1/x/net.json")


class PostmanReports(unittest.TestCase):
    def results(self, *executions):
        return newman_runner._results({"run": {"executions": list(executions)}}, "shop.json", {}, Path(tempfile.mkdtemp()))

    def test_a_script_that_crashes_did_not_pass(self):
        crash = [{"error": {"name": "ReferenceError", "message": "nope is not defined"}}]
        test, before = self.results({**execution("a", "A", assertions=[("first", None)]), "testScript": crash},
                                    {**execution("b", "B", assertions=[("ok", None)]), "prerequestScript": crash})
        self.assertEqual((test.status, before.status), (TestStatus.failed, TestStatus.failed))
        self.assertEqual(test.error, "test script error: ReferenceError: nope is not defined")
        self.assertIsNone(by_rules(test))  # the script or the app may be at fault: a person or a model decides

    def test_a_broken_server_is_a_bug_also_when_no_script_checks_it(self):
        bare, wanted, missing = self.results(execution("a", "A", 500), execution("b", "B", 500, [("is 500", None)]),
                                             execution("c", "C", 404))
        self.assertEqual((bare.status, by_rules(bare)[0]), (TestStatus.failed, Classification.real_bug))
        self.assertEqual(wanted.status, TestStatus.passed)  # negative: the test asked for a 500
        self.assertEqual(missing.status, TestStatus.passed)
        self.assertIn("no test script checks", missing.note)


class ApiDeployment(unittest.TestCase):
    """The collection once ran against whatever staging had, so old code was reported as bugs in the pull request."""
    def run_api(self, commit, text=COLLECTION):
        done = PlaywrightRun(run_id="x", environment="staging", base_url="http://localhost:1", status=RunStatus.completed,
                             started_at="now", evidence_dir=tempfile.mkdtemp())
        with mock.patch.object(dc, "staging_commit", return_value=commit), \
                mock.patch.object(dc, "run_newman", return_value=done) as newman:
            return dc.run_api_against_staging("shop.json", text, "http://localhost:1", "b" * 40), newman

    def test_another_commit_on_staging_is_pending_and_sends_nothing(self):
        run, newman = self.run_api("a" * 40)
        [t] = run.tests
        self.assertEqual((t.title, t.classification, t.status), ("Cart / Get cart", Classification.deployment_pending, TestStatus.skipped))
        self.assertEqual(run.failures(), [])
        self.assertEqual(newman.call_args.args[1], "")  # only records the run: an empty collection is refused unsent

    def test_the_pull_requests_commit_runs_the_collection(self):
        _, newman = self.run_api("b" * 40)
        self.assertEqual(newman.call_args.args[1], COLLECTION)


class TimeLimit(unittest.TestCase):
    def test_the_step_says_what_finished(self):
        run = PlaywrightRun(run_id="x", environment="staging", base_url="http://localhost:1", status=RunStatus.timed_out,
                            reason="stopped after 9 s", started_at="now", evidence_dir=".",
                            tests=[TestResult(test_id="1", title="t", file="a.spec.ts", line=1, status=TestStatus.passed)])
        self.assertEqual(test_service._counted("UI tests", run),
                         "UI tests did not finish (stopped after 9 s): 1 passed, 0 failed, 0 deployment pending, 0 skipped")


class StagingDown(RunNowCase):
    def test_nothing_runs_and_the_person_is_told_why(self):
        with SessionLocal() as db:
            a = Approval(project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha="a" * 40, gate="run",
                         approved_by=self.uid, state="running")
            db.add(a)
            db.commit()
            aid = a.id
        with mock.patch.object(test_service, "library", return_value=({"a.spec.ts": PlaywrightReports.good}, None)), \
                mock.patch.object(test_service, "run_against_staging") as ran:
            asyncio.run(test_service.execute(aid, self.project_id, "ada/shop", 4, "a" * 40, self.uid, "http://localhost:9"))
        ran.assert_not_called()
        with SessionLocal() as db:
            row = db.scalar(select(Approval).where(Approval.id == aid))
            self.assertEqual(row.state, "failed")
            self.assertTrue(row.note.startswith("Staging did not answer at http://localhost:9"), row.note)


class UploadedImports(unittest.TestCase):
    body = "test('cart opens', async ({ page }) => { expect(1).toBe(1); });\n"

    def test_a_file_or_package_that_would_not_be_there_is_refused_at_upload(self):
        for line in ("import { LoginPage } from './pages/login';", "import {\n  a,\n  b,\n} from '../helpers';",
                     "import './setup';", "const x = require('./data.json');", "import { faker } from '@faker-js/faker';"):
            errors = validate_spec("a.spec.ts", IMPORT + line + "\n" + self.body)["errors"]
            self.assertEqual(len([e for e in errors if e.startswith("Imports ")]), 1, (line, errors))

    def test_negative_what_is_there_is_accepted(self):
        for line in ("import type { Order } from './types';", "import fs from 'fs';", "import path from 'node:path';",
                     "// import { x } from './old';", "await page.getByText('from').click(); // './x'"):
            self.assertEqual(validate_spec("a.spec.ts", IMPORT + line + "\n" + self.body)["errors"], [], line)
