"""T-103 roles and permissions: the admin adds people and decides what each may do; the server refuses the rest."""
from unittest import mock

from fastapi.routing import APIRoute
from sqlalchemy import select

from backend import access, analysis_api, drafts_api, jira_board, runs_api, tickets_api, workflow_api
from backend.agent_db import AgentBase, init_agent_db
from backend.db import Project, ProjectMember, SessionLocal, User, engine

from .test_crud import PASSWORD, CrudTestCase, count, row, spec

SPEC = {"name": "a.spec.ts", "text": spec()}


class AccessCase(CrudTestCase):
    def setUp(self):
        AgentBase.metadata.drop_all(engine)
        super().setUp()
        init_agent_db()
        self.admin_id = self.connected_user()
        self.sara = self.new_client()
        self.assertEqual(self.signup("sara@example.com", "Sara", client=self.sara).status_code, 200)

    def add(self, who="sara@example.com", role="tester", **extra):
        res = self.client.post("/api/members", json={"who": who, "role": role, **extra})
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()["id"]

    def joined(self, role="tester", **extra):
        member = self.add(role=role, **extra)
        self.assertEqual(self.sara.post(f"/api/members/{member}/join").status_code, 204)
        return member


class MembersTests(AccessCase):
    def test_an_invitation_gives_nothing_until_it_is_accepted(self):
        self.apply(specs=[SPEC])
        member = self.add()
        self.assertIsNone(self.session(self.sara)["project"])
        waiting = self.sara.get("/api/members/workspaces").json()["items"][1]
        self.assertEqual((waiting["member_id"], waiting["repo"], waiting["admin"], waiting["joined"]), (member, "ada/shop", "Ada Lovelace", False))
        self.assertEqual(self.sara.post("/api/members/open", json={"member_id": member}).status_code, 409)
        self.assertEqual(self.sara.post(f"/api/members/{member}/join").status_code, 204)
        s = self.session(self.sara)
        self.assertEqual((s["project"]["repo"], s["project"]["admin"], len(s["specs"])), ("ada/shop", "Ada Lovelace", 1))
        self.assertIsNone(self.session()["project"]["admin"])

    def test_nobody_else_can_take_an_invitation(self):
        member = self.add()
        eve = self.new_client()
        self.signup("eve@example.com", "Eve", client=eve)
        self.assertEqual(len(eve.get("/api/members/workspaces").json()["items"]), 1)
        for path in ("join", "leave"):
            self.assertEqual(eve.post(f"/api/members/{member}/{path}").status_code, 404)
        self.sara.post(f"/api/members/{member}/join")
        self.assertEqual(eve.post(f"/api/members/{member}/join").status_code, 404)
        self.assertIsNone(self.session(eve)["project"])

    def test_a_github_username_works_as_an_invitation(self):
        with SessionLocal() as db:
            db.scalar(select(User).where(User.email == "sara@example.com")).github_login = "Sara-Dev"
            db.commit()
        member = self.add("@sara-dev")
        self.assertEqual(self.sara.post(f"/api/members/{member}/join").status_code, 204)

    def test_bad_invitations(self):
        for who in ("", "no spaces here", "a@b", "ada@example.com", "ada", "-x"):
            self.assertIn(self.client.post("/api/members", json={"who": who, "role": "tester"}).status_code, (400, 422), who)
        for body in ({"role": "admin"}, {"role": "tester", "permissions": ["own_everything"]}):
            self.assertEqual(self.client.post("/api/members", json={"who": "x@example.com", **body}).status_code, 422)
        self.add()
        self.assertEqual(self.client.post("/api/members", json={"who": "SARA@example.com", "role": "viewer"}).status_code, 409)

    def test_only_the_admin_manages_members_and_the_connection(self):
        member = self.joined(role="project_manager")
        for path, body in (("", {"who": "x@example.com", "role": "tester"}), (f"/{member}", {"role": "tester"}), (f"/{member}/remove", None)):
            self.assertEqual(self.sara.post("/api/members" + path, json=body).status_code, 403, path)
        self.assertEqual(self.sara.post("/api/connect", json={"repo": "x/y", "project_key": "QA"}).status_code, 403)
        self.assertEqual(self.sara.post("/api/disconnect").status_code, 403)
        self.assertEqual(count(Project), 1)
        seen = self.sara.get("/api/members").json()
        self.assertFalse(seen["can_manage"])
        self.assertIsNone(seen["members"][0]["who"])  # addresses are for the admin only

    def test_changes_and_removal_count_at_once(self):
        member = self.joined(role="viewer")
        self.assertEqual(self.apply(self.sara, specs=[SPEC]).status_code, 403)
        res = self.client.post(f"/api/members/{member}", json={"role": "viewer", "permissions": ["manage_tests"]})
        self.assertEqual(res.json()["permissions"], ["view_tests", "manage_tests"])  # editing needs seeing
        self.assertEqual(self.apply(self.sara, specs=[SPEC]).status_code, 200)
        self.assertEqual(self.sara.get("/api/tickets").status_code, 403)
        self.assertEqual(self.client.post(f"/api/members/{member}/remove").status_code, 204)
        self.assertIsNone(self.session(self.sara)["project"])
        self.assertEqual(self.apply(self.sara, specs=[SPEC]).status_code, 409)

    def test_library_stays_hidden_without_permission(self):
        self.apply(specs=[SPEC])
        self.joined(role="viewer", permissions=["view_jira"])
        s = self.session(self.sara)
        self.assertEqual((s["specs"], s["collection"], s["permissions"]), ([], None, ["view_jira"]))

    def test_another_admin_cannot_touch_this_team(self):
        member = self.add()
        bob = self.new_client()
        self.connected_user("bob@example.com", repo="bob/shop", client=bob)
        self.assertEqual(bob.post(f"/api/members/{member}/remove").status_code, 404)
        self.assertEqual(bob.post(f"/api/members/{member}", json={"role": "viewer"}).status_code, 404)

    def test_switching_between_the_own_and_a_shared_project(self):
        bob = self.new_client()
        self.connected_user("bob@example.com", repo="bob/shop", client=bob)
        member = self.add("bob@example.com")
        self.assertEqual(self.session(bob)["project"]["repo"], "bob/shop")
        bob.post(f"/api/members/{member}/join")
        self.assertEqual(self.session(bob)["project"]["repo"], "ada/shop")
        bob.post("/api/members/open", json={"member_id": None})
        s = self.session(bob)
        self.assertEqual((s["project"]["repo"], len(s["permissions"])), ("bob/shop", len(access.PERMISSIONS)))
        bob.post("/api/members/open", json={"member_id": member})
        self.assertEqual(self.session(bob)["project"]["repo"], "ada/shop")
        bob.post(f"/api/members/{member}/leave")
        self.assertEqual(self.session(bob)["project"]["repo"], "bob/shop")

    def test_disconnecting_or_deleting_an_account_leaves_no_access_behind(self):
        self.joined()
        self.assertEqual(self.sara.post("/api/account/delete", json={"password": PASSWORD}).status_code, 204)
        self.assertEqual(count(ProjectMember), 0)
        self.add("x@example.com")
        self.assertEqual(self.client.post("/api/disconnect").status_code, 204)
        self.assertEqual(count(ProjectMember), 0)

    def test_a_member_works_through_the_admins_links(self):
        self.joined()
        with mock.patch("backend.analysis_api.github_access_token", side_effect=lambda db, u: f"token of {u.id}"), \
                mock.patch("backend.analysis_api.repo_pulls.sync") as sync:
            self.assertEqual(self.sara.post("/api/analysis/repo-pulls/sync").status_code, 200)
        self.assertEqual(sync.call_args.args[2], f"token of {self.admin_id}")

    def test_the_whole_tutorial_is_skipped_at_once(self):
        self.client.post("/api/account/guides", json={"page": "risk"})
        for _ in range(2):
            self.assertEqual(self.client.post("/api/account/guides", json={"page": "all"}).status_code, 204)
        self.assertEqual(set(self.session()["guides_seen"]), {"connect", "library", "risk", "tests", "agents", "jira", "team", "security", "profile"})


