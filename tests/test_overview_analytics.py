"""T-084 Overview analytics: one endpoint, from saved analyses only (no GitHub or model call), scoped to the account."""
import json
from datetime import datetime, timedelta, timezone

from backend.agent_db import PrFileSnapshot, RiskAssessment
from backend.db import Project, SessionLocal

from .test_crud import CrudTestCase, row

NOW = datetime.now(timezone.utc)


class OverviewAnalytics(CrudTestCase):
    def setUp(self):
        super().setUp()
        self.connected_user(repo="ada/shop")
        self.project = row(Project, repo="ada/shop").id

    def add(self, pr, label, score, author="ada", module="src/pay", state="scored", age_days=0.0, took=12, sha=None,
            files=None, repo="ada/shop", project=None):
        at = NOW - timedelta(days=age_days)
        with SessionLocal() as db:
            r = RiskAssessment(project_id=project or self.project, repo=repo, pr_number=pr, head_sha=sha or f"{pr:040d}",
                               title=f"PR {pr}", author=author, state=state, risk_label=label, score=score, module=module,
                               modules_touched=json.dumps([module]), created_at=at, updated_at=at + timedelta(seconds=took))
            db.add(r)
            db.commit()
            if files:
                db.add(PrFileSnapshot(assessment_id=r.id, head_sha=r.head_sha,
                                      data=json.dumps({"files": [{"path": p, "risk": k} for p, k in files]})))
                db.commit()
            return r.id

    def get(self, days=30, client=None):
        res = (client or self.client).get(f"/api/analysis/overview?days={days}")
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def test_every_section_from_saved_rows(self):
        self.add(1, "Low", 2, sha="a" * 40, age_days=3)            # older push of PR 1
        high = self.add(1, "High", 9, sha="b" * 40, files=[("src/pay/charge.ts", "High"), ("README.md", "Low")])
        self.add(2, "Medium", 5, author="bob", module="src/ui", age_days=1, took=30)
        self.add(3, "High", 7, author="bob", module="src/pay", files=[("src/pay/charge.ts", "Medium")])
        self.add(4, None, None, state="failed", author="bob", took=4)
        data = self.get()
        # developers: latest analysis per PR, so PR 1 counts once as High; most High, then most PRs first
        self.assertEqual([(d["name"], d["High"], d["Medium"], d["Low"], d["total"]) for d in data["developers"]],
                         [("bob", 1, 1, 0, 2), ("ada", 1, 0, 0, 1)])
        self.assertEqual(data["developers"][1]["prs"], [high])  # click-through ids
        self.assertEqual([(m["name"], m["High"], m["total"]) for m in data["modules"]], [("src/pay", 2, 2), ("src/ui", 0, 1)])
        self.assertEqual([(f["name"], f["High"], f["Medium"], f["Low"]) for f in data["files"]],
                         [("src/pay/charge.ts", 1, 1, 0), ("README.md", 0, 0, 1)])
        self.assertEqual(data["scores"], [{"score": 5, "count": 1}, {"score": 7, "count": 1}, {"score": 9, "count": 1}])
        # trend counts every analysis by day, older push included
        self.assertEqual(len(data["trend"]), 30)
        self.assertEqual(sum(d["High"] + d["Medium"] + d["Low"] for d in data["trend"]), 4)
        self.assertEqual(data["trend"][-1]["day"], NOW.date().isoformat())
        self.assertEqual(data["trend"][-4]["Low"], 1)
        s = data["status"]
        self.assertEqual((s["total"], s["scored"], s["failed"], s["success_rate"]), (5, 4, 1, 0.8))
        self.assertEqual(s["median_seconds"], 12.0)
        self.assertEqual([(x["pr_number"], x["score"]) for x in data["leaderboard"]], [(1, 9), (3, 7)])

    def test_the_period_limits_every_section(self):
        self.add(1, "High", 8, age_days=20)
        self.add(2, "Low", 1, age_days=2)
        week = self.get(7)
        self.assertEqual((len(week["trend"]), week["status"]["total"], week["leaderboard"]), (7, 1, []))
        self.assertEqual(self.get(30)["status"]["total"], 2)
        self.assertEqual(self.get(90)["leaderboard"][0]["pr_number"], 1)

    def test_refusals_and_isolation(self):
        self.assertEqual(self.client.get("/api/analysis/overview?days=14").status_code, 422)  # only 7, 30, 90
        self.assertEqual(self.new_client().get("/api/analysis/overview").status_code, 401)
        self.add(1, "High", 9)
        other = self.new_client()
        self.connected_user("bob@example.com", repo="bob/shop", client=other)
        data = self.get(client=other)
        self.assertEqual((data["developers"], data["leaderboard"], data["status"]["total"]), ([], [], 0))
        # rows of a repository connected before are not this screen's
        self.add(5, "High", 9, repo="ada/old")
        self.assertEqual([x["pr_number"] for x in self.get()["leaderboard"]], [1])

    def test_bad_saved_values_are_skipped_not_a_500(self):
        ids = [self.add(n, "High", 8, module=f"m{n}") for n in (1, 2, 3, 4)]
        with SessionLocal() as db:
            for i, (modules, snap) in zip(ids, (('"abc"', "[1, 2]"), ('{"x": 1}', '{"files": [1, {"risk": "High"}]}'),
                                               ("not json", "not json"), ("[5, \"m4\"]", '{"files": "x"}'))):
                db.get(RiskAssessment, i).modules_touched = modules
                db.add(PrFileSnapshot(assessment_id=i, head_sha="x", data=snap))
            db.commit()
        data = self.get()
        self.assertEqual(sorted(m["name"] for m in data["modules"]), ["m1", "m2", "m3", "m4"])
        self.assertEqual(data["files"], [])

    def test_no_project_is_an_empty_answer(self):
        other = self.new_client()
        self.linked_user("cy@example.com", other)
        self.assertEqual(self.get(client=other)["developers"], [])
