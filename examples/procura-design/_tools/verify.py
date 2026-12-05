#!/usr/bin/env python3
"""Check that design.md, wireframes, mockup and UX spec agree with each other.

Usage: python verify.py <folder>   (folder holds design.md, ux-spec.md, wireframes.html, mockup.html, _engine/)

Exit code 1 if any ERROR. WARN lines are worth fixing but don't block delivery.
Browser checks (JS errors, annotation visibility) run only if playwright is installed.
"""
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from sync_diagrams import extract as extract_diagrams  # noqa: E402

# design-kit version these tools ship with — tools/release.sh keeps it equal to plugin.json and _engine/VERSION
KIT_VERSION = '3.3.0'

errors, warns = [], []
err = errors.append
warn = warns.append

ID = r'[a-z][a-z0-9-]*'


EMOJI = re.compile('[\U0001F000-\U0001FAFF\u2600-\u26FF\u2705\u274C\u2728\u2B50]')


def vtuple(v):
    return tuple(int(x) for x in re.findall(r'\d+', v)[:3])


def engine_version_check(folder):
    """Each project holds its own _engine/ copy, which never updates itself — flag stale ones."""
    if not (folder / '_engine').is_dir():
        return
    vf = folder / '_engine' / 'VERSION'
    fix = 'run `python _tools/update_engine.py <path-to-skills/design-kit>`'
    if not vf.exists():
        warn(f'_engine/ has no VERSION stamp (made before design-kit 1.2.1) — it misses later engine fixes; {fix}')
        return
    ev = vf.read_text(encoding='utf-8').strip()
    if vtuple(ev) < vtuple(KIT_VERSION):
        warn(f'_engine/ is {ev} but these tools are {KIT_VERSION} — {fix}')
    elif vtuple(ev) > vtuple(KIT_VERSION):
        warn(f'_tools/ ({KIT_VERSION}) are older than _engine/ ({ev}) — {fix}')


def structure_checks(folder, raw):
    """AI-readability structure: engine files present, SCREENS line, per-screen markers."""
    for name, engine in (('wf', 'wireframe'), ('mk', 'mockup')):
        html = raw[name]
        for ext in ('js', 'css'):
            ref = f'_engine/{engine}.{ext}'
            if ref in html and not (folder / ref).exists():
                err(f'{ref} is referenced but missing — copy _engine/ from the skill')
        if '_engine/' not in html:
            warn(f'{name}: engine is inline (old format) — migrate to content + _engine/ structure')
            continue
        tag = 'template' if name == 'wf' else 'section class="screen"'
        order = re.findall(r'<' + tag + r' id="([^"]+)"', re.sub(r'<!--.*?-->', '', html, flags=re.S))
        toc = re.search(r'SCREENS \(in order\):\s*(.+)', html)
        if not toc:
            err(f'{name}: missing "SCREENS (in order): …" line in the header comment')
        else:
            listed = [x.strip() for x in toc.group(1).split('·') if x.strip()]
            if listed != order:
                err(f'{name}: SCREENS line {listed} ≠ actual screen order {order}')
        if name == 'wf':
            for sid, attrs, body in re.findall(r'<template id="([^"]+)"([^>]*)>(.*?)</template>', html, re.S):
                dev = (re.search(r'data-device="([^"]+)"', attrs) or [None, 'desktop'])[1]
                frames = set(re.findall(r'\bframe-(desktop|tablet|mobile)\b', body))
                if not frames:
                    err(f'wireframe "{sid}": no .frame-desktop / .frame-tablet / .frame-mobile')
                elif dev == 'responsive' and not {'desktop', 'mobile'} <= frames:
                    err(f'wireframe "{sid}" is responsive but lacks a {"desktop" if "desktop" not in frames else "mobile"} frame')
                elif dev in ('desktop', 'mobile') and frames != {dev}:
                    warn(f'wireframe "{sid}": data-device="{dev}" but has frames {sorted(frames)}')
        for sid in order:
            if f'SCREEN: {sid} ' not in html or f'/SCREEN: {sid} ' not in html:
                err(f'{name}: screen "{sid}" is not wrapped in SCREEN / /SCREEN markers')


def icon_map_from_design(design):
    sec = design.split('## 6.', 1)
    if len(sec) < 2:
        return {}
    block = sec[1].split('\n## ', 1)[0]
    return dict(re.findall(r'^\|\s*([a-z][a-z0-9-]*)\s*\|\s*([a-z][a-z0-9-]*:[a-z0-9-]+)\s*\|', block, re.M))


def mockup_icons(html):
    m = re.search(r'const icons\s*=\s*\{(.*?)\};', html, re.S)
    if not m:
        return None
    return {k.strip("'"): v for k, v in re.findall(r"([a-z][\w-]*|'[^']+')\s*:\s*'([a-z][a-z0-9-]*:[a-z0-9-]+)'", m.group(1))}


def html_unescape(t):
    import html
    return html.unescape(t)


def find(folder, *patterns):
    for pattern in patterns:
        hits = sorted(folder.glob(pattern))
        if hits:
            return hits[0]
    return None


def split_cells(line):
    return [c.strip().replace('`', '').strip() for c in line.strip().strip('|').split('|')]


def is_separator(cells):
    return all(c and set(c) <= set('-: ') for c in cells)


def section(text, heading, level='## '):
    """Body under an exact heading line, up to the next heading of the same or higher level."""
    m = re.search(r'^' + re.escape(heading) + r'[ \t]*$', text, re.M)
    if not m:
        return None
    body = text[m.end():]
    stops = ['\n## '] if level == '## ' else ['\n## ', '\n### ']
    for s in stops:
        body = body.split(s, 1)[0]
    return body


def tables(block):
    """Markdown pipe tables in a block → list of (header, rows); header names lower-case, rows as dicts."""
    out, cur = [], []
    for line in block.splitlines() + ['']:
        if line.strip().startswith('|'):
            cur.append(split_cells(line))
            continue
        if cur:
            header = [h.lower() for h in cur[0]]
            body = [c for c in cur[1:] if not is_separator(c)]
            out.append((header, [dict(zip(header, c + [''] * (len(header) - len(c)))) for c in body]))
            cur = []
    return out


def parse_inventory(design):
    if '## 7. Screen inventory' not in design:
        err('design.md: missing "## 7. Screen inventory" section')
        return {}
    sec = design.split('## 7. Screen inventory', 1)[1].split('\n## ', 1)[0]
    rows = {}
    for header, body in tables(sec):
        named = {'id', 'wireframe', 'mockup'} <= set(header)
        for r in body:
            cells = list(r.values())
            sid = r.get('id', '') if named else (cells[0] if cells else '')
            if len(cells) < 5 or not re.fullmatch(ID, sid):
                continue
            if named:
                rows[sid] = {'title': r.get('screen', ''), 'module': r.get('module', ''),
                             'wireframe': '✅' in r['wireframe'], 'mockup': '✅' in r['mockup'],
                             'req': r.get('req id'), 'priority': r.get('priority'), 'status': r.get('status')}
            else:  # header-less / renamed columns: old positional layout
                rows[sid] = {'title': cells[1], 'module': cells[2], 'wireframe': '✅' in cells[3],
                             'mockup': '✅' in cells[4], 'req': None, 'priority': None, 'status': None}
    return rows


# --- Phase 1 UX-gap checks (docs/p1-schema.md): R1 roles, R2 traceability + AC, R3 priority/status, R6 a11y
# All ERROR, including projects made with v2.0.0 that lack the new sections/columns (breaking change, target 3.0.0).
REQ_ID = re.compile(r'[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*')
PRIORITIES = ('MVP', 'P2', 'P3', 'Later')
STATUSES = ('draft', 'review', 'approved', 'changed')
NONE = ('—', 'n/a')
PERM = re.compile(r'✅(?: \(.+\))?|—')
ACTIONS = ('view', 'create', 'edit', 'approve', 'delete')


def multi(value):
    return [v for v in re.split(r'\s*,\s*', value.strip()) if v]


def inventory_checks(inv):
    """R2 Req ID + R3 Priority/Status columns of design.md §7."""
    if not inv:
        return
    sample = next(iter(inv.values()))
    for key, col in (('req', 'Req ID'), ('priority', 'Priority'), ('status', 'Status')):
        if sample[key] is None:
            err(f'design.md §7 inventory has no "{col}" column — add Req ID | Priority | Status after Mockup (see CHANGELOG migration note)')
    for sid, row in sorted(inv.items()):
        req = row['req']
        if req is not None:
            if not req:
                err(f'inventory "{sid}": Req ID is empty — list requirement IDs or write —')
            elif req in NONE:
                if row['module'].lower() != 'system':
                    warn(f'inventory "{sid}": Req ID is — but Module is "{row["module"]}" — only System screens may skip traceability')
            else:
                for r in multi(req):
                    if not REQ_ID.fullmatch(r):
                        err(f'inventory "{sid}": Req ID "{r}" is not a requirement ID like R3 or FR-01')
        if row['priority'] is not None and row['priority'] not in PRIORITIES:
            err(f'inventory "{sid}": Priority "{row["priority"]}" not in {" / ".join(PRIORITIES)}')
        if row['status'] is not None and row['status'] not in STATUSES:
            err(f'inventory "{sid}": Status "{row["status"]}" not in {" / ".join(STATUSES)}')


def need_columns(name, header, cols):
    missing = [c for c in cols if c not in header]
    if missing:
        err(f'spec "{name}" table lacks column(s) {", ".join(missing)}')
    return not missing


def roles_checks(spec, ids_inv):
    """R1: ## Roles & permissions → ### Roles + ### Permission matrix."""
    sec = section(spec, '## Roles & permissions')
    if sec is None:
        err('spec has no "## Roles & permissions" section — add ### Roles and ### Permission matrix (role × screen × action)')
        return
    roles_t = tables(section(sec, '### Roles', '### ') or '')
    matrix_t = tables(section(sec, '### Permission matrix', '### ') or '')
    roles = []
    if not roles_t or not roles_t[0][1]:
        err('spec "Roles & permissions": "### Roles" table is missing or empty')
    elif need_columns('Roles', roles_t[0][0], ('role',)):
        for r in roles_t[0][1]:
            role = r['role']
            if not re.fullmatch(ID, role):
                err(f'spec Roles: role "{role}" must be kebab-case (e.g. buyer, approver)')
            elif role in roles:
                err(f'spec Roles: role "{role}" is declared twice')
            else:
                roles.append(role)
    if not matrix_t or not matrix_t[0][1]:
        err('spec "Roles & permissions": "### Permission matrix" table is missing or empty')
        return
    header, rows = matrix_t[0]
    if not need_columns('Permission matrix', header, ('role', 'screen') + ACTIONS):
        return
    used_roles, used_screens, pairs = set(), set(), set()
    for r in rows:
        rs = multi(r['role'])
        ss = multi(r['screen'])
        for role in rs:
            if role != '*' and role not in roles:
                err(f'spec Permission matrix: role "{role}" is not declared in ### Roles')
        for s in ss:
            if s != '*' and s not in ids_inv:
                err(f'spec Permission matrix: screen "{s}" is not in the design.md inventory')
        if not rs:
            err(f'spec Permission matrix: row for screen "{r["screen"]}" has no Role — use a declared role or *')
        if not ss:
            err(f'spec Permission matrix: row for role "{r["role"]}" has no Screen')
        for a in ACTIONS:
            if not PERM.fullmatch(r[a]):
                err(f'spec Permission matrix [{r["role"]} / {r["screen"]}] {a.title()}: "{r[a]}" — use ✅, ✅ (condition) or —')
        exp_r = set(roles) if '*' in rs else set(rs)
        exp_s = set(ids_inv) if '*' in ss else set(ss)
        used_roles |= exp_r
        used_screens |= exp_s
        if '*' not in rs and '*' not in ss:  # wildcard rows are defaults; explicit rows may refine them
            for p in {(x, y) for x in exp_r for y in exp_s}:
                if p in pairs:
                    warn(f'spec Permission matrix: role "{p[0]}" × screen "{p[1]}" has more than one row — the last one wins')
                pairs.add(p)
    for role in roles:
        if role not in used_roles:
            warn(f'spec Roles: role "{role}" has no row in the Permission matrix')
    for s in sorted(ids_inv - used_screens):
        warn(f'spec Permission matrix: screen "{s}" is not covered by any role')


