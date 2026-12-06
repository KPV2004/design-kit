#!/usr/bin/env python3
"""Browser tests for the review engines, run against the template and examples/procura-design.

Run: python tests/test_browser.py          (needs: pip install playwright && playwright install chromium)

Checks, each on a real Chromium page:
  - no JS errors in wireframes.html / mock.html (shell and frame mode)
  - the wireframe Components page renders every wf-* block
  - the mock State dropdown shows exactly the chosen data-state variant (Default / Empty / Loading / Error)
  - every visible text element on every mock screen and the component gallery is >= 4.5:1
    in every theme, at desktop and mobile widths
Color swatches on the design-system page are skipped: they show each color with its own ratio.
Exit code 1 on any failure.
"""
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

# playwright is imported in main(), so `unittest discover` can import this file on machines without it

ROOT = Path(__file__).resolve().parent.parent
PROJECTS = {
    'template': ROOT / 'skills/design-kit/assets/project',
    'example': ROOT / 'examples/procura-design',
}
failures = []

# Same contrast check verify.py runs, so the tests and the tool can't drift apart.
sys.path.insert(0, str(ROOT / 'skills/design-kit/scripts'))
from verify import CONTRAST_JS  # noqa: E402


def save_draft(pg, text):
    """Fill the draft card and press Add comment (new comments are drafts per 3.2 UI)."""
    pg.wait_for_selector('[data-draft]', timeout=8000)
    pg.fill('[data-draft=text]', text)
    pg.click('[data-draft=add]')
    pg.wait_for_timeout(400)


def mock_ready(pg):
    """Wait for the mock's iframe to render its active screen and return the frame."""
    pg.frame_locator('#frame').locator('.screen.active').first.wait_for(state='visible', timeout=20000)
    return [f for f in pg.frames if f != pg.main_frame][0]


def block_cdn(route):
    """Serve an empty body for the icon and diagram CDNs, with the type the page expects. Aborting
    some of these left `document.readyState` at 'loading' in Chromium under load; an instant local
    response is deterministic and the pages already guard a missing mermaid/iconify.
    Tailwind is let through: the mocks are styled with it, so layout, Esc-to-close (`.hidden`) and
    dark-theme contrast are only meaningful with it loaded. (Some Playwright versions never route a
    file:// page's https requests, so blocking it also made local and CI runs test different pages.)"""
    if route.request.url.startswith('https://cdn.tailwindcss.com/'):
        route.continue_()
        return
    rt = route.request.resource_type
    ct = {'script': 'application/javascript', 'stylesheet': 'text/css', 'document': 'text/html'}.get(rt, 'text/plain')
    route.fulfill(status=200, content_type=ct, body='')


def fail(msg):
    failures.append(msg)
    print('FAIL', msg)


def keyboard_checks(pg, name):
    def check(cond, what):
        if not cond:
            fail(f'{name} keyboard: {what}')
    active = lambda: pg.evaluate("document.activeElement.id || document.activeElement.textContent.trim()")
    # Tabs: arrow keys move selection and show the matching panel
    pg.focus('#g-tab-1'); pg.keyboard.press('ArrowRight')
    check(active() == 'g-tab-2', 'ArrowRight on a tab does not move focus to the next tab')
    check(pg.get_attribute('#g-tab-2', 'aria-selected') == 'true', 'focused tab is not selected')
    check(pg.is_visible('#g-panel-2') and not pg.is_visible('#g-panel-1'), 'tab panels do not follow the selected tab')
    pg.keyboard.press('End'); check(active() == 'g-tab-3', 'End does not jump to the last tab')
    # Menu: Enter opens and focuses the first item, arrows move, Esc closes and returns focus
    btn = '[aria-controls="g-menu"]'
    check(not pg.is_visible('#g-menu'), 'menu is open before it is triggered')
    pg.focus(btn); pg.keyboard.press('Enter')
    check(pg.is_visible('#g-menu') and pg.get_attribute(btn, 'aria-expanded') == 'true', 'Enter does not open the menu')
    check('Edit' in active(), 'opening the menu does not focus the first item')
    pg.keyboard.press('ArrowDown'); check('Delete' in active(), 'ArrowDown does not move to the next menu item')
    pg.keyboard.press('Escape')
    check(not pg.is_visible('#g-menu') and pg.evaluate(f"document.activeElement.matches('{btn}')"), 'Esc does not close the menu and return focus')
    # Dialog: openDialog moves focus in, Tab is trapped, Esc closes and returns focus to the opener
    opener = 'button:has-text("Delete order") >> nth=0'
    pg.click(opener)
    check(pg.evaluate("!!document.activeElement.closest('#g-dlg-wrap')"), 'openDialog does not move focus into the dialog')
    for _ in range(4):
        pg.keyboard.press('Tab')
    check(pg.evaluate("!!document.activeElement.closest('#g-dlg-wrap')"), 'Tab escapes the open dialog')
    pg.keyboard.press('Escape')
    check(not pg.is_visible('#g-dlg-wrap'), 'Esc does not close the dialog')
    check(pg.evaluate("document.activeElement.textContent.includes('Delete order')"), 'closing the dialog does not return focus to its opener')
    # Switch and single-select chips
    sw = '#component-gallery [role="switch"]'
    before = pg.get_attribute(sw, 'aria-checked'); pg.click(sw)
    check(pg.get_attribute(sw, 'aria-checked') != before, 'clicking a switch does not toggle aria-checked')
    pg.click('#component-gallery .mk-chip:has-text("Approved")')
    check(pg.evaluate("[...document.querySelectorAll('#component-gallery [data-select=single] .mk-chip[aria-pressed=true]')].map(c => c.textContent)") == ['Approved'],
          'single-select chips allow more than one pressed chip')




