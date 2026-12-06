"""Tests for the F2 version compare page (compare.html, UI spec 3.2 §2).

Structural checks always run. Browser checks need Playwright (Chromium); they
skip with a message when it is not installed, like test_browser.py.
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
    return {"tag": "button", "id": cid, "classes": classes or ["mk-btn"], "data": data or {},
            "label": label, "selector": "#" + (cid or "x")}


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


def write_project(root: Path, versions, boxes, index_js=None, write_all_boxes=True):
    (root / "versions").mkdir(parents=True, exist_ok=True)
    if index_js is None:
        index_js = "window.DESIGN_KIT_VERSIONS = " + json.dumps(versions) + ";\n"
    (root / "versions" / "index.js").write_text(index_js, encoding="utf-8")
    for version, data in boxes.items():
        folder = root / "versions" / version
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "boxes.js").write_text("window.DESIGN_KIT_BOXES = " + json.dumps(data) + ";\n", encoding="utf-8")
        for page in data.get("pages", {}):
            (folder / page).mkdir(exist_ok=True)
            for screen, devices in data["pages"][page].items():
                for device in devices:
                    (folder / page / f"{screen}-{device}.png").write_bytes(PNG)


def boxes_for(version, a_list):
    return {
        "version": version,
        "designVersion": version,
        "pages": {"wireframes": {"po-list": {
            "desktop": {"frame": {"w": 1280, "h": 900}, "boxes": a_list},
            "mobile": {"frame": {"w": 375, "h": 812}, "boxes": []},
        }}},
    }


INDEX = [
    {"version": "1.0", "pages": {"wireframes": ["po-list"]}},
    {"version": "1.1", "pages": {"wireframes": ["po-list"]}},
]


class StructuralTest(unittest.TestCase):
    def setUp(self):
        self.html = COMPARE.read_text(encoding="utf-8")

    def test_required_controls_and_regions(self):
        for marker in (
            'id="ver-a"', 'id="ver-b"', 'id="page-seg"', 'id="device-seg"', 'id="view-seg"',
            'id="screen"', 'id="show-changes"', 'id="slider-stage"', 'role="slider"',
            'id="empty"', 'id="banner"', 'id="changes"', 'class="legend"', 'aria-label="Compare options"',
        ):
            self.assertIn(marker, self.html)

    def test_all_copy_is_english_and_matches_the_spec(self):
        for text in (
            "Compare versions", "Version A", "Version B", "Wireframes", "Mock",
            "Desktop", "Mobile", "Side by side", "Slider", "Show changes",
            "Added", "Removed", "Moved", "Resized", "Moved over 8 px · Resized over 4 px",
            "Pick two different versions to see changes.",
            "No changes between A and B.",
            "Take a snapshot to create the first one, then reload this page.",
            "Change highlights are off — boxes could not be read.",
            "No component boxes for A and B. Images still compare; change highlights are off.",
        ):
            self.assertIn(text, self.html)

    def test_works_from_file_without_fetch(self):
        self.assertNotIn("fetch(", self.html)
        self.assertIn('<script src="versions/index.js"></script>', self.html)
        self.assertNotIn("http://", self.html)
        self.assertNotIn("https://", self.html)

    def test_no_inline_event_handlers(self):
        for name in ("onclick=", "onchange=", "onload=", "onerror="):
            self.assertNotIn(" " + name, self.html.lower())

    def test_viewport_and_tolerances(self):
        self.assertIn('name="viewport"', self.html)
        self.assertIn("MOVE_PX = 8", self.html)
        self.assertIn("SIZE_PX = 4", self.html)

    def test_example_copy_is_identical(self):
        example = ROOT / "examples" / "procura-design" / "compare.html"
        self.assertEqual(example.read_text(encoding="utf-8"), self.html)


class CompareBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright  # noqa: F401
        except ImportError as exc:  # pragma: no cover
            raise unittest.SkipTest("playwright is not installed") from exc
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        (cls.root / "compare.html").write_text(COMPARE.read_text(encoding="utf-8"), encoding="utf-8")
        write_project(cls.root, INDEX, {"1.0": boxes_for("1.0", A_BOXES), "1.1": boxes_for("1.1", B_BOXES)})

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

    def open_page(self, root=None, ready="() => !document.getElementById('compare').hidden"):
        page = self.page
        page.goto((root or self.root).joinpath("compare.html").as_uri())
        page.wait_for_function(ready)
        return page

    def project(self, name, **kwargs):
        root = Path(self.tmp.name) / name
        root.mkdir()
        (root / "compare.html").write_text(COMPARE.read_text(encoding="utf-8"), encoding="utf-8")
        write_project(root, **kwargs)
        return root

    def evaluate(self, expression):
        return self.page.evaluate(expression)

    def test_rendered_page_clears_the_default_empty_copy(self):
        self.open_page()
        self.assertTrue(self.evaluate("document.getElementById('empty').hidden"))
        self.assertNotIn("No versions yet", self.evaluate("document.getElementById('empty-title').textContent"))

    # ------------------------------------------------------------- controls
    def test_defaults_and_screens(self):
        page = self.open_page()
        self.assertEqual(self.evaluate("[...document.querySelectorAll('#ver-a option')].map(o => o.value)"), ["1.0", "1.1"])
        self.assertEqual(page.locator("#ver-a").input_value(), "1.0")
        self.assertEqual(page.locator("#ver-b").input_value(), "1.1")
        self.assertEqual(self.evaluate("[...document.querySelectorAll('#screen option')].map(o => o.value)"), ["po-list"])
        self.assertEqual(self.evaluate("document.querySelector('#page-seg [data-page=\"wireframes\"]').getAttribute('aria-pressed')"), "true")

    def test_desktop_shows_the_options_inline_without_the_summary(self):
        page = self.open_page()
        self.assertFalse(page.locator("#more-summary").is_visible())
        self.assertTrue(page.locator("#page-seg").is_visible())
        self.assertTrue(page.locator("#view-seg").is_visible())

    def test_hash_keeps_the_view(self):
        page = self.open_page()
        page.click("#view-seg button[data-view=\"slider\"]")
        page.wait_for_function("() => !document.getElementById('slider-view').hidden")
        page.click("#device-seg button[data-device=\"mobile\"]")
        page.wait_for_function("() => location.hash.includes('d=mobile')")
        self.assertIn("v=slider", self.evaluate("location.hash"))
        self.assertIn("a=1.0", self.evaluate("location.hash"))
        self.assertIn("b=1.1", self.evaluate("location.hash"))

    # ------------------------------------------------------------ diff data
    def test_classification_of_every_status(self):
        self.open_page()
        counts = self.evaluate("""async () => {
          const a = await window.DK.loadBoxes('1.0');
          const b = await window.DK.loadBoxes('1.1');
          const av = window.DK.frameAt(a.data, 'wireframes', 'po-list', 'desktop');
          const bv = window.DK.frameAt(b.data, 'wireframes', 'po-list', 'desktop');
          const entries = window.DK.diffBoxes(av.boxes, bv.boxes);
          const by = {};
          for (const e of entries) by[(e.a?.component?.id || e.b?.component?.id || 'x')] = e.status;
          const drawn = window.DK.drawnEntries(entries);
          return {by, drawn: drawn.length, counts: window.DK.countByStatus(drawn)};
        }""")
        self.assertEqual(counts["by"]["btn-1"], "unchanged")
        self.assertEqual(counts["by"]["size-1"], "resized")
        self.assertEqual(counts["by"]["move-1"], "moved")
        self.assertEqual(counts["by"]["chg-1"], "changed")
        self.assertEqual(counts["by"]["gone-1"], "removed")
        self.assertEqual(counts["by"]["new-1"], "added")
        # changed (no move/resize) is not drawn; ambiguous twins stay unpaired.
        self.assertEqual(counts["drawn"], 7)
        self.assertEqual(counts["counts"]["removed"], 3)
        self.assertEqual(counts["counts"]["added"], 2)

    def test_summary_boxes_and_changes_list(self):
        page = self.open_page()
        self.assertIn("7 changes · 2 added · 3 removed · 1 moved · 1 resized", page.locator("#summary-text").inner_text())
        self.assertEqual(self.evaluate("document.querySelectorAll('#boxes-a .box').length"), 5)
        self.assertEqual(self.evaluate("document.querySelectorAll('#boxes-b .box').length"), 4)
        self.assertEqual(self.evaluate("document.querySelectorAll('#boxes-a .box.resized').length"), 1)
        page.click("#changes summary")
        self.assertIn("Changes (7)", page.locator("#changes-summary").inner_text())
        self.assertEqual(self.evaluate("document.querySelectorAll('#changes-body h3').length"), 4)
        self.assertIn("Added · Added", self.evaluate("document.querySelector('#changes-body button').textContent"))

    def test_changes_list_selects_the_exact_box(self):
        page = self.open_page()
        page.click("#changes summary")
        added = page.locator("#changes-body section:nth-of-type(1) button")
        self.assertEqual(added.count(), 2)
        added.nth(1).click()
        pressed = page.evaluate("""() => [...document.querySelectorAll('.box[aria-pressed=\"true\"]')].map(
            (el) => el.getAttribute('aria-label'))""")
        self.assertEqual(pressed, ["Added · One twin"])

    def test_changes_list_selects_a_visible_slider_box(self):
        page = self.open_page()
        page.click("#view-seg button[data-view=\"slider\"]")
        page.wait_for_function("() => !document.getElementById('slider-view').hidden")
        page.click("#changes summary")
        page.locator("#changes-body section:nth-of-type(1) button").first.click()
        state = self.evaluate("""() => ({
          slider: document.querySelectorAll('#s-boxes-b .box[aria-pressed=\"true\"]').length,
          side: document.querySelectorAll('#boxes-b .box[aria-pressed=\"true\"]').length,
        })""")
        self.assertEqual(state, {"slider": 1, "side": 0})

    def test_slider_keeps_its_width_when_the_window_resizes(self):
        page = self.open_page()
        page.click("#view-seg button[data-view=\"slider\"]")
        page.wait_for_function("() => !document.getElementById('slider-view').hidden")
        before = self.evaluate("document.getElementById('slider-clip').querySelector('img').style.width")
        page.set_viewport_size({"width": 900, "height": 800})
        # The resize handler runs asynchronously; wait for it instead of a fixed 50 ms (flaky).
        page.wait_for_function(
            """(before) => { const img = document.getElementById('slider-clip').querySelector('img');
              const stage = document.getElementById('slider-stage').clientWidth + 'px';
              return img.style.width !== before && img.style.width === stage; }""",
            arg=before, timeout=5000)
        after = self.evaluate("document.getElementById('slider-clip').querySelector('img').style.width")
        stage = self.evaluate("document.getElementById('slider-stage').clientWidth + 'px'")
        self.assertNotEqual(before, after)
        self.assertEqual(after, stage)

    def test_unreadable_boxes_keep_the_images_and_explain(self):
        root = self.project("badboxes", versions=INDEX, boxes={"1.0": boxes_for("1.0", A_BOXES), "1.1": boxes_for("1.1", B_BOXES)})
        (root / "versions" / "1.1" / "boxes.js").write_text('window.DESIGN_KIT_BOXES = {"1.1": {"pages": null}};\n', encoding="utf-8")
        page = self.open_page(root)
        page.wait_for_function("() => document.getElementById('banner').textContent.length > 0")
        self.assertEqual(page.locator("#banner").inner_text(), "Change highlights are off — boxes could not be read.")
        self.assertTrue(page.locator("#img-a").is_visible())
        self.assertTrue(page.locator("#img-b").is_visible())
        self.assertEqual(self.evaluate("document.querySelectorAll('.box').length"), 0)

    def test_slider_role_holds_no_boxes_and_splits_clamp(self):
        page = self.open_page()
        self.assertEqual(self.evaluate("document.querySelectorAll('[role=\"slider\"] .box, [role=\"slider\"] button').length"), 0)
        page.click("#view-seg button[data-view=\"slider\"]")
        page.wait_for_function("() => !document.getElementById('slider-view').hidden")
        page.evaluate("window.DK.setSplit(-20)")
        handle = page.locator("#slider-handle")
        self.assertEqual(handle.get_attribute("aria-valuenow"), "0")
        handle.focus()
        page.keyboard.press("ArrowRight")
        self.assertEqual(handle.get_attribute("aria-valuenow"), "2")
        page.evaluate("window.DK.setSplit(140)")
        self.assertEqual(handle.get_attribute("aria-valuenow"), "100")
        page.keyboard.press("ArrowLeft")
        self.assertEqual(handle.get_attribute("aria-valuenow"), "98")

    def test_geometry_pairs_a_small_resize(self):
        self.open_page()
        result = self.evaluate("""() => {
          const a = [{component: {tag: 'button', id: null, classes: ['mk-btn'], data: {}, label: 'A', selector: 'a'}, rect: {x: 10, y: 10, w: 100, h: 30}}];
          const b = [{component: {tag: 'button', id: null, classes: ['mk-btn'], data: {}, label: 'B', selector: 'b'}, rect: {x: 10, y: 10, w: 107, h: 30}}];
          return window.DK.diffBoxes(a, b).map((entry) => entry.status);
        }""")
        self.assertEqual(result, ["resized"])

    def test_outline_colour_matches_its_change_type(self):
        page = self.open_page()
        expected = {"added": "rgb(21, 128, 61)", "removed": "rgb(185, 28, 28)",
                    "moved": "rgb(180, 83, 9)", "resized": "rgb(29, 78, 216)"}
        got = self.evaluate("""() => Object.fromEntries(['added', 'removed', 'moved', 'resized'].map(
            (status) => [status, getComputedStyle(document.querySelector('.box.' + status)).color]))""")
        self.assertEqual(got, expected)

    def test_outline_stacking_follows_the_change_type(self):
        page = self.open_page()
        order = self.evaluate("""() => ['added', 'removed', 'moved', 'resized'].map(
            (status) => Number(getComputedStyle(document.querySelector('.box.' + status)).zIndex))""")
        self.assertEqual(order, sorted(order, reverse=True))
        page.locator(".box.added").first.click()
        self.assertEqual(self.evaluate("getComputedStyle(document.querySelector('.box.added[aria-pressed=\"true\"]')).zIndex"), "10")

    def test_show_changes_toggles_outlines(self):
        page = self.open_page()
        page.uncheck("#show-changes")
        page.wait_for_function("() => document.querySelectorAll('.box').length === 0")
        page.check("#show-changes")
        page.wait_for_function("() => document.querySelectorAll('.box').length > 0")

    def test_same_version_hides_outlines_and_explains(self):
        page = self.open_page()
        page.select_option("#ver-b", "1.0")
        page.wait_for_function("() => document.getElementById('hint').textContent.includes('Pick two different versions')")
        self.assertEqual(self.evaluate("document.querySelectorAll('.box').length"), 0)
        self.assertIn("Pick two different versions", page.locator("#summary-text").inner_text())

    # -------------------------------------------------------------- slider
    def test_slider_keyboard_and_aria(self):
        page = self.open_page()
        page.click("#view-seg button[data-view=\"slider\"]")
        page.wait_for_function("() => !document.getElementById('slider-view').hidden")
        stage = page.locator("#slider-handle")
        stage.focus()
        page.keyboard.press("ArrowRight")
        self.assertEqual(stage.get_attribute("aria-valuenow"), "52")
        self.assertEqual(stage.get_attribute("aria-valuetext"), "A 52% · B 48%")
        page.keyboard.press("PageUp")
        self.assertEqual(stage.get_attribute("aria-valuenow"), "62")
        page.keyboard.press("End")
        self.assertEqual(stage.get_attribute("aria-valuenow"), "100")
        self.assertEqual(self.evaluate("document.getElementById('slider-clip').style.width"), "100%")

    # --------------------------------------------------------------- states
    def test_375_has_no_horizontal_overflow(self):
        page = self.page
        page.set_viewport_size({"width": 375, "height": 812})
        self.open_page()
        self.assertLessEqual(self.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"), 0)
        summary = page.locator("#more-summary")
        self.assertTrue(summary.is_visible())
        box = summary.bounding_box()
        self.assertIsNotNone(box)
        self.assertGreaterEqual(box["height"], 44)
        self.assertGreater(box["width"], 0)
        self.assertFalse(page.locator("#screen").is_visible())
        page.click("#more-summary")
        page.wait_for_function("() => document.getElementById('more-details').open")
        self.assertTrue(page.locator("#screen").is_visible())
        self.assertLessEqual(self.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"), 0)
        page.click("#view-seg button[data-view=\"slider\"]")
        page.wait_for_function("() => !document.getElementById('slider-view').hidden")
        self.assertLessEqual(self.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"), 0)

    def test_empty_without_versions(self):
        root = Path(self.tmp.name) / "none"
        root.mkdir()
        (root / "compare.html").write_text(COMPARE.read_text(encoding="utf-8"), encoding="utf-8")
        page = self.open_page(root, ready="() => !document.getElementById('empty').hidden")
        self.assertEqual(page.locator("#empty-title").inner_text(), "No versions yet")
        self.assertIn("Take a snapshot", page.locator("#empty-text").inner_text())

    def test_empty_with_one_version(self):
        root = self.project("single", versions=[{"version": "1.0"}], boxes={"1.0": boxes_for("1.0", A_BOXES)})
        page = self.open_page(root, ready="() => !document.getElementById('empty').hidden")
        self.assertEqual(page.locator("#empty-title").inner_text(), "Only one version to compare")

    def test_missing_boxes_shows_a_banner_and_still_compares_images(self):
        root = self.project("noboxes", versions=INDEX, boxes={"1.0": boxes_for("1.0", A_BOXES)})
        # The 1.1 capture exists as an image but its boxes.js was not produced.
        png = root / "versions" / "1.1" / "wireframes" / "po-list-desktop.png"
        png.parent.mkdir(parents=True, exist_ok=True)
        png.write_bytes(PNG)
        page = self.open_page(root)
        page.wait_for_function("() => document.getElementById('banner').textContent.length > 0")
        self.assertEqual(page.locator("#banner").inner_text(),
                         "No component boxes for B. Images still compare; change highlights are off.")
        self.assertEqual(self.evaluate("document.querySelectorAll('.box').length"), 0)
        page.wait_for_function("() => document.getElementById('img-a').naturalWidth > 0 && document.getElementById('img-b').naturalWidth > 0")
        self.assertGreater(self.evaluate("document.getElementById('img-a').naturalWidth"), 0)
        self.assertGreater(self.evaluate("document.getElementById('img-b').naturalWidth"), 0)

    def test_default_screen_skips_listed_screens_without_a_capture(self):
        index = [
            {"version": "1.0", "pages": {"mock": ["design-system", "po-list"]}},
            {"version": "1.1", "pages": {"mock": ["design-system", "po-list"]}},
        ]
        a = boxes_for("1.0", A_BOXES)
        b = boxes_for("1.1", B_BOXES)
        # The mock page only captured po-list, though design-system is listed first.
        for data in (a, b):
            data["pages"]["mock"] = {"po-list": data["pages"]["wireframes"]["po-list"]}
        root = self.project("skip-screen", versions=index, boxes={"1.0": a, "1.1": b})
        page = self.open_page(root)
        self.assertEqual(page.locator("#screen").input_value(), "po-list")
        self.assertIn("7 changes", page.locator("#summary-text").inner_text())

    def test_page_without_screens_shows_the_page_empty_state(self):
        page = self.open_page()
        page.click("#page-seg button[data-page=\"mock\"]")
        page.wait_for_function("() => !document.getElementById('empty').hidden")
        self.assertIn("No screens in Mock for these versions.", page.locator("#empty-title").inner_text())
        self.assertIn("Take a snapshot of this page.", page.locator("#empty-text").inner_text())


if __name__ == "__main__":
    unittest.main()
