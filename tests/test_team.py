"""T-101 the project's team from GitHub and Jira, and T-102 the ship check sent to Jira. Only the HTTP answers of GitHub
and Jira are faked; the routes, the reading, the saving, the matching and the webhook are the real code."""
import hashlib
import hmac
import json
from unittest import mock

import httpx
from sqlalchemy import select

from backend import ship_check, team
from backend.agent_db import PullRequest, TestResultRow, TestRun
from backend.db import Project, SessionLocal, TeamMember, User
from backend.settings import settings

from .test_pr_views import REPO, SHA, PrViewsTest as _Base

JIRA = "https://api.atlassian.com/ex/jira/cloud-1/rest/api/3"


class TeamTest(_Base):
    def setUp(self):
        super().setUp()
        team.refreshes._fails.clear()
        self.collaborators = [{"login": "ada", "role_name": "admin"}, {"login": "bob-dev", "role_name": "write"},
                              {"login": "ghost", "role_name": "read"}]
        self.profiles = {"ada": "A. Lovelace", "bob-dev": "Bob Stone", "ghost": None}
        self.roles = {"Administrators": [self.person("acc-ada", "Ada Lovelace")],
                      "Developers": [self.person("acc-bob", "Stone, Bob"), self.person("acc-cy", "Cy Young"),
                                     {"displayName": "qa-team", "actorGroup": {"groupId": "g1", "displayName": "qa-team"}}],
                      "atlassian-addons-project-access": [self.person("app-1", "Some App")]}
        self.status: dict[str, int] = {}  # address part -> status to refuse with
        self.calls: list[tuple[str, str]] = []
        self.sent: list[dict] = []
        for module in (team, ship_check):
            mock.patch.object(module, "_call", side_effect=self.answer).start()
        self.addCleanup(mock.patch.stopall)
        self.row_id = self.own_row()
        with SessionLocal() as db:
            user = db.scalar(select(User))
            user.jira_cloud_id, user.atlassian_expires_at = "cloud-1", 4102444800
            db.commit()

    @staticmethod
    def person(account, name):
        return {"displayName": name, "actorUser": {"accountId": account}}

    def answer(self, method, url, headers=None, params=None, json=None):
        self.calls.append((method, url))
        token = "gh-token" if "api.github.com" in url else "atl-token"
        self.assertEqual(headers["Authorization"], f"Bearer {token}")
        for part, status in self.status.items():
            if part in url:
                return httpx.Response(status, json={})
        page = lambda items: items if (params or {}).get("page", 1) == 1 and not (params or {}).get("startAt") else []  # noqa: E731
        if url.endswith("/collaborators"):
            return httpx.Response(200, json=page(self.collaborators))
        if "/users/" in url:
            return httpx.Response(200, json={"name": self.profiles[url.rsplit("/", 1)[1]]})
        if url.endswith("/myself"):
            return httpx.Response(200, json={"accountId": "acc-ada"})
        if url.endswith("/project/QA/role"):
            return httpx.Response(200, json={r: f"{JIRA}/project/10000/role/{i}" for i, r in enumerate(self.roles)})
        if "/project/QA/role/" in url:
            return httpx.Response(200, json={"actors": list(self.roles.values())[int(url.rsplit("/", 1)[1])]})
        if url.endswith("/user/assignable/search"):
            return httpx.Response(200, json=page([{"accountId": "acc-cy", "displayName": "Cy Young", "accountType": "atlassian"}]))
        if "/properties/" in url:
            self.sent.append(json)
            return httpx.Response(201)
        raise AssertionError(url)

    def refresh(self):
        res = self.client.post("/api/team/refresh")
        self.assertEqual(res.status_code, 200, res.text)
        return {m["name"]: m for m in res.json()["members"]}, res.json()["sources"]

    def test_one_team_from_both_sources(self):
        res = self.client.get("/api/team")
        self.assertEqual(res.status_code, 200, res.text)
        members = {m["name"]: m for m in res.json()["members"]}
        self.assertEqual(set(members), {"Ada Lovelace", "Stone, Bob", "Cy Young", "ghost", "qa-team"})
        ada = members["Ada Lovelace"]  # joined by the linked account, though the two names differ
        self.assertEqual((ada["matched_by"], ada["is_you"], ada["github"]["role"], ada["jira"]["role"]), ("account", True, "Admin", "Administrators"))
        self.assertEqual((members["Stone, Bob"]["matched_by"], members["Stone, Bob"]["github"]["login"]), ("name", "bob-dev"))
        self.assertIsNone(members["Cy Young"]["github"])
        self.assertIsNone(members["ghost"]["jira"])
        self.assertTrue(members["qa-team"]["is_group"])
        count = len(self.calls)
        self.client.get("/api/team")  # fresh: read from the database
        self.assertEqual(len(self.calls), count)

    def test_additions_changes_and_removals_follow(self):
        self.refresh()
        self.collaborators = [{"login": "ada", "role_name": "admin"}, {"login": "bob-dev", "role_name": "maintain"}]
        self.roles["Developers"] = [self.person("acc-bob", "Bob Stone"), self.person("acc-new", "Nia New")]
        members, _ = self.refresh()
        self.assertEqual(set(members), {"Ada Lovelace", "Bob Stone", "Nia New"})
        self.assertEqual(members["Bob Stone"]["github"]["role"], "Maintainer")

    def test_a_failing_source_keeps_its_people_and_says_why(self):
        self.refresh()
        self.status = {"/collaborators": 500}
        self.roles["Developers"] = []
        members, sources = self.refresh()
        self.assertEqual(set(members), {"Ada Lovelace", "Bob Stone", "ghost"})
        self.assertIn("GitHub", sources["github"]["error"])
        self.assertIsNotNone(sources["github"]["synced_at"])
        self.assertIsNone(sources["jira"]["error"])

    def test_without_admin_rights_in_jira_the_assignable_people_are_the_team(self):
        for refusal in ({"/role": 403}, {"/role/": 401}):  # at the list of roles, or at the first role
            self.status = refusal
            members, sources = self.refresh()
            self.assertEqual(members["Cy Young"]["jira"]["role"], "Can be assigned")
            self.assertIsNone(sources["jira"]["error"])

    def test_two_people_with_one_name_are_never_joined(self):
        self.roles["Developers"] = [self.person("acc-1", "Bob Stone"), self.person("acc-2", "Bob Stone")]
        res = self.client.post("/api/team/refresh").json()["members"]
        self.assertEqual(sum(m["name"] == "Bob Stone" for m in res), 3)
        self.assertFalse(any(m["matched_by"] == "name" for m in res))

    def test_the_member_webhook_refreshes_github_only(self):
        self.refresh()
        self.collaborators.append({"login": "newbie", "role_name": "write"})
        self.profiles["newbie"] = "New Bie"
        self.calls.clear()
        body = json.dumps({"action": "added", "repository": {"full_name": REPO}}).encode()
        sign = "sha256=" + hmac.new(settings.webhook_secret.encode(), body, hashlib.sha256).hexdigest()
        res = self.client.post("/webhooks/github", content=body, headers={"X-Hub-Signature-256": sign, "X-GitHub-Event": "member"})
        self.assertEqual(res.status_code, 202)
        self.assertFalse([u for _, u in self.calls if "atlassian" in u])
        with SessionLocal() as db:
            self.assertIsNotNone(db.scalar(select(TeamMember).where(TeamMember.external_id == "newbie")))

    def test_another_account_never_sees_this_team_and_disconnecting_removes_it(self):
        self.refresh()
        other = self.new_client()
        self.linked_user("eve@example.com", client=other)
        self.assertEqual(other.get("/api/team").status_code, 409)
        self.assertEqual(other.post("/api/team/ship-check").status_code, 409)
        self.assertEqual(self.new_client().get("/api/team").status_code, 401)
        self.assertEqual(self.client.post("/api/disconnect").status_code, 204)
        with SessionLocal() as db:
            self.assertEqual(db.scalars(select(TeamMember)).all(), [])

    def test_the_ship_check_sends_the_present_commit_only(self):
        self.refresh()
        with SessionLocal() as db:
            pid = db.scalar(select(Project.id))
            db.add_all([PullRequest(project_id=pid, repo=REPO, number=7, title="qa-12 login, mail x@y.com", state="open", head_sha=SHA,
                                    head_ref="feature/QA-13_refresh", html_url=f"https://github.com/{REPO}/pull/7"),
                        PullRequest(project_id=pid, repo=REPO, number=8, title="AQA-99 other", state="open", head_sha="b" * 40)])
            for run_id, sha, status in (("old", "c" * 40, "failed"), ("now", SHA, "passed")):
                run = TestRun(run_id=run_id, project_id=pid, repo=REPO, pr_number=7, head_sha=sha, kind="playwright",
                              environment="staging", base_url="http://s", status="completed", evidence_dir="x")
                db.add(run)
                db.flush()
                db.add(TestResultRow(run_id=run.id, test_id="t", title="t", file="f", line=1, status=status))
            db.commit()
        res = self.client.post("/api/team/ship-check")
        self.assertEqual(res.status_code, 200, res.text)
        sent = self.sent[0]
        seven, eight = sorted(sent["prs"], key=lambda p: p["number"])
        self.assertEqual((seven["issues"], seven["risk"]), (["QA-12", "QA-13"], "High"))
        self.assertEqual(seven["tests"], {"passed": 1, "failed": 0, "not_run": 0, "complete": True})
        self.assertEqual((eight["issues"], eight["risk"], eight["tests"]), ([], None, None))
        text = json.dumps(sent)
        self.assertNotIn("x@y.com", text)
        self.assertNotIn("acc-ada", text)
        self.assertLess(len(text), 32_768)
        self.status = {"/properties/": 403}
        res = self.client.post("/api/team/ship-check")
        self.assertEqual(res.status_code, 502)
        self.assertIn("administer", res.json()["detail"])

    def test_a_big_project_still_fits_in_a_jira_property(self):
        with SessionLocal() as db:
            project = db.scalar(select(Project))
            db.add_all([PullRequest(project_id=project.id, repo=REPO, number=n, title="é" * 120, state="open", head_sha=f"{n:040x}",
                                    html_url="https://github.com/" + "x" * 400) for n in range(1, 60)])
            db.flush()
            people = [{"name": "ü" * 80, "github": {"role": "Admin"}, "jira": {"role": "r" * 300}} for _ in range(100)]
            self.assertLess(len(json.dumps(ship_check.build(db, project, people))), 32_768)


for _name in dir(_Base):  # the base's own tests run in their own file
    if _name.startswith("test_") and _name not in TeamTest.__dict__:
        setattr(TeamTest, _name, None)
del _Base