def ac_checks(spec, inv):
    """R2: ## Acceptance criteria table, every inventory screen covered."""
    sec = section(spec, '## Acceptance criteria')
    if sec is None:
        err('spec has no "## Acceptance criteria" section — add a Given/When/Then table covering every screen')
        return
    t = tables(sec)
    if not t or not t[0][1]:
        err('spec "Acceptance criteria" table has no rows')
        return
    header, rows = t[0]
    if not need_columns('Acceptance criteria', header, ('id', 'screen', 'req id', 'given', 'when', 'then')):
        return
    seen, covered = set(), set()
    for r in rows:
        aid = r['id']
        if not re.fullmatch(r'AC-\d{2,}', aid):
            err(f'spec AC "{aid}": ID must look like AC-01')
        elif aid in seen:
            err(f'spec AC "{aid}" is used twice')
        seen.add(aid)
        screens = multi(r['screen'])
        if not screens:
            err(f'spec AC "{aid}" has no Screen')
        for s in screens:
            if s not in inv:
                err(f'spec AC "{aid}": screen "{s}" is not in the design.md inventory')
            covered.add(s)
        for k in ('given', 'when', 'then'):
            if not r[k]:
                err(f'spec AC "{aid}": {k.title()} is empty')
        req = r['req id']
        if not req:
            err(f'spec AC "{aid}": Req ID is empty — list requirement IDs or write —')
        elif req not in NONE:
            allowed = set()
            known = bool(screens)
            for s in screens:
                inv_req = (inv.get(s) or {}).get('req')
                if inv_req is None:
                    known = False
                elif inv_req not in NONE:
                    allowed.update(multi(inv_req))
            for q in multi(req):
                if not REQ_ID.fullmatch(q):
                    err(f'spec AC "{aid}": Req ID "{q}" is not a requirement ID like R3 or FR-01')
                elif known and q not in allowed:
                    warn(f'spec AC "{aid}": Req ID "{q}" is not listed for {", ".join(screens)} in the inventory')
    for s in sorted(set(inv) - covered):
        err(f'spec has no acceptance criterion for screen "{s}" — add at least one Given/When/Then row')


def a11y_checks(spec, ids_inv):
    """R6: ## Accessibility table, one non-empty row per inventory screen."""
    sec = section(spec, '## Accessibility')
    if sec is None:
        if section(spec, '## Accessibility notes') is not None:
            err('spec still uses "## Accessibility notes" — rename it to "## Accessibility" and add the per-screen table')
        else:
            err('spec has no "## Accessibility" section — add announce / focus / tab order per screen')
        return
    t = tables(sec.split('\n### ', 1)[0])
    if not t or not t[0][1]:
        err('spec "Accessibility" table has no rows')
        return
    header, rows = t[0]
    cols = ('screen', 'announce (aria-live)', 'focus on open', 'focus return', 'tab order')
    if not need_columns('Accessibility', header, cols):
        return
    covered = set()
    for r in rows:
        s = r['screen']
        if s not in ids_inv:
            err(f'spec Accessibility: screen "{s}" is not in the design.md inventory (one screen ID per row)')
        if s in covered:
            warn(f'spec Accessibility: screen "{s}" has more than one row — keep one row per screen')
        covered.add(s)
        for c in cols[1:]:
            if not r[c]:
                err(f'spec Accessibility "{s}": "{c}" is empty — write n/a if it does not apply')
        ann = r[cols[1]]
        if ann and ann != 'n/a':
            for part in ann.split(' · '):
                if not re.match(r'(polite|assertive):', part.strip()):
                    warn(f'spec Accessibility "{s}": announce "{part.strip()[:30]}" should start with polite: or assertive:')
    for s in sorted(ids_inv - covered):
        err(f'spec Accessibility has no row for screen "{s}"')


def p1_checks(inv, spec):
    inventory_checks(inv)
    roles_checks(spec, set(inv))
    ac_checks(spec, inv)
    a11y_checks(spec, set(inv))


# --- Phase 2 checks (docs/p2-schema.md): R8 users & jobs, R9 design-qa.md, R10 notifications, R11 assets,
# R12 analytics events, R13 charts. Every section is optional — absent = not checked (no new breaking change);
# once a section is present its tables are checked and wrong values / unknown screen IDs are ERRORs.
SNAKE = re.compile(r'[a-z][a-z0-9_]*')
EVENT = re.compile(r'[a-z][a-z0-9]*(?:_[a-z0-9]+)+')
VAR = re.compile(r'\{\{\s*([a-z][a-z0-9_]*)\s*\}\}')
CHANNELS = ('email', 'push', 'in-app', 'sms')
NOTIF_TYPES = ('string', 'number', 'money', 'date', 'datetime', 'url')
EVENT_TYPES = ('string', 'integer', 'number', 'boolean', 'datetime', 'string[]')
ENUM = re.compile(r'enum\((.*)\)')
# assumed length of a {{variable}} when checking channel limits (url: the backend adds the link outside the text)
VAR_LEN = {'string': 12, 'number': 6, 'money': 12, 'date': 11, 'datetime': 17, 'url': 0}


def declared_roles(spec):
    sec = section(spec, '## Roles & permissions')
    t = tables(section(sec, '### Roles', '### ') or '') if sec is not None else []
    return {r.get('role', '') for r in t[0][1]} if t else set()


def p2_table(where, block, sub, cols, allow_empty=False):
    """Rows of the first table under `### sub` (or in `block` itself) — None after reporting an ERROR."""
    name = f'{where} {sub[4:]}' if sub else where
    body = block if sub is None else section(block, sub, '### ')
    if body is None:
        err(f'{where}: missing "{sub}" table')
        return None
    t = tables(body)
    if not t:
        err(f'{name}: no table')
        return None
    header, rows = t[0]
    missing = [c for c in cols if c not in header]
    if missing:
        err(f'{name} table lacks column(s) {", ".join(missing)}')
        return None
    if not rows and not allow_empty:
        err(f'{name} table has no rows')
        return None
    return rows


def required(where, row, cols):
    for c in cols:
        if not row.get(c):
            err(f'{where}: "{c}" is empty')


def one_of(where, col, value, allowed):
    if value not in allowed:
        err(f'{where}: {col} "{value}" not in {" / ".join(allowed)}')


def unique_id(where, value, pattern, seen, example):
    if not re.fullmatch(pattern, value):
        err(f'{where}: ID "{value}" must look like {example}')
    elif value in seen:
        err(f'{where}: ID "{value}" is used twice')
    seen.add(value)


def screens_in(where, value, ids, star=True, none=True, single=False):
    """Screen cell → screen IDs; ERROR for unknown IDs and for `*` / `—` where the table forbids them."""
    v = value.strip()
    if not v:
        err(f'{where}: Screen is empty')
        return []
    if v in NONE:
        if not none:
            err(f'{where}: Screen cannot be {v} — name the screen ID')
        return []
    if v == '*':
        if not star:
            err(f'{where}: Screen cannot be * — name the screen ID(s)')
        return sorted(ids)
    out = multi(v)
    if single and len(out) > 1:
        err(f'{where}: one screen ID per row, got "{v}"')
    for s in out:
        if s not in ids:
            err(f'{where}: screen "{s}" is not in the design.md inventory')
    return out


def type_ok(where, typ, types, enums):
    m = ENUM.fullmatch(typ) if enums else None
    if m:
        vals = m.group(1).split('/')
        if not m.group(1) or not all(re.fullmatch(r'[a-z0-9_-]+', v) for v in vals):
            err(f'{where}: {typ} — enum values are [a-z0-9_-]+ joined by /, none empty')
        elif len(set(vals)) != len(vals):
            err(f'{where}: {typ} repeats a value')
    elif typ not in types:
        err(f'{where}: type "{typ}" — use {" / ".join(types)}' + (' / enum(a/b)' if enums else ''))


def parse_props(where, value, types, optional=False, enums=False):
    """`name: type, name2?: type` → {name: type}; `—` = none."""
    if value in NONE:
        return {}
    if not value:
        err(f'{where}: properties/variables cell is empty — write —')
        return {}
    out = {}
    for item in multi(value):
        m = re.fullmatch(r'([a-z][a-z0-9_]*)(\?)?\s*:\s*(\S.*)', item)
        if not m or (m.group(2) and not optional):
            err(f'{where}: "{item}" must be name: type' + (' (name? for optional)' if optional else ''))
            continue
        name, typ = m.group(1), m.group(3).strip()
        if name in out:
            err(f'{where}: "{name}" is listed twice')
        type_ok(f'{where}: "{name}"', typ, types, enums)
        out[name] = typ
    return out


def users_checks(spec, ids, roles):
    """R8: ## Users & jobs → Personas, Jobs to be done, Journey."""
    sec = section(spec, '## Users & jobs')
    if sec is None:
        return
    w = 'spec Users & jobs'
    personas = set()
    for r in p2_table(w, sec, '### Personas', ('persona', 'role', 'context', 'goals', 'pain points')) or []:
        p = r['persona']
        where = f'{w} persona "{p}"'
        if not re.fullmatch(ID, p):
            err(f'{where}: persona key must be kebab-case (e.g. busy-approver)')
        elif p in personas:
            err(f'{where}: declared twice')
        personas.add(p)
        required(where, r, ('role', 'context', 'goals', 'pain points'))
        for role in multi(r['role']):
            if role not in roles:
                err(f'{where}: role "{role}" is not declared in ### Roles')

    def persona_ref(where, p):
        if not p:
            err(f'{where}: Persona is empty')
        elif p not in personas:
            err(f'{where}: persona "{p}" is not in ### Personas')

    seen = set()
    for r in p2_table(w, sec, '### Jobs to be done', ('id', 'persona', 'when', 'i want to', 'so i can', 'screen')) or []:
        where = f'{w} {r["id"] or "(no ID)"}'
        unique_id(where, r['id'], r'JTBD-\d{2,}', seen, 'JTBD-01')
        persona_ref(where, r['persona'])
        required(where, r, ('when', 'i want to', 'so i can'))
        screens_in(where, r['screen'], ids, none=False)
    for i, r in enumerate(p2_table(w, sec, '### Journey', ('stage', 'persona', 'action', 'screen', 'pain point', 'opportunity')) or [], 1):
        where = f'{w} Journey row {i}'
        required(where, r, ('stage', 'action'))
        persona_ref(where, r['persona'])
        screens_in(where, r['screen'], ids)


def design_qa_checks(folder, design, ids):
    """R9: design-qa.md (optional file) → Pre-handoff checklist + Build review; Tolerances are free text."""
    f = folder / 'design-qa.md'
    if not f.exists():
        return
    text = f.read_text(encoding='utf-8')
    dv, qv = re.search(r'Version:\s*([\d.]+)', design), re.search(r'Version\s*([\d.]+)', text)
    if dv and qv and dv.group(1) != qv.group(1):
        warn(f'version mismatch: design.md {dv.group(1)} vs design-qa.md {qv.group(1)}')
    sec = section(text, '## Pre-handoff checklist')
    if sec is not None:
        seen, open_items = set(), []
        for r in p2_table('design-qa.md Pre-handoff checklist', sec, None, ('id', 'check', 'heuristic', 'result')) or []:
            where = f'design-qa.md {r["id"] or "(no ID)"}'
            unique_id(where, r['id'], r'HC-\d{2,}', seen, 'HC-01')
            required(where, r, ('check', 'heuristic'))
            one_of(where, 'Result', r['result'], ('pass', 'fail', 'n/a', 'todo'))
            if r['result'] in ('fail', 'todo'):
                open_items.append(r['id'])
        if open_items:
            warn(f'design-qa.md checklist: {", ".join(open_items)} still fail/todo — not ready for hand-off')
    sec = section(text, '## Build review')
    if sec is not None:
        cols = ('id', 'screen', 'device', 'theme', 'state', 'property', 'expected', 'actual', 'severity', 'status')
        themes = set(design_theme_names(design)) | {'Default', 'all'}
        seen, unresolved = set(), []
        for r in p2_table('design-qa.md Build review', sec, None, cols, allow_empty=True) or []:
            where = f'design-qa.md {r["id"] or "(no ID)"}'
            unique_id(where, r['id'], r'DQ-\d{2,}', seen, 'DQ-01')
            screens_in(where, r['screen'], ids, star=False, none=False, single=True)
            one_of(where, 'Device', r['device'], ('desktop', 'tablet', 'mobile'))
            one_of(where, 'State', r['state'], ('default', 'empty', 'loading', 'error', 'success', 'permission'))
            one_of(where, 'Property', r['property'], ('layout', 'spacing', 'color', 'typography', 'icon', 'copy',
                                                      'state', 'interaction', 'a11y', 'motion'))
            one_of(where, 'Severity', r['severity'], ('blocker', 'major', 'minor', 'cosmetic'))
            one_of(where, 'Status', r['status'], ('open', 'fixed', 'verified', 'wontfix'))
            required(where, r, ('theme', 'expected', 'actual'))
            if r['theme'] and r['theme'] not in themes:
                warn(f'{where}: theme "{r["theme"]}" is not in design.md §2.9 (or Default / all)')
            if r['severity'] in ('blocker', 'major') and r['status'] in ('open', 'fixed'):
                unresolved.append(r['id'])
        if unresolved:
            warn(f'design-qa.md Build review: {", ".join(unresolved)} blocker/major not verified yet — the round does not pass')


def msg_len(text, variables):
    """Characters a user sees: {{var}} replaced by an assumed length; non-spacing marks (category Mn — Thai
    upper/lower vowels and tone marks) not counted. combining() is wrong here: Thai upper vowels have class 0."""
    import unicodedata
    body = VAR.sub(lambda m: 'x' * VAR_LEN.get(variables.get(m.group(1), 'string'), 12), text)
    return sum(1 for c in body if unicodedata.category(c) != 'Mn')


