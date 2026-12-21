"""T-104 the Jira board: Kanban or Scrum, every task tracked, bugs filed where new work starts, and tasks moved to Done
only when their related tests all passed. Only Jira's HTTP answers are faked, by a small Jira with a real workflow."""
import asyncio
import unittest
from unittest import mock

import httpx

from backend import jira_board, ticket_service
from backend.agent_db import Approval, TestResultRow, TestRun, Ticket
from backend.db import JiraBoard, JiraTask, Project, SessionLocal, User
from backend.jira_board import Seen, judge
from backend.test_selection import words_of

from .test_crud import count, row
from .test_tickets import TicketRunCase

TODO, DOING, REVIEW, DONE, WONT = "1", "2", "3", "4", "5"
STATUSES = {TODO: ("To Do", "new"), DOING: ("In Progress", "indeterminate"), REVIEW: ("In Review", "indeterminate"),
            WONT: ("Won't Do", "done"), DONE: ("Done", "done")}


class SmallJira:
    """Issues with statuses, the steps between them, comments and one active sprint."""

    def __init__(self):
        self.issues: dict[str, dict] = {}
        self.steps = {s: set(STATUSES) for s in STATUSES}
        self.comments: list[tuple[str, str]] = []
        self.moves: list[tuple[str, str]] = []
        self.sprint = {"id": 7, "name": "Sprint 3", "state": "active"}
        self.down: dict[str, int] = {}
        self.first = TODO

    def add(self, key, summary, status=TODO, kind="Task", level=0, sprint=None, component=None):
        self.issues[key] = {"summary": summary, "status": status, "kind": kind, "level": level, "sprint": sprint, "component": component}

    @staticmethod
    def status(sid):
        return {"id": sid, "name": STATUSES[sid][0], "statusCategory": {"key": STATUSES[sid][1]}}

    def __call__(self, method, url, headers=None, params=None, json=None):
        assert headers["Authorization"] == "Bearer atl-token" and "/ex/jira/cloud-1/rest/api/3" in url, url
        path = url.split("/rest/api/3", 1)[1]
        for part, status in self.down.items():
            if part in path:
                return httpx.Response(status, json={})
        if path == "/project/QA/statuses":
            return httpx.Response(200, json=[{"name": "Task", "statuses": [self.status(s) for s in STATUSES]},
                                             {"name": "Bug", "statuses": [self.status(s) for s in STATUSES]}])
        if path == "/field":
            return httpx.Response(200, json=[{"id": "summary"}, {"id": "cf_10", "schema": {"custom": jira_board.SPRINT}}])
        if path == "/search/jql":
            found = [(k, i) for k, i in self.issues.items() if "openSprints" not in params["jql"] or i["sprint"]]
            start = int(params.get("nextPageToken", 0))
            page = found[start:start + 2]  # small pages, so reading every page is really tested
            return httpx.Response(200, json={"issues": [{"key": k, "fields": {
                "summary": i["summary"], "status": self.status(i["status"]), "issuetype": {"name": i["kind"], "hierarchyLevel": i["level"]},
                "assignee": None, "components": [{"name": i["component"]}] if i["component"] else [], "cf_10": [i["sprint"]] if i["sprint"] else None}}
                for k, i in page], **({"nextPageToken": str(start + 2)} if start + 2 < len(found) else {})})
        key = path.split("/")[2]
        issue = self.issues[key]
        if path.endswith("/transitions") and method == "GET":
            return httpx.Response(200, json={"transitions": [{"id": f"t{s}", "to": self.status(s)} for s in self.steps[issue["status"]]]})
        if path.endswith("/transitions"):
            issue["status"] = json["transition"]["id"][1:]
            self.moves.append((key, issue["status"]))
            return httpx.Response(204)
        if path.endswith("/comment"):
            self.comments.append((key, str(json["body"])))
            return httpx.Response(201, json={"id": "1"})
        if method == "PUT":
            assert json["fields"]["cf_10"] == self.sprint["id"]
            issue["sprint"] = self.sprint
            return httpx.Response(204)
        return httpx.Response(200, json={"key": key, "fields": {"status": self.status(issue["status"])}})


