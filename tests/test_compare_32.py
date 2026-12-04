"""Tests for the F2 version compare page (compare.html).

Structural checks always run. Browser checks need Playwright (Chromium); they
are skipped with a message when it is not installed, like test_browser.py.
"""

import base64
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPARE = ROOT / "skills" / "design-kit" / "assets" / "project" / "compare.html"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Z2S8AAAAASUVORK5CYII="
)


def box(component, x, y, w=100, h=30):
    return {"component": component, "rect": {"x": x, "y": y, "w": w, "h": h}}


def comp(cid=None, classes=None, label="", data=None):
    return {"tag": "button", "id": cid, "classes": classes or ["mk-btn"], "data": data or {}, "label": label, "selector": "#" + (cid or "x")}


A_BOXES = [
    box(comp("btn-1", ["mk-btn", "mk-btn-primary"], "Approve"), 10, 10),
    box(comp("size-1", ["mk-btn"], "Resize me"), 10, 100, 100),
    box(comp("move-1", ["mk-btn"], "Move me"), 10, 200),
    box(comp("chg-1", ["mk-btn"], "Old label"), 10, 300),
    box(comp("gone-1", ["mk-chip"], "Removed"), 10, 400),
    box(comp(None, ["mk-badge"], "Twin", {"role": "status"}), 10, 500),
    box(comp(None, ["mk-badge"], "Twin", {"role": "status"}), 200, 500),
]
B_BOXES = [
    box(comp("btn-1", ["mk-btn", "mk-btn-primary"], "Approve"), 10, 10),
    box(comp("size-1", ["mk-btn"], "Resize me"), 10, 100, 130),
    box(comp("move-1", ["mk-btn"], "Move me"), 80, 200),
    box(comp("chg-1", ["mk-btn"], "New label"), 10, 300),
    box(comp("new-1", ["mk-chip"], "Added"), 10, 600),
    box(comp("twin-b", ["mk-badge"], "One twin", {"role": "status"}), 10, 700),
]


def write_project(root: Path, versions, boxes, index_js=None):
    (root / "versions").mkdir(parents=True, exist_ok=True)
    if index_js is None:
        index_js = "window.DESIGN_KIT_VERSIONS = " + json.dumps(versions) + ";\n"
    (root / "versions" / "index.js").write_text(index_js, encoding="utf-8")
    for version, data in boxes.items():
        folder = root / "versions" / version
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "boxes.js").write_text(
            "window.DESIGN_KIT_BOXES = " + json.dumps(data) + ";\n", encoding="utf-8"
        )
        for page in data.get("pages", {}):
            (folder / page).mkdir(exist_ok=True)
            for screen, devices in data["pages"][page].items():
                for device in devices:
                    (folder / page / f"{screen}-{device}.png").write_bytes(PNG)


def boxes_for(version, a_list, b_list=None):
    return {
        "version": version,
        "designVersion": version,
        "pages": {
            "wireframes": {
                "po-list": {
                    "desktop": {"frame": {"w": 1280, "h": 900}, "boxes": a_list},
                    "mobile": {"frame": {"w": 375, "h": 812}, "boxes": []},
                }
            }
        },
    }


class StructuralTest(unittest.TestCase):
    def setUp(self):
        self.html = COMPARE.read_text(encoding="utf-8")

    def test_required_controls_and_regions(self):
        for marker in (
            'id="ver-a"', 'id="ver-b"', 'id="page"', 'id="screen"', 'id="device"',
            'id="mode"', 'id="slider"', 'id="slider-view"',
            'id="empty"', 'id="status"', 'aria-live="polite"', 'class="legend"',
        ):
            self.assertIn(marker, self.html)

    def test_works_from_file_without_fetch(self):
        self.assertNotIn("fetch(", self.html)
        self.assertIn('<script src="versions/index.js"></script>', self.html)
        self.assertNotIn("http://", self.html)
        self.assertNotIn("https://", self.html)

    def test_no_inline_event_handlers(self):
        for name in ("onclick", "onchange", "onload=", "onerror="):
            self.assertNotIn(" " + name, self.html.lower())

    def test_viewport_and_english_copy(self):
        self.assertIn('name="viewport"', self.html)
        self.assertIn("Compare design versions", self.html)
        self.assertIn("Run python3 _tools/snapshot.py", self.html)

    def test_example_copy_is_identical(self):
        example = ROOT / "examples" / "procura-design" / "compare.html"
        self.assertEqual(example.read_text(encoding="utf-8"), self.html)


class CompareBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright  # noqa: F401
        except ImportError as exc:  # pragma: no cover - machine without playwright
            raise unittest.SkipTest("playwright is not installed") from exc
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        (cls.root / "compare.html").write_text(COMPARE.read_text(encoding="utf-8"), encoding="utf-8")
        write_project(
            cls.root,
            [{"version": "1.0", "pages": {"wireframes": ["po-list"]}},
             {"version": "1.1", "pages": {"wireframes": ["po-list"]}}],
            {"1.0": boxes_for("1.0", A_BOXES), "1.1": boxes_for("1.1", B_BOXES)},
        )
        cls.empty_root = Path(cls.tmp.name) / "empty"
        cls.empty_root.mkdir()
        (cls.empty_root / "compare.html").write_text(COMPARE.read_text(encoding="utf-8"), encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        self.browser = self._pw.chromium.launch()
        self.page = self.browser.new_page(viewport={"width": 1280, "height": 900})
        self.errors = []
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))

    def tearDown(self):
        self.browser.close()
        self._pw.stop()
        self.assertEqual(self.errors, [], "page errors")

    def open_page(self, root=None):
        page = self.page
        page.goto((root or self.root).joinpath("compare.html").as_uri())
        page.wait_for_function("() => window.DK && document.querySelectorAll('#ver-a option').length >= 2")
        return page

    def evaluate(self, expression):
        return self.page.evaluate(expression)

    def test_selects_are_filled_from_the_index(self):
        page = self.open_page()
        self.assertEqual(self.evaluate("[...document.querySelectorAll('#ver-a option')].map(o => o.value)"), ["1.0", "1.1"])
        self.assertEqual(page.locator("#ver-a").input_value(), "1.0")
        self.assertEqual(page.locator("#ver-b").input_value(), "1.1")
        self.assertEqual(self.evaluate("[...document.querySelectorAll('#screen option')].map(o => o.value)"), ["po-list"])

    def test_classification_of_every_status(self):
        self.open_page()
        counts = self.evaluate("""async () => {
          const a = await window.DK.loadBoxes('1.0');
          const b = await window.DK.loadBoxes('1.1');
          const av = window.DK.frameAt(a, 'wireframes', 'po-list', 'desktop');
          const bv = window.DK.frameAt(b, 'wireframes', 'po-list', 'desktop');
          const entries = window.DK.diffBoxes(av.boxes, bv.boxes);
          const out = {};
          for (const e of entries) out[(e.a?.component?.id || e.b?.component?.id || 'x')] = e.status;
          return {out, counts: window.DK.countByStatus(entries), n: entries.length};
        }""")
        self.assertEqual(counts["out"]["btn-1"], "unchanged")
        self.assertEqual(counts["out"]["size-1"], "resized")
        self.assertEqual(counts["out"]["move-1"], "moved")
        self.assertEqual(counts["out"]["chg-1"], "changed")
        self.assertEqual(counts["out"]["gone-1"], "removed")
        self.assertEqual(counts["out"]["new-1"], "added")
        # Two identical candidates on one side are ambiguous: no pair is made.
        self.assertEqual(counts["n"], 9)  # 4 pairs + 3 removed + 2 added; ambiguous twins stay unpaired
        self.assertEqual(counts["counts"]["removed"], 3)  # gone-1 and the two twins
        self.assertEqual(counts["counts"]["added"], 2)    # new-1 and the unmatched B twin

    def test_legend_counts_and_boxes_are_rendered(self):
        page = self.open_page()
        page.wait_for_function("() => !document.getElementById('compare').hidden")
        self.assertEqual(page.locator("#count-added").inner_text(), "Added 2")
        self.assertEqual(page.locator("#count-removed").inner_text(), "Removed 3")
        self.assertIn("Moved, resized or changed 3", page.locator("#count-changed").inner_text())
        self.assertEqual(self.evaluate("document.querySelectorAll('#boxes-b .box').length"), 6)
        self.assertIn("9 components compared", page.locator("#status").inner_text())

    def test_slider_mode_and_keyboard(self):
        page = self.open_page()
        page.select_option("#mode", "slider")
        page.wait_for_function("() => !document.getElementById('slider-view').hidden")
        slider = page.locator("#slider")
        slider.focus()
        before = self.evaluate("document.getElementById('s-overlay').style.clipPath")
        page.keyboard.press("ArrowRight")
        after = self.evaluate("document.getElementById('s-overlay').style.clipPath")
        self.assertNotEqual(before, after)
        self.assertIn("51%", after)

    def test_375_has_no_horizontal_overflow(self):
        page = self.page
        page.set_viewport_size({"width": 375, "height": 812})
        self.open_page()
        page.wait_for_function("() => !document.getElementById('compare').hidden")
        overflow = self.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        self.assertLessEqual(overflow, 0)

    def test_empty_state_without_versions(self):
        page = self.page
        page.goto(self.empty_root.joinpath("compare.html").as_uri())
        page.wait_for_function("() => !document.getElementById('empty').hidden")
        self.assertIn("snapshot.py", page.locator("#empty-text").inner_text())

    def test_single_version_state(self):
        root = Path(self.tmp.name) / "single"
        root.mkdir()
        (root / "compare.html").write_text(COMPARE.read_text(encoding="utf-8"), encoding="utf-8")
        write_project(root, [{"version": "1.0"}], {"1.0": boxes_for("1.0", A_BOXES)})
        self.page.goto(root.joinpath("compare.html").as_uri())
        self.page.wait_for_function("() => !document.getElementById('empty').hidden")
        self.assertIn("two captures", self.page.locator("#empty-text").inner_text() + self.page.locator("#empty-title").inner_text())

    def test_missing_boxes_state(self):
        root = Path(self.tmp.name) / "noboxes"
        root.mkdir()
        (root / "compare.html").write_text(COMPARE.read_text(encoding="utf-8"), encoding="utf-8")
        write_project(root, [{"version": "1.0"}, {"version": "1.1"}], {"1.0": boxes_for("1.0", A_BOXES)})
        self.page.goto(root.joinpath("compare.html").as_uri())
        self.page.wait_for_function("() => !document.getElementById('empty').hidden", timeout=5000)
        self.assertIn("boxes.json",
                      self.page.locator("#empty-title").inner_text() + " " + self.page.locator("#empty-text").inner_text())


if __name__ == "__main__":
    unittest.main()