def comment_checks(browser, kind, uri):
    """Component comments end to end: add (mouse + second comment on the same component), the
    dashed outline (no numbered pins), selection by outline, legacy dots, export, 375."""
    def check(cond, what):
        if not cond:
            fail(f'{kind} comments: {what}')

    pg = browser.new_page(viewport={'width': 1440, 'height': 900})
    pg.set_default_navigation_timeout(60000)
    pg.route('https://**', block_cdn)
    pg.on('pageerror', lambda e, pg=pg: fail(f'JS error on {pg.url}: {e}'))
    if kind == 'wireframe':
        goto_ready(pg, f'{uri}/wireframes.html')
        pg.wait_for_timeout(1500)
        sid = pg.evaluate("""(() => {
          const tpls=[...document.querySelectorAll('template[id]')];
          for (const t of tpls) { const h=document.createElement('div'); h.appendChild(t.content.cloneNode(true));
            if (h.querySelector('.frame-desktop .wf-btn')) return t.id; }
          return tpls[0] && tpls[0].id;
        })()""")
        pg.select_option('#screen-select', sid); pg.wait_for_timeout(600)
        pg.click('#c-mode')
        pg.locator('#sg-inner .frame-desktop .wf-h1').first.click(); pg.wait_for_timeout(300)
        save_draft(pg, 'first comment')
        stored = pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname)||'[]')")
        check(bool(stored and stored[0].get('component')), 'a clicked component is not stored')
        check('comment' in pg.inner_text('#s-count'), 'the comment count line is missing')
        pg.click('[data-act=export]'); pg.wait_for_timeout(200)
        md = pg.input_value('#export-text')
        check(f'## [{sid}]' in md, 'export lost the ## [id] heading')
        check('Component:' not in md.split('1.')[0], 'export still has a screen-level Component line')
        check('component ' in md and "(Can't find this component)" not in md, 'export lost or flags the component')
        pg.keyboard.press('Escape')

        # edit, Done, a layout move that keeps the outline on its component
        pg.fill('[data-cid] textarea', 'move the title to the top right')
        check(pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname))[0].text") == 'move the title to the top right',
              'editing the text is not saved')
        check(pg.eval_on_selector('#sg-inner .c-outline', "e => getComputedStyle(e).borderTopStyle + ' ' + getComputedStyle(e).borderTopColor") == 'dashed rgb(8, 113, 125)',
              'the open outline is not a 1.5px teal dashed line')
        pg.click('[data-cid] [data-c=toggle-done]'); pg.click('[data-cf=all]'); pg.wait_for_timeout(300)
        check(pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname))[0].done") is True, 'Done is not saved')
        check('0 open' in pg.inner_text('#s-count'), 'the count line does not follow Done')
        check('done' in (pg.get_attribute('[data-cid]', 'class') or ''), 'the done card is not marked faded')
        check('done' in (pg.get_attribute('#sg-inner .c-outline', 'class') or ''), 'the done outline is not marked done')
        check(pg.eval_on_selector('#sg-inner .c-outline', 'e => getComputedStyle(e).borderTopColor') == 'rgb(100, 117, 120)',
              'the done outline does not use the faded neutral colour')
        check(pg.eval_on_selector('#sg-inner .c-outline', 'e => getComputedStyle(e).opacity') != '1', 'the done outline is not faded')
        pg.click('[data-cid] [data-c=toggle-done]'); pg.click('[data-cf=open]'); pg.wait_for_timeout(200)
        pg.evaluate("""(() => { const s=document.querySelector('#sg-inner .frame-desktop'); const el=s.querySelector('.wf-h1'); if (el) s.appendChild(el); })()""")
        pg.wait_for_timeout(200)
        anchored = pg.evaluate("""(() => { const o=document.querySelector('#sg-inner .c-outline'); const el=document.querySelector('#sg-inner .frame-desktop .wf-h1');
          if(!o||!el) return false; const a=o.getBoundingClientRect(), b=el.getBoundingClientRect();
          return a.left>=b.left-10 && a.right<=b.right+10 && a.bottom>=b.top-10 && a.top<=b.bottom+10; })()""")
        check(anchored, 'the outline does not follow the component after it moves')

        # A second comment on the same component: one outline, no number on the canvas
        pg.click('#sg-inner .c-outline'); pg.wait_for_timeout(300)
        save_draft(pg, 'second comment')
        check(pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname)).length") == 2,
              'a second comment on the same component was not added')
        outlines = pg.eval_on_selector_all('#sg-inner .c-outline', 'els => els.length')
        check(outlines == 1, f'{outlines} outlines for one component (expected 1)')
        check(pg.eval_on_selector('#sg-inner .c-outline', 'e => e.textContent') == '', 'the outline shows a number')
        check(pg.get_attribute('#sg-inner .c-outline', 'tabindex') == '0', 'the outline is not tabbable')
        check(pg.eval_on_selector_all('#sg-inner .pin, #sg-inner .mk-pin', 'els => els.length') == 0, 'a numbered pin is still on the canvas')
        check(pg.eval_on_selector('#sg-inner .frame-desktop', 'e => getComputedStyle(e).outlineStyle') == 'none',
              'the frame itself is outlined in comment mode')

        # The outline selects every card of its component; Esc clears
        pg.click('#c-mode')
        pg.click('#sg-inner .c-outline'); pg.wait_for_timeout(200)
        check(pg.eval_on_selector_all('.c-item.sel', 'els => els.length') == 2, 'clicking the outline does not select all its cards')
        check('sel' in (pg.get_attribute('#sg-inner .c-outline', 'class') or ''), 'the selected outline is not highlighted')
        check(pg.eval_on_selector('#sg-inner .c-outline', 'e => getComputedStyle(e).borderTopWidth') == '2.5px', 'the selected outline is not thicker')
        pg.keyboard.press('Escape'); pg.wait_for_timeout(150)
        check(pg.eval_on_selector_all('.c-item.sel', 'els => els.length') == 0, 'Esc does not clear the selection')

        # Edit/delete still work
        pg.fill('[data-cid] textarea', 'first card edited')
        pg.click('[data-cid] [data-c=del]'); pg.wait_for_timeout(200)
        pg.click('[data-cid] [data-c=del-yes]'); pg.wait_for_timeout(200)
        after = pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname))")
        check([c for c in after if not c.get('deleted')].length == 1 and [c for c in after if c.get('deleted')].length == 1,
              'delete did not tombstone exactly one comment')

        # Legacy x/y comment: a small dot, no number; the card names it
        pg.evaluate("""(sid) => { const k='wf-feedback:'+location.pathname; const a=JSON.parse(localStorage.getItem(k)||'[]');
          a.push({id:'legacy1',key:'screen:'+sid,frame:'desktop',frameIndex:0,x:40,y:30,near:'Legacy',type:'Fix',text:'old pin',done:false,at:new Date().toISOString()});
          localStorage.setItem(k, JSON.stringify(a)); location.reload(); }""", sid)
        pg.wait_for_timeout(1600)
        dot = pg.query_selector('#sg-inner .c-dot')
        check(dot is not None, 'a legacy x/y comment has no dot marker')
        check((dot.text_content() or '').strip() == '', 'the legacy dot shows a number') if dot else None
        check('No component' in pg.inner_text('#s-comments') and 'old pin position' in pg.inner_text('#s-comments'),
              'the legacy card does not say No component / old pin position')
        pg.click('[data-act=export]'); pg.wait_for_timeout(200)
        check('position (40%, 30%)' in pg.input_value('#export-text'), 'the legacy comment is missing from the export')
        pg.keyboard.press('Escape')

        # A component that no longer exists: no outline, card + canvas warning kept
        pg.evaluate("""(sid) => { const k='wf-feedback:'+location.pathname;
          const a=JSON.parse(localStorage.getItem(k)||'[]').filter(c => !c.component);
          a.push({id:'gone1',key:'screen:'+sid,frame:'desktop',frameIndex:0,x:50,y:50,near:'gone',
            component:{tag:'div',id:null,classes:['wf-gone'],data:{},label:'gone',selector:'div.gone'},
            type:'Fix',text:'x',done:false,at:new Date().toISOString()});
          localStorage.setItem(k, JSON.stringify(a)); location.reload(); }""", sid)
        pg.wait_for_timeout(1600)
        check("Can't find this component" in pg.inner_text('#s-comments'), 'a removed component is not flagged in the list')
        check(pg.is_visible('#s-missing'), 'no missing-component summary line')
        check(pg.is_visible('#sg-warn'), 'the canvas warning is not shown for a missing component')
        check(pg.eval_on_selector_all('#sg-inner .c-outline', 'els => els.length') == 0, 'a missing component still has an outline')

        # A hidden component counts as missing (and gets no outline)
        pg.evaluate("localStorage.removeItem('wf-feedback:'+location.pathname)")
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(1600)
        pg.select_option('#screen-select', sid); pg.wait_for_timeout(400)
        pg.click('#c-mode')
        pg.locator('#sg-inner .frame-desktop .wf-h1').first.click(); pg.wait_for_timeout(300)
        save_draft(pg, 'hidden comment')
        pg.evaluate("document.querySelector('#sg-inner .frame-desktop .wf-h1').style.display='none'")
        pg.click('[data-cf=all]'); pg.wait_for_timeout(300)
        check(pg.is_visible('#s-missing') and pg.inner_text('#s-missing').startswith('1 comment'),
              'a hidden component is not counted in the comments panel')
        check(pg.eval_on_selector_all('#sg-inner .c-outline', 'els => els.length') == 0, 'a hidden component still has an outline')

        # 375: the outline stays on its component, the sheet opens, one Comments button
        pg.evaluate("localStorage.removeItem('wf-feedback:'+location.pathname)")
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(1600)
        pg.select_option('#screen-select', sid); pg.wait_for_timeout(400)
        pg.click('#c-mode')
        pg.locator('#sg-inner .frame-desktop .wf-h1').first.click(); pg.wait_for_timeout(300)
        save_draft(pg, 'mobile comment')
        pg.set_viewport_size({'width': 375, 'height': 812}); pg.wait_for_timeout(500)
        anchored = pg.evaluate("""(() => { const o=document.querySelector('#sg-inner .c-outline'); const el=document.querySelector('#sg-inner .frame-desktop .wf-h1');
          if(!o||!el) return false; const a=o.getBoundingClientRect(), b=el.getBoundingClientRect();
          return a.left>=b.left-10 && a.right<=b.right+10 && a.bottom>=b.top-10 && a.top<=b.bottom+10; })()""")
        check(anchored, 'the outline is not on its component at 375')
        pg.locator('#sg-inner .frame-mobile .wf-h1').first.click(); pg.wait_for_timeout(400)
        save_draft(pg, 'mobile frame comment')
        box = pg.evaluate("""(() => {
          const o=document.querySelector('#sg-inner .frame-mobile .c-outline');
          const el=document.querySelector('#sg-inner .frame-mobile .wf-h1');
          if(!o||!el) return null;
          const a=o.getBoundingClientRect(), b=el.getBoundingClientRect();
          return [a.left-b.left, a.top-b.top, a.right-b.right, a.bottom-b.bottom].map(v => +v.toFixed(2));
        })()""")
        check(box is not None and all(abs(v) <= 1 for v in box),
              f'the mobile-frame outline box differs from the component box: {box}')
        check(not pg.is_visible('#c-mode'), 'the duplicate Comments button is still visible on mobile')
        pg.click('#s-sheet-toggle'); pg.wait_for_timeout(300)
        check(pg.is_visible('#s-comments-panel'), 'the 375 comments sheet does not open')
        pg.click('#s-sheet-toggle')
    else:
        goto_ready(pg, f'{uri}/mock.html')
        pg.wait_for_timeout(2200)
        frame = mock_ready(pg)
        pg.click('#c-mode')
        frame.wait_for_function("document.body.classList.contains('is-commenting')", timeout=8000)
        pg.frame_locator('#frame').locator('.screen.active .mk-btn').first.click()
        pg.wait_for_timeout(400)
        save_draft(pg, 'first mock comment')
        stored = pg.evaluate("JSON.parse(localStorage.getItem('mk-feedback:'+location.pathname)||'[]')")
        check(bool(stored and stored[0].get('component')), 'mock comment has no component identity')
        check('comment' in pg.inner_text('#c-count-line'), 'mock comment count line is missing')
        pg.click('#c-export'); pg.wait_for_timeout(200)
        md = pg.input_value('#c-export-text')
        check(':mock]' in md, 'mock export lost the ## [id:mock] heading')
        check('Component:' not in md.split('1.')[0], 'mock export still has a screen-level Component line')
        check('component ' in md and "(Can't find this component)" not in md, 'mock export lost or flags the component')
        pg.click('#c-close-export')

        # Status colours, including the dark theme
        f0 = [f for f in pg.frames if f != pg.main_frame][0]
        check(f0.eval_on_selector('.screen.active .mk-outline', "e => getComputedStyle(e).borderTopStyle + ' ' + getComputedStyle(e).borderTopColor") == 'dashed rgb(8, 113, 125)',
              'the open mock outline is not a 1.5px teal dashed line')
        if pg.evaluate("[...document.querySelectorAll('#theme-select option')].some(o => o.value === 'Dark')"):
            pg.select_option('#theme-select', 'Dark'); pg.wait_for_timeout(500)
            f0 = [f for f in pg.frames if f != pg.main_frame][0]
            check(f0.eval_on_selector('.screen.active .mk-outline', 'e => getComputedStyle(e).borderTopColor') == 'rgb(52, 197, 213)',
                  'the dark mock outline does not use #34c5d5')
            pg.click('[data-mcf=all]'); pg.wait_for_timeout(200)
            pg.evaluate("document.querySelector('#c-list [data-mc=toggle-done]').click()"); pg.wait_for_timeout(400)
            # Leave comment mode and clear the selection so the done colour is not overridden by .sel
            pg.click('#c-count-line'); pg.keyboard.press('Escape'); pg.keyboard.press('Escape'); pg.wait_for_timeout(400)
            f0 = [f for f in pg.frames if f != pg.main_frame][0]
            check('done' in (f0.get_attribute('.screen.active .mk-outline', 'class') or ''), 'the dark done outline is not marked done')
            check(f0.eval_on_selector('.screen.active .mk-outline', 'e => getComputedStyle(e).borderTopColor') == 'rgb(158, 172, 174)',
                  'the dark done outline does not use #9eacae')
            pg.evaluate("document.querySelector('#c-list [data-mc=toggle-done]').click()"); pg.wait_for_timeout(400)
            pg.click('[data-mcf=open]'); pg.wait_for_timeout(200)
            pg.select_option('#theme-select', 'Default'); pg.wait_for_timeout(400)
            pg.click('#c-mode'); pg.wait_for_timeout(200)

        # Second comment on the same component: one outline, no number
        frame = [f for f in pg.frames if f != pg.main_frame][0]
        frame.locator('.screen.active .mk-outline').click(); pg.wait_for_timeout(400)
        save_draft(pg, 'second mock comment')
        check(pg.evaluate("JSON.parse(localStorage.getItem('mk-feedback:'+location.pathname)).length") == 2,
              'a second mock comment on the same component was not added')
        check(frame.eval_on_selector_all('.screen.active .mk-outline', 'els => els.length') == 1, 'the mock has more than one outline for one component')
        check(frame.eval_on_selector('.screen.active .mk-outline', 'e => e.textContent') == '', 'the mock outline shows a number')
        check(frame.get_attribute('.screen.active .mk-outline', 'tabindex') == '0', 'the mock outline is not tabbable')
        check(frame.eval_on_selector_all('.screen.active .mk-pin', 'els => els.length') == 0, 'a numbered mock pin is still on the canvas')

        # Outline selects all its cards; Esc clears
        pg.click('#c-mode'); pg.wait_for_timeout(150)
        frame.locator('.screen.active .mk-outline').click(); pg.wait_for_timeout(300)
        check(pg.eval_on_selector_all('#c-list .c-card.sel', 'els => els.length') == 2, 'clicking the mock outline does not select all its cards')
        pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
        check(pg.eval_on_selector_all('#c-list .c-card.sel', 'els => els.length') == 0, 'Esc does not clear the mock selection')

        # 375: outline on the component, sheet opens, one Comments button
        pg.set_viewport_size({'width': 375, 'height': 812}); pg.wait_for_timeout(700)
        frame = [f for f in pg.frames if f != pg.main_frame][0]
        anchored = frame.evaluate("""(() => { const o=document.querySelector('.screen.active .mk-outline'); const el=document.querySelector('.screen.active .mk-btn');
          if(!o||!el) return false; const a=o.getBoundingClientRect(), b=el.getBoundingClientRect();
          return a.left>=b.left-10 && a.right<=b.right+10 && a.bottom>=b.top-10 && a.top<=b.bottom+10; })()""")
        check(anchored, 'the mock outline is not on its component at 375')
        box = frame.evaluate("""(() => {
          const o=document.querySelector('.screen.active .mk-outline');
          const el=document.querySelector('.screen.active .mk-btn');
          if(!o||!el) return null;
          const a=o.getBoundingClientRect(), b=el.getBoundingClientRect();
          return [a.left-b.left, a.top-b.top, a.right-b.right, a.bottom-b.bottom].map(v => +v.toFixed(2));
        })()""")
        check(box is not None and all(abs(v) <= 1 for v in box),
              f'the mock outline box differs from the component box: {box}')
        check(not pg.is_visible('#c-mode'), 'the duplicate mock Comments button is still visible on mobile')
        pg.click('#c-sheet-toggle'); pg.wait_for_timeout(300)
        check(pg.is_visible('#notes'), 'the mock 375 comments sheet does not open')
    pg.context.close()



