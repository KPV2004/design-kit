#!/usr/bin/env python3
"""Snapshot every wireframe and mock screen to versions/<ver>/ for the version compare (F2-1, 3.2).

Python standard library plus Playwright (optional). Without Playwright the script explains how to
install it and exits 0: a missing browser is not a project error.

    python3 _tools/snapshot.py [--root .] [--version 1.2] [--page both|wireframes|mock]
                               [--screen id[,id]] [--timeout 30]

Output (docs/3.2-schema.md §3):
    versions/index.js                     (array of versions + pages, for file:// compare)
    versions/<ver>/boxes.json
    versions/<ver>/boxes.js               (window.DESIGN_KIT_BOXES[<ver>])
    versions/<ver>/wireframes/<screen>-<device>.png
    versions/<ver>/mock/<screen>-<device>.png

desktop = 1440x900 viewport, mobile = 375x812; rects are CSS px inside the captured frame at zoom 1.
The file is deterministic for a given project and Playwright version: no timestamps, keys sorted.
"""

from __future__ import annotations

import argparse
import functools
import json
import re
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VERSION_RE = re.compile(r'Version:\s*([0-9][0-9A-Za-z._-]*)')
SAFE_VERSION = re.compile(r'^[0-9][0-9A-Za-z._-]*$')
VIEWPORTS = {'desktop': (1440, 900), 'mobile': (375, 812)}
PAGES = ('wireframes', 'mock')
INSTALL = """Playwright is not installed (or its Chromium is missing), so no screenshots were taken.
Install it with:
  python3 -m pip install playwright
  python3 -m playwright install chromium
Then run this command again."""

IDENTITY_JS = r'''
const STABLE = /^(wf-|mk-)/;
const RUNTIME = /^(pick|wf-pick|mk-pick|comp-hover|wf-comp-hover|mk-comp-hover)$/;
const RUNTIME_DATA = ['data-wf-tab', 'data-mk-tab'];
const CHROME = '.anno,.pin,.pin-tag,.c-outline,.c-dot,.mk-pin,.mk-pin-layer,[data-engine],[aria-hidden="true"],script,style,template,iframe';
function clean(t) { return String(t || '').replace(/\s+/g, ' ').trim(); }
function stableClass(c) { return STABLE.test(c) && !RUNTIME.test(c); }
function fieldLabel(el) {
  const aria = clean(el.getAttribute('aria-label'));
  if (aria) return aria;
  const refs = (el.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean);
  if (refs.length) {
    const t = clean(refs.map((id) => el.ownerDocument.getElementById(id)?.textContent || '').join(' '));
    if (t) return t;
  }
  if (el.id) {
    const lab = el.ownerDocument.querySelector('label[for="' + CSS.escape(el.id) + '"]');
    if (lab) { const t = clean(lab.textContent); if (t) return t; }
  }
  const wrap = el.closest('label');
  if (wrap) { const t = clean(wrap.textContent); if (t) return t; }
  const ph = clean(el.getAttribute('placeholder'));
  if (ph) return ph;
  let scope = el;
  for (let i = 0; scope && i < 4; i++, scope = scope.parentElement) {
    const lab = scope.parentElement?.querySelector(':scope > .wf-label, :scope > .mk-label');
    if (lab) { const t = clean(lab.textContent); if (t) return t; }
  }
  return '';
}
// Same rule as the engine (3.1): buttons, links and headings are named by the text the user sees.
const VISIBLE_TEXT_SEL = 'button, a, [role="button"], [role="link"], h1, h2, h3, h4, h5, h6, [role="heading"], .wf-h1, .wf-h2, .wf-h3';
function visibleText(el) {
  const copy = el.cloneNode(true);
  copy.querySelectorAll(CHROME).forEach((n) => n.remove());
  return clean(copy.textContent).slice(0, 60);
}
function componentLabel(el) {
  if (el.matches(VISIBLE_TEXT_SEL)) return visibleText(el) || clean(el.getAttribute('aria-label'));
  return fieldLabel(el);
}
function selectorFor(el, frame) {
  const parts = [];
  let node = el;
  while (node && node !== frame && node.nodeType === 1 && parts.length < 6) {
    let part = node.tagName.toLowerCase();
    const cls = [...node.classList].filter(stableClass);
    if (cls.length) part += '.' + cls.map((c) => CSS.escape(c)).join('.');
    else if (node.id) part = '#' + CSS.escape(node.id);
    else {
      const same = [...(node.parentElement?.children || [])].filter((x) => x.tagName === node.tagName);
      if (same.length > 1) part += ':nth-of-type(' + (same.indexOf(node) + 1) + ')';
    }
    parts.unshift(part);
    node = node.parentElement;
  }
  return parts.join(' > ');
}
function componentOf(el, frame) {
  const data = {};
  for (const a of el.attributes) {
    if (a.name.startsWith('data-') && !a.name.startsWith('data-c') && a.name !== 'data-frame' && !RUNTIME_DATA.includes(a.name)) data[a.name] = a.value;
  }
  const classes = [...el.classList].filter(stableClass).sort();
  if (!el.id && !classes.length && !Object.keys(data).length) return null;
  return { tag: el.tagName.toLowerCase(), id: el.id || null, classes, data, label: componentLabel(el),
           selector: selectorFor(el, frame) };
}
function usable(el, frame) {
  if (el === frame || el.closest(CHROME)) return false;
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0;
}
function boxesIn(root, frame, scale, originX, originY) {
  const out = [];
  root.querySelectorAll('*').forEach((el) => {
    if (!usable(el, frame)) return;
    const comp = componentOf(el, frame);
    if (!comp) return;
    const r = el.getBoundingClientRect();
    const round = (v) => Math.round(v * 100) / 100;
    out.push({ component: comp, rect: {
      x: round((r.left - originX) / scale), y: round((r.top - originY) / scale),
      w: round(r.width / scale), h: round(r.height / scale) } });
  });
  return out;
}
'''

