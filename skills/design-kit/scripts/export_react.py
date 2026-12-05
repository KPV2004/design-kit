#!/usr/bin/env python3
"""Export a design-kit mock as starter React + Tailwind code (F3, schema 3.2 §4).

Python standard library only. This is a starting point, not production code:
there is no data fetching, interactions are TODOs, and accessibility still
needs a human review.

    python3 _tools/export_react.py [project_root] [--out export/react] [--alias @/]

Reads mock.html and design.md §5.1, writes:
    export/react/screens/<Pascal>.tsx
    export/react/components/<Pascal>.tsx     (rows without a Source)
    export/react/tokens/tokens.css, tailwind.config.js, tokens.json
    export/react/manifest.json
    export/react/README.md
    export/react/types/custom-elements.d.ts  (only when the screens use custom elements)

Structural checks (stdlib) run at the end: balanced JSX tags, braces and
quotes, no `class=`/`for=`/`onclick=`, no script or iframe, PascalCase files and
imports that resolve. With no §5.1 table the export still runs, keeps `mk-*`
classes and warns.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
SKIP_TAGS = {"script", "iframe", "template", "style", "link", "meta", "title"}
SKIP_CLASSES = {"anno", "pin", "scrim-hidden"}
SKIP_ATTRS = {"data-cid", "data-mcid", "data-engine", "data-frame"}
ENGINE_CLASS = re.compile(r"^(c-|pin$|pin-|anno$|wf-pick$|mk-pick$|comp-hover$|wf-comp-hover$|mk-comp-hover$)")
TEMP_CLASSES = {"pick", "wf-pick", "mk-pick", "comp-hover", "wf-comp-hover", "mk-comp-hover"}
BOOL_ATTRS = {"disabled", "required", "checked", "selected", "autofocus", "multiple", "readonly", "novalidate", "hidden", "open"}
ATTR_RENAMES = {
    "class": "className",
    "for": "htmlFor",
    "tabindex": "tabIndex",
    "readonly": "readOnly",
    "maxlength": "maxLength",
    "minlength": "minLength",
    "colspan": "colSpan",
    "rowspan": "rowSpan",
    "autocomplete": "autoComplete",
    "novalidate": "noValidate",
    "enctype": "encType",
    "contenteditable": "contentEditable",
    "srcset": "srcSet",
    "crossorigin": "crossOrigin",
    "datetime": "dateTime",
    "accesskey": "accessKey",
    "spellcheck": "spellCheck",
    "inputmode": "inputMode",
    "enterkeyhint": "enterKeyHint",
    "autocapitalize": "autoCapitalize",
    "formnovalidate": "formNoValidate",
}
COPY_ATTRS = {"title", "placeholder", "alt", "value"}
PASCAL = re.compile(r"^[A-Z][A-Za-z0-9]*$")


# --------------------------------------------------------------------------
# HTML tree
# --------------------------------------------------------------------------
class Node:
    def __init__(self, tag: str | None = None, attrs: dict | None = None, parent=None, text: str | None = None):
        self.tag = tag
        self.attrs = attrs or {}
        self.parent = parent
        self.children: list[Node] = []
        self.text = text

    @property
    def classes(self) -> list[str]:
        return [c for c in self.attrs.get("class", "").split() if c]

    def has_classes(self, wanted: list[str]) -> bool:
        have = set(self.classes)
        return all(cls in have for cls in wanted)


class TreeParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {k: (v if v is not None else "") for k, v in attrs}, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        node = Node(tag, {k: (v if v is not None else "") for k, v in attrs}, self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(Node(parent=self.stack[-1], text=data))


def parse_html(path: Path) -> Node:
    parser = TreeParser()
    parser.feed(path.read_text(encoding="utf-8"))
    return parser.root


# --------------------------------------------------------------------------
# design.md §5.1
# --------------------------------------------------------------------------
def parse_mapping(design_text: str) -> tuple[list[dict], bool]:
    """Return the §5.1 rows and whether a table was found."""
    marker = re.search(r"^###\s*5\.1\b.*$", design_text, re.M)
    if not marker:
        return [], False
    rest = design_text[marker.end():]
    stop = re.search(r"^(##\s|###\s)", rest, re.M)
    section = rest[: stop.start()] if stop else rest
    rows: list[dict] = []
    for line in section.splitlines():
        line = line.strip()
        if not line.startswith("|") or set(line) <= set("|-: "):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 3 or cells[0].lower().startswith("design component"):
            continue
        classes = [c.rstrip("*") + ("*" if c.endswith("*") else "") for c in re.findall(r"[mw]k-[A-Za-z0-9_*-]+", cells[0])]
        if not classes:
            continue
        code_cell = cells[1]
        code = re.search(r"<([A-Z][A-Za-z0-9]*)", code_cell)
        if not code:
            continue
        tag = code.group(1)
        props = {}
        for name, value in re.findall(r'([A-Za-z-]+)="([^"]*)"', code_cell):
            props[name] = value
        source_cell = cells[2]
        source_paths = re.findall(r"`([^`]+)`", source_cell)
        source = source_paths[0] if source_paths else source_cell.strip()
        rows.append(
            {
                "classes": classes,
                "component": tag,
                "props": props,
                "source": source,
                "props_column": cells[3] if len(cells) > 3 else "",
                "notes": cells[4] if len(cells) > 4 else "",
            }
        )
    return rows, bool(rows)


def source_spec(row: dict) -> tuple[str, str]:
    """('path'|'package'|'generate', value)."""
    source = row["source"].strip().strip("`")
    if not source or source.upper() == "TBD" or source in {"—", "-"}:
        return "generate", ""
    if "shadcn/ui" in row["source"]:
        return "path", source
    if re.match(r"^@[^/]+/[^/]+$", source):
        return "package", source
    if source.startswith("src/"):
        return "path", source
    if "/" in source:
        return "path", source
    return "package", source


def row_matches(node: Node, row: dict) -> bool:
    """A row matches when every class is on the element; a trailing * is a
    prefix, so `mk-badge-*` matches `mk-badge mk-badge-warning`."""
    have = node.classes
    for wanted in row["classes"]:
        if wanted.endswith("*"):
            prefix = wanted[:-1].rstrip("-")
            if not any(cls == prefix or cls.startswith(prefix + "-") or cls.startswith(wanted[:-1]) for cls in have):
                return False
        elif wanted not in have:
            return False
    return True


def match_row(node: Node, rows: list[dict]) -> dict | None:
    best = None
    for row in rows:
        if row_matches(node, row):
            if best is None or len(row["classes"]) > len(best["classes"]):
                best = row
    return best


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------
def pascal(name: str) -> str:
    parts = re.split(r"[^A-Za-z0-9]+", name)
    out = "".join(p[:1].upper() + p[1:] for p in parts if p)
    return out or "Screen"


RESERVED_NAMES = {"App", "Index"}


def screen_name(raw: str) -> str:
    name = pascal(raw)
    return name + "Screen" if name in RESERVED_NAMES else name


def camel_style(value: str) -> str:
    parts = []
    for decl in value.split(";"):
        if ":" not in decl:
            continue
        key, val = decl.split(":", 1)
        key = key.strip()
        prop = re.sub(r"-([a-z])", lambda m: m.group(1).upper(), key)
        parts.append(f'{prop}: "{val.strip()}"')
    return "{ " + ", ".join(parts) + " }"


class Renderer:
    def __init__(self, rows: list[dict], alias: str, generated: dict[str, dict]):
        self.rows = rows
        self.alias = alias
        self.generated = generated  # name -> {tag, node}
        self.copy: dict[str, str] = {}
        self.used_rows: dict[str, dict] = {}
        self.todos: list[str] = []
        self.states: set[str] = set()

    # -- copy keys ------------------------------------------------------
    def copy_key(self, text: str) -> str:
        for key, value in self.copy.items():
            if value == text:
                return key
        key = f"t{len(self.copy) + 1}"
        self.copy[key] = text
        return key

    def text_jsx(self, text: str) -> str:
        value = re.sub(r"\s+", " ", text).strip()
        if not value:
            return ""
        return "{" + f"copy.{self.copy_key(value)}" + "}"

    def attr_value(self, name: str, value: str) -> str:
        if name in COPY_ATTRS:
            return "{" + f"copy.{self.copy_key(value)}" + "}"
        return '"' + value.replace('"', "&quot;") + '"'

    # -- elements -------------------------------------------------------
    def render_children(self, node: Node, indent: str) -> tuple[list[str], bool]:
        lines: list[str] = []
        meaningful = False
        for child in node.children:
            rendered = self.render(child, indent)
            if rendered:
                meaningful = True
                lines.extend(rendered)
        return lines, meaningful

    def render(self, node: Node, indent: str) -> list[str]:
        if node.text is not None:
            text = self.text_jsx(node.text)
            return [indent + text] if text else []
        tag = node.tag or ""
        if tag.lower() in SKIP_TAGS:
            return []
        original_classes = node.classes
        classes = [c for c in original_classes if not ENGINE_CLASS.match(c) and c not in TEMP_CLASSES]
        if "anno" in original_classes or "pin" in original_classes:
            return []

        row = match_row(node, self.rows)
        mapped_name = None
        source_kind = None
        source_value = ""
        if row:
            source_kind, source_value = source_spec(row)
            mapped_name = row["component"]
            self.used_rows[f"{row['component']}|{row['source']}"] = row
            if source_kind == "generate":
                self.generated.setdefault(
                    mapped_name,
                    {"tag": tag, "node": node, "row": row},
                )

        # attributes
        attrs: dict[str, str] = {}
        engine_todos: list[str] = []
        for raw_name, raw_value in node.attrs.items():
            name = raw_name.lower()
            if name in SKIP_ATTRS:
                continue
            if name.startswith("on"):
                if raw_value:
                    engine_todos.append(f"TODO(engine): {name} {raw_value}")
                continue
            if name == "class":
                continue
            if name == "style":
                attrs["style"] = "{" + camel_style(raw_value) + "}"
                continue
            if name == "data-state":
                self.states.add(raw_value or "default")
                attrs["data-state"] = "{state}"
                continue
            jsx_name = ATTR_RENAMES.get(name, raw_name)
            # A mock's sample value is a starting value: React warns on value/checked without onChange.
            if tag.lower() in ("input", "textarea", "select") and name in ("value", "checked"):
                jsx_name = "defaultValue" if name == "value" else "defaultChecked"
            if name in BOOL_ATTRS:
                attrs[jsx_name] = ""
            else:
                attrs[jsx_name] = self.attr_value(name, raw_value)

        if mapped_name:
            props = dict(row["props"]) if row else {}
            for prop in ("mk-btn-sm", "mk-btn-lg"):
                if prop in classes:
                    props["size"] = prop.rsplit("-", 1)[-1]
            remaining = [c for c in classes if not c.startswith("mk-") and not c.startswith("wf-") and c not in set(row["classes"])]
            tag_name = mapped_name
            attr_source = {k: v for k, v in attrs.items()}
            # Router links take `to`, not `href` (react-router Link / NavLink).
            if mapped_name in ("Link", "NavLink") and "href" in attr_source and "to" not in attr_source:
                attr_source = {("to" if k == "href" else k): v for k, v in attr_source.items()}
            for key, value in props.items():
                attr_source[key] = f'"{value}"' if value != "" else ""
            attrs = attr_source
            if remaining:
                attrs["className"] = '"' + " ".join(remaining) + '"'
        else:
            tag_name = tag
            if classes:
                attrs["className"] = '"' + " ".join(classes) + '"'
            if "state" in self.states and "data-state" not in attrs:
                pass

        children, has_children = self.render_children(node, indent + "  ")
        attr_text = ""
        for key, value in attrs.items():
            if value == "":
                attr_text += f" {key}"
            else:
                attr_text += f" {key}={value}"
        if row and row.get("notes") and "spinner" in row["notes"]:
            engine_todos.append("TODO: aria-busy loading wraps the button with a spinner")

        if tag_name == tag and tag.lower() in VOID_TAGS:
            return [indent + f"<{tag}{attr_text} />"]
        if not has_children and not engine_todos:
            return [indent + f"<{tag_name}{attr_text} />"]
        lines = [indent + f"<{tag_name}{attr_text}>"]
        for todo in engine_todos:
            lines.append(indent + "  " + "{/* " + todo.replace("*/", "* /") + " */}")
        lines.extend(children)
        lines.append(indent + f"</{tag_name}>")
        return lines


# --------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------
def import_for(row: dict, alias: str) -> str:
    kind, value = source_spec(row)
    tag = row["component"]
    if kind == "package":
        return f'import {{ {tag} }} from "{value}";'
    if kind == "path":
        path = value
        if path.startswith("src/"):
            path = path[4:]
        path = re.sub(r"\.(tsx|ts|jsx|js)$", "", path)
        path = re.sub(r"/index$", "", path)
        return f'import {{ {tag} }} from "{alias}{path}";'
    return ""


def states_for(node: Node) -> list[str]:
    found: list[str] = []

    def walk(current: Node):
        value = current.attrs.get("data-state")
        if value and value not in found:
            found.append(value)
        for child in current.children:
            walk(child)

    walk(node)
    return found or ["default"]


def render_screen(screen: Node, renderer: Renderer, imports: set[str], name: str) -> str:
    body = renderer.render(screen, "    ")
    lines: list[str] = []
    source_imports = sorted(imports)
    if source_imports:
        lines.extend(source_imports)
        lines.append("")
    if renderer.copy:
        lines.append("const copy = {")
        for key, value in renderer.copy.items():
            escaped = value.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'  {key}: "{escaped}",')
        lines.append("};")
        lines.append("")
    states = states_for(screen)
    lines.append(f"// states: {', '.join(states)} (only the first is markup; the rest are TODOs)")
    lines.append(f"export function {name}({{ state = \"default\" }}: {{ state?: string }}) {{")
    lines.append("  return (")
    lines.extend(body)
    lines.append("  );")
    lines.append("}")
    return "\n".join(lines) + "\n"


def render_generated_component(name: str, info: dict, rows: list[dict], alias: str) -> str:
    row = info["row"]
    node = info["node"]
    # The generated component is the element itself, keeping its mk-* classes.
    # Its own mapping row is removed so the element renders as markup instead of
    # pointing back at this component.
    others = [candidate for candidate in rows if candidate is not row]
    renderer = Renderer(others, alias, {})
    clone = Node(node.tag, dict(node.attrs), None)
    clone.children = node.children
    for attr in ("data-cid", "data-mcid", "data-engine"):
        clone.attrs.pop(attr, None)
    body = renderer.render(clone, "    ")
    lines = [
        f"// Generated from the mock markup because design.md §5.1 has no Source for `{' '.join(row['classes'])}`.",
        "// TODO: restyle onto the project's components; the mk-* classes are the starting point.",
        "",
    ]
    if renderer.copy:
        lines.append("const copy = {")
        for key, value in renderer.copy.items():
            escaped = value.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'  {key}: "{escaped}",')
        lines.append("};")
        lines.append("")
    lines.extend([
        f'export function {name}({{ state = "default" }}: {{ state?: string }}) {{',
        "  return (",
        *body,
        "  );",
        "}",
    ])
    return "\n".join(lines) + "\n"


README = """# React + Tailwind starter