def notifications_checks(spec, ids, roles, events):
    """R10: ## Notifications → Locales line, triggers, copy per channel × locale, channel limits."""
    sec = section(spec, '## Notifications')
    if sec is None:
        return
    w = 'spec Notifications'
    first = next((l.strip() for l in sec.split('\n### ', 1)[0].splitlines() if l.strip()), '')
    m = re.fullmatch(r'Locales:\s*(.*)', first)
    locales = multi(m.group(1)) if m else []
    if not locales:
        err(f'{w}: no "Locales: th, en" line under the heading')
    triggers, seen = {}, set()
    cols = ('id', 'trigger', 'recipient', 'channels', 'category', 'screen', 'variables')
    for r in p2_table(w, sec, '### Notification triggers', cols) or []:
        nid = r['id']
        where = f'{w} {nid or "(no ID)"}'
        unique_id(where, nid, r'NT-\d{2,}', seen, 'NT-01')
        t = r['trigger']
        if not t:
            err(f'{where}: Trigger is empty')
        elif not EVENT.fullmatch(t):
            warn(f'{where}: trigger "{t}" should be an event name like po_submitted (R12 naming)')
        elif events is not None and t not in events:
            warn(f'{where}: trigger "{t}" is not an event in ## Analytics events')
        if not r['recipient']:
            err(f'{where}: Recipient is empty')
        for who in multi(r['recipient']):
            if who != 'actor' and who not in roles:
                err(f'{where}: recipient "{who}" is not a declared role (or actor)')
        chans = multi(r['channels'])
        if not chans:
            err(f'{where}: Channels is empty')
        for c in chans:
            one_of(where, 'channel', c, CHANNELS)
        one_of(where, 'Category', r['category'], ('transactional', 'marketing'))
        screens_in(where, r['screen'], ids, star=False, single=True)
        triggers[nid] = (set(chans), parse_props(where, r['variables'], NOTIF_TYPES))
    limits = {}
    for r in p2_table(w, sec, '### Channel limits', ('channel', 'field', 'locale', 'max chars')) or []:
        where = f'{w} limit {r["channel"]}/{r["field"]}/{r["locale"]}'
        one_of(where, 'Channel', r['channel'], CHANNELS)
        one_of(where, 'Field', r['field'], ('Subject / Title', 'Body'))
        if r['locale'] != 'all' and r['locale'] not in locales:
            err(f'{where}: locale "{r["locale"]}" is not in Locales (or all)')
        key = (r['channel'], r['field'].lower(), r['locale'])
        if key in limits:
            err(f'{where}: more than one row for this channel × field × locale')
        if not re.fullmatch(r'[1-9]\d*', r['max chars']):
            err(f'{where}: Max chars "{r["max chars"]}" must be a whole number > 0')
            limits.setdefault(key, None)
        else:
            limits[key] = int(r['max chars'])
    have, used, seen = {}, {}, set()
    for r in p2_table(w, sec, '### Notification copy', ('id', 'channel', 'locale', 'subject / title', 'body')) or []:
        nid, ch, loc = r['id'], r['channel'], r['locale']
        where = f'{w} copy {nid}/{ch}/{loc}'
        if nid not in triggers:
            err(f'{where}: ID "{nid}" is not in ### Notification triggers')
            continue
        chans, variables = triggers[nid]
        if ch not in chans:
            err(f'{where}: channel "{ch}" is not in the Channels of {nid}')
        if loc not in locales:
            err(f'{where}: locale "{loc}" is not in Locales')
        if (nid, ch, loc) in seen:
            err(f'{where}: more than one row for this ID × channel × locale')
        seen.add((nid, ch, loc))
        have.setdefault((nid, ch), set()).add(loc)
        subj, body = r['subject / title'], r['body']
        if ch != 'sms' and (not subj or subj in NONE):
            err(f'{where}: Subject / Title is empty')
        if not body or body in NONE:
            err(f'{where}: Body is empty')
        for field, text in (('subject / title', subj), ('body', body)):
            if text in NONE:
                continue
            rest = VAR.sub('', text)
            if '{{' in rest or '{%' in rest:
                err(f'{where}: logic in template — {field} may only use plain {{{{snake_case}}}} variables')
            for v in VAR.findall(text):
                if v not in variables:
                    err(f'{where}: variable "{v}" is not declared in the Variables of {nid}')
                else:
                    used.setdefault((nid, loc), set()).add(v)
            limit = limits.get((ch, field, loc)) or limits.get((ch, field, 'all'))
            if limit and msg_len(text, variables) > limit:
                warn(f'{where}: {field} is about {msg_len(text, variables)} characters — {ch} limit is {limit}')
    for nid, (chans, variables) in sorted(triggers.items()):
        for ch in sorted(chans & set(CHANNELS)):
            missing = [l for l in locales if l not in have.get((nid, ch), set())]
            if missing:
                err(f'{w}: {nid} {ch} has no copy for locale(s) {", ".join(missing)}')
        for loc in locales:
            if any((nid, c) in have and loc in have[(nid, c)] for c in chans):
                unused = sorted(v for v, t in variables.items() if t != 'url' and v not in used.get((nid, loc), set()))
                if unused:
                    warn(f'{w}: {nid} declares {", ".join(unused)} but the {loc} copy never uses it')


def assets_checks(design, ids):
    """R11: design.md ## 9. Assets."""
    sec = section(design, '## 9. Assets')
    if sec is None:
        return
    w = 'design.md §9 Assets'
    seen = set()
    cols = ('asset', 'platform', 'size', 'format', 'screen', 'source', 'status')
    for r in p2_table(w, sec, None, cols) or []:
        a, plat = r['asset'], r['platform']
        where = f'{w} "{a}" ({plat})'
        if not re.fullmatch(ID, a):
            err(f'{where}: asset name must be kebab-case')
        elif (a, plat, r['format']) in seen:
            err(f'{where}: listed twice for the same platform and format')
        seen.add((a, plat, r['format']))
        one_of(where, 'Platform', plat, ('web', 'ios', 'android', 'email', 'all'))
        size_ok = r['size'] == 'vector' or (r['size'] in NONE and r['format'] == 'webmanifest') \
            or all(re.fullmatch(r'\d+x\d+', s) for s in multi(r['size']) or [''])
        if not size_ok:
            err(f'{where}: Size "{r["size"]}" must be vector or WxH in px (e.g. 512x512, comma-separated; — only for webmanifest)')
        one_of(where, 'Format', r['format'], ('svg', 'png', 'ico', 'webp', 'jpg', 'pdf', 'webmanifest', 'xml'))
        if plat == 'email' and r['format'] == 'svg':
            warn(f'{where}: Gmail and Outlook do not show SVG — use png for email')
        screens_in(where, r['screen'], ids, star=False)
        required(where, r, ('source',))
        one_of(where, 'Status', r['status'], ('needed', 'draft', 'review', 'approved'))


def analytics_checks(spec, inv):
    """R12: ## Analytics events → Common properties + Events. Returns the event names (None when absent)."""
    sec = section(spec, '## Analytics events')
    if sec is None:
        return None
    w, ids = 'spec Analytics events', set(inv)
    common = set()
    for r in p2_table(w, sec, '### Common properties', ('property', 'type')) or []:
        p = r['property']
        where = f'{w} common "{p}"'
        if not SNAKE.fullmatch(p) or len(p) > 40:
            err(f'{where}: property must be snake_case, ≤ 40 characters')
        elif p in common:
            err(f'{where}: listed twice')
        common.add(p)
        type_ok(where, r['type'], EVENT_TYPES, True)
    names = set()
    for r in p2_table(w, sec, '### Events', ('event', 'trigger', 'screen', 'source', 'properties', 'req id')) or []:
        e = r['event']
        where = f'{w} "{e}"'
        if not EVENT.fullmatch(e) or len(e) > 40:
            err(f'{where}: event name must be object_action snake_case (e.g. po_submitted), ≤ 40 characters')
        elif e.startswith(('ga_', 'firebase_', 'google_')):
            err(f'{where}: prefixes ga_ / firebase_ / google_ are reserved by analytics tools')
        elif e in names:
            err(f'{where}: listed twice')
        names.add(e)
        required(where, r, ('trigger',))
        star = r['screen'].strip() == '*'
        screens = screens_in(where, r['screen'], ids, none=False)
        one_of(where, 'Source', r['source'], ('client', 'server'))
        props = parse_props(where, r['properties'], EVENT_TYPES, optional=True, enums=True)
        for p in props:
            if len(p) > 40:
                err(f'{where}: property "{p}" is longer than 40 characters')
            if p in common:
                err(f'{where}: property "{p}" repeats a common property')
        if len(set(props) | common) > 25:
            err(f'{where}: {len(set(props) | common)} properties with the common ones — the limit is 25')
        req = r['req id']
        if not req:
            err(f'{where}: Req ID is empty — list requirement IDs or write —')
        elif req not in NONE:
            allowed, known = set(), bool(screens) and not star
            for s in screens:
                inv_req = (inv.get(s) or {}).get('req')
                if inv_req is None:
                    known = False
                elif inv_req not in NONE:
                    allowed.update(multi(inv_req))
            for q in multi(req):
                if not REQ_ID.fullmatch(q):
                    err(f'{where}: Req ID "{q}" is not a requirement ID like R3 or FR-01')
                elif known and q not in allowed:
                    warn(f'{where}: Req ID "{q}" is not listed for {", ".join(screens)} in the inventory')
    return names


def charts_checks(spec, design, ids):
    """R13: ## Charts (optional — apps with charts)."""
    sec = section(spec, '## Charts')
    if sec is None:
        return
    w = 'spec Charts'
    palette = {k for k in design_tokens(design) if k.startswith('chart-')}
    seen = set()
    cols = ('chart', 'screen', 'question', 'type', 'data', 'palette', 'table fallback')
    for r in p2_table(w, sec, None, cols) or []:
        c = r['chart']
        where = f'{w} "{c}"'
        if not re.fullmatch(ID, c):
            err(f'{where}: chart name must be kebab-case')
        elif c in seen:
            err(f'{where}: listed twice')
        seen.add(c)
        screens_in(where, r['screen'], ids, star=False, none=False)
        required(where, r, ('question', 'data', 'palette'))
        one_of(where, 'Type', r['type'], ('bar', 'grouped-bar', 'stacked-bar', 'line', 'area', 'combo', 'donut', 'kpi',
                                               'progress', 'sparkline', 'scatter', 'table'))
        if r['palette'] and r['palette'] not in NONE:
            for t in multi(r['palette']):
                if t not in palette:
                    warn(f'{where}: palette "{t}" is not a chart-* token in design.md §2.6')
        one_of(where, 'Table fallback', r['table fallback'], ('yes', 'no'))
        if r['table fallback'] == 'no':
            warn(f'{where}: no table fallback — screen-reader and colour-blind users cannot read the chart')


# exact Phase 2 headings, keyed by the word a near-miss heading starts with (QA Q-P2-01)
P2_HEADINGS = {
    'spec': {'users': '## Users & jobs', 'notification': '## Notifications', 'analytics': '## Analytics events',
             'chart': '## Charts'},
    'design.md': {'voice': '## 8. Voice & tone', 'asset': '## 9. Assets'},
}


def near_miss_headings(name, text):
    """WARN for a `## ` heading that looks like an optional Phase 2 section but is not spelt exactly — it would not be checked."""
    for line in re.findall(r'^## .*$', text, re.M):
        line = line.rstrip()
        words = re.sub(r'^##\s*[\d.]*\s*', '', line).lower()
        for prefix, exact in P2_HEADINGS[name].items():
            if words.startswith(prefix) and line != exact:
                warn(f'{name}: heading "{line}" is not checked — write it exactly as "{exact}"')


def p2_checks(folder, inv, design, spec):
    near_miss_headings('spec', spec)
    near_miss_headings('design.md', design)
    ids, roles = set(inv), declared_roles(spec)
    users_checks(spec, ids, roles)
    design_qa_checks(folder, design, ids)
    events = analytics_checks(spec, inv)
    notifications_checks(spec, ids, roles, events)
    assets_checks(design, ids)
    charts_checks(spec, design, ids)


def design_tokens(design):
    # §2.9 theme variants repeat token names with different hexes — parse scales only up to that section
    design = design.split('Theme variants', 1)[0]
    t = {k: v.lower() for k, v in re.findall(r'^\|\s*([a-z]+-\d+)\s*\|\s*(#[0-9a-fA-F]{6})\b', design, re.M)}
    for name, a, b, c in re.findall(r'^\|\s*([a-z]+)\s*\|\s*(#[0-9a-fA-F]{6})\s*\|\s*(#[0-9a-fA-F]{6})\s*\|\s*(#[0-9a-fA-F]{6})', design, re.M):
        t.update({f'{name}-50': a.lower(), f'{name}-600': b.lower(), f'{name}-700': c.lower()})
    return t


def mockup_tokens(html):
    m = re.search(r'const tokens\s*=\s*\{(.*?)\n\s*\};', html, re.S)
    if not m:
        return None
    out = {}
    for name, body in re.findall(r'(\w+)\s*:\s*\{([^}]*)\}', m.group(1)):
        for k, v in re.findall(r"(\d+)\s*:\s*['\"](#[0-9a-fA-F]{6})['\"]", body):
            out[f'{name}-{k}'] = v.lower()
    return out