SCREENS_WF_JS = "[...document.querySelectorAll('template[id]')].filter((t) => t.dataset.title).map((t) => t.id)"
SCREENS_MOCK_JS = "[...document.querySelectorAll('.screen[id]')].map((s) => [s.id, s.dataset.device || 'responsive'])"

# After a screen is shown, wait two frames so the new text is laid out, then let the webfonts finish
# (IBM Plex Sans Thai / Inter are loaded from a CDN). Without this a badge can be measured in the
# fallback font on one run and in the webfont on the next (5 px difference).
FONTS_JS = """() => new Promise((resolve) => {
  requestAnimationFrame(() => requestAnimationFrame(async () => {
    if (!document.fonts) return resolve({ status: 'loaded', unloaded: 0 });
    try {
      const pending = [...document.fonts].filter((f) => f.status !== 'loaded');
      await Promise.all(pending.map((f) => f.load().catch(() => {})));
      await document.fonts.ready;
    } catch (e) {}
    resolve({ status: document.fonts.status,
              unloaded: [...document.fonts].filter((f) => f.status !== 'loaded').length });
  }));
})"""

WIREFRAME_PROBE = '(sel) => {' + IDENTITY_JS + r'''
  const frame = document.querySelector(sel);
  if (!frame) return null;
  const fr = frame.getBoundingClientRect();
  const scale = frame.offsetWidth ? fr.width / frame.offsetWidth : 1;
  return { frame: { w: frame.offsetWidth, h: frame.offsetHeight },
           boxes: boxesIn(frame, frame, scale, fr.left, fr.top) };
}'''

VIEWPORT_PROBE = '(rootSel) => {' + IDENTITY_JS + r'''
  const root = document.querySelector(rootSel);
  if (!root) return null;
  const doc = document.scrollingElement || document.documentElement;
  doc.scrollTop = 0;
  return { frame: { w: window.innerWidth, h: window.innerHeight },
           boxes: boxesIn(root, root, 1, 0, 0) };
}'''


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):  # the snapshot is not a request log
        pass


def version_from_design(text):
    """The design version from design.md, or None."""
    match = VERSION_RE.search(text or '')
    return match.group(1) if match else None


def safe_version(value):
    """A version usable as a folder name, or raise ValueError."""
    value = (value or '').strip()
    if not SAFE_VERSION.match(value) or '..' in value:
        raise ValueError(f'version {value!r} must match [0-9][0-9A-Za-z._-]*')
    return value


def find_page(root, name):
    for candidate in (f'{name}.html', f'*-{name}.html', 'mockup.html' if name == 'mock' else ''):
        if not candidate:
            continue
        hits = sorted(root.glob(candidate))
        if hits:
            return hits[0]
    return None


