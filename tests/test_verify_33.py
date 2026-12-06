"""Unit tests for the 3.3 checks in verify.py (docs/3.3-schema.md §2–§5).

Flow/task/report checks are pure Python. The a11y browser check runs when Playwright is
installed and skips otherwise, like tests/test_compare_32.py.
"""
import importlib
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'skills' / 'design-kit' / 'scripts'))
verify = importlib.import_module('verify')


def run(fn, *args):
    verify.errors.clear()
    verify.warns.clear()
    fn(*args)
    return list(verify.errors), list(verify.warns)


def has(messages, *parts):
    return any(all(p in m for p in parts) for m in messages)


def screen_map(mk):
    return dict(re.findall(r'<section class="screen[^"]*" id="([^"]+)"([^>]*)>', mk))


def section(sid, inner='', attrs=''):
    return f'<section class="screen" id="{sid}:mock"{attrs}>{inner}</section>'


class Flow(unittest.TestCase):
    def check(self, mk, design=None, task_ids=None):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            if design is not None:
                (folder / 'design.md').write_text(design, encoding='utf-8')
            return run(verify.flow_checks, folder, mk, screen_map(mk), task_ids or [])

    def test_valid_flow_matches_the_mermaid_block(self):
        mk = (section('login', '<button data-goto="po-list">Sign in</button>', ' data-entry')
              + section('po-list', '<a href="#" data-goto="po-detail">Open</a>')
              + section('po-detail', '<a href="#" data-goto="po-list">Back</a>'))
        design = f'## Flow\n{verify.FLOW_START}\n{verify.flow_mermaid({"login", "po-list", "po-detail"}, {("login", "po-list"), ("po-list", "po-detail"), ("po-detail", "po-list")})}\n{verify.FLOW_END}\n'
        self.assertEqual(self.check(mk, design), ([], []))

    def test_fenced_mermaid_block_matches(self):
        mk = section('login', '<button data-goto="po-list">Go</button>', ' data-entry') + section('po-list')
        body = verify.flow_mermaid({'login', 'po-list'}, {('login', 'po-list')})
        design = f'## Flow\n{verify.FLOW_START}\n```mermaid\n{body}\n```\n{verify.FLOW_END}\n'
        self.assertEqual(self.check(mk, design), ([], []))

    def test_fenced_mermaid_wrong_content_is_an_error(self):
        mk = section('login', '<button data-goto="po-list">Go</button>', ' data-entry') + section('po-list')
        design = f'## Flow\n{verify.FLOW_START}\n```mermaid\nflowchart LR\n  n_wrong["wrong"]\n```\n{verify.FLOW_END}\n'
        errs, _ = self.check(mk, design)
        self.assertTrue(has(errs, 'FLOW block is out of sync'))

    def test_missing_target_is_an_error(self):
        mk = section('login', '<button data-goto="ghost">Go</button>', ' data-entry') + section('po-list')
        errs, _ = self.check(mk, '## Flow\n')
        self.assertTrue(has(errs, 'points to a screen that does not exist'))

    def test_none_is_not_an_edge_and_dead_links_warn(self):
        mk = (section('login', '<a href="#" data-goto="none">Off</a><a href="#">Forgot</a>', ' data-entry')
              + section('po-list'))
        errs, warns = self.check(mk, '## Flow\n')
        self.assertFalse(has(errs, 'data-goto'))
        self.assertTrue(has(warns, 'Forgot', 'no destination'))

    def test_unreachable_screen_warns(self):
        mk = section('login', '<button data-goto="po-list">Go</button>', ' data-entry') + section('po-list') + section('po-form')
        _, warns = self.check(mk, '## Flow\n')
        self.assertTrue(has(warns, 'po-form', 'not reachable'))

    def test_second_data_entry_is_a_root(self):
        mk = (section('login', '<button data-goto="po-list">Go</button>', ' data-entry')
              + section('po-list') + section('po-form', '', ' data-entry'))
        _, warns = self.check(mk, '## Flow\n')
        self.assertFalse(has(warns, 'po-form', 'not reachable'))

    def test_goto_and_onclick_warns(self):
        mk = section('login', '<button data-goto="po-list" onclick="showScreen(\'po-list:mock\')">Go</button>', ' data-entry') + section('po-list')
        _, warns = self.check(mk, '## Flow\n')
        self.assertTrue(has(warns, 'both data-goto and onclick'))

    def test_form_goto_is_not_a_click_trap(self):
        mk = (section('login', '<form data-goto="po-list"><input name="u"></form>', ' data-entry')
              + section('po-list'))
        _, warns = self.check(mk, '## Flow\n')
        self.assertFalse(has(warns, 'captures clicks on form fields'))

    def test_missing_state_and_empty_goto(self):
        mk = (section('login', '<button data-goto="po-list" data-goto-state="error">Go</button><button data-goto="">Bad</button>', ' data-entry')
              + section('po-list'))
        errs, warns = self.check(mk, '## Flow\n')
        self.assertTrue(has(errs, 'data-goto is empty'))
        self.assertTrue(has(warns, 'is not a state of'))

    def test_unknown_task_marker_warns(self):
        mk = section('login', '<button data-goto="po-list" data-task-success="T9">Go</button>', ' data-entry') + section('po-list')
        _, warns = self.check(mk, '## Flow\n', ['T1'])
        self.assertTrue(has(warns, 'T9', 'no matching task'))

    def test_flow_block_mismatch_is_an_error(self):
        mk = section('login', '<button data-goto="po-list">Go</button>', ' data-entry') + section('po-list')
        design = f'## Flow\n{verify.FLOW_START}\nflowchart LR\n  n_x["x"]\n{verify.FLOW_END}\n'
        errs, _ = self.check(mk, design)
        self.assertTrue(has(errs, 'FLOW block is out of sync'))


