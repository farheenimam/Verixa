"""Production delivery of the website: compression, caching, security headers, and what search engines and social
cards read (robots.txt, sitemap.xml, canonical link, Open Graph, structured data). The pages are served from the build
in frontend/dist, which scripts/verify builds first."""
import json
import re
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from backend import main
from backend.main import app
from backend.settings import settings


@unittest.skipUnless((main.FRONTEND / "index.html").exists(), "needs the frontend build (npm run build)")
class WebDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        main._public_html.cache_clear()
        self.addCleanup(main._public_html.cache_clear)

    def test_text_is_compressed_and_media_is_not(self):
        res = self.client.get("/", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(res.headers.get("content-encoding"), "gzip")
        video = self.client.get("/assets/video/verixa-intro.mp4", headers={"Accept-Encoding": "gzip", "Range": "bytes=0-99"})
        self.assertEqual(video.status_code, 206)
        self.assertNotIn("content-encoding", video.headers)  # a range must be the bytes asked for
        self.assertEqual(len(video.content), 100)

    def test_built_files_are_cached_for_a_year_and_pages_are_checked_again(self):
        html = self.client.get("/").text
        built = re.findall(r'(?:src|href)="(/assets/[^"]+-[A-Za-z0-9_-]{8}\.(?:js|css))"', html)
        self.assertTrue(built)
        for path in built:
            self.assertEqual(self.client.get(path).headers["cache-control"], "public, max-age=31536000, immutable", path)
        self.assertIn("immutable", self.client.get("/assets/fonts/inter-latin-400-normal.woff2").headers["cache-control"])
        self.assertEqual(self.client.get("/assets/verixa-logo.webp").headers["cache-control"], "public, max-age=86400")
        self.assertEqual(self.client.get("/").headers["cache-control"], "no-cache")
        self.assertEqual(self.client.get("/api/session").headers["cache-control"], "no-store")  # never the account's answers
        self.assertNotIn("public", self.client.get("/assets/nope-12345678.js").headers.get("cache-control", ""))

    def test_security_headers_on_every_answer(self):
        for path in ("/", "/login", "/api/session", "/robots.txt"):
            h = self.client.get(path).headers
            self.assertEqual(h["x-content-type-options"], "nosniff", path)
            self.assertIn("camera=()", h["permissions-policy"], path)
            self.assertEqual(h["cross-origin-resource-policy"], "same-origin", path)
            self.assertIn("frame-ancestors 'none'", h["content-security-policy"], path)
            self.assertNotIn("fonts.googleapis", h["content-security-policy"], path)  # fonts come from this site only
        self.assertEqual(self.client.get("/login").headers["cross-origin-opener-policy"], "same-origin")

    def test_https_adds_hsts_with_subdomains(self):
        with mock.patch.object(main, "HTTPS", True):
            self.assertEqual(self.client.get("/").headers["strict-transport-security"], "max-age=31536000; includeSubDomains")

    def test_robots_and_sitemap_list_only_public_pages_at_the_public_address(self):
        with mock.patch.object(settings, "public_url", "https://verixa.example"):
            robots = self.client.get("/robots.txt").text
            sitemap = self.client.get("/sitemap.xml")
        for private in ("/api/", "/auth/", "/verixa_prototype.html", "/trace-viewer/", "/login", "/webhooks/"):
            self.assertIn(f"Disallow: {private}", robots)
        self.assertIn("Sitemap: https://verixa.example/sitemap.xml", robots)
        self.assertEqual(sitemap.headers["content-type"], "application/xml")
        locs = re.findall(r"<loc>([^<]+)</loc>", sitemap.text)
        self.assertEqual(locs, ["https://verixa.example/", "https://verixa.example/privacy", "https://verixa.example/terms"])

    def test_the_landing_page_carries_its_canonical_social_cards_and_structured_data(self):
        with mock.patch.object(settings, "public_url", "https://verixa.example/"):
            html = self.client.get("/").text
        self.assertNotIn("__PUBLIC_URL__", html)
        self.assertIn('<link rel="canonical" href="https://verixa.example/">', html)
        self.assertIn('<meta property="og:image" content="https://verixa.example/assets/og-image.jpg">', html)
        self.assertIn('name="twitter:card" content="summary_large_image"', html)
        self.assertRegex(html, r'<meta name="description" content="[^"]{80,160}">')
        data = json.loads(re.search(r'<script type="application/ld\+json">(.+?)</script>', html).group(1))
        self.assertEqual({n["@type"] for n in data["@graph"]}, {"SoftwareApplication", "Organization", "FAQPage"})
        self.assertEqual(self.client.get("/assets/og-image.jpg").status_code, 200)
        self.assertEqual(json.loads(self.client.get("/site.webmanifest").text)["name"], "Verixa")

    def test_ai_assistants_can_read_the_product_without_javascript(self):
        with mock.patch.object(settings, "public_url", "https://verixa.example"):
            html = self.client.get("/").text
            llms = self.client.get("/llms.txt")
        data = json.loads(re.search(r'<script type="application/ld\+json">(.+?)</script>', html).group(1))
        questions = next(n for n in data["@graph"] if n["@type"] == "FAQPage")["mainEntity"]
        self.assertGreaterEqual(len(questions), 5)
        plain = re.search(r"<noscript>(.+?)</noscript>", html, re.S).group(1)
        for q in questions:
            self.assertIn(q["name"], plain)
            self.assertIn(q["acceptedAnswer"]["text"], plain)
        self.assertTrue(llms.headers["content-type"].startswith("text/plain"))
        self.assertTrue(llms.text.startswith("# Verixa"))
        self.assertIn("https://verixa.example/privacy", llms.text)
        self.assertNotIn("__PUBLIC_URL__", llms.text)

    def test_critical_css_is_in_the_page_and_no_third_party_is_contacted(self):
        html = self.client.get("/").text
        self.assertIn("#pre-load{", html)
        self.assertIn("url(/assets/fonts/inter-latin-400-normal.woff2)", html)  # relative font urls rewritten
        self.assertNotIn('href="/assets/loader.css"', html)
        # every script, style, image and font from this site (the canonical and social links are addresses, not loads)
        self.assertNotRegex(html, r'src="https?://|<link rel="(?:stylesheet|preload|modulepreload|icon)"[^>]*href="https?://')

    def test_private_pages_are_kept_out_of_search(self):
        self.assertIn('content="noindex, nofollow"', self.client.get("/login").text)
        self.assertIn("/privacy", self.client.get("/privacy").text)  # its canonical link
        self.assertEqual(self.client.get("/index.html").status_code, 200)


if __name__ == "__main__":
    unittest.main()
