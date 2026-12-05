#!/usr/bin/env python3
"""Serve a design-kit project and its shared review feedback (F1, schema 3.2).

Python standard library only. Binds 127.0.0.1 on purpose: the server has no
authentication and is meant for the person at this machine.

    python3 _tools/serve.py [--port 8932] [--root .]

Endpoints (see docs/3.2-schema.md §2):
    GET  /_feedback/ping
    GET  /_feedback/<page>.json
    PUT  /_feedback/<page>.json

`<page>` is limited to ALLOWED_PAGES. Feedback files live in
`<root>/feedback/<page>.json` and are written atomically (temp + fsync +
os.replace). Every other path is served as a static project file.
"""

from __future__ import annotations

import argparse
import json
import shutil
import os
import re
import sys
import tempfile
import threading
from pathlib import Path
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

SERVICE = "design-kit-feedback"
SCHEMA_VERSION = 2
ALLOWED_PAGES = ("wireframes", "mock")
MAX_BODY_BYTES = 512 * 1024
MAX_COMMENTS = 2000
MAX_REPLIES = 50
MAX_TEXT = 8000
MAX_REPLY_TEXT = 4000
MAX_AUTHOR = 60
FEEDBACK_PREFIX = "/_feedback/"
USABILITY_PREFIX = "/_usability/"
USABILITY_SESSIONS_PREFIX = "/_usability/sessions/"
USABILITY_SESSIONS_COLLECTION = "/_usability/sessions"
MAX_SESSION_BYTES = 262144
MAX_SESSIONS = 500
MAX_AGGREGATE_BYTES = 1024 * 1024
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
PARTICIPANT_RE = re.compile(r"^P[0-9]{1,3}$")
TASK_ID_RE = re.compile(r"^T[0-9]+$")
DEVICES = {"desktop", "tablet", "mobile"}
OUTCOMES = {"pass", "help", "fail"}

ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
STATUSES = {"open", "answered", "done"}
TYPES = {"Fix", "Question", "Add", "Remove"}
TRANSIENT_CLASSES = {"pick", "wf-pick", "mk-pick", "comp-hover", "wf-comp-hover", "mk-comp-hover"}
TRANSIENT_DATA = {"data-wf-tab", "data-mk-tab"}

# One lock per page: two PUTs for one page run one after the other, so the
# second sees the new revision and answers 409 instead of corrupting the file.
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(page: str) -> threading.Lock:
    with _locks_guard:
        lock = _locks.get(page)
        if lock is None:
            lock = threading.Lock()
            _locks[page] = lock
        return lock