def mockup_usage(html):
    m = re.search(r'const usageTokens\s*=\s*\{(.*?)\n\s*\};', html, re.S)
    if not m:
        return None
    return {k: v.lower() for k, v in re.findall(r"'([a-z][a-z-]+)'\s*:\s*'(#[0-9a-fA-F]{6})'", m.group(1))}


def mockup_themes(html):
    m = re.search(r'const themes\s*=\s*\{(.*?)\n\s*\};', html, re.S)
    if not m:
        return None
    out = {}
    for name, blk in re.findall(r"'([^']+)'\s*:\s*\{([^{}]*)\}", m.group(1)):
        out[name] = {k: v.lower() for k, v in re.findall(r"'([a-z][a-z0-9-]*)'\s*:\s*'(#[0-9a-fA-F]{6})'", blk)}
    if re.search(r"'Default'\s*:\s*null", m.group(1)):
        out.setdefault('Default', {})
    return out


def design_usage(design):
    """§2.4 rows → {token: value-ref-or-hex} (first value column, Light or Value)."""
    sec = design.split('Usage tokens', 1)
    if len(sec) != 2:
        return {}
    out = {}
    for line in sec[1].split('\n#', 1)[0].splitlines():
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if not cells or not cells[0] or cells[0].lower() == 'token' or set(cells[0]) <= {'-'}:
            continue
        if len(cells) >= 2:
            out[cells[0]] = cells[1]
    return out


def design_theme_names(design):
    sec = design.split('Theme variants', 1)
    if len(sec) != 2:
        return {}
    names = {}
    for line in sec[1].split('\n#', 1)[0].splitlines():
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if len(cells) >= 3 and cells[0] not in ('Theme',) and not set(cells[0]) <= {'-'} and cells[0]:
            names.setdefault(cells[0], {})[cells[1]] = cells[2]
    return names


def resolve_ref(val, tokens_map):
    if val.startswith('#'):
        return val.lower()
    if val == 'white':
        return '#ffffff'
    m = re.fullmatch(r'([a-z]+)-(\d+)', val)
    if m:
        return tokens_map.get(val.lower())
    return None


def main(folder):
    folder = Path(folder)
    files = {
        'design': folder / 'design.md',
        'wf': find(folder, 'wireframes.html', '*-wireframes.html'),
        'mk': find(folder, 'mock.html', '*:mock.html', 'mockup.html', '*-mockup.html'),
        'spec': find(folder, 'ux-spec.md', '*-ux-spec.md'),
    }
    for k, f in files.items():
        if not f or not f.exists():
            err(f'missing file: {k}')
    if errors:
        return report()

    strip = lambda h: re.sub(r'<!--.*?-->', '', h, flags=re.S)  # ignore commented-out examples
    raw = {k: files[k].read_text(encoding='utf-8') for k in ('wf', 'mk')}
    structure_checks(folder, raw)
    engine_version_check(folder)
    design = files['design'].read_text(encoding='utf-8')
    wf = strip(files['wf'].read_text(encoding='utf-8'))
    mk = strip(files['mk'].read_text(encoding='utf-8'))
    spec = files['spec'].read_text(encoding='utf-8')

    inv = parse_inventory(design)
    ids_inv = set(inv)
    ids_wf = set(re.findall(r'<template id="([^"]+)"', wf))
    mk_sections = dict(re.findall(r'<section class="screen[^"]*" id="([^"]+)"([^>]*)>', mk))
    for i in sorted(i for i in mk_sections if not i.endswith(':mock')):
        err(f'mock screen id "{i}" must end with ":mock" — it pairs with wireframe screen "{i}"')
    ids_mk = {i[:-5] for i in mk_sections if i.endswith(':mock')} - {'design-system'}
    ids_spec = set()
    for line in spec.splitlines():
        if line.startswith('### '):
            ids_spec.update(re.findall(r'\[(' + ID + r')\]', line))

    # --- inventory vs files
    for i in sorted(ids_inv - ids_wf):
        err(f'wireframe missing for screen "{i}"')
    for i in sorted(ids_wf - ids_inv):
        err(f'wireframe "{i}" not in design.md inventory')
    for i in sorted(ids_inv - ids_spec):
        err(f'spec has no "### [{i}]" heading')
    for i in sorted(ids_spec - ids_inv):
        err(f'spec screen "{i}" not in inventory')
    for i, row in sorted(inv.items()):
        if row['mockup'] and i not in ids_mk:
            err(f'inventory says Mockup ✅ for "{i}" but mock has no "{i}:mock" screen')
        if not row['mockup'] and i in ids_mk:
            warn(f'mock has "{i}:mock" but inventory Mockup column is not ✅')
    for i in sorted(ids_mk - ids_inv):
        err(f'mock screen "{i}:mock" not in inventory')

    # --- responsive duplication
    header = design[:600].lower()
    is_native = 'native' in header or ('mobile' in header and 'web' not in header)
    for i in sorted(ids_inv):
        if i.startswith('m-') and i[2:] in ids_inv and not is_native:
            err(f'"{i}" duplicates "{i[2:]}" — responsive web must use one screen ID with a mobile frame/viewport, not an m-* copy')

    # --- component kits: only classes the engine defines (wf-* wireframes, mk-* mock)
    for name, html, css, prefix in (('wireframes', wf, 'wireframe.css', 'wf'), ('mock', mk, 'mockup.css', 'mk')):
        css_path = folder / '_engine' / css
        if not css_path.exists():
            continue
        defined = set(re.findall(r'\.(' + prefix + r'-[a-z0-9-]+)', css_path.read_text(encoding='utf-8')))
        used = set()
        for cls in re.findall(r'class="([^"]*)"', html):
            used.update(c for c in cls.split() if c.startswith(prefix + '-'))
        for c in sorted(used - defined):
            warn(f'{name}: class "{c}" is not part of the {prefix}-* component kit (_engine/{css}) — use a kit component or Tailwind utilities')

    # --- links
    for name, html, ids in (('wireframes', wf, ids_wf), ('mockup', mk, set(mk_sections))):
        for t in sorted(set(re.findall(r"showScreen\('([^']+)'\)", html)) - ids - {'id'}):
            err(f'{name}: showScreen("{t}") points to a screen that does not exist')

    # --- notes vs markers (static)
    for sid, attrs in mk_sections.items():
        body = mk.split(f'id="{sid}"', 1)[1].split('</section>', 1)[0]
        markers = len(re.findall(r'class="anno"', body))
        notes_m = re.search(r'data-notes="([^"]*)"', attrs)
        notes = [n for n in (notes_m.group(1).split('|') if notes_m else []) if n.strip()]
        if markers != len(notes):
            err(f'mockup "{sid}": {markers} annotation markers but {len(notes)} data-notes entries')

    # --- tokens
    dt, mt = design_tokens(design), mockup_tokens(mk)
    if mt is None:
        err('mock: no `const tokens = {...}` block')
    else:
        for k, v in sorted(dt.items()):
            if mt.get(k) != v:
                err(f'token {k}: design.md {v} ≠ mock {mt.get(k)}')
    if re.search(r'(?:bg|text|border|ring|fill|stroke)-\[#', mk):
        err('mock uses raw hex classes like bg-[#...] — use token classes')

    # --- usage tokens (theme-engine defaults) + theme variants
    mu = mockup_usage(mk)
    du = design_usage(design)
    if mu is None:
        warn('mock has no `const usageTokens` block — the theme picker needs defaults from design.md §2.4')
    else:
        for k, ref in sorted(du.items()):
            expect = resolve_ref(ref, dt)
            if expect and mu.get(k) != expect:
                err(f'usage token {k}: design.md {ref} → {expect} ≠ mock {mu.get(k)}')
    th = mockup_themes(mk)
    dth = design_theme_names(design)
    if th is None:
        warn('mock has no `const themes` block — add theme variants (design.md §2.9) for the theme picker')
    else:
        known = set(dt) | set(du)
        for name, ov in sorted(th.items()):
            if name != 'Default' and name not in dth:
                warn(f'theme "{name}" is not documented in design.md §2.9 Theme variants')
            for k in ov:
                if k not in known:
                    warn(f'theme "{name}" overrides unknown token "{k}"')
        for name in sorted(set(dth) - set(th)):
            warn(f'design.md §2.9 theme "{name}" is missing from the mock theme picker')
    if files['mk'].name not in ('mock.html',) and not files['mk'].name.endswith(':mock.html'):
        warn(f"{files['mk'].name}: rename the mock file to mock.html (v1.2 convention)")
    if not re.search(r':root\s*\{[^}]*--c-', mk, re.S):
        warn('mock has no static :root --c-* defaults — realtime theming and live design-tool edits need them')

    # --- icons
    icon_map = icon_map_from_design(design)
    mk_icons = mockup_icons(mk)
    screens_html = ''.join(mk.split(f'id="{sid}"', 1)[1].split('</section>', 1)[0] for sid in mk_sections)
    used = set(re.findall(r'<iconify-icon[^>]*\sicon="([^"]+)"', screens_html))
    emoji = sorted(set(EMOJI.findall(screens_html)))
    if emoji:
        err(f'mockup screens use emoji as icons: {" ".join(emoji)} — use icons from the design.md icon map')
    if not icon_map:
        warn('design.md §6 has no icon map table (| purpose | prefix:name |)')
    else:
        if mk_icons is not None and mk_icons != icon_map:
            diff = sorted(set(icon_map.items()) ^ set(mk_icons.items()))
            err(f'icon map differs between design.md and mockup `const icons`: {diff[:6]}')
        for n in sorted(used - set(icon_map.values())):
            err(f'mockup uses icon "{n}" which is not in the design.md icon map')
        prefixes = {n.split(':')[0].replace('material-symbols-light', 'material-symbols') for n in icon_map.values()}
        if len(prefixes) > 1:
            err(f'icon map mixes sets {sorted(prefixes)} — use one set')
        if prefixes == {'lucide'}:
            warn('icon set is Lucide — the default of most AI builders; fine only if the existing stack uses it')
    all_icons = sorted(set(icon_map.values()) | used)

    # --- dev diagrams
    spec_dg = extract_diagrams(spec)
    raw_wf = files['wf'].read_text(encoding='utf-8')
    wf_dg = [(html_unescape(t), d.replace('<\\/script', '</script').strip())
             for t, d in re.findall(r'<script type="text/plain" class="diagram" data-title="([^"]*)">\n?(.*?)</script>', raw_wf, re.S)]
    if [(t, d.strip()) for t, d in spec_dg] != wf_dg:
        err('wireframe Diagrams page is out of sync with the spec — run scripts/sync_diagrams.py')
    kinds = ' '.join(d.split('\n', 1)[0] for _, d in spec_dg)
    if 'flowchart' not in kinds:
        err('spec has no user flow diagram (```mermaid flowchart)')
    if 'erDiagram' not in kinds:
        warn('spec has no ER diagram — needed whenever screens show or save data')
    if 'sequenceDiagram' not in kinds:
        warn('spec has no sequence diagram for the main actions')
    if re.search(r'status|สถานะ', spec, re.I) and 'stateDiagram' not in kinds:
        warn('spec mentions statuses but has no stateDiagram-v2')

    # --- spec must stand alone: these sections exist and have rows
    for heading in ('## States', '## Fields & validation', '## Interactions & behavior',
                    '## Copy deck', '## API contract'):
        if heading not in spec:
            warn(f'spec has no "{heading[3:]}" section — the spec must stand alone from app code')
            continue
        block = spec.split(heading, 1)[1].split('\n## ', 1)[0]
        rows = [l for l in block.splitlines() if l.strip().startswith('|')]
        if len(rows) < 3:
            warn(f'spec "{heading}" table has no data rows — every data screen needs one')

    # --- dark mode & platform mapping (design.md header promises)
    header = design[:600].lower()
    if re.search(r'dark mode:\s*(yes|true|light \+ dark|light\+dark)', header):
        sec = design.split('Usage tokens', 1)
        if len(sec) == 2 and not re.search(r'^\|\s*token\s*\|.*\bdark\b', sec[1].split('\n#', 1)[0], re.M | re.I):
            warn('design.md says Dark mode: yes but §2.4 usage tokens have no Dark column — devs cannot build the dark theme from the spec')
    if re.search(r'stack:\s*(flutter|react native|native)', header) and 'Platform mapping' not in design:
        warn('design.md stack is non-web but §2.8 platform mapping is missing — tokens/ alone cannot be pasted into Flutter/native code')

    task_ids = usability_checks(folder, ids_inv, mk)
    flow_checks(folder, mk, mk_sections, task_ids)
    a11y_report_checks(folder, ids_inv)
    p1_checks(inv, spec)
    p2_checks(folder, inv, design, spec)
    feedback_checks(folder)
    export_checks(folder)
    boxes_checks(folder)

    # --- version
    dv = re.search(r'Version:\s*([\d.]+)', design)
    sv = re.search(r'Version\s*([\d.]+)', spec)
    if dv and sv and dv.group(1) != sv.group(1):
        warn(f'version mismatch: design.md {dv.group(1)} vs spec {sv.group(1)}')

    browser_checks(files, mk_sections, all_icons)
    a11y_browser_checks(files, mk_sections)
    return report(len(ids_inv))


