# Changelog

## 3.3.0 — 2026-12-05
### Fixed
- **Prototype and session runner (final QA):** the tablet and mobile device frames kept the desktop 1024 px minimum width; they now show at 768/375 px, centred, with the prototype bar no longer scrolled out of view. The moderator shows the chosen outcome and SEQ as pressed, hides the empty scenario box, refuses Start until the participant window is open, and downloads a JSON copy only on `file://` or when the server save fails (it no longer downloads on every Save/End). Breadcrumb `/` separators are no longer read by screen readers.
- **Screen reader names (A7 tree check):** numbered review annotations (`.anno`) are `aria-hidden`, so a label reads "Username" instead of "Username 1"; the required `*` is alt-text empty and the engine sets `aria-required` on the control of a `.mk-req` label. In the example the purchase-order table opens a PO from a real link in the PO no. cell (keyboard and screen readers reach it) instead of a clickable `<tr>`.
- **Usability report markers (final QA):** the template and example `usability-test.md` now wrap the Results table in `<!-- RESULTS:START -->` … `<!-- RESULTS:END -->`, so `usability_report.py` fills it instead of leaving the file unchanged.
- **Usability session end (3.3):** in server mode **End session** now writes the final record with the latest `revision` (Save → End no longer answers 409 and leaves the server record `incomplete`). A stale revision retries once with the server's revision, a failed final save keeps the session `incomplete` and shows a retry message instead of reporting success, and Start recovers a session whose create response was lost.
- **Procura example touch targets (3.3):** filter chips, pagination, tabs, icon buttons, form actions and checkbox rows are at least 44×44 at ≤700px without changing desktop spacing; breadcrumbs, checkbox rows, cards and table rows show a visible focus ring. The example now reports 0 A2/A3 warnings.
- **After End session (3.3):** a successful End clears the live session, revision and the resume marker, so the next Start (or **New participant**) opens a new session/P2 instead of appending to a `complete` record; a failed final save still downloads the local aggregate and keeps the session `incomplete` for retry. Escape inside a running task opens the Keep testing / End session dialog, Enter on a control nested in a `data-goto` container no longer navigates the container, and a first load with `#po-detail` (base id) opens that screen with `replaceState`.
- **End with a started task that was never saved (3.3):** End keeps that task in the record and marks the session `incomplete` (the moderator says the current task was not saved) instead of completing from the previously saved tasks and dropping it.

### Added
- **Prototype mode (3.3):** `?prototype=1` (or the toolbar button) hides the review tools and shows one real screen in the chosen device frame; Esc leaves, browser back/forward move between screens, and it stays inside the mock. `data-goto="<screen>"` turns a button, link or row into navigation from the markup (click and Enter), `data-goto-state` opens a state, and `data-goto="none"` says the control is intentionally inert (toast "Not part of this prototype"). Existing `onclick="showScreen(...)"` keeps working.
- **Usability sessions (3.3):** the prototype has a moderator panel and a participant view. Tasks come from one ```json usability-tasks block in usability-test.md (id, title, scenario, start, screens, success screen/state/marker); for `file://` `_tools/sync_tasks.py` embeds the same JSON in mock.html, and the runner fetches the Markdown when a server is available. It records time, clicks, misclicks and the screen path, offers Pass / Pass with help / Fail and SEQ 1–7, and saves at Start plus on Save/abandon: POST creates a `s_<date>_<n>` record, PUT (and a POST alias for pagehide) updates it with a revision.
- **Session API and report (3.3):** `_tools/serve.py` serves create, resume (GET one record), update and the daily aggregate under `usability/`, with revision/409, terminal `complete`, atomic writes and a 1 MiB daily cap. `_tools/usability_report.py` fills the `RESULTS` table in usability-test.md — success n/N (pass only), median time, mean SEQ, most revisited screens — counts only complete sessions and lists started/incomplete ones separately.
- **Flow and accessibility checks (3.3):** `_tools/sync_diagrams.py --flow design.md mock.html` writes the screen graph from valid `data-goto`/`showScreen` edges, and `verify.py` reports dangling targets, unreachable screens, dead links and missing task markers. It also checks A1 accessible name, A2 target size at 390, A3 keyboard focus order and A4 structure, with `data-a11y-ignore="target-size"` plus a reason for a deliberate exception.
- **Usability runner tests (3.3):** the browser suite also covers embedded tasks on `file://`, the `pagehide` POST alias, moderator resume via GET, Start → Save → End against `serve.py`, a second participant after End, End with an unsaved task, the Esc dialog during a task, a nested control inside `data-goto`, and the initial screen hash.

