"""Tests for the 3.3 usability session API (serve.py) and report tool."""

import http.client
import importlib.util
import json
import re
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
SYNC_PATH = REPO / "skills" / "design-kit" / "scripts" / "sync_diagrams.py"
TASKS_PATH = REPO / "skills" / "design-kit" / "scripts" / "sync_tasks.py"

tasks_spec = importlib.util.spec_from_file_location("dk_sync_tasks", TASKS_PATH)
sync_tasks = importlib.util.module_from_spec(tasks_spec)
tasks_spec.loader.exec_module(sync_tasks)

spec = importlib.util.spec_from_file_location("dk_serve33", SERVE_PATH)
serve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(serve)

report_spec = importlib.util.spec_from_file_location("dk_usability_report", REPORT_PATH)
report = importlib.util.module_from_spec(report_spec)
report_spec.loader.exec_module(report)

sync_spec = importlib.util.spec_from_file_location("dk_sync_diagrams", SYNC_PATH)
sync_diagrams = importlib.util.module_from_spec(sync_spec)
sync_spec.loader.exec_module(sync_diagrams)

DATE = "2026-12-05"


def task(tid="T1", outcome="pass", duration=48000, seq=6, path=None, clicks=5, misclicks=1):
    seconds = duration // 1000
    ended = f"2026-12-05T09:{1 + seconds // 60:02d}:{seconds % 60:02d}.000Z"
    return {
        "id": tid,
        "startedAt": "2026-12-05T09:01:00.000Z",
        "endedAt": ended,
        "durationMs": duration,
        "clicks": clicks,
        "misclicks": misclicks,
        "path": path or ["login", "po-list"],
        "outcome": outcome,
        "seq": seq,
        "notes": "",
    }


