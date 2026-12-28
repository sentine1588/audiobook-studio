"""Use module entry point python -m tests.ui_check [--browser]. Temporary projects only."""
import os, sys, socket, subprocess, tempfile, time, urllib.request
from pathlib import Path

def browser(base):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True)
        page = br.new_page(viewport={'width': 1440, 'height': 900})
        errors = []
        page.on('pageerror', lambda e: errors.append(e.stack or str(e)))
        page.on('dialog', lambda d: d.accept())
        page.goto(base)

        def click(k):
            page.locator('[data-do="' + k + '"]').first.click()
            if k.startswith('nav:'):
                page.locator('[data-do="' + k + '"].active').wait_for()

        def wait_for_audio(expression):
            # Playwright wait_for_function uses eval, blocked by Studio's CSP.
            for _ in range(150):
                if page.evaluate(expression):
                    return
                page.wait_for_timeout(100)
            raise TimeoutError(expression)

        def wait_for_job(kind):
            # Generation and Overview share queue buttons. A previous job can
            # still be visible while the new enqueue request is in flight.
            job = page.locator('#jobbox').filter(has=page.locator('h2', has_text=kind + ' · #'))
            job.locator('.badge', has_text='complete').wait_for(timeout=45000)

        click('existing')
        wait_for_job('scan')
        click('nav:voices')
        click('role:iris')
        click('design')
        assert page.locator('#design [name=text]').input_value() == 'Are we there?'
        page.keyboard.press('Escape')
        click('nav:overview')
        page.get_by_text('Needs review', exact=True).last.wait_for()
        click('chapter:1')
        click('qualityStart')
        page.locator('#qualityQueue').get_by_text('2 issues remaining across the book', exact=False).wait_for()
        page.locator('#inspect h2').filter(has_text='Clip 002-01').wait_for()
        page.locator('[data-do^="approve:"]').first.click()
        page.locator('#qualityQueue').get_by_text('Chapter 2 · 002-01', exact=False).wait_for()
        assert page.locator('#chapter').input_value() == '2'
        page.locator('[data-do^="approve:"]').first.click()
        page.locator('#qualityQueue').get_by_text('No outstanding quality issues found', exact=True).wait_for()
        click('qualityStop')
        click('nav:overview')
        click('render')
        wait_for_job('render')
        click('nav:overview')
        click('assemble')
        wait_for_job('assemble')
        click('nav:review')
        wait_for_audio('Number.isFinite(document.querySelector("#track")?.duration)')
        page.fill('#seek', '0:02')
        click('seek')
        page.locator('#now').filter(has_text='002-01').wait_for()
        click('play')
        wait_for_audio('document.querySelector("#track").currentTime>2.1')
        click('nav:master')
        page.locator('#mix button[type=submit]').click()
        wait_for_job('master')
        click('nav:master')
        page.get_by_text('Audiobook.m4b', exact=True).wait_for()
        from tests.fixtures import tone
        from audiobook_studio import store as s
        tone(s.ROOT / 'music/test.wav', 4, 523)
        aid = s.asset('existing', 'music', s.ROOT / 'music/test.wav')
        click('nav:settings')
        click('nav:master')
        page.locator('[name=music]').select_option(aid)
        page.locator('[name=speech]').fill('-23')
        page.locator('[name=level]').fill('-34')
        click('nav:sound')
        with page.expect_request(lambda r: r.url.endswith('/jobs') and r.method == 'POST') as req:
            page.locator('#sxPreview').click()
        opts = req.value.post_data_json
        assert (opts['music'], opts['speech'], opts['level']) == (aid, -23, -34), opts
        page.locator('#sxRender audio').wait_for(state='attached', timeout=45000)
        for v in ('voices', 'generate', 'script', 'review', 'pace', 'settings', 'overview'):
            click('nav:' + v)
        # Use the production Voice Studio controls to move only selected
        # references to a new project, then verify persistence after reload.
        import json
        from tests.fixtures import plan
        imported = page.request.post(base + '/api/import', headers={'x-studio':'local'},
                                     multipart={'file': {'name':'sequel.json','mimeType':'application/json',
                                                         'buffer':json.dumps(plan()).encode()},
                                                'title':'Sequel'})
        assert imported.ok, imported.text()
        sequel = imported.json()['id']
        click('nav:library')
        click('open:' + sequel)
        click('nav:voices')
        click('reuseCast')
        page.locator('#chooseCast select').select_option('existing')
        page.locator('#chooseCast button[type=submit]').click()
        page.locator('#applyCast').wait_for()
        page.locator('#applyCast input[value="iris"]').uncheck()
        page.locator('#applyCast button[type=submit]').click()
        page.get_by_text('2 voice assignments reused', exact=True).wait_for()
        page.reload()
        click('nav:voices')
        data = page.request.get(base + '/api/books/' + sequel).json()
        assert set(data['cast']) == {'narrator','rowan'}, data['cast']
        assert not errors, errors
        br.close()
        print('Browser workflow passed')

def main():
    with tempfile.TemporaryDirectory() as path:
        os.environ['STUDIO_ROOT'] = path
        from audiobook_studio import store as s
        from tests.fixtures import legacy
        assert s.ROOT.samefile(path)
        legacy(s)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        proc = subprocess.Popen([sys.executable, '-m', 'audiobook_studio.app'], env=dict(os.environ, STUDIO_PORT=str(port)))
        try:
            client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for _ in range(100):
                try:
                    with client.open(base + '/api/library') as r:
                        assert r.status == 200
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError('Could not start API.')
            if '--browser' in sys.argv:
                browser(base)
            else:
                subprocess.run(['node', 'tests/ui_smoke.cjs', base], check=True, timeout=80)
        finally:
            proc.terminate()
            proc.wait(timeout=10)
if __name__ == '__main__':
    main()
