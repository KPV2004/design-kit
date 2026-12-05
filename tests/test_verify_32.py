"""Unit tests for the 3.2 checks in verify.py (docs/3.2-schema.md §5): shared feedback files,
React export structure and version boxes. Every artefact is optional. No browser needed.

Run: python -m unittest discover -s tests -p 'test_verify_32.py'
"""
import importlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'skills' / 'design-kit' / 'scripts'))
verify = importlib.import_module('verify')
export_react = importlib.import_module('export_react')


def run(fn, *args):
    verify.errors.clear()
    verify.warns.clear()
    fn(*args)
    return list(verify.errors), list(verify.warns)


def has(messages, *parts):
    return any(all(p in m for p in parts) for m in messages)


def comment(**patch):
    base = {
        'id': 'c-test01',
        'key': 'screen:po-list',
        'author': 'Kong',
        'createdAt': '2026-12-04T09:12:00.000Z',
        'updatedAt': '2026-12-04T09:40:12.345Z',
        'status': 'open',
        'deleted': False,
        'deletedAt': None,
        'type': 'Fix',
        'text': 'Move the approve button',
        'replies': [],
        'component': {
            'tag': 'button', 'id': None, 'classes': ['wf-btn'], 'data': {},
            'label': 'Approve', 'selector': 'button.wf-btn',
        },
        'anchor': {'frame': 'desktop', 'frameIndex': 0, 'x': 62.4, 'y': 18.1, 'near': 'Approve'},
    }
    base.update(patch)
    return base


def feedback_doc(**patch):
    doc = {'version': 2, 'page': 'wireframes', 'revision': 3,
           'updatedAt': '2026-12-04T09:41:00.000Z', 'comments': [comment()]}
    doc.update(patch)
    return doc


