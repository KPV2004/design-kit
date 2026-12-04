/* ============================================================
   Wireframe engine — do not edit per project.
   Reads from wireframes.html:
     const WF = { app, version }                    (config)
     <template id data-title data-module data-device data-notes>   (screens)
       frames inside a template: .frame-desktop / .frame-tablet / .frame-mobile
     <script type="text/plain" class="diagram" data-title>         (diagrams)
   Provides: overview grid, single-screen view with zoom/pan, Diagrams page,
   Components page (every .wf-* block with copyable markup),
   pinned feedback comments (localStorage) and markdown export.
   Global API used by screen markup: showScreen('id')
   ============================================================ */
(function () {
  'use strict';

  /* ---------- 1. Skeleton (toolbar, views, dialog) ---------- */
  const SKELETON = `
<div id="tb" class="rv-bar">
  <div class="rv-brand"><span class="rv-mark" aria-hidden="true">◈</span><span id="tb-title" class="rv-app"></span></div>
  <div id="view-ctl" class="rv-group" role="group" aria-label="View">
    <button type="button" data-act="screens" class="rv-seg on">Screens</button>
    <button type="button" data-act="overview" class="rv-seg">Overview</button>
    <button type="button" data-act="diagrams" class="rv-seg">Diagrams</button>
    <button type="button" data-act="components" class="rv-seg">Components</button>
  </div>
  <div class="rv-group rv-screens">
    <button type="button" data-act="prev" aria-label="Previous screen" class="rv-icon">◀</button>
    <select id="screen-select" aria-label="Screen" class="rv-select"></select>
    <button type="button" data-act="next" aria-label="Next screen" class="rv-icon">▶</button>
  </div>
  <div id="dev-ctl" class="rv-group" role="group" aria-label="Device">
    <button type="button" data-dev="all" class="rv-seg">All</button><button type="button" data-dev="desktop" class="rv-seg">Desktop</button><button type="button" data-dev="tablet" class="rv-seg">Tablet</button><button type="button" data-dev="mobile" class="rv-seg">Mobile</button>
  </div>
  <div id="zoom-ctl" class="rv-group rv-zoom" role="group" aria-label="Zoom">
    <button type="button" data-act="zoom-out" aria-label="Zoom out (-)" class="rv-icon">−</button>
    <button type="button" data-act="zoom-fit" id="zoom-label" class="rv-seg">Fit</button>
    <button type="button" data-act="zoom-100" class="rv-seg">100 percent</button>
    <button type="button" data-act="zoom-in" aria-label="Zoom in (+)" class="rv-icon">+</button>
  </div>
  <div class="rv-spacer"></div>
  <button id="c-mode" type="button" class="rv-btn cmode" aria-pressed="false" title="Comment mode (C)">Comments <span id="c-count" class="rv-n">0</span></button>
  <button type="button" data-act="export" class="rv-btn" title="Export comments as markdown">Export</button>
  <button id="s-sheet-toggle" type="button" class="rv-btn sheet-toggle" aria-pressed="false" aria-controls="s-comments-panel">Comments <span id="c-count-m" class="rv-n">0</span></button>
  <label class="rv-check"><input type="checkbox" id="anno-toggle" checked> Notes</label>
  <label id="thumb-ctl" class="rv-check">Thumbnails <input type="range" id="thumb-zoom" min="0.15" max="0.6" step="0.05" aria-label="Thumbnail size"></label>
  <span id="c-warn" class="rv-warn hidden">Can't save in this browser — export before closing the page</span>
  <span id="c-hint" class="rv-hint hidden">Comment mode on · Click a component to attach a comment · C toggles · Esc clears</span>
</div>

<div id="overview" class="view p-6"><div id="modules" class="space-y-8"></div></div>

<div id="diagrams" class="view p-6">
  <div class="flex gap-6 items-start">
    <nav id="dg-list" class="w-56 shrink-0 space-y-1 text-sm"></nav>
    <div class="flex-1 min-w-0">
      <h2 id="dg-title" class="font-semibold text-lg"></h2>
      <p class="text-xs text-slate-500 mb-2">Boxes matching a screen ID are clickable — click to open that wireframe</p>
      <div id="dg-wrap" class="zoom-wrap"><div id="dg-outer"><div id="dg-inner" class="zoom-inner"><div id="dg-graph"></div></div></div></div>
    </div>
    <aside class="w-80 shrink-0 bg-white rounded-lg p-4 text-sm">
      <div class="flex items-center justify-between mb-2"><h3 class="font-semibold">Comments on this diagram</h3>
        <button class="text-xs underline" data-act="add-general">+ Add comment</button></div>
      <div id="dg-comments" class="space-y-2"></div>
    </aside>
  </div>
</div>

<div id="components" class="view p-6">
  <div class="flex gap-6 items-start">
    <nav id="cp-nav" class="w-48 shrink-0 space-y-1 text-sm sticky" style="top:calc(var(--tbh,48px) + 24px)"></nav>
    <div class="flex-1 min-w-0 space-y-8">
      <div><h2 class="font-semibold text-lg">Wireframe components</h2>
        <p class="text-xs text-slate-500">Grayscale building blocks from _engine/wireframe.css. Compose screens from these; click Copy to grab the markup. Hi-fi equivalents (mk-*) are on the mock's Design system page.</p></div>
      <div id="cp-groups" class="space-y-8"></div>
    </div>
  </div>
</div>

<div id="single" class="view p-6">
  <div class="flex gap-6 items-start">
    <div id="sg-wrap" class="zoom-wrap flex-1 min-w-0"><div id="sg-outer"><div id="sg-inner" class="zoom-inner"></div></div></div>
    <div id="sg-warn" class="canvas-warn hidden" role="status"></div>
    <aside id="s-comments-panel" class="rv-panel" aria-label="Comments">
    <div class="rv-panel-head">
      <div class="rv-panel-title"><h2>Comments</h2><span id="s-count" class="rv-count" aria-live="polite"></span></div>
      <div class="rv-mode-row"><p class="rv-mode" data-feedback-mode data-state="local" aria-live="polite">This browser only</p><button type="button" class="rv-retry hidden" data-feedback-retry>Retry</button></div>
      <p class="rv-identity hidden" id="s-identity"></p>
      <div class="c-filters" role="group" aria-label="Comment filter">
        <button type="button" data-cf="open" aria-pressed="true">Open</button>
        <button type="button" data-cf="done" aria-pressed="false">Done</button>
        <button type="button" data-cf="all" aria-pressed="false">All</button>
      </div>
      <p class="rv-meta" id="s-meta"></p>
      <p id="s-missing" class="rv-missing hidden"></p>
      <details class="rv-notes"><summary>Notes</summary><div id="s-notes"></div></details>
      <p class="rv-help">Comment mode: click a component to add a comment · Tab to pick with the keyboard</p>
    </div>
    <div id="s-comments" class="rv-list"></div>
    <div class="rv-foot">
      <button type="button" id="s-import" class="rv-import hidden" data-feedback-import>Import browser comments (0)</button>
      <div id="s-import-confirm" class="c-import-confirm hidden"></div>
      <p id="s-foot-status" class="rv-foot-status hidden" role="status"></p>
    </div>
  </aside>
  </div>
</div>

<dialog id="export" class="rounded-lg p-0 w-[min(720px,95vw)] backdrop:bg-black/40">
  <div class="p-5 space-y-3">
    <h2 class="font-semibold text-lg">Export comments</h2>
    <p class="text-sm text-slate-500">Paste this into a chat with Claude, or download the .md and attach it — Claude applies every item to all affected files</p>
    <textarea id="export-text" class="w-full h-80 border rounded p-2 font-mono text-xs" readonly></textarea>
    <div class="flex flex-wrap gap-2 justify-end">
      <button class="border rounded px-3 py-1.5" data-act="clear-done">Clear done items</button>
      <button class="border rounded px-3 py-1.5" data-act="download">Download .md</button>
      <button class="bg-slate-800 text-white rounded px-3 py-1.5" data-act="copy" id="copy-btn">Copy</button>
      <button class="border rounded px-3 py-1.5" data-act="close-export">Close</button>
    </div>
  </div>
</dialog>`;


  /* ---------- 0. Component catalog (Components page) — keep in sync with wireframe.css ---------- */
  const COMPONENTS = [
    ['Text & media', [
      ['Headings & text', '.wf-h1 .wf-h2 .wf-text .wf-muted', `<div class="wf-h1">Purchase orders</div>
<div class="wf-h2">Line items</div>
<p class="wf-text">Body copy with real words where they matter</p>
<p class="wf-muted">Helper or meta text</p>`],
      ['Placeholder lines', '.wf-line(.sm|.lg)', `<div class="space-y-2"><div class="wf-line lg w-1/2"></div><div class="wf-line"></div><div class="wf-line w-5/6"></div><div class="wf-line sm w-2/3"></div></div>`],
      ['Image / icon', '.wf-img .wf-icon(.lg|.round)', `<div class="flex items-center gap-3"><div class="wf-img h-16 w-24"></div><span class="wf-icon"></span><span class="wf-icon lg"></span><span class="wf-icon lg round"></span></div>`],
      ['Avatar', '.wf-avatar(.lg)', `<div class="flex items-center gap-2"><span class="wf-avatar">SK</span><span class="wf-avatar lg">NP</span></div>`],
      ['Divider', '.wf-divider', `<div class="wf-divider"></div>`],
    ]],
    ['Buttons', [
      ['Variants', '.wf-btn(.primary|.ghost|.danger)', `<div class="flex flex-wrap gap-2"><button class="wf-btn primary">Save</button><button class="wf-btn">Cancel</button><button class="wf-btn ghost">View all</button><button class="wf-btn danger">Delete</button></div>`],
      ['Sizes & states', '.sm .lg :disabled .loading', `<div class="flex flex-wrap items-center gap-2"><button class="wf-btn primary sm">Small</button><button class="wf-btn primary lg">Large 44px</button><button class="wf-btn primary" disabled>Disabled</button><button class="wf-btn primary loading">Saving…</button></div>`],
      ['Icon button', '.wf-icon-btn', `<div class="flex gap-2"><button class="wf-icon-btn" aria-label="Edit"><span class="wf-icon"></span></button><button class="wf-icon-btn" aria-label="More"><span class="wf-icon round"></span></button></div>`],
      ['Floating action (mobile)', '.wf-fab', `<div class="relative h-24"><div class="wf-fab" style="bottom:8px">+</div></div>`],
    ]],
    ['Form controls', [
      ['Text field', '.wf-label .wf-input .wf-help .wf-req', `<div><div class="wf-label wf-req">Supplier</div><div class="wf-input">Siam Steel Co., Ltd.</div><div class="wf-help">As shown on the tax invoice</div></div>`],
      ['Field states', '.wf-input.focus .error .disabled + .wf-error', `<div class="grid grid-cols-3 gap-3">
  <div><div class="wf-label">Focus</div><div class="wf-input focus"></div></div>
  <div><div class="wf-label">Error</div><div class="wf-input error"></div><div class="wf-error">Enter an amount above 0</div></div>
  <div><div class="wf-label">Disabled</div><div class="wf-input disabled"></div></div>
</div>`],
      ['Select / search / textarea', '.wf-select .wf-search .wf-textarea', `<div class="grid grid-cols-3 gap-3"><div class="wf-input wf-select">All statuses</div><div class="wf-input wf-search">Search PO no.</div><div class="wf-input wf-textarea">Notes</div></div>`],
      ['Checkbox / radio / toggle', '.wf-check .wf-radio .wf-toggle (.on)', `<div class="flex flex-wrap gap-4"><span class="wf-check on">Selected</span><span class="wf-check">Not selected</span><span class="wf-radio on">Option A</span><span class="wf-radio">Option B</span><span class="wf-toggle on">Notifications</span><span class="wf-toggle">Dark mode</span></div>`],
      ['Filter chips', '.wf-chip(.on)', `<div class="flex gap-2"><span class="wf-chip on">Pending</span><span class="wf-chip">Approved</span><span class="wf-chip">Rejected</span></div>`],
    ]],
    ['Data display', [
      ['Table', '.wf-table (.num, tr.sel)', `<table class="wf-table"><thead><tr><th><span class="wf-check"></span></th><th>PO no.</th><th>Supplier</th><th class="num">Amount (THB)</th><th>Status</th></tr></thead>
<tbody><tr class="sel"><td><span class="wf-check on"></span></td><td>PO-2611-0042</td><td>Siam Steel Co., Ltd.</td><td class="num">128,450.00</td><td><span class="wf-badge">Pending</span></td></tr>
<tr><td><span class="wf-check"></span></td><td>PO-2611-0041</td><td><div class="wf-line w-24"></div></td><td class="num">9,900.00</td><td><span class="wf-badge solid">Approved</span></td></tr></tbody></table>`],
      ['Badges', '.wf-badge(.solid|.dashed)', `<div class="flex gap-2"><span class="wf-badge">Pending</span><span class="wf-badge solid">Approved</span><span class="wf-badge dashed">Draft</span></div>`],
      ['Card', '.wf-card', `<div class="wf-card space-y-2 w-72"><div class="wf-h2">Card title</div><div class="wf-line"></div><div class="wf-line w-2/3"></div><button class="wf-btn sm">Action</button></div>`],
      ['KPI stat', '.wf-stat', `<div class="grid grid-cols-3 gap-3"><div class="wf-stat"><span class="wf-muted">Open POs</span><b>128</b></div><div class="wf-stat"><span class="wf-muted">Awaiting approval</span><b>14</b></div><div class="wf-stat"><span class="wf-muted">Spend this month</span><b>2.4M</b></div></div>`],
      ['Charts', '.wf-chart(.line|.pie) > i', `<div class="flex gap-6 items-end"><div class="wf-chart w-60"><i style="height:40%"></i><i style="height:70%"></i><i style="height:55%"></i><i style="height:90%"></i></div><div class="wf-chart line w-60"></div><div class="wf-chart pie"></div></div>`],
      ['Progress', '.wf-progress > i', `<div class="wf-progress w-64"><i style="width:60%"></i></div>`],
      ['List', '.wf-list', `<div class="wf-list w-80"><div><span class="wf-avatar">SK</span><div class="flex-1"><div class="wf-text">Somchai K.</div><div class="wf-muted">Requested 2 items</div></div><span class="wf-badge">New</span></div><div><span class="wf-avatar">NP</span><div class="flex-1"><div class="wf-line w-2/3"></div></div></div></div>`],
    ]],
    ['Navigation', [
      ['Top bar', '.wf-topbar', `<div class="wf-topbar"><div class="wf-img h-6 w-20"></div><div class="wf-input wf-search flex-1 max-w-xs">Search</div><span class="ml-auto wf-icon round"></span><span class="wf-avatar">SK</span></div>`],
      ['Sidebar', '.wf-sidebar .wf-nav-item(.active)', `<div class="wf-sidebar" style="height:180px"><div class="wf-nav-item active"><span class="wf-icon"></span>Purchase orders</div><div class="wf-nav-item"><span class="wf-icon"></span>Suppliers</div><div class="wf-nav-item"><span class="wf-icon"></span>Reports</div></div>`],
      ['Tabs', '.wf-tabs .wf-tab(.active)', `<div class="wf-tabs"><div class="wf-tab active">Details</div><div class="wf-tab">Line items (4)</div><div class="wf-tab">History</div></div>`],
      ['Breadcrumb', '.wf-breadcrumb', `<nav class="wf-breadcrumb"><span>Purchasing</span><span>Purchase orders</span><span>PO-2611-0042</span></nav>`],
      ['Pagination', '.wf-pagination', `<div class="wf-pagination"><span>‹</span><span class="active">1</span><span>2</span><span>3</span><span>…</span><span>249</span><span>›</span><span class="wf-muted ml-2">1–50 of 12,431</span></div>`],
      ['Stepper', '.wf-stepper (data-step, .done|.active)', `<div class="wf-stepper"><span class="done" data-step="1">Details</span><span class="active" data-step="2">Items</span><span data-step="3">Review</span></div>`],
      ['Mobile app bar + tab bar', '.wf-appbar .wf-tabbar', `<div class="relative h-40 border-2 border-slate-300 rounded-[30px] overflow-hidden"><div class="wf-appbar"><span class="wf-icon"></span><div class="wf-h2">Orders</div></div><div class="wf-tabbar"><span class="active"><span class="wf-icon"></span>Home</span><span><span class="wf-icon"></span>Orders</span><span><span class="wf-icon"></span>Profile</span></div></div>`],
    ]],
    ['Overlays & feedback', [
      ['Modal (confirm)', '.wf-overlay > .wf-modal', `<div class="relative h-56"><div class="wf-overlay"><div class="wf-modal space-y-3"><div class="wf-h2">Delete PO-2611-0042?</div><p class="wf-text">The order and its 4 line items are removed. This can't be undone.</p><div class="flex justify-end gap-2"><button class="wf-btn">Cancel</button><button class="wf-btn danger">Delete order</button></div></div></div></div>`],
      ['Bottom sheet (mobile)', '.wf-overlay.bottom > .wf-sheet', `<div class="relative h-56"><div class="wf-overlay bottom"><div class="wf-sheet space-y-2"><div class="wf-h2">Sort by</div><span class="wf-radio on">Newest first</span><br><span class="wf-radio">Amount</span></div></div></div>`],
      ['Menu', '.wf-menu', `<div class="wf-menu"><div class="active">Edit</div><div>Duplicate</div><div class="wf-divider my-1"></div><div>Delete</div></div>`],
      ['Banner', '.wf-banner(.error)', `<div class="space-y-2"><div class="wf-banner"><span class="wf-icon round"></span>Approval limit is 500,000 THB per order</div><div class="wf-banner error"><span class="wf-icon round"></span>Couldn't load orders. <u>Retry</u></div></div>`],
      ['Toast & tooltip', '.wf-toast .wf-tooltip', `<div class="flex items-center gap-4"><div class="wf-toast">Order saved <u>Undo</u></div><span class="wf-tooltip">Export to Excel</span></div>`],
    ]],
    ['States', [
      ['Loading skeleton', '.wf-skeleton .wf-spinner', `<div class="flex gap-4 items-center"><div class="flex-1 space-y-2"><div class="wf-skeleton w-1/3"></div><div class="wf-skeleton"></div><div class="wf-skeleton"></div></div><span class="wf-spinner"></span></div>`],
      ['Empty state', '.wf-empty', `<div class="wf-empty"><div class="wf-h2">No purchase orders yet</div><p class="wf-muted">Create your first order to start tracking spend</p><button class="wf-btn primary">+ New order</button></div>`],
    ]],
  ];

  document.addEventListener('DOMContentLoaded', init);

  function init() {
    document.body.classList.add('bg-slate-100', 'text-slate-700', 'font-sans');
    document.body.insertAdjacentHTML('afterbegin', SKELETON);
    const $ = id => document.getElementById(id);
    // `const WF` in the content file is a global lexical binding (not on window)
    const cfg = (typeof WF !== 'undefined' && WF) || { app: 'App', version: '1.0' };

    /* ---------- 2. Content model ---------- */
    const tpls = [...document.querySelectorAll('template[id]')];
    const ids = tpls.map(t => t.id);
    const tplById = id => tpls.find(t => t.id === id);
    const diagrams = [...document.querySelectorAll('script.diagram')].map(s => ({ title: s.dataset.title, def: s.textContent.trim() }));
    let current = null, currentDiagram = null, commentMode = false, selectedIds = new Set(), hoverIds = new Set();
    $('tb-title').textContent = `${cfg.app} wireframes v${cfg.version}`;
    document.title = `${cfg.app} — Wireframes v${cfg.version}`;
    const setTbh = () => document.documentElement.style.setProperty('--tbh', $('tb').offsetHeight + 'px');
    new ResizeObserver(setTbh).observe($('tb'));

    /* ---------- 2b. Device filter ---------- */
    const FRAMES = '.frame-desktop,.frame-tablet,.frame-mobile';
    const DEVICES = ['all', 'desktop', 'tablet', 'mobile'];
    const DEV_NAME = { desktop: 'Desktop', tablet: 'Tablet', mobile: 'Mobile' };
    const deviceOf = f => f.classList.contains('frame-mobile') ? 'mobile' : f.classList.contains('frame-tablet') ? 'tablet' : 'desktop';
    let devFilter = 'all';
    try { devFilter = DEVICES.includes(localStorage.getItem('wf-device')) ? localStorage.getItem('wf-device') : 'all'; } catch {}
    const hasDevice = root => devFilter === 'all' || [...root.querySelectorAll(FRAMES)].some(f => deviceOf(f) === devFilter);
    const emptyNote = (big) => {
      const d = document.createElement('div'); d.className = 'dev-empty';
      d.innerHTML = big ? '—' : `No ${DEV_NAME[devFilter]} frame on this screen<br><button class="underline mt-2" data-dev="all">Show all</button>`;
      return d;
    };
    function setDevice(dev) {
      devFilter = dev;
      try { localStorage.setItem('wf-device', dev); } catch {}
      DEVICES.forEach(d => document.body.classList.toggle('dev-' + d, d === dev && d !== 'all'));
      document.querySelectorAll('[data-dev]').forEach(b => b.matches('.seg') && b.setAttribute('aria-pressed', String(b.dataset.dev === dev)));
      if (current) { markEmptyStage(); zSingle.fit(); }
      else if (document.getElementById('overview').classList.contains('active')) showOverview();
    }
    function markEmptyStage() {
      $('sg-inner').querySelector(':scope > .dev-empty')?.remove();
      if (!hasDevice($('sg-inner'))) $('sg-inner').appendChild(emptyNote(false));
    }

    /* ---------- 3. Zoom & pan ---------- */
    const ZMIN = 0.1, ZMAX = 3;
    function makeZoom(wrap, outer, inner) {
      let mode = 'fit', z = 1;
      const natural = () => { inner.style.transform = 'none'; return { w: inner.scrollWidth, h: inner.scrollHeight }; };
      function apply() {
        const n = natural();
        if (mode === 'fit') z = Math.min(1, (wrap.clientWidth - 4) / n.w);
        z = Math.max(ZMIN, Math.min(ZMAX, z));
        inner.style.transform = `scale(${z})`;
        inner.style.setProperty('--ps', (1 / z).toFixed(3));
        outer.style.width = n.w * z + 'px'; outer.style.height = n.h * z + 'px';
        $('zoom-label').textContent = mode === 'fit' ? `Fit ${Math.round(z * 100)}%` : `${Math.round(z * 100)}%`;
      }
      function set(next, anchor) {
        const r = wrap.getBoundingClientRect();
        const ax = anchor ? anchor.clientX - r.left : wrap.clientWidth / 2;
        const ay = anchor ? anchor.clientY - r.top : wrap.clientHeight / 2;
        const px = (wrap.scrollLeft + ax) / z, py = (wrap.scrollTop + ay) / z;
        mode = 'manual'; z = Math.max(ZMIN, Math.min(ZMAX, next)); apply();
        wrap.scrollLeft = px * z - ax; wrap.scrollTop = py * z - ay;
      }
      wrap.addEventListener('wheel', e => {
        if (!(e.ctrlKey || e.metaKey)) return;
        e.preventDefault(); set(z * Math.exp(-e.deltaY * 0.0025), e);
      }, { passive: false });
      // Space + drag (or middle mouse) to pan
      let drag = null;
      wrap.addEventListener('mousedown', e => {
        if (!(document.body.classList.contains('space-held') || e.button === 1)) return;
        e.preventDefault(); drag = { x: e.clientX, y: e.clientY, l: wrap.scrollLeft, t: wrap.scrollTop }; wrap.classList.add('panning');
      });
      window.addEventListener('mousemove', e => { if (drag) { wrap.scrollLeft = drag.l - (e.clientX - drag.x); wrap.scrollTop = drag.t - (e.clientY - drag.y); } });
      window.addEventListener('mouseup', () => { drag = null; wrap.classList.remove('panning'); });
      new ResizeObserver(() => { if (wrap.offsetParent) apply(); }).observe(wrap);
      return { apply, set, fit() { mode = 'fit'; apply(); wrap.scrollTo(0, 0); }, by(f) { set(z * f); }, get z() { return z; } };
    }
    const zSingle = makeZoom($('sg-wrap'), $('sg-outer'), $('sg-inner'));
    const zDiagram = makeZoom($('dg-wrap'), $('dg-outer'), $('dg-inner'));
    const activeZoom = () => current ? zSingle : currentDiagram != null ? zDiagram : null;
    const STEPS = [0.1, 0.25, 0.33, 0.5, 0.67, 0.75, 0.9, 1, 1.25, 1.5, 2, 3];
    const stepZoom = dir => { const zm = activeZoom(); if (!zm) return;
      const next = dir > 0 ? STEPS.find(s => s > zm.z + 0.001) : [...STEPS].reverse().find(s => s < zm.z - 0.001);
      if (next) zm.set(next); };

    /* ---------- 4. Feedback storage (3.2 shared/local via feedback.js) ---------- */
    const STORE = 'wf-feedback:' + location.pathname;
    const FB = window.DesignKitFeedback;
    let comments = FB ? FB.init({ page: 'wireframes', storeKey: STORE, onChange: () => { if (typeof refreshComments === 'function') refreshComments(false); } }) : [];
    if (!FB) {
      try { comments = JSON.parse(localStorage.getItem(STORE) || '[]'); } catch { $('c-warn').classList.remove('hidden'); }
    }
    const statusOf = c => FB ? FB.statusOf(c) : (c.status || (c.done ? 'done' : 'open'));
    function save() {
      if (FB) FB.save();
      else { try { localStorage.setItem(STORE, JSON.stringify(comments)); } catch { $('c-warn').classList.remove('hidden'); } }
      const open = comments.filter(c => !c.deleted && statusOf(c) !== 'done').length;
      $('c-count').textContent = open;
      const m = $('c-count-m');
      if (m) m.textContent = open;
    }
    const keyOf = () => current ? 'screen:' + current : currentDiagram != null ? 'diagram:' + diagrams[currentDiagram].title : null;
    let commentFilter = 'open';
    let draft = null, identityEdit = false, footTimer = 0;
    let replyOpen = new Set(), replyError = new Map(), replyDrafts = new Map(), expandedReplies = new Set(), confirmDelete = new Set();
    const listFor = key => comments.filter(c => c.key === key);
    const shownFor = list => list.filter(c => !c.deleted && (commentFilter === 'all' ? true : commentFilter === 'done' ? statusOf(c) === 'done' : statusOf(c) !== 'done'));
    const TYPES = ['Fix', 'Question', 'Add', 'Remove'];
    const esc = t => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
    // Comment ids go into selectors; only the generated shape is allowed, never raw user data.
    const SAFE_ID = /^[A-Za-z0-9_-]+$/;
    const cardFor = id => SAFE_ID.test(String(id)) ? document.querySelector(`.c-item[data-cid="${id}"]`) : null;
    const STABLE = /^(wf-|mk-)/;
    const HOVERCLASS = 'comp-hover';
    // Classes/attributes the engine adds while picking or hovering are not part of the design.
    const RUNTIME_CLASS = /^(pick|wf-pick|mk-pick|comp-hover|wf-comp-hover|mk-comp-hover)$/;
    const stableClass = c => STABLE.test(c) && !RUNTIME_CLASS.test(c);
    const runtimeData = n => n === 'data-wf-tab' || n === 'data-mk-tab';

    /** The fallback path: tag + classes, one nth-of-type step per ancestor, up to the frame. */
    function selectorFor(el, frame) {
      const parts = [];
      let node = el;
      while (node && node !== frame && node.nodeType === 1 && parts.length < 6) {
        let part = node.tagName.toLowerCase();
        const cls = [...node.classList].filter(stableClass);
        if (cls.length) part += '.' + cls.map(c => CSS.escape(c)).join('.');
        else if (node.id) part = '#' + CSS.escape(node.id);
        else {
          const same = [...(node.parentElement?.children || [])].filter(x => x.tagName === node.tagName);
          if (same.length > 1) part += `:nth-of-type(${same.indexOf(node) + 1})`;
        }
        parts.unshift(part);
        node = node.parentElement;
      }
      return parts.join(' > ');
    }

    /**
     * A component's name comes from its field, never from text the user typed or sample content:
     * aria-label → aria-labelledby → <label for> / wrapping label → placeholder →
     * the nearest .wf-label / .mk-label → '' (callers fall back to the class).
     */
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


    /**
     * The stable identity of a component for a comment: its id, its data-* attributes and the
     * wf- and mk- classes it is made of, plus a field label and a CSS path as the last resort.
     */
    function componentOf(el, frame) {
      if (!el || el === frame) return null;
      const data = {};
      for (const a of el.attributes) {
        if (a.name.startsWith('data-') && !a.name.startsWith('data-c') && a.name !== 'data-frame' && !runtimeData(a.name)) data[a.name] = a.value;
      }
      const classes = [...el.classList].filter(stableClass).sort();
      // No field name: the chip/export show the class alone, not the class twice as a label.
      const label = componentLabel(el);
      return {
        tag: el.tagName.toLowerCase(),
        id: el.id || null,
        classes,
        data,
        label,
        selector: selectorFor(el, frame),
      };
    }

    /**
     * Finds the element a saved comment points at, or null when the design no longer has it.
     * Identity order: id, unique data-*, unique class, then the CSS path. An id or data value that
     * is gone means missing (never a leftover class); the label only disambiguates duplicates.
     */
    function resolveComponent(comp, frame) {
      if (!comp || !frame) return null;
      const labelMatches = el => {
        const label = (comp.label || '').trim();
        if (!label) return false;
        try { return componentLabel(el).startsWith(label.slice(0, 24)); } catch { return false; }
      };
      if (comp.id) return frame.querySelector('#' + CSS.escape(comp.id)) || null;
      const entries = Object.entries(comp.data || {});
      if (entries.length) {
        const candidates = [...frame.querySelectorAll(comp.tag || '*')].filter(el =>
          entries.every(([name, value]) => el.getAttribute(name) === value));
        if (candidates.length === 1) return candidates[0];
        const named = candidates.filter(labelMatches);
        return named.length === 1 ? named[0] : null;
      }
      if (comp.classes && comp.classes.length) {
        const sel = (comp.tag || '*') + '.' + comp.classes.map(c => CSS.escape(c)).join('.');
        const byClass = [...frame.querySelectorAll(sel)];
        if (byClass.length === 1) return byClass[0];
        const named = byClass.filter(labelMatches);
        if (named.length === 1) return named[0];
        // Duplicated classes and no label match: fall through to the saved CSS path.
      }
      if (comp.selector) {
        try { return frame.querySelector(comp.selector) || null; } catch { return null; }
      }
      return null;
    }

    /**
     * A comment is missing when its component is gone, or still in the markup but not rendered
     * (display:none, a collapsed parent, a zero-size box). An element inside a frame that the
     * device filter has hidden is not missing — the whole frame is just not on screen.
     */
    function componentMissing(c, frame) {
      if (!c.component || !frame) return false;
      const el = resolveComponent(c.component, frame);
      if (!el) return true;
      if (frame.offsetParent === null) return false;
      const r = el.getBoundingClientRect();
      return r.width === 0 || r.height === 0;
    }

    const componentText = comp => comp
      ? `${comp.tag}${comp.id ? '#' + comp.id : ''}${comp.classes?.length ? '.' + comp.classes.join('.') : ''}`
      : '';
    /** The chip the review UI shows: wf-input · Channel name. */
    const compName = comp => comp.classes?.length ? comp.classes.join('.') : comp.tag;
    const componentChip = comp => !comp ? '' : `${compName(comp)}${comp.label && comp.label !== compName(comp) ? ' · ' + comp.label : ''}`;
    /** The export line: Component: wf-input · Channel name · #c-name. */
    const componentLine = comp => !comp ? '' : `${compName(comp)}${comp.label && comp.label !== compName(comp) ? ' · ' + comp.label : ''}${comp.id ? ' · #' + comp.id : ''}`;

    const MARKS = '#sg-inner .c-outline, #sg-inner .c-dot';
    function selectGroup(ids) {
      selectedIds = new Set(ids);
      highlight();
      if (ids[0] && matchMedia('(max-width: 700px)').matches && !document.body.classList.contains('sheet-open')) {
        document.body.classList.add('sheet-open');
        $('s-sheet-toggle').setAttribute('aria-pressed', 'true');
      }
      if (ids[0]) cardFor(ids[0])?.scrollIntoView({ block: 'center' });
    }
    /** The outline sits exactly on the component box. Coordinates are px inside the frame's padding box
     *  (an absolute child is placed from there, inside the 10px bezel), divided by the stage zoom. */
    function outlineRect(el, frame) {
      const fr = frame.getBoundingClientRect(), r = el.getBoundingClientRect();
      if (!fr.width || !fr.height || !r.width || !r.height || !frame.offsetWidth) return null;
      const k = fr.width / frame.offsetWidth;
      return {
        x: +((r.left - fr.left) / k - frame.clientLeft + frame.scrollLeft).toFixed(2),
        y: +((r.top - fr.top) / k - frame.clientTop + frame.scrollTop).toFixed(2),
        w: +(r.width / k).toFixed(2),
        h: +(r.height / k).toFixed(2),
      };
    }

    function newComment(extra) { startDraft(extra); }
    function nearText(el) {
      let s = (el.innerText || '').replace(/\s+/g, ' ').trim();
      if (!s) { let p = el; while (p && !s) { p = p.parentElement; s = (p?.querySelector('.wf-label')?.innerText || '').trim(); if (p?.matches?.(FRAMES)) break; } }
      return s.replace(/\s*\d+$/, '').slice(0, 40);
    }
    const fmtAt = iso => {
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return '';
      const mon = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][d.getMonth()];
      return `${d.getDate()} ${mon} ${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}`;
    };
    const fmtTitle = iso => {
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return '';
      const mon = ['January','February','March','April','May','June','July','August','September','October','November','December'][d.getMonth()];
      return `${d.getDate()} ${mon} ${d.getFullYear()}, ${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}`;
    };
    const statusLabel = st => st === 'done' ? 'Done' : st === 'answered' ? 'Answered' : 'Open';
    const startDraft = extra => {
      const key = keyOf(); if (!key) return;
      const sameScreen = draft && draft.key === key;
      const sameComponent = sameScreen && draft.component?.selector === extra.component?.selector &&
        (draft.component?.id || null) === (extra.component?.id || null);
      const sameFrame = draft && draft.frameIndex === extra.frameIndex;
      if (sameComponent && sameFrame) {
        setTimeout(() => (document.querySelector('[data-draft=name]') || document.querySelector('[data-draft] textarea'))?.focus(), 0);
        return;
      }
      if (draft && draft.text.trim()) {
        draft.error = 'Add or cancel this comment first.';
        refreshComments();
        return;
      }
      draft = { key, type: 'Fix', text: '', ...extra, error: '' };
      refreshComments();
      setTimeout(() => (document.querySelector('[data-draft=name]') || document.querySelector('[data-draft] textarea'))?.focus(), 0);
    };
    function commentHTML(c, n) {
      const where = c.component
        ? (c.frame ? `${c.frame} · near "${c.near || '-'}"` : 'Whole page')
        : (current ? 'No component · old pin position' : 'Whole page');
      const missing = Boolean(c.component) && c.missing === true;
      const chip = c.component ? componentChip(c.component) : '';
      const st = statusOf(c);
      const created = c.createdAt || c.at;
      const repliesAll = c.replies || [];
      const showReplies = expandedReplies.has(c.id) ? repliesAll : repliesAll.slice(-2);
      const replies = showReplies.map(r => `<li class="c-reply-item"><b>${esc(r.author)}</b> <time datetime="${esc(r.at || '')}" title="${esc(fmtTitle(r.at))}">${esc(fmtAt(r.at))}</time><p>${esc(r.text)}</p></li>`).join('');
      const more = repliesAll.length > 2 && !expandedReplies.has(c.id);
      const nameField = FB && !FB.hasReviewer()
        ? `<label class="c-name" for="reply-name-${esc(c.id)}"><span>Your name</span><input id="reply-name-${esc(c.id)}" data-c="name" autocomplete="name" maxlength="60"><small>Shown on your comments. Leave empty for Reviewer.</small></label>` : '';
      const composer = replyOpen.has(c.id) ? `<div class="c-reply-box">
          ${nameField}
          <textarea data-c="reply" rows="2" maxlength="4000" aria-describedby="reply-err-${esc(c.id)}" aria-invalid="${replyError.get(c.id) ? 'true' : 'false'}" placeholder="Write a reply">${esc(replyDrafts.get(c.id) || '')}</textarea>
          <p class="c-error" id="reply-err-${esc(c.id)}" ${replyError.get(c.id) ? '' : 'hidden'}>${esc(replyError.get(c.id) || '')}</p>
          <div class="c-actions"><button type="button" class="c-btn c-btn-primary" data-c="reply-post">Post reply</button><button type="button" class="c-btn" data-c="reply-cancel">Cancel</button></div>
        </div>` : '';
      const del = confirmDelete.has(c.id)
        ? `<span class="c-confirm">Delete this comment?</span><button type="button" class="c-danger" data-c="del-yes">Delete</button><button type="button" data-c="del-no">Cancel</button>`
        : `<button type="button" class="c-danger" data-c="del">Delete</button>`;
      return `<div class="c-item border rounded p-2 space-y-1 ${selectedIds.has(c.id) ? 'sel' : ''} ${missing ? 'lost' : ''} ${st === 'done' ? 'done' : ''}" data-cid="${esc(c.id)}" tabindex="0">
        <div class="c-top"><span class="pin-tag ${st === 'done' ? 'done' : ''}">${n}</span>
          <span class="c-tag ${esc(c.type.toLowerCase())}">${esc(c.type)}</span>
          <span class="c-author" title="${esc(c.author || 'Reviewer')}">${esc(c.author || 'Reviewer')}</span>
          <time class="ml-auto text-slate-400" datetime="${esc(created || '')}" title="${esc(fmtTitle(created))}">${esc(fmtAt(created))}</time></div>
        <div class="c-where text-slate-500 truncate" title="${esc(where)}">${esc(where)}</div>
        ${chip ? `<span class="c-anchor" data-comp><b>${esc(c.component.classes?.length ? c.component.classes.join('.') : c.component.tag)}</b>${c.component.label ? ` · ${esc(c.component.label)}` : ''}${c.component.id ? ` <span class="c-id">#${esc(c.component.id)}</span>` : ''}</span>` : ''}
        ${missing ? `<p class="c-warn" role="status">⚠ <span><b>Can't find this component</b> — it may have been renamed or removed. The comment is kept.</span></p>` : ''}
        <textarea data-c="text" rows="2" maxlength="8000" placeholder="What should change and how, e.g. move the button to the top right, add a phone field">${esc(c.text)}</textarea>
        ${replies ? `<ul class="c-replies">${replies}</ul>` : ''}
        ${repliesAll.length > 2 ? (expandedReplies.has(c.id)
          ? `<button type="button" class="c-more" data-c="less" aria-expanded="true">Show fewer</button>`
          : `<button type="button" class="c-more" data-c="more" aria-expanded="false">Show all ${repliesAll.length} replies</button>`) : ''}
        ${composer}
        <div class="c-actions">
          <span class="c-status ${st}">${statusLabel(st)}</span>
          <select data-c="type" aria-label="Comment type">${[...new Set([...TYPES, c.type])].map(t => `<option ${t === c.type ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select>
          <button type="button" data-c="toggle-done">${st === 'done' ? 'Reopen' : 'Mark done'}</button>
          ${repliesAll.length >= 50 ? '<button type="button" disabled title="Reply limit reached.">Reply</button>' : '<button type="button" data-c="reply">Reply</button>'}
          <button type="button" data-c="copy">Copy text</button>
          ${del}
        </div>
      </div>`;
    }
    function draftHTML() {
      if (!draft) return '';
      const chip = draft.component ? componentChip(draft.component) : '';
      const nameField = FB && !FB.hasReviewer()
        ? `<label class="c-name" for="draft-name"><span>Your name</span><input id="draft-name" data-draft="name" autocomplete="name" maxlength="60"><small>Shown on your comments. Leave empty for Reviewer.</small></label>` : '';
      return `<div class="c-item c-draft" data-draft tabindex="-1">
        <div class="c-top"><span class="c-status draft">Draft</span><span class="c-author">${esc(FB ? FB.reviewer() : 'Reviewer')}</span></div>
        ${chip ? `<span class="c-anchor" data-comp><b>${esc(draft.component.classes?.length ? draft.component.classes.join('.') : draft.component.tag)}</b>${draft.component.label ? ` · ${esc(draft.component.label)}` : ''}</span>` : ''}
        ${nameField}
        <textarea data-draft="text" rows="2" maxlength="8000" aria-describedby="draft-error" aria-invalid="${draft.error ? 'true' : 'false'}" placeholder="What should change and how, e.g. move the button to the top right, add a phone field">${esc(draft.text)}</textarea>
        <p class="c-error" id="draft-error" ${draft.error ? '' : 'hidden'}>${esc(draft.error || '')}</p>
        <div class="c-actions"><button type="button" class="c-btn c-btn-primary" data-draft="add">Add comment</button><button type="button" class="c-btn" data-draft="cancel">Cancel</button></div>
      </div>`;
    }
    function highlight() {
      document.querySelectorAll('.c-item').forEach(e => e.classList.toggle('sel', selectedIds.has(e.dataset.cid)));
      document.querySelectorAll(MARKS).forEach(e => {
        const ids = (e.dataset.ids || '').split(',').filter(Boolean);
        e.classList.toggle('sel', ids.some(id => selectedIds.has(id)));
        e.classList.toggle('hot', ids.some(id => hoverIds.has(id)));
      });
    }
    document.addEventListener('click', e => {
      const f = e.target.closest('[data-cf]');
      if (!f) return;
      commentFilter = f.dataset.cf;
      document.querySelectorAll('[data-cf]').forEach(b => b.setAttribute('aria-pressed', String(b === f)));
      refreshComments();
    });
    $('s-sheet-toggle').onclick = () => {
      const open = document.body.classList.toggle('sheet-open');
      $('s-sheet-toggle').setAttribute('aria-pressed', String(open));
    };
    const footStatus = (msg) => {
      const el = $('s-foot-status'); if (!el) return;
      el.textContent = msg; el.classList.remove('hidden');
      clearTimeout(footTimer); footTimer = setTimeout(() => el.classList.add('hidden'), 6000);
    };
    if ($('s-import')) $('s-import').onclick = () => {
      if (!FB) return;
      const n = FB.localOnlyCount(); if (!n) return;
      const box = $('s-import-confirm');
      box.innerHTML = `<p>Import ${n} comment${n === 1 ? '' : 's'}?</p>
        <p>They are added to feedback/wireframes.json. Comments without an author show Reviewer. Comments with the same id are updated, not duplicated.</p>
        <div class="c-actions"><button type="button" class="c-btn c-btn-primary" data-import-go>Import comments</button><button type="button" class="c-btn" data-import-cancel>Cancel</button></div>`;
      box.classList.remove('hidden');
      box.querySelector('[data-import-go]')?.focus();
    };
    document.addEventListener('click', async e => {
      const go = e.target.closest('[data-import-go]');
      if (go && FB) {
        go.setAttribute('aria-busy', 'true');
        const res = await FB.importLocal();
        $('s-import-confirm').classList.add('hidden');
        if (res.ok && res.count) footStatus(`${res.count} comment${res.count === 1 ? '' : 's'} imported.`);
        else if (res.ok) footStatus('Nothing to import.');
        else footStatus('Could not save. Try again.');
        refreshComments();
        return;
      }
      if (e.target.closest('[data-import-cancel]')) { $('s-import-confirm').classList.add('hidden'); return; }
      if (e.target.closest('[data-identity-change]')) { identityEdit = true; refreshComments(); return; }
      if (e.target.closest('[data-identity-save]') && FB) { FB.setReviewer($('s-name-edit')?.value || ''); identityEdit = false; refreshComments(); return; }
      if (e.target.closest('[data-identity-cancel]')) { identityEdit = false; refreshComments(); }
    });
    function refreshComments(force = true) {
      const active = document.activeElement;
      // A poll must not rebuild the panel under someone typing: the draft map keeps the text,
      // but focus/caret would be lost. Local actions pass force=true.
      if (!force && active && active.closest('.rv-panel') && active.matches('textarea, input, select, [contenteditable="true"]')) return;
      const key = keyOf(); if (!key) return;
      const all = listFor(key).filter(c => !c.deleted), list = shownFor(all), wrap = current ? $('s-comments') : $('dg-comments');
      if (current) all.forEach(c => { c.missing = componentMissing(c, framesInStage()[c.frameIndex]); });
      let html = list.length ? list.map(c => commentHTML(c, all.indexOf(c) + 1)).join('') : '';
      if (!list.length) html += `<p class="c-empty">${all.length ? 'No comments match this filter.' : (FB && FB.loading ? 'Loading comments…' : 'No comments yet')}</p>`;
      if (draft) html += draftHTML();
      wrap.innerHTML = html;
      const openN = all.filter(c => statusOf(c) !== 'done').length;
      const count = $('s-count');
      if (count) count.textContent = `${all.length} comment${all.length === 1 ? '' : 's'} · ${openN} open`;
      const missingN = current ? all.filter(c => c.missing).length : 0;
      const missEl = $('s-missing');
      if (missEl) {
        missEl.classList.toggle('hidden', missingN === 0);
        missEl.textContent = missingN === 1 ? '1 comment cannot find its component' : `${missingN} comments cannot find their components`;
      }
      const warn = $('sg-warn');
      if (warn) {
        warn.classList.toggle('hidden', missingN === 0);
        warn.textContent = missingN === 1 ? "⚠ 1 comment cannot find its component" : `⚠ ${missingN} comments cannot find their components`;
      }
      renderIdentity();
      wrap.querySelectorAll('[data-cid]').forEach(el => {
        const c = comments.find(x => x.id === el.dataset.cid);
        el.addEventListener('mouseenter', () => { hoverIds = new Set([c.id]); highlight(); });
        el.addEventListener('mouseleave', () => { hoverIds = new Set(); highlight(); });
        el.addEventListener('focusin', (ev) => {
          if (ev.target.matches('button, input, select, textarea')) return;
          selectedIds = new Set([c.id]); hoverIds = new Set([c.id]); highlight();
        });
        el.addEventListener('focusout', () => { hoverIds = new Set(); highlight(); });
        el.addEventListener('keydown', ev => {
          if (ev.key === 'Enter' && !ev.target.matches('textarea, input, select, button')) {
            ev.preventDefault(); selectedIds = new Set([c.id]); highlight();
          } else if (ev.key === ' ' && !ev.target.matches('textarea, input, select, button')) {
            ev.preventDefault();
          }
        });
        const ta = el.querySelector('[data-c=text]');
        ta.oninput = () => {
          if (!ta.value.trim()) return;
          c.text = ta.value; if (FB) FB.touch(c); save();
        };
        ta.onblur = () => { if (!ta.value.trim()) ta.value = c.text; };
        el.querySelector('[data-c=type]').onchange = e => { c.type = e.target.value; if (FB) FB.touch(c); save(); refreshComments(); };
        el.querySelector('[data-c=toggle-done]').onclick = () => {
          const next = statusOf(c) === 'done' ? ((c.replies || []).length ? 'answered' : 'open') : 'done';
          if (FB) FB.setStatus(c, next); else { c.done = next === 'done'; c.status = next; }
          save(); refreshComments();
        };
        const replyBtn = el.querySelector('[data-c=reply]');
        if (replyBtn) replyBtn.onclick = () => { replyOpen.add(c.id); replyError.delete(c.id); refreshComments(); };
        const cancelReply = el.querySelector('[data-c=reply-cancel]');
        if (cancelReply) cancelReply.onclick = () => { replyOpen.delete(c.id); replyError.delete(c.id); replyDrafts.delete(c.id); refreshComments(); };
        const replyBox = el.querySelector('[data-c=reply]');
        if (replyBox) {
          replyBox.oninput = () => replyDrafts.set(c.id, replyBox.value);
          replyBox.onkeydown = ev => {
            if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); el.querySelector('[data-c=reply-post]')?.click(); }
            else if (ev.key === 'Escape') { ev.preventDefault(); replyOpen.delete(c.id); refreshComments(); }
          };
        }
        const post = el.querySelector('[data-c=reply-post]');
        if (post) post.onclick = () => {
          const box = el.querySelector('[data-c=reply]');
          if (!box.value.trim()) { replyError.set(c.id, 'Write a reply first.'); refreshComments(); el.querySelector('[data-c=reply]')?.focus(); return; }
          const author = FB && !FB.hasReviewer() ? FB.setReviewer(el.querySelector('[data-c=name]')?.value || '') : undefined;
          if (FB) FB.addReply(c, box.value, author); else { c.replies = c.replies || []; c.replies.push({ id: 'r-' + Date.now(), author: 'Reviewer', text: box.value, at: new Date().toISOString() }); }
          replyOpen.delete(c.id); replyError.delete(c.id); replyDrafts.delete(c.id); save(); refreshComments();
        };
        const more = el.querySelector('[data-c=more]');
        if (more) more.onclick = () => { expandedReplies.add(c.id); refreshComments(); };
        const less = el.querySelector('[data-c=less]');
        if (less) less.onclick = () => { expandedReplies.delete(c.id); refreshComments(); };
        const delBtn = el.querySelector('[data-c=del]');
        if (delBtn) delBtn.onclick = () => {
          confirmDelete.add(c.id); refreshComments();
          cardFor(c.id)?.querySelector('[data-c=del-yes]')?.focus();
        };
        const no = el.querySelector('[data-c=del-no]');
        if (no) no.onclick = () => {
          confirmDelete.delete(c.id); refreshComments();
          cardFor(c.id)?.querySelector('[data-c=del]')?.focus();
        };
        const yes = el.querySelector('[data-c=del-yes]');
        if (yes) yes.onclick = () => {
          if (FB) FB.remove(c); else c.deleted = true;
          confirmDelete.delete(c.id); selectedIds.delete(c.id); save(); refreshComments();
        };
        el.querySelector('[data-c=copy]').onclick = async e => {
          const btn = e.currentTarget;
          try { await navigator.clipboard.writeText(c.text); } catch {}
          btn.textContent = 'Copied'; setTimeout(() => btn.textContent = 'Copy text', 1200);
        };
        el.querySelector('[data-c=open]')?.remove(); // no longer rendered
      });
      const dEl = wrap.querySelector('[data-draft]');
      if (dEl) {
        const ta = dEl.querySelector('[data-draft=text]');
        ta.oninput = () => { draft.text = ta.value; if (draft.error) { draft.error = ''; const err = dEl.querySelector('.c-error'); err.hidden = true; err.textContent = ''; } };
        ta.onkeydown = ev => { if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); dEl.querySelector('[data-draft=add]')?.click(); } };
        dEl.querySelector('[data-draft=add]').onclick = () => {
          const text = draft.text.trim();
          if (!text) { draft.error = 'Write a comment first.'; refreshComments(); document.querySelector('[data-draft] textarea')?.focus(); return; }
          const author = FB && !FB.hasReviewer() ? FB.setReviewer(dEl.querySelector('[data-draft=name]')?.value || '') : undefined;
          const c = FB ? FB.add({ key: draft.key, type: draft.type, text, frame: draft.frame, frameIndex: draft.frameIndex, x: draft.x, y: draft.y, near: draft.near, component: draft.component }, author)
            : { id: Date.now().toString(36), key: draft.key, type: draft.type, text, done: false, at: new Date().toISOString(), ...draft };
          if (!FB) comments.push(c);
          draft = null; selectedIds = new Set([c.id]); save(); refreshComments();
        };
        dEl.querySelector('[data-draft=cancel]').onclick = () => { draft = null; refreshComments(); };
      }
      if (current) renderMarks();
    }
    function renderIdentity() {
      const el = $('s-identity'); if (!el) return;
      if (!FB) { el.classList.add('hidden'); return; }
      if (identityEdit) {
        el.classList.remove('hidden');
        el.innerHTML = `Reviewing as <input id="s-name-edit" aria-label="Your name" autocomplete="name" maxlength="60" value="${esc(FB.reviewer())}"> <button type="button" data-identity-save>Save</button> <button type="button" data-identity-cancel>Cancel</button>`;
      } else if (FB.hasReviewer()) {
        el.classList.remove('hidden');
        el.innerHTML = `Reviewing as <b>${esc(FB.reviewer())}</b> · <button type="button" data-identity-change>Change</button>`;
      } else {
        el.classList.add('hidden');
      }
    }
    // Hidden (filtered) frames stay in the DOM, so frameIndex values remain stable
    const framesInStage = () => [...document.querySelectorAll('#sg-inner ' + FRAMES.split(',').join(', #sg-inner '))];
    /** One dashed outline per component (all its comments share it); no numbers on the canvas. */
    function renderMarks() {
      document.querySelectorAll(MARKS).forEach(n => n.remove());
      const frames = framesInStage();
      const all = listFor('screen:' + current);
      const num = id => all.findIndex(x => x.id === id) + 1;
      const groups = new Map();
      all.forEach(c => {
        if (c.deleted || c.frameIndex == null || !frames[c.frameIndex]) return;
        const frame = frames[c.frameIndex];
        if (!c.component) {
          const dot = document.createElement('button');
          dot.type = 'button';
          dot.className = 'c-dot' + (c.done ? ' done' : '') + (selectedIds.has(c.id) ? ' sel' : '');
          dot.dataset.ids = c.id;
          dot.style.left = (c.x ?? 50) + '%'; dot.style.top = (c.y ?? 50) + '%';
          dot.title = `Comment ${num(c.id)} — no component · old pin position`;
          dot.setAttribute('aria-label', dot.title);
          dot.onclick = e => { e.stopPropagation(); selectGroup([c.id]); };
          frame.appendChild(dot);
          return;
        }
        if (c.missing) return; // no outline for a component we cannot find; the card keeps the warning
        const el = resolveComponent(c.component, frame);
        if (!el) return;
        if (!groups.has(el)) groups.set(el, { el, frame, ids: [], done: true });
        const g = groups.get(el); g.ids.push(c.id); g.done = g.done && c.done;
      });
      groups.forEach(g => {
        const rect = outlineRect(g.el, g.frame);
        if (!rect) return;
        const nums = g.ids.map(num).join(', ');
        const o = document.createElement('button');
        o.type = 'button';
        o.className = 'c-outline ' + (g.done ? 'done' : 'open') +
          (g.ids.some(id => selectedIds.has(id)) ? ' sel' : '') +
          (g.ids.some(id => hoverIds.has(id)) ? ' hot' : '');
        o.dataset.ids = g.ids.join(',');
        o.setAttribute('tabindex', '0');
        o.style.left = rect.x + 'px'; o.style.top = rect.y + 'px'; o.style.width = rect.w + 'px'; o.style.height = rect.h + 'px';
        const comp = comments.find(x => x.id === g.ids[0])?.component;
        o.title = `Comment${g.ids.length > 1 ? 's' : ''} ${nums}${comp ? ' on ' + componentChip(comp) : ''}`;
        o.setAttribute('aria-label', o.title);
        o.onclick = e => {
          e.stopPropagation();
          // In comment mode the click still attaches a comment (that is what the mode promises);
          // otherwise it selects every card bound to this component.
          if (commentMode) commentOn(g.el, g.frame);
          else selectGroup(g.ids);
        };
        g.frame.appendChild(o);
      });
      highlight();
    }
    // While commenting, moving over a frame outlines the component a click would attach to.
    $('sg-inner').addEventListener('mousemove', e => {
      if (!commentMode || document.body.classList.contains('space-held')) return;
      const frame = e.target.closest(FRAMES);
      document.querySelectorAll('#sg-inner .' + HOVERCLASS).forEach(el => el.classList.remove(HOVERCLASS));
      if (frame && e.target !== frame && !e.target.closest('.c-outline, .c-dot')) e.target.classList.add(HOVERCLASS);
    });
    $('sg-inner').addEventListener('mouseleave', () => {
      document.querySelectorAll('#sg-inner .' + HOVERCLASS).forEach(el => el.classList.remove(HOVERCLASS));
    });

    // Capture phase: while commenting, clicks place pins instead of navigating
    $('sg-inner').addEventListener('click', e => {
      if (!commentMode || document.body.classList.contains('space-held')) return;
      const frame = e.target.closest(FRAMES); if (!frame || e.target.closest('.c-outline, .c-dot')) return;
      e.preventDefault(); e.stopPropagation();
      const r = frame.getBoundingClientRect();
      const target = e.target === frame ? null : e.target;
      newComment({
        frame: deviceOf(frame),
        frameIndex: framesInStage().indexOf(frame),
        x: +((e.clientX - r.left) / r.width * 100).toFixed(1),
        y: +((e.clientY - r.top) / r.height * 100).toFixed(1),
        near: nearText(e.target),
        component: componentOf(target, frame),
      });
      document.querySelectorAll('#sg-inner .' + HOVERCLASS).forEach(el => el.classList.remove(HOVERCLASS));
    }, true);
    /* Keyboard pick: what the hint promises. Tab walks the commentable components and Enter
       attaches a comment to the focused one, so the feature is not click-only. */
    let pickEl = null;
    function pickable() {
      const out = [];
      framesInStage().forEach(frame => {
        if (frame.offsetParent === null) return;
        frame.querySelectorAll('*').forEach(el => {
          if (el === frame || el.closest('.c-outline, .c-dot') || el.matches('template,script,style')) return;
          const stable = [...el.classList].some(c => STABLE.test(c));
          const data = [...el.attributes].some(a => a.name.startsWith('data-') && !a.name.startsWith('data-c') && a.name !== 'data-frame');
          if (!el.id && !stable && !data) return;
          const r = el.getBoundingClientRect();
          if (r.width === 0 || r.height === 0) return;
          out.push(el);
        });
      });
      return out;
    }
    function clearPick() {
      if (!pickEl) return;
      if (pickEl.hasAttribute('data-wf-tab')) {
        const prev = pickEl.getAttribute('data-wf-tab');
        if (prev === '') pickEl.removeAttribute('tabindex');
        else pickEl.setAttribute('tabindex', prev);
        pickEl.removeAttribute('data-wf-tab');
      }
      pickEl.classList.remove('pick');
      pickEl = null;
    }
    function setPick(el) {
      if (pickEl === el) return;
      clearPick();
      pickEl = el;
      if (!el.hasAttribute('data-wf-tab')) {
        el.setAttribute('data-wf-tab', el.getAttribute('tabindex') ?? '');
        el.setAttribute('tabindex', '-1');
      }
      el.classList.add('pick');
      el.focus({ preventScroll: true });
      el.scrollIntoView({ block: 'center', inline: 'center' });
    }
    function movePick(dir) {
      const list = pickable(); if (!list.length) return;
      let i = list.indexOf(pickEl);
      i = i < 0 ? (dir > 0 ? 0 : list.length - 1) : (i + dir + list.length) % list.length;
      setPick(list[i]);
    }
    function commentOn(el, frame) {
      const r = frame.getBoundingClientRect(), er = el.getBoundingClientRect();
      newComment({
        frame: deviceOf(frame),
        frameIndex: framesInStage().indexOf(frame),
        x: +(((er.left + er.width / 2) - r.left) / r.width * 100).toFixed(1),
        y: +(((er.top + er.height / 2) - r.top) / r.height * 100).toFixed(1),
        near: nearText(el),
        component: componentOf(el, frame),
      });
    }
    function toggleCommentMode() {
      commentMode = !commentMode;
      $('c-mode').setAttribute('aria-pressed', String(commentMode));
      document.body.classList.toggle('commenting', commentMode);
      $('c-hint').classList.toggle('hidden', !commentMode);
      if (!commentMode) clearPick();
      if (commentMode && !current) showScreen(ids[0]);
    }

    /* ---------- 5. Export ---------- */
    function exportMarkdown() {
      const now = new Date(), pad = n => String(n).padStart(2, '0');
      const d = `${pad(now.getDate())}/${pad(now.getMonth() + 1)}/${now.getFullYear()} ${pad(now.getHours())}:${pad(now.getMinutes())}`;
      const open = comments.filter(c => !c.done);
      // The current screen is live: refresh its missing state before writing the export. Other
      // screens keep the state from when they were rendered (never a detached clone).
      if (current) listFor('screen:' + current).forEach(c => { c.missing = componentMissing(c, framesInStage()[c.frameIndex]); });
      let md = `# Wireframe feedback — ${cfg.app} — v${cfg.version}\n> Exported ${d} · ${open.length} open items · file ${decodeURIComponent(location.pathname.split('/').pop())}\n`;
      const order = k => k.startsWith('screen:') ? ids.indexOf(k.slice(7)) : 1000 + diagrams.findIndex(x => 'diagram:' + x.title === k);
      [...new Set(comments.map(c => c.key))].sort((a, b) => order(a) - order(b)).forEach(k => {
        if (k.startsWith('screen:')) {
          const id = k.slice(7);
          md += `\n## [${id}] ${tplById(id)?.dataset.title || '(screen removed)'}\n`;
        }
        else md += `\n## Diagram: ${k.slice(8)}\n`;
        listFor(k).filter(c => !c.deleted).forEach((c, i) => {
          const where = c.frame ? ` · ${c.frame} · near "${c.near || '-'}" · position (${c.x}%, ${c.y}%)` : '';
          const comp = c.component
            ? ` · component ${componentLine(c.component)}${c.missing ? " (Can't find this component)" : ''}`
            : '';
          md += `${i + 1}. ${statusOf(c) === 'done' ? '✅ ' : ''}**${c.type}**${where}${comp} — ${c.text.trim().replace(/\n+/g, ' ') || '(no details)'}\n`;
        });
      });
      if (!comments.length) md += '\n(no comments yet)\n';
      const hidden = comments.filter(c => c.deleted).length;
      if (hidden) md += `\n_${hidden} deleted comment${hidden === 1 ? '' : 's'} hidden_\n`;
      return md;
    }
    async function copyExport() {
      const t = $('export-text');
      try { await navigator.clipboard.writeText(t.value); } catch { t.select(); document.execCommand('copy'); }
      $('copy-btn').textContent = 'Copied ✓'; setTimeout(() => $('copy-btn').textContent = 'Copy', 1500);
    }
    function downloadExport() {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([$('export-text').value], { type: 'text/markdown' }));
      a.download = `${cfg.app.replace(/[^\w\u0E00-\u0E7F-]+/g, '-')}-wireframe-feedback.md`; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    }

    /* ---------- 6. Navigation & views ---------- */
    const sel = $('screen-select'), groups = {};
    tpls.forEach(t => (groups[t.dataset.module || 'Other'] ||= []).push(t));
    Object.entries(groups).forEach(([g, list]) => {
      const og = document.createElement('optgroup'); og.label = g;
      list.forEach(t => { const o = document.createElement('option'); o.value = t.id; o.textContent = `${ids.indexOf(t.id) + 1}. ${t.dataset.title}`; og.appendChild(o); });
      sel.appendChild(og);
    });
    function setView(v) {
      document.querySelectorAll('.view').forEach(e => e.classList.toggle('active', e.id === v));
      const show = (id, on) => { const el = $(id); if (el) el.style.display = on ? '' : 'none'; };
      show('zoom-ctl', v !== 'overview' && v !== 'components');
      show('thumb-ctl', v === 'overview');
      show('dev-ctl', v !== 'diagrams' && v !== 'components');
      document.querySelectorAll('#view-ctl [data-act]').forEach(b => {
        const name = b.dataset.act;
        b.classList.toggle('on', name === v || (name === 'screens' && (v === 'single')));
      });
      window.scrollTo(0, 0);
    }
    function showOverview() {
      current = null; currentDiagram = null; setView('overview'); history.replaceState(null, '', location.pathname);
      const modWrap = $('modules'); modWrap.innerHTML = '';
      Object.entries(groups).forEach(([name, list]) => {
        const sec = document.createElement('section');
        sec.innerHTML = `<h2 class="font-semibold mb-3">${esc(name)} <span class="text-slate-400 text-sm">(${list.length} screens)</span></h2><div class="flex flex-wrap gap-6"></div>`;
        list.forEach(t => {
          const n = listFor('screen:' + t.id).filter(c => !c.done).length;
          const card = document.createElement('button');
          card.className = 'text-left bg-white rounded-lg p-2 shadow-sm hover:ring-2 hover:ring-slate-400';
          card.onclick = () => showScreen(t.id);
          card.innerHTML = `<div class="thumb"></div><div class="text-xs mt-2 flex items-center gap-1"><span class="text-slate-400">${ids.indexOf(t.id) + 1}.</span> ${esc(t.dataset.title)} <span class="text-slate-400">#${t.id}</span>${n ? `<span class="pin-tag ml-auto">💬 ${n}</span>` : ''}</div>`;
          const thumbEl = card.querySelector('.thumb');
          thumbEl.appendChild(t.content.cloneNode(true));
          if (!hasDevice(thumbEl)) thumbEl.appendChild(emptyNote(true));
          sec.querySelector('div').appendChild(card);
        });
        modWrap.appendChild(sec);
      });
    }
    function showScreen(id) {
      const t = tplById(id); if (!t) return;
      const changed = current !== id;
      clearPick();
      current = id; currentDiagram = null; sel.value = id;
      $('sg-inner').innerHTML = ''; $('sg-inner').appendChild(t.content.cloneNode(true)); markEmptyStage();
      const titleEl = $('s-title'); if (titleEl) titleEl.textContent = t.dataset.title;
      $('s-meta').textContent = `#${t.id} · ${t.dataset.module || ''} · ${t.dataset.device || 'desktop'}`;
      const notes = (t.dataset.notes || '').split('|').filter(Boolean);
      $('s-notes').innerHTML = notes.length ? notes.map((n, i) => `<p><span class="anno">${i + 1}</span> ${esc(n)}</p>`).join('') : '<p class="text-slate-400">No notes</p>';
      setView('single'); history.replaceState(null, '', '#' + id);
      requestAnimationFrame(() => changed ? zSingle.fit() : zSingle.apply());
      refreshComments();
    }
    const step = d => showScreen(ids[((current ? ids.indexOf(current) : -1) + d + ids.length) % ids.length]);

    /* ---------- 7. Diagrams ---------- */
    let mermaidReady = false;
    function showDiagrams(i = currentDiagram ?? 0) {
      current = null; setView('diagrams'); history.replaceState(null, '', '#diagrams');
      if (!diagrams.length) { $('dg-title').textContent = 'No diagrams yet'; return; }
      $('dg-list').innerHTML = diagrams.map((d, k) => {
        const n = listFor('diagram:' + d.title).filter(c => !c.done).length;
        return `<button class="w-full text-left px-3 py-2 rounded ${k === i ? 'bg-slate-800 text-white' : 'bg-white hover:bg-slate-200'}" data-dg="${k}">${esc(d.title)}${n ? ` <span class="pin-tag">${n}</span>` : ''}</button>`;
      }).join('');
      $('dg-list').querySelectorAll('[data-dg]').forEach(b => b.onclick = () => showDiagrams(+b.dataset.dg));
      renderDiagram(i);
    }
    async function renderDiagram(i) {
      currentDiagram = i;
      const d = diagrams[i], g = $('dg-graph');
      $('dg-title').textContent = d.title;
      refreshComments();
      if (!window.mermaid) { g.textContent = "Couldn't load Mermaid (internet connection required)"; return; }
      if (!mermaidReady) { mermaid.initialize({ startOnLoad: false, theme: 'neutral', fontFamily: '"IBM Plex Sans Thai", Tahoma, sans-serif' }); mermaidReady = true; }
      try {
        const { svg } = await mermaid.render('dg-svg-' + i + '-' + Date.now(), d.def);
        g.innerHTML = svg;
        g.querySelectorAll('g.node').forEach(n => {
          const m = n.id.match(/^flowchart-(.+)-\d+$/);
          if (m && ids.includes(m[1])) { n.classList.add('wf-link'); n.addEventListener('click', () => showScreen(m[1])); }
        });
      } catch (err) { g.innerHTML = `<pre class="text-red-600 text-xs whitespace-pre-wrap">Mermaid error: ${esc(err.message || err)}</pre>`; }
      requestAnimationFrame(() => zDiagram.fit());
    }


    /* ---------- 7b. Components page ---------- */
    let componentsBuilt = false;
    function showComponents() {
      current = null; currentDiagram = null; setView('components'); history.replaceState(null, '', '#components');
      if (componentsBuilt) return;
      componentsBuilt = true;
      const slug = t => 'cp-' + t.toLowerCase().replace(/[^a-z0-9]+/g, '-');
      $('cp-nav').innerHTML = COMPONENTS.map(([g, items]) =>
        `<a class="block px-3 py-1.5 rounded bg-white hover:bg-slate-200" href="#components" data-cp-jump="${slug(g)}">${esc(g)} <span class="text-slate-400">${items.length}</span></a>`).join('');
      $('cp-groups').innerHTML = COMPONENTS.map(([g, items]) => `<section id="${slug(g)}"><h3 class="font-semibold mb-3">${esc(g)}</h3>
        <div class="grid gap-4" style="grid-template-columns:repeat(auto-fill,minmax(420px,1fr))">${items.map(([name, cls, html], k) =>
          `<div class="cp-item"><div class="flex items-baseline gap-2"><span class="font-medium text-sm">${esc(name)}</span>
             <code class="text-[11px] text-slate-500 truncate">${esc(cls)}</code>
             <button class="ml-auto text-xs underline shrink-0" data-cp-copy="${slug(g)}-${k}">Copy</button></div>
           <div class="cp-demo">${html}</div><pre id="${slug(g)}-${k}">${esc(html)}</pre></div>`).join('')}</div></section>`).join('');
      $('cp-nav').onclick = e => { const a = e.target.closest('[data-cp-jump]'); if (!a) return; e.preventDefault();
        document.getElementById(a.dataset.cpJump)?.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); };
      $('cp-groups').onclick = async e => {
        const b = e.target.closest('[data-cp-copy]'); if (!b) return;
        const text = $(b.dataset.cpCopy).textContent;
        try { await navigator.clipboard.writeText(text); } catch { const r = document.createRange(); r.selectNodeContents($(b.dataset.cpCopy)); getSelection().removeAllRanges(); getSelection().addRange(r); document.execCommand('copy'); }
        b.textContent = 'Copied ✓'; setTimeout(() => b.textContent = 'Copy', 1500);
      };
    }

    /* ---------- 8. Wiring ---------- */
    const actions = {
      screens: () => showScreen(current || ids[0]), overview: showOverview, diagrams: () => showDiagrams(), components: showComponents, prev: () => step(-1), next: () => step(1),
      export: () => { $('export-text').value = exportMarkdown(); $('export').showModal(); },
      'add-general': () => newComment({ frame: null }),
      'clear-done': () => {
        comments.filter(c => !c.deleted && statusOf(c) === 'done').forEach(c => FB ? FB.remove(c) : (c.deleted = true));
        save(); $('export-text').value = exportMarkdown(); refreshComments();
      },
      download: downloadExport, copy: copyExport, 'close-export': () => $('export').close(),
      'zoom-in': () => stepZoom(1), 'zoom-out': () => stepZoom(-1),
      'zoom-fit': () => activeZoom()?.fit(), 'zoom-100': () => activeZoom()?.set(1),
    };
    document.addEventListener('click', e => {
      const d = e.target.closest('[data-dev]'); if (d) { setDevice(d.dataset.dev); return; }
      const b = e.target.closest('[data-act]'); if (b && actions[b.dataset.act]) actions[b.dataset.act]();
    });
    $('c-mode').onclick = toggleCommentMode;
    sel.onchange = () => showScreen(sel.value);
    const thumb = $('thumb-zoom');
    thumb.value = tpls.every(t => t.dataset.device === 'mobile') ? 0.45 : 0.25;
    const applyThumb = () => document.documentElement.style.setProperty('--z', thumb.value);
    thumb.oninput = applyThumb; applyThumb();
    $('anno-toggle').onchange = e => document.body.classList.toggle('hide-anno', !e.target.checked);
    document.addEventListener('keydown', e => {
      if (e.target.closest('input,textarea,select,dialog')) return;
      if (e.key === 'Escape' && $('s-import-confirm') && !$('s-import-confirm').classList.contains('hidden')) {
        $('s-import-confirm').classList.add('hidden'); $('s-import')?.focus(); e.preventDefault(); return;
      }
      if (e.key === 'Escape' && confirmDelete.size) {
        const id = [...confirmDelete][0]; confirmDelete.clear(); refreshComments();
        cardFor(id)?.querySelector('[data-c=del]')?.focus();
        e.preventDefault();
        return;
      }
      if (commentMode && (e.key === 'Tab' || (e.key === 'Enter' && pickEl))) {
        e.preventDefault();
        if (e.key === 'Tab') movePick(e.shiftKey ? -1 : 1);
        else { const frame = pickEl.closest(FRAMES); if (frame) commentOn(pickEl, frame); }
        return;
      }
      if (e.code === 'Space' && activeZoom()) { e.preventDefault(); document.body.classList.add('space-held'); return; }
      const k = e.key;
      if (k === 'ArrowRight') step(1); else if (k === 'ArrowLeft') step(-1);
      else if (k === 'c' || k === 'C') toggleCommentMode();
      else if (k === 'Escape') {
        if (selectedIds.size) { selectedIds = new Set(); hoverIds = new Set(); highlight(); }
        else if (commentMode) toggleCommentMode();
      }
      else if (k === 'd' || k === 'D') setDevice(DEVICES[(DEVICES.indexOf(devFilter) + 1) % DEVICES.length]);
      else if (k === '+' || k === '=') stepZoom(1); else if (k === '-') stepZoom(-1);
      else if (k === '0') activeZoom()?.fit(); else if (k === '1') activeZoom()?.set(1);
    });
    document.addEventListener('keyup', e => { if (e.code === 'Space') document.body.classList.remove('space-held'); });
    window.showScreen = showScreen; // used by onclick in screen markup

    save(); setTbh(); setDevice(devFilter);
    const route = () => { const h = location.hash.slice(1);
      h === 'diagrams' ? showDiagrams() : h === 'components' ? showComponents() : ids.includes(h) ? (h !== current && showScreen(h)) : showOverview(); };
    window.addEventListener('hashchange', route);
    route();
  }
})();
