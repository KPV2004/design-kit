#!/usr/bin/env python3
"""Embed the usability task block into mock.html for file:// runs (3.3 §2.3).

    python3 _tools/sync_tasks.py [--root .] [--tasks usability-test.md] [--mock mock.html]

Reads the single ```json usability-tasks block from usability-test.md and
writes it as `<script type="application/json" id="dk-usability-tasks">` between
`<!-- USABILITY-TASKS:START -->` and `<!-- USABILITY-TASKS:END -->` in
mock.html. The Markdown stays the only source of truth; verify.py checks that
the embedded JSON equals the block. With no block or no markers the file is left
alone (a warning); more than one block is an error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TASK_BLOCK_RE = re.compile(r"```json\s+usability-tasks\s*\n(.*?)\n```", re.S)
START, END = "<!-- USABILITY-TASKS:START -->", "<!-- USABILITY-TASKS:END -->"


def read_tasks(markdown: str) -> tuple[object | None, str | None]:
    blocks = TASK_BLOCK_RE.findall(markdown)
    if not blocks:
        return None, "usability-test.md has no ```json usability-tasks block; nothing embedded"
    if len(blocks) > 1:
        return None, f"usability-test.md has {len(blocks)} task blocks; keep one"
    try:
        return json.loads(blocks[0]), None
    except ValueError as exc:
        return None, f"usability-test.md task block is not valid JSON: {exc}"


def embed(mock: str, tasks: object) -> tuple[str, str | None]:
    if START not in mock or END not in mock:
        return mock, "mock.html has no USABILITY-TASKS markers; nothing embedded"
    data = json.dumps(tasks, ensure_ascii=False, indent=2, sort_keys=True)
    data = data.replace("</", "<\\/")
    block = f'{START}\n<script type="application/json" id="dk-usability-tasks">\n{data}\n</script>\n{END}'
    head, rest = mock.split(START, 1)
    _, tail = rest.split(END, 1)
    return head + block + tail, None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Embed usability tasks into mock.html for file://.")
    parser.add_argument("--root", default=".", help="project root (default .)")
    parser.add_argument("--tasks", default=None, help="task markdown (default <root>/usability-test.md)")
    parser.add_argument("--mock", default=None, help="mock page (default <root>/mock.html)")
    args = parser.parse_args(argv)
    root = Path(args.root)
    tasks_path = Path(args.tasks) if args.tasks else root / "usability-test.md"
    mock_path = Path(args.mock) if args.mock else root / "mock.html"
    if not tasks_path.exists():
        print(f"sync_tasks: no {tasks_path}", file=sys.stderr)
        return 1
    if not mock_path.exists():
        print(f"sync_tasks: no {mock_path}", file=sys.stderr)
        return 1
    tasks, error = read_tasks(tasks_path.read_text(encoding="utf-8"))
    if error:
        print(f"sync_tasks: {error}", file=sys.stderr)
        return 0 if tasks is None and "no ```json usability-tasks" in error else 1
    mock = mock_path.read_text(encoding="utf-8")
    updated, warning = embed(mock, tasks)
    if warning:
        print(f"sync_tasks: {warning}", file=sys.stderr)
        return 0
    if updated != mock:
        mock_path.write_text(updated, encoding="utf-8")
        print(f"sync_tasks: embedded the task block into {mock_path}")
    else:
        print(f"sync_tasks: {mock_path} is already current")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