class Feedback(unittest.TestCase):
    def check(self, doc, name='wireframes.json', raw=None):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            (folder / 'feedback').mkdir()
            text = raw if raw is not None else json.dumps(doc)
            (folder / 'feedback' / name).write_text(text, encoding='utf-8')
            return run(verify.feedback_checks, folder)

    def test_valid_is_clean(self):
        self.assertEqual(self.check(feedback_doc()), ([], []))

    def test_absent_folder_is_clean(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run(verify.feedback_checks, Path(d)), ([], []))

    def test_bad_status_and_page(self):
        errs, _ = self.check(feedback_doc(page='mock'))
        self.assertTrue(has(errs, 'does not match the file name'))
        errs, _ = self.check(feedback_doc(comments=[comment(status='closed')]))
        self.assertTrue(has(errs, 'open, answered or done'))

    def test_duplicate_and_bad_ids(self):
        errs, _ = self.check(feedback_doc(comments=[comment(), comment(id='c-test01')]))
        self.assertTrue(has(errs, 'duplicate id'))
        errs, _ = self.check(feedback_doc(comments=[comment(id='bad id')]))
        self.assertTrue(has(errs, 'id must match'))

    def test_tombstone_needs_deleted_at(self):
        errs, _ = self.check(feedback_doc(comments=[comment(deleted=True, deletedAt=None)]))
        self.assertTrue(has(errs, 'needs deletedAt'))
        warned = self.check(feedback_doc(comments=[comment(deleted=False, deletedAt='2026-12-04T09:40:12.345Z')]))[1]
        self.assertTrue(has(warned, 'deletedAt is set'))

    def test_legacy_array_warns(self):
        _, warns = self.check(None, raw=json.dumps([comment()]))
        self.assertTrue(has(warns, 'version 1'))

    def test_legacy_v1_comment_is_readable_not_an_error(self):
        """A 3.1 bare array has no author/createdAt/updatedAt yet (schema §5.1, issue 32-02)."""
        v1 = {'id': 'c-legacy1', 'key': 'screen:po-list', 'type': 'Fix', 'text': 'Move it',
              'done': False, 'at': '2026-12-01T10:00:00.000Z'}
        errs, warns = self.check(None, raw=json.dumps([v1]))
        self.assertEqual(errs, [], 'a legacy v1 comment must only warn')
        self.assertTrue(has(warns, 'version 1'))
        self.assertTrue(has(warns, 'legacy comments have no author'))

    def test_timestamps_must_be_utc_with_milliseconds(self):
        """§1: the only accepted form is YYYY-MM-DDTHH:MM:SS.sssZ (N3 decision)."""
        for bad in ('2026-12-04T10:00:00', '2026-12-04T10:00:00Z',
                    '2026-12-04T10:00:00.000+07:00', '2026-12-04 10:00:00.000Z'):
            with self.subTest(value=bad):
                errs, _ = self.check(feedback_doc(comments=[comment(createdAt=bad)]))
                self.assertTrue(has(errs, 'createdAt must be ISO 8601 UTC'))

    def test_transient_component_state_is_an_error(self):
        comp = comment()['component'] | {'classes': ['wf-btn', 'wf-pick'], 'data': {'data-wf-tab': ''}}
        errs, _ = self.check(feedback_doc(comments=[comment(component=comp)]))
        self.assertTrue(has(errs, 'transient class'))
        self.assertTrue(has(errs, 'transient attribute'))

    def test_limits(self):
        errs, _ = self.check(feedback_doc(comments=[comment(text='x' * 8001)]))
        self.assertTrue(has(errs, 'over the limit') or has(errs, 'max 8000'))
        errs, _ = self.check(feedback_doc(revision=-1))
        self.assertTrue(has(errs, 'revision'))

    def test_damaged_backup_warns_not_errors(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            (folder / 'feedback').mkdir()
            (folder / 'feedback' / 'wireframes.json').write_text(json.dumps(feedback_doc()), encoding='utf-8')
            (folder / 'feedback' / 'mock.json.bad-20261204T100000').write_text('{broken', encoding='utf-8')
            errs, warns = run(verify.feedback_checks, folder)
            self.assertEqual(errs, [])
            self.assertTrue(has(warns, 'backup of a damaged feedback file'))

    def test_invalid_json(self):
        errs, _ = self.check(None, raw='{not json')
        self.assertTrue(has(errs, 'not valid UTF-8 JSON'))


SCREEN = """import { Button } from "@/components/ui/button";
import { MkCard } from "../components/MkCard";

const copy = { t1: "Approve" };

export function PoList({ state = "default" }: { state?: string }) {
  return (
    <div className="p-4" data-state={state}>
      <Button variant="primary">{copy.t1}</Button>
      <MkCard />
    </div>
  );
}
"""

MANIFEST = {
    'version': 1,
    'screens': [{
        'id': 'po-list', 'file': 'screens/PoList.tsx',
        'mapped': [{'class': 'mk-btn mk-btn-primary', 'component': 'Button', 'source': 'components/ui/button'}],
    }],
    'generated': ['MkCard'],
}


class Export(unittest.TestCase):
    def scaffold(self, screen=SCREEN, manifest=MANIFEST, component=True):
        d = tempfile.TemporaryDirectory()
        root = Path(d.name) / 'export' / 'react'
        (root / 'screens').mkdir(parents=True)
        (root / 'components').mkdir()
        (root / 'screens' / 'PoList.tsx').write_text(screen, encoding='utf-8')
        if component:
            (root / 'components' / 'MkCard.tsx').write_text(
                'export function MkCard() { return <div className="mk-card" />; }\n', encoding='utf-8')
        if manifest is not None:
            (root / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
        self.addCleanup(d.cleanup)
        return Path(d.name)

    def check(self, **kwargs):
        return run(verify.export_checks, self.scaffold(**kwargs))

    def test_valid_is_clean(self):
        self.assertEqual(self.check(), ([], []))

    def test_absent_is_clean(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run(verify.export_checks, Path(d)), ([], []))

    def test_empty_export_warns(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'export' / 'react').mkdir(parents=True)
            errs, warns = run(verify.export_checks, Path(d))
            self.assertEqual(errs, [])
            self.assertTrue(has(warns, 'no .tsx files'))

    def test_class_attribute_and_onclick(self):
        errs, _ = self.check(screen='export function X() { return <div class="a" onclick="go()" />; }\n')
        self.assertTrue(has(errs, 'use className'))
        self.assertTrue(has(errs, 'onclick'))

    def test_unbalanced_tags(self):
        errs, _ = self.check(screen='export function X() { return <div><span></div>; }\n')
        self.assertTrue(has(errs, 'does not match'))

    def test_full_html5_and_svg_tags_are_not_false_errors(self):
        """aside/header/article/dialog/svg were missing from the tag list (issue 32-01)."""
        screen = """export function PoDetail() {
  return (
    <article className="a">
      <header><h1>Detail</h1></header>
      <aside><dl><dt>Qty</dt><dd>3</dd></dl></aside>
      <dialog open><p>Hi</p></dialog>
      <figure><figcaption>Cap</figcaption></figure>
      <svg viewBox="0 0 10 10"><path d="M0 0h10v10z" /></svg>
    </article>
  );
}
"""
        self.assertEqual(self.check(screen=screen), ([], []))

    def test_real_example_export_has_no_export_errors(self):
        """verify must accept the file export_react.py generates from the example (issue 32-01)."""
        example = ROOT / 'examples' / 'procura-design'
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name in ('design.md', 'wireframes.html', 'mock.html'):
                shutil.copy2(example / name, root / name)
            shutil.copytree(example / '_engine', root / '_engine')
            self.assertEqual(export_react.main([str(root)]), 0, 'export_react failed')
            errs, _ = run(verify.export_checks, root)
            self.assertEqual(errs, [], f'verify rejected a valid export: {errs}')

    def test_mapped_class_left(self):
        screen = SCREEN.replace('<Button variant="primary">', '<div className="mk-btn mk-btn-primary">')
        errs, _ = self.check(screen=screen)
        self.assertTrue(has(errs, 'mapped class'))

    def test_missing_relative_import(self):
        errs, _ = self.check(component=False)
        self.assertTrue(has(errs, 'does not resolve'))

    def test_manifest_missing(self):
        errs, _ = self.check(manifest=None)
        self.assertTrue(has(errs, 'manifest.json is missing'))

    def test_manifest_lists_missing_file(self):
        broken = json.loads(json.dumps(MANIFEST))
        broken['screens'][0]['file'] = 'screens/Gone.tsx'
        errs, _ = self.check(manifest=broken)
        self.assertTrue(has(errs, 'the file is missing'))


class Boxes(unittest.TestCase):
    def scaffold(self, doc, png=True):
        d = tempfile.TemporaryDirectory()
        folder = Path(d.name)
        target = folder / 'versions' / '1.2'
        (target / 'wireframes').mkdir(parents=True)
        (target / 'boxes.json').write_text(json.dumps(doc), encoding='utf-8')
        if png:
            (target / 'wireframes' / 'po-list-desktop.png').write_bytes(b'')
        self.addCleanup(d.cleanup)
        return folder

    def doc(self, **patch):
        base = {
            'version': 1, 'designVersion': '1.2', 'generatedAt': '2026-12-04T10:00:00.000Z',
            'pages': {'wireframes': {'po-list': {'desktop': {
                'frame': {'w': 1280, 'h': 900},
                'boxes': [{'component': {'tag': 'button', 'classes': ['wf-btn'], 'selector': 'button.wf-btn'},
                           'rect': {'x': 980, 'y': 24, 'w': 120, 'h': 36}}],
            }}}},
        }
        base.update(patch)
        return base

    def test_valid_is_clean(self):
        folder = self.scaffold(self.doc())
        self.assertEqual(run(verify.boxes_checks, folder), ([], []))

    def test_bad_rect_and_version(self):
        doc = self.doc(version=2)
        doc['pages']['wireframes']['po-list']['desktop']['boxes'][0]['rect'] = {'x': '10', 'y': 0, 'w': 0, 'h': 20}
        folder = self.scaffold(doc)
        errs, _ = run(verify.boxes_checks, folder)
        self.assertTrue(has(errs, 'version must be 1'))
        self.assertTrue(has(errs, 'rect.x must be a number'))
        self.assertTrue(has(errs, 'rect.w must be positive'))

    def test_negative_rect_is_an_error(self):
        """rect is CSS px from the frame origin, so x/y are never negative (issue 32-03)."""
        doc = self.doc()
        doc['pages']['wireframes']['po-list']['desktop']['boxes'][0]['rect']['x'] = -5
        folder = self.scaffold(doc)
        errs, _ = run(verify.boxes_checks, folder)
        self.assertTrue(has(errs, 'rect.x must be ≥ 0'))

    def test_missing_png_warns(self):
        folder = self.scaffold(self.doc(), png=False)
        errs, warns = run(verify.boxes_checks, folder)
        self.assertEqual(errs, [])
        self.assertTrue(has(warns, 'no screenshot'))

    def test_absent_is_clean(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run(verify.boxes_checks, Path(d)), ([], []))


if __name__ == '__main__':
    unittest.main()
