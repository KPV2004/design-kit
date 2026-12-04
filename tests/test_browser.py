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
import sys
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
        pg.check('[data-cid] [data-c=done]'); pg.wait_for_timeout(200)
        check(pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname))[0].done") is True, 'Done is not saved')
        check('0 open' in pg.inner_text('#s-count'), 'the count line does not follow Done')
        check('done' in (pg.get_attribute('[data-cid]', 'class') or ''), 'the done card is not marked faded')
        check('done' in (pg.get_attribute('#sg-inner .c-outline', 'class') or ''), 'the done outline is not marked done')
        check(pg.eval_on_selector('#sg-inner .c-outline', 'e => getComputedStyle(e).borderTopColor') == 'rgb(100, 117, 120)',
              'the done outline does not use the faded neutral colour')
        check(pg.eval_on_selector('#sg-inner .c-outline', 'e => getComputedStyle(e).opacity') != '1', 'the done outline is not faded')
        pg.uncheck('[data-cid] [data-c=done]')
        pg.evaluate("""(() => { const s=document.querySelector('#sg-inner .frame-desktop'); const el=s.querySelector('.wf-h1'); if (el) s.appendChild(el); })()""")
        pg.wait_for_timeout(200)
        anchored = pg.evaluate("""(() => { const o=document.querySelector('#sg-inner .c-outline'); const el=document.querySelector('#sg-inner .frame-desktop .wf-h1');
          if(!o||!el) return false; const a=o.getBoundingClientRect(), b=el.getBoundingClientRect();
          return a.left>=b.left-10 && a.right<=b.right+10 && a.bottom>=b.top-10 && a.top<=b.bottom+10; })()""")
        check(anchored, 'the outline does not follow the component after it moves')

        # A second comment on the same component: one outline, no number on the canvas
        pg.click('#sg-inner .c-outline'); pg.wait_for_timeout(300)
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
        check(pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname)).length") == 1, 'delete did not remove one comment')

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
        pg.set_viewport_size({'width': 375, 'height': 812}); pg.wait_for_timeout(500)
        anchored = pg.evaluate("""(() => { const o=document.querySelector('#sg-inner .c-outline'); const el=document.querySelector('#sg-inner .frame-desktop .wf-h1');
          if(!o||!el) return false; const a=o.getBoundingClientRect(), b=el.getBoundingClientRect();
          return a.left>=b.left-10 && a.right<=b.right+10 && a.bottom>=b.top-10 && a.top<=b.bottom+10; })()""")
        check(anchored, 'the outline is not on its component at 375')
        pg.locator('#sg-inner .frame-mobile .wf-h1').first.click(); pg.wait_for_timeout(400)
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
        pg.click('#c-mode')
        pg.frame_locator('#frame').locator('.screen.active .mk-btn').first.click()
        pg.wait_for_timeout(400)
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
            pg.evaluate("document.querySelector('#c-list [data-mc=done]').click()"); pg.wait_for_timeout(400)
            # Leave comment mode and clear the selection so the done colour is not overridden by .sel
            pg.click('#c-count-line'); pg.keyboard.press('Escape'); pg.keyboard.press('Escape'); pg.wait_for_timeout(400)
            f0 = [f for f in pg.frames if f != pg.main_frame][0]
            check('done' in (f0.get_attribute('.screen.active .mk-outline', 'class') or ''), 'the dark done outline is not marked done')
            check(f0.eval_on_selector('.screen.active .mk-outline', 'e => getComputedStyle(e).borderTopColor') == 'rgb(158, 172, 174)',
                  'the dark done outline does not use #9eacae')
            pg.evaluate("document.querySelector('#c-list [data-mc=done]').click()"); pg.wait_for_timeout(400)
            pg.click('[data-mcf=open]'); pg.wait_for_timeout(200)
            pg.select_option('#theme-select', 'Default'); pg.wait_for_timeout(400)
            pg.click('#c-mode'); pg.wait_for_timeout(200)

        # Second comment on the same component: one outline, no number
        frame = [f for f in pg.frames if f != pg.main_frame][0]
        frame.locator('.screen.active .mk-outline').click(); pg.wait_for_timeout(400)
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
    pg.close()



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
        stored = pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname)||'[]')")
        check(bool(stored) and stored[0].get('component', {}).get('label') == 'Sign in',
              'a button label does not use its visible text')
        pg.click('[data-act=export]'); pg.wait_for_timeout(200)
        md = pg.input_value('#export-text')
        check('Sign in' in md and "(Can't find this component)" not in md, 'the exported button is missing its text')
        pg.keyboard.press('Escape')

        # A label with an engine annotation badge must read exactly "Username", not "Username 1".
        pg.evaluate("localStorage.removeItem('wf-feedback:'+location.pathname)")
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(1500)
        pg.select_option('#screen-select', 'login'); pg.wait_for_timeout(500)
        pg.click('#c-mode')
        pg.locator('#sg-inner .frame-desktop .wf-input').first.click(); pg.wait_for_timeout(400)
        stored = pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname)||'[]')")
        check(bool(stored) and stored[0].get('component', {}).get('label') == 'Username',
              'the wireframe label keeps the engine annotation badge')

        # DK31-05: 375 must not scroll the page sideways
        pg.set_viewport_size({'width': 375, 'height': 812}); pg.wait_for_timeout(400)
        check(pg.evaluate("document.documentElement.scrollWidth") <= 375, 'the single-screen view scrolls sideways at 375')
        pg.goto(f'{uri}/wireframes.html', wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'")
        pg.wait_for_timeout(1600)
        check(pg.evaluate("document.documentElement.scrollWidth") <= 375, 'the overview scrolls sideways at 375')
        pg.close()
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
        pg.click('#c-mode'); pg.wait_for_timeout(200)
        pg.frame_locator('#frame').locator('#component-gallery #g-nt').click(); pg.wait_for_timeout(700)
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
        frame.evaluate("document.querySelector('.screen.active .mk-btn').style.display='none'")
        pg.wait_for_timeout(700)
        check(pg.is_visible('#c-missing') and pg.inner_text('#c-missing').startswith('1 comment'),
              'a hidden mock component is not counted in the comments panel')
        check(pg.is_visible('#c-warning'), 'the mock canvas warning stays hidden while a component is missing')

        # DK31-04 (mock): Tab then Enter
        pg.evaluate("localStorage.removeItem('mk-feedback:'+location.pathname)")
        pg.reload(wait_until='commit'); pg.wait_for_function("document.readyState !== 'loading'"); pg.wait_for_timeout(2200)
        pg.click('#c-mode'); pg.wait_for_timeout(200); pg.keyboard.press('Tab'); pg.wait_for_timeout(300)
        frame = [f for f in pg.frames if f != pg.main_frame][0]
        check(frame.evaluate("!!document.activeElement.closest('.screen.active') && document.activeElement !== document.body"),
              'Tab does not move focus to a mock component')
        pg.keyboard.press('Enter'); pg.wait_for_timeout(500)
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
        pg.close()



def goto_ready(pg, url):
    """file:// pages finish before Playwright attaches its load listener when resources are blocked;
    commit + a DOMContentLoaded event is stable and still waits for the engine script to run.
    Event-based waits avoid the rAF/timer polling flake seen with several pages in one run."""
    pg.goto(url, wait_until='commit')
    pg.wait_for_load_state('domcontentloaded')
    pg.wait_for_selector('#tb, .screen.active', timeout=15000)


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print('playwright is not installed — pip install playwright && playwright install chromium '
              '(or run ./tools/check.sh --fast to skip the browser tests)')
        return 1
    with sync_playwright() as p:
        browser = p.chromium.launch()

        def page(width=1440, height=900, theme=None):
            pg = browser.new_page(viewport={'width': width, 'height': height})
            pg.set_default_navigation_timeout(60000)
            pg.on('pageerror', lambda e, pg=pg: fail(f'JS error on {pg.url}: {e}'))
            # The icon CDN is not needed for layout or contrast and can hang on a slow network.
            pg.route('https://**', block_cdn)
            if theme:
                pg.add_init_script(f"localStorage.setItem('mk-theme', {theme!r})")
            return pg

        for name, root in PROJECTS.items():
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
            pg.close()

            # Mock shell: state switcher shows exactly one variant per state
            pg = page()
            goto_ready(pg, f'{uri}/mock.html')
            pg.wait_for_timeout(2500)
            frame = pg.frame_locator('#frame')
            screens = pg.evaluate("[...document.querySelectorAll('#screens > .screen')].map(s => s.id)")
            themes = pg.evaluate("[...document.querySelectorAll('#theme-select option')].map(o => o.value)")
            for sid in screens:
                has_states = pg.evaluate(f"document.querySelectorAll('[id=\"{sid}\"] [data-state]').length")
                if not has_states:
                    continue
                pg.select_option('#screen-select', sid)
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
            pg.close()

            # Keyboard: WAI-ARIA patterns wired by the engine (component gallery on the design-system page)
            pg = page()
            goto_ready(pg, f'{uri}/mock.html?frame=1#design-system:mock')
            pg.wait_for_timeout(2000)
            keyboard_checks(pg, name)
            pg.close()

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
                    pg.close()
            print(f'ok  {name}: {len(screens)} mock screens × {len(themes)} themes × 2 widths')
        browser.close()

    print(f'\n{len(failures)} failure(s)')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