# Text contrast of every visible element against the first opaque background behind it.
# Skips disabled controls, annotation markers, inactive states, code blocks and the color swatches
# (they show each color with its own ratio). Shared with tests/test_browser.py.
CONTRAST_JS = """(sel) => {
  const ch = s => s.match(/[\\d.]+/g).map(Number);
  const lum = ([r, g, b]) => [r, g, b].map(c => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; })
                                      .reduce((a, c, i) => a + c * [0.2126, 0.7152, 0.0722][i], 0);
  const bgOf = el => { for (let e = el; e; e = e.parentElement) { const v = ch(getComputedStyle(e).backgroundColor);
                       if (v.length < 4 || v[3] > 0.5) return v; } return [255, 255, 255]; };
  const out = [];
  document.querySelectorAll(sel + ' *').forEach(el => {
    if (!el.offsetParent || el.closest('[disabled], .anno, [data-state]:not(.show), pre, #swatches')) return;
    if (![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) return;
    const [a, b] = [lum(ch(getComputedStyle(el).color)), lum(bgOf(el))].sort((x, y) => y - x);
    const r = (a + 0.05) / (b + 0.05);
    if (r < 4.5) out.push(`${el.tagName.toLowerCase()}.${(el.className || '').toString().split(' ').slice(0, 3).join('.')} "${el.textContent.trim().slice(0, 24)}" ${r.toFixed(2)}:1`);
  });
  return [...new Set(out)];
}"""



# --- 3.2 collaboration artefacts: shared feedback files, React export, version boxes (all optional)
FEEDBACK_MAX_BYTES = 524_288
FEEDBACK_MAX_COMMENTS = 2_000
FEEDBACK_STATUSES = ('open', 'answered', 'done')
FEEDBACK_TYPES = ('Fix', 'Question', 'Add', 'Remove')
TRANSIENT_CLASSES = frozenset({'pick', 'wf-pick', 'mk-pick', 'comp-hover', 'wf-comp-hover', 'mk-comp-hover'})
TRANSIENT_DATA = frozenset({'data-wf-tab', 'data-mk-tab'})
REVIEW_ID = re.compile(r'[A-Za-z0-9_-]{6,64}')
ISO_UTC_MS = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$')


def is_iso(value):
    """ISO 8601 UTC with milliseconds, the only form the engine writes (`…T10:00:00.000Z`)."""
    if not isinstance(value, str) or not ISO_UTC_MS.match(value):
        return False
    try:
        datetime.fromisoformat(value.replace('Z', '+00:00'))
        return True
    except ValueError:
        return False


def _rel(path, folder):
    try:
        return str(path.relative_to(folder))
    except ValueError:
        return str(path)


def _feedback_comment(where, index, c, seen, now, legacy=False):
    """One comment of a 3.2 feedback file (docs/3.2-schema.md §1.2/§1.3).

    ``legacy`` is a version 1 bare array: 3.2-only fields (author, createdAt, updatedAt) arrive
    with the first save, so their absence is not an error (schema §5.1).
    """
    if not isinstance(c, dict):
        err(f'{where}: comment #{index + 1} is not an object')
        return
    cid = c.get('id')
    label = f'comment {cid!r}' if isinstance(cid, str) else f'comment #{index + 1}'
    if not isinstance(cid, str) or not REVIEW_ID.fullmatch(cid):
        err(f'{where}: {label}: id must match [A-Za-z0-9_-]{{6,64}}')
    elif cid in seen:
        err(f'{where}: {label}: duplicate id (first at #{seen[cid] + 1})')
    else:
        seen[cid] = index
    key = c.get('key')
    if not isinstance(key, str) or not (key.startswith('screen:') or key.startswith('diagram:')):
        err(f'{where}: {label}: key must be "screen:<id>" or "diagram:<title>"')
    author = c.get('author')
    if legacy:
        if author is not None and (not isinstance(author, str) or not 1 <= len(author) <= 60):
            warn(f'{where}: {label}: author must be 1–60 characters')
    elif not isinstance(author, str) or not 1 <= len(author) <= 60:
        err(f'{where}: {label}: author must be 1–60 characters')
    if not legacy:
        for field in ('createdAt', 'updatedAt'):
            if not is_iso(c.get(field)):
                err(f'{where}: {label}: {field} must be ISO 8601 UTC')
    status = c.get('status')
    if status is None:
        if legacy or 'done' in c:
            warn(f'{where}: {label}: no status yet (legacy done flag) — the engine upgrades it on the next save')
        else:
            err(f'{where}: {label}: status is required (open/answered/done)')
    elif status not in FEEDBACK_STATUSES:
        err(f'{where}: {label}: status {status!r} must be open, answered or done')
    typ = c.get('type')
    if typ is None:
        if legacy:
            warn(f'{where}: {label}: type is added on the next save (legacy comment)')
        else:
            err(f'{where}: {label}: type is required (Fix/Question/Add/Remove)')
    elif typ not in FEEDBACK_TYPES:
        warn(f'{where}: {label}: type {typ!r} is not one of Fix/Question/Add/Remove (kept as legacy)')
    text = c.get('text')
    if not isinstance(text, str):
        err(f'{where}: {label}: text must be a string')
    elif len(text) > 8000:
        err(f'{where}: {label}: text is {len(text)} characters (max 8000)')
    deleted = c.get('deleted', False)
    if not isinstance(deleted, bool):
        err(f'{where}: {label}: deleted must be true or false')
        deleted = False
    deleted_at = c.get('deletedAt')
    if deleted:
        if not is_iso(deleted_at):
            err(f'{where}: {label}: a deleted comment needs deletedAt (ISO 8601)')
        else:
            try:
                then = datetime.fromisoformat(deleted_at.replace('Z', '+00:00'))
                if then.tzinfo is None:
                    then = then.replace(tzinfo=timezone.utc)
                if now - then > timedelta(days=90):
                    warn(f'{where}: {label}: deleted more than 90 days ago — archive it if it is no longer needed')
            except ValueError:
                pass
    elif deleted_at is not None:
        warn(f'{where}: {label}: deletedAt is set but deleted is false')
    replies = c.get('replies', [])
    if not isinstance(replies, list):
        err(f'{where}: {label}: replies must be an array')
        replies = []
    elif len(replies) > 50:
        err(f'{where}: {label}: {len(replies)} replies (max 50)')
    seen_replies = set()
    for j, r in enumerate(replies):
        rlabel = f'{label} reply #{j + 1}'
        if not isinstance(r, dict):
            err(f'{where}: {rlabel}: not an object')
            continue
        rid = r.get('id')
        if not isinstance(rid, str) or not REVIEW_ID.fullmatch(rid):
            err(f'{where}: {rlabel}: id must match [A-Za-z0-9_-]{{6,64}}')
        elif rid in seen_replies:
            err(f'{where}: {rlabel}: duplicate reply id {rid!r}')
        else:
            seen_replies.add(rid)
        rauthor = r.get('author')
        if not isinstance(rauthor, str) or not 1 <= len(rauthor) <= 60:
            err(f'{where}: {rlabel}: author must be 1–60 characters')
        rtext = r.get('text')
        if not isinstance(rtext, str):
            err(f'{where}: {rlabel}: text must be a string')
        elif len(rtext) > 4000:
            err(f'{where}: {rlabel}: text is {len(rtext)} characters (max 4000)')
        if not is_iso(r.get('at')):
            err(f'{where}: {rlabel}: at must be ISO 8601 UTC')
    comp = c.get('component')
    if comp is not None:
        if not isinstance(comp, dict):
            err(f'{where}: {label}: component must be an object or null')
        else:
            if not isinstance(comp.get('tag'), str) or not comp.get('tag'):
                err(f'{where}: {label}: component.tag is required')
            if not isinstance(comp.get('selector'), str):
                err(f'{where}: {label}: component.selector is required')
            classes = comp.get('classes', [])
            if not isinstance(classes, list) or not all(isinstance(x, str) for x in classes):
                err(f'{where}: {label}: component.classes must be an array of strings')
            else:
                bad = sorted(set(classes) & TRANSIENT_CLASSES)
                if bad:
                    err(f'{where}: {label}: transient class(es) {bad} must not be saved in the component identity')
            data = comp.get('data', {})
            if not isinstance(data, dict):
                err(f'{where}: {label}: component.data must be an object')
            else:
                bad = sorted(k for k in data if k in TRANSIENT_DATA or k.startswith('data-c'))
                if bad:
                    err(f'{where}: {label}: transient attribute(s) {bad} must not be saved in the component identity')
    anchor = c.get('anchor')
    if anchor is not None:
        if not isinstance(anchor, dict):
            err(f'{where}: {label}: anchor must be an object or null')
        else:
            if not isinstance(anchor.get('frame'), str) or not anchor.get('frame'):
                err(f'{where}: {label}: anchor.frame is required')
            if type(anchor.get('frameIndex')) is not int:
                err(f'{where}: {label}: anchor.frameIndex must be an integer')
            for axis in ('x', 'y'):
                value = anchor.get(axis)
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    err(f'{where}: {label}: anchor.{axis} must be a number')


def feedback_checks(folder):
    """feedback/*.json written by serve.py: schema, ids, timestamps, limits, tombstones (3.2 §5.1)."""
    import json

    directory = folder / 'feedback'
    if not directory.is_dir():
        return
    now = datetime.now(timezone.utc)
    for backup in sorted(directory.glob('*.bad-*')):
        warn(f'{_rel(backup, folder)}: backup of a damaged feedback file — it may still hold recoverable comments; inspect it before deleting')
    for path in sorted(directory.glob('*.json')):
        where = _rel(path, folder)
        try:
            size = path.stat().st_size
        except OSError as e:
            err(f'{where}: cannot read — {e}')
            continue
        if size > FEEDBACK_MAX_BYTES:
            err(f'{where}: {size} bytes is over the {FEEDBACK_MAX_BYTES}-byte limit')
            continue
        if size > FEEDBACK_MAX_BYTES * 0.8:
            warn(f'{where}: {size} bytes is over 80% of the size limit')
        try:
            doc = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            err(f'{where}: not valid UTF-8 JSON — {e}')
            continue
        if isinstance(doc, list):
            warn(f'{where}: version 1 (a bare array) — the engine upgrades it on the next save')
            warn(f'{where}: legacy comments have no author/createdAt/updatedAt until migrated — the engine adds them on the next save')
            comments = doc
            legacy = True
        elif isinstance(doc, dict):
            legacy = False
            comments = doc.get('comments')
            if doc.get('version') != 2:
                err(f'{where}: version must be 2, found {doc.get("version")!r}')
            if doc.get('page') != path.stem:
                err(f'{where}: page {doc.get("page")!r} does not match the file name {path.stem!r}')
            if path.stem not in ('wireframes', 'mock'):
                warn(f'{where}: {path.stem!r} is not a page the server serves (wireframes, mock)')
            if type(doc.get('revision')) is not int or doc.get('revision', -1) < 0:
                err(f'{where}: revision must be an integer ≥ 0, found {doc.get("revision")!r}')
            updated = doc.get('updatedAt')
            if updated is not None and not is_iso(updated):
                err(f'{where}: updatedAt is not ISO 8601: {updated!r}')
            if not isinstance(comments, list):
                err(f'{where}: comments must be an array')
                continue
        else:
            err(f'{where}: top level must be an object (version 2) or a legacy array')
            continue
        if len(comments) > FEEDBACK_MAX_COMMENTS:
            err(f'{where}: {len(comments)} comments is over the {FEEDBACK_MAX_COMMENTS} limit')
        seen = {}
        for index, comment in enumerate(comments):
            _feedback_comment(where, index, comment, seen, now, legacy=legacy)


def jsx_errors(src):
    """Structural check of an exported .tsx file without Node: balanced tags, braces and quotes.

    It is deliberately conservative (JSX inside {…} is skipped) — enough to catch a broken export,
    not a replacement for a TypeScript parser.
    """
    out = []
    s = re.sub(r'\{/\*.*?\*/\}', '', src, flags=re.S)
    stack = []
    i, n, brace = 0, len(s), 0
    while i < n:
        ch = s[i]
        if ch in '\'"`':
            quote, i = ch, i + 1
            while i < n:
                if s[i] == '\\':
                    i += 2
                    continue
                if s[i] == quote:
                    break
                i += 1
            if i >= n:
                out.append(f'unclosed {quote} string')
                break
            i += 1
            continue
        if ch == '{':
            brace += 1
            i += 1
            continue
        if ch == '}':
            brace -= 1
            if brace < 0:
                out.append('unbalanced }')
                brace = 0
            i += 1
            continue
        if ch == '<':
            closing = re.match(r'</\s*([A-Za-z][\w.:-]*)?\s*>', s[i:])
            if closing:
                name = closing.group(1) or ''
                if not stack:
                    out.append(f'closing </{name}> with no open tag')
                elif stack[-1] != name:
                    out.append(f'closing </{name}> does not match <{stack[-1]}>')
                else:
                    stack.pop()
                i += closing.end()
                continue
            # "a < b" and `Array<string>` are not tags; a closing tag after text is.
            if i and (s[i - 1].isalnum() or s[i - 1] in '_$'):
                i += 1
                continue
            opening = re.match(r'<\s*([A-Za-z][\w.:-]*)?((?:\{[^{}]*\}|"[^"]*"|\'[^\']*\'|[^>"\'{])*?)(/?)>', s[i:], re.S)
            if opening:
                # Every well-formed tag in an exported .tsx is JSX. Accepting any name (aside,
                # header, svg, path, dialog, web components, …) keeps this check in line with
                # export_react.structural_errors() instead of rejecting valid HTML5.
                if opening.group(3) != '/':
                    stack.append(opening.group(1) or '')
                i += opening.end()
                continue
            i += 1
            continue
        i += 1
    if stack:
        out.append(f'unclosed <{stack[-1]}>')
    if brace:
        out.append('unbalanced { } braces')
    return out


