"""Tests for the 3.3 usability session API (serve.py) and report tool."""

import http.client
import importlib.util
import json
import os
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SERVE_PATH = REPO / "skills" / "design-kit" / "scripts" / "serve.py"
REPORT_PATH = REPO / "skills" / "design-kit" / "scripts" / "usability_report.py"

spec = importlib.util.spec_from_file_location("dk_serve33", SERVE_PATH)
serve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(serve)

SYNC_PATH = REPO / "skills" / "design-kit" / "scripts" / "sync_diagrams.py"
sync_spec = importlib.util.spec_from_file_location("dk_sync_diagrams", SYNC_PATH)
sync_diagrams = importlib.util.module_from_spec(sync_spec)
sync_spec.loader.exec_module(sync_diagrams)

report_spec = importlib.util.spec_from_file_location("dk_usability_report", REPORT_PATH)
report = importlib.util.module_from_spec(report_spec)
report_spec.loader.exec_module(report)

DATE = "2026-12-05"


def task(tid="T1", outcome="pass", duration=48000, seq=6, path=None, clicks=5, misclicks=1):
    return {
        "id": tid,
        "startedAt": "2026-12-05T09:01:00.000Z",
        "endedAt": "2026-12-05T09:01:48.000Z" if duration == 48000 else "2026-12-05T09:02:00.000Z",
        "durationMs": duration,
        "clicks": clicks,
        "misclicks": misclicks,
        "path": path or ["login", "po-list"],
        "outcome": outcome,
        "seq": seq,
        "notes": "",
    }


def session(sid="P1", tasks=None, date=DATE):
    return {
        "version": 1,
        "sessionId": sid,
        "date": date,
        "startedAt": date + "T09:00:00.000Z",
        "endedAt": date + "T09:31:12.345Z",
        "device": "mobile",
        "viewport": {"w": 390, "h": 844},
        "appVersion": "1.2",
        "tasks": tasks if tasks is not None else [task()],
        "notes": "",
    }


class UsabilityServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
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

    def post(self, body, content_type="application/json"):
        return self.request("POST", "/_usability/sessions", body, {"Content-Type": content_type})

    def aggregate(self):
        path = self.root / "usability" / f"results-{DATE}.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def test_get_missing_is_empty(self):
        status, headers, body = self.request("GET", f"/_usability/{DATE}.json")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("x-usability-exists"), "0")
        self.assertEqual(body, {"version": 1, "date": DATE, "sessions": []})

    def test_post_appends_a_session(self):
        status, _, body = self.post(session("P1"))
        self.assertEqual(status, 201, body)
        self.assertEqual(body["date"], DATE)
        self.assertEqual(body["sessionId"], "P1")
        stored = self.aggregate()
        self.assertEqual(stored["version"], 1)
        self.assertEqual([item["sessionId"] for item in stored["sessions"]], ["P1"])
        self.assertEqual(self.request("GET", f"/_usability/{DATE}.json")[1].get("x-usability-exists"), "1")

    def test_duplicate_session_is_conflict_with_the_file(self):
        self.post(session("P1"))
        status, _, body = self.post(session("P1"))
        self.assertEqual((status, body["error"]), (409, "duplicate_session"))
        self.assertEqual(body["sessionId"], "P1")
        self.assertEqual([item["sessionId"] for item in body["sessions"]], ["P1"])

    def test_validation_errors(self):
        status, _, body = self.post(session(), content_type="text/plain")
        self.assertEqual((status, body["error"]), (415, "unsupported_media_type"))
        status, _, body = self.request("POST", "/_usability/sessions", b"{",
                                       {"Content-Type": "application/json"})
        self.assertEqual((status, body["error"]), (400, "invalid_json"))
        bad_device = session()
        bad_device["device"] = "watch"
        status, _, body = self.post(bad_device)
        self.assertEqual((status, body["error"]), (400, "invalid_schema"))
        self.assertTrue(body["details"])
        wrong_date = session()
        wrong_date["date"] = "2026-12-06"
        status, _, body = self.post(wrong_date)
        self.assertEqual((status, body["error"]), (400, "invalid_date"))

    def test_too_large(self):
        big = b'{"x":"' + b"a" * (262144) + b'"}'
        status, _, body = self.request("POST", "/_usability/sessions", big, {"Content-Type": "application/json"})
        self.assertEqual((status, body["error"]), (413, "too_large"))
        self.assertEqual(body["max"], 262144)

    def test_wrong_methods(self):
        for method in ("PUT", "DELETE"):
            status, headers, body = self.request(method, "/_usability/sessions", {"version": 1},
                                                 {"Content-Type": "application/json"})
            self.assertEqual((status, body["error"]), (405, "method_not_allowed"), method)
            self.assertEqual(headers.get("allow"), "GET, POST")

    def test_bad_paths_are_not_found(self):
        for path in ("/_usability/../etc.json", "/_usability/%2Fetc%2Fpasswd.json", "/_usability/nope.json"):
            status, _, body = self.request("GET", path)
            self.assertEqual((status, body["error"]), (404, "not_found"), path)

    def test_damaged_aggregate_is_not_overwritten(self):
        directory = self.root / "usability"
        directory.mkdir()
        target = directory / f"results-{DATE}.json"
        target.write_text("{ broken", encoding="utf-8")
        status, _, body = self.request("GET", f"/_usability/{DATE}.json")
        self.assertEqual((status, body["error"]), (500, "damaged_file"))
        status, _, body = self.post(session("P1"))
        self.assertEqual((status, body["error"]), (500, "damaged_file"))
        self.assertEqual(target.read_text(encoding="utf-8"), "{ broken")

    def test_concurrent_posts_keep_both_sessions(self):
        results = []

        def worker(sid):
            status, _, body = self.post(session(sid))
            results.append(status)

        threads = [threading.Thread(target=worker, args=(f"P{i}",)) for i in (1, 2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(sorted(results), [201, 201])
        self.assertEqual(sorted(item["sessionId"] for item in self.aggregate()["sessions"]), ["P1", "P2"])
        self.assertEqual([name for name in os.listdir(self.root / "usability") if name.endswith(".tmp")], [])

    def test_usability_folder_symlinked_outside_root_is_not_served(self):
        outside = Path(tempfile.mkdtemp(prefix="dk-usability-"))
        (outside / f"results-{DATE}.json").write_text("{}", encoding="utf-8")
        os.symlink(outside, self.root / "usability")
        status, _, body = self.request("GET", f"/_usability/{DATE}.json")
        self.assertEqual((status, body["error"]), (404, "not_found"))


class UsabilityReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "usability").mkdir()
        self.markdown = "# Usability\n\nIntro stays.\n\n<!-- RESULTS:START -->\nold table\n<!-- RESULTS:END -->\n\nAfter stays.\n"
        (self.root / "usability-test.md").write_text(self.markdown, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, date, sessions):
        (self.root / "usability" / f"results-{date}.json").write_text(
            json.dumps({"version": 1, "date": date, "sessions": sessions}, ensure_ascii=False),
            encoding="utf-8",
        )

    def run_report(self):
        out = StringIO()
        err = StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = report.main(["--root", str(self.root)])
        return code, out.getvalue(), err.getvalue()

    def test_table_follows_the_schema(self):
        self.write(DATE, [
            session("P1", [task("T1", "pass", 30000, 6, ["login", "po-list"]),
                           task("T2", "fail", 90000, 3, ["po-list", "po-detail", "po-list"])]),
            session("P2", [task("T1", "help", 50000, 4, ["login", "po-list", "po-list"])]),
        ])
        code, _, _ = self.run_report()
        self.assertEqual(code, 0)
        text = (self.root / "usability-test.md").read_text(encoding="utf-8")
        self.assertIn("Intro stays.", text)
        self.assertIn("After stays.", text)
        self.assertIn("| T1 | 1/2 | 40 s | 5.0 | Most lost: po-list (1) | |", text)
        self.assertIn("| T2 | 0/1 | 1 m 30 s | 3.0 | Most lost: po-list (1) | |", text)
        self.assertNotIn("old table", text)

    def test_duplicate_session_keeps_the_newest(self):
        older = session("P1", [task("T1", "fail", 10000, 1)])
        newer = session("P1", [task("T1", "pass", 20000, 7)])
        newer["endedAt"] = "2026-12-05T10:00:00.000Z"
        path = self.root / "usability" / f"results-{DATE}.json"
        path.write_text(json.dumps({"version": 1, "date": DATE, "sessions": [older, newer]}), encoding="utf-8")
        self.run_report()
        text = (self.root / "usability-test.md").read_text(encoding="utf-8")
        self.assertIn("| T1 | 1/1 | 20 s | 7.0 |", text)

    def test_missing_markers_warns_and_writes_nothing(self):
        (self.root / "usability-test.md").write_text("no markers here\n", encoding="utf-8")
        code, _, err = self.run_report()
        self.assertEqual(code, 0)
        self.assertIn("RESULTS:START", err)
        self.assertEqual((self.root / "usability-test.md").read_text(encoding="utf-8"), "no markers here\n")

    def test_invalid_files_are_skipped(self):
        (self.root / "usability" / "results-2026-12-04.json").write_text("{ broken", encoding="utf-8")
        self.write(DATE, [session("P1")])
        code, _, err = self.run_report()
        self.assertEqual(code, 0)
        self.assertIn("skipping", err)
        self.assertIn("| T1 | 1/1 |", (self.root / "usability-test.md").read_text(encoding="utf-8"))

    def test_no_sessions_writes_the_header_only(self):
        code, _, _ = self.run_report()
        self.assertEqual(code, 0)
        text = (self.root / "usability-test.md").read_text(encoding="utf-8")
        self.assertIn("| Task | Success (n/N) | Median time | SEQ |", text)
        self.assertNotIn("| T1 |", text)


if __name__ == "__main__":
    unittest.main()


class FlowSyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_flow_marker_gets_valid_edges_and_standalone_nodes(self):
        design = self.root / "design.md"
        design.write_text(
            "# Design\n\n## Flow\n\n<!-- FLOW:START -->\nold\n<!-- FLOW:END -->\n\nAfter.\n",
            encoding="utf-8",
        )
        mock = self.root / "mock.html"
        mock.write_text(
            """<section class="screen" id="login:mock"><a data-goto="po-list">Go</a></section>
            <section class="screen" id="po-list:mock"><a data-goto="po-detail">Open</a>
              <a data-goto="ghost">Broken</a><a data-goto="none">Nothing</a></section>
            <section class="screen" id="po-detail:mock"><button onclick="showScreen('po-list:mock')">Back</button></section>
            <section class="screen" id="orphan:mock">Alone</section>""",
            encoding="utf-8",
        )
        err = StringIO()
        with redirect_stderr(err):
            self.assertEqual(sync_diagrams.sync_flow(design, mock), 0)
        text = design.read_text(encoding="utf-8")
        self.assertIn("<!-- FLOW:START -->", text)
        self.assertIn("After.", text)
        self.assertNotIn("old", text)
        self.assertIn('n_login["login"] --> n_po_list["po-list"]', text)
        self.assertIn('n_po_list["po-list"] --> n_po_detail["po-detail"]', text)
        self.assertIn('n_po_detail["po-detail"] --> n_po_list["po-list"]', text)
        self.assertNotIn("ghost", text)
        self.assertIn('n_orphan["orphan"]', text)
        # Edges sort by source then target, and every node keeps its base name.
        self.assertLess(text.index("n_login"), text.index("n_po_detail["))
        self.assertIn("flowchart LR", text)

    def test_missing_flow_marker_warns_and_keeps_the_file(self):
        design = self.root / "design.md"
        design.write_text("# Design\n\nNo markers.\n", encoding="utf-8")
        mock = self.root / "mock.html"
        mock.write_text('<section class="screen" id="login:mock"></section>', encoding="utf-8")
        err = StringIO()
        with redirect_stderr(err):
            self.assertEqual(sync_diagrams.sync_flow(design, mock), 0)
        self.assertIn("FLOW:START", err.getvalue())
        self.assertEqual(design.read_text(encoding="utf-8"), "# Design\n\nNo markers.\n")
