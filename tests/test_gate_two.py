"""T-049 gate 2: a drafted test joins the Test Library only when a person approves it; the approval and the library
change are one transaction, recorded in approvals (gate "tests"); an edited draft is compiled again; a decided draft
cannot be decided again; another account sees and decides nothing."""
import asyncio
import json

from backend import draft_service
from backend.agent_db import Approval, TestDraft
from backend.db import Collection, SpecFile

from .test_crud import count, row
from .test_run_now import RunNowCase

COLLECTION = json.dumps({
    "info": {"name": "Shop API", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
    "item": [{"name": "List orders", "request": {"method": "GET", "url": "{{baseUrl}}/api/orders"}}],
})


class GateTwoCase(RunNowCase):
    def setUp(self):
        super().setUp()
        self.upload()  # home.spec.ts
        self.drafts = asyncio.run(draft_service.draft_pr(self.project_id, "ada/shop", 4, use_model=False))[1]
        self.ui = next(d for d in self.drafts if d.kind == "ui")

    def tearDown(self):
        from backend.db import SessionLocal
        with SessionLocal() as db:
            db.query(TestDraft).delete()
            db.commit()
        super().tearDown()

    def approve(self, draft_id, content=None, client=None):
        return (client or self.client).post(f"/api/drafts/{draft_id}/approve", json={} if content is None else {"content": content})

    def reject(self, draft_id, note="not needed", client=None):
        return (client or self.client).post(f"/api/drafts/{draft_id}/reject", json={"note": note})


class GateTwoTests(GateTwoCase):
    def test_nothing_joins_the_library_before_approval(self):
        self.assertEqual(count(SpecFile), 1)
        self.assertEqual(count(Approval), 0)
        self.assertTrue(all(d.state == "pending" for d in self.drafts))

    def test_approving_a_spec_adds_it_and_records_who_approved_which_commit(self):
        res = self.approve(self.ui.id)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["draft"]["state"], "approved")
        spec = row(SpecFile, name=self.ui.name)
        self.assertEqual(spec.content, self.ui.content)
        a = row(Approval, gate="tests")
        self.assertEqual((a.state, a.approved_by, a.pr_number, a.head_sha), ("approved", self.uid, 4, "a" * 40))
        self.assertEqual(row(TestDraft, id=self.ui.id).approval_id, a.id)

    def test_an_edited_draft_is_compiled_again_and_the_edit_is_what_is_saved(self):
        edited = self.ui.content.replace("loads without errors", "opens without errors")
        self.assertEqual(self.approve(self.ui.id, edited).status_code, 200)
        self.assertIn("opens without errors", row(SpecFile, name=self.ui.name).content)

    def test_an_edit_that_does_not_compile_is_refused_and_nothing_is_saved(self):
        broken = self.ui.content.replace("const errors: string[] = [];", "const errors: number = 'x';")
        res = self.approve(self.ui.id, broken)
        self.assertEqual(res.status_code, 422)
        self.assertTrue(any("TS2322" in e for e in res.json()["detail"]["errors"]))
        self.assertEqual((count(SpecFile), count(Approval)), (1, 0))
        self.assertEqual(row(TestDraft, id=self.ui.id).state, "pending")

    def test_an_edit_that_breaks_the_upload_rules_is_refused(self):
        sneaky = self.ui.content + "\nrequire('child_process');\n"
        self.assertEqual(self.approve(self.ui.id, sneaky).status_code, 422)
        self.assertEqual(count(SpecFile), 1)

    def test_a_decided_draft_cannot_be_decided_again(self):
        self.assertEqual(self.approve(self.ui.id).status_code, 200)
        self.assertEqual(self.approve(self.ui.id).status_code, 409)
        self.assertEqual(self.reject(self.ui.id).status_code, 409)
        self.assertEqual(count(Approval), 1)

    def test_rejecting_keeps_the_reason_and_adds_nothing(self):
        res = self.reject(self.ui.id, "  duplicate of   the smoke test ")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["draft"]["note"], "duplicate of the smoke test")
        self.assertEqual(row(Approval, gate="tests").state, "rejected")
        self.assertEqual(count(SpecFile), 1)
        self.assertEqual(self.reject(self.drafts[-1].id, "").status_code, 422)  # a reason is required

    def test_a_name_already_in_the_library_is_refused_without_overwriting(self):
        self.assertEqual(self.apply(specs=[{"name": self.ui.name, "text": self.ui.content.replace("loads", "shows")}]).status_code, 200)
        res = self.approve(self.ui.id)
        self.assertEqual(res.status_code, 409)
        self.assertIn("already has a file", res.json()["detail"])
        self.assertIn("shows", row(SpecFile, name=self.ui.name).content)
        self.assertEqual((count(Approval), row(TestDraft, id=self.ui.id).state), (0, "pending"))

    def test_another_account_cannot_approve_or_reject(self):
        other = self.new_client()
        self.connected_user(email="bob@example.com", repo="bob/other", client=other)
        self.assertEqual(self.approve(self.ui.id, client=other).status_code, 404)
        self.assertEqual(self.reject(self.ui.id, client=other).status_code, 404)
        self.assertEqual(self.approve(self.ui.id, client=self.new_client()).status_code, 401)
        self.assertEqual(count(Approval), 0)

    def test_an_unknown_draft_is_404(self):
        self.assertEqual(self.approve(999999).status_code, 404)


class GateTwoApiDraftTests(GateTwoCase):
    def api_draft(self) -> TestDraft:
        from backend.coverage_gaps import Gap, Kind, Priority
        from backend.test_drafts import draft as make
        d = asyncio.run(make(Gap(area="api/refunds", source="module", kind=Kind.api, priority=Priority.high,
                                 words=["refund"], reason="no request mentions refund"), use_model=False))
        from backend.db import SessionLocal
        with SessionLocal() as db:
            r = TestDraft(project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha="a" * 40, area=d.area,
                          kind="api", priority="high", name=d.name, content=d.content, source="template", compiled=True,
                          state="pending")
            db.add(r)
            db.commit()
            db.refresh(r)
            db.expunge(r)
        return r

    def test_a_request_becomes_the_collection_when_there_is_none(self):
        d = self.api_draft()
        self.assertEqual(self.approve(d.id).status_code, 200)
        col = row(Collection, project_id=self.project_id)
        self.assertEqual(json.loads(col.content)["item"][0]["request"]["url"]["raw"], "{{baseUrl}}/api/refund")

    def test_a_request_joins_the_drafts_folder_of_the_existing_collection(self):
        self.assertEqual(self.apply(collection={"name": "shop.postman_collection.json", "text": COLLECTION}).status_code, 200)
        d = self.api_draft()
        self.assertEqual(self.approve(d.id).status_code, 200)
        data = json.loads(row(Collection, project_id=self.project_id).content)
        self.assertEqual([i["name"] for i in data["item"]], ["List orders", "Verixa drafts"])
        self.assertEqual(data["item"][1]["item"][0]["request"]["url"]["raw"], "{{baseUrl}}/api/refund")
        self.assertEqual(row(Collection, project_id=self.project_id).revision, 2)