EXPORT_FORBIDDEN = (
    (r'\bclass\s*=', 'use className, not class'),
    (r'\bfor\s*=', 'use htmlFor, not for'),
    (r'\bonclick\s*=', 'engine onclick is not exported — leave a TODO comment instead'),
    (r'<script\b', 'a <script> block must not be exported'),
    (r'<iframe\b', 'an <iframe> must not be exported'),
    (r'data-(?:c|mc)id\s*=', 'comment anchors must not be exported'),
)


def export_checks(folder):
    """export/react/ from export_react.py: structure, manifest, mapped components, imports (3.2 §5.2)."""
    import json

    root = folder / 'export' / 'react'
    if not root.is_dir():
        return
    files = sorted(root.glob('screens/*.tsx')) + sorted(root.glob('components/*.tsx'))
    if not files:
        warn('export/react/ exists but has no .tsx files — run export_react.py')
        return
    mapped, known = set(), set()
    manifest_path = root / 'manifest.json'
    if not manifest_path.exists():
        err('export/react/manifest.json is missing — verify cannot tell a mapped file from a generated one')
    else:
        try:
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as e:
            err(f'export/react/manifest.json: not valid JSON — {e}')
            manifest = None
        if isinstance(manifest, dict):
            if manifest.get('version') != 1:
                err(f'export/react/manifest.json: version must be 1, found {manifest.get("version")!r}')
            screens = manifest.get('screens')
            if not isinstance(screens, list) or not screens:
                err('export/react/manifest.json: screens must be a non-empty array')
            for screen in screens if isinstance(screens, list) else []:
                if not isinstance(screen, dict):
                    err('export/react/manifest.json: a screen entry is not an object')
                    continue
                rel = screen.get('file')
                if not isinstance(rel, str) or not rel:
                    err('export/react/manifest.json: a screen entry has no file')
                elif not (root / rel).exists():
                    err(f'export/react/manifest.json: lists {rel} but the file is missing')
                for entry in screen.get('mapped') or []:
                    if isinstance(entry, dict) and isinstance(entry.get('class'), str):
                        for token in entry['class'].split():
                            if token.startswith('mk-'):
                                mapped.add(token)
                known.add(screen.get('id') if isinstance(screen.get('id'), str) else '')
            for name in manifest.get('generated') or []:
                if not isinstance(name, str) or not name:
                    continue
                if not (root / 'components' / f'{name}.tsx').exists():
                    err(f'export/react/manifest.json: generated component {name!r} has no components/{name}.tsx')
    for path in files:
        where = _rel(path, folder)
        try:
            src = path.read_text(encoding='utf-8')
        except OSError as e:
            err(f'{where}: cannot read — {e}')
            continue
        for problem in jsx_errors(src):
            err(f'{where}: {problem}')
        for pattern, message in EXPORT_FORBIDDEN:
            if re.search(pattern, src, re.I):
                err(f'{where}: {message}')
        if mapped and path.parent.name == 'screens':
            tokens = set()
            for cls in re.findall(r'className="([^"]*)"', src):
                tokens.update(cls.split())
            left = sorted(tokens & mapped)
            if left:
                err(f'{where}: mapped class(es) {left} still appear — render the Code component instead')
        for spec in re.findall(r"from\s+['\"]([^'\"]+)['\"]", src):
            if not spec.startswith('.'):
                continue  # packages and the project's @/ alias cannot be resolved here
            base = (path.parent / spec)
            if not any((base.parent / (base.name + ext)).exists() or (base / ('index' + ext)).exists() for ext in ('.tsx', '.ts')):
                err(f'{where}: import {spec!r} does not resolve to a .tsx/.ts file')


def boxes_checks(folder):
    """versions/<ver>/boxes.json from snapshot.py: shape and rects (3.2 §5.3)."""
    import json

    for path in sorted((folder / 'versions').glob('*/boxes.json')):
        where = _rel(path, folder)
        try:
            doc = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as e:
            err(f'{where}: not valid JSON — {e}')
            continue
        if not isinstance(doc, dict):
            err(f'{where}: top level must be an object')
            continue
        if doc.get('version') != 1:
            err(f'{where}: version must be 1, found {doc.get("version")!r}')
        if doc.get('designVersion') != path.parent.name:
            err(f'{where}: designVersion {doc.get("designVersion")!r} does not match the folder {path.parent.name!r}')
        if doc.get('generatedAt') is not None and not is_iso(doc.get('generatedAt')):
            err(f'{where}: generatedAt must be ISO 8601 when present')
        pages = doc.get('pages')
        if not isinstance(pages, dict):
            err(f'{where}: pages must be an object')
            continue
        for page, screens in sorted(pages.items()):
            if not isinstance(screens, dict):
                err(f'{where}: pages.{page} must be an object of screens')
                continue
            for screen, devices in sorted(screens.items()):
                if not isinstance(devices, dict):
                    err(f'{where}: page {page} screen {screen} must be an object of devices')
                    continue
                for device, data in sorted(devices.items()):
                    spot = f'{where}: {page}/{screen}/{device}'
                    if device not in ('desktop', 'tablet', 'mobile'):
                        warn(f'{spot}: unknown device (desktop, tablet, mobile)')
                    if not isinstance(data, dict):
                        err(f'{spot}: must be an object')
                        continue
                    frame = data.get('frame')
                    if not isinstance(frame, dict) or not all(isinstance(frame.get(k), (int, float)) and not isinstance(frame.get(k), bool) and frame.get(k) > 0 for k in ('w', 'h')):
                        err(f'{spot}: frame needs positive w and h')
                    boxes = data.get('boxes')
                    if not isinstance(boxes, list):
                        err(f'{spot}: boxes must be an array')
                        continue
                    for index, box in enumerate(boxes):
                        label = f'{spot} box #{index + 1}'
                        if not isinstance(box, dict):
                            err(f'{label}: not an object')
                            continue
                        comp = box.get('component')
                        if not isinstance(comp, dict) or not isinstance(comp.get('tag'), str) or not isinstance(comp.get('selector'), str):
                            err(f'{label}: component needs tag and selector')
                        rect = box.get('rect')
                        if not isinstance(rect, dict):
                            err(f'{label}: rect must be an object')
                            continue
                        for axis in ('x', 'y', 'w', 'h'):
                            value = rect.get(axis)
                            if isinstance(value, bool) or not isinstance(value, (int, float)):
                                err(f'{label}: rect.{axis} must be a number')
                        for axis in ('x', 'y'):
                            if isinstance(rect.get(axis), (int, float)) and not isinstance(rect.get(axis), bool) and rect.get(axis) < 0:
                                err(f'{label}: rect.{axis} must be ≥ 0')
                        if isinstance(rect.get('w'), (int, float)) and rect.get('w') <= 0:
                            err(f'{label}: rect.w must be positive')
                        if isinstance(rect.get('h'), (int, float)) and rect.get('h') <= 0:
                            err(f'{label}: rect.h must be positive')
                    png = path.parent / page / f'{screen}-{device}.png'
                    if not png.exists():
                        warn(f'{spot}: no screenshot at {png.relative_to(folder)}')


def usability_checks(folder, ids_inv, mk=''):
    """usability-test.md: prose tasks plus the machine-readable ```json usability-tasks block."""
    f = folder / 'usability-test.md'
    if not f.exists():
        warn('no usability-test.md — add the test plan (5 tasks with success criteria) before handing over')
        return []
    text = f.read_text(encoding='utf-8')
    tasks = re.split(r'^### ', text.split('## Tasks', 1)[-1].split('\n## ', 1)[0], flags=re.M)[1:]
    if len(tasks) < 5:
        err(f'usability-test.md has {len(tasks)} task(s) — plan at least 5')
    for t in tasks:
        name = t.splitlines()[0].strip()
        if '[' in name and ']' in name and name.startswith('T') and '…' in t:
            warn(f'usability-test.md task "{name}" is still the template placeholder')
            continue
        if not re.search(r'\*\*Success:\*\*\s*\S', t):
            err(f'usability-test.md task "{name}" has no **Success:** criterion')
        screens = re.search(r'\*\*Screens:\*\*(.*)', t)
        ids = re.findall(r'\[(' + ID + r')\]', screens.group(1)) if screens else []
        if not ids:
            err(f'usability-test.md task "{name}" lists no **Screens:** [screen-id]')
        for i in ids:
            if i not in ids_inv:
                err(f'usability-test.md task "{name}" uses screen "{i}" which is not in the design.md inventory')
    parsed, problems = parse_usability_tasks(text, ids_inv, mk)
    for level, message in problems:
        (err if level == 'error' else warn)(message)
    return [t['id'] for t in parsed if isinstance(t, dict) and isinstance(t.get('id'), str)]


TASK_BLOCK = re.compile(r'^```json\s+usability-tasks\s*$\n(.*?)\n^```$', re.M | re.S)
FLOW_START, FLOW_END = '<!-- FLOW:START -->', '<!-- FLOW:END -->'


def parse_usability_tasks(text, ids, mk=''):
    """Parse the ```json usability-tasks block. Returns (tasks, [(level, message), ...])."""
    import json

    blocks = list(TASK_BLOCK.finditer(text or ''))
    if not blocks:
        return [], [('warn', 'usability-test.md has no ```json usability-tasks block — the session runner needs one')]
    if len(blocks) > 1:
        return [], [('error', f'usability-test.md has {len(blocks)} ```json usability-tasks blocks — keep one')]
    try:
        data = json.loads(blocks[0].group(1))
    except (ValueError, TypeError) as exc:
        return [], [('error', f'usability-test.md task block is not valid JSON — {exc}')]
    problems = []
    if not isinstance(data, dict):
        return [], [('error', 'usability-test.md task block must be an object')]
    if data.get('version') != 1:
        problems.append(('error', f"usability-test.md task block version must be 1, found {data.get('version')!r}"))
    embedded = re.search(r'<script\b[^>]*\bid="dk-usability-tasks"[^>]*>(.*?)</script>', mk or '', re.S | re.I)
    if embedded:
        try:
            if json.loads(embedded.group(1)) != data:
                problems.append(('error', 'mock.html embedded dk-usability-tasks JSON does not match usability-test.md'))
        except (ValueError, TypeError):
            problems.append(('error', 'mock.html embedded dk-usability-tasks JSON is not valid JSON'))
    entry = data.get('entry')
    if not isinstance(entry, str) or entry not in ids:
        problems.append(('error', f'usability-test.md task block entry {entry!r} is not a screen in the inventory'))
    tasks = data.get('tasks')
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= 20:
        return [], problems + [('error', 'usability-test.md task block tasks must be an array of 1–20 items')]
    seen = set()
    for i, task in enumerate(tasks, 1):
        where = f'usability-test.md task #{i}'
        if not isinstance(task, dict):
            problems.append(('error', f'{where} is not an object'))
            continue
        tid = task.get('id')
        if not isinstance(tid, str) or not re.fullmatch(r'T[0-9]+', tid):
            problems.append(('error', f'{where}: id must look like T1'))
            continue
        where = f'usability-test.md task {tid}'
        if tid in seen:
            problems.append(('error', f'{where}: id is used twice'))
        seen.add(tid)
        title = task.get('title')
        if not isinstance(title, str) or not 1 <= len(title) <= 120:
            problems.append(('error', f'{where}: title must be 1–120 characters'))
        scenario = task.get('scenario')
        if not isinstance(scenario, str) or not 1 <= len(scenario) <= 1000:
            problems.append(('error', f'{where}: scenario must be 1–1000 characters'))
        start = task.get('start', entry)
        if not isinstance(start, str) or start not in ids:
            problems.append(('error', f'{where}: start {start!r} is not a screen in the inventory'))
        screens = task.get('screens', [])
        if screens is not None and (not isinstance(screens, list) or not all(isinstance(s, str) for s in screens)):
            problems.append(('error', f'{where}: screens must be an array of screen ids'))
        else:
            for s in screens or []:
                if s not in ids:
                    problems.append(('error', f'{where}: screens lists {s!r}, which is not in the inventory'))
        success = task.get('success')
        if not isinstance(success, dict):
            problems.append(('error', f'{where}: success must be an object'))
            continue
        screen = success.get('screen')
        if not isinstance(screen, str) or screen not in ids:
            problems.append(('error', f'{where}: success.screen {screen!r} is not a screen in the inventory'))
        state = success.get('state')
        if state is not None and not isinstance(state, str):
            problems.append(('error', f'{where}: success.state must be a string when set'))
        marker = success.get('marker')
        if marker is not None:
            if marker != tid:
                problems.append(('error', f'{where}: success.marker must equal the task id ({tid})'))
            if mk and f'data-task-success="{marker}"' not in mk:
                problems.append(('warn', f'{where}: no element has data-task-success="{marker}"'))
        if state and mk and isinstance(screen, str):
            m = re.search(rf'<section\b[^>]*\bid="{re.escape(screen)}:mock"[^>]*>(.*?)</section>', mk, re.S)
            if m and f'data-state="{state}"' not in m.group(1):
                problems.append(('warn', f'{where}: success.state "{state}" is not a state of "{screen}"'))
        notes = task.get('notes')
        if notes is not None and (not isinstance(notes, str) or len(notes) > 500):
            problems.append(('error', f'{where}: notes must be a string of at most 500 characters'))
    return tasks, problems


