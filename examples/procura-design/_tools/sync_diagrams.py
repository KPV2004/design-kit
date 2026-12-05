#!/usr/bin/env python3
"""Copy every ```mermaid block from the UX spec into the wireframe's Diagrams page.

Usage: python sync_diagrams.py ux-spec.md wireframes.html

The spec is the single source of truth. Each block's title is the nearest heading above it
(screen-ID brackets removed). The wireframe section between <!-- DIAGRAMS:START --> and
<!-- DIAGRAMS:END --> is replaced entirely.
"""
import html
import re
import sys
from pathlib import Path

START, END = '<!-- DIAGRAMS:START -->', '<!-- DIAGRAMS:END -->'
FLOW_START, FLOW_END = '<!-- FLOW:START -->', '<!-- FLOW:END -->'


def extract(spec_text):
    out, heading, block, seen = [], 'Diagram', None, {}
    for line in spec_text.splitlines():
        if block is None:
            m = re.match(r'^#{2,4}\s+(.*)', line)
            if m:
                heading = re.sub(r'\[[a-z][a-z0-9-]*\]\s*', '', m.group(1)).strip(' ·/') or 'Diagram'
            elif line.strip().startswith('```mermaid'):
                block = []
        elif line.strip().startswith('```'):
            title = heading
            seen[title] = seen.get(title, 0) + 1
            if seen[title] > 1:
                title = f'{title} ({seen[title]})'
            out.append((title, '\n'.join(block).strip()))
            block = None
        else:
            block.append(line)
    return out


def main(spec_path, wf_path):
    spec = Path(spec_path).read_text(encoding='utf-8')
    wf_file = Path(wf_path)
    wf = wf_file.read_text(encoding='utf-8')
    if START not in wf or END not in wf:
        sys.exit(f'{wf_path}: markers {START} / {END} not found')
    diagrams = extract(spec)
    if not diagrams:
        print('WARN: no ```mermaid blocks found in spec')
    parts = []
    for t, d in diagrams:
        safe = d.replace('</script', '<\\/script')  # keep the block from closing the script tag
        parts.append(f'<script type="text/plain" class="diagram" data-title="{html.escape(t, quote=True)}">\n{safe}\n</script>')
    body = '\n'.join(parts)
    new = wf.split(START)[0] + START + '\n' + body + '\n' + END + wf.split(END, 1)[1]
    wf_file.write_text(new, encoding='utf-8')
    print(f'Synced {len(diagrams)} diagram(s): ' + ', '.join(t for t, _ in diagrams))


def screen_graph(mock_text):
    """Screens and valid data-goto/showScreen edges of a mock (3.3 §4.1/§4.3)."""
    text = re.sub(r'<!--.*?-->', '', mock_text, flags=re.S)
    screens = []
    for match in re.finditer(r'<section\b[^>]*>', text):
        tag = match.group(0)
        if not re.search(r'class="[^"]*\bscreen\b', tag):
            continue
        sid = re.search(r'\bid="([^"]+)"', tag)
        if not sid:
            continue
        base = sid.group(1).split(':', 1)[0]
        if base not in screens:
            screens.append(base)
    edges = set()
    current = None
    for match in re.finditer(r'<section\b[^>]*>|data-goto="([^"]+)"|showScreen\(\s*[\'\"]([^\'\"]+)', text):
        if match.group(0).startswith('<section'):
            sid = re.search(r'\bid="([^"]+)"', match.group(0))
            current = sid.group(1).split(':', 1)[0] if sid else None
            continue
        target = (match.group(1) or match.group(2) or '').strip().lstrip('#').split(':', 1)[0]
        if current and target and target != 'none' and target in screens:
            edges.add((current, target))
    return screens, edges


def flow_mermaid(mock_text):
    """The same chart verify.py computes: every screen, then every edge."""
    screens, edges = screen_graph(mock_text)

    def node(screen):
        return 'n_' + re.sub(r'[^A-Za-z0-9_]', '_', screen)

    lines = ['flowchart LR']
    for screen in sorted(screens):
        lines.append(f'  {node(screen)}["{screen}"]')
    for source, target in sorted(edges):
        if source in screens and target in screens:
            lines.append(f'  {node(source)} --> {node(target)}')
    return '\n'.join(lines)


def sync_flow(design_path, mock_path):
    design_file, mock_file = Path(design_path), Path(mock_path)
    design = design_file.read_text(encoding='utf-8')
    if FLOW_START not in design or FLOW_END not in design:
        print('WARN: design.md has no <!-- FLOW:START --> ... <!-- FLOW:END --> markers; nothing written', file=sys.stderr)
        return 0
    body = FLOW_START + '\n```mermaid\n' + flow_mermaid(mock_file.read_text(encoding='utf-8')) + '\n```\n' + FLOW_END
    after = design.split(FLOW_START, 1)[1].split(FLOW_END, 1)[1]
    design_file.write_text(design.split(FLOW_START, 1)[0] + body + after, encoding='utf-8')
    print('Synced the flow chart into ' + str(design_file))
    return 0


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--flow':
        sys.exit(sync_flow(sys.argv[2], sys.argv[3]))
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