### Known limitations
- **Session saving needs `serve.py`:** on `file://` tasks are read from the embedded block and the session can only be downloaded as `results-<date>.json`; shared saving, resume and the 409 flow need the local server. A pagehide update via `sendBeacon` is best effort (browsers may drop bodies over roughly 64 KB); the started record remains.
- **Not verified yet:** VoiceOver/screen-reader passes and the CI Playwright 1.49.1 behaviour are still open; A2/A3 browser checks run locally only when Playwright is installed.

## 3.2.0 — 2026-12-05
### Added
- **Shared review panel (F1):** cards show author, `createdAt` time, status (open/answered/done; answered filters as Open) and replies; the first comment asks the reviewer name inline (no prompt); a new comment is a draft until **Add comment**; delete and import confirm inline; the mode badge shows Shared / This browser only / Save failed with Retry; Import writes only comments that are still browser-only; 3.1 browser comments migrate automatically.
- **Shared review (F1):** `_tools/serve.py` (Python standard library) serves a project on `http://127.0.0.1:8932` and stores review comments in `feedback/<page>.json` for the `wireframes` and `mock` pages. Pages open over that address see each other's comments; a page opened from `file://` or without the server keeps the 3.1 browser-only mode and never loses local comments. Writes are atomic, a page carries a `revision` so a stale tab gets 409 instead of overwriting, deleted comments stay as tombstones, comments carry author/createdAt/updatedAt/status and replies, and 3.1 comments can be imported. A file that cannot be read or validated is copied to `<page>.json.bad-<stamp>` before a new save may replace it.
- **Version compare (F2):** `_tools/snapshot.py` captures every screen at desktop and mobile into `versions/<ver>/` with `boxes.json` (and, for `file://`, `versions/index.js` and per-version `boxes.js`). `compare.html` picks two versions, a page, a screen and a device, then shows side-by-side panes or a slider and highlights added, removed, moved (over 8 px) and resized (over 4 px) components. It works from `file://`: no JSON is fetched, the version data is loaded as scripts.
- **React starter export (F3):** `_tools/export_react.py` turns `mock.html` plus the design.md §5.1 component mapping into `export/react/screens/<Pascal>.tsx`, generated components for rows without a Source, Tailwind tokens from `export_tokens.py`, `manifest.json` and a short README. It converts class/for/style, closes void tags, removes engine scripts and handlers, moves example text into a `copy` constant and turns `data-state` into a `state` prop. The output is starter code — no data fetching, interactions are TODOs, accessibility still needs a review — and CI checks its structure with Python (no Node).

### Fixed (final QA)
- The mock's Shared / This browser only badge was always hidden: it used `data-state`, which the mock's state switcher hides on every element that is not the chosen variant. It now uses `data-mode`.
- A 3.1 mock comment (frame `screen`, no `frameIndex`) migrated into an anchor the server rejects, so the page stayed on Save failed. Migration now defaults `frameIndex` to 0.
- Wireframe comment, draft and reply text boxes fill the card again (they were 178 px wide).
- `compare.html` on a wide screen keeps its options on one wrapping line instead of a 255 px column.
- `snapshot.py` names buttons, links and headings by their visible text (the 3.1 rule), and `compare.html` also pairs components by tag + label, so a button whose size or variant class changed shows as resized, not removed + added.
- React export: mapped package components (e.g. `NavLink` from `react-router`) are imported, router links get `to` instead of `href`, sample field values become `defaultValue` / `defaultChecked`, `inputmode` and similar attributes are camel-cased, and custom elements such as `<iconify-icon>` get `types/custom-elements.d.ts`. The procura example now passes `tsc --strict` and `vite build` with stub components.