class BoardCase(TicketRunCase):
    def setUp(self):
        super().setUp()
        with SessionLocal() as db:
            user = db.get(User, self.uid)
            user.jira_cloud_id, user.atlassian_expires_at = "cloud-1", 4102444800
            db.commit()
        self.jira = SmallJira()
        mock.patch.object(jira_board, "_call", side_effect=self.jira).start()
        jira_board.syncs._fails.clear()

        def create(url, headers, body):  # jira_filing's own request
            key = f"QA-{100 + len(self.jira.issues)}"
            self.jira.add(key, body["fields"]["summary"], self.jira.first, "Bug")
            return httpx.Response(201, json={"key": key})
        self.created = mock.patch("backend.jira_filing._post", side_effect=create).start()

    def tearDown(self):
        with SessionLocal() as db:
            for model in (JiraTask, JiraBoard):
                db.query(model).delete()
            db.commit()
        super().tearDown()

    def connect(self, methodology="kanban", auto_file=True, auto_done=True, **extra):
        res = self.client.post("/api/jira/settings", json={"methodology": methodology, "auto_file": auto_file, "auto_done": auto_done, **extra})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def run_with(self, results, status="completed", kind="playwright", left_out=()):
        """One Run Now press whose tests ended as given: {title: status or (status, classification)}."""
        with SessionLocal() as db:
            a = Approval(project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha="a" * 40, gate="run", approved_by=self.uid)
            db.add(a)
            db.flush()
            run = TestRun(run_id=f"r{a.id}", project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha="a" * 40, kind=kind,
                          environment="staging", base_url="http://localhost", status=status, evidence_dir="x", approval_id=a.id)
            db.add(run)
            db.flush()
            for title, ended in results.items():
                state, kind_of = ended if isinstance(ended, tuple) else (ended, None)
                db.add(TestResultRow(run_id=run.id, test_id=f"t:{title}", title=title, file="shop.spec.ts", line=1, status=state, classification=kind_of))
            db.commit()
            approval = a.id
        return [text for text, _ in jira_board.after_run(self.project_id, approval, [words_of(t) for t in left_out])]