def _now() -> str:
    """Server time as ISO 8601 UTC with milliseconds."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


ISO_UTC_MS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")


def is_iso(value: object) -> bool:
    """The exact UTC millisecond form the engine writes (verify.py has the
    same rule): 2026-12-04T10:00:00.000Z, with no offset and no short form."""
    if not isinstance(value, str) or not ISO_UTC_MS.match(value):
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def stamp() -> str:
    """A compact UTC stamp for backup names."""
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def empty_document(page: str) -> dict:
    return {"version": SCHEMA_VERSION, "page": page, "revision": 0, "updatedAt": None, "comments": []}


class SchemaError(ValueError):
    def __init__(self, details: list[str]):
        super().__init__("invalid schema")
        self.details = details


def validate_comment(comment: object, where: str) -> list[str]:
    """Rules of docs/3.2-schema.md §1.2, kept in step with verify.py."""
    errors: list[str] = []
    if not isinstance(comment, dict):
        return [f"{where}: must be an object"]
    cid = comment.get("id")
    if not isinstance(cid, str) or not ID_RE.match(cid):
        errors.append(f"{where}.id: must match [A-Za-z0-9_-]{{6,64}}")
    key = comment.get("key")
    if not isinstance(key, str) or not (key.startswith("screen:") or key.startswith("diagram:")):
        errors.append(f'{where}.key: must be "screen:<id>" or "diagram:<title>"')
    author = comment.get("author")
    if not isinstance(author, str) or not 1 <= len(author) <= MAX_AUTHOR:
        errors.append(f"{where}.author: must be 1-{MAX_AUTHOR} characters")
    for field in ("createdAt", "updatedAt"):
        if not is_iso(comment.get(field)):
            errors.append(f"{where}.{field}: must be ISO 8601 UTC")
    status = comment.get("status")
    if status is None:
        if "done" not in comment:
            errors.append(f"{where}.status: required (or a legacy done flag)")
    elif status not in STATUSES:
        errors.append(f"{where}.status: must be open, answered or done")
    if not isinstance(comment.get("deleted", False), bool):
        errors.append(f"{where}.deleted: must be a boolean")
    deleted = comment.get("deleted", False) is True
    if deleted and not is_iso(comment.get("deletedAt")):
        errors.append(f"{where}.deletedAt: required when deleted is true (ISO 8601)")
    ctype = comment.get("type")
    if ctype is None:
        errors.append(f"{where}.type: required (Fix/Question/Add/Remove)")
    elif ctype not in TYPES:
        errors.append(f"{where}.type: must be Fix, Question, Add or Remove")
    text = comment.get("text")
    if not isinstance(text, str):
        errors.append(f"{where}.text: must be a string")
    elif len(text) > MAX_TEXT:
        errors.append(f"{where}.text: at most {MAX_TEXT} characters")
    replies = comment.get("replies", [])
    if not isinstance(replies, list):
        errors.append(f"{where}.replies: must be an array")
    else:
        if len(replies) > MAX_REPLIES:
            errors.append(f"{where}.replies: at most {MAX_REPLIES}")
        seen: set[str] = set()
        for i, reply in enumerate(replies):
            label = f"{where}.replies[{i}]"
            if not isinstance(reply, dict):
                errors.append(f"{label}: must be an object")
                continue
            rid = reply.get("id")
            if not isinstance(rid, str) or not ID_RE.match(rid):
                errors.append(f"{label}.id: must match [A-Za-z0-9_-]{{6,64}}")
            elif rid in seen:
                errors.append(f"{label}.id: duplicate reply id")
            else:
                seen.add(rid)
            if not isinstance(reply.get("author"), str) or not 1 <= len(reply.get("author")) <= MAX_AUTHOR:
                errors.append(f"{label}.author: must be 1-{MAX_AUTHOR} characters")
            rtext = reply.get("text")
            if not isinstance(rtext, str):
                errors.append(f"{label}.text: must be a string")
            elif len(rtext) > MAX_REPLY_TEXT:
                errors.append(f"{label}.text: at most {MAX_REPLY_TEXT} characters")
            if not is_iso(reply.get("at")):
                errors.append(f"{label}.at: must be ISO 8601 UTC")
    component = comment.get("component")
    if component is not None:
        if not isinstance(component, dict):
            errors.append(f"{where}.component: must be an object or null")
        else:
            if not isinstance(component.get("tag"), str) or not component.get("tag"):
                errors.append(f"{where}.component.tag: required")
            if not isinstance(component.get("selector"), str):
                errors.append(f"{where}.component.selector: required")
            classes = component.get("classes", [])
            if not isinstance(classes, list) or not all(isinstance(c, str) for c in classes):
                errors.append(f"{where}.component.classes: must be an array of strings")
            else:
                bad = sorted(set(classes) & TRANSIENT_CLASSES)
                if bad:
                    errors.append(f"{where}.component.classes: transient class(es) {bad} must not be saved")
            data = component.get("data", {})
            if not isinstance(data, dict):
                errors.append(f"{where}.component.data: must be an object")
            else:
                bad = sorted(k for k in data if k in TRANSIENT_DATA or k.startswith("data-c"))
                if bad:
                    errors.append(f"{where}.component.data: transient attribute(s) {bad} must not be saved")
    anchor = comment.get("anchor")
    if anchor is not None:
        if not isinstance(anchor, dict):
            errors.append(f"{where}.anchor: must be an object or null")
        else:
            if not isinstance(anchor.get("frame"), str) or not anchor.get("frame"):
                errors.append(f"{where}.anchor.frame: required")
            if isinstance(anchor.get("frameIndex"), bool) or not isinstance(anchor.get("frameIndex"), int):
                errors.append(f"{where}.anchor.frameIndex: must be an integer")
            for axis in ("x", "y"):
                value = anchor.get(axis)
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    errors.append(f"{where}.anchor.{axis}: must be a number")
    return errors


def validate_document(doc: object, page: str) -> None:
    """Raise SchemaError unless doc may be stored for page."""
    errors: list[str] = []
    if not isinstance(doc, dict):
        raise SchemaError(["document: must be a JSON object"])
    if doc.get("version") != SCHEMA_VERSION:
        errors.append(f"version: must be {SCHEMA_VERSION}")
    if doc.get("page") != page:
        errors.append(f"page: must be {page!r}")
    revision = doc.get("revision")
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
        errors.append("revision: must be an integer >= 0")
    comments = doc.get("comments")
    if not isinstance(comments, list):
        errors.append("comments: must be an array")
    else:
        if len(comments) > MAX_COMMENTS:
            errors.append(f"comments: at most {MAX_COMMENTS} items")
        ids: set[str] = set()
        for i, comment in enumerate(comments):
            errors.extend(validate_comment(comment, f"comments[{i}]"))
            if isinstance(comment, dict) and isinstance(comment.get("id"), str):
                if comment["id"] in ids:
                    errors.append(f"comments[{i}].id: duplicate")
                ids.add(comment["id"])
    if errors:
        raise SchemaError(errors)


USABILITY_STATES = {"started", "incomplete", "complete"}


def validate_task(task: object, index: int, state: str) -> list[str]:
    label = f"tasks[{index}]"
    errors: list[str] = []
    if not isinstance(task, dict):
        return [f"{label}: must be an object"]

    def need(condition: bool, message: str) -> None:
        if not condition:
            errors.append(message)

    tid = task.get("id")
    need(isinstance(tid, str) and bool(TASK_ID_RE.match(tid)), f"{label}.id: must match T[0-9]+")
    need(is_iso(task.get("startedAt")), f"{label}.startedAt: must be ISO UTC with milliseconds")
    outcome = task.get("outcome")
    ended = task.get("endedAt")
    duration = task.get("durationMs")
    if outcome is not None:
        need(outcome in OUTCOMES, f"{label}.outcome: must be pass, help or fail")
        need(is_iso(ended), f"{label}.endedAt: required with an outcome (ISO UTC ms)")
        need(isinstance(duration, int) and not isinstance(duration, bool) and duration >= 0,
             f"{label}.durationMs: required with an outcome and >= 0")
        if is_iso(task.get("startedAt")) and is_iso(ended) and isinstance(duration, int):
            begin = datetime.fromisoformat(task["startedAt"].replace("Z", "+00:00"))
            finish = datetime.fromisoformat(ended.replace("Z", "+00:00"))
            span = int((finish - begin).total_seconds() * 1000)
            need(span >= 0 and abs(span - duration) <= 5000,
                 f"{label}.durationMs: must match endedAt-startedAt within 5000 ms")
    else:
        need(state != "complete", f"{label}.outcome: required when the session is complete")
        need(ended is None or is_iso(ended), f"{label}.endedAt: must be ISO UTC ms or absent")
        need(duration is None or (isinstance(duration, int) and not isinstance(duration, bool) and duration >= 0),
             f"{label}.durationMs: must be an integer >= 0 or absent")
    if is_iso(task.get("startedAt")) and is_iso(ended):
        begin = datetime.fromisoformat(task["startedAt"].replace("Z", "+00:00"))
        finish = datetime.fromisoformat(ended.replace("Z", "+00:00"))
        need(finish >= begin, f"{label}.endedAt: must not be before startedAt")
    clicks, misclicks = task.get("clicks"), task.get("misclicks")
    need(isinstance(clicks, int) and not isinstance(clicks, bool) and clicks >= 0,
         f"{label}.clicks: must be an integer >= 0")
    need(isinstance(misclicks, int) and not isinstance(misclicks, bool)
         and 0 <= misclicks <= (clicks if isinstance(clicks, int) else 0),
         f"{label}.misclicks: must be 0..clicks")
    path = task.get("path")
    need(isinstance(path, list) and 1 <= len(path) <= 100 and all(isinstance(x, str) for x in path),
         f"{label}.path: 1 to 100 screen ids")
    seq = task.get("seq")
    if state == "complete" or outcome is not None:
        need(isinstance(seq, int) and not isinstance(seq, bool) and 1 <= seq <= 7,
             f"{label}.seq: required with an outcome (1..7)")
    else:
        need(seq is None or (isinstance(seq, int) and not isinstance(seq, bool) and 1 <= seq <= 7),
             f"{label}.seq: must be 1..7 or absent")
    notes = task.get("notes")
    need(notes is None or (isinstance(notes, str) and len(notes) <= 2000),
         f"{label}.notes: at most 2000 characters")
    return errors


def validate_session(session: object, *, creating: bool = False) -> list[str]:
    if not isinstance(session, dict):
        return ["session: must be an object"]
    errors: list[str] = []

    def need(condition: bool, message: str) -> None:
        if not condition:
            errors.append(message)

    need(session.get("version") == 1, "version: must be 1")
    sid = session.get("sessionId")
    if sid is not None or not creating:
        need(isinstance(sid, str) and bool(SESSION_ID_RE.match(sid)), "sessionId: must match [A-Za-z0-9_-]{6,64}")
    participant = session.get("participant")
    need(isinstance(participant, str) and bool(PARTICIPANT_RE.match(participant)), "participant: must match P[0-9]{1,3}")
    revision = session.get("revision", 0)
    need(isinstance(revision, int) and not isinstance(revision, bool) and revision >= 0,
         "revision: must be an integer >= 0")
    state = session.get("state")
    need(state in USABILITY_STATES, "state: must be started, incomplete or complete")
    date = session.get("date")
    need(isinstance(date, str) and bool(DATE_RE.match(date)), "date: must be YYYY-MM-DD")
    started = session.get("startedAt")
    need(is_iso(started), "startedAt: must be ISO UTC with milliseconds")
    if isinstance(date, str) and isinstance(started, str):
        need(started[:10] == date, "date: must equal the UTC date of startedAt")
    ended = session.get("endedAt")
    if state == "complete":
        need(is_iso(ended), "endedAt: required when the session is complete")
    else:
        need(ended is None or is_iso(ended), "endedAt: must be ISO UTC ms or absent")
    need(session.get("device") in DEVICES, "device: must be desktop, tablet or mobile")
    viewport = session.get("viewport")
    need(isinstance(viewport, dict), "viewport: must be an object")
    if isinstance(viewport, dict):
        for axis in ("w", "h"):
            value = viewport.get(axis)
            need(isinstance(value, int) and not isinstance(value, bool) and value > 0,
                 f"viewport.{axis}: must be a positive integer")
    app_version = session.get("appVersion")
    need(app_version is None or isinstance(app_version, str), "appVersion: must be a string")
    notes = session.get("notes")
    need(notes is None or (isinstance(notes, str) and len(notes) <= 2000), "notes: at most 2000 characters")
    tasks = session.get("tasks", [])
    need(isinstance(tasks, list), "tasks: must be an array")
    if isinstance(tasks, list):
        need(len(tasks) <= 20, "tasks: at most 20 items")
        if state == "complete":
            need(len(tasks) >= 1, "tasks: a complete session needs at least one task")
        seen: set[str] = set()
        for i, task in enumerate(tasks):
            errors.extend(validate_task(task, i, state if isinstance(state, str) else ""))
            if isinstance(task, dict) and isinstance(task.get("id"), str):
                if task["id"] in seen:
                    errors.append(f"tasks[{i}].id: duplicate")
                seen.add(task["id"])
    return errors


def validate_aggregate(document: object, date: str) -> str | None:
    if not isinstance(document, dict):
        return "document: must be an object"
    if document.get("version") != 1:
        return "version: must be 1"
    if document.get("date") != date:
        return "date: does not match the file"
    sessions = document.get("sessions")
    if not isinstance(sessions, list):
        return "sessions: must be an array"
    if len(sessions) > MAX_SESSIONS:
        return "sessions: too many"
    seen: set[str] = set()
    for session in sessions:
        details = validate_session(session)
        if details:
            return "; ".join(details)
        sid = session.get("sessionId")
        if sid in seen:
            return "duplicate sessionId"
        seen.add(sid)
        if session.get("date") != date:
            return "session date does not match the file"
    return None


def next_session_id(document: dict, date: str) -> str:
    stamp = date.replace("-", "")
    highest = 0
    for session in document.get("sessions", []):
        sid = session.get("sessionId", "")
        match = re.match(r"^s_" + stamp + r"_([0-9]+)$", sid)
        if match:
            highest = max(highest, int(match.group(1)))
    return f"s_{stamp}_{highest + 1}"


class FeedbackHandler(SimpleHTTPRequestHandler):
    """Static project files plus the /_feedback/ API."""

    server_version = "design-kit-feedback/2"
    root: str
    feedback_dir: str

    # --- responses -------------------------------------------------------
    def _json(self, status: int, body: dict | list, extra_headers: dict | None = None) -> None:
        data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _error(self, status: int, code: str, message: str, **extra) -> None:
        body = {"error": code, "message": message}
        body.update(extra)
        self._json(status, body)

    # --- routing ---------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 (http.server naming)
        self._route(head=False)

    def do_HEAD(self) -> None:  # noqa: N802
        self._route(head=True)

    def _route(self, head: bool) -> None:
        path = unquote(urlparse(self.path).path)
        if path.startswith(USABILITY_PREFIX):
            if head:
                if path == USABILITY_SESSIONS_COLLECTION or path.startswith(USABILITY_SESSIONS_PREFIX):
                    self._usability_method_not_allowed()
                else:
                    self._usability_aggregate_method_not_allowed()
            else:
                self._usability_get(path)
            return
        if path == FEEDBACK_PREFIX + "ping":
            self._ping()
            return
        page = self._page_from_path(path)
        if page is None:
            if path.startswith(FEEDBACK_PREFIX):
                self._error(HTTPStatus.NOT_FOUND, "not_found", "No such feedback page.")
            else:
                self._static(head=head)
            return
        self._get(page)

    def do_PUT(self) -> None:  # noqa: N802
        path = unquote(urlparse(self.path).path)
        if path.startswith(USABILITY_SESSIONS_PREFIX):
            self._usability_put(path)
            return
        if path == USABILITY_SESSIONS_COLLECTION:
            self._usability_method_not_allowed()
            return
        if path.startswith(USABILITY_PREFIX):
            self._usability_aggregate_method_not_allowed()
            return
        if not path.startswith(FEEDBACK_PREFIX):
            self._method_not_allowed()
            return
        page = self._page_from_path(path)
        if page is None:
            self._error(HTTPStatus.NOT_FOUND, "not_found", "No such feedback page.")
            return
        self._put(page)

    def _method_not_allowed(self) -> None:
        self._json(
            HTTPStatus.METHOD_NOT_ALLOWED,
            {"error": "method_not_allowed", "message": "Use GET or PUT."},
            {"Allow": "GET, HEAD, PUT"},
        )

    def do_POST(self) -> None:  # noqa: N802
        path = unquote(urlparse(self.path).path)
        if path == USABILITY_PREFIX + "sessions":
            self._usability_post()
            return
        if path.startswith(USABILITY_SESSIONS_PREFIX):
            # sendBeacon can only POST: the update alias takes the same body.
            self._usability_put(path)
            return
        if path.startswith(USABILITY_PREFIX):
            self._usability_aggregate_method_not_allowed()
            return
        self._reject_other()

    def do_DELETE(self) -> None:  # noqa: N802
        self._reject_other()

    def do_PATCH(self) -> None:  # noqa: N802
        self._reject_other()

    def _reject_other(self) -> None:
        path = unquote(urlparse(self.path).path)
        if path == USABILITY_SESSIONS_COLLECTION or path.startswith(USABILITY_SESSIONS_PREFIX):
            self._usability_method_not_allowed()
        elif path.startswith(USABILITY_PREFIX):
            self._usability_aggregate_method_not_allowed()
        elif path.startswith(FEEDBACK_PREFIX):
            self._method_not_allowed()
        else:
            self._error(HTTPStatus.METHOD_NOT_ALLOWED, "method_not_allowed", "Use GET.")

    # --- endpoints -------------------------------------------------------
    def _ping(self) -> None:
        self._json(
            HTTPStatus.OK,
            {"ok": True, "service": SERVICE, "version": SCHEMA_VERSION, "pages": list(ALLOWED_PAGES)},
        )

    def _page_from_path(self, path: str) -> str | None:
        """Return the allowlisted page of /_feedback/<page>.json, else None."""
        if not path.startswith(FEEDBACK_PREFIX):
            return None
        name = path[len(FEEDBACK_PREFIX):]
        if not name.endswith(".json"):
            return None
        page = name[: -len(".json")]
        if page in ALLOWED_PAGES:
            return page
        return None

    def _feedback_path(self, page: str) -> str | None:
        """The file for page, or None when it would land outside feedback/."""
        target = os.path.join(self.feedback_dir, page + ".json")
        real_target = os.path.realpath(target)
        real_dir = os.path.realpath(self.feedback_dir)
        real_root = os.path.realpath(self.root)
        if not (real_target == real_dir or real_target.startswith(real_dir + os.sep)):
            return None
        if not (real_dir == real_root or real_dir.startswith(real_root + os.sep)):
            return None
        return target

    def _existing_backup(self, page: str) -> str | None:
        target = self._feedback_path(page)
        if target is None:
            return None
        pattern = os.path.basename(target) + ".bad-*"
        names = sorted(os.path.basename(path) for path in Path(os.path.dirname(target)).glob(pattern))
        return names[-1] if names else None

    def _read_current(self, page: str, quarantine: bool) -> tuple[dict | None, bool, str | None, str | None, bool]:
        """Read one page.

        Returns (document, exists, backup_name, error, legacy). A damaged file
        is copied to <page>.json.bad-<stamp> first, so a later PUT can replace
        the page without losing the bytes; when the copy fails the caller
        answers 500 damaged_file and nothing is overwritten.
        """
        target = self._feedback_path(page)
        if target is None:
            return empty_document(page), False, None, None, False
        try:
            with open(target, encoding="utf-8") as handle:
                document = json.load(handle)
        except FileNotFoundError:
            return empty_document(page), False, None, None, False
        except OSError:
            return None, False, None, "read_failed", False
        except (UnicodeDecodeError, ValueError):
            return self._damaged(page, target, quarantine)
        if isinstance(document, list):
            # Version 1 (a bare array) reads as a v2 envelope; the client
            # upgrades it and the next PUT stores version 2.
            return (
                {"version": SCHEMA_VERSION, "page": page, "revision": 0, "updatedAt": None, "comments": document},
                True,
                None,
                None,
                True,
            )
        if not isinstance(document, dict):
            return self._damaged(page, target, quarantine)
        try:
            validate_document(document, page)
        except SchemaError:
            return self._damaged(page, target, quarantine)
        return document, True, None, None, False

    def _damaged(self, page: str, target: str, quarantine: bool) -> tuple[dict | None, bool, str | None, str | None, bool]:
        """A GET reports an existing backup but never writes one; a PUT copies
        the bytes once (or reuses a backup that already holds them)."""
        existing = self._existing_backup(page)
        if not quarantine:
            return empty_document(page), False, existing, None, False
        try:
            current = open(target, "rb").read()
        except OSError:
            return None, False, None, "damaged_file", False
        if existing:
            try:
                if open(os.path.join(os.path.dirname(target), existing), "rb").read() == current:
                    return empty_document(page), False, existing, None, False
            except OSError:
                pass
        name = os.path.basename(target) + ".bad-" + stamp()
        backup = os.path.join(os.path.dirname(target), name)
        try:
            shutil.copyfile(target, backup)
        except OSError:
            return None, False, None, "damaged_file", False
        sys.stderr.write(f"feedback: damaged {os.path.basename(target)} copied to {name}\n")
        return empty_document(page), False, name, None, False

    def _get(self, page: str) -> None:
        if self._feedback_path(page) is None:
            self._error(HTTPStatus.NOT_FOUND, "not_found", "No such feedback page.")
            return
        document, exists, backup, error, legacy = self._read_current(page, quarantine=False)
        if error:
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, error, "Could not read the feedback file.")
            return
        headers = {"X-Feedback-Exists": "1" if exists else "0"}
        if backup:
            headers["X-Feedback-Backup"] = backup
        if legacy:
            headers["X-Feedback-Legacy"] = "1"
        self._json(HTTPStatus.OK, document, headers)

    def _put(self, page: str) -> None:
        content_type = self.headers.get("Content-Type", "")
        media_type = content_type.split(";", 1)[0].strip().lower()
        if media_type != "application/json":
            self._error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "unsupported_media_type", "Content-Type must be application/json.")
            return
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length) if raw_length is not None else None
        except ValueError:
            self._error(HTTPStatus.BAD_REQUEST, "invalid_json", "Content-Length is not a number.")
            return
        if length is not None and length < 0:
            self._error(HTTPStatus.BAD_REQUEST, "invalid_json", "Content-Length must not be negative.")
            return
        if length is not None and length > MAX_BODY_BYTES:
            # Read and drop the body before answering: an early 413 while the
            # client is still writing makes the client see a broken pipe.
            remaining = length
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 65536))
                if not chunk:
                    break
                remaining -= len(chunk)
            self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "too_large", "The document is too large.", max=MAX_BODY_BYTES)
            return
        body = self.rfile.read(length if length is not None else MAX_BODY_BYTES + 1)
        if len(body) > MAX_BODY_BYTES:
            self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "too_large", "The document is too large.", max=MAX_BODY_BYTES)
            return
        try:
            document = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            self._error(HTTPStatus.BAD_REQUEST, "invalid_json", "The body is not valid JSON.")
            return
        if not isinstance(document, dict):
            self._error(HTTPStatus.BAD_REQUEST, "invalid_schema", "The document must be an object.", details=["document: must be a JSON object"])
            return
        if document.get("page") != page:
            self._error(
                HTTPStatus.BAD_REQUEST,
                "invalid_page",
                f"The document page must be {page!r}.",
            )
            return
        revision = document.get("revision")
        if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
            self._error(HTTPStatus.BAD_REQUEST, "invalid_revision", "revision must be an integer >= 0.")
            return
        try:
            validate_document(document, page)
        except SchemaError as exc:
            self._error(HTTPStatus.BAD_REQUEST, "invalid_schema", "The document does not match schema 2.", details=exc.details)
            return

        target = self._feedback_path(page)
        if target is None:
            self._error(HTTPStatus.NOT_FOUND, "not_found", "No such feedback page.")
            return
        lock = _lock_for(page)
        with lock:
            current, _, _, read_error, _ = self._read_current(page, quarantine=True)
            if read_error:
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, read_error, "Could not read the feedback file.")
                return
            current_revision = current.get("revision") if isinstance(current, dict) else 0
            if revision != current_revision:
                body = dict(current) if isinstance(current, dict) else empty_document(page)
                body.update(
                    {
                        "error": "stale_revision",
                        "message": "The file changed; merge and retry.",
                        "revision": current_revision,
                        "comments": body.get("comments", []),
                    }
                )
                self._json(HTTPStatus.CONFLICT, body)
                return
            stored = {
                "version": SCHEMA_VERSION,
                "page": page,
                "revision": current_revision + 1,
                "updatedAt": _now(),
                "comments": document["comments"],
            }
            try:
                self._write_atomic(target, stored)
            except OSError:
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "write_failed", "Could not write the feedback file.")
                return
            self._json(HTTPStatus.OK, stored)

    # --- usability sessions ---------------------------------------------
    def _usability_method_not_allowed(self) -> None:
        self._json(
            HTTPStatus.METHOD_NOT_ALLOWED,
            {"error": "method_not_allowed", "message": "Use GET, POST or PUT."},
            {"Allow": "GET, POST, PUT"},
        )

    def _usability_aggregate_method_not_allowed(self) -> None:
        self._json(
            HTTPStatus.METHOD_NOT_ALLOWED,
            {"error": "method_not_allowed", "message": "Use GET."},
            {"Allow": "GET"},
        )

    def _usability_path(self, date: str) -> str | None:
        if not DATE_RE.match(date):
            return None
        directory = os.path.join(self.root, "usability")
        target = os.path.join(directory, "results-" + date + ".json")
        real_target = os.path.realpath(target)
        real_dir = os.path.realpath(directory)
        real_root = os.path.realpath(self.root)
        if not real_target.startswith(real_dir + os.sep):
            return None
        if not (real_dir == real_root or real_dir.startswith(real_root + os.sep)):
            return None
        return target

    def _record_path(self, path: str) -> tuple[str, str] | None:
        if not path.startswith(USABILITY_SESSIONS_PREFIX):
            return None
        rest = path[len(USABILITY_SESSIONS_PREFIX):]
        parts = rest.split("/")
        if len(parts) != 2:
            return None
        date, sid = parts
        if not DATE_RE.match(date) or not SESSION_ID_RE.match(sid):
            return None
        return date, sid

    def _read_aggregate(self, date: str) -> tuple[dict | None, str | None]:
        target = self._usability_path(date)
        if target is None:
            return None, "not_found"
        document = {"version": 1, "date": date, "sessions": []}
        try:
            if os.path.getsize(target) > MAX_AGGREGATE_BYTES:
                return None, "damaged_file"
            with open(target, encoding="utf-8") as handle:
                document = json.load(handle)
        except FileNotFoundError:
            return {"version": 1, "date": date, "sessions": []}, None
        except (OSError, UnicodeDecodeError, ValueError):
            return None, "damaged_file"
        if validate_aggregate(document, date):
            return None, "damaged_file"
        return document, None

    def _usability_get(self, path: str) -> None:
        record = self._record_path(path)
        if path.startswith(USABILITY_SESSIONS_PREFIX) and record is None:
            self._usability_404()
            return
        if record is not None:
            date, sid = record
            document, error = self._read_aggregate(date)
            if error == "not_found":
                self._usability_404()
                return
            if error:
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, error, "Could not read the usability file.")
                return
            session = next((item for item in document["sessions"] if item.get("sessionId") == sid), None)
            if session is None:
                self._usability_404()
                return
            self._json(HTTPStatus.OK, session)
            return
        if not path.endswith(".json"):
            self._usability_404()
            return
        date = path[len(USABILITY_PREFIX):-len(".json")]
        target = self._usability_path(date)
        if target is None:
            self._usability_404()
            return
        document, error = self._read_aggregate(date)
        if error == "not_found":
            self._usability_404()
            return
        if error:
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, error, "Could not read the usability file.")
            return
        exists = os.path.exists(target)
        self._json(HTTPStatus.OK, document, {"X-Usability-Exists": "1" if exists else "0"})

    def _usability_404(self) -> None:
        self._error(HTTPStatus.NOT_FOUND, "not_found", "No such usability report.")

    def _read_json_body(self, allowed=("application/json",)) -> tuple[object | None, tuple[int, str] | None]:
        content_type = self.headers.get("Content-Type", "")
        if content_type.split(";", 1)[0].strip().lower() not in allowed:
            return None, (HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "unsupported_media_type")
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length) if raw_length is not None else None
        except ValueError:
            return None, (HTTPStatus.BAD_REQUEST, "invalid_json")
        if length is not None and length < 0:
            return None, (HTTPStatus.BAD_REQUEST, "invalid_json")
        if length is not None and length > MAX_SESSION_BYTES:
            remaining = length
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 65536))
                if not chunk:
                    break
                remaining -= len(chunk)
            return None, (HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "too_large")
        body = self.rfile.read(length if length is not None else MAX_SESSION_BYTES + 1)
        if len(body) > MAX_SESSION_BYTES:
            return None, (HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "too_large")
        try:
            return json.loads(body.decode("utf-8")), None
        except (UnicodeDecodeError, ValueError):
            return None, (HTTPStatus.BAD_REQUEST, "invalid_json")

    def _body_error(self, error: tuple[int, str], media="application/json") -> None:
        status, code = error
        if code == "too_large":
            self._error(status, code, "The session is too large.", max=MAX_SESSION_BYTES)
        elif code == "unsupported_media_type":
            self._error(status, code, f"Content-Type must be {media}.")
        else:
            self._error(status, code, "The request body is not valid.")

    def _too_large_aggregate(self) -> None:
        self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "too_large",
                    "The day would exceed its size limit.", max=MAX_AGGREGATE_BYTES)

    def _usability_post(self) -> None:
        session, error = self._read_json_body(("application/json",))
        if error:
            self._body_error(error)
            return
        if not isinstance(session, dict):
            self._error(HTTPStatus.BAD_REQUEST, "invalid_schema", "The session must be an object.",
                        details=["session: must be an object"])
            return
        if isinstance(session.get("startedAt"), str) and isinstance(session.get("date"), str) \
                and session["startedAt"][:10] != session["date"]:
            self._error(HTTPStatus.BAD_REQUEST, "invalid_date", "date must equal the UTC date of startedAt.")
            return
        details = validate_session(session, creating=True)
        if details:
            self._error(HTTPStatus.BAD_REQUEST, "invalid_schema", "The session does not match schema 1.", details=details)
            return
        if session.get("state") not in ("started", "complete"):
            self._error(HTTPStatus.BAD_REQUEST, "invalid_schema", "A new session is started or complete.",
                        details=["state: must be started or complete"])
            return
        date = session["date"]
        target = self._usability_path(date)
        if target is None:
            self._usability_404()
            return
        lock = _lock_for("usability:" + date)
        with lock:
            document, read_error = self._read_aggregate(date)
            if read_error == "not_found":
                self._usability_404()
                return
            if read_error:
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, read_error, "Could not read the usability file.")
                return
            sessions = document["sessions"]
            provided = session.get("sessionId")
            if provided and any(item.get("sessionId") == provided for item in sessions):
                self._json(
                    HTTPStatus.CONFLICT,
                    {
                        "error": "duplicate_session",
                        "message": "This session id is already in the file; download it and choose another id.",
                        "date": date,
                        "sessionId": provided,
                        "sessions": sessions,
                    },
                )
                return
            session_id = provided or next_session_id(document, date)
            while any(item.get("sessionId") == session_id for item in sessions):
                session_id = f"s_{date.replace('-', '')}_{int(session_id.rsplit('_', 1)[-1]) + 1}"
            if len(sessions) >= MAX_SESSIONS:
                self._error(HTTPStatus.CONFLICT, "too_many_sessions", "This day already has the maximum number of sessions.")
                return
            record = dict(session)
            record["sessionId"] = session_id
            record["revision"] = 0
            record.setdefault("tasks", [])
            record["state"] = session["state"]
            sessions.append(record)
            sessions.sort(key=lambda item: item.get("startedAt", ""))
            document["sessions"] = sessions
            if len(json.dumps(document, ensure_ascii=False, indent=2).encode("utf-8")) > MAX_AGGREGATE_BYTES:
                self._too_large_aggregate()
                return
            try:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                self._write_atomic(target, document)
            except OSError:
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "write_failed", "Could not write the usability file.")
                return
            self._json(HTTPStatus.CREATED, {
                "ok": True, "date": date, "sessionId": session_id,
                "revision": 0, "state": record["state"],
            })

    def _usability_put(self, path: str) -> None:
        record = self._record_path(path)
        if record is None:
            self._usability_404()
            return
        date, session_id = record
        session, error = self._read_json_body(("application/json", "text/plain"))
        if error:
            self._body_error(error, "application/json or text/plain")
            return
        if not isinstance(session, dict):
            self._error(HTTPStatus.BAD_REQUEST, "invalid_schema", "The session must be an object.",
                        details=["session: must be an object"])
            return
        if session.get("date") != date or session.get("sessionId") != session_id:
            self._error(HTTPStatus.BAD_REQUEST, "invalid_schema", "The path and the session disagree.",
                        details=["sessionId/date: must match the path"])
            return
        details = validate_session(session)
        if details:
            self._error(HTTPStatus.BAD_REQUEST, "invalid_schema", "The session does not match schema 1.", details=details)
            return
        target = self._usability_path(date)
        if target is None:
            self._usability_404()
            return
        lock = _lock_for("usability:" + date)
        with lock:
            document, read_error = self._read_aggregate(date)
            if read_error == "not_found":
                self._usability_404()
                return
            if read_error:
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, read_error, "Could not read the usability file.")
                return
            sessions = document["sessions"]
            index = next((i for i, item in enumerate(sessions) if item.get("sessionId") == session_id), None)
            if index is None:
                self._usability_404()
                return
            current = sessions[index]
            if current.get("state") == "complete":
                self._json(HTTPStatus.CONFLICT, {
                    "error": "already_complete", "message": "This session is complete and cannot change.",
                    "sessionId": session_id, "revision": current.get("revision", 0),
                })
                return
            if session.get("revision") != current.get("revision"):
                self._json(HTTPStatus.CONFLICT, {
                    "error": "stale_revision",
                    "message": "The session changed; reload it and retry.",
                    "sessionId": session_id,
                    "revision": current.get("revision", 0),
                    "session": current,
                })
                return
            if session.get("state") == "started" and current.get("state") != "started":
                self._error(HTTPStatus.BAD_REQUEST, "invalid_schema", "A session cannot go back to started.",
                            details=["state: invalid transition"])
                return
            record = dict(session)
            record["revision"] = current.get("revision", 0) + 1
            record.setdefault("tasks", [])
            sessions[index] = record
            sessions.sort(key=lambda item: item.get("startedAt", ""))
            document["sessions"] = sessions
            if len(json.dumps(document, ensure_ascii=False, indent=2).encode("utf-8")) > MAX_AGGREGATE_BYTES:
                self._too_large_aggregate()
                return
            try:
                self._write_atomic(target, document)
            except OSError:
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "write_failed", "Could not write the usability file.")
                return
            self._json(HTTPStatus.OK, record)

    def _write_atomic(self, target: str, document: dict) -> None:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        data = json.dumps(document, ensure_ascii=False, indent=2).encode("utf-8")
        directory = os.path.dirname(target)
        fd, temp_path = tempfile.mkstemp(prefix="." + os.path.basename(target) + ".", suffix=".tmp", dir=directory)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, target)
        except BaseException:
            try:
                os.unlink(temp_path)
            except OSError:
                pass
            raise

    # --- static files ----------------------------------------------------
    def _static(self, head: bool = False) -> None:
        # SimpleHTTPRequestHandler serves from directory= set by the server.
        if head:
            super().do_HEAD()
        else:
            super().do_GET()

    def list_directory(self, path):  # noqa: ARG002 - no directory listings
        self._error(HTTPStatus.NOT_FOUND, "not_found", "No directory listing.")
        return None

    # --- logging ---------------------------------------------------------
    def log_request(self, code="-", size="-") -> None:
        # Method, path and status only: a comment may hold customer data.
        sys.stderr.write(f"{self.command} {urlparse(self.path).path} {code}\n")

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


class FeedbackServer(ThreadingHTTPServer):
    daemon_threads = True


def make_server(root: str, port: int = 0, host: str = "127.0.0.1") -> FeedbackServer:
    """Build a server for root, bound to host:port (port 0 picks a free one)."""
    real_root = os.path.realpath(root)
    feedback_dir = os.path.join(real_root, "feedback")

    FeedbackHandler.root = real_root
    FeedbackHandler.feedback_dir = feedback_dir

    def handler_factory(*args, **kwargs):
        return FeedbackHandler(*args, directory=real_root, **kwargs)

    return FeedbackServer((host, port), handler_factory)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve a design-kit project and shared feedback.")
    parser.add_argument("--port", type=int, default=8932, help="port on 127.0.0.1 (default 8932)")
    parser.add_argument("--root", default=".", help="project root to serve (default .)")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be 1-65535")
    if not os.path.isdir(args.root):
        parser.error(f"--root is not a directory: {args.root}")
    server = make_server(args.root, args.port)
    host, port = server.server_address[:2]
    print(f"design-kit feedback server on http://{host}:{port} (root: {os.path.realpath(args.root)})")
    print("Shared mode: open wireframes.html or mock.html from this address. Ctrl-C stops it.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
