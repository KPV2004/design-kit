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
    """C1–C4: a comment stores its component, survives a layout change, flags a removed one, and
    legacy x/y comments still export. The pin must sit on the component at 375 as it does at 1440."""
    def check(cond, what):
        if not cond:
            fail(f'{kind} comments: {what}')

    pg = browser.new_page(viewport={'width': 1440, 'height': 900})
    pg.set_default_navigation_timeout(60000)
    pg.route('https://**', lambda route: route.abort())
    pg.on('pageerror', lambda e, pg=pg: fail(f'JS error on {pg.url}: {e}'))
    if kind == 'wireframe':
        goto_ready(pg, f'{uri}/wireframes.html#po-list')
        pg.wait_for_timeout(1500)
        if not pg.query_selector('#sg-inner .frame-desktop'):
            pg.select_option('#screen-select', 'po-list'); pg.wait_for_timeout(500)
        pg.click('#c-mode')
        pg.locator('#sg-inner .frame-desktop .wf-h1, #sg-inner .frame-desktop .wf-btn').first.click()
        pg.wait_for_timeout(300)
        stored = pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname)||'[]')")
        check(stored and stored[0].get('component', {}).get('classes') == ['wf-h1'] or
              (stored and 'wf-' in ' '.join(stored[0].get('component', {}).get('classes', []))),
              'a clicked component is not stored with its wf classes')
        check('comment' in pg.inner_text('#s-count'), 'the comment count line is missing')
        pg.click('[data-act=export]'); pg.wait_for_timeout(200)
        md = pg.input_value('#export-text')
        check('## [po-list]' in md, 'export lost the ## [id] heading')
        check('Component:' not in md.split('1.')[0], 'export still has a screen-level Component line')
        check('component ' in md, 'export names no component on the item')
        pg.keyboard.press('Escape')
        # edit, Done, a layout move that keeps the comment attached, and delete
        pg.fill('[data-cid] textarea', 'move the button to the top right')
        check(pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname))[0].text") == 'move the button to the top right',
              'editing the text is not saved')
        pg.check('[data-cid] [data-c=done]'); pg.wait_for_timeout(200)
        check(pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname))[0].done") is True, 'Done is not saved')
        check('0 open' in pg.inner_text('#s-count'), 'the count line does not follow Done')
        pg.uncheck('[data-cid] [data-c=done]')
        pg.evaluate("""(() => { const s=document.querySelector('#sg-inner .frame-desktop'); const el=s.querySelector('.wf-h1'); if (el) s.appendChild(el); })()""")
        pg.wait_for_timeout(200)
        anchored_after_move = pg.evaluate("""(() => { const pin=document.querySelector('#sg-inner .pin'); const el=document.querySelector('#sg-inner .frame-desktop .wf-h1');
          if(!pin||!el) return false; const a=pin.getBoundingClientRect(), b=el.getBoundingClientRect();
          return a.left>=b.left-10 && a.right<=b.right+10 && a.bottom>=b.top-10 && a.top<=b.bottom+10; })()""")
        check(anchored_after_move, 'the pin does not follow the component after it moves')
        pg.click('[data-cid] [data-c=del]'); pg.wait_for_timeout(200)
        check(pg.evaluate("JSON.parse(localStorage.getItem('wf-feedback:'+location.pathname)).length") == 0, 'delete did not remove the comment')

        # legacy x/y comment still renders and exports
        pg.evaluate("""(() => { const k='wf-feedback:'+location.pathname; const a=JSON.parse(localStorage.getItem(k)||'[]');
          a.push({id:'legacy1',key:'screen:po-list',frame:'desktop',frameIndex:0,x:40,y:30,near:'Legacy',type:'Fix',text:'old pin',done:false,at:new Date().toISOString()});
          localStorage.setItem(k, JSON.stringify(a)); location.reload(); })()""")
        pg.wait_for_timeout(1600)
        check(pg.query_selector('#sg-inner .pin') is not None, 'legacy x/y comment has no pin')
        pg.click('[data-act=export]'); pg.wait_for_timeout(200)
        check('position (40%, 30%)' in pg.input_value('#export-text'), 'legacy comment is missing from the export')
        pg.keyboard.press('Escape')
        # a component that no longer exists is reported, not dropped
        pg.evaluate("""(() => { const k='wf-feedback:'+location.pathname; const a=JSON.parse(localStorage.getItem(k)||'[]');
          const c=a.find(x=>x.component); c.component={tag:'div',classes:['wf-gone'],data:{},label:'gone',selector:'div.gone'};
          localStorage.setItem(k, JSON.stringify(a)); location.reload(); })()""")
        pg.wait_for_timeout(1600)
        check("Can't find this component" in pg.inner_text('#s-comments'), 'a removed component is not flagged in the list')
        check('cannot find' in pg.inner_text('#s-missing'), 'no missing-component summary line')
        # filters + a hidden component is missing, not pinned at a corner
        check(all(pg.query_selector(f'[data-cf="{v}"]') for v in ('open', 'done', 'all')), 'the Open/Done/All filters are missing')
        pg.evaluate("""(() => { const el=document.querySelector('#sg-inner .frame-desktop .wf-h1'); if(el) el.style.display='none'; })()""")
        pg.click('[data-cf=all]'); pg.wait_for_timeout(300)
        check("Can't find this component" in (pg.get_attribute('#sg-inner .pin', 'title') or ''),
              'a hidden component is not reported as missing')
        # an old Remove type stays selectable
        pg.evaluate("""(() => { const k='wf-feedback:'+location.pathname; const a=JSON.parse(localStorage.getItem(k)||'[]');
          if (a[0]) a[0].type='Remove'; localStorage.setItem(k, JSON.stringify(a)); location.reload(); })()""")
        pg.wait_for_timeout(1600)
        val = pg.evaluate("document.querySelector('[data-cid] [data-c=type]')?.value")
        check(val == 'Remove', 'a legacy Remove type was silently changed to Fix')
        # the pin follows the component at 375, not the card corner
        pg.set_viewport_size({'width': 375, 'height': 812}); pg.wait_for_timeout(500)
        anchored = pg.evaluate("""(() => { const pin=document.querySelector('#sg-inner .pin'); const el=document.querySelector('#sg-inner .frame-desktop .wf-h1');
          if(!pin||!el) return false; const a=pin.getBoundingClientRect(), b=el.getBoundingClientRect();
          return a.left>=b.left-10 && a.right<=b.right+10 && a.bottom>=b.top-10 && a.top<=b.bottom+10; })()""")
        check(anchored, 'the pin is not on its component at 375')
        pg.click('#s-sheet-toggle'); pg.wait_for_timeout(300)
        check(pg.is_visible('#s-comments-panel'), 'the 375 comments sheet does not open')
        pg.click('#s-sheet-toggle')
    else:
        goto_ready(pg, f'{uri}/mock.html')
        pg.wait_for_timeout(2200)
        pg.click('#c-mode')
        pg.frame_locator('#frame').locator('.screen.active .mk-btn, .screen.active h1').first.click()
        pg.wait_for_timeout(400)
        stored = pg.evaluate("JSON.parse(localStorage.getItem('mk-feedback:'+location.pathname)||'[]')")
        check(bool(stored and stored[0].get('component')), 'mock comment has no component identity')
        check('comment' in pg.inner_text('#c-count-line'), 'mock comment count line is missing')
        pg.click('#c-export'); pg.wait_for_timeout(200)
        md = pg.input_value('#c-export-text')
        check(':mock]' in md, 'mock export lost the ## [id:mock] heading')
        check('Component:' not in md.split('1.')[0], 'mock export still has a screen-level Component line')
        check('component ' in md, 'mock export names no component on the item')
        pg.click('#c-close-export')
        pg.set_viewport_size({'width': 375, 'height': 812}); pg.wait_for_timeout(700)
        frame = [f for f in pg.frames if f != pg.main_frame][0]
        anchored = frame.evaluate("""(() => { const pin=document.querySelector('.mk-pin'); const el=document.querySelector('.screen.active .mk-btn, .screen.active h1');
          if(!pin||!el) return false; const a=pin.getBoundingClientRect(), b=el.getBoundingClientRect();
          return a.left>=b.left-10 && a.right<=b.right+10 && a.bottom>=b.top-10 && a.top<=b.bottom+10; })()""")
        check(anchored, 'the mock pin is not on its component at 375')
        pg.click('#c-sheet-toggle'); pg.wait_for_timeout(300)
        check(pg.is_visible('#notes'), 'the mock 375 comments sheet does not open')
    pg.close()




def goto_ready(pg, url):
    """file:// pages finish before Playwright attaches its load listener when resources are blocked;
    commit + a readyState wait is stable and still waits for the engine script to run."""
    pg.goto(url, wait_until='commit')
    pg.wait_for_function("document.readyState !== 'loading'")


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
            pg.route('https://**', lambda route: route.abort())
            if theme:
                pg.add_init_script(f"localStorage.setItem('mk-theme', {theme!r})")
            return pg

        for name, root in PROJECTS.items():
            uri = root.resolve().as_uri()

            comment_checks(browser, name, uri)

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