def serve(root):
    handler = functools.partial(QuietHandler, directory=str(root))
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def load_playwright():
    """Return sync_playwright, or None when Playwright is not installed."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    return sync_playwright


def wait_ready(page, timeout):
    page.wait_for_function("document.readyState !== 'loading'", timeout=timeout * 1000)
    page.evaluate("document.fonts && document.fonts.ready ? document.fonts.ready.then(() => true) : true")
    page.evaluate("""() => Promise.all([...document.images].map((i) =>
        i.complete ? 0 : new Promise((r) => { i.onload = i.onerror = r; })))""")
    page.wait_for_timeout(150)


def hide_chrome(target):
    """Hide review chrome (annotations, outlines, pins) in a page or frame document."""
    target.evaluate("""() => {
        if (document.getElementById('dk-snapshot-style')) return;
        const s = document.createElement('style');
        s.id = 'dk-snapshot-style';
        s.textContent = '.anno,.pin,.pin-tag,.c-outline,.c-dot,.mk-pin,.mk-pin-layer{display:none!important}' +
            '*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}';
        document.head.appendChild(s);
    }""")


def load_fonts(target, timeout):
    """Force every declared font face to load, so a run never measures the fallback by accident."""
    deadline = time.monotonic() + min(timeout, 15)
    unloaded = 0
    while True:
        result = target.evaluate(FONTS_JS)
        unloaded = result.get('unloaded', 0) if isinstance(result, dict) else 0
        if not unloaded:
            return 0
        if time.monotonic() >= deadline:
            break
        target.wait_for_timeout(300)
    raise MissingAsset(f'{unloaded} webfont face(s) did not load')


class MissingAsset(RuntimeError):
    """A CDN asset (Tailwind, Mermaid, webfont) did not load; capturing would be non-deterministic."""


def require_dependencies(target, label):
    """Fail instead of capturing a fallback layout when a CDN asset the page uses is missing."""
    problems = target.evaluate("""() => {
        const out = [];
        const has = (part) => [...document.scripts].some((s) => s.src.includes(part));
        if (has('cdn.tailwindcss.com')) {
            const css = [...document.querySelectorAll('style')].map((s) => s.textContent || '').join('');
            if (typeof window.tailwind !== 'object' || !css.includes('--tw-')) out.push('Tailwind CDN');
        }
        if (has('mermaid') && !window.mermaid) out.push('Mermaid CDN');
        return out;
    }""")
    if problems:
        raise MissingAsset(f'{label}: {", ".join(problems)} did not load')


def wait_tailwind(target, timeout):
    """Wait until the Tailwind CDN stops regenerating CSS for this screen.

    The CDN re-scans the DOM after showScreen() clones a template. Sampling the rects too early
    captures the unstyled layout (only ``--tw-`` base rules) and the badge/table sizes differ from
    the next run. Returning only when the generated stylesheet is unchanged covers that window.
    """
    if not target.evaluate("() => [...document.scripts].some((s) => s.src.includes('cdn.tailwindcss.com'))"):
        return
    last = None
    stable = 0
    deadline = time.monotonic() + min(timeout, 10)
    while time.monotonic() < deadline:
        shape = target.evaluate("""() => {
            const css = [...document.querySelectorAll('style')].map((s) => s.textContent || '').join('');
            return [css.length, css.slice(-400)];
        }""")
        if shape == last:
            stable += 1
            if stable >= 3:
                return
        else:
            stable, last = 0, shape
        target.wait_for_timeout(100)


def wait_stable(target, probe_js, timeout, arg=None, samples=3):
    """Wait until the measured rects (not just the frame size) repeat.

    Each sample is taken after two animation frames, so a font swap or a Tailwind CDN style
    injection that changes a badge width resets the count instead of being captured mid-change.
    """
    last = object()
    stable = 0
    deadline = time.monotonic() + min(timeout, 15)
    while time.monotonic() < deadline:
        target.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
        value = target.evaluate(probe_js, arg) if arg is not None else target.evaluate(probe_js)
        if value == last:
            stable += 1
            if stable >= samples:
                return value
        else:
            stable, last = 0, value
        target.wait_for_timeout(150)
    return None


def capture_wireframes(page, root, out, screen_filter, timeout):
    captured = {}
    page.evaluate("typeof window.showScreen === 'function' ? true : false") or page.wait_for_function(
        "typeof window.showScreen === 'function'", timeout=timeout * 1000)
    hide_chrome(page)
    ids = page.evaluate(SCREENS_WF_JS)
    for sid in ids:
        if screen_filter and sid not in screen_filter:
            continue
        page.evaluate("(id) => showScreen(id)", sid)
        page.wait_for_timeout(200)
        for device in ('desktop', 'mobile'):
            page.evaluate("""(d) => { const b = document.querySelector('[data-dev="' + d + '"]'); if (b) b.click(); }""", device)
            page.wait_for_timeout(200)
            page.evaluate("""() => { const b = document.querySelector('[data-act="zoom-100"]'); if (b) b.click(); }""")
            page.wait_for_timeout(200)
            selector = f'#sg-inner .frame-{device}'
            if not page.evaluate("""(sel) => { const e = document.querySelector(sel);
                return !!(e && e.offsetParent && e.offsetWidth && e.offsetHeight); }""", selector):
                continue
            page.evaluate("""() => Promise.all([...document.querySelectorAll('#sg-inner img')].map((i) =>
                i.complete ? 0 : new Promise((r) => { i.onload = i.onerror = r; })))""")
            wait_tailwind(page, timeout)
            load_fonts(page, timeout)
            data = wait_stable(page, WIREFRAME_PROBE, timeout, selector)
            if not data:
                continue
            png = out / 'wireframes' / f'{sid}-{device}.png'
            page.locator(selector).screenshot(path=str(png), animations='disabled', caret='hide')
            captured.setdefault(sid, {})[device] = {'frame': data['frame'], 'boxes': data['boxes']}
    return captured


def capture_mock(page, root, out, screen_filter, timeout):
    captured = {}
    frame = None
    for _ in range(60):
        frames = [f for f in page.frames if f != page.main_frame]
        if frames:
            frame = frames[0]
            break
        page.wait_for_timeout(100)
    if frame is None:
        return captured
    frame.wait_for_function("typeof window.showScreen === 'function'", timeout=timeout * 1000)
    require_dependencies(frame, 'mock frame')
    hide_chrome(page)
    hide_chrome(frame)
    screens = frame.evaluate(SCREENS_MOCK_JS)
    for full_id, device_attr in screens:
        base = full_id[:-5] if full_id.endswith(':mock') else full_id
        if screen_filter and base not in screen_filter and full_id not in screen_filter:
            continue
        frame.evaluate("(id) => showScreen(id)", full_id)
        page.wait_for_timeout(150)
        devices = ('mobile',) if device_attr == 'mobile' else ('desktop', 'mobile')
        for device in devices:
            page.evaluate("""(d) => { const b = document.querySelector('[data-vp="' + d + '"]'); if (b && !b.disabled) b.click(); }""", device)
            page.wait_for_timeout(250)
            hide_chrome(frame)
            frame.evaluate("""() => Promise.all([...document.querySelectorAll('.screen.active img')].map((i) =>
                i.complete ? 0 : new Promise((r) => { i.onload = i.onerror = r; })))""")
            wait_tailwind(frame, timeout)
            load_fonts(frame, timeout)
            data = wait_stable(frame, VIEWPORT_PROBE, timeout, '.screen.active')
            if not data:
                continue
            png = out / 'mock' / f'{base}-{device}.png'
            page.locator('#frame').screenshot(path=str(png), animations='disabled', caret='hide')
            captured.setdefault(base, {})[device] = {'frame': data['frame'], 'boxes': data['boxes']}
    return captured


def write_boxes(out, version, pages):
    """versions/<ver>/boxes.json — sorted, no timestamp: a rerun produces the same file."""
    for screens in pages.values():
        for devices in screens.values():
            for data in devices.values():
                data['boxes'].sort(key=lambda b: (b['component'].get('selector') or '', b['component'].get('tag') or '',
                                                  b['component'].get('label') or ''))
    doc = {'version': 1, 'designVersion': version, 'capture': {'zoom': 1, 'deviceScaleFactor': 1},
           'pages': pages}
    out.mkdir(parents=True, exist_ok=True)
    (out / 'boxes.json').write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def _version_key(value):
    """1.2 before 1.10: compare.html lists versions oldest first."""
    return [(0, int(part)) if part.isdigit() else (1, part) for part in re.split(r'(\d+)', value)]


def write_version_scripts(root, version):
    """versions/<ver>/boxes.js for every version and versions/index.js (loadable from file://).

    compare.html cannot fetch() JSON on file://; it includes these scripts with <script> tags and
    reads window.DESIGN_KIT_* instead (docs/3.2-schema.md §3.1). index.js is a bare array because
    compare.html checks Array.isArray(window.DESIGN_KIT_VERSIONS), and pages[<page>] is an array of
    screen ids (the compare select options).
    """
    versions_dir = root / 'versions'
    if not versions_dir.is_dir():
        return
    entries = []
    for boxes_path in sorted(versions_dir.glob('*/boxes.json')):
        ver = boxes_path.parent.name
        try:
            doc = json.loads(boxes_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            print(f'warning: skipping {boxes_path}: not valid JSON', file=sys.stderr)
            continue
        payload = json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=2)
        (boxes_path.parent / 'boxes.js').write_text(
            'window.DESIGN_KIT_BOXES = window.DESIGN_KIT_BOXES || {};\n'
            f'window.DESIGN_KIT_BOXES[{json.dumps(ver)}] = {payload};\n', encoding='utf-8')
        pages = {}
        for page, screens in (doc.get('pages') or {}).items():
            if isinstance(screens, dict):
                pages[page] = sorted(screens)
        entries.append({'version': ver, 'pages': pages})
    entries.sort(key=lambda entry: _version_key(entry['version']))
    (versions_dir / 'index.js').write_text(
        'window.DESIGN_KIT_VERSIONS = ' + json.dumps(entries, ensure_ascii=False, sort_keys=True, indent=2) + ';\n',
        encoding='utf-8')


def run(args):
    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f'error: --root is not a directory: {root}', file=sys.stderr)
        return 2
    try:
        version = safe_version(args.version) if args.version else None
    except ValueError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    design_md = root / 'design.md'
    if version is None:
        version = version_from_design(design_md.read_text(encoding='utf-8')) if design_md.exists() else None
    if not version:
        print('error: no --version and no "Version: x.y" in design.md', file=sys.stderr)
        return 2
    pages = PAGES if args.page == 'both' else (args.page,)
    files = {page: find_page(root, page) for page in pages}
    missing = [page for page, file in files.items() if file is None]
    if missing:
        print(f'error: missing page(s) {missing} in {root}', file=sys.stderr)
        return 2
    screens = {s.strip() for s in (args.screen or '').split(',') if s.strip()} or None
    sync_playwright = load_playwright()
    if sync_playwright is None:
        print(INSTALL)
        return 0
    out = root / 'versions' / version
    server, _thread = serve(root)
    base = f'http://127.0.0.1:{server.server_address[1]}'
    collected = {}
    try:
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch()
            except Exception as exc:  # browser binary missing, sandbox, ...
                print(INSTALL)
                print(f'({exc})', file=sys.stderr)
                return 0
            try:
                for page_name in pages:
                    context = browser.new_context(viewport={'width': 1600, 'height': 1000},
                                                  device_scale_factor=1, reduced_motion='reduce')
                    page = context.new_page()
                    for attempt in (1, 2):
                        page.goto(f'{base}/{files[page_name].name}', wait_until='load', timeout=args.timeout * 1000)
                        wait_ready(page, args.timeout)
                        try:
                            require_dependencies(page, files[page_name].name)
                            break
                        except MissingAsset:
                            if attempt == 2:
                                raise
                            page.wait_for_timeout(1000)
                    if page_name == 'wireframes':
                        captured = capture_wireframes(page, root, out, screens, args.timeout)
                    else:
                        captured = capture_mock(page, root, out, screens, args.timeout)
                    if captured:
                        collected[page_name] = captured
                    context.close()
            finally:
                browser.close()
    except MissingAsset as exc:
        print(f'error: {exc} — check the network and run again', file=sys.stderr)
        return 2
    finally:
        server.shutdown()
        server.server_close()
    if not collected:
        print('error: no screens were captured (check the page names, --screen and the engine)', file=sys.stderr)
        return 1
    write_boxes(out, version, collected)
    write_version_scripts(root, version)
    count = sum(len(devices) for page in collected.values() for devices in page.values())
    print(f'Snapshotted {count} screen(s) to {out}')
    print(f'  boxes: {out / "boxes.json"}')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='Snapshot wireframe and mock screens for the version compare.')
    parser.add_argument('--root', default='.', help='project folder (default .)')
    parser.add_argument('--version', help='folder name under versions/ (default: design.md Version)')
    parser.add_argument('--page', choices=('both',) + PAGES, default='both')
    parser.add_argument('--screen', help='comma-separated screen ids (default: every screen)')
    parser.add_argument('--timeout', type=int, default=30, help='seconds per page load (default 30)')
    args = parser.parse_args(argv)
    try:
        return run(args)
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    raise SystemExit(main())
