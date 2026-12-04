"""Tests for the F1 review server (skills/design-kit/scripts/serve.py)."""

import http.client
import importlib.util
import json
import os
import re
import tempfile
import threading
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SERVE_PATH = REPO / "skills" / "design-kit" / "scripts" / "serve.py"

spec = importlib.util.spec_from_file_location("dk_serve", SERVE_PATH)
serve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(serve)

ISO_MS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")


def comment(cid="c-abc123", **overrides):
    base = {
        "id": cid,
        "key": "screen:po-list",
        "author": "Kong",
        "createdAt": "2026-12-04T09:12:00.000Z",
        "updatedAt": "2026-12-04T09:12:00.000Z",
        "status": "open",
        "deleted": False,
        "deletedAt": None,
        "type": "Fix",
        "text": "Move the button",
        "replies": [],
        "component": None,
        "anchor": None,
    }
    base.update(overrides)
    return base


class FeedbackServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.feedback = self.root / "feedback"
        self.feedback.mkdir()
        self.server = serve.make_server(str(self.root), 0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.tmp.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            payload = body
            if body is not None and not isinstance(body, (bytes, str)):
                payload = json.dumps(body).encode("utf-8")
            conn.request(method, path, body=payload, headers=headers or {})
            response = conn.getresponse()
            raw = response.read()
            try:
                parsed = json.loads(raw) if raw else None
            except ValueError:
                parsed = raw
            return response.status, {k.lower(): v for k, v in response.getheaders()}, parsed
        finally:
            conn.close()

    def put(self, page, document, content_type="application/json"):
        return self.request("PUT", f"/_feedback/{page}.json", document, {"Content-Type": content_type})

    def seed(self, page="mock", comments=None):
        status, _, body = self.put(page, {"version": 2, "page": page, "revision": 0, "comments": comments or []})
        self.assertEqual(status, 200, body)
        return body

    # --- endpoints -------------------------------------------------------
    def test_ping(self):
        status, headers, body = self.request("GET", "/_feedback/ping")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("content-type"), "application/json; charset=utf-8")
        self.assertEqual(headers.get("cache-control"), "no-store")
        self.assertEqual(body, {"ok": True, "service": "design-kit-feedback", "version": 2, "pages": ["wireframes", "mock"]})

    def test_get_missing_is_an_empty_document(self):
        status, headers, body = self.request("GET", "/_feedback/mock.json")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("x-feedback-exists"), "0")
        self.assertEqual(body, {"version": 2, "page": "mock", "revision": 0, "updatedAt": None, "comments": []})

    def test_put_success_bumps_revision_and_stamps_time(self):
        seeded = self.seed(comments=[comment()])
        self.assertEqual(seeded["revision"], 1)
        self.assertTrue(ISO_MS.match(seeded["updatedAt"]), seeded["updatedAt"])
        stored = json.loads((self.feedback / "mock.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["revision"], 1)
        self.assertEqual(stored["comments"][0]["id"], "c-abc123")
        status, headers, body = self.request("GET", "/_feedback/mock.json")
        self.assertEqual((status, headers.get("x-feedback-exists")), (200, "1"))
        self.assertEqual(body["revision"], 1)

    def test_stale_revision_returns_the_current_document(self):
        current = self.seed(comments=[comment()])
        status, _, body = self.put("mock", {"version": 2, "page": "mock", "revision": 0, "comments": []})
        self.assertEqual(status, 409)
        self.assertEqual(body["error"], "stale_revision")
        self.assertEqual(body["revision"], current["revision"])
        self.assertEqual(body["comments"], current["comments"])

    def test_too_large(self):
        big = b'{"x":"' + b"a" * (512 * 1024) + b'"}'
        status, _, body = self.request("PUT", "/_feedback/mock.json", big, {"Content-Type": "application/json"})
        self.assertEqual(status, 413)
        self.assertEqual(body, {"error": "too_large", "message": "The document is too large.", "max": 524288})

    def test_unsupported_media_type(self):
        status, _, body = self.put("mock", {"version": 2}, content_type="text/plain")
        self.assertEqual ((status, body["error"]), (415, "unsupported_media_type"))

    def test_invalid_json(self):
        status, _, body = self.request("PUT", "/_feedback/mock.json", b"{", {"Content-Type": "application/json"})
        self.assertEqual((status, body["error"]), (400, "invalid_json"))

    def test_invalid_schema_lists_details(self):
        bad = {"version": 2, "page": "mock", "revision": 0, "comments": [comment(status="blocked")]}
        status, _, body = self.put("mock", bad)
        self.assertEqual((status, body["error"]), (400, "invalid_schema"))
        self.assertTrue(any("status" in d for d in body["details"]), body["details"])

    def test_page_outside_the_allowlist_is_not_found(self):
        for method in ("GET", "PUT"):
            status, _, body = self.request(method, "/_feedback/index.json", {"version": 2} if method == "PUT" else None,
                                           {"Content-Type": "application/json"} if method == "PUT" else None)
            self.assertEqual((status, body["error"]), (404, "not_found"), method)

    def test_traversal_is_refused(self):
        for path in (
            "/_feedback/..%2f..%2fetc%2fpasswd.json",
            "/_feedback/%2Fetc%2Fpasswd.json",
            "/_feedback/../mock.json",
        ):
            status, _, body = self.request("GET", path)
            self.assertEqual(status, 404, path)
            self.assertEqual(body["error"], "not_found", path)

    def test_method_not_allowed(self):
        status, _, body = self.request("POST", "/_feedback/mock.json", {"version": 2}, {"Content-Type": "application/json"})
        self.assertEqual((status, body["error"]), (405, "method_not_allowed"))

    def test_concurrent_put_one_wins_one_conflicts(self):
        current = self.seed()
        results = []

        def worker(cid):
            status, _, body = self.put("mock", {"version": 2, "page": "mock", "revision": current["revision"], "comments": [comment(cid)]})
            results.append(status)

        threads = [threading.Thread(target=worker, args=(f"c-thread{i}",)) for i in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(sorted(results), [200, 409])
        stored = json.loads((self.feedback / "mock.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["revision"], 2)
        self.assertEqual(len(stored["comments"]), 1)

    def test_no_temp_files_and_markdown_is_untouched(self):
        notes = self.feedback / "wireframes.md"
        notes.write_text("# exported\n", encoding="utf-8")
        self.seed()
        self.put("wireframes", {"version": 2, "page": "wireframes", "revision": 0, "comments": []})
        leftovers = [name for name in os.listdir(self.feedback) if name.endswith(".tmp")]
        self.assertEqual(leftovers, [])
        self.assertEqual(notes.read_text(encoding="utf-8"), "# exported\n")
        self.assertEqual(sorted(os.listdir(self.feedback)), ["mock.json", "wireframes.json", "wireframes.md"])

    def test_static_file_is_served_without_a_directory_listing(self):
        (self.root / "mock.html").write_text("<!doctype html><title>x</title>", encoding="utf-8")
        status, headers, _ = self.request("GET", "/mock.html")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("content-type", ""))
        status, _, body = self.request("GET", "/feedback/")
        self.assertEqual(status, 404)
        self.assertEqual(body["error"], "not_found")


if __name__ == "__main__":
    unittest.main()
