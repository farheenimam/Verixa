"""T-040 Test selection from the risk output, on the real Fernway test content (staging/startup/tests), and wired into
Run Now: execute() runs only the selected spec files and says why."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend import test_service
from backend.agent_db import Approval, RiskAssessment
from backend.db import SessionLocal
from backend.test_selection import Mode, RiskInput, risk_of, select, words_of

from .test_crud import row
from .test_run_now import RunNowCase

ROOT = Path(__file__).resolve().parent.parent
SPECS = {p.name: p.read_text(encoding="utf-8") for p in sorted((ROOT / "staging/startup/tests/playwright").glob("*.spec.ts"))}
COLLECTION = ("fernway.postman_collection.json",
              (ROOT / "staging/startup/tests/postman/fernway.postman_collection.json").read_text(encoding="utf-8"))


def chosen(selection) -> list[str]:
    return [c.name for c in selection.choices if c.run]


class SelectionRulesTests(unittest.TestCase):
    def test_high_risk_runs_the_whole_library(self):
        s = select(RiskInput(risk_label="High", modules_touched=["src/auth"], title="Login"), SPECS, COLLECTION)
        self.assertEqual(s.mode, Mode.all)
        self.assertEqual(len(chosen(s)), len(SPECS) + 1)

    def test_no_assessment_or_one_not_scored_runs_everything(self):
        self.assertEqual(select(None, SPECS, COLLECTION).mode, Mode.all)
        failed = RiskInput(risk_label=None, state="failed", modules_touched=["src/cart"])
        self.assertEqual(len(chosen(select(failed, SPECS, None))), len(SPECS))

    def test_medium_risk_runs_only_the_matching_specs(self):
        s = select(RiskInput(risk_label="Medium", modules_touched=["src/cart"], test_areas=["coupon codes in the cart"],
                             title="Stack coupons"), SPECS, COLLECTION)
        self.assertEqual(s.mode, Mode.matched)
        self.assertIn("cart.spec.ts", chosen(s))
        self.assertNotIn("auth.spec.ts", chosen(s))
        self.assertNotIn("catalog.spec.ts", chosen(s))
        cart = next(c for c in s.choices if c.name == "cart.spec.ts")
        self.assertIn("cart", cart.matched)
        self.assertIn("shares", cart.reason)
        skipped = next(c for c in s.choices if c.name == "auth.spec.ts")
        self.assertIn("nothing in it matches", skipped.reason)

    def test_the_collection_runs_when_its_requests_match(self):
        s = select(RiskInput(risk_label="Low", modules_touched=["src/orders"], title="Order list sorting"), SPECS, COLLECTION)
        self.assertIn(COLLECTION[0], chosen(s))

    def test_plural_and_case_meet(self):
        self.assertEqual(words_of("Payments CATEGORIES"), {"payment", "category"})
        s = select(RiskInput(risk_label="Low", modules_touched=["src/Categories"]), SPECS, None)
        self.assertEqual(chosen(s), ["catalog.spec.ts", "landing.spec.ts"])  # category filter; the landing's categories

    def test_negative_common_words_select_nothing_so_everything_runs(self):
        """A vague title must not match every spec through words like 'test' or 'page', and a change that matches
        nothing never silently skips the library: it falls back to running all of it."""
        self.assertEqual(words_of("Update the test page and fix small things"), {"thing"})
        s = select(RiskInput(risk_label="Low", modules_touched=["docs"], title="Update the test page"), SPECS, COLLECTION)
        self.assertEqual(s.mode, Mode.fallback)
        self.assertEqual(len(chosen(s)), len(SPECS) + 1)
        self.assertIn("no test matched", s.reason)

    def test_summary_names_what_runs_and_what_does_not(self):
        s = select(RiskInput(risk_label="Medium", modules_touched=["src/checkout"]), SPECS, None)
        text = s.summary()
        self.assertIn("checkout.spec.ts", text)
        self.assertIn("not run:", text)

    def test_risk_of_reads_a_saved_row(self):
        saved = RiskAssessment(risk_label="Low", state="scored", title="t", modules_touched=json.dumps(["src/a"]),
                               test_areas="not json")
        r = risk_of(saved)
        self.assertEqual((r.modules_touched, r.test_areas), (["src/a"], []))
        self.assertIsNone(risk_of(None))


class RunNowSelectionTests(RunNowCase):
    """execute() for real with the runners replaced: it hands them only the selected spec files."""

    def run_with(self, label: str, modules: list[str]) -> tuple[dict, list[str]]:
        with SessionLocal() as db:
            a = db.query(RiskAssessment).filter_by(pr_number=4).one()
            a.risk_label, a.state, a.modules_touched, a.test_areas = label, "scored", json.dumps(modules), "[]"
            head = a.head_sha
            approval = Approval(project_id=self.project_id, repo="ada/shop", pr_number=4, head_sha=head, gate="run",
                                approved_by=self.uid, state="running")
            db.add(approval)
            db.commit()
            aid = approval.id
        seen: dict = {}

        def fake_run(specs, base_url, pr_head, **kwargs):
            seen.update(specs)
            from backend.playwright_runner import PlaywrightRun, RunStatus
            return PlaywrightRun(run_id=kwargs["run_id"], environment="staging", base_url=base_url, status=RunStatus.completed,
                                 started_at="2026-12-10T00:00:00+00:00", evidence_dir=tempfile.mkdtemp(prefix="verixa-t040-"))
        with mock.patch.object(test_service, "library", return_value=(SPECS, None)), \
             mock.patch.object(test_service, "run_against_staging", side_effect=fake_run), \
             mock.patch.object(test_service, "staging_down", return_value=None), \
             mock.patch.object(test_service.run_store, "save_run"), mock.patch.object(test_service, "_link"), \
             mock.patch.object(test_service.evidence_bundle, "write_bundles"):
            test_service.RUNNING.add((self.project_id, 4))
            asyncio.run(test_service.execute(aid, self.project_id, "ada/shop", 4, head, self.uid, "http://localhost:8031"))
        self.assertEqual(row(Approval, id=aid).state, "results_ready")
        return seen, [s["text"] for s in test_service.STEPS[aid]]

    def test_medium_risk_runs_only_the_matching_spec_files(self):
        seen, steps = self.run_with("Medium", ["src/checkout"])
        self.assertIn("checkout.spec.ts", seen)
        self.assertNotIn("auth.spec.ts", seen)
        self.assertTrue(any(s.startswith("Test selection (matched)") for s in steps), steps)

    def test_high_risk_runs_every_spec_file(self):
        seen, steps = self.run_with("High", ["src/checkout"])
        self.assertEqual(set(seen), set(SPECS))
        self.assertTrue(any(s.startswith("Test selection (all)") for s in steps), steps)
