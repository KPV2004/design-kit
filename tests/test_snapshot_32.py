"""Tests for snapshot.py (F2-1, docs/3.2-schema.md §3).

Run: python -m unittest discover -s tests -p 'test_snapshot_32.py'
The capture test needs Playwright with Chromium; it skips with a reason when they are missing.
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
snapshot = importlib.import_module('snapshot')

EXAMPLE = ROOT / 'examples' / 'procura-design'


def playwright_ready():
    sync_playwright = snapshot.load_playwright()
    if sync_playwright is None:
        return False, 'playwright is not installed'
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            browser.close()
    except Exception as exc:  # browser binary missing / sandbox
        return False, f'chromium cannot launch: {exc}'
    return True, ''


class Version(unittest.TestCase):
    def test_from_design(self):
        self.assertEqual(snapshot.version_from_design('# X\n> Version: 1.2 · Device model: web\n'), '1.2')
        self.assertEqual(snapshot.version_from_design('## Changelog\n| 3.0 | — |'), None)
        self.assertIsNone(snapshot.version_from_design('Version: v2'), 'a version must start with a digit')

    def test_safe_version(self):
        self.assertEqual(snapshot.safe_version(' 1.2 '), '1.2')
        for bad in ('', '../x', '1/2', '.hidden', '-1'):
            with self.assertRaises(ValueError):
                snapshot.safe_version(bad)


class WithoutPlaywright(unittest.TestCase):
    def test_prints_install_and_exits_zero(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / 'design.md').write_text('> Version: 1.2\n', encoding='utf-8')
            (root / 'wireframes.html').write_text('', encoding='utf-8')
            (root / 'mock.html').write_text('', encoding='utf-8')
            original = snapshot.load_playwright
            snapshot.load_playwright = lambda: None
            try:
                import io
                from contextlib import redirect_stdout
                buf = io.StringIO()
                with redirect_stdout(buf):
                    code = snapshot.main(['--root', str(root)])
            finally:
                snapshot.load_playwright = original
            self.assertEqual(code, 0)
            self.assertIn('pip install playwright', buf.getvalue())
            self.assertIn('playwright install chromium', buf.getvalue())

    def test_missing_version_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / 'design.md').write_text('no version here\n', encoding='utf-8')
            (root / 'wireframes.html').write_text('', encoding='utf-8')
            (root / 'mock.html').write_text('', encoding='utf-8')
            self.assertEqual(snapshot.main(['--root', str(root)]), 2)


class Capture(unittest.TestCase):
    """One wireframe screen and one mock screen, captured from a copy of the example project."""

    def setUp(self):
        ready, reason = playwright_ready()
        if not ready:
            self.skipTest(reason)
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for name in ('design.md', 'wireframes.html', 'mock.html'):
            shutil.copy2(EXAMPLE / name, self.root / name)
        shutil.copytree(EXAMPLE / '_engine', self.root / '_engine')

    def tearDown(self):
        self.tmp.cleanup()

    def run_snapshot(self, page, screen, version='9.9'):
        return snapshot.main(['--root', str(self.root), '--version', version,
                              '--page', page, '--screen', screen, '--timeout', '60'])

    def test_wireframe_capture_is_deterministic(self):
        self.assertEqual(self.run_snapshot('wireframes', 'po-list'), 0, 'snapshot failed')
        boxes = self.root / 'versions' / '9.9' / 'boxes.json'
        self.assertTrue(boxes.exists(), 'no boxes.json')
        first = boxes.read_bytes()
        doc = json.loads(first)
        self.assertEqual(doc['version'], 1)
        self.assertEqual(doc['designVersion'], '9.9')
        self.assertNotIn('generatedAt', doc, 'a timestamp would make the file change on every run')
        screen = doc['pages']['wireframes']['po-list']
        self.assertIn('desktop', screen)
        self.assertGreater(len(screen['desktop']['boxes']), 0, 'no component boxes')
        box = screen['desktop']['boxes'][0]
        self.assertTrue(box['component']['tag'])
        self.assertTrue(box['component']['selector'])
        for key in ('x', 'y', 'w', 'h'):
            self.assertIsInstance(box['rect'][key], (int, float))
        self.assertTrue((self.root / 'versions' / '9.9' / 'wireframes' / 'po-list-desktop.png').exists(),
                        'no wireframe PNG')
        index = self.root / 'versions' / 'index.js'
        version_js = self.root / 'versions' / '9.9' / 'boxes.js'
        self.assertTrue(index.exists(), 'no versions/index.js for file:// compare')
        self.assertTrue(version_js.exists(), 'no versions/<ver>/boxes.js')
        first_index, first_js = index.read_bytes(), version_js.read_bytes()
        self.assertIn(b'window.DESIGN_KIT_VERSIONS', first_index)
        self.assertIn(b'window.DESIGN_KIT_BOXES', first_js)
        # The same project and version must produce the same files.
        self.assertEqual(self.run_snapshot('wireframes', 'po-list'), 0)
        self.assertEqual(boxes.read_bytes(), first, 'boxes.json changed between runs')
        self.assertEqual(index.read_bytes(), first_index, 'index.js changed between runs')
        self.assertEqual(version_js.read_bytes(), first_js, 'boxes.js changed between runs')
        # compare.html relies on script tags because fetch() is blocked on file://.
        probe = self.root / 'probe.html'
        probe.write_text('<script src="versions/index.js"></script>\n'
                         '<script src="versions/9.9/boxes.js"></script>\n', encoding='utf-8')
        sync_playwright = snapshot.load_playwright()
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            page.goto(probe.as_uri(), wait_until='load')
            state = page.evaluate("""() => ({
                isArray: Array.isArray(window.DESIGN_KIT_VERSIONS),
                versions: (window.DESIGN_KIT_VERSIONS || []).map((v) => v.version),
                pages: window.DESIGN_KIT_VERSIONS[0].pages,
                boxes: Object.keys(window.DESIGN_KIT_BOXES || {}),
            })""")
            browser.close()
        self.assertTrue(state['isArray'], 'compare.html needs DESIGN_KIT_VERSIONS to be an array')
        self.assertEqual(state['versions'], ['9.9'])
        self.assertEqual(state['pages']['wireframes'], ['po-list'], 'pages[page] must be an array of screen ids')
        self.assertEqual(state['boxes'], ['9.9'])

    def test_compare_html_loads_the_generated_index_on_file(self):
        """F2 end to end: snapshot output is what compare.html reads on file:// (issue 32-04)."""
        self.assertEqual(self.run_snapshot('wireframes', 'po-list', version='9.8'), 0)
        self.assertEqual(self.run_snapshot('wireframes', 'po-list', version='9.9'), 0)
        shutil.copy2(ROOT / 'skills' / 'design-kit' / 'assets' / 'project' / 'compare.html',
                     self.root / 'compare.html')
        sync_playwright = snapshot.load_playwright()
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            page.goto((self.root / 'compare.html').as_uri(), wait_until='load')
            page.wait_for_function("() => Array.isArray(window.DESIGN_KIT_VERSIONS) && "
                                   "document.querySelector('#ver-a') && "
                                   "document.querySelector('#ver-a').options.length >= 2 && "
                                   "document.querySelector('#empty').hidden && "
                                   "document.querySelector('#screen').options.length > 0")
            state = page.evaluate("""() => ({
                title: document.querySelector('#empty-title')?.textContent || '',
                order: window.DESIGN_KIT_VERSIONS.map((v) => v.version),
                select: Array.from(document.querySelector('#ver-a').options).map((o) => o.value),
            })""")
            browser.close()
        self.assertNotIn('No versions yet', state['title'])
        self.assertEqual(state['order'], ['9.8', '9.9'], 'versions must be oldest first')
        self.assertEqual(state['select'], ['9.8', '9.9'])

    def test_mock_capture_from_the_iframe(self):
        self.assertEqual(self.run_snapshot('mock', 'po-list', version='9.8'), 0, 'snapshot failed')
        boxes = json.loads((self.root / 'versions' / '9.8' / 'boxes.json').read_text(encoding='utf-8'))
        screen = boxes['pages']['mock']['po-list']
        self.assertTrue(screen, 'no mock screen captured')
        self.assertGreater(len(next(iter(screen.values()))['boxes']), 0, 'no mock component boxes')
        png = self.root / 'versions' / '9.8' / 'mock' / 'po-list-desktop.png'
        self.assertTrue(png.exists() and png.stat().st_size > 0, 'no mock PNG')


if __name__ == '__main__':
    unittest.main()