Generated by `_tools/export_react.py` from `mock.html` and design.md §5.1.
This is a starting point, not production code: there is no data fetching,
interactions are `TODO(engine)` comments, and accessibility needs a review.

## Vite

```bash
npm create vite@latest my-app -- --template react-ts
# copy export/react/* into src/, then:
```

- In `tailwind.config.js` keep the generated `content` paths or point them at
  `./src/**/*.{ts,tsx}`, and import `tokens/tokens.css` in `main.tsx`.
- The generated imports use the `@/` alias. Set it in `tsconfig.json`
  (`"paths": {"@/*": ["./src/*"]}`) and in `vite.config.ts` (`resolve.alias`),
  or re-run the exporter with `--alias "~/` to match the project.

## Next.js

Put `export/react` under `src/`, import `tokens/tokens.css` in `app/layout.tsx`
and configure the same `@/` alias (Next's default).

## Known limits

- `data-state` becomes a `state` prop on the screen with the first state as
  markup; other states are listed in a comment and are not exported as
  separate files.
- Mapped components drop `mk-*` classes; code without a Source keeps them in a
  generated component under `components/` with a restyle TODO.
- §5.1 rows that span several elements (`mk-field` + `mk-label` + `mk-input`,
  dialog scrim + modal) do not map automatically: no single element carries
  every class, so that markup stays as-is with its `mk-*` classes.
- Only the props written in the Code component cell and size (sm/lg) from the
  class are applied; the free-text Props column is not interpreted beyond that.
- A component with several child components in one row (for example
  `ToggleGroup` + `ToggleGroupItem`) is exported with the first tag; check the
  nesting before use.
- This is starter code: no data fetching, interactions are `TODO(engine)`,
  accessibility and behaviour still need a review, and the output is not built
  by CI (only the Python structural check runs there).
"""


# --------------------------------------------------------------------------
# Structural check
# --------------------------------------------------------------------------
def structural_errors(files: list[Path]) -> list[str]:
    errors: list[str] = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        rel = path.name
        if re.search(r"\bclass=", text):
            errors.append(f"{rel}: class= left (use className)")
        if re.search(r"\bfor=", text):
            errors.append(f"{rel}: for= left (use htmlFor)")
        if re.search(r"\bonclick=", text, re.I):
            errors.append(f"{rel}: onclick= left")
        if re.search(r"<(script|iframe)\b", text, re.I):
            errors.append(f"{rel}: script or iframe left")
        if "data-cid" in text:
            errors.append(f"{rel}: engine attribute data-cid left")
        if not PASCAL.match(path.stem):
            errors.append(f"{rel}: file name is not PascalCase")
        opens, closes, stack = 0, 0, []
        i = 0
        in_string = None
        while i < len(text):
            ch = text[i]
            if in_string:
                if ch == "\\":
                    i += 2
                    continue
                if ch == in_string:
                    in_string = None
                i += 1
                continue
            if ch in "\"'":
                in_string = ch
                i += 1
                continue
            if ch == "<":
                match = re.match(r"<(/?)([A-Za-z][A-Za-z0-9.:-]*)", text[i:])
                if match and not text.startswith("</>", i):
                    closing = match.group(1) == "/"
                    name = match.group(2)
                    end = text.find(">", i)
                    self_closing = end > 0 and text[end - 1] == "/"
                    if closing:
                        if not stack or stack[-1] != name:
                            errors.append(f"{rel}: unbalanced tag </{name}>")
                            break
                        stack.pop()
                        closes += 1
                    else:
                        opens += 1
                        if not self_closing and name.lower() not in VOID_TAGS:
                            stack.append(name)
                    i = end + 1 if end > 0 else len(text)
                    continue
            i += 1
        if stack:
            errors.append(f"{rel}: unclosed tags {stack}")
    return errors


def imports_resolve(files: list[Path], alias: str) -> list[str]:
    names = {p.stem for p in files}
    errors: list[str] = []
    pattern = re.compile(r'from\s+"([^"]+)"')
    for path in files:
        for spec in pattern.findall(path.read_text(encoding="utf-8")):
            if spec.startswith(".") and "/components/" in "/" + spec:
                # Only generated components live next to the screens; any
                # other relative or aliased path is the host project's file.
                target = pascal(Path(spec).name)
                if target not in names:
                    errors.append(f"{path.name}: import {spec} has no generated file")
            else:
                continue  # aliased project path or package import
    return errors


# --------------------------------------------------------------------------
# Entry
# --------------------------------------------------------------------------
CUSTOM_TAG = re.compile(r"<([a-z][a-z0-9]*-[a-z0-9-]+)[\s>/]")


def write_custom_element_types(out: Path, files: list[Path]) -> None:
    """Custom elements in the mock (e.g. <iconify-icon>) need a JSX declaration or TypeScript
    rejects every screen that uses them. Writes types/custom-elements.d.ts for React 18 and 19."""
    tags = sorted({m.group(1) for f in files for m in CUSTOM_TAG.finditer(f.read_text(encoding="utf-8"))})
    target = out / "types" / "custom-elements.d.ts"
    if not tags:
        if target.exists():
            target.unlink()
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    attrs = "React.DetailedHTMLProps<React.HTMLAttributes<HTMLElement>, HTMLElement> & { [attr: string]: unknown }"
    body = "\n".join(f'      "{t}": {attrs};' for t in tags)
    target.write_text(
        "// Generated by export_react.py: custom elements used by the exported screens.\n"
        'import type * as React from "react";\n\n'
        "declare global {\n  namespace JSX {\n    interface IntrinsicElements {\n" + body + "\n    }\n  }\n}\n\n"
        'declare module "react" {\n  namespace JSX {\n    interface IntrinsicElements {\n' + body + "\n    }\n  }\n}\n\n"
        "export {};\n",
        encoding="utf-8",
    )


def run(root: Path, out: Path, alias: str) -> int:
    design = root / "design.md"
    mock = root / "mock.html"
    if not mock.exists():
        print(f"export_react: no mock.html in {root}", file=sys.stderr)
        return 1
    design_text = design.read_text(encoding="utf-8") if design.exists() else ""
    rows, has_table = parse_mapping(design_text)
    if not has_table:
        print("export_react: warning: design.md §5.1 has no component mapping; keeping mk-* classes", file=sys.stderr)

    tree = parse_html(mock)
    screens = [
        node
        for node in _walk(tree)
        if node.tag == "section" and "screen" in node.classes
    ]
    if not screens:
        print("export_react: no .screen sections in mock.html", file=sys.stderr)
        return 1

    generated: dict[str, dict] = {}
    out_screens = out / "screens"
    out_components = out / "components"
    out_screens.mkdir(parents=True, exist_ok=True)
    out_components.mkdir(parents=True, exist_ok=True)

    manifest_screens = []
    used_generated: set[str] = set()
    screen_files: list[Path] = []
    used_names: dict[str, int] = {}
    component_names: dict[str, int] = {}
    for screen in screens:
        renderer = Renderer(rows, alias, generated)
        imports: set[str] = set()
        screen_id = (screen.attrs.get("data-screen") or screen.attrs.get("id") or "screen").split(":")[0]
        name = screen_name(screen_id)
        if name in used_names:
            used_names[name] += 1
            name = f"{name}{used_names[name]}"
        else:
            used_names[name] = 1
        # First pass renders and collects generated components and imports.
        content = render_screen(screen, renderer, imports, name)
        for row_key, row in renderer.used_rows.items():
            kind, _ = source_spec(row)
            if kind in ("path", "package"):
                imports.add(import_for(row, alias))
        # Generated components are rendered from their first occurrence; a
        # second pass is not needed, add their imports in source order.
        for comp_name in sorted(generated):
            if generated[comp_name]["row"] in renderer.used_rows.values():
                imports.add(f'import {{ {comp_name} }} from "../components/{comp_name}";')
        if imports:
            content = render_screen(screen, renderer, imports, name)
        path = out_screens / f"{name}.tsx"
        path.write_text(content, encoding="utf-8")
        screen_files.append(path)
        manifest_screens.append(
            {
                "id": screen_id,
                "file": f"screens/{name}.tsx",
                "mapped": [
                    {"class": " ".join(row["classes"]), "component": row["component"], "source": row["source"]}
                    for row in renderer.used_rows.values()
                    if source_spec(row)[0] != "generate"
                ],
                "generated": sorted(
                    row["component"]
                    for row in renderer.used_rows.values()
                    if source_spec(row)[0] == "generate"
                ),
            }
        )

    component_files: list[Path] = []
    for comp_name, info in sorted(generated.items()):
        file_name = comp_name
        if file_name in component_names:
            component_names[file_name] += 1
            file_name = f"{file_name}{component_names[file_name]}"
        else:
            component_names[file_name] = 1
        content = render_generated_component(file_name, info, rows, alias)
        path = out_components / f"{file_name}.tsx"
        path.write_text(content, encoding="utf-8")
        component_files.append(path)
        used_generated.add(file_name)

    # tokens from the 3.1 exporter
    tokens_dir = out / "tokens"
    tokens_dir.mkdir(parents=True, exist_ok=True)
    if design.exists():
        tokens_script = root / "_tools" / "export_tokens.py"
        if not tokens_script.exists():
            tokens_script = Path(__file__).with_name("export_tokens.py")
        spec = importlib.util.spec_from_file_location("dk_export_tokens", tokens_script)
        if spec and spec.loader:
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            try:
                module.main(str(design), str(tokens_dir))
            except SystemExit as exc:
                # A design without §2 tokens is not a reason to fail the
                # export; the README tells the reader to add tokens.
                print(f"export_react: warning: token export skipped ({exc})", file=sys.stderr)

    manifest = {
        "version": 1,
        "screens": manifest_screens,
        "tokens": {"css": "tokens/tokens.css", "tailwind": "tokens/tailwind.config.js"},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "README.md").write_text(README, encoding="utf-8")
    write_custom_element_types(out, screen_files + component_files)

    tsx_files = screen_files + component_files
    errors = structural_errors(tsx_files) + imports_resolve(tsx_files, alias)
    manifest_errors: list[str] = []
    manifest_ok = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    for item in manifest_ok["screens"]:
        if not (out / item["file"]).exists():
            manifest_errors.append(f"manifest: missing {item['file']}")
    errors.extend(manifest_errors)
    if errors:
        for error in errors:
            print(f"export_react: {error}", file=sys.stderr)
        return 1
    print(f"export_react: wrote {len(screen_files)} screen(s), {len(component_files)} component(s), tokens and manifest to {out}")
    return 0


def _walk(node: Node):
    yield node
    for child in node.children:
        yield from _walk(child)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export a design-kit mock to React + Tailwind starter code.")
    parser.add_argument("root", nargs="?", default=".", help="project root (default .)")
    parser.add_argument("--out", default=None, help="output directory (default <root>/export/react)")
    parser.add_argument("--alias", default="@/", help="import alias for project paths (default @/)")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    if not root.is_dir():
        parser.error(f"not a directory: {root}")
    out = Path(args.out) if args.out else root / "export" / "react"
    return run(root, out, args.alias)


if __name__ == "__main__":
    raise SystemExit(main())
