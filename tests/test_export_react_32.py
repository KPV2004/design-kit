"""Tests for the F3 React exporter (skills/design-kit/scripts/export_react.py)."""

import importlib.util
import json
import re
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "skills" / "design-kit" / "scripts" / "export_react.py"
EXAMPLE = REPO / "examples" / "procura-design"

spec = importlib.util.spec_from_file_location("dk_export_react", SCRIPT)
export = importlib.util.module_from_spec(spec)
spec.loader.exec_module(export)

DESIGN = """# Demo design

## 2. Colors

| Token | Hex | Usage |
|---|---|---|
| brand-600 | #2563eb | Primary |

### 5.1 Component mapping

| Design component | Code component | Source | Props / variants | Notes |
|---|---|---|---|---|
| `mk-btn mk-btn-primary` | `<Button variant="default">` | shadcn/ui `components/ui/button` | `mk-btn-sm` → size sm | one per view |
| `mk-badge-*` | `<StatusBadge>` | `src/components/status-badge.tsx` | | text + dot |
| `mk-card` | `<Card>` | TBD | | |
"""

MOCK = """<!doctype html>
<html><body>
<section class="screen" id="demo-list:mock" data-title="Demo">
  <div class="mk-card" data-state="empty">
    <button class="mk-btn mk-btn-primary mk-btn-sm w-full" type="button"
            onclick="showScreen('other:mock')">New order</button>
    <span class="mk-badge mk-badge-success">Approved</span>
    <span class="mk-badge">Plain badge</span>
    <label for="q" class="mk-label" style="margin-top: 4px">Search</label>
    <input id="q" class="mk-input" placeholder="Search here" value="PO-1">
    <img src="x.png" alt="Logo">
    <script>console.log('engine')</script>
    <span class="anno">1</span>
  </div>
</section>
</body></html>
"""


class ExportReactTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "design.md").write_text(DESIGN, encoding="utf-8")
        (self.root / "mock.html").write_text(MOCK, encoding="utf-8")
        tools = self.root / "_tools"
        tools.mkdir()
        (tools / "export_tokens.py").write_text(
            (REPO / "skills" / "design-kit" / "scripts" / "export_tokens.py").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        self.out = self.root / "export" / "react"

    def tearDown(self):
        self.tmp.cleanup()

    def run_export(self, root=None):
        stderr = StringIO()
        with redirect_stderr(stderr):
            code = export.run(root or self.root, self.out, "@/")
        return code, stderr.getvalue()

    def test_mapping_table_is_parsed(self):
        rows, found = export.parse_mapping(DESIGN)
        self.assertTrue(found)
        self.assertEqual(rows[0]["classes"], ["mk-btn", "mk-btn-primary"])
        self.assertEqual(rows[0]["component"], "Button")
        self.assertEqual(rows[0]["props"], {"variant": "default"})
        self.assertEqual(export.source_spec(rows[0]), ("path", "components/ui/button"))
        self.assertEqual(export.source_spec(rows[1])[0], "path")
        self.assertEqual(export.source_spec(rows[2])[0], "generate")

    def test_export_transforms_the_mock(self):
        code, err = self.run_export()
        self.assertEqual(code, 0, err)
        screen = (self.out / "screens" / "DemoList.tsx").read_text(encoding="utf-8")
        self.assertIn('import { Button } from "@/components/ui/button";', screen)
        self.assertIn('import { StatusBadge } from "@/components/status-badge";', screen)
        self.assertNotIn("mk-badge", screen)
        self.assertEqual(screen.count("<StatusBadge>"), 2)
        self.assertIn('import { Card } from "../components/Card";', screen)
        self.assertIn('variant="default"', screen)
        self.assertIn('size="sm"', screen)
        self.assertIn('className="w-full"', screen)
        self.assertNotIn("mk-btn", screen)
        self.assertIn("htmlFor=\"q\"", screen)
        self.assertIn('style={{ marginTop: "4px" }}', screen)
        self.assertIn("<img", screen)
        self.assertIn("/>", screen)
        self.assertNotIn("<script", screen)
        self.assertNotIn("onclick=", screen)
        self.assertIn("TODO(engine): onclick", screen)
        self.assertIn("const copy = {", screen)
        self.assertIn("{copy.t1}", screen)
        # A mapped element keeps its children and text.
        self.assertRegex(screen, re.compile(r"<Button[^>]*>.*\{copy\.t1\}", re.S))
        self.assertRegex(screen, r'<img src="x.png" alt=\{copy\.t\d+\} />')
        self.assertIn("data-state={state}", screen)
        self.assertIn("// states: empty", screen)
        self.assertNotIn("className=\"anno\"", screen)
        self.assertIn('state = "default"', screen)
        self.assertNotIn("class=", screen)

        component = (self.out / "components" / "Card.tsx").read_text(encoding="utf-8")
        self.assertIn("mk-card", component)
        self.assertIn("TODO: restyle", component)
        # The generated component must not point back at itself, and any copy
        # reference needs its declaration.
        self.assertNotIn("<Card", component)
        if "copy." in component:
            self.assertIn("const copy = {", component)

        manifest = json.loads((self.out / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["screens"][0]["file"], "screens/DemoList.tsx")
        self.assertEqual(manifest["screens"][0]["generated"], ["Card"])
        mapped = {m["component"] for m in manifest["screens"][0]["mapped"]}
        self.assertEqual(mapped, {"Button", "StatusBadge"})
        self.assertTrue((self.out / "tokens" / "tokens.css").exists())
        self.assertTrue((self.out / "README.md").exists())

    def test_structural_check_accepts_the_output(self):
        code, _ = self.run_export()
        self.assertEqual(code, 0)
        files = sorted((self.out / "screens").glob("*.tsx")) + sorted((self.out / "components").glob("*.tsx"))
        self.assertEqual(export.structural_errors(files), [])
        self.assertEqual(export.imports_resolve(files, "@/"), [])

    def test_structural_check_reports_bad_markup(self):
        bad = self.out / "screens" / "Bad.tsx"
        bad.parent.mkdir(parents=True)
        bad.write_text('export function Bad() { return (<div class="x"><span></div>); }', encoding="utf-8")
        errors = export.structural_errors([bad])
        self.assertTrue(any("class=" in e for e in errors))
        self.assertTrue(any("unbalanced" in e or "unclosed" in e for e in errors))

    def test_missing_mapping_warns_but_finishes(self):
        (self.root / "design.md").write_text("# Demo\n\n## 5. Components\n\nNo table yet.\n", encoding="utf-8")
        code, err = self.run_export()
        self.assertEqual(code, 0, err)
        self.assertIn("no component mapping", err)
        screen = (self.out / "screens" / "DemoList.tsx").read_text(encoding="utf-8")
        self.assertIn("mk-btn", screen)
        self.assertNotIn('import { Button }', screen)

    def test_wildcard_row_matches_base_and_variant_classes(self):
        rows, _ = export.parse_mapping(DESIGN)
        badge = next(row for row in rows if "mk-badge-*" in row["classes"])
        node = export.Node("span", {"class": "mk-badge"})
        self.assertEqual(export.match_row(node, [badge])["component"], "StatusBadge")
        node = export.Node("span", {"class": "mk-badge mk-badge-danger"})
        self.assertEqual(export.match_row(node, [badge])["component"], "StatusBadge")

    def test_screen_names_do_not_collide(self):
        (self.root / "mock.html").write_text(
            """<!doctype html><body>
            <section class="screen" id="a-b:mock"><div class="mk-card">One</div></section>
            <section class="screen" id="a_b:mock"><div class="mk-card">Two</div></section>
            </body></html>""",
            encoding="utf-8",
        )
        code, err = self.run_export()
        self.assertEqual(code, 0, err)
        self.assertTrue((self.out / "screens" / "AB.tsx").exists())
        self.assertTrue((self.out / "screens" / "AB2.tsx").exists())
        first = (self.out / "screens" / "AB.tsx").read_text(encoding="utf-8")
        second = (self.out / "screens" / "AB2.tsx").read_text(encoding="utf-8")
        self.assertIn("export function AB(", first)
        self.assertIn("export function AB2(", second)
        self.assertNotIn("export function AB(", second)

    def test_reserved_screen_names_get_a_suffix(self):
        (self.root / "mock.html").write_text(
            '<!doctype html><body><section class="screen" id="app"><div class="mk-card">App</div></section></body></html>',
            encoding="utf-8",
        )
        code, err = self.run_export()
        self.assertEqual(code, 0, err)
        self.assertTrue((self.out / "screens" / "AppScreen.tsx").exists())
        self.assertIn("export function AppScreen(", (self.out / "screens" / "AppScreen.tsx").read_text(encoding="utf-8"))

    def test_data_screen_names_the_screen(self):
        (self.root / "mock.html").write_text(
            '<!doctype html><body><section class="screen" id="x:mock" data-screen="po-list"><div class="mk-card">One</div></section></body></html>',
            encoding="utf-8",
        )
        code, err = self.run_export()
        self.assertEqual(code, 0, err)
        self.assertTrue((self.out / "screens" / "PoList.tsx").exists())

    def test_scoped_package_sources_are_packages(self):
        row = {"classes": ["mk-btn"], "component": "Button", "props": {}, "source": "@radix-ui/react-dialog", "props_column": "", "notes": ""}
        self.assertEqual(export.source_spec(row), ("package", "@radix-ui/react-dialog"))

    def test_real_example_exports(self):
        self.out = Path(self.tmp.name) / "example-out"
        stderr = StringIO()
        with redirect_stderr(stderr):
            code = export.run(EXAMPLE, self.out, "@/")
        self.assertEqual(code, 0, stderr.getvalue())
        screens = sorted((self.out / "screens").glob("*.tsx"))
        self.assertEqual([p.stem for p in screens],
                         ["DesignSystem", "Login", "NotFound", "PoDetail", "PoForm", "PoList"])
        manifest = json.loads((self.out / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["screens"]), len(screens))
        text = "\n".join(p.read_text(encoding="utf-8") for p in screens)
        self.assertNotIn("class=", text)
        self.assertNotIn("onclick=", text)
        self.assertNotIn("<script", text)
        self.assertIn('variant="default"', text)
        self.assertIn("StatusBadge", text)
        self.assertNotIn("mk-badge", text)
        # router links use `to`; mapped package components are imported
        self.assertIn('import { NavLink } from "react-router";', text)
        self.assertNotRegex(text, r"<NavLink\b[^>]*\shref=")
        # sample values are uncontrolled starting values (React warns on value without onChange)
        self.assertIn("defaultValue=", text)
        self.assertNotRegex(text, r"<(input|textarea|select)\b[^>]*\svalue=")
        files = screens + sorted((self.out / "components").glob("*.tsx"))
        self.assertEqual(export.structural_errors(files), [])


if __name__ == "__main__":
    unittest.main()
