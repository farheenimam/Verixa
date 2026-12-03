"""T-044: failure classification rules, and the model fallback with its answer checked (the model call is patched)."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend import failure_classifier as fc
from backend.playwright_runner import Classification, PlaywrightRun, RunStatus, TestResult, TestStatus

BASE = dict(test_id="x", title="t", file="a.spec.ts", line=1, status=TestStatus.failed)


def failed(**kw) -> TestResult:
    return TestResult(**{**BASE, **kw})


class RulesTest(unittest.TestCase):
    def test_each_rule_decides_and_cites_its_evidence(self):
        cases = [
            (failed(failed_requests=["POST http://s/checkout answered 500"], error="expect(locator).toBeVisible() failed"),
             Classification.real_bug, "rule server_error: POST http://s/checkout answered 500"),
            (failed(page_errors=["TypeError: total is undefined\n at cart.js:3"]), Classification.real_bug,
             "rule page_error: TypeError: total is undefined"),
            (failed(error="locator.click: Timeout 2000ms exceeded.\nCall log: ..."), Classification.timeout,
             "rule timeout: locator.click: Timeout 2000ms exceeded."),
            (failed(status=TestStatus.timed_out), Classification.timeout, "rule timeout: the test ran out of time"),
            (failed(error="Error: expect(received).toBe(expected)\n\nExpected: \"13.50\"\nReceived: \"9.00\""),
             Classification.real_bug, "rule assertion: Error: expect(received).toBe(expected)"),
        ]
        for test, cls, note in cases:
            self.assertEqual(fc.by_rules(test), (cls, note))

    def test_negative_server_error_beats_timeout_and_a_404_is_no_server_error(self):
        both = failed(failed_requests=["GET http://s/api/cart answered 503"], error="Timeout 5000ms exceeded")
        self.assertEqual(fc.by_rules(both)[0], Classification.real_bug)
        self.assertIsNone(fc.by_rules(failed(failed_requests=["GET http://s/logo.png answered 404"],
                                             error="Error: unexpected state")))

    def test_only_the_app_under_tests_5xx_is_a_server_error(self):
        staging = "http://localhost:8030"
        third_party = failed(failed_requests=["GET https://cdn.analytics.example/tag.js answered 502"],
                             error="Error: expect(received).toBe(expected)\n\nExpected: \"13.50\"\nReceived: \"9.00\"")
        # the CDN's 502 is not this app breaking: the assertion decides, and the note cites the assertion, not the CDN
        self.assertEqual(fc.by_rules(third_party, staging),
                         (Classification.real_bug, "rule assertion: Error: expect(received).toBe(expected)"))
        only_cdn = failed(failed_requests=["GET https://cdn.analytics.example/tag.js answered 500"], error="Error: odd")
        self.assertIsNone(fc.by_rules(only_cdn, staging))           # undecided by rules: model or a person decides
        own = failed(failed_requests=["POST http://localhost:8030/api/checkout answered 500"])
        self.assertEqual(fc.by_rules(own, staging)[0], Classification.real_bug)
        other_port = failed(failed_requests=["GET http://localhost:9999/x answered 500"])
        self.assertIsNone(fc.by_rules(other_port, staging))
        relative = failed(failed_requests=["GET /api/cart answered 503"])  # no host: it is the app's own
        self.assertEqual(fc.by_rules(relative, staging)[0], Classification.real_bug)
        self.assertEqual(fc.by_rules(only_cdn)[0], Classification.real_bug)  # no base address: unchanged behaviour

    def test_only_failed_tests_that_are_not_pending_need_a_class(self):
        self.assertTrue(fc.needs_class(failed()))
        self.assertFalse(fc.needs_class(failed(status=TestStatus.passed)))
        self.assertFalse(fc.needs_class(failed(status=TestStatus.skipped, classification=Classification.deployment_pending)))


class ModelTest(unittest.TestCase):
    def run_one(self, answer):
        run = PlaywrightRun(run_id="r", environment="staging", base_url="http://localhost", status=RunStatus.completed,
                            started_at="now", evidence_dir=tempfile.mkdtemp(), tests=[
                                failed(test_id="1", error="Error: unexpected state api_key=sk_live_abcdefgh12345678"),
                                failed(test_id="2", error="expect(x).toBe(y)"),
                                failed(test_id="3", status=TestStatus.skipped, classification=Classification.deployment_pending)])
        with mock.patch.object(fc, "ask", side_effect=answer) as ask:
            asyncio.run(fc.classify_run(run))
        return run, ask

    def test_ambiguous_goes_to_the_model_with_secrets_hidden(self):
        run, ask = self.run_one(lambda *a, **k: ({"classification": "timeout", "reason": "env slow"}, "m1"))
        self.assertEqual(ask.call_count, 1)  # only the ambiguous test; the assertion was decided by a rule
        prompt = ask.call_args.args[2]
        self.assertNotIn("sk_live_abcdefgh12345678", prompt)
        self.assertIn("[HIDDEN SECRET]", prompt)
        self.assertEqual((run.tests[0].classification, run.tests[0].note), (Classification.timeout, "model m1: env slow"))
        self.assertEqual(run.tests[1].classification, Classification.real_bug)
        self.assertEqual(run.tests[2].classification, Classification.deployment_pending)  # kept
        self.assertTrue((Path(run.evidence_dir) / "result.json").exists())

    def test_negative_a_model_answer_outside_the_schema_or_no_model_leaves_it_for_a_human(self):
        for answer in (lambda *a, **k: ({"classification": "deployment_pending", "reason": "x"}, "m1"),
                       lambda *a, **k: ({"classification": "real_bug", "reason": "x", "extra": 1}, "m1"),
                       RuntimeError("All models failed")):
            run, ask = self.run_one(answer)
            self.assertIsNone(run.tests[0].classification)
            self.assertIn("needs human review", run.tests[0].note or "")
            self.assertEqual(ask.call_count, 1 if isinstance(answer, RuntimeError) else fc.ATTEMPTS)  # D-005 retries

    def test_a_bad_answer_is_asked_again_and_notes_hide_secrets(self):
        answers = iter([({"classification": "maybe"}, "m1"), ({"classification": "real_bug", "reason": "broke"}, "m2")])
        run, ask = self.run_one(lambda *a, **k: next(answers))
        self.assertEqual((ask.call_count, run.tests[0].note), (2, "model m2: broke"))
        t = failed(failed_requests=["GET http://s/api?token=abcdefghijkl1234 answered 500"])
        run = PlaywrightRun(run_id="r", environment="staging", base_url="http://localhost", status=RunStatus.completed,
                            started_at="now", evidence_dir=tempfile.mkdtemp(), tests=[t])
        asyncio.run(fc.classify_run(run))
        self.assertNotIn("abcdefghijkl1234", run.tests[0].note or "")


if __name__ == "__main__":
    unittest.main()