def _attr(attrs, name):
    m = re.search(rf'\b{re.escape(name)}\s*=\s*(?:"([^"]*)"|\'([^\']*)\')', attrs, re.I)
    return (m.group(1) if m.group(1) is not None else m.group(2)) if m else None


def _base_target(value):
    """Normalize a data-goto/showScreen target; return (base, error)."""
    raw = (value or '').strip().strip('#')
    if raw.endswith(':mock'):
        raw = raw[:-5]
    if not raw or ':' in raw or not re.fullmatch(ID, raw):
        return None, f'target {value!r} is not a screen id'
    return raw, None


def flow_mermaid(ids, edges):
    def node(sid):
        return 'n_' + re.sub(r'[^A-Za-z0-9_]', '_', sid)
    lines = ['flowchart LR']
    for sid in sorted(ids):
        lines.append(f'  {node(sid)}["{sid}"]')
    for a, b in sorted(edges):
        if a in ids and b in ids:
            lines.append(f'  {node(a)} --> {node(b)}')
    return '\n'.join(lines)


def _screen_body(mk, sid):
    m = re.search(rf'<section\b[^>]*\bid="{re.escape(sid)}"[^>]*>(.*?)</section>', mk, re.S)
    return m.group(1) if m else ''


def _normalize_flow(text):
    """Compare the FLOW block with or without its ```mermaid fence."""
    t = (text or '').strip()
    m = re.fullmatch(r'`{3,}(?:mermaid)?[ \t]*\n(.*?)\n`{3,}', t, re.S | re.I)
    if m:
        t = m.group(1)
    return '\n'.join(line.rstrip() for line in t.strip().splitlines())


def flow_checks(folder, mk, mk_sections, task_ids=None):
    """P3: data-goto/showScreen targets, unreachable screens, dead links and the design.md flow block."""
    ids = {sid[:-5] for sid in mk_sections if sid.endswith(':mock')}
    if not ids:
        return
    task_ids = set(task_ids or [])
    edges = set()
    markers = set()
    entries = set()
    for sid, attrs in sorted(mk_sections.items()):
        if re.search(r'\bdata-entry\b', attrs):
            base = sid[:-5] if sid.endswith(':mock') else sid
            entries.add(base)
        body = _screen_body(mk, sid)
        # data-goto / data-goto-state / data-task-success on any opening tag in the screen
        for tag in re.finditer(r'<([A-Za-z][\w-]*)\b([^>]*)>', body):
            name, raw = tag.group(1).lower(), tag.group(2)
            goto = _attr(raw, 'data-goto')
            state = _attr(raw, 'data-goto-state')
            task = _attr(raw, 'data-task-success')
            if task:
                markers.add(task)
                if task_ids and task not in task_ids:
                    warn(f'mock "{sid}": data-task-success="{task}" has no matching task in usability-test.md')
            if goto is None:
                if state is not None:
                    warn(f'mock "{sid}": data-goto-state="{state}" has no data-goto')
                continue
            target, bad = _base_target(goto)
            if bad:
                if goto.strip() == '':
                    err(f'mock "{sid}": data-goto is empty — use a screen id or "none"')
                elif goto.strip().lower() != 'none':
                    err(f'mock "{sid}": {bad}')
                continue
            if goto.strip().lower() == 'none':
                continue
            base = target
            if base not in ids:
                err(f'mock "{sid}": data-goto="{goto}" points to a screen that does not exist')
                continue
            edges.add((sid[:-5], base))
            if state is not None:
                target_body = _screen_body(mk, base + ':mock')
                if f'data-state="{state}"' not in target_body:
                    warn(f'mock "{sid}": data-goto-state="{state}" is not a state of "{base}"')
            if re.search(r'\bonclick\s*=\s*"[^"]*showScreen', raw, re.I):
                warn(f'mock "{sid}": an element has both data-goto and onclick showScreen — keep one')
            if name not in ('a', 'button', 'input', 'select', 'textarea', 'form'):
                if 'tabindex' not in raw:
                    close = body.find(f'</{name}>', tag.end())
                    inner = body[tag.end():close if close >= 0 else tag.end()]
                    if re.search(r'<(a|button|input|select|textarea)\b', inner, re.I):
                        warn(f'mock "{sid}": data-goto on <{name}> wraps a focusable control — put it on the inner control')
                    if name not in ('tr', 'li', 'form') and re.search(r'<(input|select|textarea)\b', inner, re.I):
                        warn(f'mock "{sid}": data-goto on <{name}> captures clicks on form fields — use a form or a link')
        for call in re.finditer(r"showScreen\(\s*['\"]([^'\"]+)['\"]", body):
            target, bad = _base_target(call.group(1))
            if target and target in ids:
                edges.add((sid[:-5], target))
        for link in re.finditer(r'<a\b([^>]*)>(.*?)</a>', body, re.S):
            raw, text = link.group(1), re.sub(r'<[^>]+>', ' ', link.group(2))
            href = _attr(raw, 'href')
            if href is None or href.strip() not in ('', '#') and not href.strip().lower().startswith('javascript:'):
                continue
            if (_attr(raw, 'data-goto') is not None or _attr(raw, 'data-goto-state') is not None
                    or re.search(r'\bonclick\b', raw, re.I) or 'showScreen' in raw):
                continue
            label = re.sub(r'\s+', ' ', text).strip()[:40] or '<link>'
            warn(f'mock "{sid}": link "{label}" has no destination — add data-goto or data-goto="none"')

    entry = 'login' if 'login' in ids else (sorted(entries)[0] if entries else None)
    if entry is None:
        err('mock: no entry screen — add data-entry to a .screen or create login')
        entry = sorted(ids)[0]
    seen = set(entries) | {entry}
    queue = list(seen)
    while queue:
        cur = queue.pop(0)
        for a, b in edges:
            if a == cur and b not in seen:
                seen.add(b)
                queue.append(b)
    for sid in sorted(ids - seen - {'design-system'}):
        warn(f'mock: screen "{sid}" is not reachable from entry "{entry}"')
    design = folder / 'design.md'
    if design.exists():
        text = design.read_text(encoding='utf-8')
        mermaid = flow_mermaid(ids, edges)
        if FLOW_START in text and FLOW_END in text:
            block = _normalize_flow(text.split(FLOW_START, 1)[1].split(FLOW_END, 1)[0])
            if block != _normalize_flow(mermaid):
                err('design.md FLOW block is out of sync — run scripts/sync_diagrams.py --flow design.md mock.html')
        elif FLOW_START in text or FLOW_END in text:
            warn('design.md has only one FLOW marker — add both <!-- FLOW:START --> and <!-- FLOW:END -->')
        else:
            warn('design.md has no <!-- FLOW:START --> block — add one and run sync_diagrams.py --flow')


def a11y_report_checks(folder, ids_inv):
    """A6: design-qa.md ## Accessibility table."""
    f = folder / 'design-qa.md'
    if not f.exists():
        return
    body = section(f.read_text(encoding='utf-8'), '## Accessibility')
    if body is None:
        warn('design-qa.md has no "## Accessibility" section — add the screen × A1–A4 table')
        return
    t = tables(body)
    if not t:
        warn('design-qa.md "## Accessibility" has no table')
        return
    header, rows = t[0]
    need = ('screen', 'a1 name', 'a2 target size', 'a3 keyboard', 'a4 structure')
    missing = [c for c in need if c not in header]
    if missing:
        err(f'design-qa.md Accessibility table lacks column(s) {", ".join(missing)}')
        return
    allowed = {'pass', 'warn', 'fail', 'n/a', 'ignored'}
    seen = set()
    for row in rows:
        screen = row.get('screen', '').strip()
        if screen != 'all' and screen not in ids_inv:
            err(f'design-qa.md Accessibility: screen "{screen}" is not in the design.md inventory')
        seen.add(screen)
        for col in need[1:]:
            value = row.get(col, '').strip().lower()
            if value not in allowed:
                err(f'design-qa.md Accessibility {screen or "?"}: {col} "{row.get(col, "")}" must be pass/warn/fail/n/a/ignored')
            if value == 'ignored' and not row.get('notes', '').strip():
                warn(f'design-qa.md Accessibility {screen or "?"}: {col} is ignored without a note')
    if 'all' not in seen:
        for sid in sorted(ids_inv - seen):
            warn(f'design-qa.md Accessibility has no row for screen "{sid}"')


A11Y_JS = r"""
  const vis = (el) => {
    if (!el || el.closest('[aria-hidden="true"],[hidden]')) return false;
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden' || Number(s.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const txt = (el) => {
    const c = el.cloneNode(true);
    c.querySelectorAll('[aria-hidden="true"],.anno,.pin,.pin-tag').forEach((x) => x.remove());
    return (c.textContent || '').replace(/\s+/g, ' ').trim();
  };
  const ignore = (el, rule) => {
    for (let e = el; e; e = e.parentElement) {
      const names = (e.getAttribute('data-a11y-ignore') || '').split(/\\s+/);
      if (names.includes(rule)) {
        const why = (e.getAttribute('data-a11y-why') || '').trim();
        return { on: true, why };
      }
    }
    return { on: false, why: '' };
  };
  const nameOf = (el) => {
    const refs = (el.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean);
    if (refs.length) {
      const t = refs.map((id) => document.getElementById(id)).filter(Boolean).map(txt).join(' ').trim();
      if (t) return t;
    }
    const aria = (el.getAttribute('aria-label') || '').trim();
    if (aria) return aria;
    if (el.labels && el.labels.length) {
      const t = [...el.labels].map(txt).join(' ').trim();
      if (t) return t;
    }
    if (el.tagName === 'IMG') return el.getAttribute('alt') || '';
    if (el.tagName === 'INPUT' && ['submit', 'reset', 'button'].includes((el.type || '').toLowerCase())) return el.value || '';
    const t = txt(el);
    if (t) return t;
    return (el.getAttribute('title') || '').trim();
  };
  const hasExplicitName = (el) => Boolean(
    (el.getAttribute('aria-label') || '').trim() || el.getAttribute('aria-labelledby') ||
    (el.labels && el.labels.length) || (el.tagName === 'IMG' && el.hasAttribute('alt'))
  );
  const add = (out, rule, level, msg, el, token) => {
    if (level === 'warning' && token) {
      const ig = ignore(el, token);
      if (ig.on && ig.why) return;
      if (ig.on) msg += ' (data-a11y-ignore without data-a11y-why)';
    }
    out.push({ rule, level, msg });
  };
"""

A11Y_PAGE_JS = "(sid) => {" + A11Y_JS + r"""
  const root = document.getElementById(sid);
  if (!root) return [{ rule: 'A0', level: 'error', msg: 'screen not found' }];
  const out = [];
  const controls = 'a[href],button,input:not([type="hidden"]),select,textarea,[role="button"],[role="link"],[role="tab"],[role="checkbox"],[role="radio"],summary';
  root.querySelectorAll(controls).forEach((el) => {
    if (!vis(el)) return;
    const n = nameOf(el);
    if (!n) {
      add(out, 'A1', 'error', 'control <' + el.tagName.toLowerCase() + '> has no accessible name', el, null);
    } else if (!hasExplicitName(el) && !txt(el) && el.getAttribute('title')) {
      add(out, 'A1', 'error', 'icon-only control relies on title — add aria-label: ' + n.slice(0, 40), el, null);
    }
  });
  const h1 = [...root.querySelectorAll('h1')].filter(vis);
  if (h1.length !== 1) add(out, 'A4', 'error', 'expected exactly one visible h1, found ' + h1.length, root, null);
  let prev = 0;
  [...root.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(vis).forEach((h) => {
    const level = Number(h.tagName[1]);
    if (level > prev + 1) add(out, 'A4', 'warning', 'heading level jumps from h' + prev + ' to ' + h.tagName.toLowerCase(), h, 'heading');
    prev = level;
  });
  if (![...root.querySelectorAll('main,[role="main"],nav,[role="navigation"]')].some(vis)) {
    add(out, 'A4', 'error', 'screen has no main/nav landmark', root, null);
  }
  root.querySelectorAll('img').forEach((img) => {
    if (vis(img) && !img.hasAttribute('alt')) add(out, 'A4', 'error', 'img has no alt attribute', img, null);
  });
  root.querySelectorAll('input[aria-invalid="true"],select[aria-invalid="true"],textarea[aria-invalid="true"]').forEach((el) => {
    if (!vis(el)) return;
    const ids = (el.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean);
    const ok = ids.length && ids.every((id) => {
      const d = document.getElementById(id);
      return d && txt(d).length > 0;
    });
    if (!ok) add(out, 'A4', 'error', 'aria-invalid control has no non-empty aria-describedby error text', el, null);
  });
  root.querySelectorAll('[role="dialog"]').forEach((el) => {
    if (!vis(el)) return;
    if (!el.hasAttribute('aria-modal') || !(el.getAttribute('aria-labelledby') || '').trim()) {
      add(out, 'A4', 'warning', 'dialog is missing aria-modal or aria-labelledby', el, 'dialog');
    }
  });
  return out;
}"""

