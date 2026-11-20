"""T-042: Newman report -> one TestResult per request. No Newman here; scripts/verify/T-042.py runs it for real."""
import json
import tempfile
import unittest
from pathlib import Path

from backend.failure_classifier import by_rules
from backend.newman_runner import _results, _url, prepare, run_newman
from backend.playwright_runner import Classification, RunStatus, TestStatus

URL = {"protocol": "http", "host": ["localhost"], "port": "8030", "path": ["api", "checkout"]}
TOKEN = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJkZW1vIn0.c2lnbmF0dXJlLXZhbHVlLWhlcmU"


def execution(item_id, name, code=200, assertions=(), error=None, body="{}"):
    return {"item": {"id": item_id, "name": name},
            "request": {"method": "POST", "url": URL, "header": [{"key": "Authorization", "value": f"Bearer {TOKEN}"}]},
            "response": {"code": code, "status": "x", "responseTime": 12, "header": [{"key": "Set-Cookie", "value": "s=1"}],
                         "stream": {"type": "Buffer", "data": list(body.encode())}} if code else {},
            "assertions": [{"assertion": a, "error": {"message": m} if m else None} for a, m in assertions],
            **({"requestError": error} if error else {})}


class Report(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        collection = {"item": [{"name": "Shop", "item": [{"id": "a", "name": "Check out"}, {"id": "b", "name": "Health"}]},
                               {"id": "c", "name": "Check out"}]}
        report = {"run": {"executions": [
            execution("a", "Check out", 500, [("status 200", "expected response to have status code 200 but got 500")],
                      body=f'{{"token": "{TOKEN}"}}'),
            execution("b", "Health", 200, [("status 200", None)]),
            execution("c", "Check out", None, error={"code": "ESOCKETTIMEDOUT", "message": "socket hang up"}),
            execution("c", "Check out", 404, [("status 201", "expected 404 to equal 201")]),
        ]}}
        self.tests = _results(report, "shop.json", prepare(collection)[0], self.dir)

    def test_one_result_per_request_with_folder_titles(self):
        self.assertEqual([t.title for t in self.tests], ["Shop / Check out", "Shop / Health", "Check out", "Check out"])
        self.assertEqual([t.line for t in self.tests], [1, 2, 3, 4])
        self.assertEqual(self.tests[1].status, TestStatus.passed)
        self.assertEqual(_url(URL), "http://localhost:8030/api/checkout")

    def test_failures_read_by_the_classification_rules(self):
        server, _, timed, missing = self.tests
        self.assertEqual(server.failed_requests, ["POST http://localhost:8030/api/checkout answered 500"])
        self.assertEqual(by_rules(server)[0], Classification.real_bug)
        self.assertTrue(by_rules(server)[1].startswith("rule server_error"))
        self.assertEqual(timed.status, TestStatus.timed_out)
        self.assertEqual(by_rules(timed)[0], Classification.timeout)
        self.assertEqual(by_rules(missing)[0], Classification.real_bug)  # AssertionError rule
        self.assertTrue(by_rules(missing)[1].startswith("rule assertion"))

    def test_evidence_is_valid_json_with_secrets_hidden(self):
        text = (self.dir / self.tests[0].log).read_text(encoding="utf-8")
        log = json.loads(text)
        self.assertNotIn(TOKEN, text)
        self.assertEqual(log["request"]["headers"]["Authorization"], "[HIDDEN]")
        self.assertEqual(log["response"]["headers"]["Set-Cookie"], "[HIDDEN]")
        self.assertEqual(log["response"]["code"], 500)
        self.assertEqual(log["assertions"][0]["passed"], False)


def req(name, url, body=None):
    return {"name": name, "request": {"method": "POST", "url": url, **({"body": body} if body else {})}}


class Prepare(unittest.TestCase):
    def test_a_real_export_without_ids_gets_folder_titles(self):
        collection = {"item": [{"name": "Cart", "item": [req("Check out", "{{baseUrl}}/a")]},
                               {"name": "Admin", "item": [req("Check out", {"raw": "{{baseUrl}}/b"})]}]}
        titles, problems = prepare(collection)
        self.assertEqual(problems, [])
        self.assertEqual(sorted(titles.values()), ["Admin / Check out", "Cart / Check out"])
        self.assertTrue(all(i["item"][0]["id"] for i in collection["item"]))

    def test_requests_that_leave_staging_or_upload_files_are_refused(self):
        collection = {"item": [req("Prod", "https://shop.example.com/api/orders"),
                               req("Other host var", "{{host}}/api"),
                               req("Local", "http://localhost:8030/api/health"),
                               req("Parts", {"host": ["{{baseUrl}}"], "path": ["api", "health"]}),
                               req("At", "{{baseUrl}}@prod.example.com/api/orders"),
                               req("Glued", "{{baseUrl}}.example.com/x"),
                               req("Upload", "{{baseUrl}}/up", {"mode": "file", "file": {"src": "../.env"}}),
                               req("Form", "{{baseUrl}}/up", {"mode": "formdata", "formdata": [{"key": "f", "type": "file", "src": "x"}]})]}
        problems = prepare(collection)[1]
        joined = " ".join(problems)
        self.assertEqual(len(problems), 6, problems)
        for name in ("Prod", "Other host var", "Upload", "Form", "At", "Glued"):
            self.assertIn(f'"{name}"', joined)
        self.assertNotIn('"Local"', joined)
        self.assertNotIn('"Parts"', joined)

    def test_a_dropped_connection_is_not_a_timeout(self):
        report = {"run": {"executions": [execution("x", "Drop", None, error={"code": "ECONNRESET", "message": "socket hang up"})]}}
        t = _results(report, "c.json", {}, Path(tempfile.mkdtemp()))[0]
        self.assertEqual(t.status, TestStatus.failed)


class Refused(unittest.TestCase):
    def test_production_address_and_bad_collection_are_refused(self):
        root = Path(tempfile.mkdtemp())
        run = run_newman("shop.json", '{"item": []}', "https://www.example.com", run_id="prod", evidence_root=root)
        self.assertEqual(run.status, RunStatus.refused)
        run = run_newman("shop.txt", "not json", "http://localhost:8030", run_id="bad", evidence_root=root)
        self.assertEqual(run.status, RunStatus.refused)
        self.assertIn("shop.txt", run.reason)
        prod = json.dumps({"info": {"name": "p", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
                           "item": [req("Prod", "https://shop.example.com/api/orders")]})
        run = run_newman("shop.json", prod, "http://localhost:8030", run_id="prodreq", evidence_root=root)
        self.assertEqual(run.status, RunStatus.refused)
        self.assertIn('"Prod" does not go to staging', run.reason)


if __name__ == "__main__":
    unittest.main()