class BoardTests(BoardCase):
    def test_connecting_reads_the_workflow_and_every_task(self):
        for n in range(5):
            self.jira.add(f"QA-{n}", f"Task number {n}", DOING if n else TODO, component="Discounts")
        self.assertFalse(self.client.get("/api/jira").json()["configured"])
        board = self.connect("scrum")
        self.assertEqual([s["name"] for s in board["statuses"]], ["To Do", "In Progress", "In Review", "Won't Do", "Done"])
        self.assertEqual((board["methodology"], board["initial_status"], board["done_status"]), ("scrum", TODO, DONE))
        self.assertEqual((len(board["tasks"]), board["tasks"][0]["module"]), (5, "Discounts"))

    def test_changes_in_jira_follow(self):
        self.jira.add("QA-1", "Discount module")
        self.jira.add("QA-2", "Old work")
        self.connect()
        self.jira.issues["QA-1"]["status"] = REVIEW
        del self.jira.issues["QA-2"]
        tasks = self.client.post("/api/jira/sync").json()["tasks"]
        self.assertEqual([(t["key"], t["status_id"]) for t in tasks], [("QA-1", REVIEW)])

    def test_a_failed_read_keeps_the_tasks_and_says_why(self):
        self.jira.add("QA-1", "Discount module")
        self.connect()
        self.jira.down = {"/search/jql": 500}
        board = self.client.post("/api/jira/sync").json()
        self.assertEqual(len(board["tasks"]), 1)
        self.assertIn("500", board["error"])

    def test_bad_settings(self):
        for extra in ({"initial_status": DONE}, {"done_status": DOING}, {"initial_status": "99"}):
            res = self.client.post("/api/jira/settings", json={"methodology": "kanban", "auto_file": True, "auto_done": True, **extra})
            self.assertEqual(res.status_code, 400, extra)
        self.assertEqual(count(JiraBoard), 0)
        self.assertEqual(self.new_client().get("/api/jira").status_code, 401)

    def test_passing_tests_move_the_related_task_to_done(self):
        self.jira.add("QA-1", "Discount Module")
        self.jira.add("QA-2", "Implement wishlist")
        self.jira.add("QA-3", "Discount epic", kind="Epic", level=1)
        self.connect()
        lines = self.run_with({"discount code lowers the total": "passed", "expired discount is refused": "passed"})
        self.assertEqual(self.jira.moves, [("QA-1", DONE)])  # Done, not the other status Jira also counts as done
        self.assertIn("moved to Done in Jira: QA-1", lines[0])
        self.assertIn("All 2 related tests passed on pull request #4 at aaaaaaa", self.jira.comments[0][1])
        self.assertEqual((row(JiraTask, key="QA-1").status, row(JiraTask, key="QA-2").verdict), ("Done", "none"))

    def test_a_failure_never_moves_it_and_says_so_in_jira_once(self):
        self.jira.add("QA-1", "Discount module", REVIEW)
        self.connect()
        results = {"discount code lowers the total": "passed", "expired discount is refused": "failed"}
        self.run_with(results)
        self.run_with(results)
        self.assertEqual((self.jira.moves, self.jira.issues["QA-1"]["status"]), ([], REVIEW))
        self.assertEqual([k for k, _ in self.jira.comments], ["QA-1"])
        self.assertEqual(row(JiraTask).verdict, "failed")

    def test_unproven_work_stays_where_it_is(self):
        self.jira.add("QA-1", "Discount module")
        self.connect()
        passed = {"discount lowers the total": "passed"}
        self.run_with({**passed, "discount expires": ("skipped", "deployment_pending")})
        self.run_with(passed, status="timed_out")
        self.run_with(passed, left_out=["expired discount codes"])
        self.assertEqual(self.jira.moves, [])
        self.assertEqual(row(JiraTask).verdict, "partial")

    def test_switched_off_nothing_is_written(self):
        self.jira.add("QA-1", "Discount module")
        self.connect(auto_file=False, auto_done=False)
        self.run_with({"discount lowers the total": "passed"})
        self.assertEqual((self.jira.moves, self.jira.comments), ([], []))
        self.assertEqual(row(JiraTask).verdict, "passed")

    def test_a_workflow_without_a_direct_step_is_reported(self):
        self.jira.add("QA-1", "Discount module")
        self.jira.steps[TODO] = {DOING}
        self.connect()
        lines = self.run_with({"discount lowers the total": "passed"})
        self.assertIn("Jira did not move: QA-1", lines[0])
        self.assertIn("no direct step", row(JiraTask).note)

    def test_a_person_can_say_what_a_task_is_about(self):
        self.jira.add("QA-1", "SHOP-ZX rollout")
        self.connect()
        task = row(JiraTask).id
        self.assertEqual(self.client.post(f"/api/jira/tasks/{task}/link", json={"words": "a b"}).status_code, 400)
        res = self.client.post(f"/api/jira/tasks/{task}/link", json={"words": " discount "})
        self.assertEqual(res.json()["tasks"][0]["words"], ["discount"])
        self.client.post("/api/jira/sync")  # reading Jira again keeps it
        self.run_with({"discount lowers the total": "passed"})
        self.assertEqual(self.jira.moves, [("QA-1", DONE)])


