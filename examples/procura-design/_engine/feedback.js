/* ============================================================
   design-kit 3.2 — feedback store shared by the wireframe and mock engines.

   Local mode (3.1): comments live in localStorage under the page's key.
   Shared mode: when `/_feedback/ping` answers on the page's own origin, comments
   are read/written as `feedback/<page>.json` through `/_feedback/<page>.json`.

   The module owns the comment array and the sync loop. Engines render it and call
   `save()` after every change; they never talk to localStorage or fetch directly.
   Contract: docs/3.2-schema.md §1.4 (merge), §1.5 (tombstones), §1.7 (migration), §2.7 (API).
   ============================================================ */
(function () {
  'use strict';

  const VERSION = 2;
  const STATUSES = ['open', 'answered', 'done'];
  const POLL_MS = 5000;
  const SAVE_DEBOUNCE_MS = 400;
  const REPORTER = 'design-kit.reviewer';

  const state = {
    page: null,
    storeKey: null,
    comments: [],
    revision: 0,
    mode: 'local',
    readOnly: false,
    onChange: null,
    inflight: false,
    dirty: false,
    saveTimer: 0,
    pollTimer: 0,
    started: false,
    remoteIds: new Set(),
    allowWrite: false,
    loading: false,
  };

  const now = () => new Date().toISOString();
  const clean = s => String(s == null ? '' : s).replace(/\s+/g, ' ').trim();

  function reviewer() {
    try { return clean(localStorage.getItem(REPORTER)).slice(0, 60) || 'Reviewer'; }
    catch { return 'Reviewer'; }
  }
  function hasReviewer() {
    try { return Boolean(clean(localStorage.getItem(REPORTER))); } catch { return false; }
  }
  function setReviewer(name) {
    const n = clean(name).slice(0, 60) || 'Reviewer';
    try { localStorage.setItem(REPORTER, n); } catch {}
    return n;
  }

  function renderBadge(stateName) {
    const text = stateName === 'shared' ? `Shared · feedback/${state.page}.json`
      : stateName === 'failed' ? 'Save failed · changes kept here'
      : 'This browser only';
    document.querySelectorAll('[data-feedback-mode]').forEach(el => {
      el.textContent = text;
      // data-mode, not data-state: the mock hides every [data-state] that is not the selected state variant.
      el.dataset.mode = stateName;
      el.title = stateName === 'shared' ? text : text;
    });
    document.querySelectorAll('[data-feedback-retry]').forEach(el => {
      el.hidden = stateName !== 'failed';
      el.classList.toggle('hidden', stateName !== 'failed');
    });
  }

  function localOnlyList() {
    // Compare the browser cache with the last server document: comments already synced are not
    // counted even though they stay in localStorage as a cache.
    return readLocal().filter(c => !c.deleted && !state.remoteIds.has(c.id));
  }
  function localOnlyCount() { return localOnlyList().length; }

  function updateImportButtons() {
    const n = localOnlyCount();
    document.querySelectorAll('[data-feedback-import]').forEach(el => {
      const show = state.mode === 'shared' && !state.readOnly && n > 0;
      el.hidden = !show;
      el.classList.toggle('hidden', !show);
      el.textContent = `Import browser comments (${n})`;
    });
  }

  function toast(message) {
    let el = document.getElementById('dk-feedback-toast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'dk-feedback-toast';
      el.setAttribute('role', 'status');
      el.style.cssText = 'position:fixed;right:16px;bottom:16px;z-index:9999;max-width:min(420px,90vw);padding:10px 14px;' +
        'border-radius:8px;background:#b91c1c;color:#fff;font:13px/1.5 system-ui,sans-serif;box-shadow:0 8px 24px #0004';
      document.body.appendChild(el);
    }
    el.textContent = message;
    el.hidden = false;
    clearTimeout(el._hide);
    el._hide = setTimeout(() => { el.hidden = true; }, 7000);
  }

  function statusOf(c) {
    if (c && STATUSES.includes(c.status)) return c.status;
    return c && c.done ? 'done' : 'open';
  }

  function normalize(c) {
    if (!c || typeof c !== 'object') return null;
    const out = { ...c };
    out.status = statusOf(out);
    out.createdAt = out.createdAt || out.at || now();
    out.updatedAt = out.updatedAt || out.createdAt;
    out.author = clean(out.author).slice(0, 60) || 'Reviewer';
    out.replies = Array.isArray(out.replies) ? out.replies.filter(r => r && r.id && r.text != null).map(r => ({
      id: String(r.id), author: clean(r.author).slice(0, 60) || 'Reviewer',
      text: String(r.text).slice(0, 4000), at: r.at || out.updatedAt,
    })) : [];
    out.deleted = Boolean(out.deleted);
    if (out.deleted && !out.deletedAt) out.deletedAt = out.updatedAt;
    if (!out.anchor && (out.frame != null || out.x != null || out.y != null)) {
      // 3.1 mock comments (frame 'screen') had no frameIndex; schema 2 requires an integer.
      out.anchor = { frame: out.frame || 'screen', frameIndex: Number.isInteger(out.frameIndex) ? out.frameIndex : 0, x: out.x, y: out.y, near: out.near };
    }
    // done stays as a 3.1 mirror; status is authoritative from 3.2 on.
    out.done = out.status === 'done';
    return out;
  }

  function migrate(list) {
    if (!Array.isArray(list)) {
      // A 3.1 feedback file is a bare array; a 3.2 document has comments.
      if (list && Array.isArray(list.comments)) return list.comments.map(normalize).filter(Boolean);
      return [];
    }
    return list.map(normalize).filter(Boolean);
  }

  function isDeleted(c) { return Boolean(c && c.deleted); }

  function replyKey(r) { return `${r.at || ''}|${r.id}`; }

  function mergeReplies(a, b) {
    const map = new Map();
    for (const r of [...(a || []), ...(b || [])]) {
      const n = { id: String(r.id), author: clean(r.author).slice(0, 60) || 'Reviewer', text: String(r.text || '').slice(0, 4000), at: r.at || '' };
      if (!map.has(n.id)) map.set(n.id, n);
    }
    return [...map.values()].sort((x, y) => replyKey(x).localeCompare(replyKey(y)));
  }

  function stableBase(c) {
    const pick = ['status', 'type', 'text', 'deleted', 'deletedAt', 'author', 'component', 'anchor'];
    return JSON.stringify(pick.map(k => c[k] == null ? null : c[k]));
  }

  function mergeOne(a, b) {
    const ta = Date.parse(a.updatedAt) || 0, tb = Date.parse(b.updatedAt) || 0;
    let base;
    if (ta !== tb) base = ta > tb ? a : b;
    else if (Boolean(a.deleted) !== Boolean(b.deleted)) base = a.deleted ? a : b;
    else if ((a.replies || []).length !== (b.replies || []).length) base = (a.replies || []).length > (b.replies || []).length ? a : b;
    else if (a.id !== b.id) base = String(a.id) < String(b.id) ? a : b; // schema §1.4: lower id wins
    else base = stableBase(a) <= stableBase(b) ? a : b; // same id: deterministic content tie
    const other = base === a ? b : a;
    const out = { ...base };
    out.createdAt = a.createdAt || b.createdAt;
    out.author = base.author || other.author;
    out.replies = mergeReplies(a.replies, b.replies);
    out.status = statusOf(base);
    out.done = out.status === 'done';
    out.deleted = Boolean(base.deleted);
    out.deletedAt = out.deleted ? (base.deletedAt || out.updatedAt) : null;
    return out;
  }

  function mergeLists(a, b) {
    const map = new Map();
    for (const c of [...migrate(a), ...migrate(b)]) {
      if (!map.has(c.id)) map.set(c.id, c);
      else map.set(c.id, mergeOne(map.get(c.id), c));
    }
    return [...map.values()].sort((x, y) =>
      String(x.createdAt || '').localeCompare(String(y.createdAt || '')) || String(x.id).localeCompare(String(y.id)));
  }

  function readLocal() {
    try {
      const raw = JSON.parse(localStorage.getItem(state.storeKey) || '[]');
      return migrate(raw);
    } catch { return []; }
  }

  function writeLocal() {
    if (!state.allowWrite) return; // never overwrite the 3.1 cache before the first successful PUT
    try { localStorage.setItem(state.storeKey, JSON.stringify(state.comments)); }
    catch { toast('Could not save in this browser'); }
  }

  function replace(list) {
    // Keep both the array and the existing comment objects: a card's event handler holds its
    // comment, and a poll/merge must update that object instead of replacing it. Otherwise a
    // reply added while the panel was not re-rendered (typing) would land on a detached copy.
    const previous = new Map(state.comments.map(c => [c.id, c]));
    const next = list.map(c => {
      const old = previous.get(c.id);
      if (!old) return c;
      Object.assign(old, c);
      return old;
    });
    state.comments.length = 0;
    for (const c of next) state.comments.push(c);
  }

  function changed() {
    if (state.onChange) state.onChange();
  }

  function localOnly(remote) {
    if (!remote.length) return state.comments.some(c => !isDeleted(c));
    const byId = new Map(remote.map(c => [c.id, c]));
    return state.comments.some(c => {
      if (isDeleted(c)) return !byId.has(c.id);
      const r = byId.get(c.id);
      if (!r) return true;
      return (Date.parse(c.updatedAt) || 0) > (Date.parse(r.updatedAt) || 0);
    });
  }

  function importedMarker() {
    try { return Number(localStorage.getItem(`design-kit.imported.${state.page}`) || -1); } catch { return -1; }
  }
  function markImported(revision) {
    try { localStorage.setItem(`design-kit.imported.${state.page}`, String(revision)); } catch {}
  }

  function handleRemote(doc) {
    if (!doc) return;
    if (doc.version && doc.version > VERSION) {
      state.readOnly = true;
      replace(migrate(doc.comments));
      changed();
      toast('This feedback file was written by a newer design-kit; read-only.');
      return;
    }
    const remote = migrate(doc.comments || doc);
    const remoteRev = Number.isInteger(doc.revision) ? doc.revision : 0;
    state.loading = false;
    state.remoteIds = new Set(remote.map(c => c.id));
    updateImportButtons();
    const needsPush = state.mode === 'shared' && !state.readOnly && localOnly(remote);
    const merged = mergeLists(state.comments, remote);
    replace(merged);
    state.revision = remoteRev;
    changed();
    if (needsPush) push(merged);
  }

  async function pull() {
    if (state.mode !== 'shared' || state.readOnly || state.inflight) return;
    if (document.visibilityState !== 'visible') return;
    state.inflight = true;
    state.loading = true;
    changed();
    try {
      const r = await fetch(`/_feedback/${state.page}.json`, { cache: 'no-store' });
      if (r.ok) handleRemote(await r.json());
    } catch { /* local fallback: keep the browser copy, never lose it */ }
    finally { state.inflight = false; state.loading = false; updateImportButtons(); changed(); }
  }

  async function push(list) {
    if (state.mode !== 'shared' || state.readOnly) return false;
    let merged = mergeLists(list, list);
    state.inflight = true;
    try {
      for (let attempt = 0; attempt < 3; attempt++) {
        const r = await fetch(`/_feedback/${state.page}.json`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          cache: 'no-store',
          body: JSON.stringify({ version: VERSION, page: state.page, revision: state.revision, comments: merged }),
        });
        if (r.ok) {
          const doc = await r.json();
          replace(migrate(doc.comments || []));
          state.revision = Number.isInteger(doc.revision) ? doc.revision : state.revision + 1;
          state.dirty = false;
          state.allowWrite = true;
          writeLocal();
          state.remoteIds = new Set(state.comments.filter(c => !c.deleted).map(c => c.id));
          markImported(state.revision);
          renderBadge('shared');
          updateImportButtons();
          changed();
          if (state.pending) { state.pending = false; save(); }
          return true;
        }
        if (r.status === 409) {
          const doc = await r.json();
          merged = mergeLists(merged, migrate(doc.comments || []));
          if (Number.isInteger(doc.revision)) state.revision = doc.revision;
          continue;
        }
        break;
      }
    } catch { /* network down: fall through to the toast */ }
    finally { state.inflight = false; }
    state.dirty = true;
    if (state.pending) { state.pending = false; save(); }
    renderBadge('failed');
    updateImportButtons();
    toast('Could not save; your changes are in this browser');
    return false;
  }

  function flushKeepalive() {
    if (state.mode !== 'shared' || state.readOnly || !state.dirty) return;
    try {
      fetch(`/_feedback/${state.page}.json`, {
        method: 'PUT', keepalive: true,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ version: VERSION, page: state.page, revision: state.revision, comments: state.comments }),
      }).catch(() => {});
    } catch {}
  }
  function save() {
    writeLocal();
    updateImportButtons();
    if (state.mode !== 'shared' || state.readOnly) return;
    state.dirty = true;
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(() => {
      state.saveTimer = 0;
      if (state.inflight) { state.pending = true; return; }
      push(state.comments.slice());
    }, SAVE_DEBOUNCE_MS);
  }

  function touch(c) {
    if (!c) return;
    c.updatedAt = now();
    c.createdAt = c.createdAt || c.updatedAt;
    c.author = c.author || reviewer();
    c.replies = c.replies || [];
    c.deleted = Boolean(c.deleted);
    c.status = statusOf(c);
    c.done = c.status === 'done';
  }

  function add(partial, author) {
    const c = normalize({
      id: partial.id || (Date.now().toString(36) + Math.random().toString(36).slice(2, 8)),
      author: author || reviewer(),
      createdAt: now(), updatedAt: now(), status: 'open', deleted: false, replies: [],
      ...partial,
    });
    state.comments.push(c);
    save();
    return c;
  }

  function setStatus(c, status) {
    if (!c || !STATUSES.includes(status)) return;
    c.status = status;
    c.done = status === 'done';
    touch(c);
    save();
  }

  function addReply(c, text, author) {
    const body = String(text || '').trim();
    if (!c || !body) return false;
    c.replies.push({ id: 'r-' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6), author: author || reviewer(), text: body.slice(0, 4000), at: now() });
    if (statusOf(c) !== 'done') c.status = 'answered';
    touch(c);
    save();
    return true;
  }

  function remove(c) {
    if (!c) return;
    c.deleted = true;
    c.deletedAt = now();
    touch(c);
    save();
  }

  async function importLocal() {
    if (state.mode !== 'shared' || state.readOnly) return { ok: false, count: 0 };
    const local = readLocal();
    const only = local.filter(c => !isDeleted(c) && !state.remoteIds.has(c.id));
    if (!only.length) return { ok: true, count: 0 };
    replace(mergeLists(state.comments, local));
    changed();
    const ok = await push(state.comments.slice());
    if (ok) { state.allowWrite = true; writeLocal(); }
    updateImportButtons();
    return { ok, count: ok ? only.length : 0 };
  }

  function init(opts) {
    state.page = opts.page;
    state.storeKey = opts.storeKey;
    state.onChange = opts.onChange || null;
    let raw = '';
    try { raw = localStorage.getItem(state.storeKey) || ''; } catch {}
    if (raw) { try { localStorage.setItem(`design-kit.3.2.backup.${state.page}`, raw); } catch {} }
    replace(readLocal());
    // The engine calls save() once during boot; do not overwrite the 3.1 cache before the first
    // shared PUT (or the first user change) has succeeded.
    state.allowWrite = false;
    setTimeout(() => { state.allowWrite = true; }, 0);
    renderBadge('local');
    updateImportButtons();
    window.addEventListener('pagehide', flushKeepalive);
    window.addEventListener('beforeunload', flushKeepalive);
    document.addEventListener('click', e => {
      if (e.target.closest('[data-feedback-retry]')) {
        e.preventDefault();
        if (state.mode === 'shared') push(state.comments.slice());
      }
    });

    if (!state.started) {
      state.started = true;
      // No server can exist on file://; skip the request entirely (3.1 local mode, no error).
      if (location.protocol === 'file:') return state.comments;
      fetch('/_feedback/ping', { cache: 'no-store' })
        .then(r => r.ok ? r.json() : null)
        .then(j => {
          if (!j || !j.ok || (j.version && j.version !== VERSION)) return; // no server: stay local, no retry
          state.mode = 'shared';
          renderBadge('shared');
          updateImportButtons();
          pull();
          state.pollTimer = setInterval(() => {
            if (document.visibilityState === 'visible' && !state.dirty) pull();
          }, POLL_MS);
          window.addEventListener('focus', () => pull());
          document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') pull(); });
        })
        .catch(() => { /* file:// or no server: 3.1 local mode */ });
    }
    return state.comments;
  }

  window.DesignKitFeedback = {
    init, save, touch, add, remove, setStatus, addReply, importLocal, reviewer, setReviewer, hasReviewer,
    localOnlyCount, localOnlyList, refreshImport: updateImportButtons, renderBadge, statusOf,
    merge: mergeLists, migrate, normalize, toast,
    get comments() { return state.comments; },
    get mode() { return state.mode; },
    get revision() { return state.revision; },
    get readOnly() { return state.readOnly; },
    get loading() { return state.loading; },
    get page() { return state.page; },
    VERSION, STATUSES,
  };
})();
