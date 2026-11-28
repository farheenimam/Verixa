"""T-064: only real bugs are bundled for the Report Agent, trimmed, cited and with secrets removed."""
import json
import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from backend import evidence_bundle, run_store
from backend.agent_db import AgentBase, Approval, EvidenceRow, TestResultRow, TestRun, TicketDraftRow
from backend.db import Base, SessionLocal, engine
from backend.evidence_bundle import MAX_LINES, FailureBundle, bundle_run
from backend.playwright_runner import Classification, PlaywrightRun, RunStatus, TestResult, TestStatus

KEY = "sk-" + "Zx9Yw8Vu7Ts6Rq5Po4Nm3Lk2Jh1Gf0Ed"


class BundleCase(unittest.TestCase):
    def setUp(self):
        Base.metadata.create_all(engine)
        AgentBase.metadata.create_all(engine)
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        with SessionLocal() as db:
            for model in (EvidenceRow, TestResultRow, TestRun, TicketDraftRow, Approval):
                db.query(model).delete()
            db.commit()

    def write(self, name, data):
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data) if not isinstance(data, bytes) else "", encoding="utf-8")
        return name

    def result(self, n, status, cls, network=None, console=None):
        log = self.write(f"t{n}/log.json", {"console_all": console or [], "page_errors": [], "navigations": []})
        net = self.write(f"t{n}/net.json", network or [])
        shot = self.write(f"t{n}/shot.png", b"")
        return TestResult(test_id=f"a:{n}", title=f"test {n}", file="a.spec.ts", line=n, status=status, classification=cls,
                          note=f"rule x for {n}", error=f"Error: failed {n} with {KEY}" if status != TestStatus.passed else None,
                          screenshots=[shot], log=log, network=net)

    def save(self, *tests, browser="chromium", run_id="r-bundle"):
        run = PlaywrightRun(run_id=run_id, environment="staging", base_url="http://localhost:8030", browser=browser,
                            status=RunStatus.completed, started_at="2026-11-21T00:00:00+00:00", evidence_dir=str(self.dir),
                            tests=list(tests))
        run_store.save_run(run, repo="ada/shop", pr_number=3)
        return run_id


class Bundles(BundleCase):
    def test_only_real_bugs_reach_the_report_agent(self):
        network = [{"method": "GET", "url": "http://localhost:8030/cart", "type": "document", "status": 200, "ms": 5},
                   {"method": "POST", "url": f"http://localhost:8030/checkout?key={KEY}", "type": "document", "status": 500, "ms": 9}]
        run_id = self.save(self.result(1, TestStatus.failed, Classification.real_bug, network, ["error: boom", "log: hello"]),
                           self.result(2, TestStatus.passed, None),
                           self.result(3, TestStatus.skipped, Classification.deployment_pending),
                           self.result(4, TestStatus.timed_out, Classification.timeout),
                           self.result(5, TestStatus.failed, None))  # a model could not classify it
        bundles = bundle_run(run_id)
        self.assertEqual([b.test_id for b in bundles], ["a:1"])
        b = bundles[0]
        self.assertEqual([x.ref for x in b.lines], ["error:1", "console:1", "network:1", "network:2"])
        self.assertIn("-> 500", b.lines[-1].text)
        self.assertNotIn("log: hello", " ".join(x.text for x in b.lines))  # only errors and warnings from the console
        self.assertEqual([(a.ref, a.kind) for a in b.artifacts], [("screenshot:1", "screenshot")])
        text = b.model_dump_json()
        self.assertNotIn(KEY, text)
        self.assertGreaterEqual(b.secrets_hidden, 2)
        self.assertEqual((b.repo, b.pr_number, b.kind), ("ada/shop", 3, "playwright"))

    def test_long_evidence_is_trimmed_to_the_limit_keeping_the_error(self):
        network = [{"method": "GET", "url": f"http://localhost:8030/p{i}", "type": "xhr", "status": 404, "ms": 1} for i in range(80)]
        b = bundle_run(self.save(self.result(1, TestStatus.failed, Classification.real_bug, network)))[0]
        self.assertEqual(len(b.lines), MAX_LINES)
        self.assertTrue(b.trimmed)
        self.assertEqual(b.lines[0].ref, "error:1")
        self.assertIn("/p79", b.lines[-1].text)  # the most recent kept

    def test_a_key_across_the_cut_is_removed_whole(self):
        url = "http://localhost:8030/" + "a" * 270 + f"?token={KEY}"  # the key straddles the 300 character cut
        network = [{"method": "GET", "url": url, "type": "xhr", "status": 500, "ms": 1}]
        b = bundle_run(self.save(self.result(1, TestStatus.failed, Classification.real_bug, network)))[0]
        text = b.model_dump_json()
        self.assertNotIn(KEY[:12], text)
        self.assertNotIn(KEY[-12:], text)

    def test_without_an_error_line_page_errors_survive_the_trim(self):
        network = [{"method": "GET", "url": f"http://localhost:8030/p{i}", "type": "xhr", "status": 404, "ms": 1} for i in range(80)]
        t = self.result(1, TestStatus.failed, Classification.real_bug, network)
        t.error = None
        self.write("t1/log.json", {"console_all": [], "page_errors": ["TypeError: x is null"], "navigations": []})
        b = bundle_run(self.save(t))[0]
        self.assertEqual(len(b.lines), MAX_LINES)
        self.assertEqual(b.lines[0].ref, "page_error:1")
        self.assertFalse(b.artifacts[0].redacted)

    def test_newman_bundle(self):
        req = self.write("n/001.json", {"request": {"method": "POST", "url": "http://localhost:8030/api/checkout"},
                                        "response": {"code": 500, "status": "Internal Server Error", "time_ms": 30,
                                                     "body": '{"detail":"crash"}'},
                                        "assertions": [{"name": "status 200", "passed": False, "error": "got 500"}]})
        t = TestResult(test_id="c:1", title="Check out", file="c.json", line=1, status=TestStatus.failed,
                       classification=Classification.real_bug, note="rule server_error", log=req, network=req)
        b = bundle_run(self.save(t, browser="newman", run_id="r-bundle-n"))[0]
        self.assertEqual(b.kind, "newman")
        self.assertEqual([x.ref for x in b.lines], ["network:1", "assertion:1", "response:1"])
        self.assertIn("-> 500", b.lines[0].text)

    def test_unknown_run_written_file_and_strict_schema(self):
        self.assertEqual(bundle_run("nope"), [])
        run_id = self.save(self.result(1, TestStatus.failed, Classification.real_bug))
        path = evidence_bundle.write_bundles(run_id)
        self.assertEqual(path, (self.dir / "report-input.json").resolve())
        self.assertNotIn(KEY, path.read_text(encoding="utf-8"))
        data = bundle_run(run_id)[0].model_dump()
        with self.assertRaises(ValidationError):
            FailureBundle.model_validate({**data, "extra": 1})


if __name__ == "__main__":
    unittest.main()
