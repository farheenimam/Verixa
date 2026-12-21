"""T-047 Coverage gap detection: areas of a change that no test in the Test Library covers, by the same words test
selection (T-040) matches on."""
import json
import unittest

from backend.coverage_gaps import MAX_GAPS, Kind, Priority, detect
from backend.test_selection import RiskInput, select

from .test_run_now import RunNowCase


def spec(*titles: str) -> str:
    body = "".join(f"test('{t}', async ({{ page }}) => {{ await page.goto('/'); }});\n" for t in titles)
    return "import { test, expect } from '@playwright/test';\n" + body


COLLECTION = json.dumps({
    "info": {"name": "Shop API", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
    "item": [{"name": "List orders", "request": {"method": "GET", "url": "{{baseUrl}}/api/orders"}}],
})
LIB = {"checkout.spec.ts": spec("checkout charges the card once"), "login.spec.ts": spec("login with a password")}


def risk(label="Medium", modules=(), areas=(), title="", state="scored") -> RiskInput:
    return RiskInput(risk_label=label, state=state, title=title, modules_touched=list(modules), test_areas=list(areas))


class GapTests(unittest.TestCase):
    def test_an_area_no_test_mentions_is_a_gap_and_a_matched_one_is_covered(self):
        r = detect(risk(modules=["checkout", "wishlist"]), LIB, None)
        self.assertEqual(r.state, "checked")
        self.assertEqual([g.area for g in r.gaps], ["wishlist"])
        self.assertEqual([(c.area, c.by) for c in r.covered], [("checkout", ["checkout.spec.ts"])])
        self.assertIn("wishlist", r.gaps[0].reason)

    def test_a_gap_is_one_selection_would_find_no_test_for(self):
        # the definition: if selection would run nothing for an area alone, detection calls it a gap
        for area in ("wishlist", "checkout", "login", "orders"):
            only = risk(modules=[area])
            chose = select(only, LIB, ("Shop API", COLLECTION)).mode.value == "matched"
            gapped = bool(detect(only, LIB, ("Shop API", COLLECTION)).gaps)
            self.assertNotEqual(chose, gapped, area)

    def test_suggested_test_areas_are_checked_too_and_listed_first(self):
        r = detect(risk(modules=["wishlist"], areas=["coupon codes expire at midnight"]), LIB, None)
        self.assertEqual([(g.area, g.source) for g in r.gaps],
                         [("coupon codes expire at midnight", "test_area"), ("wishlist", "module")])

    def test_api_areas_are_drafted_as_requests_and_the_rest_as_ui_specs(self):
        r = detect(risk(modules=["api/refunds", "wishlist", "backend/routes/shipping"]), LIB, None)
        kinds = {g.area: g.kind for g in r.gaps}
        self.assertEqual(kinds, {"api/refunds": Kind.api, "wishlist": Kind.ui, "backend/routes/shipping": Kind.api})

    def test_the_collection_covers_api_areas(self):
        r = detect(risk(modules=["api/orders"]), LIB, ("Shop API", COLLECTION))
        self.assertEqual(r.gaps, [])
        self.assertEqual(r.covered[0].by, ["Shop API"])

    def test_priority_follows_the_risk_label(self):
        for label, want in (("High", Priority.high), ("Medium", Priority.medium), ("Low", Priority.low)):
            self.assertEqual(detect(risk(label, modules=["wishlist"]), LIB, None).gaps[0].priority, want)

    def test_vague_areas_are_listed_and_never_drafted(self):
        r = detect(risk(modules=["src", "lib/utils", "wishlist"]), LIB, None)
        self.assertEqual(r.vague, ["src", "lib/utils"])
        self.assertEqual([g.area for g in r.gaps], ["wishlist"])

    def test_no_scored_analysis_checks_nothing(self):
        for r in (None, risk(state="needs_human_review"), risk(label=None)):
            report = detect(r, LIB, None)
            self.assertEqual((report.state, report.gaps), ("no_analysis", []))
            self.assertIn("not checked", report.summary())

    def test_an_empty_library_makes_every_area_a_gap(self):
        r = detect(risk(modules=["checkout"]), {}, None)
        self.assertEqual(r.gaps[0].reason, "the Test Library is empty")

    def test_too_many_gaps_are_capped_and_counted(self):
        names = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet"]
        r = detect(risk(modules=names), LIB, None)
        self.assertEqual((len(r.gaps), r.more), (MAX_GAPS, len(names) - MAX_GAPS))
        self.assertIn(f"{len(names)} area(s)", r.summary())

    def test_repeated_areas_count_once(self):
        r = detect(risk(modules=["wishlist", "Wishlist"], areas=["wishlist"]), LIB, None)
        self.assertEqual(len(r.gaps), 1)

    def test_an_area_with_the_same_words_as_a_gap_is_the_same_gap(self):
        # found by the T-051 eval: "src/wishlist" and the suggested area "wishlist" gave two drafts of one test
        r = detect(risk(modules=["src/wishlist"], areas=["wishlist", "wishlist sharing"]), LIB, None)
        self.assertEqual(sorted(g.area for g in r.gaps), ["src/wishlist", "wishlist sharing"])


class GapApiTests(RunNowCase):
    def test_the_endpoint_reads_the_newest_analysis_against_the_library(self):
        self.upload()  # home.spec.ts: "home opens"; the fake analysis touched payments and suggested three areas
        res = self.client.get("/api/runs/gaps?pr_number=4")
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual((body["state"], body["head_sha"]), ("checked", "a" * 40))
        self.assertIn("payments", [g["area"] for g in body["gaps"]])
        self.assertTrue(all(g["kind"] in ("ui", "api") for g in body["gaps"]))

    def test_a_pull_request_never_analysed_reports_no_analysis(self):
        body = self.client.get("/api/runs/gaps?pr_number=77").json()
        self.assertEqual((body["state"], body["gaps"]), ("no_analysis", []))

    def test_signed_out_is_refused(self):
        self.assertEqual(self.new_client().get("/api/runs/gaps?pr_number=4").status_code, 401)
