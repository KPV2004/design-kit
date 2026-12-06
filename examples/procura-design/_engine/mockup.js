/* ============================================================
   Mockup engine — do not edit per project.
   Reads from mock.html:
     const tokens = {...}       color scales (same names/hex as design.md)
     const usageTokens = {...}  usage-token defaults (design.md §2.4, resolved hex)
     const themes  = {...}      theme variants (design.md §2.9): name → {token: hex} overrides
     const icons  = {...}       icon map (same as design.md §6)
     <main id="screens"> <section class="screen" id="<screen-id>:mock" data-title data-module data-device data-notes data-hint> ...
   Screen IDs end with ":mock" and pair with the wireframe screen of the same base id.
   The same file runs in two modes:
     shell  (default)   toolbar + device frame (iframe) + notes sidebar
     frame  (?frame=1)  the screens themselves, loaded inside the shell's iframe
   Global API used by screen markup: showScreen('id:mock'), openDialog('id'), closeDialog('id')
   Component kit: mk-* classes in mockup.css; the gallery below renders into #component-gallery.
   Keyboard behavior (frame mode) follows the WAI-ARIA patterns, wired by role — no per-screen JS:
     [role=tablist] > [role=tab]          ←/→/Home/End move + select; aria-controls panels are shown/hidden
     openDialog('id') on a .mk-scrim       focus moves in, Tab is trapped, Esc / closeDialog returns focus
     [aria-haspopup=menu][aria-controls]   Enter/Space/↓ opens, ↑/↓/Home/End move, Esc closes
     [role=switch]  ·  .mk-chip[aria-pressed]  (inside [data-select=single]: one at a time)
   ============================================================ */