A11Y_TARGET_JS = "(sid) => {" + A11Y_JS + r"""
  const root = document.getElementById(sid);
  if (!root) return [];
  const out = [];
  const sel = 'a[href],button,input:not([type="hidden"]),select,textarea,[role="button"],[role="link"],[role="checkbox"],[role="radio"],[role="tab"],summary,[tabindex]:not([tabindex="-1"])';
  root.querySelectorAll(sel).forEach((el) => {
    if (!vis(el) || el.disabled) return;
    const st = getComputedStyle(el);
    const inlineTextLink = (node) => {
      if (node.tagName !== 'A') return false;
      if (node.closest('.mk-breadcrumb, nav[aria-label="Breadcrumb"]')) return true;
      if (st.display !== 'inline') return false;
      const before = (node.previousSibling && node.previousSibling.textContent || '').trim();
      const after = (node.nextSibling && node.nextSibling.textContent || '').trim();
      if (before || after) return true;
      const host = node.closest('p,li,td,th,dd,dt,label,figcaption');
      if (!host) return false;
      const clone = host.cloneNode(true);
      clone.querySelectorAll('a,button,input,select,textarea,[role="button"],[role="link"]').forEach((x) => x.remove());
      return (clone.textContent || '').replace(/[^A-Za-z0-9\u0E00-\u0E7F]/g, '').length >= 2;
    };
    if (inlineTextLink(el)) return;
    let r = el.getBoundingClientRect();
    if (el.labels && el.labels.length) {
      [...el.labels].forEach((lab) => {
        const lr = lab.getBoundingClientRect();
        if (lr.width > 0 && lr.height > 0) {
          const left = Math.min(r.left, lr.left), top = Math.min(r.top, lr.top);
          const right = Math.max(r.right, lr.right), bottom = Math.max(r.bottom, lr.bottom);
          r = { left, top, width: right - left, height: bottom - top };
        }
      });
    }
    const size = r.width.toFixed(1) + '×' + r.height.toFixed(1);
    const label = nameOf(el).slice(0, 48) || el.tagName.toLowerCase();
    if (r.width < 24 || r.height < 24) {
      out.push({ rule: 'A2', level: 'error', msg: 'target ' + size + ' is under 24×24: ' + label });
    } else if (r.width < 44 || r.height < 44) {
      const ig = ignore(el, 'target-size');
      if (ig.on && ig.why) return;
      const extra = ig.on ? ' (data-a11y-ignore without data-a11y-why)' : '';
      out.push({ rule: 'A2', level: 'warning', msg: 'target ' + size + ' is under 44×44' + extra + ': ' + label });
    }
  });
  return out;
}"""

A11Y_FOCUS_LIST_JS = "(sid) => {" + A11Y_JS + r"""
  const root = document.getElementById(sid);
  if (!root) return [];
  const sel = 'a[href],button,input:not([type="hidden"]),select,textarea,[tabindex]:not([tabindex="-1"]),[contenteditable="true"]';
  return [...root.querySelectorAll(sel)].filter((el) => vis(el) && !el.disabled && el.getAttribute('tabindex') !== '-1').map((el, i) => {
    el.setAttribute('data-dk-focus', String(i));
    const r = el.getBoundingClientRect();
    const ig = ignore(el, 'tab-order');
    return { i, top: r.top, left: r.left, label: (nameOf(el) || el.tagName.toLowerCase()).slice(0, 40),
             ordIgnored: ig.on && Boolean(ig.why), ordNoWhy: ig.on && !ig.why };
  });
}"""

A11Y_FOCUS_INFO_JS = """() => {
  const el = document.activeElement;
  const i = el && el.getAttribute && el.getAttribute('data-dk-focus');
  if (i === null || i === undefined) return null;
  const s = getComputedStyle(el);
  const ring = (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2) ||
    (s.boxShadow && s.boxShadow !== 'none');
  let ig = { on: false, why: '' };
  for (let e = el; e; e = e.parentElement) {
    const names = (e.getAttribute('data-a11y-ignore') || '').split(/\\s+/);
    if (names.includes('focus-ring')) { ig = { on: true, why: (e.getAttribute('data-a11y-why') || '').trim() }; break; }
  }
  return { i: Number(i), ring: Boolean(ring), ringIgnored: ig.on && Boolean(ig.why), ringNoWhy: ig.on && !ig.why };
}"""


def a11y_browser_checks(files, mk_sections):
    """A1–A4 browser rules on every mock screen. Playwright is optional, like contrast."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        warn('playwright not installed — skipped accessibility checks (A1–A4)')
        return
    uri = files['mk'].resolve().as_uri() + '?frame=1'
    with sync_playwright() as p:
        b = p.chromium.launch()
        try:
            desktop = b.new_page(viewport={'width': 1440, 'height': 900})
            mobile = b.new_page(viewport={'width': 390, 'height': 844})
            for pg in (desktop, mobile):
                pg.goto(uri, wait_until='domcontentloaded')
                pg.wait_for_timeout(1200)
            for sid in sorted(mk_sections):
                if sid == 'design-system:mock':  # component gallery: demo controls, not a user screen
                    continue
                for pg in (desktop, mobile):
                    pg.evaluate("(id) => showScreen(id)", sid)
                    pg.wait_for_timeout(120)
                findings = desktop.evaluate(A11Y_PAGE_JS, sid) + mobile.evaluate(A11Y_TARGET_JS, sid)
                for f in findings:
                    msg = f'mockup "{sid}" [a11y {f["rule"]}]: {f["msg"]}'
                    (err if f['level'] == 'error' else warn)(msg)
                # A3: Tab order, focus visibility, trap
                focus = desktop.evaluate(A11Y_FOCUS_LIST_JS, sid)
                if focus:
                    expected = [x['i'] for x in sorted(focus, key=lambda x: (int(x['top'] // 8), x['left']))]
                    actual, traps = [], False
                    desktop.evaluate("() => document.activeElement && document.activeElement.blur()")
                    for _ in range(len(focus) + 2):
                        desktop.keyboard.press('Tab')
                        info = desktop.evaluate(A11Y_FOCUS_INFO_JS)
                        if not info:
                            break
                        if info['i'] in actual:
                            traps = True
                            break
                        actual.append(info['i'])
                        if not info['ring'] and not info.get('ringIgnored'):
                            extra = ' (data-a11y-ignore without data-a11y-why)' if info.get('ringNoWhy') else ''
                            warn(f'mockup "{sid}" [a11y A3]: focused control has no visible focus ring{extra}: {next(x["label"] for x in focus if x["i"] == info["i"])}')
                    missing = sorted(set(expected) - set(actual))
                    if missing:
                        labels = ', '.join(next(x['label'] for x in focus if x['i'] == i) for i in missing[:3])
                        err(f'mockup "{sid}" [a11y A3]: control(s) never receive focus: {labels}')
                    if traps:
                        err(f'mockup "{sid}" [a11y A3]: focus cycles before every control is reached')
                    order = {i: n for n, i in enumerate(expected)}
                    prev = -1
                    for i in actual:
                        if order.get(i, -1) < prev:
                            item = next(x for x in focus if x['i'] == i)
                            if not item.get('ordIgnored'):
                                extra = ' (data-a11y-ignore without data-a11y-why)' if item.get('ordNoWhy') else ''
                                warn(f'mockup "{sid}" [a11y A3]: tab order jumps backward{extra} at {item["label"]}')
                            break
                        prev = order.get(i, prev)
                desktop.evaluate("() => document.querySelectorAll('[data-dk-focus]').forEach((e) => e.removeAttribute('data-dk-focus'))")
        finally:
            b.close()


def browser_checks(files, mk_sections, all_icons=()):


    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        warn('playwright not installed — skipped JS-error and annotation-visibility checks')
        return
    with sync_playwright() as p:
        b = p.chromium.launch()
        for key in ('wf', 'mk'):
            pg = b.new_page(viewport={'width': 1440, 'height': 900})
            js = []
            pg.on('pageerror', lambda e, js=js: js.append(str(e)))
            pg.goto(files[key].resolve().as_uri(), wait_until='domcontentloaded')
            pg.wait_for_timeout(2500)
            for e in js:
                err(f'{files[key].name}: JS error: {e}')
            pg.close()
        # Every icon name must exist in its set
        if all_icons:
            pg = b.new_page()
            pg.goto(files['mk'].resolve().as_uri() + '?frame=1', wait_until='domcontentloaded')
            pg.wait_for_timeout(1500)
            missing = pg.evaluate("""async (names) => {
                if (!customElements.get('iconify-icon')) return ['(iconify-icon did not load)'];
                const box = document.createElement('div'); document.body.appendChild(box);
                box.innerHTML = names.map(n => `<iconify-icon noobserver icon="${n}"></iconify-icon>`).join('');
                await new Promise(r => setTimeout(r, 4000));
                return [...box.children].filter(e => !e.shadowRoot?.querySelector('svg')).map(e => e.getAttribute('icon'));
            }""", all_icons)
            for n in missing:
                err(f'icon "{n}" does not exist (check the exact name in the icon set)')
            pg.close()

        # Mermaid syntax of every diagram on the wireframe Diagrams page
        pg = b.new_page()
        pg.goto(files['wf'].resolve().as_uri(), wait_until='domcontentloaded')
        pg.wait_for_timeout(2500)
        bad = pg.evaluate("""async () => {
            if (!window.mermaid) return [['(all)', 'Mermaid did not load']];
            const out = [];
            for (const s of document.querySelectorAll('script.diagram')) {
                try { await mermaid.parse(s.textContent.trim()); } catch (e) { out.push([s.dataset.title, String(e.message || e).split('\\n')[0]]); }
            }
            return out;
        }""")
        for title, msg in bad:
            err(f'diagram "{title}": Mermaid syntax error — {msg}')
        pg.close()

        # Annotation visibility inside the mockup's frame mode
        uri = files['mk'].resolve().as_uri() + '?frame=1'
        for width, label, level in ((1440, 'desktop', err), (390, 'mobile', warn)):
            pg = b.new_page(viewport={'width': width, 'height': 900})
            pg.goto(uri, wait_until='domcontentloaded')
            pg.wait_for_timeout(2000)
            for sid, attrs in mk_sections.items():
                if label == 'desktop' and 'data-device="mobile"' in attrs:
                    continue
                pg.evaluate(f"showScreen('{sid}')")
                pg.wait_for_timeout(100)
                hidden = pg.evaluate(f"""() => [...document.querySelectorAll('[id="{sid}"] .anno')]
                    .filter(a => !a.closest('[data-state]:not(.show)'))
                    .filter(a => !a.dataset.device || a.dataset.device === '{label}')
                    .map(a => [a.textContent.trim(), a.getBoundingClientRect().width > 0 && getComputedStyle(a).visibility !== 'hidden'])
                    .filter(x => !x[1]).map(x => x[0])""")
                if hidden:
                    level(f'mockup "{sid}" ({label}): annotation marker(s) {hidden} not visible')
            pg.close()

        # Text contrast >= 4.5:1 on every mock screen in every theme (desktop width)
        pg = b.new_page(viewport={'width': 1440, 'height': 900})
        pg.goto(uri, wait_until='domcontentloaded')
        pg.wait_for_timeout(1500)
        themes = pg.evaluate("typeof themes === 'object' ? Object.keys(themes) : ['Default']")
        pg.close()
        for theme in themes:
            pg = b.new_page(viewport={'width': 1440, 'height': 900})
            pg.add_init_script(f"localStorage.setItem('mk-theme', {theme!r})")
            pg.goto(uri, wait_until='domcontentloaded')
            pg.wait_for_timeout(1500)
            for sid in mk_sections:
                pg.evaluate(f"showScreen('{sid}')")
                pg.wait_for_timeout(100)
                low = pg.evaluate(CONTRAST_JS, f'[id="{sid}"]')
                if low:
                    more = f' (+{len(low) - 3} more)' if len(low) > 3 else ''
                    err(f'mockup "{sid}" [{theme} theme]: text below 4.5:1 — {"; ".join(low[:3])}{more}')
            pg.close()
        b.close()


def report(n=None):
    for e in errors:
        print('ERROR', e)
    for w in warns:
        print('WARN ', w)
    print(f'\n{len(errors)} error(s), {len(warns)} warning(s)' + (f' — {n} screens in inventory' if n else ''))
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else '.'))