def regression_checks(browser, kind, uri):
    """QA DK31-01…05: missing counters count hidden components, a removed component is not
    re-attached to a leftover class match, runtime components resolve, Tab/Enter pick works,
    and 375 has no horizontal page scroll."""
    def check(cond, what):
        if not cond:
            fail(f'{kind} regression: {what}')

    if kind == 'wireframe':
        pg = browser.new_page(viewport={'width': 1440, 'height': 900})
        pg.set_default_navigation_timeout(60000)
        pg.route('https://**', block_cdn)
        pg.on('pageerror', lambda e, pg=pg: fail(f'JS error on {pg.url}: {e}'))
        goto_ready(pg, f'{uri}/wireframes.html'); pg.wait_for_timeout(1800)
        sid = pg.evaluate("""(() => {
          const tpls=[...document.querySelectorAll('template[id]')];
          for (const t of tpls) { const h=document.createElement('div'); h.appendChild(t.content.cloneNode(true));
            if (h.querySelector('.frame-desktop .wf-btn')) return t.id; }
          return tpls[0] && tpls[0].id;
        })()""")
        pg.select_option('#screen-select', sid); pg.wait_for_timeout(500)

        # DK31-01: a display:none component is counted, not only marked on its pin
        pg.click('#c-mode')
        pg.locator('#sg-inner .frame-desktop .wf-h1, #sg-inner .frame-desktop .wf-btn').first.click(); pg.wait_for_timeout(300)
        save_draft(pg, 'hidden regression comment')
        pg.evaluate("document.querySelector('#sg-inner .frame-desktop .wf-h1').style.display='none'")
        pg.click('[data-cf=all]'); pg.wait_for_timeout(300)
        check(pg.is_visible('#s-missing') and pg.inner_text('#s-missing').startswith('1 comment'),
              'a hidden component is not counted in the comments panel')
        check(pg.is_visible('#sg-warn'), 'the canvas warning stays hidden while a component is missing')
        pg.evaluate("(() => { const k='wf-feedback:'+location.pathname; localStorage.removeItem(k); })()")

        # DK31-02: a removed component with an id must not re-attach to a leftover element with the same class
        pg.evaluate("""(sid) => {
          const k='wf-feedback:'+location.pathname;
          localStorage.setItem(k, JSON.stringify([{id:'gone-class',key:'screen:'+sid,frame:'desktop',frameIndex:0,x:50,y:50,near:'Approve',
            component:{tag:'button',id:'approve-btn',classes:['wf-btn','primary'],data:{},label:'Approve',selector:'button.wf-btn.primary'},
            type:'Fix',text:'x',done:false,at:new Date().toISOString()}]));
          location.reload();
        }""", sid)
        pg.wait_for_timeout(1800)
        pg.evaluate("""(() => { const frame=document.querySelector('#sg-inner .frame-desktop');
          const btns=[...frame.querySelectorAll('button.wf-btn.primary')]; btns.slice(0,-1).forEach(b=>b.remove()); })()""")
        pg.click('[data-cf=all]'); pg.wait_for_timeout(300)
        check("Can't find this component" in (pg.get_attribute('#sg-inner .pin', 'title') or ''),
              'a removed component is silently pinned to another button with the same class')
        pg.evaluate("localStorage.removeItem('wf-feedback:'+location.pathname)")

        # DK31-04: Tab walks components and Enter attaches the comment
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(1600)
        pg.click('#c-mode'); pg.keyboard.press('Tab'); pg.wait_for_timeout(200)
        check(pg.evaluate("!!document.activeElement.closest('#sg-inner')"),
              'Tab does not move focus to a component inside the screen')
        pg.keyboard.press('Enter'); pg.wait_for_timeout(300)
        save_draft(pg, 'picked comment')
        stored = pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname)||'[]')")
        check(len(stored) == 1 and bool(stored[0].get('component')), 'Enter on a picked component adds no comment')
        comp = stored[0].get('component') or {}
        check('pick' not in comp.get('classes', []) and 'data-wf-tab' not in (comp.get('data') or {}),
              'the pick-time class/data are saved into the comment')
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(1600)
        check(not pg.is_visible('#s-missing'), 'a comment made with Tab/Enter is missing after reload')

        # DK31 export: a mouse comment on an input that repeats in the other device frames must
        # resolve in the same frame context in the export, not in the whole template clone.
        pg.evaluate("localStorage.removeItem('wf-feedback:'+location.pathname)")
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(1500)
        pg.select_option('#screen-select', sid); pg.wait_for_timeout(500)
        pg.click('#c-mode')
        wf_input = pg.locator('#sg-inner .frame-desktop .wf-input').first
        input_text = wf_input.inner_text()
        wf_input.click(); pg.wait_for_timeout(400)
        save_draft(pg, 'input comment')
        check(not pg.is_visible('#s-missing'), 'an input comment is already missing in the UI')
        comp = (pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname)||'[]')")[0] or {}).get('component') or {}
        check(comp.get('label', '') != input_text,
              'the field label is taken from the sample text/value instead of the field')
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(1500)
        pg.evaluate("document.querySelector('#sg-inner .frame-desktop .wf-input').textContent='changed after reload'")
        check(not pg.is_visible('#s-missing'), 'an input comment is missing in the UI after reload')
        pg.click('[data-act=export]'); pg.wait_for_timeout(200)
        md = pg.input_value('#export-text')
        check("(Can't find this component)" not in md, 'export marks a visible input comment as missing')
        check('wf-input · wf-input' not in md and '· —' not in md,
              'a component without a field label repeats its class as the label')
        pg.keyboard.press('Escape')

        # Buttons keep the visible text as their label (Sign in), not the class.
        pg.evaluate("localStorage.removeItem('wf-feedback:'+location.pathname)")
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(1500)
        pg.select_option('#screen-select', 'login'); pg.wait_for_timeout(500)
        pg.click('#c-mode')
        pg.locator('#sg-inner .frame-desktop button.wf-btn').first.click(); pg.wait_for_timeout(400)
        save_draft(pg, 'button comment')
        stored = pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname)||'[]')")
        check(bool(stored) and stored[0].get('component', {}).get('label') == 'Sign in',
              'a button label does not use its visible text')
        pg.click('[data-act=export]'); pg.wait_for_timeout(200)
        md = pg.input_value('#export-text')
        check('Sign in' in md and "(Can't find this component)" not in md, 'the exported button is missing its text')
        pg.keyboard.press('Escape')

        # A draft with text must not silently retarget to the same identity in another frame.
        pg.evaluate("localStorage.removeItem('wf-feedback:'+location.pathname)")
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(1500)
        pg.select_option('#screen-select', 'po-list'); pg.wait_for_timeout(400)
        pg.click('#c-mode')
        pg.locator('#sg-inner .frame-desktop .wf-h1').first.click(); pg.wait_for_timeout(300)
        pg.fill('[data-draft=text]', 'desktop draft')
        pg.locator('#sg-inner .frame-mobile .wf-h1').first.click(); pg.wait_for_timeout(300)
        check(pg.query_selector_all('[data-draft]').count if False else pg.eval_on_selector_all('[data-draft]', 'els => els.length') == 1,
              'a second draft was created across frames')
        check('Add or cancel this comment first.' in pg.inner_text('[data-draft]'), 'the cross-frame retarget guard is missing')
        pg.click('[data-draft=cancel]'); pg.wait_for_timeout(100)

        # A label with an engine annotation badge must read exactly "Username", not "Username 1".
        pg.evaluate("localStorage.removeItem('wf-feedback:'+location.pathname)")
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(1500)
        pg.select_option('#screen-select', 'login'); pg.wait_for_timeout(500)
        pg.click('#c-mode')
        pg.locator('#sg-inner .frame-desktop .wf-input').first.click(); pg.wait_for_timeout(400)
        save_draft(pg, 'username wireframe comment')
        stored = pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname)||'[]')")
        check(bool(stored) and stored[0].get('component', {}).get('label') == 'Username',
              'the wireframe label keeps the engine annotation badge')

        # DK31-05: 375 must not scroll the page sideways
        pg.set_viewport_size({'width': 375, 'height': 812}); pg.wait_for_timeout(400)
        check(pg.evaluate("document.documentElement.scrollWidth") <= 375, 'the single-screen view scrolls sideways at 375')
        pg.goto(f'{uri}/wireframes.html', wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'")
        pg.wait_for_timeout(1600)
        check(pg.evaluate("document.documentElement.scrollWidth") <= 375, 'the overview scrolls sideways at 375')
        pg.context.close()
    else:
        pg = browser.new_page(viewport={'width': 1440, 'height': 900})
        pg.set_default_navigation_timeout(60000)
        pg.route('https://**', block_cdn)
        pg.on('pageerror', lambda e, pg=pg: fail(f'JS error on {pg.url}: {e}'))
        goto_ready(pg, f'{uri}/mock.html'); pg.wait_for_timeout(2200)
        msid = pg.evaluate("""(() => {
          for (const sc of document.querySelectorAll('#screens > .screen')) {
            if (sc.id.endsWith(':mock') && !sc.id.startsWith('design-system') && sc.querySelector('.mk-btn')) return sc.id;
          }
          const o=[...document.querySelectorAll('#screen-select option')].find(o => !o.value.startsWith('design-system'));
          return o && o.value;
        })()""")

        # DK31-03: the gallery is built at runtime — it still resolves, and its card is not lost
        pg.select_option('#screen-select', 'design-system:mock'); pg.wait_for_timeout(700)
        frame = mock_ready(pg)
        frame.wait_for_function("document.querySelector('.screen.active')?.id === 'design-system:mock'", timeout=8000)
        pg.click('#c-mode')
        frame.wait_for_function("document.body.classList.contains('is-commenting')", timeout=8000)
        pg.frame_locator('#frame').locator('#component-gallery #g-nt').click(); pg.wait_for_timeout(700)
        save_draft(pg, 'gallery note')
        stored = pg.evaluate("JSON.parse(localStorage.getItem('mk-feedback:'+location.pathname)||'[]')")
        check(bool(stored and stored[0].get('component', {}).get('id') == 'g-nt'), 'the gallery comment has no component identity')
        check(not pg.is_visible('#c-missing'), 'the runtime gallery component is reported missing')
        check('lost' not in (pg.get_attribute('#c-list .c-card', 'class') or ''), 'the gallery comment card is flagged lost')
        pg.click('#c-export'); pg.wait_for_timeout(200)
        check("(Can't find this component)" not in pg.input_value('#c-export-text'),
              'export flags a runtime gallery component as missing')
        pg.click('#c-close-export')
        # same check after a reload, for a mouse-created comment
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(2200)
        pg.click('#c-export'); pg.wait_for_timeout(200)
        check("(Can't find this component)" not in pg.input_value('#c-export-text'),
              'export marks a mouse-created comment missing after reload')
        pg.click('#c-close-export')

        # A field whose value changes after reload: label must come from the field, not the value.
        pg.evaluate("localStorage.removeItem('mk-feedback:'+location.pathname)")
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(2200)
        pg.select_option('#screen-select', 'design-system:mock'); pg.wait_for_timeout(700)
        frame = [f for f in pg.frames if f != pg.main_frame][0]
        frame.wait_for_selector('#g-sup', timeout=10000)
        frame.locator('#g-sup').fill('Typed supplier value')
        pg.click('#c-mode'); pg.wait_for_timeout(200)
        frame.locator('#g-sup').click(); pg.wait_for_timeout(500)
        save_draft(pg, 'supplier note')
        stored = pg.evaluate("JSON.parse(localStorage.getItem('mk-feedback:'+location.pathname)||'[]')")
        check(bool(stored and stored[0].get('component', {}).get('label') == 'Supplier'),
              'the mock field label is not taken from the field name')
        check('Typed supplier value' not in (stored[0].get('component', {}).get('label') or ''),
              'the mock comment label contains the typed value')
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(2200)
        frame = [f for f in pg.frames if f != pg.main_frame][0]
        frame.wait_for_selector('#g-sup', timeout=10000)
        frame.evaluate("document.getElementById('g-sup').value='Changed after reload'")
        pg.click('#c-export'); pg.wait_for_timeout(200)
        check("(Can't find this component)" not in pg.input_value('#c-export-text'),
              'export marks a changed field comment missing after reload')
        pg.click('#c-close-export')

        # A component with no id/data (gallery switch): unique class identity.
        pg.evaluate("localStorage.removeItem('mk-feedback:'+location.pathname)")
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(2200)
        pg.select_option('#screen-select', 'design-system:mock'); pg.wait_for_timeout(700)
        pg.click('#c-mode'); pg.wait_for_timeout(200)
        frame = [f for f in pg.frames if f != pg.main_frame][0]
        frame.locator('#component-gallery .mk-switch').click(); pg.wait_for_timeout(500)
        save_draft(pg, 'switch note')
        stored = pg.evaluate("JSON.parse(localStorage.getItem('mk-feedback:'+location.pathname)||'[]')")
        c0 = (stored[0].get('component') if stored else {}) or {}
        check(not c0.get('id') and not (c0.get('data') or {}), 'the no-id component unexpectedly has an id/data identity')
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(2200)
        check(not pg.is_visible('#c-missing'), 'a no-id/data mock component is missing after reload')
        check('· —' not in pg.inner_text('#c-list'), 'a mock component without a field label shows an empty label dash')
        pg.click('#c-export'); pg.wait_for_timeout(200)
        md = pg.input_value('#c-export-text')
        check("(Can't find this component)" not in md, 'export marks a no-id/data mock component as missing')
        check('mk-switch · mk-switch' not in md, 'the mock export repeats a class as the label')
        check('Email alerts' in md, 'the mock export lost the button visible text')
        pg.click('#c-close-export')
        # Username only exists in the example mock; the label carries an annotation badge there.
        if pg.evaluate("[...document.querySelectorAll('#screen-select option')].some(o => o.value === 'login:mock')"):
            pg.evaluate("localStorage.removeItem('mk-feedback:'+location.pathname)")
            pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(2200)
            pg.select_option('#screen-select', 'login:mock'); pg.wait_for_timeout(700)
            pg.click('#c-mode'); pg.wait_for_timeout(200)
            frame = [f for f in pg.frames if f != pg.main_frame][0]
            frame.locator('#lg-user').click(); pg.wait_for_timeout(500)
            save_draft(pg, 'username note')
            stored = pg.evaluate("JSON.parse(localStorage.getItem('mk-feedback:'+location.pathname)||'[]')")
            check(bool(stored) and stored[0].get('component', {}).get('label') == 'Username',
                  'the mock label keeps the engine annotation badge')

        # DK31-01 (mock): hiding a commented component updates the panel counter and the warning
        pg.evaluate("localStorage.removeItem('mk-feedback:'+location.pathname)")
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(2200)
        pg.select_option('#screen-select', msid); pg.wait_for_timeout(600)
        pg.click('#c-mode'); pg.wait_for_timeout(200)
        frame = [f for f in pg.frames if f != pg.main_frame][0]
        frame.locator('.screen.active .mk-btn').first.click(); pg.wait_for_timeout(500)
        save_draft(pg, 'hidden mock comment')
        frame.evaluate("document.querySelector('.screen.active .mk-btn').style.display='none'")
        pg.wait_for_timeout(700)
        check(pg.is_visible('#c-missing') and pg.inner_text('#c-missing').startswith('1 comment'),
              'a hidden mock component is not counted in the comments panel')
        check(pg.is_visible('#c-warning'), 'the mock canvas warning stays hidden while a component is missing')

        # DK31-04 (mock): Tab then Enter
        pg.evaluate("localStorage.removeItem('mk-feedback:'+location.pathname)")
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(2200)
        pg.click('#c-mode'); pg.wait_for_timeout(200); pg.keyboard.press('Tab')
        frame = [f for f in pg.frames if f != pg.main_frame][0]
        try:
            frame.wait_for_function("!!document.activeElement.closest('.screen.active') && document.activeElement !== document.body", timeout=3000)
        except Exception:
            pass
        check(frame.evaluate("!!document.activeElement.closest('.screen.active') && document.activeElement !== document.body"),
              'Tab does not move focus to a mock component')
        pg.keyboard.press('Enter'); pg.wait_for_timeout(500)
        save_draft(pg, 'picked mock comment')
        stored = pg.evaluate("JSON.parse(localStorage.getItem('mk-feedback:'+location.pathname)||'[]')")
        check(len(stored) == 1 and bool(stored[0].get('component')), 'Enter on a picked mock component adds no comment')
        comp = stored[0].get('component') or {}
        check('mk-pick' not in comp.get('classes', []) and 'data-mk-tab' not in (comp.get('data') or {}),
              'the mock pick-time class/data are saved into the comment')
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(2200)
        check(not pg.is_visible('#c-missing'), 'a mock comment made with Tab/Enter is missing after reload')
        check('lost' not in (pg.get_attribute('#c-list .c-card', 'class') or ''), 'a mock comment made with Tab/Enter is flagged lost after reload')

        # DK31-05: 375 must not scroll the page sideways
        pg.set_viewport_size({'width': 375, 'height': 812}); pg.wait_for_timeout(500)
        check(pg.evaluate("document.documentElement.scrollWidth") <= 375, 'the mock shell scrolls sideways at 375')
        pg.context.close()



def goto_ready(pg, url):
    """Wait for DOMContentLoaded as part of the navigation itself. On a fast file:// page the
    navigation wait can still time out although the engine rendered, so fall back to the engine's
    own DOM instead of failing (and never continue on a page that did not initialise)."""
    from playwright.sync_api import TimeoutError as PWTimeout
    try:
        pg.goto(url, wait_until='domcontentloaded', timeout=60000)
    except PWTimeout:
        pg.wait_for_selector('#tb, .screen.active', timeout=30000)




def shared_checks(browser, root):
    """F1: shared feedback through _tools/serve.py (its own temp copy, two browser contexts),
    automatic 3.1 migration, the Import button, file:// local mode and 375."""
    serve = root / '_tools' / 'serve.py'
    if not serve.exists():
        print('skip shared feedback test: _tools/serve.py is missing')
        return

    def check(cond, what):
        if not cond:
            fail(f'shared: {what}')

    tmp = Path(tempfile.mkdtemp(prefix='dk32-shared-'))
    project = tmp / 'project'
    shutil.copytree(root, project)
    (project / 'feedback').mkdir(exist_ok=True)
    for f in (project / 'feedback').glob('*.json'):
        f.unlink()
    sock = socket.socket(); sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]; sock.close()
    base = f'http://127.0.0.1:{port}'
    proc = subprocess.Popen([sys.executable, str(project / '_tools' / 'serve.py'), '--port', str(port), '--root', str(project)],
                            cwd=str(project), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    contexts = []

    def get_doc():
        with urllib.request.urlopen(base + '/_feedback/wireframes.json', timeout=3) as r:
            return json.load(r)

    def wait_doc(pred, timeout=10):
        end = time.time() + timeout
        while time.time() < end:
            try:
                d = get_doc()
                if pred(d):
                    return d
            except Exception:
                pass
            time.sleep(0.25)
        return None

    def ctx(reviewer=None, legacy=None, width=1440, height=900):
        c = browser.new_context(viewport={'width': width, 'height': height})
        contexts.append(c)
        if reviewer:
            c.add_init_script("localStorage.setItem('design-kit.reviewer', %s)" % json.dumps(reviewer))
        if legacy:
            c.add_init_script("localStorage.setItem('wf-feedback:'+location.pathname, %s)" % json.dumps(json.dumps(legacy)))
        return c

    def page(c):
        pg = c.new_page(); pg.route('https://**', block_cdn); return pg

    try:
        ready = False
        for _ in range(100):
            try:
                with urllib.request.urlopen(base + '/_feedback/ping', timeout=1) as r:
                    if json.load(r).get('ok'):
                        ready = True; break
            except Exception:
                time.sleep(0.1)
        check(ready, 'serve.py did not answer /_feedback/ping')
        if not ready:
            return

        # Context A creates a comment; context B sees it without a reload (focus sync).
        ca = ctx('Ann'); pa = page(ca)
        pa.goto(base + '/wireframes.html', wait_until='domcontentloaded'); pa.wait_for_timeout(1200)
        check(pa.inner_text('[data-feedback-mode]') == 'Shared · feedback/wireframes.json', 'shared mode badge is wrong')
        pa.select_option('#screen-select', 'po-list'); pa.wait_for_timeout(400)
        pa.click('#c-mode'); pa.locator('#sg-inner .frame-desktop .wf-h1').first.click(); pa.wait_for_timeout(300)
        check(pa.query_selector('[data-draft]') is not None, 'clicking a component did not open a draft')
        check(pa.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname)||'[]').length") == 0,
              'the draft was saved before Add comment')
        save_draft(pa, 'shared comment from Ann'); pa.wait_for_timeout(1200)
        d = wait_doc(lambda d: any('shared comment from Ann' in (c.get('text') or '') for c in d.get('comments', [])))
        check(d is not None, 'context A did not PUT its comment')
        if d:
            c0 = [c for c in d['comments'] if 'shared comment from Ann' in (c.get('text') or '')][0]
            check(c0.get('author') == 'Ann', 'the shared comment lost its author')
            check(c0.get('status') == 'open', 'a new comment is not open')
            check(pa.get_attribute('[data-cid] time', 'datetime') == c0.get('createdAt'), 'the card time is not createdAt')
            check('Ann' in pa.inner_text('#s-comments') and pa.input_value('[data-cid] [data-c=text]') == 'shared comment from Ann',
                  'the author card is missing')

        cb = ctx('Ben'); pb = page(cb)
        pb.goto(base + '/wireframes.html', wait_until='domcontentloaded'); pb.wait_for_timeout(1200)
        pb.select_option('#screen-select', 'po-list'); pb.wait_for_timeout(300)
        pb.bring_to_front(); pb.evaluate("window.dispatchEvent(new Event('focus'))"); pb.wait_for_timeout(1200)
        check(pb.query_selector('[data-cid]') is not None and pb.input_value('[data-cid] [data-c=text]') == 'shared comment from Ann',
              'context B did not see A without a reload')

        # Replies are hidden until Reply; deleting asks inline; merge is by reply id.
        check(pa.query_selector('[data-c=reply-post]') is None, 'the reply composer is open before Reply')
        pa.click('[data-cid] [data-c=del]'); pa.wait_for_timeout(150)
        check(pa.query_selector('[data-c=del-yes]') is not None and 'Delete this comment?' in pa.inner_text('[data-cid]'), 'delete has no inline confirm')
        pa.click('[data-cid] [data-c=del-no]'); pa.wait_for_timeout(100)
        pa.click('[data-cid] [data-c=reply]'); pa.wait_for_timeout(150)
        pa.fill('[data-cid] [data-c=reply]', 'reply from Ann'); pa.click('[data-cid] [data-c=reply-post]'); pa.wait_for_timeout(1200)
        d = wait_doc(lambda d: any(any(r.get('text') == 'reply from Ann' for r in c.get('replies', [])) for c in d.get('comments', [])))
        check(d is not None, 'the reply was not saved')
        check(any(c.get('status') == 'answered' for c in d.get('comments', [])), 'a reply did not move the comment to answered')
        pb.bring_to_front(); pb.evaluate("window.dispatchEvent(new Event('focus'))")
        try: pb.wait_for_function("document.querySelector('#s-comments').innerText.includes('reply from Ann')", timeout=8000)
        except Exception: pass
        check('reply from Ann' in pb.inner_text('#s-comments'), 'context B did not receive the reply')
        pb.click('[data-cid] [data-c=reply]'); pb.wait_for_timeout(150)
        pb.fill('[data-cid] [data-c=reply]', 'reply from Ben'); pb.click('[data-cid] [data-c=reply-post]'); pb.wait_for_timeout(1200)
        d = wait_doc(lambda d: any(len([r for r in c.get('replies', []) if r.get('text') in ('reply from Ann', 'reply from Ben')]) == 2 for c in d.get('comments', [])))
        check(d is not None, 'the two replies did not merge')
        pa.bring_to_front(); pa.evaluate("window.dispatchEvent(new Event('focus'))")
        try: pa.wait_for_function("document.querySelector('#s-comments').innerText.includes('reply from Ben')", timeout=8000)
        except Exception: pass
        check('reply from Ben' in pa.inner_text('#s-comments'), 'context A did not receive B\'s reply')

        # A reply draft must survive a poll re-render; Post clears it.
        pa.bring_to_front()
        pa.click('[data-cid] [data-c=reply]'); pa.wait_for_timeout(150)
        pa.fill('[data-cid] [data-c=reply]', 'draft reply survives')
        pa.evaluate("""(() => { const t=document.querySelector('[data-cid] textarea[data-c=reply]'); t.focus(); t.setSelectionRange(2, 5); })()""")
        pa.evaluate("window.dispatchEvent(new Event('focus'))"); pa.wait_for_timeout(1200)
        check(pa.input_value('[data-cid] textarea[data-c=reply]') == 'draft reply survives', 'a poll wiped the reply draft')
        focus = pa.evaluate("""(() => { const t=document.activeElement; return t && t.matches && t.matches('textarea[data-c=reply]')
          ? { s: t.selectionStart, e: t.selectionEnd } : null; })()""")
        check(bool(focus) and focus.get('s') == 2 and focus.get('e') == 5, f'a poll moved focus/caret: {focus}')
        pa.click('[data-cid] [data-c=reply-post]'); pa.wait_for_timeout(1200)
        check(pa.query_selector('[data-cid] [data-c=reply-post]') is None, 'the reply composer stayed open after Post')
        check(wait_doc(lambda d: any(any(r.get('text') == 'draft reply survives' for r in c.get('replies', [])) for c in d.get('comments', []))) is not None,
              'the reply draft was not posted')

        # 3.1 localStorage is migrated into the shared file (done stays done, coordinates become anchor).
        legacy = [{'id': 'legacy32', 'key': 'screen:po-list', 'at': '2026-12-01T10:00:00.000Z', 'done': True,
                   'type': 'Fix', 'text': 'legacy comment', 'frame': 'desktop', 'frameIndex': 0, 'x': 40, 'y': 30, 'near': 'Legacy'}]
        cc = ctx(None, legacy); pc = page(cc)
        pc.goto(base + '/wireframes.html', wait_until='domcontentloaded'); pc.wait_for_timeout(1600)
        d = wait_doc(lambda d: any(c.get('id') == 'legacy32' for c in d.get('comments', [])))
        check(d is not None, 'the 3.1 browser comment was not imported')
        if d:
            c0 = [c for c in d['comments'] if c.get('id') == 'legacy32'][0]
            check(c0.get('status') == 'done' and c0.get('author') == 'Reviewer', 'the migrated comment lost status/author')
            check((c0.get('anchor') or {}).get('frame') == 'desktop' and (c0.get('anchor') or {}).get('x') == 40,
                  'the migrated comment lost its anchor')
        pc.select_option('#screen-select', 'po-list'); pc.wait_for_timeout(300)
        pc.click('[data-cf=done]'); pc.wait_for_timeout(200)
        check('legacy comment' in pc.input_value('[data-cid] [data-c=text]'), 'the migrated comment is not visible under Done')

        # Import browser comments: a local comment added after load moves into the shared file.
        pa.evaluate("""(() => { const k='wf-feedback:'+location.pathname; const a=JSON.parse(localStorage.getItem(k)||'[]');
          a.push({id:'legacy-import-1',key:'screen:po-list',at:'2026-12-01T10:00:00.000Z',done:false,type:'Fix',text:'imported comment',
            frame:'desktop',frameIndex:0,x:40,y:30,near:'Legacy'});
          localStorage.setItem(k, JSON.stringify(a)); })()""")
        pa.bring_to_front()
        pa.evaluate("DesignKitFeedback.refreshImport()")
        pa.wait_for_selector('#s-import:not(.hidden)', timeout=5000)
        check('(1)' in pa.inner_text('#s-import'), 'the import count is not local-only')
        pa.click('#s-import')
        pa.wait_for_selector('#s-import-confirm:not(.hidden)', timeout=5000)
        check('Import' in pa.inner_text('#s-import-confirm'), 'Import has no inline confirm')
        pa.click('[data-import-go]'); pa.wait_for_timeout(1200)
        d = wait_doc(lambda d: any(c.get('id') == 'legacy-import-1' for c in d.get('comments', [])))
        check(d is not None, 'Import browser comments did not write the comment')
        check('1 comment imported.' in pa.inner_text('#s-foot-status'), 'the import success message is missing after the PUT')

        # 375 in shared mode: one Comments button, the sheet opens, no page overflow.
        pa.set_viewport_size({'width': 375, 'height': 812}); pa.wait_for_timeout(500)
        check(pa.evaluate('document.documentElement.scrollWidth') <= 375, 'the shared page scrolls sideways at 375')
        check(pa.is_visible('#s-sheet-toggle') and not pa.is_visible('#c-mode'), 'the mobile Comments button is not single')
        pa.click('#s-sheet-toggle'); pa.wait_for_timeout(300)
        check(pa.is_visible('#s-comments-panel'), 'the shared comments sheet does not open at 375')

        # A 3.1 mock comment has frame 'screen' and no frameIndex: it must still migrate into a valid
        # schema-2 anchor (the server rejects a missing frameIndex, which left the page on Save failed).
        cm = browser.new_context(viewport={'width': 1440, 'height': 900}); contexts.append(cm)
        cm.add_init_script("localStorage.setItem('mk-feedback:'+location.pathname, %s)" % json.dumps(json.dumps([{
            'id': 'legacymock1', 'key': 'screen:po-list:mock', 'at': '2026-12-01T10:00:00.000Z', 'done': False,
            'type': 'Fix', 'text': 'legacy mock comment', 'frame': 'screen', 'x': 50, 'y': 68.8}])))
        pm = page(cm)
        pm.goto(base + '/mock.html', wait_until='domcontentloaded'); pm.wait_for_timeout(2000)
        mock_doc = None
        for _ in range(40):
            with urllib.request.urlopen(base + '/_feedback/mock.json', timeout=3) as r:
                mock_doc = json.load(r)
            if any(c.get('id') == 'legacymock1' for c in mock_doc.get('comments', [])):
                break
            time.sleep(0.25)
        mc = [c for c in (mock_doc or {}).get('comments', []) if c.get('id') == 'legacymock1']
        check(bool(mc) and (mc[0].get('anchor') or {}).get('frameIndex') == 0,
              'a 3.1 mock comment without frameIndex did not migrate into the shared file')
        check('Save failed' not in pm.inner_text('[data-feedback-mode]'), 'migrating a 3.1 mock comment left Save failed')

        # XSS: a v1 comment id must not inject markup through data-mcid.
        bad_id = '\"><img src=x onerror=alert(1)>'
        (project / 'feedback' / 'mock.json').write_text(json.dumps([{
            'id': bad_id, 'key': 'screen:po-list:mock', 'at': '2026-12-01T10:00:00.000Z', 'done': False,
            'type': 'Fix', 'text': 'xss comment', 'frame': 'screen', 'x': 40, 'y': 30,
        }]), encoding='utf-8')
        cx = ctx(None); px = page(cx); alerts = []
        px.on('dialog', lambda dlg: (alerts.append(dlg.message), dlg.dismiss()))
        px.goto(base + '/mock.html', wait_until='domcontentloaded'); px.wait_for_timeout(1600)
        # The mock hides every [data-state] that is not the chosen state variant; the badge must not use it.
        check(px.is_visible('[data-feedback-mode]') and px.inner_text('[data-feedback-mode]') == 'Shared · feedback/mock.json',
              'the mock shared mode badge is hidden or wrong')
        px.select_option('#screen-select', 'po-list:mock'); px.wait_for_timeout(500)
        check(not alerts, f'a v1 comment id executed script: {alerts}')
        check(px.eval_on_selector_all('#c-list img', 'els => els.length') == 0, 'a v1 comment id injected an element')
        check('xss comment' in px.evaluate("document.querySelector('#c-list [data-mcid] textarea')?.value || ''"), 'the XSS comment card is missing')

        # PUT failure: the badge turns red, keeps the browser copy and offers Retry.
        proc.terminate()
        try: proc.wait(timeout=5)
        except Exception: proc.kill()
        pa.evaluate("DesignKitFeedback.save()"); pa.wait_for_timeout(1500)
        check('Save failed' in pa.inner_text('[data-feedback-mode]'), 'a failed PUT does not show the Save failed badge')
        check(pa.is_visible('[data-feedback-retry]'), 'a failed PUT does not offer Retry')

        # file:// stays local: no server, no error, the 3.1 comment migrates in the browser.
        local = [{'id': 'legacy-local1', 'key': 'screen:po-list', 'at': '2026-12-01T10:00:00.000Z', 'done': False,
                  'type': 'Fix', 'text': 'legacy local comment', 'frame': 'desktop', 'frameIndex': 0, 'x': 40, 'y': 30, 'near': 'Legacy'}]
        cf = ctx(None, local); pf = page(cf)
        pf.goto(root.resolve().as_uri() + '/wireframes.html', wait_until='domcontentloaded'); pf.wait_for_timeout(1200)
        check(pf.inner_text('[data-feedback-mode]') == 'This browser only', 'file:// did not fall back to local mode')
        pf.select_option('#screen-select', 'po-list'); pf.wait_for_timeout(300)
        check('legacy local comment' in pf.input_value('[data-cid] [data-c=text]'), 'the local 3.1 comment disappeared on file://')
        # No reviewer yet: the draft asks inline (no prompt) and Add stores Reviewer when empty.
        pf.click('[data-cf=open]'); pf.wait_for_timeout(100)
        pf.click('#c-mode'); pf.locator('#sg-inner .frame-desktop .wf-h1').first.click(); pf.wait_for_timeout(300)
        check(pf.is_visible('[data-draft=name]'), 'the first draft does not ask for a reviewer name inline')
        pf.fill('[data-draft=text]', 'local draft comment'); pf.click('[data-draft=add]'); pf.wait_for_timeout(300)
        stored_local = pf.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname)||'[]')")
        new_local = [c for c in stored_local if c.get('text') == 'local draft comment']
        check(bool(new_local) and new_local[0].get('author') == 'Reviewer', 'an unnamed reviewer did not fall back to Reviewer')
        # The same payload in a local 3.1 comment must not run through the wireframe data-cid.
        bad = {'id': '\"><img src=x onerror=alert(1)>', 'key': 'screen:po-list', 'at': '2026-12-01T10:00:00.000Z',
               'done': False, 'type': 'Fix', 'text': 'xss wf', 'frame': 'desktop', 'frameIndex': 0, 'x': 40, 'y': 30}
        cxx = ctx(None, [bad]); pxx = page(cxx); alerts2 = []
        pxx.on('dialog', lambda dlg: (alerts2.append(dlg.message), dlg.dismiss()))
        pxx.goto(root.resolve().as_uri() + '/wireframes.html', wait_until='domcontentloaded'); pxx.wait_for_timeout(1200)
        pxx.select_option('#screen-select', 'po-list'); pxx.wait_for_timeout(300)
        check(not alerts2, f'a local 3.1 comment id executed script: {alerts2}')
        check(pxx.eval_on_selector_all('#s-comments img', 'els => els.length') == 0, 'a local 3.1 comment id injected an element')
        check('xss wf' in pxx.evaluate("document.querySelector('#s-comments [data-cid] textarea')?.value || ''"), 'the local XSS comment card is missing')
    finally:
        for c in contexts:
            try: c.close()
            except Exception: pass
        proc.terminate()
        try: proc.wait(timeout=5)
        except Exception: proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)




