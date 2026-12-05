#!/usr/bin/env python3
"""Aggregate usability sessions into the Results table of usability-test.md (3.3 §3.5).

    python3 _tools/usability_report.py [--root .] [--out usability-test.md]

Reads `usability/results-YYYY-MM-DD.json` (aggregate documents, schema 3.3 §3),
validates them, de-duplicates (date, sessionId) keeping the newest endedAt, and
replaces the text between `<!-- RESULTS:START -->` and `<!-- RESULTS:END -->`
with one row per task. Other content in the file is kept. A session counts as a
success when its outcome is `pass`; `help` and `fail` are not counted as an
unassisted success. No participant names are read or written.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
PARTICIPANT_RE = re.compile(r"^P[0-9]{1,3}$")
TASK_ID_RE = re.compile(r"^T[0-9]+$")
STATES = {"started", "incomplete", "complete"}
RESULTS_RE = re.compile(r"(<!-- RESULTS:START -->)(.*?)(<!-- RESULTS:END -->)", re.S)
TABLE_HEADER = (
    "| Task | Success (n/N) | Median time | SEQ | Problems found (severity) | Design change |\n"
    "|---|---|---|---|---|---|\n"
)


def is_iso(value: object) -> bool:
    if not isinstance(value, str) or not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$", value):
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def task_problem(task: object, state: str) -> str | None:
    if not isinstance(task, dict):
        return "bad task"
    tid = task.get("id")
    if not isinstance(tid, str) or not TASK_ID_RE.match(tid):
        return "bad task id"
    if not is_iso(task.get("startedAt")):
        return f"{tid} bad start"
    if task.get("outcome") is not None:
        if task["outcome"] not in ("pass", "help", "fail"):
            return f"{tid} bad outcome"
        if not is_iso(task.get("endedAt")) or not isinstance(task.get("durationMs"), int):
            return f"{tid} missing end"
        begin = datetime.fromisoformat(task["startedAt"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(task["endedAt"].replace("Z", "+00:00"))
        if end < begin or task["durationMs"] < 0:
            return f"{tid} negative duration"
        if not isinstance(task.get("seq"), int) or not 1 <= task["seq"] <= 7:
            return f"{tid} bad seq"
    elif state == "complete" and task.get("outcome") is None:
        return f"{tid} missing outcome"
    clicks, misclicks = task.get("clicks"), task.get("misclicks")
    if not isinstance(clicks, int) or isinstance(clicks, bool) or clicks < 0:
        return f"{tid} bad clicks"
    if not isinstance(misclicks, int) or isinstance(misclicks, bool) or not 0 <= misclicks <= clicks:
        return f"{tid} bad misclicks"
    ended = task.get("endedAt")
    if ended is not None and is_iso(ended):
        begin = datetime.fromisoformat(task["startedAt"].replace("Z", "+00:00"))
        finish = datetime.fromisoformat(ended.replace("Z", "+00:00"))
        if finish < begin:
            return f"{tid} ended before it started"
    path = task.get("path")
    if not isinstance(path, list) or not 1 <= len(path) <= 100:
        return f"{tid} bad path"
    return None


def session_problem(session: object, date: str) -> str | None:
    if not isinstance(session, dict):
        return "not an object"
    if session.get("version") != 1:
        return "version must be 1"
    sid = session.get("sessionId")
    if not isinstance(sid, str) or not SESSION_ID_RE.match(sid):
        return "bad sessionId"
    if not isinstance(session.get("participant"), str) or not PARTICIPANT_RE.match(session["participant"]):
        return "bad participant"
    if not isinstance(session.get("revision"), int) or session["revision"] < 0:
        return "bad revision"
    state = session.get("state")
    if state not in STATES:
        return "bad state"
    if session.get("date") != date:
        return "date does not match its file"
    if not is_iso(session.get("startedAt")):
        return "bad startedAt"
    if state == "complete" and not is_iso(session.get("endedAt")):
        return "complete without endedAt"
    tasks = session.get("tasks", [])
    if not isinstance(tasks, list) or len(tasks) > 20:
        return "bad tasks"
    if state == "complete" and not tasks:
        return "complete without tasks"
    seen: set[str] = set()
    for task in tasks:
        problem = task_problem(task, state)
        if problem:
            return problem
        if task["id"] in seen:
            return "duplicate task id"
        seen.add(task["id"])
    return None


def load_sessions(root: Path) -> tuple[list[dict], int, int]:
    """Complete sessions plus started/incomplete counts; ids de-duplicated."""
    directory = root / "usability"
    if not directory.is_dir():
        return [], 0, 0
    best: dict[str, dict] = {}
    for path in sorted(directory.glob("results-*.json")):
        date = path.stem[len("results-"):]
        if not DATE_RE.match(date):
            print(f"usability_report: skipping {path.name}: not results-YYYY-MM-DD.json", file=sys.stderr)
            continue
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"usability_report: skipping {path.name}: {exc}", file=sys.stderr)
            continue
        if not isinstance(document, dict) or document.get("version") != 1 or document.get("date") != date:
            print(f"usability_report: skipping {path.name}: not an aggregate for {date}", file=sys.stderr)
            continue
        sessions = document.get("sessions")
        if not isinstance(sessions, list):
            print(f"usability_report: skipping {path.name}: sessions is not an array", file=sys.stderr)
            continue
        for session in sessions:
            problem = session_problem(session, date)
            if problem:
                print(f"usability_report: skipping a session in {path.name}: {problem}", file=sys.stderr)
                continue
            key = (date, session["sessionId"])
            previous = best.get(key)
            if previous is None or session.get("revision", 0) >= previous.get("revision", 0):
                best[key] = session
    complete = [session for session in best.values() if session["state"] == "complete"]
    complete.sort(key=lambda item: item.get("startedAt", ""))
    started = sum(1 for session in best.values() if session["state"] == "started")
    incomplete = sum(1 for session in best.values() if session["state"] == "incomplete")
    return complete, started, incomplete


def median(values: list[int]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[middle])
    return (ordered[middle - 1] + ordered[middle]) / 2


def format_seconds(ms: float) -> str:
    total = int(round(ms / 1000))
    if total < 60:
        return f"{total} s"
    minutes, seconds = divmod(total, 60)
    return f"{minutes} m {seconds} s" if seconds else f"{minutes} m"


def task_rows(sessions: list[dict]) -> list[str]:
    tasks: dict[str, dict] = {}
    for session in sessions:
        for task in session["tasks"]:
            entry = tasks.setdefault(task["id"], {"durations": [], "seq": [], "success": 0, "total": 0,
                                                  "revisits": {}, "misclicks": 0})
            entry["total"] += 1
            entry["durations"].append(task["durationMs"])
            entry["seq"].append(task["seq"])
            entry["misclicks"] += task["misclicks"]
            if task["outcome"] == "pass":
                entry["success"] += 1
            seen: set[str] = set()
            for screen in task["path"]:
                if screen in seen:
                    entry["revisits"][screen] = entry["revisits"].get(screen, 0) + 1
                seen.add(screen)

    rows = []
    for tid in sorted(tasks, key=lambda value: int(value[1:])):
        entry = tasks[tid]
        problems = "—"
        ranked = sorted(entry["revisits"].items(), key=lambda item: (-item[1], item[0]))[:3]
        if ranked:
            problems = "; ".join(f"Most lost: {screen} ({count})" for screen, count in ranked)
        seq = sum(entry["seq"]) / len(entry["seq"])
        rows.append(
            f"| {tid} | {entry['success']}/{entry['total']} | {format_seconds(median(entry['durations']))} "
            f"| {seq:.1f} | {problems} | |"
        )
    return rows


def render(markdown: str, sessions: list[dict], started: int = 0, incomplete: int = 0) -> str | None:
    match = RESULTS_RE.search(markdown)
    if not match:
        return None
    table = TABLE_HEADER + "".join(row + "\n" for row in task_rows(sessions))
    if started or incomplete:
        table += f"\n_Incomplete sessions: {started + incomplete} (started {started}, incomplete {incomplete}) — not counted._\n"
    return markdown[:match.start(2)] + "\n" + table + markdown[match.end(2):]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fill the usability Results table from usability/*.json.")
    parser.add_argument("--root", default=".", help="project root (default .)")
    parser.add_argument("--out", default=None, help="markdown to update (default <root>/usability-test.md)")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    target = Path(args.out) if args.out else root / "usability-test.md"
    if not target.exists():
        print(f"usability_report: no {target}", file=sys.stderr)
        return 1
    markdown = target.read_text(encoding="utf-8")
    sessions, started, incomplete = load_sessions(root)
    updated = render(markdown, sessions, started, incomplete)
    if updated is None:
        print("usability_report: no <!-- RESULTS:START --> ... <!-- RESULTS:END --> markers; file left unchanged", file=sys.stderr)
        return 0
    if updated != markdown:
        target.write_text(updated, encoding="utf-8")
    print(f"usability_report: {len(sessions)} session(s) -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