class EveryRouteTests(AccessCase):
    """A member without any permission gets 403 from every project route, so a new route cannot forget its check."""

    def test_nothing_is_open_without_permission(self):
        self.joined(role="viewer", permissions=[])
        checked = 0
        for module in (analysis_api, runs_api, drafts_api, tickets_api, workflow_api, jira_board):
            for route in module.router.routes:
                assert isinstance(route, APIRoute)
                path = route.path
                for name in route.param_convertors:
                    path = path.replace("{%s}" % name, "1")
                body = {"pr_number": 1, "run_id": "r", "note": "n", "words": "", "methodology": "kanban", "auto_file": False, "auto_done": False}
                method = next(iter(route.methods))
                res = self.sara.request(method, path, params={"pr_number": 1, "path": "x"}, json=body if method == "POST" else None)
                self.assertEqual(res.status_code, 403, f"{method} {path}: {res.text[:200]}")
                checked += 1
        for method, path in (("POST", "/api/library/apply"), ("DELETE", "/api/library/specs/a"), ("DELETE", "/api/library/collection"),
                             ("POST", "/api/team/ship-check")):
            self.assertEqual(self.sara.request(method, path, json={} if method == "POST" else None).status_code, 403, path)
        self.assertGreater(checked, 20)
        self.assertEqual(row(ProjectMember).permissions, "[]")