class BugTests(BoardCase):
    def bug_run(self):
        run_id = self.save_run()
        drafts = asyncio.run(ticket_service.draft_run(run_id, use_model=False))
        with SessionLocal() as db:
            a = Approval(project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha="a" * 40, gate="run", approved_by=self.uid)
            db.add(a)
            db.flush()
            db.query(TestRun).filter(TestRun.run_id == run_id).update({"approval_id": a.id})
            db.commit()
            return a.id, drafts

    def test_bugs_are_filed_in_the_sprint_and_the_first_status(self):
        self.jira.add("QA-1", "Something else", DOING, sprint=self.jira.sprint)
        self.jira.first = DOING  # this workflow creates issues somewhere else than the status the team chose
        self.connect("scrum")
        approval, drafts = self.bug_run()
        lines = [t for t, _ in jira_board.after_run(self.project_id, approval, [])]
        t = row(Ticket, id=drafts[0].id)
        self.assertEqual((t.state, t.decided_by), ("filed", self.uid))
        self.assertEqual((self.jira.issues[t.jira_key]["status"], self.jira.issues[t.jira_key]["sprint"]), (TODO, self.jira.sprint))
        self.assertIn(t.jira_key, lines[0])
        self.assertIn("filed automatically", row(Approval, gate="ticket").note)  # the standing approval is on record

    def test_the_same_failure_is_not_filed_twice_while_it_is_open(self):
        self.connect()
        first, _ = self.bug_run()
        jira_board.after_run(self.project_id, first, [])
        filed = self.created.call_count
        with SessionLocal() as db:  # the next run finds the same bug: a new draft for the same test
            old = db.query(Ticket).first()
            run = TestRun(run_id="again", project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha="b" * 40, kind="playwright",
                          environment="staging", base_url="http://localhost", status="completed", evidence_dir="x")
            a = Approval(project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha="b" * 40, gate="run")
            db.add_all([run, a])
            db.flush()
            run.approval_id = a.id
            db.add(Ticket(project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha="b" * 40, run_id=run.id, test_id=old.test_id,
                          title=old.title, severity=old.severity, basis=old.basis, draft=old.draft, state="draft"))
            db.commit()
            second, key = a.id, old.jira_key
        jira_board.after_run(self.project_id, second, [])
        self.assertEqual(self.created.call_count, filed)
        self.assertEqual([k for k, _ in self.jira.comments], [key])
        self.assertEqual(count(Ticket, jira_key=key), 2)

    def test_a_fixed_bug_is_closed_by_the_test_that_found_it(self):
        self.connect()
        approval, drafts = self.bug_run()
        jira_board.after_run(self.project_id, approval, [])
        t = row(Ticket, id=drafts[0].id)
        with SessionLocal() as db:
            a = Approval(project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha="c" * 40, gate="run")
            db.add(a)
            db.flush()
            run = TestRun(run_id="fixed", project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha="c" * 40, kind="playwright",
                          environment="staging", base_url="http://localhost", status="completed", evidence_dir="x", approval_id=a.id)
            db.add(run)
            db.flush()
            db.add(TestResultRow(run_id=run.id, test_id=t.test_id, title="x", file="x.spec.ts", line=1, status="passed"))
            db.commit()
            fixed = a.id
        jira_board.after_run(self.project_id, fixed, [])
        self.assertIn((t.jira_key, DONE), self.jira.moves)

    def test_without_the_standing_approval_bugs_wait_for_a_person(self):
        self.connect(auto_file=False)
        approval, drafts = self.bug_run()
        jira_board.after_run(self.project_id, approval, [])
        self.created.assert_not_called()
        self.assertEqual(row(Ticket, id=drafts[0].id).state, "draft")


class JudgeTests(unittest.TestCase):
    def test_words_a_test_never_mentions_keep_a_task_open(self):
        t = [Seen("discount lowers the total", words_of("discount lowers the total"), "passed")]
        self.assertEqual(judge({"discount"}, t, [], True).verdict, "passed")
        v = judge({"discount", "loyalty"}, t, [], True)
        self.assertEqual((v.verdict, v.sure), ("partial", False))
        self.assertIn("loyalty", v.note)
        self.assertEqual(judge(set(), t, [], True).verdict, "none")


class ProjectChangeTests(BoardCase):
    def test_disconnecting_forgets_the_board(self):
        self.jira.add("QA-1", "Discount module")
        self.connect()
        self.assertEqual(self.client.post("/api/disconnect").status_code, 204)
        self.assertEqual((count(JiraBoard), count(JiraTask), count(Project)), (0, 0, 0))
