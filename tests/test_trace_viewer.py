"""T-063 Playwright's Trace Viewer served by Verixa: its pages may frame each other (same origin only), the rest of
the app still refuses to be framed, and nothing outside the viewer folder is served."""
import unittest

from fastapi.testclient import TestClient

from backend.main import TRACE_VIEWER, app


@unittest.skipUnless((TRACE_VIEWER / "index.html").is_file(), "tests/e2e node_modules not installed (CI)")
class TraceViewerTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_viewer_is_served_with_its_own_frame_rules(self):
        page = self.client.get("/trace-viewer/index.html")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.headers["x-frame-options"], "SAMEORIGIN")
        self.assertIn("frame-ancestors 'self'", page.headers["content-security-policy"])
        self.assertIn("script-src 'self';", page.headers["content-security-policy"])  # no inline or remote scripts
        worker = self.client.get("/trace-viewer/sw.bundle.js")
        self.assertEqual(worker.status_code, 200)
        # a worker takes its CSP from its own script: this is what stops ?trace= from loading another host's trace
        self.assertIn("connect-src 'self';", worker.headers["content-security-policy"])

    def test_the_rest_of_the_app_still_refuses_frames_and_paths_stay_inside(self):
        self.assertEqual(self.client.get("/privacy").headers["x-frame-options"], "DENY")
        self.assertIn("frame-ancestors 'none'", self.client.get("/privacy").headers["content-security-policy"])
        for path in ("/trace-viewer/../package.json", "/trace-viewer/%2e%2e/%2e%2e/package.json", "/trace-viewer/no-such.html"):
            self.assertEqual(self.client.get(path).status_code, 404, path)
