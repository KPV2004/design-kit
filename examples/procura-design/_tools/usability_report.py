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
SESSION_ID_RE = re.compile(r"^P[0-9]{1,3}$")
TASK_ID_RE = re.compile(r"^T[0-9]+$")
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


def session_problem(session: object, date: str) -> str | None:
    """Return why a session is unusable, or None."""
    if not isinstance(session, dict):
        return "not an object"
    if session.get("version") != 1:
        return "version must be 1"
    sid = session.get("sessionId")
    if not isinstance(sid, str) or not SESSION_ID_RE.match(sid):
        return "bad sessionId"
    if session.get("date") != date:
        return "date does not match its file"
    if not is_iso(session.get("startedAt")) or not is_iso(session.get("endedAt")):
        return "bad timestamps"
    if session.get("device") not in ("desktop", "tablet", "mobile"):
        return "bad device"
    tasks = session.get("tasks")
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= 20:
        return "bad tasks"
    seen: set[str] = set()
    for task in tasks:
        if not isinstance(task, dict):
            return "bad task"
        tid = task.get("id")
        if not isinstance(tid, str) or not TASK_ID_RE.match(tid) or tid in seen:
            return "bad task id"
        seen.add(tid)
        if not is_iso(task.get("startedAt")) or not is_iso(task.get("endedAt")):
            return f"{tid} bad timestamps"
        duration = task.get("durationMs")
        if not isinstance(duration, int) or isinstance(duration, bool) or duration < 0:
            return f"{tid} bad duration"
        clicks, misclicks = task.get("clicks"), task.get("misclicks")
        if not isinstance(clicks, int) or isinstance(clicks, bool) or clicks < 0:
            return f"{tid} bad clicks"
        if not isinstance(misclicks, int) or isinstance(misclicks, bool) or not 0 <= misclicks <= clicks:
            return f"{tid} bad misclicks"
        path = task.get("path")
        if not isinstance(path, list) or not 1 <= len(path) <= 100 or not all(isinstance(x, str) for x in path):
            return f"{tid} bad path"
        if task.get("outcome") not in ("pass", "help", "fail"):
            return f"{tid} bad outcome"
        seq = task.get("seq")
        if not isinstance(seq, int) or isinstance(seq, bool) or not 1 <= seq <= 7:
            return f"{tid} bad seq"
    return None


def load_sessions(root: Path) -> list[dict]:
    """All valid sessions, oldest first, de-duplicated by (date, sessionId)."""
    directory = root / "usability"
    if not directory.is_dir():
        return []
    best: dict[tuple[str, str], dict] = {}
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
            if previous is None or session.get("endedAt", "") >= previous.get("endedAt", ""):
                best[key] = session
    return [best[key] for key in sorted(best, key=lambda k: (k[0], best[k].get("startedAt", "")))]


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
        elif entry["misclicks"]:
            problems = f"Misclicks: {entry['misclicks']}"
        seq = sum(entry["seq"]) / len(entry["seq"])
        rows.append(
            f"| {tid} | {entry['success']}/{entry['total']} | {format_seconds(median(entry['durations']))} "
            f"| {seq:.1f} | {problems} | |"
        )
    return rows


def render(markdown: str, sessions: list[dict]) -> str | None:
    match = RESULTS_RE.search(markdown)
    if not match:
        return None
    table = TABLE_HEADER + "".join(row + "\n" for row in task_rows(sessions))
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
    sessions = load_sessions(root)
    updated = render(markdown, sessions)
    if updated is None:
        print("usability_report: no <!-- RESULTS:START --> ... <!-- RESULTS:END --> markers; file left unchanged", file=sys.stderr)
        return 0
    if updated != markdown:
        target.write_text(updated, encoding="utf-8")
    print(f"usability_report: {len(sessions)} session(s) -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