(function () {
  'use strict';
  const FRAME = new URLSearchParams(location.search).has('frame');
  window.FRAME = FRAME;
  document.documentElement.classList.add(FRAME ? 'is-frame' : 'is-shell');   // set before first paint

  /* ---------- Theme engine — runs before paint in both modes.
     Colors are CSS variables (--c-<token> = "R G B"), so a theme is just a
     set of variable overrides. Dark keeps brand-700 (white text stays AA). ---------- */
  const hexCh = h => { const n = parseInt(h.slice(1), 16); return `${(n >> 16) & 255} ${(n >> 8) & 255} ${n & 255}`; };
  const THEMES = (typeof themes === 'object' && themes) || { Default: null };
  const TOKEN_KEYS = [];
  if (typeof tokens === 'object') for (const [n, sc] of Object.entries(tokens)) for (const k of Object.keys(sc)) TOKEN_KEYS.push(`${n}-${k}`);
  if (typeof usageTokens === 'object') TOKEN_KEYS.push(...Object.keys(usageTokens));
  function applyTokenMap(map) {
    for (const [t, v] of Object.entries(map || {})) {
      if (typeof v === 'string' && /^#[0-9a-fA-F]{6}$/.test(v)) document.documentElement.style.setProperty('--c-' + t, hexCh(v));
      else document.documentElement.style.removeProperty('--c-' + t);
    }
  }
  function applyTheme(name) {
    if (!(name in THEMES)) name = 'Default';
    // Defaults live in mock.html's static :root block (so design tools can edit them live);
    // a theme only writes its own overrides as inline variables. Default = clear all overrides.
    const clear = {};
    if (typeof tokens === 'object') for (const [n, sc] of Object.entries(tokens)) for (const k of Object.keys(sc)) clear[`${n}-${k}`] = null;
    if (typeof usageTokens === 'object') for (const t of Object.keys(usageTokens)) clear[t] = null;
    applyTokenMap(clear);
    if (THEMES[name]) applyTokenMap(THEMES[name]);
    // .theme-dark lets mk-* components swap 700-on-50 tints (below AA on dark surfaces) for body text
    const surf = (THEMES[name] || {})['bg-surface'] || (typeof usageTokens === 'object' && usageTokens['bg-surface']) || '#ffffff';
    const lin = c => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
    const [r, g, b] = hexCh(surf).split(' ').map(Number);
    document.documentElement.classList.toggle('theme-dark', 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b) < 0.2);
    try { localStorage.setItem('mk-theme', name); } catch {}
    return name;
  }
  function storedTheme() { try { const s = localStorage.getItem('mk-theme'); return s && s in THEMES ? s : 'Default'; } catch { return 'Default'; } }
  applyTheme(storedTheme());

  const SHELL = `<div id="shell">
  <div id="tb" class="sticky top-0 z-50">
    <div class="flex flex-wrap items-center gap-2 px-3 py-2">
      <button id="tb-toggle" aria-expanded="true" title="Collapse/expand toolbar">▾</button>
      <span class="font-semibold mr-1" id="app-title">[App] mockup</span>
      <div class="tb-body flex flex-wrap items-center gap-2">
        <button onclick="step(-1)" aria-label="Previous screen">◀</button>
        <select id="screen-select" aria-label="Select screen"></select>
        <button onclick="step(1)" aria-label="Next screen">▶</button>
        <span class="ml-2 text-muted">Viewport:</span>
        <button data-vp="desktop" aria-pressed="true">Desktop</button>
        <button data-vp="tablet" aria-pressed="false">Tablet</button>
        <button data-vp="mobile" aria-pressed="false">Mobile</button>
        <span class="ml-2 text-muted">State:</span>
        <select id="state-select" aria-label="Screen state">
          <option value="default">Default</option><option value="empty">Empty</option>
          <option value="loading">Loading</option><option value="error">Error</option>
        </select>
        <span class="ml-2 text-muted">Theme:</span>
        <select id="theme-select" aria-label="Mockup theme"></select>
        <span class="ml-2 w-px h-5 bg-neutral-300"></span>
        <button id="run-session" title="Run a usability session">Run session</button>
        <button id="proto-open" title="Open the prototype">Prototype</button>
        <button id="c-mode" aria-pressed="false" title="Comment mode (C)">Comments <span id="c-count">0</span></button>
        <button id="c-export" title="Export comments as markdown">Export</button>
        <button id="c-sheet-toggle" class="c-sheet-toggle" aria-pressed="false" aria-controls="c-panel">Comments <span id="c-count-m">0</span></button>
        <span id="c-hint" class="text-xs text-muted hidden">Comment mode on · Click a component to attach a comment · C toggles · Esc clears</span>
        <label class="ml-2 flex items-center gap-1 cursor-pointer"><input type="checkbox" id="anno-toggle" checked> Pins</label>
        <label class="flex items-center gap-1 cursor-pointer"><input type="checkbox" id="notes-toggle" checked> Notes</label>
      </div>
    </div>
  </div>
  <div id="proto-bar" hidden>
    <span class="proto-kicker">Prototype</span>
    <span id="proto-task" class="proto-task" aria-live="polite"></span>
    <span class="proto-spacer"></span>
    <button id="proto-exit" type="button">Exit</button>
    <kbd class="proto-esc">Esc</kbd>
  </div>
  <div id="proto-toast" class="proto-toast" role="status" aria-live="polite" hidden></div>
  <dialog id="proto-exit-dialog" class="proto-dialog">
    <h2>End this session?</h2>
    <p>The current task will be marked incomplete.</p>
    <div class="proto-dialog-actions"><button id="proto-keep" type="button">Keep testing</button><button id="proto-end" type="button">End session</button></div>
  </dialog>
  <section id="moderator" hidden>
    <h1>Usability session</h1>
    <p id="mod-status" class="mod-status" role="status">Open the participant window, then start a task.</p>
    <p id="mod-scenario" class="mod-scenario"></p>
    <label class="mod-field">Task <select id="mod-task"></select></label>
    <div class="mod-actions"><button id="mod-open" type="button">Open participant window</button><button id="mod-start" type="button">Start task</button></div>
    <div class="mod-metrics"><span>Clicks <b id="mod-clicks">0</b></span><span>Misclicks <b id="mod-misclicks">0</b></span><span>Path <b id="mod-path">-</b></span></div>
    <div class="mod-group" role="group" aria-label="Outcome"><button type="button" aria-pressed="false" data-outcome="pass">Pass</button><button type="button" aria-pressed="false" data-outcome="help">Pass with help</button><button type="button" aria-pressed="false" data-outcome="fail">Fail</button></div>
    <div class="mod-group" role="group" aria-label="SEQ"><span>SEQ</span><button type="button" aria-pressed="false" data-seq="1">1</button><button type="button" aria-pressed="false" data-seq="2">2</button><button type="button" aria-pressed="false" data-seq="3">3</button><button type="button" aria-pressed="false" data-seq="4">4</button><button type="button" aria-pressed="false" data-seq="5">5</button><button type="button" aria-pressed="false" data-seq="6">6</button><button type="button" aria-pressed="false" data-seq="7">7</button></div>
    <label class="mod-field">Notes <textarea id="mod-notes" rows="3" maxlength="2000"></textarea></label>
    <div class="mod-actions"><button id="mod-save" type="button">Save session</button><button id="mod-end" type="button">End session</button><button id="mod-new" type="button">New participant</button></div>
  </section>
  <div id="stage" class="vp-desktop">
    <div id="device"><iframe id="frame" title="Mockup screen"></iframe></div>
    <div id="c-warning" class="c-warning hidden" role="status"></div>
    <aside id="notes">
      <div id="c-panel" class="c-panel" aria-label="Comments">
        <div class="c-panel-head">
          <div class="c-panel-title"><h2>Comments</h2><span id="c-count-line" class="c-count" aria-live="polite"></span></div>
          <div class="c-mode-row"><p class="c-mode-line" data-feedback-mode data-mode="local" aria-live="polite">This browser only</p><button type="button" class="c-retry hidden" data-feedback-retry>Retry</button></div>
          <p class="c-identity hidden" id="c-identity"></p>
          <div class="c-filters" role="group" aria-label="Comment filter">
            <button type="button" data-mcf="open" aria-pressed="true">Open</button>
            <button type="button" data-mcf="done" aria-pressed="false">Done</button>
            <button type="button" data-mcf="all" aria-pressed="false">All</button>
          </div>
          <p id="c-missing" class="c-missing hidden"></p>
          <p class="text-xs text-muted">Comment mode: click a component to add a comment · Tab to pick with the keyboard</p>
        </div>
        <div id="c-list" class="c-list"></div>
        <div class="c-panel-foot">
          <button type="button" id="c-import" class="c-import hidden" data-feedback-import>Import browser comments (0)</button>
          <div id="c-import-confirm" class="c-import-confirm hidden"></div>
          <p id="c-foot-status" class="c-foot-status hidden" role="status"></p>
        </div>
      </div>
      <details class="n-notes">
        <summary>Notes</summary>
        <h2 id="n-title" class="font-semibold text-base"></h2>
        <p id="n-meta" class="text-zinc-500 text-xs mb-3"></p>
        <div id="n-list" class="space-y-2"></div>
        <div id="n-hint" class="mt-4 hidden"><p class="font-medium text-xs text-muted mb-1">How to try this screen</p><p class="text-xs bg-page rounded p-2"></p></div>
      </details>
    </aside>
  </div>
</div>
<dialog id="c-export-dialog" class="rounded-lg p-0 w-[min(720px,95vw)]">
  <div class="p-5 space-y-3">
    <h2 class="font-semibold text-lg">Export comments</h2>
    <textarea id="c-export-text" class="w-full h-80 border rounded p-2 font-mono text-xs" readonly></textarea>
    <div class="flex flex-wrap gap-2 justify-end">
      <button id="c-clear-done" class="border rounded px-3 py-1.5">Clear done items</button>
      <button id="c-download" class="border rounded px-3 py-1.5">Download .md</button>
      <button id="c-copy" class="bg-neutral-800 text-white rounded px-3 py-1.5">Copy text</button>
      <button id="c-close-export" class="border rounded px-3 py-1.5">Close</button>
    </div>
  </div>
</dialog>`;

  document.addEventListener('DOMContentLoaded', () => {
    if (!FRAME) document.body.insertAdjacentHTML('afterbegin', SHELL);
    if (!FRAME) {
      const name = (document.title.split('—')[0] || '').trim();
      const el = document.getElementById('app-title');
      if (el && name) el.textContent = name + ' mockup';
    }
    document.body.classList.add('font-sans');

  const screens = [...document.querySelectorAll('#screens > .screen')];
  const ids = screens.map(s => s.id);
  const byId = id => screens.find(s => s.id === id);
  const firstId = () => {
    const raw = decodeURIComponent(location.hash.slice(1));
    const entry = screens.find(s => s.hasAttribute('data-entry'));
    if (!raw) return entry ? entry.id : ids[0];
    const hit = ids.find(id => id === raw || id.replace(/:mock$/, '') === raw);
    return hit || (entry ? entry.id : ids[0]);
  };
  // On file:// the origin is opaque ("null"), so '*' is the only target; over http(s) pin both
  // the target origin and the event source to this page and its own iframe.
  const FILE = location.protocol === 'file:';
  const TARGET = FILE ? '*' : location.origin;
  const SAFE_ID = /^[A-Za-z0-9_-]+$/;
  const cardFor = id => SAFE_ID.test(String(id)) ? document.querySelector(`[data-mcid="${id}"]`) : null;

    // Component gallery — every mk-* component with copyable markup. Icons come from the project's
    // `icons` map (add/edit/delete/search/retry/empty) so the gallery never introduces a second set.
    function renderComponentGallery() {
      const wrap = document.getElementById('component-gallery'); if (!wrap) return;
      const ic = (k, w = 20) => icons[k] ? `<iconify-icon icon="${icons[k]}" width="${w}" aria-hidden="true"></iconify-icon>` : '';
      const G = [
        ['Buttons', [
          ['Variants', `<div class="flex flex-wrap gap-2">
  <button class="mk-btn mk-btn-primary">${ic('add')}New order</button>
  <button class="mk-btn mk-btn-secondary">Cancel</button>
  <button class="mk-btn mk-btn-ghost">View all</button>
  <button class="mk-btn mk-btn-danger">${ic('delete')}Delete</button>
</div>`],
          ['Sizes & states', `<div class="flex flex-wrap items-center gap-2">
  <button class="mk-btn mk-btn-primary mk-btn-sm">Small</button>
  <button class="mk-btn mk-btn-primary mk-btn-lg">Large</button>
  <button class="mk-btn mk-btn-primary" disabled>Disabled</button>
  <button class="mk-btn mk-btn-primary" aria-busy="true">Saving…</button>
  <button class="mk-btn mk-btn-secondary mk-btn-icon" aria-label="Edit" title="Edit">${ic('edit')}</button>
</div>`],
        ]],
        ['Form fields', [
          ['Text field', `<div class="mk-field">
  <label for="g-sup" class="mk-label mk-req">Supplier</label>
  <input id="g-sup" class="mk-input" value="Siam Steel Co., Ltd." aria-describedby="g-sup-h">
  <p id="g-sup-h" class="mk-help">As shown on the tax invoice</p>
</div>`],
          ['Error & disabled', `<div class="grid sm:grid-cols-2 gap-4">
  <div class="mk-field">
    <label for="g-amt" class="mk-label mk-req">Amount (THB)</label>
    <input id="g-amt" class="mk-input" value="0" aria-invalid="true" aria-describedby="g-amt-e">
    <p id="g-amt-e" class="mk-error">Enter an amount above 0</p>
  </div>
  <div class="mk-field">
    <label for="g-no" class="mk-label">PO no.</label>
    <input id="g-no" class="mk-input" value="Generated on save" disabled>
  </div>
</div>`],
          ['Select & textarea', `<div class="grid sm:grid-cols-2 gap-4">
  <div class="mk-field"><label for="g-st" class="mk-label">Status</label>
    <select id="g-st" class="mk-select"><option>All statuses</option><option>Pending approval</option></select></div>
  <div class="mk-field"><label for="g-nt" class="mk-label">Notes</label>
    <textarea id="g-nt" class="mk-textarea" placeholder="Delivery instructions"></textarea></div>
</div>`],
          ['Choice controls', `<div class="flex flex-wrap gap-4 items-center">
  <label class="mk-check"><input type="checkbox" checked> Send copy to supplier</label>
  <label class="mk-radio"><input type="radio" name="g-r" checked> Net 30</label>
  <label class="mk-radio"><input type="radio" name="g-r"> Net 60</label>
  <button class="mk-switch" role="switch" aria-checked="true">Email alerts</button>
</div>`],
          ['Filter chips', `<div class="flex flex-wrap gap-2" role="group" aria-label="Filter by status" data-select="single">
  <button class="mk-chip" aria-pressed="true">Pending</button>
  <button class="mk-chip" aria-pressed="false">Approved</button>
  <button class="mk-chip" aria-pressed="false">Rejected</button>
</div>`],
        ]],
        ['Data display', [
          ['Table', `<div class="mk-card p-0 overflow-x-auto">
<table class="mk-table">
  <thead><tr><th>PO no.</th><th>Supplier</th><th class="num">Amount (THB)</th><th>Status</th></tr></thead>
  <tbody>
    <tr aria-selected="true"><td class="tabular-nums">PO-2611-0042</td><td>Siam Steel Co., Ltd.</td><td class="num">128,450.00</td><td><span class="mk-badge mk-badge-warning">Pending approval</span></td></tr>
    <tr><td class="tabular-nums">PO-2611-0041</td><td>Bangkok Office Supplies (Head Office)</td><td class="num">9,900.00</td><td><span class="mk-badge mk-badge-success">Approved</span></td></tr>
  </tbody>
</table></div>`],
          ['Badges', `<div class="flex flex-wrap gap-2">
  <span class="mk-badge">Draft</span><span class="mk-badge mk-badge-info">Posted</span>
  <span class="mk-badge mk-badge-success">Approved</span><span class="mk-badge mk-badge-warning">Pending approval</span>
  <span class="mk-badge mk-badge-danger">Rejected</span>
</div>`],
          ['Stats, avatar, progress', `<div class="grid sm:grid-cols-3 gap-3 items-center">
  <div class="mk-stat"><span class="text-sm text-muted">Open POs</span><b>128</b></div>
  <div class="flex items-center gap-2"><span class="mk-avatar">SK</span><span class="text-sm">Somchai K.</span></div>
  <div class="mk-progress" role="progressbar" aria-valuenow="60" aria-valuemin="0" aria-valuemax="100" aria-label="Budget used"><i style="width:60%"></i></div>
</div>`],
        ]],
        ['Navigation', [
          ['Side nav', `<nav class="w-56 space-y-1" aria-label="Main">
  <a href="#" class="mk-nav-item" aria-current="page">Purchase orders</a>
  <a href="#" class="mk-nav-item">Suppliers</a>
  <a href="#" class="mk-nav-item">Reports</a>
</nav>`],
          ['Tabs (← → to move)', `<div class="mk-tabs" role="tablist" aria-label="Order sections">
  <button class="mk-tab" role="tab" id="g-tab-1" aria-controls="g-panel-1" aria-selected="true">Details</button>
  <button class="mk-tab" role="tab" id="g-tab-2" aria-controls="g-panel-2" aria-selected="false">Line items (4)</button>
  <button class="mk-tab" role="tab" id="g-tab-3" aria-controls="g-panel-3" aria-selected="false">History</button>
</div>
<div role="tabpanel" id="g-panel-1" aria-labelledby="g-tab-1" class="text-sm text-muted pt-3">Supplier, cost center and delivery date</div>
<div role="tabpanel" id="g-panel-2" aria-labelledby="g-tab-2" class="text-sm text-muted pt-3">4 items · 128,450.00 THB</div>
<div role="tabpanel" id="g-panel-3" aria-labelledby="g-tab-3" class="text-sm text-muted pt-3">Submitted 21/11/2026 by Somchai K.</div>`],
          ['Breadcrumb & pagination', `<div class="space-y-3">
  <nav class="mk-breadcrumb" aria-label="Breadcrumb"><a href="#">Purchasing</a><a href="#">Purchase orders</a><span aria-current="page">PO-2611-0042</span></nav>
  <nav class="mk-pagination" aria-label="Pagination">
    <button class="mk-page" disabled aria-label="Previous page">‹</button><button class="mk-page" aria-current="page">1</button>
    <button class="mk-page">2</button><button class="mk-page">3</button><button class="mk-page" aria-label="Next page">›</button>
    <span class="text-muted ml-2">1–50 of 12,431</span>
  </nav>
</div>`],
        ]],
        ['Overlays & feedback', [
          ['Confirm dialog (Esc closes)', `<button class="mk-btn mk-btn-danger" onclick="openDialog('g-dlg-wrap')">${ic('delete')}Delete order</button>
<div class="mk-inline-host relative h-64">
<div class="mk-scrim mk-inline" id="g-dlg-wrap">
  <div class="mk-modal" role="dialog" aria-modal="true" aria-labelledby="g-dlg">
    <h2 id="g-dlg" class="text-lg font-semibold mb-2">Delete PO-2611-0042?</h2>
    <p class="text-sm text-muted mb-5">The order and its 4 line items are removed. This can't be undone.</p>
    <div class="flex justify-end gap-2"><button class="mk-btn mk-btn-secondary" onclick="closeDialog('g-dlg-wrap')">Cancel</button><button class="mk-btn mk-btn-danger" onclick="closeDialog('g-dlg-wrap')">Delete order</button></div>
  </div>
</div></div>`],
          ['Alerts', `<div class="space-y-2">
  <div class="mk-alert" role="status">Approval limit is 500,000 THB per order</div>
  <div class="mk-alert mk-alert-success" role="status">PO-2611-0042 approved</div>
  <div class="mk-alert mk-alert-warning" role="status">Supplier tax ID expires on 31/12/2026</div>
  <div class="mk-alert mk-alert-danger" role="alert"><span class="flex-1">Couldn't load orders — check your connection</span><button class="underline inline-flex items-center gap-1">${ic('retry', 16)}Retry</button></div>
</div>`],
          ['Menu (↑ ↓ Esc), toast, tooltip', `<div class="flex flex-wrap items-start gap-6">
  <div class="relative">
    <button class="mk-btn mk-btn-secondary" aria-haspopup="menu" aria-controls="g-menu">Actions</button>
    <div class="mk-menu absolute mt-1 z-10" role="menu" id="g-menu">
      <button class="mk-menu-item" role="menuitem" tabindex="-1">${ic('edit', 16)}Edit</button>
      <button class="mk-menu-item mk-danger" role="menuitem" tabindex="-1">${ic('delete', 16)}Delete</button>
    </div>
  </div>
  <div class="mk-toast" role="status">Order saved <button class="underline">Undo</button></div>
  <span class="mk-tooltip" role="tooltip">Export to Excel</span>
</div>`],
        ]],
        ['States', [
          ['Loading', `<div class="mk-card space-y-3" aria-busy="true" aria-label="Loading orders">
  <div class="mk-skeleton w-1/3"></div><div class="mk-skeleton"></div><div class="mk-skeleton w-5/6"></div>
</div>`],
          ['Empty', `<div class="mk-card mk-empty">
  <span class="text-neutral-400">${ic('empty', 48)}</span>
  <p class="font-medium">No purchase orders yet</p>
  <p class="text-sm text-muted mb-2">Create your first order to start tracking spend</p>
  <button class="mk-btn mk-btn-primary">${ic('add')}New order</button>
</div>`],
        ]],
      ];
      const esc = t => t.replace(/&/g, '&amp;').replace(/</g, '&lt;');
      // Copy shows icon keys' real names, so pasted markup still passes verify's icon-map check.
      wrap.innerHTML = G.map(([g, items], gi) => `<section class="space-y-3"><h3 class="font-semibold">${g}</h3>
        <div class="grid lg:grid-cols-2 gap-4">${items.map(([name, html], k) => `<div class="mk-card space-y-3">
          <div class="flex items-center"><span class="text-sm font-medium">${name}</span>
            <button class="mk-btn mk-btn-ghost mk-btn-sm ml-auto" data-copy="cg-${gi}-${k}">Copy</button></div>
          <div>${html}</div><pre id="cg-${gi}-${k}">${esc(html)}</pre></div>`).join('')}</div></section>`).join('');
      wrap.addEventListener('click', async e => {
        const b = e.target.closest('[data-copy]'); if (!b) return;
        const text = document.getElementById(b.dataset.copy).textContent;
        try { await navigator.clipboard.writeText(text); } catch {}
        b.textContent = 'Copied'; setTimeout(() => b.textContent = 'Copy', 1500);
      });
    }

  if (FRAME) {
    /* ---------- Frame mode: the actual screens ---------- */
    let curState = 'default';
    function applyState(st) {
      curState = st;
      const scr = document.querySelector('.screen.active'); if (!scr) return;
      const variants = scr.querySelectorAll('[data-state]');
      if (variants.length) {
        const has = [...variants].some(v => v.dataset.state === st);
        variants.forEach(v => v.classList.toggle('show', v.dataset.state === (has ? st : 'default')));
      }
      // Visibility changed, so the shell's missing list must be recomputed.
      requestAnimationFrame(renderPins);
    }
    window.showScreen = function (id) {
      if (!byId(id)) return;
      screens.forEach(s => s.classList.toggle('active', s.id === id));
      applyState(curState);
      window.scrollTo(0, 0);
      if (location.hash !== '#' + id) history.replaceState(null, '', '#' + id);
      parent.postMessage({ type: 'screen', id }, TARGET);
    };
    window.addEventListener('message', e => {
      if (e.source !== window.parent || (!FILE && e.origin !== location.origin)) return;
      const d = e.data || {};
      if (d.type === 'go') showScreen(d.id);
      if (d.type === 'state') applyState(d.value);
      if (d.type === 'anno') document.body.classList.toggle('hide-anno', !d.value);
      if (d.type === 'prototype') document.body.classList.toggle('prototype', Boolean(d.value));
      if (d.type === 'theme') applyTheme(d.value);
      // live --c-* values (channels string) mirrored from the shell — realtime theme/design edits
      if (d.type === 'theme-vars' && d.map) for (const [t, v] of Object.entries(d.map)) document.documentElement.style.setProperty('--c-' + t, v);
    });
    window.addEventListener('hashchange', () => showScreen(location.hash.slice(1)));

    /* ---------- Component comments inside the frame ---------- */
    const STABLE = /^(wf-|mk-)/;
    const RUNTIME_CLASS = /^(pick|wf-pick|mk-pick|comp-hover|wf-comp-hover|mk-comp-hover)$/;
    const stableClass = c => STABLE.test(c) && !RUNTIME_CLASS.test(c);
    const runtimeData = n => n === 'data-wf-tab' || n === 'data-mk-tab';
    let commentMode = false, pins = [], selectedIds = new Set(), hoverIds = new Set();
    const active = () => document.querySelector('.screen.active');
    function selectorFor(el, root) {
      const parts = []; let node = el;
      while (node && node !== root && node.nodeType === 1 && parts.length < 6) {
        let part = node.tagName.toLowerCase();
        const cls = [...node.classList].filter(stableClass);
        if (cls.length) part += '.' + cls.map(c => CSS.escape(c)).join('.');
        else if (node.id) part = '#' + CSS.escape(node.id);
        parts.unshift(part); node = node.parentElement;
      }
      return parts.join(' > ');
    }
    /** A component's name comes from its field, never from typed or sample text. */
    // Read only the designer's words: pins, annotation badges and other engine chrome inside a
    // label must not leak into the comment ("Username 1" -> "Username").
    const LABEL_STRIP = '.anno, .pin, .pin-tag, .mk-pin, .mk-pin-layer, [data-cid], [data-mcid], [data-engine], [aria-hidden="true"]';
    function labelText(node) {
      if (!node) return '';
      const copy = node.cloneNode(true);
      copy.querySelectorAll(LABEL_STRIP).forEach(n => n.remove());
      return (copy.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60);
    }

    function fieldLabel(el) {
      const doc = el.ownerDocument || document;
      const clean = s => (s || '').replace(/\s+/g, ' ').trim().slice(0, 60);
      const aria = clean(el.getAttribute('aria-label'));
      if (aria) return aria;
      const refs = (el.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean);
      if (refs.length) {
        const text = clean(refs.map(id => labelText(doc.getElementById(id))).join(' '));
        if (text) return text;
      }
      if (el.id) {
        const lab = doc.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (lab) { const t = labelText(lab); if (t) return t; }
      }
      const wrap = el.closest('label');
      if (wrap) { const t = labelText(wrap); if (t) return t; }
      const ph = clean(el.getAttribute('placeholder'));
      if (ph) return ph;
      let scope = el;
      for (let i = 0; scope && i < 4; i++, scope = scope.parentElement) {
        const lab = scope.parentElement?.querySelector(':scope > .wf-label, :scope > .mk-label');
        if (lab) { const t = labelText(lab); if (t) return t; }
      }
      return '';
    }
    // Buttons, links and headings are named by the text the user sees; form fields are not
    // (their visible text may be a typed value or sample data).
    const VISIBLE_TEXT_SEL = 'button, a, [role="button"], [role="link"], h1, h2, h3, h4, h5, h6, [role="heading"], .wf-h1, .wf-h2, .wf-h3';
    function componentLabel(el) {
      const clean = s => (s || '').replace(/\s+/g, ' ').trim().slice(0, 60);
      if (el.matches?.(VISIBLE_TEXT_SEL)) {
        const text = labelText(el);
        if (text) return text;
        return clean(el.getAttribute('aria-label'));
      }
      return fieldLabel(el);
    }


    function componentOf(el, root) {
      if (!el || el === root) return null;
      const data = {};
      for (const a of el.attributes) if (a.name.startsWith('data-') && !a.name.startsWith('data-c') && a.name !== 'data-state' && !runtimeData(a.name)) data[a.name] = a.value;
      const classes = [...el.classList].filter(stableClass).sort();
      return {
        tag: el.tagName.toLowerCase(),
        id: el.id || null,
        classes,
        data,
        label: componentLabel(el),
        selector: selectorFor(el, root),
      };
    }
    /** Same rule as the wireframe engine: id, unique data-*, unique class, then the CSS path.
        The label only disambiguates duplicates; a gone id/data means missing. */
    function resolveComponent(comp, root) {
      if (!comp || !root) return null;
      const labelMatches = el => {
        const label = (comp.label || '').trim();
        if (!label) return false;
        try { return componentLabel(el).startsWith(label.slice(0, 24)); } catch { return false; }
      };
      if (comp.id) return root.querySelector('#' + CSS.escape(comp.id)) || null;
      const entries = Object.entries(comp.data || {});
      if (entries.length) {
        const candidates = [...root.querySelectorAll(comp.tag || '*')].filter(el => entries.every(([k, v]) => el.getAttribute(k) === v));
        if (candidates.length === 1) return candidates[0];
        const named = candidates.filter(labelMatches);
        return named.length === 1 ? named[0] : null;
      }
      if (comp.classes && comp.classes.length) {
        const list = [...root.querySelectorAll((comp.tag || '*') + '.' + comp.classes.map(c => CSS.escape(c)).join('.'))];
        if (list.length === 1) return list[0];
        const named = list.filter(labelMatches);
        if (named.length === 1) return named[0];
        // Duplicated classes and no label match: fall through to the saved CSS path.
      }
      if (comp.selector) { try { return root.querySelector(comp.selector) || null; } catch { return null; } }
      return null;
    }
    const compName = comp => comp.classes && comp.classes.length ? comp.classes.join('.') : comp.tag;
    const chip = comp => !comp ? '' : `${compName(comp)}${comp.label && comp.label !== compName(comp) ? ' · ' + comp.label : ''}`;

    function pinLayer() {
      const screen = active(); if (!screen) return null;
      let layer = screen.querySelector(':scope > .mk-pin-layer');
      if (!layer) {
        layer = document.createElement('div');
        layer.className = 'mk-pin-layer';
        layer.style.cssText = 'position:absolute;inset:0;pointer-events:none;z-index:40';
        if (getComputedStyle(screen).position === 'static') screen.style.position = 'relative';
        screen.appendChild(layer);
      }
      return layer;
    }
    function paintMarks() {
      const layer = document.querySelector('.screen.active .mk-pin-layer'); if (!layer) return;
      layer.querySelectorAll('.mk-outline, .mk-dot').forEach(m => {
        const ids = (m.dataset.ids || '').split(',').filter(Boolean);
        m.classList.toggle('sel', ids.some(id => selectedIds.has(id)));
        m.classList.toggle('hot', ids.some(id => hoverIds.has(id)));
      });
    }
    /** One dashed outline per component; dots for legacy coordinate-only comments. */
    function renderPins() {
      const screen = active(); if (!screen) return;
      const layer = pinLayer(); layer.innerHTML = '';
      const missingIds = [];
      const mine = pins.filter(p => p.screen === screen.id);
      const groups = new Map();
      mine.forEach((p, i) => {
        if (!p.component) {
          const dot = document.createElement('button');
          dot.type = 'button';
          dot.className = 'mk-dot' + (p.done ? ' done' : '') + (selectedIds.has(p.id) ? ' sel' : '');
          dot.dataset.ids = p.id;
          dot.style.left = (p.x ?? 50) + '%'; dot.style.top = (p.y ?? 50) + '%';
          dot.title = `Comment ${i + 1} — no component · old pin position`;
          dot.setAttribute('aria-label', dot.title);
          dot.onclick = e => { e.stopPropagation(); parent.postMessage({ type: 'comment-group', ids: [p.id] }, TARGET); };
          layer.appendChild(dot);
          return;
        }
        const el = resolveComponent(p.component, screen);
        const r = el && el.getBoundingClientRect();
        if (!el || r.width === 0 || r.height === 0) { missingIds.push(p.id); return; }
        if (!groups.has(el)) groups.set(el, { el, pins: [], done: true });
        const g = groups.get(el); g.pins.push({ ...p, n: i + 1 }); g.done = g.done && p.done;
      });
      groups.forEach(g => {
        const sr = screen.getBoundingClientRect(), r = g.el.getBoundingClientRect();
        if (!sr.width || !sr.height || !r.width || !r.height) return;
        // px inside the screen's padding box, divided by any zoom, so the outline fits the component exactly
        const k = sr.width / (screen.offsetWidth || sr.width);
        const o = document.createElement('button');
        o.type = 'button';
        const ids = g.pins.map(p => p.id);
        o.className = 'mk-outline ' + (g.done ? 'done' : 'open') +
          (ids.some(id => selectedIds.has(id)) ? ' sel' : '') +
          (ids.some(id => hoverIds.has(id)) ? ' hot' : '');
        o.dataset.ids = ids.join(',');
        o.setAttribute('tabindex', '0');
        o.style.left = ((r.left - sr.left) / k - screen.clientLeft + screen.scrollLeft) + 'px';
        o.style.top = ((r.top - sr.top) / k - screen.clientTop + screen.scrollTop) + 'px';
        o.style.width = (r.width / k) + 'px';
        o.style.height = (r.height / k) + 'px';
        const nums = g.pins.map(p => p.n).join(', ');
        o.title = `Comment${ids.length > 1 ? 's' : ''} ${nums}${g.pins[0].component ? ' on ' + chip(g.pins[0].component) : ''}`;
        o.setAttribute('aria-label', o.title);
        o.onclick = e => {
          e.stopPropagation();
          if (commentMode) {
            const er = g.el.getBoundingClientRect();
            parent.postMessage({
              type: 'comment-add', screen: screen.id, component: componentOf(g.el, screen),
              x: +(((er.left + er.width / 2) - sr.left) / sr.width * 100).toFixed(1),
              y: +(((er.top + er.height / 2) - sr.top) / sr.height * 100).toFixed(1),
            }, TARGET);
          } else parent.postMessage({ type: 'comment-group', ids }, TARGET);
        };
        layer.appendChild(o);
      });
      // The shell cannot read this frame's DOM (file:// iframes are cross-origin), so the
      // authoritative missing list comes from here, where the rendered elements are.
      parent.postMessage({ type: 'pins-missing', ids: missingIds }, TARGET);
    }
    document.addEventListener('mousemove', e => {
      if (!commentMode) return;
      const screen = active(); if (!screen) return;
      screen.querySelectorAll('.mk-comp-hover').forEach(el => el.classList.remove('mk-comp-hover'));
      const t = e.target;
      if (t && t !== screen && !t.closest('.mk-outline, .mk-dot')) t.classList.add('mk-comp-hover');
    }, true);
    document.addEventListener('click', e => {
      if (!commentMode) return;
      const screen = active(); if (!screen) return;
      if (e.target.closest('.mk-outline, .mk-dot')) return;
      e.preventDefault(); e.stopPropagation();
      const sr = screen.getBoundingClientRect();
      const comp = componentOf(e.target, screen);
      screen.querySelectorAll('.mk-comp-hover').forEach(el => el.classList.remove('mk-comp-hover'));
      parent.postMessage({
        type: 'comment-add', screen: screen.id, component: comp,
        x: +(((e.clientX - sr.left) / sr.width) * 100).toFixed(1),
        y: +(((e.clientY - sr.top) / sr.height) * 100).toFixed(1),
      }, TARGET);
    }, true);
    window.addEventListener('message', e => {
      if (e.source !== window.parent || (!FILE && e.origin !== location.origin)) return;
      const d = e.data || {};
      if (d.type === 'comment-mode') {
        commentMode = Boolean(d.value);
        document.body.classList.toggle('is-commenting', commentMode);
        if (!commentMode) clearPick();
      }
      if (d.type === 'pins') { pins = d.list || []; renderPins(); renderPick(); }
      if (d.type === 'select') { selectedIds = new Set(d.ids || []); paintMarks(); }
      if (d.type === 'highlight') { hoverIds = new Set(d.ids || []); paintMarks(); }
      if (d.type === 'reveal') {
        const id = (d.ids || [])[0];
        [...document.querySelectorAll('.screen.active .mk-outline, .screen.active .mk-dot')]
          .find(m => (m.dataset.ids || '').split(',').includes(id))?.scrollIntoView({ block: 'center' });
      }
      if (d.type === 'pick-move') movePick(d.dir || 1);
      if (d.type === 'pick-enter' && pickEl) commentOn(pickEl);
    });
    const _showScreen = window.showScreen;
    window.showScreen = function (id) { _showScreen(id); clearPick(); requestAnimationFrame(renderPins); };
    window.addEventListener('resize', () => renderPins());
    // Redraw once fonts and images settle so the first outlines are measured on the final layout.
    if (document.fonts?.ready) document.fonts.ready.then(() => requestAnimationFrame(renderPins));
    window.addEventListener('load', () => requestAnimationFrame(renderPins));
    // A component can become hidden without any click (a state variant, a style edit): re-evaluate
    // pins after class/style changes so the shell's missing counter follows the page.
    let pinRaf = 0;
    const schedulePins = () => { if (pinRaf) return; pinRaf = requestAnimationFrame(() => { pinRaf = 0; renderPins(); }); };
    new MutationObserver(list => {
      if (list.some(m => !(m.target instanceof Element) || !m.target.closest('.mk-pin-layer'))) schedulePins();
    }).observe(document.body, { attributes: true, attributeFilter: ['style', 'class', 'hidden'], subtree: true });

    /* Keyboard pick: Tab walks the commentable components and Enter attaches a comment,
       matching the hint in the shell. */
    let pickEl = null;
    function pickable() {
      const screen = active(); if (!screen) return [];
      return [...screen.querySelectorAll('*')].filter(el => {
        if (el === screen || el.closest('.mk-outline, .mk-dot') || el.matches('script,style,template')) return false;
        const stable = [...el.classList].some(c => STABLE.test(c));
        const data = [...el.attributes].some(a => a.name.startsWith('data-') && !a.name.startsWith('data-c') && a.name !== 'data-state');
        if (!el.id && !stable && !data) return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
      });
    }
    function clearPick() {
      if (!pickEl) return;
      if (pickEl.hasAttribute('data-mk-tab')) {
        const prev = pickEl.getAttribute('data-mk-tab');
        if (prev === '') pickEl.removeAttribute('tabindex');
        else pickEl.setAttribute('tabindex', prev);
        pickEl.removeAttribute('data-mk-tab');
      }
      pickEl.classList.remove('mk-pick');
      pickEl = null;
    }
    function setPick(el) {
      if (pickEl === el) return;
      clearPick();
      pickEl = el;
      if (!el.hasAttribute('data-mk-tab')) {
        el.setAttribute('data-mk-tab', el.getAttribute('tabindex') ?? '');
        el.setAttribute('tabindex', '-1');
      }
      el.classList.add('mk-pick');
      el.focus({ preventScroll: true });
      el.scrollIntoView({ block: 'center', inline: 'center' });
      renderPick();
    }
    function movePick(dir) {
      const list = pickable(); if (!list.length) return;
      let i = list.indexOf(pickEl);
      i = i < 0 ? (dir > 0 ? 0 : list.length - 1) : (i + dir + list.length) % list.length;
      setPick(list[i]);
    }
    function renderPick() { if (pickEl && !pickEl.isConnected) clearPick(); }
    function commentOn(el) {
      const screen = active(); if (!screen) return;
      const sr = screen.getBoundingClientRect(), er = el.getBoundingClientRect();
      parent.postMessage({
        type: 'comment-add', screen: screen.id, component: componentOf(el, screen),
        x: +(((er.left + er.width / 2) - sr.left) / sr.width * 100).toFixed(1),
        y: +(((er.top + er.height / 2) - sr.top) / sr.height * 100).toFixed(1),
      }, '*');
    }

    /* ---------- data-goto (3.3): prototype navigation without inline JS ---------- */
    const FOCUSABLE_DESC = 'a[href],button,input,select,textarea,[tabindex]';
    function initGoto(root) {
      const scope = root && root.querySelectorAll ? root : document;
      const list = [];
      if (root && root.matches && root.matches('[data-goto]')) list.push(root);
      scope.querySelectorAll('[data-goto]').forEach(el => list.push(el));
      for (const el of list) {
        if (el.tagName === 'FORM') continue; // forms navigate on submit
        const focusable = el.matches(FOCUSABLE_DESC) || el.querySelector(FOCUSABLE_DESC);
        if (!focusable) {
          if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '0');
          if (!el.getAttribute('role') && !['TR', 'LI', 'SECTION', 'TABLE', 'TBODY', 'THEAD'].includes(el.tagName)) {
            el.setAttribute('role', 'link');
          }
        }
      }
    }
    function postGoto(el) {
      const value = el.getAttribute('data-goto');
      const state = el.getAttribute('data-goto-state');
      if (!value) return; // verify error; runtime does nothing
      if (value === 'none') { parent.postMessage({ type: 'goto-none' }, TARGET); return; }
      parent.postMessage({ type: 'goto', id: value, state: state || null }, TARGET);
    }
    function setupGoto() {
      initGoto(document);
      document.addEventListener('click', e => {
        if (commentMode) return; // comment mode owns clicks
        const el = e.target.closest && e.target.closest('[data-goto]');
        if (!el || el.tagName === 'FORM') return;
        const interactive = e.target.closest('a[href],button,input,select,textarea,[role="button"],[role="link"]');
        if (interactive && interactive !== el && el.contains(interactive)) return; // let the inner control act
        e.preventDefault(); e.stopPropagation();
        postGoto(el);
      }, true);
      document.addEventListener('submit', e => {
        const form = e.target.closest && e.target.closest('form[data-goto]');
        if (!form) return;
        e.preventDefault(); e.stopPropagation();
        postGoto(form);
      }, true);
      document.addEventListener('keydown', e => {
        if (e.key !== 'Enter' || commentMode) return;
        const el = e.target.closest && e.target.closest('[data-goto]');
        if (!el || el.tagName === 'FORM') return;
        // Native controls already turn Enter/Space into a click; only the fallback needs this.
        if (el.matches('a[href],button,input,select,textarea')) return;
        const interactive = e.target.closest('a[href],button,input,select,textarea,[role="button"],[role="link"]');
        if (interactive && interactive !== el && el.contains(interactive)) return; // inner control acts
        if (e.target.matches('input,textarea,select,[contenteditable="true"]') && e.target !== el) return;
        e.preventDefault(); e.stopPropagation();
        postGoto(el);
      }, true);
      document.addEventListener('click', e => {
        if (!document.body.classList.contains('prototype')) return;
        const control = !!e.target.closest('a[href],button,input,select,textarea,[data-goto],[role="button"],[role="link"],[data-task-success]');
        parent.postMessage({ type: 'runner-click', control }, TARGET);
        const success = e.target.closest('[data-task-success]');
        if (success) parent.postMessage({ type: 'task-success', marker: success.getAttribute('data-task-success') }, TARGET);
      }, true);
      document.addEventListener('keydown', e => {
        if (e.key !== 'Enter' || !document.body.classList.contains('prototype')) return;
        const success = e.target.closest('[data-task-success]');
        if (!success || success.matches('a[href],button,input,select,textarea')) return;
        e.preventDefault();
        parent.postMessage({ type: 'task-success', marker: success.getAttribute('data-task-success') }, TARGET);
      }, true);
      document.addEventListener('keydown', e => {
        if (e.key !== 'Escape') return;
        if (document.querySelector('.screen.active dialog[open], .screen.active .mk-scrim:not(.hidden), .screen.active .mk-menu:not([hidden])')) return;
        parent.postMessage({ type: 'exit-request' }, TARGET);
      }, true);
      // Content injected later (tests, generated screens) gets the same focus/role treatment.
      new MutationObserver(list => list.forEach(m => m.addedNodes.forEach(n => { if (n.nodeType === 1) initGoto(n); })))
        .observe(document.body, { childList: true, subtree: true });
    }

    /* ---------- Keyboard & ARIA behavior (WAI-ARIA authoring patterns) ---------- */
    const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';
    const visible = el => !!(el && el.offsetParent !== null);
    // Tabs: roving tabindex, selection follows focus
    function selectTab(tab, focus) {
      const list = tab.closest('[role="tablist"]'); if (!list) return;
      list.querySelectorAll('[role="tab"]').forEach(t => {
        const on = t === tab;
        t.setAttribute('aria-selected', String(on)); t.tabIndex = on ? 0 : -1;
        const panel = t.getAttribute('aria-controls') && document.getElementById(t.getAttribute('aria-controls'));
        if (panel) panel.hidden = !on;
      });
      if (focus) tab.focus();
    }
    // Runs after the gallery renders (see bottom) so every tablist / menu on the page is initialised
    function initWidgets() {
      document.querySelectorAll('[role="tablist"]').forEach(list => {
        const sel = list.querySelector('[role="tab"][aria-selected="true"]') || list.querySelector('[role="tab"]');
        if (sel) selectTab(sel, false);
      });
      document.querySelectorAll('[aria-haspopup="menu"][aria-controls]').forEach(b => { b.setAttribute('aria-expanded', 'false'); const m = menuOf(b); if (m) m.hidden = true; });
    }
    // Dialogs: openDialog / closeDialog on a .mk-scrim (or any element) holding [role=dialog]
    const dialogStack = [];
    window.openDialog = function (id) {
      const scrim = document.getElementById(id); if (!scrim) return;
      dialogStack.push({ scrim, opener: document.activeElement });
      scrim.classList.remove('hidden'); scrim.hidden = false;
      const dlg = scrim.matches('[role="dialog"]') ? scrim : scrim.querySelector('[role="dialog"]') || scrim;
      const target = dlg.querySelector('[autofocus]') || [...dlg.querySelectorAll(FOCUSABLE)].find(visible);
      (target || dlg).focus();
    };
    window.closeDialog = function (id) {
      const i = id ? dialogStack.findIndex(d => d.scrim.id === id) : dialogStack.length - 1;
      if (i < 0) { document.getElementById(id)?.classList.add('hidden'); return; } // shown statically, never opened
      const [{ scrim, opener }] = dialogStack.splice(i, 1);
      scrim.classList.add('hidden');
      if (opener && document.contains(opener)) opener.focus();
    };
    // Menus: button[aria-haspopup=menu][aria-controls] + [role=menu] > [role=menuitem]
    function menuOf(btn) { return document.getElementById(btn.getAttribute('aria-controls')); }
    function openMenu(btn, last) {
      const m = menuOf(btn); if (!m) return;
      m.hidden = false; btn.setAttribute('aria-expanded', 'true');
      const items = [...m.querySelectorAll('[role="menuitem"]')]; (last ? items[items.length - 1] : items[0])?.focus();
    }
    function closeMenu(btn, refocus) {
      const m = menuOf(btn); if (!m) return;
      m.hidden = true; btn.setAttribute('aria-expanded', 'false'); if (refocus) btn.focus();
    }
    document.addEventListener('click', e => {
      const t = e.target;
      const tab = t.closest('[role="tab"]'); if (tab) selectTab(tab, false);
      const sw = t.closest('[role="switch"]'); if (sw && !sw.disabled) sw.setAttribute('aria-checked', String(sw.getAttribute('aria-checked') !== 'true'));
      const chip = t.closest('.mk-chip[aria-pressed]');
      if (chip) {
        const group = chip.closest('[data-select="single"]');
        if (group) group.querySelectorAll('.mk-chip[aria-pressed]').forEach(c => c.setAttribute('aria-pressed', String(c === chip)));
        else chip.setAttribute('aria-pressed', String(chip.getAttribute('aria-pressed') !== 'true'));
      }
      const mb = t.closest('[aria-haspopup="menu"][aria-controls]');
      document.querySelectorAll('[aria-haspopup="menu"][aria-expanded="true"]').forEach(b => { if (b !== mb) closeMenu(b, false); });
      if (mb) mb.getAttribute('aria-expanded') === 'true' ? closeMenu(mb, false) : openMenu(mb, false);
      else if (t.closest('[role="menuitem"]')) { const m = t.closest('[role="menu"]'); const b = m && document.querySelector(`[aria-controls="${m.id}"]`); if (b) closeMenu(b, true); }
    });
    document.addEventListener('keydown', e => {
      const t = e.target;
      if (e.key === 'Escape' && !commentMode && selectedIds.size) {
        parent.postMessage({ type: 'clear-selection' }, TARGET);
        return;
      }
      if (commentMode && (e.key === 'Tab' || (e.key === 'Enter' && pickEl))) {
        e.preventDefault(); e.stopPropagation();
        if (e.key === 'Tab') movePick(e.shiftKey ? -1 : 1); else commentOn(pickEl);
        return;
      }
      // Tabs
      const tab = t.closest?.('[role="tab"]');
      if (tab) {
        const tabs = [...tab.closest('[role="tablist"]').querySelectorAll('[role="tab"]')], i = tabs.indexOf(tab);
        const next = { ArrowRight: tabs[(i + 1) % tabs.length], ArrowLeft: tabs[(i - 1 + tabs.length) % tabs.length], Home: tabs[0], End: tabs[tabs.length - 1] }[e.key];
        if (next) { e.preventDefault(); selectTab(next, true); return; }
      }
      // Menu button
      const mb = t.closest?.('[aria-haspopup="menu"][aria-controls]');
      if (mb && ['ArrowDown', 'ArrowUp', 'Enter', ' '].includes(e.key)) { e.preventDefault(); openMenu(mb, e.key === 'ArrowUp'); return; }
      const item = t.closest?.('[role="menuitem"]');
      if (item) {
        const m = item.closest('[role="menu"]'), items = [...m.querySelectorAll('[role="menuitem"]')], i = items.indexOf(item);
        const next = { ArrowDown: items[(i + 1) % items.length], ArrowUp: items[(i - 1 + items.length) % items.length], Home: items[0], End: items[items.length - 1] }[e.key];
        if (next) { e.preventDefault(); next.focus(); return; }
        const b = document.querySelector(`[aria-controls="${m.id}"]`);
        if (e.key === 'Escape' && b) { e.preventDefault(); closeMenu(b, true); return; }
        if (e.key === 'Tab' && b) closeMenu(b, false);
      }
      // Dialog: Esc closes, Tab stays inside
      const top = dialogStack[dialogStack.length - 1];
      if (top && !top.scrim.classList.contains('hidden')) {
        if (e.key === 'Escape') { e.preventDefault(); closeDialog(top.scrim.id); return; }
        if (e.key === 'Tab') {
          const f = [...top.scrim.querySelectorAll(FOCUSABLE)].filter(visible); if (!f.length) return;
          const first = f[0], last = f[f.length - 1];
          if (e.shiftKey && (document.activeElement === first || !top.scrim.contains(document.activeElement))) { e.preventDefault(); last.focus(); }
          else if (!e.shiftKey && (document.activeElement === last || !top.scrim.contains(document.activeElement))) { e.preventDefault(); first.focus(); }
        }
      }
    });


    // Design-system swatches with contrast vs white / dark text
    (function renderSwatches() {
      const wrap = document.getElementById('swatches'); if (!wrap) return;
      const lum = h => { const c=[1,3,5].map(i=>parseInt(h.slice(i,i+2),16)/255).map(x=>x<=0.03928?x/12.92:((x+0.055)/1.055)**2.4); return 0.2126*c[0]+0.7152*c[1]+0.0722*c[2]; };
      const ratio = (a,b) => { const [x,y]=[lum(a),lum(b)].sort((m,n)=>n-m); return (x+0.05)/(y+0.05); };
      Object.entries(tokens).forEach(([name, scale]) => {
        const row = document.createElement('div');
        row.innerHTML = `<p class="font-medium mb-2">${name}</p><div class="flex flex-wrap gap-2"></div>`;
        Object.entries(scale).forEach(([k, hex]) => {
          const w = ratio(hex,'#ffffff'), d = ratio(hex,'#0f172a');
          const c = document.createElement('div');
          c.className = 'w-28 rounded-md p-2 text-xs';
          c.style.background = hex; c.style.color = w >= d ? '#ffffff' : '#0f172a';
          c.innerHTML = `<div class="font-semibold">${name}-${k}</div><div>${hex}</div><div>on white ${w.toFixed(1)} · on dark ${d.toFixed(1)}</div>`;
          row.querySelector('div').appendChild(c);
        });
        wrap.appendChild(row);
      });
    })();
    // Icon map preview
    (function renderIcons() {
      const grid = document.getElementById('icon-grid'); if (!grid) return;
      const prefixes = [...new Set(Object.values(icons).map(n => n.split(':')[0]))];
      document.getElementById('icon-set').textContent = '· ' + prefixes.join(', ') + (prefixes.length > 1 ? ' ⚠ mixed icon sets' : '');
      grid.innerHTML = Object.entries(icons).map(([k, n]) =>
        `<div class="border border-neutral-200 rounded-md p-3 text-center"><iconify-icon icon="${n}" width="24" class="text-neutral-700"></iconify-icon>
         <div class="text-xs mt-1 font-medium">${k}</div><div class="text-[11px] text-neutral-500 break-all">${n}</div></div>`).join('');
    })();
    renderComponentGallery();
    initWidgets();
    showScreen(firstId());
    setupGoto();
    // Review annotations (numbered .anno badges) are not part of a control's accessible name;
    // a label marked .mk-req makes its control aria-required (the visual * is alt-text empty).
    document.querySelectorAll('.anno').forEach(a => a.setAttribute('aria-hidden', 'true'));
    document.querySelectorAll('label.mk-req[for]').forEach(l => {
      const c = document.getElementById(l.htmlFor);
      if (c && !c.required && !c.hasAttribute('aria-required')) c.setAttribute('aria-required', 'true');
    });
  } else {
    /* ---------- Shell mode: toolbar, device frame, notes ---------- */
    const $ = id => document.getElementById(id);
    const shell = $('shell'), stage = $('stage'), frame = $('frame'), sel = $('screen-select'), tb = $('tb');
    let current = null, vp = 'desktop';
    const protoParams = new URLSearchParams(location.search);
    const protoKey = 'design-kit.prototype.' + location.pathname;
    const sessionMode = protoParams.get('session') === '1';
    let proto = false, protoDevice = 'desktop';
    const protoDevices = ['desktop', 'tablet', 'mobile'];
    const protoWanted = protoParams.get('prototype');
    protoDevice = protoDevices.includes(protoParams.get('device')) ? protoParams.get('device') : 'desktop';
    if (protoWanted === '1') {
      proto = true;
      try { sessionStorage.setItem(protoKey, '1'); } catch {}
    } else if (protoWanted === '0') {
      try { sessionStorage.removeItem(protoKey); } catch {}
    } else {
      try { proto = sessionStorage.getItem(protoKey) === '1'; } catch {}
    }
    const protoBar = $('proto-bar'), protoToast = $('proto-toast');
    const isModerator = sessionMode;
    const runnerToken = protoParams.get('token') || '';
    let runnerTask = null, runnerComplete = false, lastRunnerScreen = '';
    function runnerActive() { return Boolean(runnerTask && !runnerComplete); }
    function runnerSend(type, data) {
      if (!window.opener || window.opener === window) return;
      window.opener.postMessage({ channel: 'dk-usability', token: runnerToken, type, ...(data || {}) }, '*');
    }
    function notifyRunner(type, data) { if (runnerTask) runnerSend(type, data); }
    function notifyNav(id, stateName) {
      if (!runnerTask) return;
      const base = id.replace(/:mock$/, '');
      if (base === lastRunnerScreen) return;
      lastRunnerScreen = base;
      runnerSend('navigate', { screen: base, state: stateName || 'default' });
    }
    function setTaskStrip(text) { const el = $('proto-task'); if (el) el.textContent = text || ''; }

    /* moderator side */
    let modTasks = [], modParticipant = null, modIndex = 0, modTask = null;
    let modClicks = 0, modMisclicks = 0, modPath = [], modStartedAt = '', modTaskStartedAt = '', modTaskEndedAt = '', modOutcome = '', modSeq = 0, modComplete = false, modTaskSaved = false;
    let modSession = null, modRemote = null, modCreating = null, modSaving = null;
    const modToken = protoParams.get('token') || (Date.now().toString(36) + Math.random().toString(36).slice(2, 8));
    function modStatus(text) { const el = $('mod-status'); if (el) el.textContent = text; }
    function modPaintMetrics() {
      if ($('mod-clicks')) $('mod-clicks').textContent = modClicks;
      if ($('mod-misclicks')) $('mod-misclicks').textContent = modMisclicks;
      if ($('mod-path')) $('mod-path').textContent = modPath.length ? modPath.join(' → ') : '-';
      document.querySelectorAll('[data-outcome]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.outcome === modOutcome)));
      document.querySelectorAll('[data-seq]').forEach(b => b.setAttribute('aria-pressed', String(Number(b.dataset.seq) === modSeq)));
    }
    function modSend(type, data) {
      modParticipant?.postMessage({ channel: 'dk-usability', token: modToken, type, ...(data || {}) }, '*');
    }
    async function loadModeratorTasks() {
      const inline = window.DESIGN_KIT_TASKS;
      if (inline) modTasks = Array.isArray(inline) ? inline : (inline.tasks || []);
      if (!modTasks.length) {
        const embedded = document.getElementById('dk-usability-tasks');
        if (embedded) {
          try { const data = JSON.parse(embedded.textContent); modTasks = Array.isArray(data) ? data : (data.tasks || []); } catch {}
        }
      }
      if (!modTasks.length && location.protocol !== 'file:') {
        try {
          const res = await fetch('usability-test.md', { cache: 'no-store' });
          if (res.ok) {
            const text = await res.text();
            const match = text.match(/```json\s+usability-tasks\s*\n([\s\S]*?)\n```/);
            if (match) modTasks = (JSON.parse(match[1]).tasks || []);
          }
        } catch {}
      }
      const select = $('mod-task');
      if (select) {
        select.textContent = '';
        modTasks.forEach((task, i) => { const o = document.createElement('option'); o.value = String(i); o.textContent = task.id + ' · ' + task.title; select.appendChild(o); });
      }
      modStatus(modTasks.length ? 'Open the participant window, then start a task.' : 'No usability tasks found in usability-test.md.');
    }
    function modCompleteTask() {
      if (!modTask || modComplete) return;
      modComplete = true;
      modTaskEndedAt = new Date().toISOString();
      modSend('complete');
      modStatus('Task complete — choose the outcome and SEQ, then Save session.');
    }
    function newOfflineSession() {
      const date = new Date().toISOString().slice(0, 10);
      let participant = 'P1';
      try {
        const next = Number(localStorage.getItem('design-kit.participant.counter') || 0) + 1;
        localStorage.setItem('design-kit.participant.counter', String(next));
        participant = 'P' + next;
      } catch {}
      return {
        version: 1, sessionId: 's_' + date.replace(/-/g, '') + '_' + Math.random().toString(36).slice(2, 8),
        participant, date, startedAt: modStartedAt || new Date().toISOString(), state: 'started', revision: 0,
        device: protoDevice, viewport: { w: window.innerWidth, h: window.innerHeight }, tasks: [], notes: '',
      };
    }
    async function ensureRemoteSession() {
      if (location.protocol === 'file:') return false;
      if (modCreating) { try { await modCreating; } catch {} }
      if (modRemote) return true;
      if (!modSession) return false;
      modCreating = (async () => {
        try {
          const r = await fetch('/_usability/sessions', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(Object.assign({}, modSession, { revision: 0, state: 'started' })),
          });
          if (r.ok) {
            const d = await r.json();
            modRemote = { sessionId: d.sessionId, revision: d.revision || 0 };
            modSession.sessionId = d.sessionId; modSession.revision = d.revision || 0;
            return true;
          }
          if (r.status === 409) {
            // The create may have succeeded earlier while its response was lost: adopt that record.
            const g = await fetch('/_usability/sessions/' + modSession.date + '/' + modSession.sessionId, { cache: 'no-store' });
            if (g.ok) {
              const rec = await g.json();
              modRemote = { sessionId: rec.sessionId, revision: rec.revision || 0 };
              modSession.sessionId = rec.sessionId; modSession.revision = rec.revision || 0;
              return true;
            }
          }
        } catch {}
        return false;
      })().finally(() => { modCreating = null; });
      try { return await modCreating; } catch { return false; }
    }
    /** PUT with the latest revision: one 409 retry after adopting the server's revision. */
    async function modPutSession(session, state) {
      let revision = modRemote ? modRemote.revision : (session.revision || 0);
      for (let attempt = 0; attempt < 3; attempt++) {
        let r;
        try {
          r = await fetch('/_usability/sessions/' + session.date + '/' + session.sessionId, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(Object.assign({}, session, { revision, state })),
          });
        } catch {
          if (attempt < 2) { await new Promise(done => setTimeout(done, 300 * (attempt + 1))); continue; }
          return { ok: false, error: 'network' };
        }
        if (r.ok) {
          const d = await r.json().catch(() => ({}));
          const next = Number.isInteger(d.revision) ? d.revision : revision + 1;
          revision = next;
          if (modRemote) modRemote.revision = next;
          session.revision = next;
          return { ok: true, revision: next };
        }
        let body = {};
        try { body = await r.json(); } catch {}
        if (r.status === 409 && body.error === 'stale_revision' && Number.isInteger(body.revision) && body.revision !== revision) {
          revision = body.revision;
          if (modRemote) modRemote.revision = revision;
          session.revision = revision;
          continue;
        }
        return { ok: false, status: r.status, error: body.error || ('http_' + r.status) };
      }
      return { ok: false, error: 'stale_revision' };
    }
    function currentTaskRow() {
      const endedAt = modTaskEndedAt || new Date().toISOString();
      const startedAt = modTaskStartedAt || endedAt;
      const durationMs = Math.max(0, Date.parse(endedAt) - Date.parse(startedAt));
      const row = {
        id: modTask.id, startedAt, endedAt, durationMs, clicks: modClicks, misclicks: modMisclicks,
        path: modPath.length ? modPath : [modTask.start || modTask.entry || ''],
        notes: ($('mod-notes')?.value || '').slice(0, 2000),
      };
      if (modOutcome && modSeq) { row.outcome = modOutcome; row.seq = modSeq; }
      return row;
    }
    async function modSave() {
      if (!modTask) { modStatus('Start a task first.'); return; }
      if (!modOutcome || !modSeq) { modStatus('Choose an outcome and a SEQ score first.'); return; }
      if (modCreating) { try { await modCreating; } catch {} }
      const endedAt = modTaskEndedAt || new Date().toISOString();
      const startedAt = modTaskStartedAt || endedAt;
      const durationMs = Math.max(0, Date.parse(endedAt) - Date.parse(startedAt));
      const session = modSession || newOfflineSession();
      session.startedAt = session.startedAt || (modStartedAt || startedAt);
      session.endedAt = new Date().toISOString();
      session.state = 'incomplete';
      session.revision = modRemote ? modRemote.revision : (session.revision || 0);
      session.tasks = session.tasks || [];
      const row = currentTaskRow();
      const existing = session.tasks.findIndex(t => t.id === row.id);
      if (existing >= 0) session.tasks[existing] = row; else session.tasks.push(row);
      modTaskSaved = true;
      try { localStorage.setItem('design-kit.session.last', JSON.stringify(session)); } catch {}
      // Download a copy only when the result cannot reach the server (file:// or a failed save).
      const downloadCopy = () => {
        try {
          const aggregate = { version: 1, date: session.date, sessions: [session] };
          const blob = new Blob([JSON.stringify(aggregate, null, 2)], { type: 'application/json' });
          const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'results-' + session.date + '.json'; a.click();
          setTimeout(() => URL.revokeObjectURL(a.href), 1000);
        } catch {}
      };
      let serverNote = '';
      if (location.protocol !== 'file:') {
        const remote = await ensureRemoteSession();
        if (remote) {
          const res = await modPutSession(session, 'incomplete');
          if (res.ok) serverNote = 'Task saved · usability/results-' + session.date + '.json';
          else { downloadCopy(); serverNote = 'Could not save (' + (res.error || res.status) + '). Result downloaded; press Save again to retry'; }
        } else {
          downloadCopy();
          serverNote = 'Could not save: the server is not reachable. Result downloaded; press Save again to retry';
        }
      } else { downloadCopy(); serverNote = 'Task saved · result downloaded'; }
      modStatus(serverNote + ' · ' + modOutcome + ' · SEQ ' + modSeq + ' · ' + Math.round(durationMs / 1000) + 's');
    }
    function initModerator() {
      document.body.classList.add('moderator');
      if ($('moderator')) $('moderator').hidden = false;
      if ($('stage')) $('stage').hidden = true;
      if ($('proto-bar')) $('proto-bar').hidden = true;
      loadModeratorTasks();
      if (location.protocol !== 'file:') {
        try {
          const active = JSON.parse(sessionStorage.getItem('design-kit.moderator.active') || 'null');
          if (active && active.date && active.sessionId) {
            fetch('/_usability/sessions/' + active.date + '/' + active.sessionId, { cache: 'no-store' })
              .then(r => r.ok ? r.json() : null)
              .then(rec => {
                if (!rec) { sessionStorage.removeItem('design-kit.moderator.active'); return; }
                modSession = rec; modRemote = { sessionId: rec.sessionId, revision: rec.revision || 0 };
                modStatus('Resumed ' + rec.sessionId + ' (' + (rec.state || 'started') + ').');
              }).catch(() => {});
          }
        } catch {}
      }
      const openParticipant = () => {
        const url = new URL(location.href);
        url.searchParams.set('prototype', '1');
        url.searchParams.delete('session');
        url.searchParams.set('token', modToken);
        url.searchParams.set('device', protoDevice);
        modParticipant = window.open(url.toString(), 'dkParticipant', 'width=1440,height=960');
        modStatus('Waiting for the participant window.');
      };
      const resetSession = () => {
        modSession = null; modRemote = null; modCreating = null;
        try { sessionStorage.removeItem('design-kit.moderator.active'); } catch {}
        modTask = null; modComplete = false; modTaskSaved = false; modOutcome = ''; modSeq = 0;
        modStartedAt = ''; modTaskStartedAt = ''; modTaskEndedAt = '';
        modClicks = 0; modMisclicks = 0; modPath = [];
        modPaintMetrics();
        if ($('mod-scenario')) $('mod-scenario').textContent = '';
      };
      const downloadAggregate = session => {
        try {
          const aggregate = { version: 1, date: session.date, sessions: [session] };
          const blob = new Blob([JSON.stringify(aggregate, null, 2)], { type: 'application/json' });
          const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'results-' + session.date + '.json'; a.click();
          setTimeout(() => URL.revokeObjectURL(a.href), 1000);
        } catch {}
        try { localStorage.setItem('design-kit.session.last', JSON.stringify(session)); } catch {}
      };
      if ($('mod-open')) $('mod-open').onclick = openParticipant;
      if ($('mod-new')) $('mod-new').onclick = () => {
        if (modSession && modSession.state !== 'complete') {
          modStatus('End the current session before starting a new participant.');
          return;
        }
        modParticipant?.close(); modParticipant = null;
        resetSession();
        openParticipant();
        modStatus('New participant ready — press Start task.');
      };
      if ($('mod-start')) $('mod-start').onclick = () => {
        if (!modParticipant || modParticipant.closed) {
          modStatus('Open the participant window first — Start unlocks when it is connected.');
          return;
        }
        modIndex = Number($('mod-task')?.value || 0);
        modTask = modTasks[modIndex];
        if (!modTask) { modStatus('No task selected.'); return; }
        modClicks = 0; modMisclicks = 0; modPath = []; modOutcome = ''; modSeq = 0; modComplete = false; modTaskSaved = false;
        modTaskStartedAt = new Date().toISOString();
        modTaskEndedAt = '';
        if (!modSession || modSession.state === 'complete') {
          modStartedAt = modTaskStartedAt;
          modSession = newOfflineSession();
          modRemote = null;
          try { sessionStorage.setItem('design-kit.moderator.active', JSON.stringify({ date: modSession.date, sessionId: modSession.sessionId })); } catch {}
          if (location.protocol !== 'file:') ensureRemoteSession();
        }
        modPaintMetrics();
        if ($('mod-scenario')) $('mod-scenario').textContent = modTask.scenario || '';
        modSend('task', { task: modTask, index: modIndex, total: modTasks.length });
        modStatus('Task running: ' + modTask.id);
      };
      if ($('mod-task')) $('mod-task').onchange = () => {
        const t = modTasks[Number($('mod-task').value || 0)];
        if ($('mod-scenario')) $('mod-scenario').textContent = (t && t.scenario) || '';
        modStatus('Task selected; press Start task.');
      };
      document.querySelectorAll('[data-outcome]').forEach(b => b.onclick = () => { modOutcome = b.dataset.outcome; modPaintMetrics(); modStatus('Outcome: ' + b.textContent); });
      document.querySelectorAll('[data-seq]').forEach(b => b.onclick = () => { modSeq = Number(b.dataset.seq); modPaintMetrics(); modStatus('SEQ: ' + modSeq); });
      if ($('mod-save')) $('mod-save').onclick = async () => {
        if (modSaving) return;
        modSaving = modSave();
        try { await modSaving; } finally { modSaving = null; }
      };
      if ($('mod-end')) $('mod-end').onclick = async () => {
        if (modSaving) { try { await modSaving; } catch {} }
        if (!modSession) { modStatus('No session to end.'); return; }
        const unsavedTask = modTask && !modTaskSaved;
        if (unsavedTask) {
          const row = currentTaskRow();
          const existing = modSession.tasks.findIndex(t => t.id === row.id);
          if (existing >= 0) modSession.tasks[existing] = row; else modSession.tasks.push(row);
        }
        const allDone = modSession.tasks.length > 0 && modSession.tasks.every(t => t.outcome && t.seq);
        const nextState = !unsavedTask && allDone && !runnerActive() ? 'complete' : 'incomplete';
        modSession.endedAt = new Date().toISOString();
        let failure = '';
        if (location.protocol !== 'file:') {
          const remote = await ensureRemoteSession();
          if (!remote) {
            modSession.state = 'incomplete';
            failure = 'the server has no session for this run';
          } else {
            const res = await modPutSession(modSession, nextState);
            if (res.ok) modSession.state = nextState;
            else {
              modSession.state = 'incomplete';
              failure = 'the server did not accept the final save (' + (res.error || res.status) + ')';
            }
          }
        } else modSession.state = nextState;
        const summary = 'Session ' + modSession.state + ' · ' + modSession.tasks.length + ' task(s) · '
          + modSession.tasks.map(t => t.id + ' ' + (t.outcome || 'not saved') + '/SEQ ' + (t.seq || '-')).join(' · ')
          + (unsavedTask ? ' · the current task was not saved' : '');
        if (failure || location.protocol === 'file:') downloadAggregate(modSession);
        else try { localStorage.setItem('design-kit.session.last', JSON.stringify(modSession)); } catch {}
        if (failure) {
          modStatus('End failed: ' + failure + '. The session stays incomplete — press End session to retry.');
          return;
        }
        modParticipant?.close(); modParticipant = null;
        resetSession();
        modStatus(summary + ' — press New participant for the next person.');
      };
    }
    if (isModerator) initModerator();
    window.addEventListener('pagehide', () => {
      if (!isModerator || !modSession || !modRemote || modSession.state === 'complete') return;
      modSession.state = 'incomplete';
      try {
        navigator.sendBeacon('/_usability/sessions/' + modSession.date + '/' + modSession.sessionId,
          new Blob([JSON.stringify(modSession)], { type: 'application/json' }));
      } catch {}
    });

    if (runnerToken) {
      setTimeout(() => runnerSend('hello'), 0);
      window.addEventListener('message', e => {
        if (e.source !== window.opener || !window.opener) return;
        const d = e.data || {};
        if (d.channel !== 'dk-usability' || (runnerToken && d.token !== runnerToken)) return;
        if (d.type === 'session' && d.device) { protoDevice = d.device; setProtoDevice(protoDevice); }
        if (d.type === 'task') {
          runnerTask = d.task; runnerComplete = false; lastRunnerScreen = '';
          setTaskStrip('Task ' + (d.index + 1) + ' of ' + d.total + ' · ' + d.task.title + (d.task.scenario ? ' — ' + d.task.scenario : ''));
          const start = (d.task.start || d.task.entry || 'login') + ':mock';
          if (byId(start)) showScreen(start, { history: true, state: 'default' });
        }
        if (d.type === 'complete') {
          runnerComplete = true;
          setTaskStrip('Task complete · Thanks. Please wait for the moderator.');
        }
      });
      setTaskStrip('Waiting for the moderator to start the session.');
      setInterval(() => {
        if (!runnerTask) return;
        if (!window.opener || window.opener.closed) {
          runnerTask = null; runnerComplete = false;
          setTaskStrip('Waiting for moderator');
        }
      }, 1000);
    }
    window.addEventListener('message', e => {
      if (!isModerator || e.source !== modParticipant) return;
      const d = e.data || {};
      if (d.channel !== 'dk-usability' || d.token !== modToken) return;
      if (d.type === 'hello') { modSend('session', { device: protoDevice }); modStatus('Participant connected. Press Start task.'); }
      if (d.type === 'click') { modClicks++; if (!d.control) modMisclicks++; modPaintMetrics(); }
      if (d.type === 'abandon') {
        if (modSession) {
          modSession.state = 'incomplete'; modSession.endedAt = new Date().toISOString();
          if (modRemote) fetch('/_usability/sessions/' + modSession.date + '/' + modSession.sessionId, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(modSession),
          }).catch(() => {});
        }
        modStatus('Participant left · session incomplete');
      }
      if (d.type === 'navigate' && modTask && !modComplete) {
        if (modPath[modPath.length - 1] !== d.screen) modPath.push(d.screen);
        modPaintMetrics();
        const success = modTask.success || {};
        if (!success.marker && d.screen === success.screen && (!success.state || success.state === d.state)) modCompleteTask();
      }
      if (d.type === 'task-success' && modTask && !modComplete) {
        if ((modTask.success || {}).marker === d.marker) modCompleteTask();
      }
    });
    function showProtoToast(message, ms = 2000) {
      if (!protoToast) return;
      protoToast.textContent = message;
      protoToast.hidden = false;
      clearTimeout(protoToast._hide);
      protoToast._hide = setTimeout(() => { protoToast.hidden = true; }, ms);
    }
    function setProtoDevice(device) {
      protoDevice = protoDevices.includes(device) ? device : 'desktop';
      document.body.classList.remove('proto-desktop', 'proto-tablet', 'proto-mobile');
      document.body.classList.add('proto-' + protoDevice);
    }
    function applyPrototype(on) {
      proto = Boolean(on);
      document.body.classList.toggle('proto', proto);
      if (protoBar) protoBar.hidden = !proto;
      if (proto) {
        setProtoDevice(protoDevice);
        frame.contentWindow?.postMessage({ type: 'prototype', value: true }, TARGET);
      } else {
        document.body.classList.remove('proto-desktop', 'proto-tablet', 'proto-mobile');
        frame.contentWindow?.postMessage({ type: 'prototype', value: false }, TARGET);
      }
    }
    function exitPrototype() {
      try { sessionStorage.removeItem(protoKey); } catch {}
      const url = new URL(location.href);
      url.searchParams.delete('prototype');
      url.searchParams.delete('device');
      url.searchParams.delete('session');
      url.searchParams.delete('token');
      location.href = url.toString();
    }
    function openProtoExitDialog() {
      const dialog = $('proto-exit-dialog');
      if (!dialog) return false;
      if (!dialog.open) dialog.showModal();
      $('proto-keep')?.focus();
      return true;
    }

    // Grouped dropdown by module
    const groups = {};
    screens.forEach(s => (groups[s.dataset.module || 'Other'] ||= []).push(s));
    Object.entries(groups).forEach(([g, list]) => {
      const og = document.createElement('optgroup'); og.label = g;
      list.forEach(s => { const o = document.createElement('option'); o.value = s.id; o.textContent = `${ids.indexOf(s.id)+1}. ${s.dataset.title || s.id}`; og.appendChild(o); });
      sel.appendChild(og);
    });

    const setTbh = () => document.documentElement.style.setProperty('--tbh', tb.offsetHeight + 'px');
    new ResizeObserver(setTbh).observe(tb);

    function setViewport(v, fromUser) {
      const locked = byId(current)?.dataset.device === 'mobile';
      if (locked) v = 'mobile'; else if (fromUser) vp = v; else v = vp;
      stage.className = 'vp-' + v;
      document.querySelectorAll('[data-vp]').forEach(b => {
        b.setAttribute('aria-pressed', String(b.dataset.vp === v));
        b.disabled = locked && b.dataset.vp !== 'mobile';
      });
    }
    function renderNotes(id) {
      const s = byId(id);
      $('n-title').textContent = s.dataset.title || id;
      $('n-meta').textContent = `#${id} · ${s.dataset.module || ''} · ${s.dataset.device === 'mobile' ? 'native mobile' : 'responsive'}`;
      const notes = (s.dataset.notes || '').split('|').map(x => x.trim()).filter(Boolean);
      $('n-list').innerHTML = notes.length
        ? notes.map((n, i) => `<p><span class="anno">${i+1}</span> ${n}</p>`).join('')
        : '<p class="text-muted">No notes</p>';
      const hint = s.dataset.hint || '';
      $('n-hint').classList.toggle('hidden', !hint);
      $('n-hint').querySelector('p:last-child').textContent = hint;
    }
    function sync(id, historyMode = 'push', stateValue) {
      current = id; missingIds = new Set(); selectedIds = new Set(); sel.value = id; renderNotes(id); setViewport(null, false); renderComments();
      const stateName = stateValue || ($('state-select') && $('state-select').value) || 'default';
      notifyNav(id, stateName);
      const entry = { screen: id, state: stateName };
      const same = history.state && history.state.screen === id && history.state.state === stateName;
      try {
        if (historyMode === 'push' && !same) history.pushState(entry, '', '#' + id);
        else if (historyMode === 'replace') history.replaceState(entry, '', '#' + id);
        else if (historyMode !== 'none' && location.hash !== '#' + id) history.replaceState(entry, '', '#' + id);
      } catch (error) {
        if (historyMode !== 'none') { try { location.hash = id; } catch (e) {} }
      }
    }
    window.showScreen = function (id, opts = {}) {
      if (!byId(id)) return;
      if (opts.state && $('state-select')) $('state-select').value = opts.state;
      sync(id, opts.history === false ? 'none' : 'push', opts.state);
      frame.contentWindow?.postMessage({ type: 'go', id }, TARGET);
      if (opts.state) frame.contentWindow?.postMessage({ type: 'state', value: opts.state }, TARGET);
      postPins();
    };
    window.step = d => showScreen(ids[(ids.indexOf(current) + d + ids.length) % ids.length]);

    /* ---------- Comments: same system as the wireframe, stored per mock path ---------- */
    const CKEY = 'mk-feedback:' + location.pathname;
    const FB = window.DesignKitFeedback;
    let comments = FB ? FB.init({ page: 'mock', storeKey: CKEY, onChange: () => { if (typeof renderComments === 'function') { renderComments(false); postPins(); } } }) : [];
    if (!FB) { try { comments = JSON.parse(localStorage.getItem(CKEY) || '[]'); } catch { comments = []; } }
    const statusOf = c => FB ? FB.statusOf(c) : (c.status || (c.done ? 'done' : 'open'));
    let commentMode = false, mcFilter = 'open';
    const TYPES = ['Fix', 'Question', 'Add', 'Remove'];
    let selectedIds = new Set();
    let draft = null, identityEdit = false, footTimer = 0;
    let replyOpen = new Set(), replyError = new Map(), replyDrafts = new Map(), expandedReplies = new Set(), confirmDelete = new Set();
    const fmtTitle = iso => {
      const d = new Date(iso); if (Number.isNaN(d.getTime())) return '';
      const mon = ['January','February','March','April','May','June','July','August','September','October','November','December'][d.getMonth()];
      return `${d.getDate()} ${mon} ${d.getFullYear()}, ${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}`;
    };
    const statusLabel = st => st === 'done' ? 'Done' : st === 'answered' ? 'Answered' : 'Open';
    function startDraft(d) {
      if (!current) return;
      const sameScreen = draft && draft.screen === d.screen;
      const sameComponent = sameScreen && draft.component?.selector === d.component?.selector &&
        (draft.component?.id || null) === (d.component?.id || null);
      const sameFrame = draft && draft.screen === d.screen;
      if (sameComponent && sameFrame) {
        setTimeout(() => (document.querySelector('[data-draft=name]') || document.querySelector('[data-draft] textarea'))?.focus(), 0);
        return;
      }
      if (draft && draft.text.trim()) { draft.error = 'Add or cancel this comment first.'; renderComments(); return; }
      draft = { screen: d.screen, component: d.component, x: d.x, y: d.y, text: '', type: 'Fix', error: '' };
      renderComments();
      setTimeout(() => (document.querySelector('[data-draft=name]') || document.querySelector('[data-draft] textarea'))?.focus(), 0);
    }
    const saveComments = () => {
      if (FB) FB.save();
      else { try { localStorage.setItem(CKEY, JSON.stringify(comments)); } catch {} }
      const open = comments.filter(c => !c.deleted && statusOf(c) !== 'done').length;
      $('c-count').textContent = `(${open})`;
      $('c-count-m').textContent = `(${open})`;
    };
    const forScreen = id => comments.filter(c => c.key === 'screen:' + id);
    const escHtml = t => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
    const compName = comp => comp.classes && comp.classes.length ? comp.classes.join('.') : comp.tag;
    const chipOf = comp => !comp ? '' : `${compName(comp)}${comp.label && comp.label !== compName(comp) ? ' · ' + comp.label : ''}`;
    const fmtAt = iso => {
      const d = new Date(iso); if (Number.isNaN(d.getTime())) return '';
      const mon = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][d.getMonth()];
      return `${d.getDate()} ${mon} ${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}`;
    };
    // Missing is decided by the frame, which sees the rendered elements (the shell cannot read a
    // file:// iframe's DOM). These ids arrive in a 'pins-missing' message.
    let missingIds = new Set();
    function paintCards() {
      $('c-list').querySelectorAll('[data-mcid]').forEach(el => el.classList.toggle('sel', selectedIds.has(el.dataset.mcid)));
    }
    function postSelect() {
      frame.contentWindow?.postMessage({ type: 'select', ids: [...selectedIds] }, TARGET);
      paintCards();
    }
    function cardHTML(c, i) {
      const missing = c.missing;
      const comp = c.component;
      const st = statusOf(c);
      const created = c.createdAt || c.at;
      const repliesAll = c.replies || [];
      const shown = expandedReplies.has(c.id) ? repliesAll : repliesAll.slice(-2);
      const replies = shown.map(r => `<li class="c-reply-item"><b>${escHtml(r.author)}</b> <time datetime="${escHtml(r.at || '')}" title="${escHtml(fmtTitle(r.at))}">${escHtml(fmtAt(r.at))}</time><p>${escHtml(r.text)}</p></li>`).join('');
      const more = repliesAll.length > 2 && !expandedReplies.has(c.id);
      const nameField = FB && !FB.hasReviewer()
        ? `<label class="c-name" for="reply-name-m-${escHtml(c.id)}"><span>Your name</span><input id="reply-name-m-${escHtml(c.id)}" data-mc="name" autocomplete="name" maxlength="60"><small>Shown on your comments. Leave empty for Reviewer.</small></label>` : '';
      const composer = replyOpen.has(c.id) ? `<div class="c-reply-box">
          ${nameField}
          <textarea data-mc="reply" rows="2" maxlength="4000" aria-describedby="reply-err-m-${escHtml(c.id)}" aria-invalid="${replyError.get(c.id) ? 'true' : 'false'}" placeholder="Write a reply">${escHtml(replyDrafts.get(c.id) || '')}</textarea>
          <p class="c-error" id="reply-err-m-${escHtml(c.id)}" ${replyError.get(c.id) ? '' : 'hidden'}>${escHtml(replyError.get(c.id) || '')}</p>
          <div class="c-actions"><button type="button" class="c-btn c-btn-primary" data-mc="reply-post">Post reply</button><button type="button" class="c-btn" data-mc="reply-cancel">Cancel</button></div>
        </div>` : '';
      const del = confirmDelete.has(c.id)
        ? `<span class="c-confirm">Delete this comment?</span><button type="button" class="c-danger" data-mc="del-yes">Delete</button><button type="button" data-mc="del-no">Cancel</button>`
        : `<button type="button" class="c-danger" data-mc="del">Delete</button>`;
      return `<div class="c-card${missing ? ' lost' : ''}${st === 'done' ? ' done' : ''}${selectedIds.has(c.id) ? ' sel' : ''}" data-mcid="${escHtml(c.id)}" tabindex="0">
          ${!comp ? '<p class="c-nowhere">No component · old pin position</p>' : ''}
          <div class="c-top"><span class="c-pin-no">${i + 1}</span><span class="c-tag ${escHtml(c.type.toLowerCase())}">${escHtml(c.type)}</span>
            <span class="c-who" title="${escHtml(c.author || 'Reviewer')}">${escHtml(c.author || 'Reviewer')}</span>
            <time class="c-time" datetime="${escHtml(created || '')}" title="${escHtml(fmtTitle(created))}">${escHtml(fmtAt(created))}</time></div>
          ${comp ? `<span class="c-anchor" data-mcomp><b>${escHtml(comp.classes && comp.classes.length ? comp.classes.join('.') : comp.tag)}</b>${comp.label ? ` · ${escHtml(comp.label)}` : ''}${comp.id ? ` <span class="c-id">#${escHtml(comp.id)}</span>` : ''}</span>` : ''}
          ${missing ? `<p class="c-warn" role="status">⚠ <span><b>Can't find this component</b> — it may have been renamed or removed. The comment is kept.</span></p>` : ''}
          <textarea data-mc="text" rows="2" maxlength="8000" placeholder="What should change and how">${escHtml(c.text)}</textarea>
          ${replies ? `<ul class="c-replies">${replies}</ul>` : ''}
          ${repliesAll.length > 2 ? (expandedReplies.has(c.id)
            ? '<button type="button" class="c-more" data-mc="less" aria-expanded="true">Show fewer</button>'
            : `<button type="button" class="c-more" data-mc="more" aria-expanded="false">Show all ${repliesAll.length} replies</button>`) : ''}
          ${composer}
          <div class="c-actions">
            <span class="c-status ${st}">${statusLabel(st)}</span>
            <select data-mc="type" aria-label="Comment type">${[...new Set([...TYPES, c.type])].map(t => `<option ${t === c.type ? 'selected' : ''}>${escHtml(t)}</option>`).join('')}</select>
            <button type="button" data-mc="toggle-done">${st === 'done' ? 'Reopen' : 'Mark done'}</button>
            ${repliesAll.length >= 50 ? '<button type="button" disabled title="Reply limit reached.">Reply</button>' : '<button type="button" data-mc="reply">Reply</button>'}
            <button type="button" data-mc="copy">Copy text</button>
            ${del}
          </div>
        </div>`;
    }
    function draftHTML() {
      if (!draft) return '';
      const comp = draft.component;
      const nameField = FB && !FB.hasReviewer()
        ? `<label class="c-name" for="draft-name-m"><span>Your name</span><input id="draft-name-m" data-draft="name" autocomplete="name" maxlength="60"><small>Shown on your comments. Leave empty for Reviewer.</small></label>` : '';
      return `<div class="c-card c-draft" data-draft tabindex="-1">
        <div class="c-top"><span class="c-status draft">Draft</span><span class="c-who">${escHtml(FB ? FB.reviewer() : 'Reviewer')}</span></div>
        ${comp ? `<span class="c-anchor" data-mcomp><b>${escHtml(comp.classes && comp.classes.length ? comp.classes.join('.') : comp.tag)}</b>${comp.label ? ` · ${escHtml(comp.label)}` : ''}</span>` : ''}
        ${nameField}
        <textarea data-draft="text" rows="2" maxlength="8000" aria-describedby="draft-error-m" aria-invalid="${draft.error ? 'true' : 'false'}" placeholder="What should change and how">${escHtml(draft.text)}</textarea>
        <p class="c-error" id="draft-error-m" ${draft.error ? '' : 'hidden'}>${escHtml(draft.error || '')}</p>
        <div class="c-actions"><button type="button" class="c-btn c-btn-primary" data-draft="add">Add comment</button><button type="button" class="c-btn" data-draft="cancel">Cancel</button></div>
      </div>`;
    }
    function renderIdentity() {
      const el = $('c-identity'); if (!el) return;
      if (!FB) { el.classList.add('hidden'); return; }
      if (identityEdit) {
        el.classList.remove('hidden');
        el.innerHTML = `Reviewing as <input id="c-name-edit" aria-label="Your name" autocomplete="name" maxlength="60" value="${escHtml(FB.reviewer())}"> <button type="button" data-identity-save>Save</button> <button type="button" data-identity-cancel>Cancel</button>`;
      } else if (FB.hasReviewer()) {
        el.classList.remove('hidden');
        el.innerHTML = `Reviewing as <b>${escHtml(FB.reviewer())}</b> · <button type="button" data-identity-change>Change</button>`;
      } else el.classList.add('hidden');
    }
    function renderComments(force = true) {
      const active = document.activeElement;
      if (!force && active && active.closest('#notes, #c-panel') && active.matches('textarea, input, select, [contenteditable="true"]')) return;
      const all = current ? forScreen(current).filter(c => !c.deleted) : [];
      const list = all.filter(c => mcFilter === 'all' ? true : mcFilter === 'done' ? statusOf(c) === 'done' : statusOf(c) !== 'done');
      const open = all.filter(c => statusOf(c) !== 'done').length;
      $('c-count-line').textContent = `${all.length} comment${all.length === 1 ? '' : 's'} · ${open} open`;
      all.forEach(c => { c.missing = Boolean(c.component) && missingIds.has(c.id); });
      const miss = all.filter(c => c.missing).length;
      $('c-missing').classList.toggle('hidden', miss === 0);
      $('c-missing').textContent = miss === 1 ? '1 comment cannot find its component' : `${miss} comments cannot find their components`;
      const warn = $('c-warning');
      if (warn) { warn.classList.toggle('hidden', miss === 0); warn.textContent = miss === 1 ? '⚠ 1 comment cannot find its component' : `⚠ ${miss} comments cannot find their components`; }
      let html = list.map((c, i) => cardHTML(c, all.indexOf(c) + 1)).join('');
      if (!list.length) html += `<p class="c-empty">${all.length ? 'No comments match this filter.' : (FB && FB.loading ? 'Loading comments…' : 'No comments yet')}</p>`;
      if (draft) html += draftHTML();
      $('c-list').innerHTML = html;
      renderIdentity();
      $('c-list').querySelectorAll('[data-mcid]').forEach(el => {
        const c = comments.find(x => x.id === el.dataset.mcid);
        el.addEventListener('mouseenter', () => frame.contentWindow?.postMessage({ type: 'highlight', ids: [c.id] }, TARGET));
        el.addEventListener('mouseleave', () => frame.contentWindow?.postMessage({ type: 'highlight', ids: [] }, TARGET));
        el.addEventListener('focusin', ev => { if (ev.target.matches('button, input, select, textarea')) return; selectedIds = new Set([c.id]); postSelect(); });
        el.addEventListener('keydown', ev => {
          if (ev.key === 'Enter' && !ev.target.matches('textarea, input, select, button')) { ev.preventDefault(); selectedIds = new Set([c.id]); postSelect(); }
          else if (ev.key === ' ' && !ev.target.matches('textarea, input, select, button')) ev.preventDefault();
        });
        const ta = el.querySelector('[data-mc=text]');
        ta.oninput = () => { if (!ta.value.trim()) return; c.text = ta.value; if (FB) FB.touch(c); saveComments(); };
        ta.onblur = () => { if (!ta.value.trim()) ta.value = c.text; };
        el.querySelector('[data-mc=type]').onchange = e => { c.type = e.target.value; if (FB) FB.touch(c); saveComments(); renderComments(); };
        el.querySelector('[data-mc=toggle-done]').onclick = () => {
          const next = statusOf(c) === 'done' ? ((c.replies || []).length ? 'answered' : 'open') : 'done';
          if (FB) FB.setStatus(c, next); else { c.done = next === 'done'; c.status = next; }
          saveComments(); renderComments(); postPins();
        };
        const replyBtn = el.querySelector('[data-mc=reply]');
        if (replyBtn) replyBtn.onclick = () => { replyOpen.add(c.id); replyError.delete(c.id); renderComments(); };
        const cancel = el.querySelector('[data-mc=reply-cancel]');
        if (cancel) cancel.onclick = () => { replyOpen.delete(c.id); replyError.delete(c.id); replyDrafts.delete(c.id); renderComments(); };
        const replyBox = el.querySelector('[data-mc=reply]');
        if (replyBox) {
          replyBox.oninput = () => replyDrafts.set(c.id, replyBox.value);
          replyBox.onkeydown = ev => {
            if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); el.querySelector('[data-mc=reply-post]')?.click(); }
            else if (ev.key === 'Escape') { ev.preventDefault(); replyOpen.delete(c.id); renderComments(); }
          };
        }
        const post = el.querySelector('[data-mc=reply-post]');
        if (post) post.onclick = () => {
          const box = el.querySelector('[data-mc=reply]');
          if (!box.value.trim()) { replyError.set(c.id, 'Write a reply first.'); renderComments(); el.querySelector('[data-mc=reply]')?.focus(); return; }
          const author = FB && !FB.hasReviewer() ? FB.setReviewer(el.querySelector('[data-mc=name]')?.value || '') : undefined;
          if (FB) FB.addReply(c, box.value, author); else { c.replies = c.replies || []; c.replies.push({ id: 'r-' + Date.now(), author: 'Reviewer', text: box.value, at: new Date().toISOString() }); }
          replyOpen.delete(c.id); replyError.delete(c.id); replyDrafts.delete(c.id); saveComments(); renderComments(); postPins();
        };
        const more = el.querySelector('[data-mc=more]');
        if (more) more.onclick = () => { expandedReplies.add(c.id); renderComments(); };
        const less = el.querySelector('[data-mc=less]');
        if (less) less.onclick = () => { expandedReplies.delete(c.id); renderComments(); };
        const delBtn = el.querySelector('[data-mc=del]');
        if (delBtn) delBtn.onclick = () => {
          confirmDelete.add(c.id); renderComments();
          cardFor(c.id)?.querySelector('[data-mc=del-yes]')?.focus();
        };
        const no = el.querySelector('[data-mc=del-no]');
        if (no) no.onclick = () => {
          confirmDelete.delete(c.id); renderComments();
          cardFor(c.id)?.querySelector('[data-mc=del]')?.focus();
        };
        const yes = el.querySelector('[data-mc=del-yes]');
        if (yes) yes.onclick = () => {
          if (FB) FB.remove(c); else c.deleted = true;
          confirmDelete.delete(c.id); selectedIds.delete(c.id); saveComments(); renderComments(); postPins();
        };
        el.querySelector('[data-mc=copy]').onclick = async e => {
          try { await navigator.clipboard.writeText(c.text); } catch {}
          const b = e.currentTarget; b.textContent = 'Copied'; setTimeout(() => b.textContent = 'Copy text', 1200);
        };
      });
      const dEl = $('c-list').querySelector('[data-draft]');
      if (dEl) {
        const ta = dEl.querySelector('[data-draft=text]');
        ta.oninput = () => { draft.text = ta.value; if (draft.error) { draft.error = ''; const err = dEl.querySelector('.c-error'); err.hidden = true; err.textContent = ''; } };
        ta.onkeydown = ev => { if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); dEl.querySelector('[data-draft=add]')?.click(); } };
        dEl.querySelector('[data-draft=add]').onclick = () => {
          const text = draft.text.trim();
          if (!text) { draft.error = 'Write a comment first.'; renderComments(); document.querySelector('[data-draft] textarea')?.focus(); return; }
          const author = FB && !FB.hasReviewer() ? FB.setReviewer(dEl.querySelector('[data-draft=name]')?.value || '') : undefined;
          const c = FB ? FB.add({ key: 'screen:' + draft.screen, frame: 'screen', x: draft.x, y: draft.y, component: draft.component, type: draft.type, text }, author)
            : { id: Date.now().toString(36), key: 'screen:' + draft.screen, frame: 'screen', x: draft.x, y: draft.y, component: draft.component, type: draft.type, text, done: false, at: new Date().toISOString(), replies: [] };
          if (!FB) comments.push(c);
          draft = null; selectedIds = new Set([c.id]); saveComments(); renderComments(); postPins();
        };
        dEl.querySelector('[data-draft=cancel]').onclick = () => { draft = null; renderComments(); };
      }
    }
    function postPins() {
      if (!frame.contentWindow) return;
      frame.contentWindow.postMessage({
        type: 'pins',
        list: current ? forScreen(current).filter(c => !c.deleted).map(c => ({ id: c.id, x: c.x, y: c.y, component: c.component, done: statusOf(c) === 'done', screen: current })) : [],
      }, TARGET);
      frame.contentWindow.postMessage({ type: 'select', ids: [...selectedIds] }, TARGET);
    }
    function addComment(d) { startDraft(d); }
    function exportComments() {
      const openN = comments.filter(c => !c.deleted && statusOf(c) !== 'done').length;
      const now = new Date();
      const appName = (document.title.split('—')[0] || document.getElementById('app-title').textContent || 'App').trim();
      let md = `# Mockup feedback — ${appName} — ${now.toISOString()}\n> ${openN} open items · ${comments.length} total\n`;
      const keys = [...new Set(comments.map(c => c.key))];
      keys.forEach(k => {
        const id = k.slice(7);
        const base = id.replace(/:mock$/, '');
        const title = byId(id)?.dataset.title || '(screen removed)';
        md += `\n## [${base}:mock] ${title}\n`;
        forScreen(id).filter(c => !c.deleted).forEach((c, i) => {
          const comp = c.component ? ` · component ${chipOf(c.component)}${c.missing ? " (Can't find this component)" : ''}` : '';
          md += `${i + 1}. ${statusOf(c) === 'done' ? '✅ ' : ''}**${c.type}**${comp} — ${(c.text || '(no details)').trim().replace(/\n+/g, ' ')}\n`;
        });
      });
      if (!comments.length) md += '\n(no comments yet)\n';
      const hidden = comments.filter(c => c.deleted).length;
      if (hidden) md += `\n_${hidden} deleted comment${hidden === 1 ? '' : 's'} hidden_\n`;
      return md;
    }
    document.addEventListener('click', e => {
      const f = e.target.closest('[data-mcf]');
      if (!f) return;
      mcFilter = f.dataset.mcf;
      document.querySelectorAll('[data-mcf]').forEach(b => b.setAttribute('aria-pressed', String(b === f)));
      renderComments();
    });
    $('c-sheet-toggle').onclick = () => {
      const open = document.body.classList.toggle('c-sheet-open');
      $('c-sheet-toggle').setAttribute('aria-pressed', String(open));
    };
    const footStatus = msg => {
      const el = $('c-foot-status'); if (!el) return;
      el.textContent = msg; el.classList.remove('hidden');
      clearTimeout(footTimer); footTimer = setTimeout(() => el.classList.add('hidden'), 6000);
    };
    if ($('c-import')) $('c-import').onclick = () => {
      if (!FB) return;
      const n = FB.localOnlyCount(); if (!n) return;
      const box = $('c-import-confirm');
      box.innerHTML = `<p>Import ${n} comment${n === 1 ? '' : 's'}?</p>
        <p>They are added to feedback/mock.json. Comments without an author show Reviewer. Comments with the same id are updated, not duplicated.</p>
        <div class="c-actions"><button type="button" class="c-btn c-btn-primary" data-import-go>Import comments</button><button type="button" class="c-btn" data-import-cancel>Cancel</button></div>`;
      box.classList.remove('hidden');
      box.querySelector('[data-import-go]')?.focus();
    };
    document.addEventListener('click', async e => {
      const go = e.target.closest('[data-import-go]');
      if (go && FB) {
        go.setAttribute('aria-busy', 'true');
        const res = await FB.importLocal();
        $('c-import-confirm').classList.add('hidden');
        if (res.ok && res.count) footStatus(`${res.count} comment${res.count === 1 ? '' : 's'} imported.`);
        else if (res.ok) footStatus('Nothing to import.');
        else footStatus('Could not save. Try again.');
        renderComments(); postPins();
        return;
      }
      if (e.target.closest('[data-import-cancel]')) { $('c-import-confirm').classList.add('hidden'); return; }
      if (e.target.closest('[data-identity-change]')) { identityEdit = true; renderComments(); return; }
      if (e.target.closest('[data-identity-save]') && FB) { FB.setReviewer($('c-name-edit')?.value || ''); identityEdit = false; renderComments(); return; }
      if (e.target.closest('[data-identity-cancel]')) { identityEdit = false; renderComments(); }
    });
    $('c-mode').onclick = () => {
      commentMode = !commentMode;
      $('c-mode').setAttribute('aria-pressed', String(commentMode));
      $('c-hint').classList.toggle('hidden', !commentMode);
      frame.contentWindow?.postMessage({ type: 'comment-mode', value: commentMode }, TARGET);
      // Move the keyboard into the screen so Tab reaches components, not the toolbar.
      if (commentMode) frame.focus();
    };
    // Tab/Enter pressed while the toolbar still has focus go to the frame's pick handler.
    document.addEventListener('keydown', e => {
      if (!commentMode || e.target.closest('select,input,textarea,#c-panel')) return;
      if (e.key === 'Tab') { e.preventDefault(); frame.contentWindow?.postMessage({ type: 'pick-move', dir: e.shiftKey ? -1 : 1 }, TARGET); }
    });
    $('c-export').onclick = () => { $('c-export-text').value = exportComments(); $('c-export-dialog').showModal(); };
    $('c-close-export').onclick = () => $('c-export-dialog').close();
    $('c-copy').onclick = async () => {
      const t = $('c-export-text');
      try { await navigator.clipboard.writeText(t.value); } catch { t.select(); document.execCommand('copy'); }
      $('c-copy').textContent = 'Copied'; setTimeout(() => $('c-copy').textContent = 'Copy text', 1200);
    };
    $('c-download').onclick = () => {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([$('c-export-text').value], { type: 'text/markdown' }));
      a.download = 'mockup-feedback.md'; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    };
    $('c-clear-done').onclick = () => {
      comments.filter(c => !c.deleted && statusOf(c) === 'done').forEach(c => FB ? FB.remove(c) : (c.deleted = true));
      saveComments(); renderComments(); postPins(); $('c-export-text').value = exportComments();
    };

    window.addEventListener('message', e => {
      if (e.source !== frame.contentWindow || (!FILE && e.origin !== location.origin)) return;
      const d = e.data || {};
      if (d.type === 'screen' && d.id !== current && byId(d.id)) { sync(d.id, 'push'); postPins(); }
      if (d.type === 'goto') {
        const raw = String(d.id || '');
        if (!raw) return;
        const target = raw.endsWith(':mock') ? raw : raw + ':mock';
        if (!byId(target)) {
          showProtoToast('This screen is not part of the prototype', 2500);
          console.warn('data-goto target not found:', raw);
          return;
        }
        const stateSelect = $('state-select');
        const knownState = d.state && stateSelect && [...stateSelect.options].some(o => o.value === d.state);
        if (d.state && !knownState) console.warn('data-goto-state not found, using default:', d.state);
        const stateName = knownState ? d.state : 'default';
        if (stateSelect) stateSelect.value = stateName;
        sync(target, 'push', stateName);
        frame.contentWindow?.postMessage({ type: 'go', id: target }, TARGET);
        if (stateName !== 'default' || d.state) frame.contentWindow?.postMessage({ type: 'state', value: stateName }, TARGET);
        postPins();
        return;
      }
      if (d.type === 'goto-none') { showProtoToast('Not part of this prototype', 2000); return; }
      if (d.type === 'exit-request') {
        if (proto) { if (runnerActive()) openProtoExitDialog(); else exitPrototype(); }
        return;
      }
      if (d.type === 'runner-click') { notifyRunner('click', { control: Boolean(d.control) }); return; }
      if (d.type === 'task-success') { notifyRunner('task-success', { marker: d.marker }); return; }
      if (d.type === 'comment-add') addComment(d);
      if (d.type === 'comment-focus') cardFor(d.id)?.querySelector('textarea')?.focus();
      if (d.type === 'comment-group') {
        selectedIds = new Set(d.ids || []); postSelect();
        const first = (d.ids || [])[0];
        if (first) cardFor(first)?.scrollIntoView({ block: 'center' });
      }
      if (d.type === 'clear-selection') { selectedIds = new Set(); postSelect(); }
      if (d.type === 'pins-missing') {
        const next = new Set(d.ids || []);
        const changed = next.size !== missingIds.size || [...next].some(id => !missingIds.has(id));
        if (changed) { missingIds = next; renderComments(); }
      }
    });
    frame.addEventListener('load', () => {
      frame.contentWindow.postMessage({ type: 'state', value: $('state-select').value }, TARGET);
      frame.contentWindow.postMessage({ type: 'anno', value: $('anno-toggle').checked }, TARGET);
      frame.contentWindow.postMessage({ type: 'theme', value: themeSel.value }, TARGET);
      frame.contentWindow.postMessage({ type: 'go', id: current }, TARGET);
      frame.contentWindow.postMessage({ type: 'comment-mode', value: commentMode }, TARGET);
      frame.contentWindow.postMessage({ type: 'prototype', value: proto }, TARGET);
      postPins();
    });
    sel.onchange = () => showScreen(sel.value);
    document.querySelectorAll('[data-vp]').forEach(b => b.onclick = () => setViewport(b.dataset.vp, true));
    // Theme picker — apply locally (persists) and inside the frame
    const themeSel = $('theme-select');
    Object.keys(THEMES).forEach(n => { const o = document.createElement('option'); o.value = n; o.textContent = n; themeSel.appendChild(o); });
    themeSel.value = storedTheme();
    themeSel.onchange = () => { applyTheme(themeSel.value); frame.contentWindow?.postMessage({ type: 'theme', value: themeSel.value }, TARGET); };
    // Realtime bridge: any --c-* change on the shell document (theme picker, live design-tool
    // edits on :root) is mirrored into the frame — CSS does not cross the iframe boundary.
    let varRaf = 0;
    const postVars = () => {
      cancelAnimationFrame(varRaf);
      varRaf = requestAnimationFrame(() => {
        if (!frame.contentWindow) return;
        const cs = getComputedStyle(document.documentElement);
        const map = {};
        for (const t of TOKEN_KEYS) { const v = cs.getPropertyValue('--c-' + t).trim(); if (v) map[t] = v; }
        frame.contentWindow?.postMessage({ type: 'theme-vars', map }, TARGET);
      });
    };
    new MutationObserver(postVars).observe(document.documentElement, { attributes: true, attributeFilter: ['style'] });
    const defaultsEl = document.getElementById('theme-defaults');
    if (defaultsEl) new MutationObserver(postVars).observe(defaultsEl, { characterData: true, childList: true, subtree: true });
    postVars();
    $('state-select').onchange = e => frame.contentWindow.postMessage({ type: 'state', value: e.target.value }, TARGET);
    $('anno-toggle').onchange = e => frame.contentWindow.postMessage({ type: 'anno', value: e.target.checked }, TARGET);
    $('notes-toggle').onchange = e => shell.classList.toggle('no-notes', !e.target.checked);
    $('tb-toggle').onclick = () => { const c = tb.classList.toggle('collapsed'); $('tb-toggle').textContent = c ? '▸' : '▾'; $('tb-toggle').setAttribute('aria-expanded', String(!c)); };
    document.addEventListener('keydown', e => {
      if (e.target.closest('select,input,textarea')) return;
      if (e.key === 'Escape' && $('c-import-confirm') && !$('c-import-confirm').classList.contains('hidden')) {
        $('c-import-confirm').classList.add('hidden'); $('c-import')?.focus(); e.preventDefault(); return;
      }
      if (e.key === 'Escape' && confirmDelete.size) {
        const id = [...confirmDelete][0]; confirmDelete.clear(); renderComments();
        cardFor(id)?.querySelector('[data-mc=del]')?.focus();
        e.preventDefault();
        return;
      }
      if (e.key === 'ArrowRight') step(1);
      if (e.key === 'ArrowLeft') step(-1);
      if (e.key === 'c' || e.key === 'C') $('c-mode').click();
      if (e.key === 'Escape' && commentMode) $('c-mode').click();
      else if (e.key === 'Escape' && selectedIds.size) { selectedIds = new Set(); postSelect(); }
    });

    renderComponentGallery();
    const start = firstId();
    sync(start, 'replace');
    applyPrototype(proto);
    if ($('run-session')) $('run-session').onclick = () => {
      const url = new URL(location.href);
      url.searchParams.set('prototype', '1');
      url.searchParams.set('session', '1');
      url.searchParams.set('device', protoDevices.includes(vp) ? vp : 'desktop');
      window.open(url.toString(), 'dkModerator', 'width=460,height=960');
    };
    if ($('proto-open')) $('proto-open').onclick = () => {
      const url = new URL(location.href);
      url.searchParams.set('prototype', '1');
      url.searchParams.set('device', protoDevices.includes(vp) ? vp : protoDevice);
      location.href = url.toString();
    };
    if ($('proto-exit')) $('proto-exit').onclick = () => {
      if (runnerActive()) {
        if (openProtoExitDialog()) return;
      }
      exitPrototype();
    };
    if ($('proto-keep')) $('proto-keep').onclick = () => $('proto-exit-dialog')?.close();
    if ($('proto-end')) $('proto-end').onclick = () => {
      if (runnerTask) runnerSend('abandon');
      $('proto-exit-dialog')?.close(); exitPrototype();
    };
    document.addEventListener('keydown', e => {
      if (e.key !== 'Escape' || !proto) return;
      if (runnerActive()) { openProtoExitDialog(); return; } // a running task exits only through Exit + confirm
      if (document.querySelector('dialog[open], [role="dialog"]:not([hidden])')) return;
      exitPrototype();
    });
    window.addEventListener('popstate', e => {
      const st = e.state || {};
      const id = st.screen || (location.hash.slice(1) ? location.hash.slice(1) + ':mock' : '');
      if (!id || !byId(id)) return;
      sync(id, 'none', st.state);
      frame.contentWindow?.postMessage({ type: 'go', id }, TARGET);
      if (st.state) frame.contentWindow?.postMessage({ type: 'state', value: st.state }, TARGET);
      postPins();
    });
    saveComments();
    frame.src = location.pathname.split('/').pop() + '?frame=1#' + start;
    setTbh();
  }

  });
})();