def prototype_checks(browser, root):
    """3.3 T3: data-goto (click/Enter, state/none/missing), focus/role, history, prototype
    chrome/device frame, Exit, 375."""
    def check(cond, what):
        if not cond:
            fail(f'prototype: {what}')
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
    pg = ctx.new_page(); pg.route('https://**', block_cdn); pg.on('pageerror', lambda e: fail(f'prototype JS: {e}'))
    pg.goto(root.resolve().as_uri() + '/mock.html?prototype=1&device=desktop', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(2000)
    check(pg.evaluate("document.body.classList.contains('proto')"), 'prototype mode did not open')
    check(not pg.is_visible('#tb'), 'the engine toolbar is visible in prototype mode')
    check(pg.is_visible('#proto-bar'), 'the prototype bar is missing')
    frame = [f for f in pg.frames if f != pg.main_frame][0]
    frame.evaluate("""(() => { const d=document.createElement('div'); d.id='dk-goto'; d.textContent='Go detail';
      d.setAttribute('data-goto','po-detail'); d.style.cssText='position:fixed;left:8px;top:8px;z-index:99999;background:#fff;padding:8px';
      document.body.appendChild(d); })()""")
    pg.wait_for_timeout(300)
    check(frame.get_attribute('#dk-goto', 'tabindex') == '0' and frame.get_attribute('#dk-goto', 'role') == 'link',
          'a non-focusable data-goto did not get tabindex=0 and role=link')
    frame.focus('#dk-goto'); pg.keyboard.press('Enter'); pg.wait_for_timeout(500)
    check(pg.evaluate("document.getElementById('screen-select').value") == 'po-detail:mock', 'Enter on data-goto did not navigate')
    check(pg.evaluate('location.hash') == '#po-detail:mock', 'data-goto did not push the screen hash')
    pg.go_back(); pg.wait_for_timeout(400)
    check(pg.evaluate("document.getElementById('screen-select').value") != 'po-detail:mock', 'back did not restore the screen')
    # Enter on a control inside a data-goto container must not navigate the container.
    frame.evaluate("""(() => { const c=document.createElement('div'); c.id='dk-nest'; c.setAttribute('data-goto','po-form');
      c.style.cssText='position:fixed;left:8px;top:130px;width:220px;height:80px;z-index:99999;background:#fff';
      const b=document.createElement('button'); b.id='dk-nest-btn'; b.textContent='Inner action';
      b.style.cssText='position:absolute;right:8px;top:8px'; c.appendChild(b); document.body.appendChild(c); })()""")
    pg.wait_for_timeout(200)
    before = pg.evaluate("document.getElementById('screen-select').value")
    frame.focus('#dk-nest-btn'); pg.keyboard.press('Enter'); pg.wait_for_timeout(400)
    check(pg.evaluate("document.getElementById('screen-select').value") == before,
          'Enter on a nested button navigated its data-goto container')
    frame.locator('#dk-nest').click(position={'x': 8, 'y': 8}); pg.wait_for_timeout(400)
    check(pg.evaluate("document.getElementById('screen-select').value") == 'po-form:mock',
          'clicking the container outside its nested button did not navigate')
    frame.evaluate("""(() => { const a=document.createElement('a'); a.id='dk-none'; a.href='#'; a.textContent='Dead'; a.setAttribute('data-goto','none');
      a.style.cssText='position:fixed;left:8px;top:50px;z-index:99999;background:#fff;padding:8px'; document.body.appendChild(a); })()""")
    pg.wait_for_timeout(200); frame.click('#dk-none'); pg.wait_for_timeout(250)
    check(pg.is_visible('#proto-toast') and 'Not part of this prototype' in pg.inner_text('#proto-toast'), 'none did not toast')
    frame.evaluate("""(() => { const b=document.createElement('button'); b.id='dk-missing'; b.textContent='Missing'; b.setAttribute('data-goto','nope');
      b.style.cssText='position:fixed;left:8px;top:90px;z-index:99999'; document.body.appendChild(b); })()""")
    pg.wait_for_timeout(200); frame.click('#dk-missing'); pg.wait_for_timeout(250)
    check('This screen is not part of the prototype' in pg.inner_text('#proto-toast'), 'a missing target did not toast')
    pg.set_viewport_size({'width': 375, 'height': 812}); pg.wait_for_timeout(400)
    check(pg.evaluate('document.documentElement.scrollWidth') <= 375, 'prototype scrolls sideways at 375')
    frame.evaluate("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))")
    pg.wait_for_timeout(1500)
    check(not pg.evaluate("document.body.classList.contains('proto')") and pg.is_visible('#tb'), 'Escape from the frame did not return to the engine shell')
    # Schema 1.5: a first load with a screen hash uses it (base id or full :mock id) with state=default.
    pg.goto(root.resolve().as_uri() + '/mock.html?prototype=1#po-detail', wait_until='domcontentloaded', timeout=60000)
    pg.wait_for_timeout(1600)
    check(pg.evaluate("document.getElementById('screen-select').value") == 'po-detail:mock',
          'the initial location.hash (base id) did not open that screen')
    check(pg.evaluate("history.state && history.state.screen") == 'po-detail:mock',
          'the initial hash was not stored with replaceState')
    # A7: review annotations stay out of accessible names; .mk-req labels make the control aria-required.
    frame = [f for f in pg.frames if f != pg.main_frame][0]
    a11y = frame.evaluate("""(() => ({
      anno: [...document.querySelectorAll('.anno')].every(a => a.getAttribute('aria-hidden') === 'true'),
      req: [...document.querySelectorAll('label.mk-req[for]')].every(l => { const c = document.getElementById(l.htmlFor);
        return !c || c.required || c.getAttribute('aria-required') === 'true'; }) }))()""")
    check(a11y['anno'], 'a .anno badge is not aria-hidden (it leaks into the label name)')
    check(a11y['req'], 'a control with a .mk-req label is not aria-required')
    # The device frame keeps its device width on a wide screen (the desktop min-width must not leak in).
    pg.set_viewport_size({'width': 1440, 'height': 900})
    for device, width in (('mobile', 375), ('tablet', 768)):
        pg.goto(root.resolve().as_uri() + f'/mock.html?prototype=1&device={device}', wait_until='domcontentloaded', timeout=60000)
        pg.wait_for_timeout(1200)
        box = pg.evaluate("""(() => { const f = document.getElementById('frame').getBoundingClientRect();
          const b = document.getElementById('proto-bar').getBoundingClientRect();
          return { w: f.width, mid: f.x + f.width / 2, barTop: b.top, vw: document.documentElement.clientWidth }; })()""")
        check(abs(box['w'] - width) <= 1, f"the {device} prototype frame is {box['w']}px wide, not {width}px")
        check(abs(box['mid'] - box['vw'] / 2) <= 2, f'the {device} prototype frame is not centred')
        check(box['barTop'] >= 0, f'the prototype bar is scrolled out of view ({device})')
    ctx.close()


def runner_checks(browser, root):
    """3.3 T4 (local): Run session -> moderator -> participant task strip -> success ->
    outcome/SEQ -> save; Esc never exits during a task."""
    def check(cond, what):
        if not cond:
            fail(f'runner: {what}')
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
    ctx.add_init_script("window.DESIGN_KIT_TASKS = {tasks:[{id:'T1',title:'Find the pending order',scenario:'Check what is waiting.',start:'login',success:{screen:'po-list'}},{id:'T2',title:'Find it again',scenario:'Do it again.',start:'login',success:{screen:'po-list'}}]}")
    pg = ctx.new_page(); pg.route('https://**', block_cdn); pg.on('pageerror', lambda e: fail(f'runner JS: {e}'))
    pg.goto(root.resolve().as_uri() + '/mock.html', wait_until='domcontentloaded', timeout=60000); pg.wait_for_timeout(2000)
    with pg.expect_popup() as pop:
        pg.click('#run-session')
    mod = pop.value; mod.route('https://**', block_cdn); mod.on('pageerror', lambda e: fail(f'runner moderator JS: {e}'))
    mod.wait_for_timeout(1500)
    check(mod.is_visible('#moderator'), 'the moderator panel did not open')
    check(mod.eval_on_selector_all('#mod-task option', 'els => els.length') == 2, 'the moderator did not load the tasks')
    mod.click('#mod-start'); mod.wait_for_timeout(200)
    check('Open the participant window first' in mod.inner_text('#mod-status'),
          'Start task ran before the participant window was open')
    with mod.expect_popup() as pop2:
        mod.click('#mod-open')
    part = pop2.value; part.route('https://**', block_cdn); part.on('pageerror', lambda e: fail(f'runner participant JS: {e}'))
    part.wait_for_selector('body', timeout=15000); part.wait_for_timeout(1800)
    check(part.evaluate("document.body.classList.contains('proto')"), 'the participant is not in prototype mode')
    check('Waiting for the moderator' in part.inner_text('#proto-task'), 'the waiting task strip is missing')
    mod.click('#mod-start'); part.wait_for_timeout(800)
    check('Task 1 of 2' in part.inner_text('#proto-task'), 'the participant task strip did not start')
    part.click('#proto-exit'); part.wait_for_timeout(200)
    check(part.is_visible('#proto-exit-dialog'), 'Exit did not open the confirm dialog during a task')
    part.click('#proto-keep'); part.wait_for_timeout(150)
    frame = [f for f in part.frames if f != part.main_frame][0]
    frame.evaluate("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))")
    part.wait_for_timeout(300)
    check(part.evaluate("document.body.classList.contains('proto')"), 'Esc in the frame exited the prototype during a task')
    check(part.is_visible('#proto-exit-dialog'), 'Esc in the frame did not open the Keep testing / End session dialog during a task')
    part.click('#proto-keep'); part.wait_for_timeout(200)
    frame.locator('.screen.active button', has_text='Sign in').first.click(); part.wait_for_timeout(800)
    check('Task complete' in part.inner_text('#proto-task'), 'the participant did not complete the task')
    check('Task complete' in mod.inner_text('#mod-status'), 'the moderator did not detect success')
    mod.click('[data-outcome=pass]'); mod.click('[data-seq="6"]')
    check(mod.get_attribute('[data-outcome=pass]', 'aria-pressed') == 'true'
          and mod.get_attribute('[data-outcome=fail]', 'aria-pressed') == 'false'
          and mod.get_attribute('[data-seq="6"]', 'aria-pressed') == 'true', 'the chosen outcome/SEQ is not shown as pressed')
    with mod.expect_download() as dl:
        mod.click('#mod-save')
    check(dl.value.suggested_filename.startswith('results-'), 'Save did not download the aggregate JSON')
    saved = mod.evaluate("JSON.parse(localStorage.getItem('design-kit.session.last'))")
    check(saved.get('state') == 'incomplete' and saved.get('sessionId', '').startswith('s_') and len(saved['tasks']) == 1,
          'Save did not store the first task as incomplete')
    # A second task in the same participant session appends, it does not replace or create P2.
    mod.select_option('#mod-task', '1'); mod.click('#mod-start'); part.wait_for_timeout(700)
    check('Task 2 of 2' in part.inner_text('#proto-task'), 'the second task did not start')
    frame.locator('.screen.active button', has_text='Sign in').first.click(); part.wait_for_timeout(700)
    mod.click('[data-outcome=help]'); mod.click('[data-seq="4"]')
    mod.click('#mod-save'); mod.wait_for_timeout(1200)
    mod.click('#mod-end'); mod.wait_for_timeout(1200)
    saved = mod.evaluate("JSON.parse(localStorage.getItem('design-kit.session.last'))")
    check(saved.get('state') == 'complete' and len(saved['tasks']) == 2 and saved['tasks'][0]['id'] == 'T1' and saved['tasks'][1]['id'] == 'T2',
          'the session did not keep both tasks or did not complete at End')
    check(saved.get('participant') == 'P1', 'the participant id changed between tasks')
    check(mod.evaluate("sessionStorage.getItem('design-kit.moderator.active')") is None,
          'End did not clear the active session marker')
    check('New participant' in mod.inner_text('#mod-status'), 'End did not prompt for a new participant')
    with mod.expect_popup() as pop3:
        mod.click('#mod-new')
    part2 = pop3.value; part2.route('https://**', block_cdn); part2.on('pageerror', lambda e: fail(f'runner participant 2 JS: {e}'))
    part2.wait_for_selector('body', timeout=15000); part2.wait_for_timeout(1500)
    mod.select_option('#mod-task', '0'); mod.click('#mod-start'); part2.wait_for_timeout(700)
    frame2 = [f for f in part2.frames if f != part2.main_frame][0]
    frame2.locator('.screen.active button', has_text='Sign in').first.click(); part2.wait_for_timeout(700)
    check('Task complete' in mod.inner_text('#mod-status'), 'the new participant task did not complete')
    mod.click('[data-outcome=pass]'); mod.click('[data-seq="5"]')
    mod.click('#mod-save'); mod.wait_for_timeout(1200)
    mod.click('#mod-end'); mod.wait_for_timeout(1200)
    saved2 = mod.evaluate("JSON.parse(localStorage.getItem('design-kit.session.last'))")
    check(saved2.get('participant') == 'P2' and len(saved2['tasks']) == 1 and saved2.get('state') == 'complete',
          'the next participant appended to the previous complete session or did not start P2')
    if not part.is_closed():
        mod.close(); part.wait_for_timeout(1600)
        check('Waiting for moderator' in part.inner_text('#proto-task'), 'closing the moderator did not show Waiting for moderator')
    ctx.close()


def unsaved_task_end_check(browser, root):
    """3.3: End with a started-but-unsaved task keeps it in an incomplete session."""
    def check(cond, what):
        if not cond:
            fail(f'runner unsaved end: {what}')
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
    ctx.add_init_script("window.DESIGN_KIT_TASKS = {tasks:[{id:'T1',title:'First',scenario:'One.',start:'login',success:{screen:'po-list'}},{id:'T2',title:'Second',scenario:'Two.',start:'login',success:{screen:'po-list'}}]}")
    pg = ctx.new_page(); pg.route('https://**', block_cdn); pg.on('pageerror', lambda e: fail(f'runner unsaved JS: {e}'))
    pg.goto(root.resolve().as_uri() + '/mock.html', wait_until='domcontentloaded', timeout=60000); pg.wait_for_timeout(1800)
    with pg.expect_popup() as pop:
        pg.click('#run-session')
    mod = pop.value; mod.route('https://**', block_cdn); mod.on('pageerror', lambda e: fail(f'runner unsaved moderator JS: {e}'))
    mod.wait_for_timeout(1400)
    with mod.expect_popup() as pop2:
        mod.click('#mod-open')
    part = pop2.value; part.route('https://**', block_cdn); part.on('pageerror', lambda e: fail(f'runner unsaved participant JS: {e}'))
    part.wait_for_selector('body', timeout=15000); part.wait_for_timeout(1400)
    mod.click('#mod-start'); part.wait_for_timeout(700)
    frame = [f for f in part.frames if f != part.main_frame][0]
    frame.locator('.screen.active button', has_text='Sign in').first.click(); part.wait_for_timeout(700)
    mod.click('[data-outcome=pass]'); mod.click('[data-seq="6"]')
    mod.click('#mod-save'); mod.wait_for_timeout(1200)
    saved = mod.evaluate("JSON.parse(localStorage.getItem('design-kit.session.last'))")
    check(saved.get('state') == 'incomplete' and len(saved.get('tasks', [])) == 1, 'the first task was not saved')
    # Start the second task and end without Save: it must stay, and the session must not complete.
    mod.select_option('#mod-task', '1'); mod.click('#mod-start'); part.wait_for_timeout(700)
    check('Task 2 of 2' in part.inner_text('#proto-task'), 'the second task did not start')
    with mod.expect_download():
        mod.click('#mod-end')
    mod.wait_for_timeout(600)
    saved = mod.evaluate("JSON.parse(localStorage.getItem('design-kit.session.last'))")
    check(saved.get('state') == 'incomplete', 'End marked the session complete although the current task was never saved')
    check(len(saved.get('tasks', [])) == 2 and saved['tasks'][1].get('id') == 'T2',
          'End dropped the started-but-unsaved task')
    check(not saved['tasks'][1].get('outcome'), 'the unsaved task was saved with an outcome')
    check('not saved' in mod.inner_text('#mod-status'), 'the moderator did not say the current task was not saved')
    ctx.close()


def embedded_tasks_check(browser, root):
    """3.3: mock.html carries usability tasks inline so file:// can run a session."""
    def check(cond, what):
        if not cond:
            fail(f'embedded tasks: {what}')
    ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
    pg = ctx.new_page(); pg.route('https://**', block_cdn); pg.on('pageerror', lambda e: fail(f'embedded tasks JS: {e}'))
    pg.goto(root.resolve().as_uri() + '/mock.html', wait_until='domcontentloaded', timeout=60000); pg.wait_for_timeout(2000)
    count = pg.evaluate("""(() => {
      const el = document.getElementById('dk-usability-tasks');
      if (!el) return -1;
      try { const d = JSON.parse(el.textContent); return (d.tasks || d || []).length; } catch { return -2; }
    })()""")
    check(count >= 5, 'mock.html has no embedded #dk-usability-tasks block with the 5 tasks')
    with pg.expect_popup() as pop:
        pg.click('#run-session')
    mod = pop.value; mod.route('https://**', block_cdn); mod.on('pageerror', lambda e: fail(f'embedded tasks moderator JS: {e}'))
    try:
        mod.wait_for_function("document.querySelectorAll('#mod-task option').length >= 5", timeout=10000)
    except Exception:
        pass
    n = mod.eval_on_selector_all('#mod-task option', 'els => els.length')
    check(n >= 5, 'the moderator did not read the embedded tasks on file://')
    ctx.close()


def usability_server_checks(browser, root):
    """3.3 T4 server mode: Start -> Save (incomplete) -> pagehide alias -> resume GET -> End.
    The final PUT must use the latest revision so the server record becomes complete."""
    serve = root / '_tools' / 'serve.py'
    if not serve.exists():
        print('skip usability server test: _tools/serve.py is missing')
        return

    def check(cond, what):
        if not cond:
            fail(f'usability server: {what}')

    tmp = Path(tempfile.mkdtemp(prefix='dk33-usability-'))
    project = tmp / 'project'
    shutil.copytree(root, project)
    sock = socket.socket(); sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]; sock.close()
    base = f'http://127.0.0.1:{port}'
    proc = subprocess.Popen([sys.executable, str(project / '_tools' / 'serve.py'), '--port', str(port), '--root', str(project)],
                            cwd=str(project), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ctx = None
    try:
        ready = False
        for _ in range(100):
            try:
                with urllib.request.urlopen(base + '/_feedback/ping', timeout=1) as r:
                    if json.load(r).get('ok'):
                        ready = True; break
            except Exception:
                time.sleep(0.1)
        check(ready, 'serve.py did not answer /_feedback/ping')
        if not ready:
            return

        def read_sessions():
            folder = project / 'usability'
            if not folder.exists():
                return None
            files = sorted(folder.glob('*.json'))
            if not files:
                return None
            try:
                return json.loads(files[-1].read_text())
            except Exception:
                return None

        def wait_sessions(pred, timeout=12):
            end = time.time() + timeout
            while time.time() < end:
                doc = read_sessions()
                if doc and doc.get('sessions') and pred(doc):
                    return doc
                time.sleep(0.2)
            return None

        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        ctx.add_init_script("window.DESIGN_KIT_TASKS = {tasks:[{id:'T1',title:'Find the pending order',scenario:'Check what is waiting.',start:'login',success:{screen:'po-list'}}]}")
        pg = ctx.new_page(); pg.route('https://**', block_cdn); pg.on('pageerror', lambda e: fail(f'usability server JS: {e}'))
        pg.goto(base + '/mock.html', wait_until='domcontentloaded', timeout=60000); pg.wait_for_timeout(2000)
        with pg.expect_popup() as pop:
            pg.click('#run-session')
        mod = pop.value; mod.route('https://**', block_cdn); mod.on('pageerror', lambda e: fail(f'usability moderator JS: {e}'))
        mod.wait_for_timeout(1500)
        with mod.expect_popup() as pop2:
            mod.click('#mod-open')
        part = pop2.value; part.route('https://**', block_cdn); part.on('pageerror', lambda e: fail(f'usability participant JS: {e}'))
        part.wait_for_selector('body', timeout=15000); part.wait_for_timeout(1500)
        mod.click('#mod-start'); part.wait_for_timeout(800)

        frame = [f for f in part.frames if f != part.main_frame][0]
        frame.locator('.screen.active button', has_text='Sign in').first.click()
        try:
            mod.wait_for_function("document.querySelector('#mod-status').textContent.includes('Task complete')", timeout=8000)
        except Exception:
            pass
        check('Task complete' in mod.inner_text('#mod-status'), 'the moderator did not see the task succeed over http')

        mod.click('[data-outcome=pass]'); mod.click('[data-seq="6"]')
        downloads = []
        mod.on('download', lambda d: downloads.append(d))
        mod.click('#mod-save')
        doc = wait_sessions(lambda d: len(d['sessions'][0].get('tasks', [])) == 1)
        check(doc is not None, 'Save did not write the task to the server')
        if doc is None:
            return
        # The file is written before the page parses the PUT response; wait for the page to adopt
        # the new revision so the pagehide beacon below carries it (the real race the app must survive).
        try:
            mod.wait_for_function("document.querySelector('#mod-status').textContent.includes('Task saved')", timeout=8000)
        except Exception:
            pass
        check('Task saved' in mod.inner_text('#mod-status'), 'the moderator did not report a successful server save')
        saved = doc['sessions'][0]
        check(saved.get('state') == 'incomplete', 'Save did not leave the server record incomplete')
        check(saved.get('sessionId', '').startswith('s_'), 'the server record has no session id')
        rev_saved = saved.get('revision', 0)

        # pagehide uses the POST alias (sendBeacon); the record keeps the latest revision.
        mod.evaluate("window.dispatchEvent(new Event('pagehide'))")
        doc = wait_sessions(lambda d: d['sessions'][0].get('revision', 0) > rev_saved)
        check(doc is not None, 'pagehide did not send the session to the server (POST alias)')
        if doc is None:
            return
        beacon = doc['sessions'][0]
        check(beacon.get('state') == 'incomplete' and len(beacon.get('tasks', [])) == 1,
              'the pagehide update lost the task or changed the state')
        rev_beacon = beacon.get('revision', 0)

        # A moderator reload resumes from GET and keeps the revision.
        mod.reload(wait_until='domcontentloaded'); mod.wait_for_timeout(1600)
        try:
            mod.wait_for_function("document.querySelector('#mod-status').textContent.includes('Resumed')", timeout=8000)
        except Exception:
            pass
        check('Resumed' in mod.inner_text('#mod-status'), 'a moderator reload did not resume the server session (GET)')

        mod.click('#mod-end')
        doc = wait_sessions(lambda d: d['sessions'][0].get('state') == 'complete')
        check(doc is not None, 'End did not put a complete session on the server')
        mod.wait_for_timeout(500)
        check(not downloads, 'Save/End downloaded a JSON copy although the server saved it')
        if doc is None:
            return
        done = doc['sessions'][0]
        check(done.get('revision', 0) > rev_beacon, 'End reused an old revision instead of the latest one')
        check(len(done.get('tasks', [])) == 1 and done['tasks'][0].get('outcome') == 'pass'
              and done['tasks'][0].get('seq') == 6, 'the completed server record lost the saved task')
        check('Session complete' in mod.inner_text('#mod-status'), 'the moderator did not report the completed session')

        # A completed session must not absorb the next participant: New participant + Start
        # creates a second server record instead of PUTting into the complete one.
        if not part.is_closed():
            part.close(); mod.wait_for_timeout(400)  # the reloaded moderator has no handle to close it
        with mod.expect_popup() as pop3:
            mod.click('#mod-new')
        part2 = pop3.value; part2.route('https://**', block_cdn); part2.on('pageerror', lambda e: fail(f'usability participant 2 JS: {e}'))
        part2.wait_for_selector('body', timeout=15000); part2.wait_for_timeout(1200)
        mod.select_option('#mod-task', '0'); mod.click('#mod-start'); part2.wait_for_timeout(1500)
        doc = wait_sessions(lambda d: len(d['sessions']) == 2, 12)
        check(doc is not None, 'Start after End did not create a second server session')
        if doc is not None:
            first = next((s for s in doc['sessions'] if s.get('sessionId') == done['sessionId']), None)
            second = next((s for s in doc['sessions'] if s.get('sessionId') != done['sessionId']), None)
            check(first is not None and first.get('state') == 'complete', 'the completed session changed')
            check(second is not None and second.get('state') in ('started', 'incomplete'),
                  'the new participant did not start its own session')
            check(second is not None and second.get('participant') != 'P1', 'the new session reused the participant id')
    finally:
        if ctx is not None:
            ctx.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print('playwright is not installed — pip install playwright && playwright install chromium '
              '(or run ./tools/check.sh --fast to skip the browser tests)')
        return 1
    with sync_playwright() as p:
        for name, root in PROJECTS.items():
            # A fresh browser per project: one long-lived Chromium accumulated renderers across the
            # contrast loop and could stop painting the next project's first page.
            browser = p.chromium.launch()

            def page(width=1440, height=900, theme=None, browser=browser):
                pg = browser.new_page(viewport={'width': width, 'height': height})
                pg.set_default_navigation_timeout(60000)
                pg.on('pageerror', lambda e, pg=pg: fail(f'JS error on {pg.url}: {e}'))
                pg.route('https://**', block_cdn)
                if theme:
                    pg.add_init_script(f"localStorage.setItem('mk-theme', {theme!r})")
                return pg

            uri = root.resolve().as_uri()

            comment_checks(browser, name, uri)
            regression_checks(browser, name, uri)

            # Wireframes: loads, Components page lists the kit
            pg = page()
            goto_ready(pg, f'{uri}/wireframes.html#components')
            pg.wait_for_timeout(2000)
            n = pg.evaluate("document.querySelectorAll('#components .cp-item').length")
            if n < 30:
                fail(f'{name}: wireframe Components page shows {n} blocks (expected ≥ 30)')
            pg.context.close()

            # Mock shell: state switcher shows exactly one variant per state
            pg = page()
            goto_ready(pg, f'{uri}/mock.html')
            pg.wait_for_timeout(2500)
            mock_window = mock_ready(pg)
            frame = pg.frame_locator('#frame')
            screens = pg.evaluate("[...document.querySelectorAll('#screens > .screen')].map(s => s.id)")
            themes = pg.evaluate("[...document.querySelectorAll('#theme-select option')].map(o => o.value)")
            for sid in screens:
                has_states = pg.evaluate(f"document.querySelectorAll('[id=\"{sid}\"] [data-state]').length")
                if not has_states:
                    continue
                pg.select_option('#screen-select', sid)
                mock_window.wait_for_function(f"document.querySelector('.screen.active')?.id === {sid!r}", timeout=8000)
                pg.wait_for_timeout(300)
                for opt in pg.evaluate("[...document.querySelectorAll('#state-select option')].map(o => o.value)"):
                    pg.select_option('#state-select', opt)
                    pg.wait_for_timeout(200)
                    shown = frame.locator(f'[id="{sid}"] [data-state]').evaluate_all(
                        'els => els.filter(e => e.offsetParent !== null).map(e => e.dataset.state)')
                    available = frame.locator(f'[id="{sid}"] [data-state]').evaluate_all('els => els.map(e => e.dataset.state)')
                    expect = [opt.lower()] if opt.lower() in available else ['default']
                    if shown != expect:
                        fail(f'{name} {sid}: State "{opt}" shows {shown}, expected {expect}')
                pg.select_option('#state-select', 'default')
            pg.context.close()

            # Keyboard: WAI-ARIA patterns wired by the engine (component gallery on the design-system page)
            pg = page()
            goto_ready(pg, f'{uri}/mock.html?frame=1#design-system:mock')
            pg.wait_for_timeout(2000)
            keyboard_checks(pg, name)
            pg.context.close()

            # Contrast: every mock screen, every theme, desktop + mobile
            for theme in themes:
                for width, label in ((1440, 'desktop'), (390, 'mobile')):
                    pg = page(width, 844, theme)
                    goto_ready(pg, f'{uri}/mock.html?frame=1')
                    pg.wait_for_timeout(1500)
                    for sid in screens:
                        pg.evaluate(f"showScreen('{sid}')")
                        pg.wait_for_timeout(150)
                        for item in pg.evaluate(CONTRAST_JS, f'[id="{sid}"]'):
                            fail(f'{name} {sid} [{theme}, {label}]: contrast {item}')
                    pg.context.close()
            print(f'ok  {name}: {len(screens)} mock screens × {len(themes)} themes × 2 widths')
            browser.close()
        browser = p.chromium.launch()
        shared_checks(browser, PROJECTS['example'])
        browser.close()
        browser = p.chromium.launch()
        prototype_checks(browser, PROJECTS['example'])
        runner_checks(browser, PROJECTS['example'])
        unsaved_task_end_check(browser, PROJECTS['example'])
        embedded_tasks_check(browser, PROJECTS['example'])
        usability_server_checks(browser, PROJECTS['example'])
        browser.close()

    print(f'\n{len(failures)} failure(s)')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
