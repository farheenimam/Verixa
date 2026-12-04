"""T-073 Jira filing (backend/jira_client.py), with Jira faked at the HTTP boundary only: the request Verixa sends, and
what happens on every kind of answer. One real call on the test project is the manual half of scripts/verify/T-073.py."""
import json
import unittest
from types import SimpleNamespace
from unittest import mock

import httpx
from fastapi import HTTPException

from backend import jira_client

DRAFT = {"summary": "Cart total ignores quantities", "description": "## What failed\nThe total was wrong [error:1].\n\n"
                                                                    "## Evidence\n- error:1 expected 13.50, got 9.00",
         "severity": "critical", "labels": ["verixa-auto", "cart", "x" * 40]}
USER = SimpleNamespace(jira_cloud_id="cloud-1", jira_site="https://shop.atlassian.net")
PROJECT = SimpleNamespace(jira_key="SHOP")


class Answer:
    def __init__(self, status, body=None):
        self.status_code, self.body = status, body

    def json(self):
        if isinstance(self.body, Exception):
            raise self.body
        return self.body


def file(answer=None, *, user=USER, project=PROJECT, raises=None):
    sent = {}

    def post(url, json=None, headers=None, timeout=None):
        sent.update(url=url, json=json, headers=headers)
        if raises:
            raise raises
        return answer
    with mock.patch.object(jira_client, "atlassian_access_token", return_value="tok"), \
            mock.patch.object(jira_client.httpx, "post", side_effect=post):
        return jira_client.file_ticket(None, user, project, DRAFT), sent


class Filing(unittest.TestCase):
    def test_a_ticket_is_filed_as_a_bug_with_its_priority_labels_and_evidence(self):
        result, sent = file(Answer(201, {"key": "SHOP-43"}))
        self.assertEqual(result, {"key": "SHOP-43", "url": "https://shop.atlassian.net/browse/SHOP-43"})
        self.assertEqual(sent["url"], "https://api.atlassian.com/ex/jira/cloud-1/rest/api/3/issue")
        self.assertEqual(sent["headers"]["Authorization"], "Bearer tok")
        f = sent["json"]["fields"]
        self.assertEqual((f["project"], f["issuetype"], f["priority"]), ({"key": "SHOP"}, {"name": "Bug"}, {"name": "Highest"}))
        self.assertEqual(f["summary"], DRAFT["summary"])
        self.assertEqual(f["labels"], ["verixa-auto", "cart", "x" * 30])  # deduplicated, 30 characters at most
        text = json.dumps(f["description"])
        self.assertEqual(f["description"]["type"], "doc")
        self.assertIn("error:1", text)  # the cited evidence reaches the ticket

    def test_each_severity_maps_to_a_jira_priority(self):
        for severity, priority in (("critical", "Highest"), ("high", "High"), ("medium", "Medium"), ("low", "Low"),
                                   ("unknown", "Medium")):
            with self.subTest(severity=severity):
                with mock.patch.dict(DRAFT, {"severity": severity}):
                    _, sent = file(Answer(201, {"key": "SHOP-1"}))
                self.assertEqual(sent["json"]["fields"]["priority"], {"name": priority})

    def test_paragraphs_become_document_paragraphs(self):
        adf = jira_client.format_adf("one\n\ntwo\n\n\nthree")
        self.assertEqual([p["content"][0]["text"] for p in adf["content"]], ["one", "two", "three"])
        self.assertEqual(jira_client.format_adf("")["content"][0]["type"], "paragraph")  # never an empty document


class Refusals(unittest.TestCase):
    """Every failure is an HTTPException the gate turns into filing_failed, so a draft is never lost."""

    def assertRefused(self, status, **kw):
        with self.assertRaises(HTTPException) as ctx:
            file(**kw)
        self.assertEqual(ctx.exception.status_code, status)
        return str(ctx.exception.detail)

    def test_an_expired_sign_in_asks_to_link_again(self):
        self.assertIn("Link your Atlassian account again", self.assertRefused(409, answer=Answer(401, {})))

    def test_jira_refusing_the_ticket_says_why(self):
        self.assertIn("priority", self.assertRefused(502, answer=Answer(400, {"errors": {"priority": "not allowed"}})))

    def test_jira_unreachable(self):
        self.assertIn("Could not reach Jira", self.assertRefused(502, raises=httpx.ConnectError("down")))

    def test_an_unreadable_answer(self):
        self.assertIn("could not be read", self.assertRefused(502, answer=Answer(201, ValueError("not json"))))

    def test_no_cloud_or_no_project_files_nothing(self):
        self.assertRefused(409, answer=Answer(201, {"key": "X"}), user=SimpleNamespace(jira_cloud_id=None, jira_site=""))
        self.assertRefused(409, answer=Answer(201, {"key": "X"}), project=SimpleNamespace(jira_key=None))


if __name__ == "__main__":
    unittest.main()