VALID_TASKS = '''## Tasks

```json usability-tasks
{"version": 1, "entry": "login", "tasks": [
  {"id": "T1", "title": "Sign in", "scenario": "Do it", "start": "login", "success": {"screen": "po-list"}},
  {"id": "T2", "title": "Approve", "scenario": "Do it", "start": "po-list", "success": {"screen": "po-list", "marker": "T2"}}
]}
```

## Measures
'''


class Tasks(unittest.TestCase):
    ids = {'login', 'po-list'}

    def test_valid_block(self):
        tasks, problems = verify.parse_usability_tasks(VALID_TASKS, self.ids, '<button data-task-success="T2">')
        self.assertEqual([t['id'] for t in tasks], ['T1', 'T2'])
        self.assertEqual(problems, [])

    def test_missing_block_warns(self):
        _, problems = verify.parse_usability_tasks('## Tasks\n', self.ids)
        self.assertTrue(any(level == 'warn' and 'no ```json' in message for level, message in problems))

    def test_multiple_and_bad_json_are_errors(self):
        _, problems = verify.parse_usability_tasks(VALID_TASKS + '\n```json usability-tasks\n{}\n```\n', self.ids)
        self.assertTrue(any('keep one' in m for _, m in problems))
        _, problems = verify.parse_usability_tasks('```json usability-tasks\n{no\n```\n', self.ids)
        self.assertTrue(any('not valid JSON' in m for _, m in problems))

    def test_unknown_screen_and_wrong_marker(self):
        text = VALID_TASKS.replace('"po-list"', '"ghost"').replace('"marker": "T2"', '"marker": "T1"')
        _, problems = verify.parse_usability_tasks(text, self.ids, '<button data-task-success="T1">')
        self.assertTrue(any('ghost' in m for _, m in problems))
        self.assertTrue(any('marker must equal' in m for _, m in problems))

    def test_embedded_json_must_match(self):
        mk = '<script type="application/json" id="dk-usability-tasks">{"version":1,"entry":"login","tasks":[]}</script>'
        _, problems = verify.parse_usability_tasks(VALID_TASKS, self.ids, mk)
        self.assertTrue(any('does not match' in m for _, m in problems))


class Report(unittest.TestCase):
    def check(self, table):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            (folder / 'design-qa.md').write_text('# QA\n\n## Accessibility\n' + table + '\n', encoding='utf-8')
            return run(verify.a11y_report_checks, folder, {'login', 'po-list'})

    def test_valid_table(self):
        table = ('| Screen | A1 Name | A2 Target size | A3 Keyboard | A4 Structure | Notes |\n'
                 '|---|---|---|---|---|---|\n'
                 '| login | pass | pass | pass | pass | |\n'
                 '| po-list | pass | warn | pass | pass | |\n')
        self.assertEqual(self.check(table), ([], []))

    def test_bad_value_and_ignored_without_note(self):
        table = ('| Screen | A1 Name | A2 Target size | A3 Keyboard | A4 Structure | Notes |\n'
                 '|---|---|---|---|---|---|\n'
                 '| login | maybe | ignored | pass | pass | |\n')
        errs, warns = self.check(table)
        self.assertTrue(has(errs, 'must be pass/warn/fail/n/a/ignored'))
        self.assertTrue(has(warns, 'ignored without a note'))

    def test_missing_screen_warns(self):
        table = ('| Screen | A1 Name | A2 Target size | A3 Keyboard | A4 Structure | Notes |\n'
                 '|---|---|---|---|---|---|\n'
                 '| login | pass | pass | pass | pass | |\n')
        _, warns = self.check(table)
        self.assertTrue(has(warns, 'po-list'))


class A11yBrowser(unittest.TestCase):
    def _check(self, body):
        try:
            from playwright.sync_api import sync_playwright  # noqa: F401
        except ImportError:
            self.skipTest('playwright is not installed')
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            mock = folder / 'mock.html'
            mock.write_text('<!doctype html><html><body><section class="screen" id="x:mock">'
                            '<h1>X</h1><main>' + body + '</main></section>'
                            '<script>window.showScreen = function () {};</script></body></html>', encoding='utf-8')
            return run(verify.a11y_browser_checks, {'mk': mock}, {'x:mock': ''})

    def test_missing_name_is_an_error(self):
        errs, _ = self._check('<button id="icon"><iconify-icon aria-hidden="true"></iconify-icon></button>')
        self.assertTrue(has(errs, 'a11y A1', 'no accessible name'))

    def test_target_size_ignore_suppresses_only_the_warning(self):
        _, warns = self._check('<button style="width:40px;height:40px" data-a11y-ignore="target-size" '
                               'data-a11y-why="inline link">x</button>')
        self.assertFalse(has(warns, 'a11y A2', 'under 44'))
        errs, _ = self._check('<button style="width:20px;height:20px" data-a11y-ignore="target-size" '
                              'data-a11y-why="inline link">x</button>')
        self.assertTrue(has(errs, 'a11y A2', 'under 24'))

    def test_inline_text_link_is_exempt_but_a_standalone_small_link_is_not(self):
        errs, _ = self._check('<p>Read the <a href="#" style="width:20px;height:20px">terms</a> <span>page</span></p>')
        self.assertFalse(has(errs, 'a11y A2', 'under 24'))
        errs, _ = self._check('<p><a href="#" style="width:20px;height:20px">Terms</a></p>')
        self.assertTrue(has(errs, 'a11y A2', 'under 24'))


if __name__ == '__main__':
    unittest.main()