### Known limitations
- §5.1 rows that span several elements do not map automatically; only props written in the Code component cell and size (sm/lg) are applied.
- States other than the first are not exported as separate files; they are listed as TODO comments.
- The compare page shows the four change types from the requirements; a change that is neither moved nor resized gets no outline.
- Exported React code is not type-checked in CI (no Node there); the example was checked locally with `tsc --strict` + `vite build`.

## 3.1.0 — 2026-12-04
- The component gallery's inline confirm dialog stays inside its own 16rem box without Tailwind (offline or CDN blocked); before, it covered the form fields above it.
- Comment outlines and dots keep their own margin when a frame or screen uses Tailwind `space-y-*` (the utility's 16px top margin pushed the outline below its component).
- Comment outlines sit exactly on the component box: no 5px padding, no glow ring on the selected outline, and hover or pick highlights drawn on the component edge. Outlines are placed in px inside the frame (the device bezel and padding no longer shift them) and redrawn once fonts load and whenever frame content changes size, so the first draw fits too.

### Added
- **Dashed component outlines (review UI):** a comment draws a dashed outline exactly on its component box instead of a numbered pin; one outline covers every comment on that component, and the numbers stay in the panel cards. Clicking an outline selects all its cards; hover/selection thickens the line; open/done/selected use the review mock colours (light #08717d / #647578, dark #34c5d5 / #9eacae), and an outline is tabbable with Esc clearing the selection. Legacy coordinate-only comments are small dots, labelled "No component · old pin position". A component that cannot be found has no outline; its card keeps the warning.
- **Component comments (3.1):** a comment now stores the component it was attached to — its id, `data-*` attributes, the `wf-*`/`mk-*` classes it is made of, a human label and a CSS path as the last resort. Pins sit on that component instead of a coordinate, so the same comment works on desktop and at 375, and it follows the component when the design moves.
- The mockup engine has the same comment system as the wireframe (localStorage per path, `mk-feedback:`), with comments, Export, Open, Mark done, Copy text and the once-only link rule unchanged.
- Markdown export adds a `Component:` line under each `## [id]` / `## [id:mock]` heading and names the component in each item; legacy coordinate comments keep their `position (x%, y%)` line.
- A component that is gone reads **Can't find this component** with *it may have been renamed or removed. The comment is kept.*, and the list says **1 comment cannot find its component** — never a silent drop.
- Keyboard: Tab reaches every pin and control, Enter opens a pin's comment, Esc leaves comment mode; pins and chips keep 4.5:1 contrast.

### Fixed
- A hidden component (`display:none`, zero-size box) is now counted in the panel (`1 comment cannot find its component`) and the canvas warning — previously only its pin changed, so the counters stayed at 0. Works in both engines; the mock computes missing from the rendered iframe and follows style/state changes.
- A removed component that had an `id` or `data-*` is reported missing instead of silently re-attaching to a leftover element with the same class; class-only matches must still be unique (or carry a matching label).
- Components the engine builds at runtime (the component gallery, e.g. `#g-nt`) resolve correctly and no longer read as `Can't find this component` in the panel or the export.
- **Tab/Enter pick is implemented**, matching the hint: Tab walks components, Enter attaches a comment to the focused one (wireframe and mock, 375 included).
- At 375 the page no longer scrolls sideways (wireframe 670px, mock 1040px → 375px): thumbnails clip in their card, the mock stage fits the frame, and the device/panel keeps its own scroll.
- The comment label strips engine chrome (`.anno`, pins, `[data-cid]`, `[aria-hidden=true]`) before reading text, so a label reads "Username", not "Username 1"; buttons/links/headings use their visible text, form fields use their field name.
- Comment mode no longer draws a red dashed outline around the device frames themselves, and mobile shows a single Comments button (the sheet toggle).
- `wireframes.html` / `mock.html` no longer throw `tailwind is not defined` when the Tailwind CDN is blocked (offline or a test that aborts external requests); the config script is guarded.
- Export reads the missing state computed while the pins were rendered, so a component that resolves on screen is never reported as `Can't find this component` in the export (the detached template clone is gone; a component that repeats across device frames no longer looks ambiguous).
- A comment's label uses the visible text for buttons, links and headings (e.g. **Sign in**); a form field uses its field name only (`aria-label`, `aria-labelledby`, `<label for>` / wrapping label, placeholder, nearest `wf-label`/`mk-label`, else no label and the chip/export show the class alone). Typed values, input text, chat text and sample content are never used. Identity is id → unique `data-*` → unique class → CSS path; the label only disambiguates duplicates.
- Pick-time state (`mk-pick`/`wf-pick` classes and `data-wf-tab`/`data-mk-tab`) is no longer saved as part of a component, so a comment made with Tab/Enter still resolves after a reload instead of reading as missing.
- The mock's shell↔iframe messages now check `event.source` (and `event.origin` when served over http(s)) and post with a concrete target origin (`'*'` only on `file://`); a `comment-focus` id is validated (`A-Za-z0-9_-`) before it is used in a selector.

### Known limitations
- The wireframe toolbar wraps to two rows at 1440 when both Notes and Thumbnails are shown (the mock toolbar stays on one row).

### Tests
- Browser tests cover add / edit / delete / Done, a layout change that keeps the comment attached, a removed component, export, legacy coordinates, and the outline staying on its component at 375 for both engines — including a ±1px box match on the mobile wireframe (frame padding) and the mock.
- QA DK31-01…05: hidden-component counters and canvas warnings, removed class-only components, runtime gallery components (panel and export), Tab/Enter pick, and no horizontal page scroll at 375 for the overview, single screen and mock shell.

## 3.0.0 — 2026-11-25

### Breaking
Projects made with 2.0.0 fail `verify.py` until they add the hand-off tables (the user chose ERROR, not WARN).
- design.md §7 inventory needs `Req ID`, `Priority` (`MVP` · `P2` · `P3` · `Later`) and `Status` (`draft` · `review` · `approved` · `changed`) columns, filled on every row. Columns are now read by name, not position.
- ux-spec.md needs `## Roles & permissions` (`### Roles` + `### Permission matrix`), `## Acceptance criteria` (≥ 1 row per inventory screen) and `## Accessibility` as a per-screen table — `## Accessibility notes` no longer counts.

### Migrating a 2.0.0 project
1. Copy the new `scripts/*.py` into the project's `_tools/` (or run `update_engine.py`), then run `verify.py` to list what is missing.
2. design.md: add `Req ID | Priority | Status` to §7 after Mockup; rename §4 to "Spacing, radius, elevation, motion, layers" and add §4.1–4.3 from the template; add §5.1 Component mapping.
3. ux-spec.md: add `## Roles & permissions` after User flow, `## Acceptance criteria` after Screens, `## Formats & locale` after Copy deck; replace `## Accessibility notes` with `## Accessibility` (table + `### Global`), moving the old bullets.
4. Re-export tokens, verify to 0 errors, bump the design version (minor) with a changelog row. `examples/procura-design` 1.1 shows the result.

### Added
- **Hand-off tables** in the templates and `references/handoff-tables.md`: roles & permission matrix, acceptance criteria (Given / When / Then), inventory Req ID / Priority / Status, component mapping (design.md §5.1: `mk-*` → code component, kit ARIA states → the library's real props), formats & locale (date, time, timezone, number, currency, plural; CLDR patterns, Thai era).
- **Accessibility beyond contrast** in `references/states-and-accessibility.md` and the spec's per-screen table: aria-live announcements, focus on open / focus return, tab order, WCAG 2.2 target size and focus-not-obscured, 200% zoom / reflow, dynamic type, error summaries.
- **Motion, breakpoint and z-index tokens** (design.md §4.1–4.3) exported to `tokens/`; spec layout rules name breakpoints (`md`, `lg`).
- **Optional design sections** (verified only when present — no new errors for existing projects): ux-spec `## Users & jobs` (personas, jobs to be done, journey), `## Notifications` (triggers, copy per channel × locale with `{{variables}}`, channel limits counted without Thai combining vowels/tone marks), `## Analytics events` (common properties + events), `## Charts`; design.md `## 8. Voice & tone` and `## 9. Assets` (per-platform sizes and formats); new `design-qa.md` (pre-handoff heuristic checklist, build-vs-mock tolerances, build review log).
- References: `users-and-journeys.md`, `design-qa.md`, `content-and-messages.md` (voice, sendable notifications — consent, lock-screen privacy, plain text — and analytics naming without personal data), `assets.md` (web / iOS / Android / email sizes), `data-viz.md` (chart choice, chart accessibility, palette).
- `examples/procura-design` 1.2 uses all of them except Charts (no charts in v1).

## 2.0.0 — 2026-11-23

### Breaking
Projects that passed `verify.py` before may now fail it.
- `verify.py` errors on any text below 4.5:1 on any mock screen in any theme (it used to check none). The old **Industrial Teal** preset fails: its `brand-600` `#0d9488` is 3.74:1 on white — update §2.9 and `const themes` to `#0f766e` / `#115e59` / `#134e4a`.
- `verify.py` warns when `usability-test.md` is missing and errors when it has fewer than 5 tasks, a task without `**Success:**`, or screens not in the inventory.

### Added
- **Keyboard behavior in the mock engine** (WAI-ARIA patterns, wired by role): tabs with ←/→/Home/End and `aria-controls` panels; `openDialog('id')` / `closeDialog('id')` with focus moved in, Tab trapped, Esc to close and focus returned; menu buttons (`aria-haspopup=menu`) with ↑/↓/Home/End/Esc; `role=switch`; single-select chips (`data-select="single"`). The component gallery demonstrates each, and browser tests cover them.
- **`usability-test.md`** deliverable: goals, participants + screener, setup, five tasks (scenario, screens, success, watch-for), measures (success, time, errors, SEQ, SUS), severity scale, results table. Workflow step 9 in SKILL.md; Procura example included.
- **Device-specific markers**: `<span class="anno" data-device="desktop">` — the visibility check skips them at other widths (no more warnings for desktop-only elements).
- Color presets in `references/color-system.md` now list a `brand-600` that is ≥ 4.5:1 on white (Teal `#0f766e`, Green `#15803d`, Orange `#c2410c`) with its ratio.

### Tooling
- **CI**: every PR runs `./tools/check.sh` — unit tests for the scripts, `verify.py` on `examples/procura-design`, browser tests on the template and the example (no JS errors, the State switcher shows exactly one variant, text ≥ 4.5:1 in every theme at desktop and mobile widths) and the zip build. The tests fail on each bug fixed in 1.2.1.
- **`examples/procura-design`**: a full design project (purchase-order approval, 5 screens) made with the skill — the CI fixture and the docs site's live demo.
- **Engine version stamp**: `_engine/VERSION`; `verify.py` warns when a project's engine is older than its tools or unstamped. New `_tools/update_engine.py` refreshes `_engine/` and `_tools/` from the installed skill without touching design files.
- **`tools/release.sh prepare|tag X.Y.Z`**: writes the version everywhere it lives, dates the changelog, opens the release PR, and tags only when `main` carries that version. The Release workflow now reacts only to `vX.Y.Z` tags and also checks `_engine/VERSION`.
- **Docs site redesign**: live demo, install tabs (keyboard accessible), copy buttons, mobile section nav, dark mode, changelog rendered from `CHANGELOG.md`, version read from one meta tag.

### Fixed
- The contrast check (tests and verify) skipped anything inside a `.hidden` class, including `hidden md:block` tables that are visible on desktop.

## 1.2.1 — 2026-11-23
- **Wireframe component kit**: ~35 grayscale `wf-*` blocks (text, buttons + states, form controls incl. check/radio/toggle/chips, table, badges, stats, charts, list, top bar, sidebar, tabs, breadcrumb, pagination, stepper, mobile app/tab bar, modal, bottom sheet, menu, banner, toast, skeleton, empty). Error states use dashed borders + a mark, never color alone.
- **Components page** in the wireframe toolbar (`#components`): live demo + copyable markup for every block.
- **Mock component kit**: themeable `mk-*` components driven by the `--c-*` tokens — buttons (variants, sizes, disabled, `aria-busy` loading, icon), fields (`aria-invalid` error, disabled, help), select/textarea, checkbox/radio/switch, chips, card, table, badges, stat, avatar, progress, side nav, tabs, breadcrumb, pagination, dialog, menu, alerts, toast, tooltip, skeleton, empty. 40px targets (44px on coarse pointers), `prefers-reduced-motion` respected.
- **AA in dark themes**: the engine flags dark themes (`.theme-dark`) and swaps 700-on-50 tinted text (below 4.5:1 on dark tints) for body text, keeping the hue in the dot/bar.
- Inactive `data-state` variants are hidden with `!important`, so kit components that set their own `display` (mk-empty, mk-alert) never leak into other states.
- **Component gallery** on `design-system:mock`, rendered by the engine with icons from the project's `icons` map.
- Templates use the kits; the example `list` wireframe shows sidebar, top bar, table, badges and pagination.
- verify.py warns on `wf-*` / `mk-*` classes not defined by the kits.
- Fix: the example `list` wireframe's `data-notes` broke on unescaped quotes, losing note 2.
- Fix: `export_tokens.py` and `verify.py` read a §2.4 row like `| bg-page | neutral-50 | #020617 |` as a token row, overwriting `neutral-50` with the dark hex in tokens/ and verify (regexes now anchored to the row start).
- Fix: the mock's State → Error option never showed error variants (sent `Error`, screens use `data-state="error"`).

## 1.1.0 — 2026-11-21
- **English by default**: design.md, ux-spec.md, wireframe/mock copy, sample data and the review-tool chrome are English unless the app's UI language says otherwise; localized apps record every locale's exact strings in the spec's **copy deck**. Feedback markers are now Fix / Add / Remove / Question (older Thai exports still parse).
- **The spec must stand alone**: ux-spec.md carries a per-screen state matrix, a behavior list (autofocus, keyboard type, save success/failure navigation, optimistic updates, auto-save), an interactions table, the copy deck, and fields & validation with exact error text — never details that live only in a wireframe annotation.
- **Wireframes + mock in one pass**: the workflow builds `mock.html` alongside `wireframes.html`, screen by screen, so lo-fi and hi-fi are delivered together.
- **`:mock` screen pairing**: every mock screen id ends with `:mock` and pairs 1:1 with the wireframe screen; verify.py enforces the pairing against the inventory.
- **Realtime theme picker in the mock**: toolbar dropdown with Default / Dark / palette presets (Corporate Blue, Industrial Teal, Neutral Mono) from design.md §2.9 — token overrides applied as CSS variables, choice remembered per browser; static `:root` defaults make theme switches and live design-tool edits restyle the whole app (screens + shell chrome) instantly, and a realtime bridge mirrors `--c-*` changes into the screen iframe.
- **Dark mode**: design.md §2.4 usage tokens gain a Dark column (plus dark contrast checks); `tokens/` exports dark values.
- **Non-web stacks**: design.md §2.8 platform mapping (token → the app's actual constant → hex, e.g. Flutter `AppColors`), exported into tokens.json.
- `mockup.html` is now `mock.html` (legacy names still found by verify.py, with a rename warning).
- **verify.py** warns on empty spec tables, a missing Dark column, missing platform mapping, `:mock` pairing, usage-token/theme drift, and missing `:root` defaults.

## 1.0.0 — 2026-11-20
First public release.
- Project folder output: design.md, ux-spec.md, wireframes.html, mockup.html, `_engine/`, `_tools/`, tokens, AGENTS.md
- Wireframes: every screen, Desktop / Tablet / Mobile filter, zoom & pan, pinned review comments with markdown export, Diagrams page
- Mockup: review shell with device preview, state switcher, notes sidebar, design-system page (swatches, contrast, icons)
- Dev diagrams in the spec (user flow, ER, state, sequence) synced into the wireframe
- Color system with computed contrast, icon guidance against the "AI look", Thai-specific typography rules
- `verify.py` consistency checks across all files