def session(state="complete", tasks=None, sid=None, revision=0, date=DATE):
    doc = {
        "version": 1,
        "participant": "P1",
        "revision": revision,
        "state": state,
        "date": date,
        "startedAt": date + "T09:00:00.000Z",
        "device": "mobile",
        "viewport": {"w": 390, "h": 844},
        "appVersion": "1.2",
        "tasks": tasks if tasks is not None else ([task()] if state == "complete" else []),
        "notes": "",
    }
    if state == "complete":
        doc["endedAt"] = date + "T09:31:12.345Z"
    if sid:
        doc["sessionId"] = sid
    return doc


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

    def put(self, sid, body, content_type="application/json"):
        return self.request("PUT", f"/_usability/sessions/{DATE}/{sid}", body, {"Content-Type": content_type})

    def get_record(self, sid):
        return self.request("GET", f"/_usability/sessions/{DATE}/{sid}")

    def aggregate(self):
        return json.loads((self.root / "usability" / f"results-{DATE}.json").read_text(encoding="utf-8"))

    def create(self, state="started"):
        status, _, body = self.post(session(state=state))
        self.assertEqual(status, 201, body)
        return body["sessionId"]

    def test_create_at_start_and_resume(self):
        status, _, body = self.post(session(state="started"))
        self.assertEqual(status, 201, body)
        self.assertRegex(body["sessionId"], r"^s_20261205_[0-9]+$")
        self.assertEqual((body["revision"], body["state"]), (0, "started"))
        status, _, record = self.get_record(body["sessionId"])
        self.assertEqual(status, 200)
        self.assertEqual(record["state"], "started")
        self.assertEqual(record["participant"], "P1")
        self.assertEqual(record["tasks"], [])
        self.assertEqual(self.aggregate()["sessions"][0]["sessionId"], body["sessionId"])
        self.assertEqual(self.request("GET", f"/_usability/{DATE}.json")[1].get("x-usability-exists"), "1")

    def test_update_to_complete_then_terminal(self):
        sid = self.create("started")
        body = session(state="complete")
        body["sessionId"] = sid
        status, _, saved = self.put(sid, body)
        self.assertEqual(status, 200, saved)
        self.assertEqual((saved["revision"], saved["state"]), (1, "complete"))
        self.assertEqual(self.get_record(sid)[2]["tasks"][0]["outcome"], "pass")
        status, _, again = self.put(sid, body)
        self.assertEqual((status, again["error"]), (409, "already_complete"))

    def test_stale_revision_returns_the_record(self):
        sid = self.create("started")
        body = session(state="incomplete")
        body["sessionId"] = sid
        self.assertEqual(self.put(sid, body)[0], 200)
        body["revision"] = 0
        status, _, current = self.put(sid, body)
        self.assertEqual((status, current["error"]), (409, "stale_revision"))
        self.assertEqual(current["revision"], 1)
        self.assertEqual(current["session"]["revision"], 1)

    def test_post_alias_updates_for_sendbeacon(self):
        sid = self.create("started")
        body = session(state="incomplete")
        body["sessionId"] = sid
        status, _, saved = self.request("POST", f"/_usability/sessions/{DATE}/{sid}", body,
                                        {"Content-Type": "text/plain"})
        self.assertEqual((status, saved["state"], saved["revision"]), (200, "incomplete", 1))
        body = session(state="complete")
        body["sessionId"] = sid
        body["revision"] = saved["revision"]
        status, _, saved = self.request("POST", f"/_usability/sessions/{DATE}/{sid}", body,
                                        {"Content-Type": "text/plain"})
        self.assertEqual((status, saved["state"], saved["revision"]), (200, "complete", 2))
        status, _, body = self.request("POST", f"/_usability/sessions/{DATE}/{sid}", body,
                                       {"Content-Type": "text/plain"})
        self.assertEqual((status, body["error"]), (409, "already_complete"))

    def test_aggregate_size_limit_is_checked_before_writing(self):
        sid = None
        statuses = []
        for _ in range(40):
            heavy = session(state="started")
            heavy["tasks"] = [task(tid=f"T{i}", duration=60000, seq=1, path=["login"],
                                   clicks=0, misclicks=0) for i in range(1, 21)]
            heavy["tasks"] = [{**row, "notes": "x" * 2000} for row in heavy["tasks"]]
            heavy["notes"] = "y" * 2000
            status, _, payload = self.post(heavy)
            statuses.append(status)
            if status == 413:
                self.assertEqual(payload["error"], "too_large")
                break
        self.assertIn(413, statuses)
        self.assertEqual(self.request("GET", f"/_usability/{DATE}.json")[0], 200)

    def test_head_answers_like_get_on_usability_paths(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("HEAD", f"/_usability/{DATE}.json")
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.read(), b"")
            self.assertGreater(int(response.getheader("Content-Length")), 0)
        finally:
            conn.close()
        sid = self.create("started")
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("HEAD", f"/_usability/sessions/{DATE}/{sid}")
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.read(), b"")
        finally:
            conn.close()

    def test_allow_header_for_the_aggregate_path(self):
        status, headers, body = self.request("DELETE", f"/_usability/{DATE}.json")
        self.assertEqual((status, body["error"]), (405, "method_not_allowed"))
        self.assertEqual(headers.get("allow"), "GET")

    def test_update_media_type_message_mentions_text_plain(self):
        sid = self.create("started")
        body = session(state="incomplete", sid=sid)
        status, _, payload = self.put(sid, body, content_type="text/html")
        self.assertEqual((status, payload["error"]), (415, "unsupported_media_type"))
        self.assertIn("text/plain", payload["message"])

    def test_missing_record_and_bad_paths(self):
        self.assertEqual(self.put("s_20261205_99", {**session("incomplete"), "sessionId": "s_20261205_99"})[0], 404)
        self.assertEqual(self.get_record("s_20261205_99")[0], 404)
        for path in ("/_usability/../etc.json", "/_usability/%2Fetc%2Fpasswd.json", "/_usability/nope.json",
                     "/_usability/sessions/2026-12-05/bad", "/_usability/sessions/nope/s_20261205_1"):
            status, _, body = self.request("GET", path)
            self.assertEqual((status, body["error"]), (404, "not_found"), path)

    def test_pagehide_text_plain_and_transitions(self):
        sid = self.create("started")
        body = session(state="incomplete")
        body["sessionId"] = sid
        body["tasks"] = [task(outcome=None, seq=None)]
        status, _, saved = self.put(sid, body, content_type="text/plain")
        self.assertEqual((status, saved["state"]), (200, "incomplete"))
        body["revision"] = saved["revision"]
        body["state"] = "complete"
        body["tasks"] = [task()]
        body["endedAt"] = DATE + "T09:31:12.345Z"
        status, _, saved = self.put(sid, body)
        self.assertEqual((status, saved["state"], saved["revision"]), (200, "complete", 2))
        back = dict(body)
        back["revision"] = 0
        status, _, payload = self.put(sid, back)
        self.assertEqual((status, payload["error"]), (409, "already_complete"))

    def test_duplicate_provided_session_id(self):
        sid = self.create("started")
        status, _, body = self.post(session(state="started", sid=sid))
        self.assertEqual((status, body["error"]), (409, "duplicate_session"))
        self.assertEqual(body["sessionId"], sid)

    def test_create_validation(self):
        status, _, body = self.post(session(state="started"), content_type="text/plain")
        self.assertEqual((status, body["error"]), (415, "unsupported_media_type"))
        status, _, body = self.request("POST", "/_usability/sessions", b"{", {"Content-Type": "application/json"})
        self.assertEqual((status, body["error"]), (400, "invalid_json"))
        bad = session(state="started")
        bad["device"] = "watch"
        status, _, body = self.post(bad)
        self.assertEqual((status, body["error"]), (400, "invalid_schema"))
        self.assertTrue(body["details"])
        wrong_date = session(state="started")
        wrong_date["date"] = "2026-12-06"
        status, _, body = self.post(wrong_date)
        self.assertEqual((status, body["error"]), (400, "invalid_date"))
        finished = session(state="complete")
        finished["tasks"] = []
        status, _, body = self.post(finished)
        self.assertEqual((status, body["error"]), (400, "invalid_schema"))

    def test_too_large(self):
        big = b'{"x":"' + b"a" * (262144) + b'"}'
        status, _, body = self.request("POST", "/_usability/sessions", big, {"Content-Type": "application/json"})
        self.assertEqual((status, body["error"]), (413, "too_large"))
        self.assertEqual(body["max"], 262144)

    def test_wrong_methods_allow_get_post_put(self):
        for method in ("DELETE", "PATCH"):
            status, headers, body = self.request(method, "/_usability/sessions", {"version": 1},
                                                 {"Content-Type": "application/json"})
            self.assertEqual((status, body["error"]), (405, "method_not_allowed"), method)
            self.assertEqual(headers.get("allow"), "GET, POST, PUT")

    def test_damaged_aggregate_is_not_overwritten(self):
        directory = self.root / "usability"
        directory.mkdir()
        target = directory / f"results-{DATE}.json"
        target.write_text("{ broken", encoding="utf-8")
        self.assertEqual(self.request("GET", f"/_usability/{DATE}.json")[0], 500)
        self.assertEqual(self.post(session(state="started"))[0], 500)
        self.assertEqual(target.read_text(encoding="utf-8"), "{ broken")

    def test_concurrent_create_and_update(self):
        ids = []

        def create_worker():
            status, _, body = self.post(session(state="started"))
            if status == 201:
                ids.append(body["sessionId"])

        threads = [threading.Thread(target=create_worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(len(ids), 2)
        self.assertEqual(len(set(ids)), 2)

        sid = ids[0]
        results = []

        def update_worker():
            body = session(state="incomplete")
            body["sessionId"] = sid
            results.append(self.put(sid, body)[0])

        threads = [threading.Thread(target=update_worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(sorted(results), [200, 409])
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
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = report.main(["--root", str(self.root)])
        return code, out.getvalue(), err.getvalue()

    def test_only_complete_sessions_count(self):
        complete = session("complete", [task("T1", "pass", 30000, 6, ["login", "po-list"]),
                                        task("T2", "fail", 90000, 3, ["po-list", "po-detail", "po-list"])], sid="s_20261205_1")
        incomplete = session("incomplete", [task("T1", "pass", 5000, 4)], sid="s_20261205_2")
        incomplete["tasks"][0].pop("endedAt")
        incomplete["tasks"][0].pop("durationMs")
        incomplete["tasks"][0].pop("outcome")
        incomplete["tasks"][0].pop("seq")
        started = session("started", sid="s_20261205_3")
        self.write(DATE, [complete, incomplete, started])
        code, _, _ = self.run_report()
        self.assertEqual(code, 0)
        text = (self.root / "usability-test.md").read_text(encoding="utf-8")
        self.assertIn("| T1 | 1/1 | 30 s | 6.0 | — | |", text)
        self.assertIn("| T2 | 0/1 | 1 m 30 s | 3.0 | Most lost: po-list (1) | |", text)
        self.assertIn("_Incomplete sessions: 2 (started 1, incomplete 1) — not counted._", text)
        self.assertIn("Intro stays.", text)
        self.assertIn("After stays.", text)

    def test_duplicate_session_keeps_the_newest_revision(self):
        older = session("incomplete", [task("T1", "fail", 10000, 1)], sid="s_20261205_1", revision=0)
        newer = session("complete", [task("T1", "pass", 20000, 7)], sid="s_20261205_1", revision=2)
        self.write(DATE, [older, newer])
        self.run_report()
        text = (self.root / "usability-test.md").read_text(encoding="utf-8")
        self.assertIn("| T1 | 1/1 | 20 s | 7.0 |", text)
        self.assertNotIn("Incomplete sessions", text)

    def test_missing_markers_warns_and_writes_nothing(self):
        (self.root / "usability-test.md").write_text("no markers here\n", encoding="utf-8")
        code, _, err = self.run_report()
        self.assertEqual(code, 0)
        self.assertIn("RESULTS:START", err)
        self.assertEqual((self.root / "usability-test.md").read_text(encoding="utf-8"), "no markers here\n")

    def test_dedupe_is_by_date_and_session_id(self):
        first = session("complete", [task("T1", "pass", 20000, 6)], sid="s_20261205_1")
        second = session("complete", [task("T1", "pass", 40000, 6)], sid="s_20261205_1", date="2026-12-06")
        self.write(DATE, [first])
        self.write("2026-12-06", [second])
        self.run_report()
        text = (self.root / "usability-test.md").read_text(encoding="utf-8")
        self.assertIn("| T1 | 2/2 | 30 s | 6.0 |", text)

    def test_negative_clicks_and_misclicks_are_skipped(self):
        bad = session("complete", sid="s_20261205_8")
        bad["tasks"][0]["clicks"] = -1
        bad["tasks"][0]["misclicks"] = 0
        self.write(DATE, [bad])
        code, _, err = self.run_report()
        self.assertEqual(code, 0)
        self.assertIn("skipping", err)
        self.assertNotIn("| T1 |", (self.root / "usability-test.md").read_text(encoding="utf-8"))
        too_many = session("complete", sid="s_20261205_7")
        too_many["tasks"][0]["clicks"] = 2
        too_many["tasks"][0]["misclicks"] = 5
        self.write(DATE, [too_many])
        code, _, err = self.run_report()
        self.assertIn("skipping", err)

    def test_negative_or_backwards_task_times_are_skipped(self):
        bad = session("complete", sid="s_20261205_9")
        bad["tasks"][0]["endedAt"] = "2026-12-05T08:00:00.000Z"
        bad["tasks"][0]["durationMs"] = -1000
        self.write(DATE, [bad])
        code, _, err = self.run_report()
        self.assertEqual(code, 0)
        self.assertIn("skipping", err)
        self.assertNotIn("| T1 |", (self.root / "usability-test.md").read_text(encoding="utf-8"))

    def test_invalid_files_are_skipped(self):
        (self.root / "usability" / "results-2026-12-04.json").write_text("{ broken", encoding="utf-8")
        self.write(DATE, [session("complete", sid="s_20261205_1")])
        code, _, err = self.run_report()
        self.assertEqual(code, 0)
        self.assertIn("skipping", err)
        self.assertIn("| T1 | 1/1 |", (self.root / "usability-test.md").read_text(encoding="utf-8"))

    def test_no_sessions_writes_the_header_only(self):
        self.run_report()
        text = (self.root / "usability-test.md").read_text(encoding="utf-8")
        self.assertIn("| Task | Success (n/N) | Median time | SEQ |", text)
        self.assertNotIn("| T1 |", text)


class FlowSyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_flow_marker_gets_valid_edges_and_standalone_nodes(self):
        design = self.root / "design.md"
        design.write_text("# Design\n\n## Flow\n\n<!-- FLOW:START -->\nold\n<!-- FLOW:END -->\n\nAfter.\n", encoding="utf-8")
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
        self.assertIn("After.", text)
        self.assertNotIn("old", text)
        self.assertIn('n_login["login"]', text)
        self.assertIn('n_login --> n_po_list', text)
        self.assertIn('n_po_detail --> n_po_list', text)
        self.assertNotIn("ghost", text)
        self.assertIn('n_orphan["orphan"]', text)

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


if __name__ == "__main__":
    unittest.main()


class SyncTasksTest(unittest.TestCase):
    TASKS = {"version": 1, "entry": "login",
             "tasks": [{"id": "T1", "title": "Sign in", "scenario": "Do it",
                        "start": "login", "success": {"screen": "po-list"}}]}
    MOCK = '<html><body><section class="screen" id="login:mock"></section>\n<!-- USABILITY-TASKS:START -->\n<!-- USABILITY-TASKS:END -->\n</body></html>'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.write_tasks()
        (self.root / "mock.html").write_text(self.MOCK, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def write_tasks(self, body=None, fence=True):
        tasks = body if body is not None else json.dumps(self.TASKS)
        text = "# Plan\n\n## Tasks\n\n" + ("```json usability-tasks\n" + tasks + "\n```\n" if fence else "") + "\n## Measures\n"
        (self.root / "usability-test.md").write_text(text, encoding="utf-8")

    def run_sync(self):
        err = StringIO()
        with redirect_stderr(err):
            code = sync_tasks.main(["--root", str(self.root)])
        return code, err.getvalue()

    def test_embed_matches_the_block_and_is_idempotent(self):
        code, err = self.run_sync()
        self.assertEqual(code, 0, err)
        mock = (self.root / "mock.html").read_text(encoding="utf-8")
        embedded = re.search(r'<script[^>]*id="dk-usability-tasks"[^>]*>(.*?)</script>', mock, re.S)
        self.assertIsNotNone(embedded)
        self.assertEqual(json.loads(embedded.group(1)), self.TASKS)
        self.assertIn('<section class="screen" id="login:mock">', mock)
        first = (self.root / "mock.html").read_text(encoding="utf-8")
        code, _ = self.run_sync()
        self.assertEqual(code, 0)
        self.assertEqual((self.root / "mock.html").read_text(encoding="utf-8"), first)

    def test_no_markers_warns_and_leaves_the_file(self):
        mock = "<html><body>no markers</body></html>"
        (self.root / "mock.html").write_text(mock, encoding="utf-8")
        code, err = self.run_sync()
        self.assertEqual(code, 0)
        self.assertIn("markers", err)
        self.assertEqual((self.root / "mock.html").read_text(encoding="utf-8"), mock)

    def test_no_block_warns_and_leaves_the_file(self):
        self.write_tasks(fence=False)
        before = (self.root / "mock.html").read_text(encoding="utf-8")
        code, err = self.run_sync()
        self.assertEqual(code, 0)
        self.assertIn("no ```json usability-tasks", err)
        self.assertEqual((self.root / "mock.html").read_text(encoding="utf-8"), before)

    def test_multiple_blocks_are_an_error(self):
        double = "```json usability-tasks\n" + json.dumps(self.TASKS) + "\n```\n```json usability-tasks\n" + json.dumps(self.TASKS) + "\n```\n"
        (self.root / "usability-test.md").write_text("# Plan\n\n" + double, encoding="utf-8")
        before = (self.root / "mock.html").read_text(encoding="utf-8")
        code, err = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("2 task blocks", err)
        self.assertEqual((self.root / "mock.html").read_text(encoding="utf-8"), before)

    def test_script_end_tag_in_a_string_stays_json_equal(self):
        tasks = dict(self.TASKS)
        tasks["entry"] = "login"
        tasks["tasks"] = [dict(self.TASKS["tasks"][0], scenario="Use </script> safely")]
        self.write_tasks(json.dumps(tasks))
        code, _ = self.run_sync()
        self.assertEqual(code, 0)
        mock = (self.root / "mock.html").read_text(encoding="utf-8")
        embedded = re.search(r'<script[^>]*id="dk-usability-tasks"[^>]*>(.*?)</script>', mock, re.S)
        self.assertEqual(json.loads(embedded.group(1))["tasks"][0]["scenario"], "Use </script> safely")
        self.assertNotIn("</script>", embedded.group(1))
