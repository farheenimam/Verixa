"""T-045: a test classified timeout is run once more. Playwright is mocked here; scripts/verify/T-045.py runs it for real."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend import timeout_retry
from backend.playwright_runner import Classification, PlaywrightRun, RunStatus, TestResult, TestStatus


def result(title, status, cls=None, file="a.spec.ts", error=None, shots=("shot.png",), line=1):
    return TestResult(test_id=f"{file}:{line}", title=title, file=file, line=line, status=status, error=error,
                      classification=cls, note=f"rule {cls.value}: x" if cls else None,
                      screenshots=list(shots), trace="t/trace.zip", log="t/log.json")


class Retry(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.specs = {"a.spec.ts": "A", "b.spec.ts": "B"}

    def run_of(self, *tests):
        return PlaywrightRun(run_id="r1", environment="staging", base_url="http://localhost:8030",
                             status=RunStatus.completed, started_at="now", evidence_dir=self.dir, tests=list(tests))

    def retry(self, run, again_tests, status=RunStatus.completed):
        again = self.run_of(*again_tests).model_copy(update={"status": status, "reason": "stopped" if again_tests == [] else None})
        with mock.patch.object(timeout_retry, "run_playwright", return_value=again) as rp:
            asyncio.run(timeout_retry.retry_timeouts(run, self.specs))
        return rp

    def test_a_timeout_that_passes_the_second_time_is_passed_and_keeps_its_first_try(self):
        slow = result("slow page", TestStatus.timed_out, Classification.timeout, error="Timeout 30000ms exceeded")
        bug = result("bad total", TestStatus.failed, Classification.real_bug, file="b.spec.ts")
        run = self.run_of(slow, bug)
        rp = self.retry(run, [result("slow page", TestStatus.passed)])
        self.assertEqual(rp.call_args.args[0], {"a.spec.ts": "A"})  # only the file with the timeout runs again
        self.assertEqual(rp.call_args.kwargs["evidence_root"], Path(self.dir))
        t = run.tests[0]
        self.assertEqual((t.status, t.classification, t.attempts), (TestStatus.passed, None, 2))
        self.assertIn("passed on the second try", t.note)
        self.assertEqual(t.screenshots, ["retry/1/shot.png"])
        self.assertEqual(t.trace, "retry/1/t/trace.zip")
        self.assertEqual(t.first_try.status, TestStatus.timed_out)
        self.assertEqual(t.first_try.screenshots, ["shot.png"])
        self.assertEqual(run.tests[1].classification, Classification.real_bug)  # not retried
        self.assertEqual(run.failures(), [run.tests[1]])
        saved = json.loads(Path(self.dir, "result.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["tests"][0]["attempts"], 2)

    def test_a_second_timeout_is_a_real_bug(self):
        run = self.run_of(result("slow page", TestStatus.timed_out, Classification.timeout))
        self.retry(run, [result("slow page", TestStatus.timed_out, error="Timeout 30000ms exceeded")])
        t = run.tests[0]
        self.assertEqual((t.classification, t.attempts), (Classification.real_bug, 2))
        self.assertTrue(t.note.startswith("timed out on both tries"))

    def test_another_failure_on_the_retry_is_classified_by_the_rules(self):
        run = self.run_of(result("slow page", TestStatus.timed_out, Classification.timeout))
        self.retry(run, [result("slow page", TestStatus.failed, error="expect(locator).toHaveText(expected) failed")])
        self.assertEqual(run.tests[0].classification, Classification.real_bug)
        self.assertTrue(run.tests[0].note.startswith("rule assertion"))

    def test_runs_only_once(self):
        run = self.run_of(result("slow page", TestStatus.timed_out, Classification.timeout))
        self.retry(run, [result("slow page", TestStatus.timed_out)])
        run.tests[0].classification = Classification.timeout  # even if something marks it timeout again
        rp = self.retry(run, [result("slow page", TestStatus.passed)])
        rp.assert_not_called()

    def test_nothing_to_retry_runs_nothing(self):
        run = self.run_of(result("ok", TestStatus.passed),
                          result("pending", TestStatus.skipped, Classification.deployment_pending))
        self.retry(run, []).assert_not_called()

    def test_a_retry_that_did_not_run_the_test_says_so(self):
        run = self.run_of(result("slow page", TestStatus.timed_out, Classification.timeout))
        self.retry(run, [], status=RunStatus.timed_out)
        t = run.tests[0]
        self.assertEqual((t.classification, t.attempts), (Classification.timeout, 2))
        self.assertIn("the retry did not run it: stopped", t.note)

    def test_same_title_in_two_describe_blocks_gets_its_own_result(self):
        run = self.run_of(result("loads", TestStatus.timed_out, Classification.timeout, line=3),
                          result("loads", TestStatus.timed_out, Classification.timeout, line=9))
        self.retry(run, [result("loads", TestStatus.passed, line=3), result("loads", TestStatus.timed_out, line=9)])
        self.assertEqual([t.classification for t in run.tests], [None, Classification.real_bug])
        self.assertEqual([t.test_id for t in run.tests], ["a.spec.ts:3", "a.spec.ts:9"])

    def test_a_retry_the_spec_skipped_is_not_classified(self):
        run = self.run_of(result("slow page", TestStatus.timed_out, Classification.timeout))
        self.retry(run, [result("slow page", TestStatus.skipped)])
        t = run.tests[0]
        self.assertEqual((t.classification, t.attempts), (Classification.timeout, 2))
        self.assertIn("the spec skipped it", t.note)

    def test_marked_before_running_so_a_crash_never_leads_to_a_third_run(self):
        run = self.run_of(result("slow page", TestStatus.timed_out, Classification.timeout))
        with mock.patch.object(timeout_retry, "run_playwright", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                asyncio.run(timeout_retry.retry_timeouts(run, self.specs))
        self.assertEqual(run.tests[0].attempts, 2)
        self.retry(run, [result("slow page", TestStatus.passed)]).assert_not_called()


if __name__ == "__main__":
    unittest.main()
