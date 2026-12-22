"""T-073 Jira filing: both filers against a local HTTP server that answers like Jira Cloud's REST API v3 (create issue),
with real requests over a socket. The live check against a real Jira site is a human's: run.py T-073 --manual."""
import base64
import socket
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from backend import jira_filing as jf
from backend.settings import settings

SECRET = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"  # the shape of a GitHub token, made up for the test


class FakeJira:
    """Answers POST /rest/api/3/issue and /ex/jira/<cloud>/rest/api/3/issue like Jira Cloud. Remembers what it got."""

    def __init__(self):
        self.types = {"Bug", "Task"}
        self.app = FastAPI()
        self.got: list[dict] = []
        self.fail_next: list[int] = []  # statuses to answer before succeeding
        self.seq = 100

        async def create(request: Request, cloud: str | None = None):
            body = await request.json()
            auth = request.headers.get("authorization", "")
            self.got.append({"cloud": cloud, "auth": auth, "body": body, "path": request.url.path})
            if self.fail_next:
                status = self.fail_next.pop(0)
                return JSONResponse({"errorMessages": ["temporary"]} if status >= 500 else {}, status)
            ok_auth = auth == "Bearer oauth-token" if cloud else auth == "Basic " + base64.b64encode(b"qa@team.test:api-token").decode()
            if not ok_auth:
                return JSONResponse({"errorMessages": ["Client must be authenticated to access this resource."]}, 401)
            f = body.get("fields", {})
            errors = {}
            if f.get("project", {}).get("key") != "VX":
                errors["project"] = "valid project is required"
            if f.get("issuetype", {}).get("name") not in self.types:
                errors["issuetype"] = "Specify a valid issue type"
            if not f.get("summary"):
                errors["summary"] = "You must specify a summary of the issue."
            if f.get("description", {}).get("type") != "doc":
                errors["description"] = "Operation value must be an Atlassian Document."
            if errors:
                return JSONResponse({"errorMessages": [], "errors": errors}, 400)
            self.seq += 1
            return JSONResponse({"id": str(self.seq), "key": f"VX-{self.seq}", "self": f"http://jira/rest/api/3/issue/{self.seq}"}, 201)

        self.app.post("/rest/api/3/issue")(create)
        self.app.post("/ex/jira/{cloud}/rest/api/3/issue")(create)

    def start(self) -> str:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=port, log_level="error"))
        threading.Thread(target=self.server.run, daemon=True).start()
        for _ in range(100):
            if self.server.started:
                break
            time.sleep(0.05)
        return f"http://127.0.0.1:{port}"

    def stop(self) -> None:
        self.server.should_exit = True


def approved(gate="ticket", state="approved"):
    return SimpleNamespace(gate=gate, state=state)


ISSUE = jf.JiraIssue(project_key="VX", summary="Checkout answers 500  when placing an order",
                     description=f"Root cause: payment timed out.\n\nLog line 12:\n```\nPOST /checkout/place answered 500\ntoken={SECRET}\n```")


class JiraFilingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.jira = FakeJira()
        cls.base = cls.jira.start()
        mock.patch.object(jf, "RETRY_PAUSE", 0).start()

    @classmethod
    def tearDownClass(cls):
        cls.jira.stop()
        mock.patch.stopall()

    def setUp(self):
        self.jira.got.clear()
        self.jira.fail_next.clear()

    def token_filer(self, token="api-token"):
        return jf.ApiTokenFiler(self.base, "qa@team.test", token)

    def test_the_fallback_files_with_basic_auth_and_returns_the_key(self):
        filed = jf.file_approved(approved(), ISSUE, self.token_filer())
        self.assertRegex(filed.key, r"^VX-\d+$")
        self.assertEqual((filed.url, filed.filed_by), (f"{self.base}/browse/{filed.key}", "api_token"))
        body = self.jira.got[-1]["body"]["fields"]
        self.assertEqual((body["project"], body["issuetype"], body["labels"]), ({"key": "VX"}, {"name": "Bug"}, ["verixa"]))
        self.assertEqual(body["summary"], "Checkout answers 500 when placing an order")  # one line, single spaces

    def test_the_official_integration_files_as_the_account(self):
        filer = jf.AtlassianFiler("oauth-token", "cloud-123", "team.atlassian.net", api=self.base)
        filed = jf.file_approved(approved(), ISSUE, filer)
        self.assertEqual(self.jira.got[-1]["path"], "/ex/jira/cloud-123/rest/api/3/issue")
        self.assertEqual((filed.url, filed.filed_by), (f"https://team.atlassian.net/browse/{filed.key}", "atlassian"))

    def test_the_description_is_an_atlassian_document_with_the_log_as_code(self):
        jf.file_approved(approved(), ISSUE, self.token_filer())
        doc = self.jira.got[-1]["body"]["fields"]["description"]
        self.assertEqual((doc["type"], doc["version"]), ("doc", 1))
        kinds = [n["type"] for n in doc["content"]]
        self.assertEqual(kinds, ["paragraph", "paragraph", "codeBlock"])
        self.assertIn("POST /checkout/place answered 500", doc["content"][2]["content"][0]["text"])

    def test_secrets_never_leave_verixa(self):
        jf.file_approved(approved(), ISSUE, self.token_filer())
        sent = str(self.jira.got[-1]["body"])
        self.assertNotIn(SECRET, sent)
        self.assertIn("POST /checkout/place answered 500", sent)  # the evidence itself is kept

    def test_negative_nothing_is_filed_without_an_approved_ticket(self):
        for a in (None, approved(gate="run"), approved(state="pending"), approved(gate="tests")):
            with self.assertRaises(PermissionError):
                jf.file_approved(a, ISSUE, self.token_filer())
        self.assertEqual(self.jira.got, [])  # not one request reached Jira

    def test_a_server_error_is_tried_once_more(self):
        self.jira.fail_next = [503]
        filed = jf.file_approved(approved(), ISSUE, self.token_filer())
        self.assertRegex(filed.key, r"^VX-")
        self.assertEqual(len(self.jira.got), 2)

    def test_two_server_errors_give_up_with_the_status(self):
        self.jira.fail_next = [500, 502]
        with self.assertRaises(jf.JiraError) as caught:
            jf.file_approved(approved(), ISSUE, self.token_filer())
        self.assertEqual(caught.exception.status, 502)
        self.assertEqual(len(self.jira.got), 2)

    def test_bad_credentials_and_bad_fields_are_not_retried_and_say_why(self):
        with self.assertRaises(jf.JiraError) as caught:
            jf.file_approved(approved(), ISSUE, self.token_filer("wrong"))
        self.assertEqual(caught.exception.status, 401)
        self.assertIn("credentials", str(caught.exception))
        wrong = ISSUE.model_copy(update={"project_key": "ZZ"})
        with self.assertRaises(jf.JiraError) as caught:
            jf.file_approved(approved(), wrong, self.token_filer())
        self.assertIn("project: valid project is required", str(caught.exception))
        self.assertEqual(len(self.jira.got), 2)  # one request each

    def test_a_project_without_a_bug_type_gets_a_task_labelled_bug(self):
        self.jira.types = {"Task", "Story", "Epic"}  # Jira's own Kanban template
        try:
            filed = jf.file_approved(approved(), ISSUE, self.token_filer())
        finally:
            self.jira.types = {"Bug", "Task"}
        body = self.jira.got[-1]["body"]["fields"]
        self.assertRegex(filed.key, r"^VX-\d+$")
        self.assertEqual((body["issuetype"], body["labels"]), ({"name": "Task"}, ["verixa", "bug"]))

    def test_jira_out_of_reach_is_a_clear_error(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            dead = f"http://127.0.0.1:{s.getsockname()[1]}"
        with self.assertRaises(jf.JiraError) as caught:
            jf.file_approved(approved(), ISSUE, jf.ApiTokenFiler(dead, "qa@team.test", "api-token"))
        self.assertIn("Could not reach Jira", str(caught.exception))

    def test_issue_fields_are_checked_before_anything_is_sent(self):
        for bad in ({"project_key": "vx"}, {"summary": ""}, {"summary": "x" * 256}):
            with self.assertRaises(ValueError):
                jf.JiraIssue(**{"project_key": "VX", "summary": "s", **bad})
        self.assertEqual(jf.JiraIssue(project_key="VX", summary="s", labels=["needs review", " "]).labels, ["needs-review"])

    def test_filer_for_prefers_the_linked_account_then_the_fallback(self):
        linked = SimpleNamespace(atlassian_token="sealed", jira_cloud_id="cloud-1", jira_site="team.atlassian.net")
        with mock.patch("backend.integrations.atlassian_access_token", return_value="oauth-token"):
            self.assertEqual(jf.filer_for(None, linked).name, "atlassian")
        unlinked = SimpleNamespace(atlassian_token=None, jira_cloud_id=None, jira_site=None)
        with mock.patch.multiple(settings, jira_base_url=self.base, jira_email="qa@team.test", jira_api_token="api-token"):
            self.assertEqual(jf.filer_for(None, unlinked).name, "api_token")
        with mock.patch.multiple(settings, jira_base_url="", jira_email="", jira_api_token=""):
            with self.assertRaises(jf.JiraError):
                jf.filer_for(None, unlinked)  # negative: neither is set up


if __name__ == "__main__":
    unittest.main()
