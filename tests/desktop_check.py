"""Exercise the actual parent pipe and React UI, including the staged Windows build."""
from contextlib import contextmanager
import os
import json
from tests.fixtures import plan
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
from queue import Queue

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def desktop(root, bundle):
    service, python = ROOT, Path(sys.executable)
    env = dict(os.environ, STUDIO_ROOT=str(root), PYTHONNOUSERSITE='1')
    if bundle:
        base = ROOT / 'desktop/bundle'
        service, python = base / 'service', base / 'runtime/python.exe'
        env['PATH'] = str(base / 'tools') + os.pathsep + env['PATH']
        env['LOCALAPPDATA'] = str(root / 'local')
        env.pop('PYTHONPATH', None)
        env.pop('PYTHONHOME', None)
    child = subprocess.Popen([python, '-X', 'utf8', '-u', '-m', 'audiobook_studio.desktop.server'],
                             env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             text=True, cwd=service)
    lines = Queue()

    def read():
        for line in child.stdout:
            lines.put(line.strip())
        lines.put('EOF')

    Thread(target=read, daemon=True).start()
    try:
        ready = lines.get(timeout=40)
        assert ready.startswith('STUDIO_READY '), ready
        child.stdin.write('?')
        child.stdin.flush()
        assert lines.get(timeout=10) == 'STUDIO_BUSY 0'
        yield 'http://127.0.0.1:' + str(int(ready.split()[1]))
    finally:
        child.stdin.close()
        try:
            assert child.wait(timeout=8) == 0
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
            raise
        finally:
            child.stdout.close()


def check_casting(page, root, book):
    from tests.fixtures import tone
    page.get_by_role('button', name='Voice Studio', exact=True).click()
    cards = page.locator('.cast-card')
    cards.first.wait_for()
    assert cards.count() == 3
    assert 'clip' not in page.locator('#casting').inner_text().lower()
    colors = page.request.get(book).json()['speakerColors']
    assert cards.first.evaluate("el => el.style.getPropertyValue('--speaker')") == colors['iris']
    page.keyboard.press('Control+f')
    search = page.get_by_role('searchbox', name='Search characters')
    assert search.evaluate('el => document.activeElement === el')
    search.fill('rowan')
    assert cards.count() == 1
    cards.first.click()
    search.fill('')
    audition = page.get_by_role('textbox', name='Audition text', exact=True)
    assert audition.input_value() == 'Nearly.'
    prompt = page.get_by_role('textbox', name='Voice description', exact=True)
    prompt.fill('Quiet, warm and deliberate.')
    cards.filter(has_text='Iris').click()
    assert not prompt.input_value()
    # The script editor just changed Iris's first spoken line.
    assert audition.input_value() == 'Are we there yet?'
    page.get_by_role('button', name='Try another').click()
    assert audition.input_value() == 'Look!'
    audition.fill('My custom reading.')
    cards.filter(has_text='Rowan').click()
    assert audition.input_value() == 'Nearly.'
    cards.filter(has_text='Iris').click()
    assert audition.input_value() == 'My custom reading.'
    page.get_by_role('button', name='Use script').click()
    assert audition.input_value() == 'Are we there yet?'
    cards.filter(has_text='Rowan').click()
    assert prompt.input_value() == 'Quiet, warm and deliberate.'
    # Validate the job request on CPU-only runners without starting Qwen.
    page.route(book + '/jobs', lambda route: route.fulfill(json={'id': 999}))
    with page.expect_request(book + '/jobs') as req:
        page.get_by_role('button', name='Generate 3 takes').click()
    opts = req.value.post_data_json
    assert opts['name'] == 'rowan' and opts['kind'] == 'design' and opts['count'] == 3
    assert opts['prompt'] == prompt.input_value() and opts['text'] == 'Nearly.'
    page.get_by_text('Queued voice auditions #999').wait_for()
    page.unroute(book + '/jobs')
    page.get_by_role('button', name='Clone voice', exact=True).click()
    assert page.get_by_label('Reference transcript', exact=True).input_value() == ''
    recording = root / 'original.wav'
    tone(recording)
    transcript = root / 'original.txt'
    transcript.write_text('Nearly.', encoding='utf-8')
    page.locator('#casting input[multiple]').set_input_files([recording, transcript])
    page.get_by_role('button', name='Save reference').click()
    page.locator('.cast-wave').wait_for()
    page.get_by_role('button', name='Play Rowan', exact=True).click()
    page.get_by_role('button', name='Pause Rowan', exact=True).click()
    page.once('dialog', lambda d: d.accept())
    page.get_by_role('button', name='Assign voice', exact=True).click()
    page.get_by_text('1 of 3 assigned').wait_for()
    page.reload()
    page.get_by_text('1 of 3 assigned').wait_for()
    page.get_by_role('group', name='Filter characters').get_by_text('Assigned', exact=True).click()
    assert cards.count() == 1 and 'Rowan' in cards.first.inner_text()
    page.get_by_role('button', name='Voice library', exact=True).click()
    page.get_by_role('button', name='Audition', exact=True).click()
    page.locator('.cast-wave').wait_for()
    page.locator('.cast-details summary').click()
    page.get_by_role('button', name='Test clone', exact=True).click()
    assert page.locator('#clone [name=text]').input_value() == 'Are we there yet?'
    page.keyboard.press('Escape')
    assert page.request.get(book).json()['cast']['rowan']


def check_generation_refresh(page, book):
    """Slow log reads must not collapse the page or replace focused controls."""
    jobs = '**/api/jobs'
    log = '**/api/jobs/555/log'
    output = '\n'.join(f'Log entry {i}' for i in range(70))
    stats = dict(chapter=1, total=5, done=1, accepted=1, elapsed=12, phase='Generating')
    job = dict(id=555, kind='render', p=book.rsplit('/', 1)[1], state='running',
               created=1234567890, opts=dict(chapters=[1]), stats=stats)
    pending = []

    def serve_log(route):
        if stats['done'] == 1:
            route.fulfill(json=output)
        else:
            pending.append(route)

    page.route(jobs, lambda route: route.fulfill(json=[job]))
    page.route(log, serve_log)
    page.get_by_role('button', name='Generation', exact=True).click()
    tail = page.locator('#tail')
    tail.filter(has_text='Log entry 69').wait_for()
    tail.evaluate('el => el.scrollTop = 0')
    checkbox = page.locator('[data-select="1"]')
    checkbox.focus()
    height = tail.evaluate('el => el.clientHeight')
    history_row = page.locator('#history .job').first.element_handle()
    pause = page.locator('#jobbox [data-do="pause:555"]').element_handle()
    stats.update(done=2, accepted=2, elapsed=16)
    page.get_by_text('2 / 5 processed', exact=True).wait_for()
    # Hold the response until the next frame would have displayed an empty log.
    for _ in range(100):
        if pending:
            break
        page.wait_for_timeout(100)
    assert pending
    try:
        assert tail.evaluate('el => el.clientHeight') == height and height > 100
        assert tail.text_content() == output
        assert checkbox.evaluate('el => document.activeElement === el')
        assert history_row.evaluate('el => el.isConnected')
        assert pause.evaluate('el => el.isConnected')
    finally:
        pending[0].fulfill(json=output + '\nNext batch')
        page.unroute(log, serve_log)
        page.unroute(jobs)
    tail.filter(has_text='Next batch').wait_for()
    assert tail.evaluate('el => el.scrollTop') == 0


def check_sound_suggestions(page, root, base):
    from tests.fixtures import tone
    data = plan()
    for chapter, text in [('1', 'The door slammed.'), ('2', 'Rain began falling.')]:
        data['chapters'][chapter]['clips'][0].update(text=text, source=text)
    tone(root / 'sound_effects' / 'Door_Slam_01.wav')
    response = page.request.post(base + '/api/import', headers={'x-studio': 'local'},
                                 multipart={'file': {'name': 'effects.json', 'mimeType': 'application/json',
                                                     'buffer': json.dumps(data).encode()}})
    pid = response.json()['id']
    page.goto(base + '/studio/?book=' + pid)
    page.get_by_role('link', name='Music & SFX', exact=True).click()
    page.get_by_text('No narration available', exact=True).wait_for()
    page.get_by_role('button', name='Scan for sound effects').click()
    page.locator('#fxRows .fxRow').first.wait_for()
    assert page.locator('#fxRows .fxRow').count() == 2
    assert page.locator('#fxFile option:checked').inner_text() == 'Door_Slam_01.wav'
    assert page.locator('#fxDetail mark').inner_text() == 'door slammed'
    assert page.get_by_role('button', name='Preview with narration').is_disabled()
    page.get_by_role('button', name='Accept & save').click()
    page.locator('#fxDetail h2', has_text='Rain').wait_for()
    assert page.get_by_role('button', name='Accept & save').is_disabled()
    page.get_by_role('button', name='Reject', exact=True).click()
    page.locator('#fxSummary', has_text='Rejected Rain').wait_for()
    with page.expect_response('**/sound-suggestions'):
        page.get_by_role('button', name='Rescan', exact=True).click()
    page.locator('#fxReview:not([inert])').wait_for()
    page.locator('#fxFilter').select_option('rejected')
    page.get_by_role('button', name='Restore suggestion').click()
    page.locator('#fxSummary', has_text='Restored Rain').wait_for()
    page.locator('#fxFilter').select_option('missing')
    tone(root / 'Rain.wav')
    page.locator('#fxUpload').set_input_files(root / 'Rain.wav')
    page.locator('#fxFile option:checked', has_text='Rain.wav').wait_for(state='attached')
    assert page.get_by_role('button', name='Accept & save').is_enabled()
    page.locator('#fxFilter').select_option('placed')
    assert page.locator('#fxRows .fxRow').count() == 1
    assert page.locator('#fxDetail h2').inner_text() == 'Door slam'
    score = page.request.post(base + '/api/books/' + pid + '/sound/1', headers={'x-studio': 'local'}).json()
    assert len(score['cues']) == 1 and score['cues'][0]['name'] == 'Door_Slam_01.wav'
    page.keyboard.press('Escape')
    page.locator('#modal').wait_for(state='hidden')

    # Record one synthetic take with per-word timestamps through the same
    # store as the generation worker. No CUDA or model download is needed.
    fixture = '''
import sys
from audiobook_studio import store as s
from tests.fixtures import tone
b = s.load(sys.argv[1])
clip = s.clips(b, 1)[0]
p = s.ROOT/'word-timing-fixture.wav'
tone(p, 1.4)
words = [dict(word='The',start=.01,end=.1),dict(word='door',start=.7,end=.8),
         dict(word='slammed',start=.9,end=1.2)]
s.record(b, 1, clip, s.vhash(b), p, dict(word_times=words), accepted=True)
'''
    subprocess.run([sys.executable, '-c', fixture, pid],
                   env=dict(os.environ, STUDIO_ROOT=str(root)), check=True, cwd=ROOT)
    page.reload()
    page.get_by_role('button', name='Scan for sound effects').click()
    page.locator('#fxRows .fxRow').first.wait_for()
    page.locator('#fxFilter').select_option('placed')
    page.get_by_text('Saved delay: 0 s.', exact=False).wait_for()
    assert '0.7' in page.locator('#fxDetail').inner_text()
    # Rescan never silently changes an existing cue; explicit confirmation does.
    score = page.request.post(base + '/api/books/' + pid + '/sound/1', headers={'x-studio': 'local'}).json()
    assert score['cues'][0]['shift'] == 0
    page.once('dialog', lambda dialog: dialog.accept())
    page.get_by_role('button', name='Use word timing').click()
    page.locator('#fxSummary', has_text='Updated timing for Door slam').wait_for()
    score = page.request.post(base + '/api/books/' + pid + '/sound/1', headers={'x-studio': 'local'}).json()
    assert score['cues'][0]['shift'] == .7
    page.keyboard.press('Escape')
    page.locator('#modal').wait_for(state='hidden')


def check_backup_settings(page, root):
    page.get_by_role('button', name='Create verified backup').click()
    page.get_by_text('Verified backup complete', exact=False).wait_for(timeout=60000)
    page.once('dialog', lambda dialog: dialog.accept())
    page.get_by_role('button', name='Restore copy').click()
    page.get_by_text('Restored copy verified.', exact=False).wait_for(timeout=60000)
    # UI creates a different library root; never alters the open library.
    backups = list(root.with_name(root.name + '-backups').glob('*/manifest.json'))
    restored = list(root.parent.glob(root.name + '-restored-*/.audiobook-studio/index.sqlite'))
    assert len(backups) == len(restored) == 1
    assert (root / '.audiobook-studio/index.sqlite').is_file()


def main(bundle):
    with tempfile.TemporaryDirectory(prefix='Studio é ') as path, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        errors = []
        # The packaged UI must work without network access, including font loads.
        page.on('request', lambda req: errors.append(req.url)
                if req.url.startswith(('http:', 'https:')) and not req.url.startswith('http://127.0.0.1:') else None)
        page.on('pageerror', lambda err: errors.append(err.stack or str(err)))
        # Exercise the same cancellable event used by the native close handler.
        may_close = "window.dispatchEvent(new Event('beforeunload', {cancelable: true}))"
        root = Path(path) / "Library"
        with desktop(root, bundle) as base:
            page.goto(base + '/studio/')
            page.get_by_role('link', name='Settings', exact=True).click()
            page.get_by_role('button', name='Light', exact=True).click()
            page.locator('html.light').wait_for()
            page.get_by_role('button', name='Dark', exact=True).click()
            page.locator('html:not(.light)').wait_for()
            page.get_by_label('Qwen batch size').select_option('4')
            page.locator('#default-batch option[value="4"]:checked').wait_for(state='attached')
            check_backup_settings(page, root)
            page.get_by_role('link', name='System & GPU', exact=True).click()
            page.get_by_role('heading', name='Environment', exact=False).wait_for()
            page.get_by_role('navigation', name='Workspace').get_by_text('Library').click()
            page.get_by_role('button', name='Import book').click()
            page.get_by_text('Generate a voice script with ChatGPT', exact=True).click()
            prompt = page.get_by_label('ChatGPT prompt')
            assert 'ENTIRE book' in prompt.input_value()
            assert 'schema_version' in prompt.input_value()
            page.get_by_role('button', name='Copy prompt').click()
            page.get_by_text('Prompt copied.', exact=True).or_(page.get_by_text('Prompt selected. Press Ctrl+C to copy.', exact=True)).wait_for()
            assert page.get_by_role('dialog').is_visible()
            assert not page.request.get(base + '/api/library').json()['books']
            page.get_by_role('dialog').get_by_role('button', name='Paste text').click()
            page.get_by_label('Book title').fill('Le café')
            page.get_by_label('Manuscript').fill('A new day began.')
            assert not page.evaluate(may_close)
            page.keyboard.press('Escape')
            assert page.get_by_label('Manuscript').input_value() == 'A new day began.'
            page.get_by_role('button', name='Create project').click()
            page.get_by_role('heading', name='Le café').wait_for()
            page.get_by_role('link', name='Script', exact=True).click()
            text = page.locator('#edit textarea')
            assert text.input_value() == 'A new day began.'
            assert page.evaluate(may_close)
            text.fill('The sun rose.')
            assert not page.evaluate(may_close)
            page.get_by_role('button', name='Back to workspace').click()
            assert text.input_value() == 'The sun rose.'
            page.get_by_role('button', name='Save edits').click()
            page.get_by_text('Changes saved').wait_for()
            assert page.evaluate(may_close)
            page.get_by_role('button', name='Switch appearance').click()
            page.get_by_role('button', name='Mastering', exact=True).click()
            page.locator('#mix select[name=format]').select_option('wav')
            page.get_by_role('button', name='Back to workspace').click()
            page.get_by_role('heading', name='Le café').wait_for()
            info = page.request.get(base + '/api/system').json()
            assert info['tools']['ffmpeg'] and info['tools']['ffprobe'], info
            setup = page.request.get(base + '/api/desktop/setup').json()
            assert setup['state'] == 'idle'
            if bundle:
                assert setup['available'] and info['tools']['sox']
            assert page.request.post(base + '/api/desktop/setup', data={'models': False}).status == 403
        with desktop(root, bundle) as base:
            page.goto(base + '/studio/')
            page.locator('html.light').wait_for()
            move = page.get_by_role('button', name='Move Le café to Trash')
            move.click()  # Dismissing the confirmation keeps the project.
            page.once('dialog', lambda dialog: dialog.accept())
            move.click()
            page.get_by_role('link', name='Trash (1)').click()
            page.get_by_role('button', name='Restore Le café').click()
            page.get_by_role('link', name='Le café', exact=True).click()
            page.locator('select option[value="4"]:checked').wait_for(state='attached')
            page.get_by_role('heading', name='Le café').wait_for()
            page.get_by_role('link', name='Mastering', exact=True).click()
            page.locator('#mix select[name=format] option[value=wav]:checked').wait_for(state='attached')
            assert page.locator('html').evaluate("el => el.classList.contains('light')")
            page.get_by_role('button', name='Script', exact=True).click()
            assert page.locator('#edit textarea').input_value() == 'The sun rose.'
            response = page.request.post(base + '/api/import', headers={'x-studio': 'local'},
                multipart={'file': {'name': 'book.json', 'mimeType': 'application/json',
                                    'buffer': json.dumps(plan()).encode()}})
            pid = response.json()['id']
            book = base + '/api/books/' + pid
            page.goto(base + '/studio/?book=' + pid)
            page.get_by_role('checkbox', name='Select chapter 1').press('Space')
            page.reload()
            page.get_by_text('· 1 selected', exact=True).wait_for()
            page.get_by_role('searchbox', name='Search chapters').fill('chapter 2')
            assert page.locator('.chapter').count() == 1
            page.get_by_role('link', name='Mastering', exact=True).click()
            assert page.locator('[name=range]').input_value() == 'selected'
            page.get_by_text('Assign a narrator in Voice Studio to generate announcements.').wait_for()
            assert page.get_by_role('button', name='Generate missing announcements').is_disabled()
            spoken = page.get_by_label('Include spoken chapter announcements')
            spoken.check()
            assert page.locator('[name=gap]').input_value() == '0.5'
            page.get_by_role('button', name='Export audiobook').click()
            page.get_by_text('Assign a narrator in Voice Studio or uncheck spoken chapter announcements.', exact=True).wait_for()
            spoken.uncheck()
            assert page.locator('[name=gap]').input_value() == '2'
            with page.expect_request(lambda r: r.url == book + '/jobs') as req:
                page.get_by_role('button', name='Export audiobook').click()
            assert req.value.post_data_json['chapters'] == [2]
            # The synthetic manuscript has no recordings. Wait for the export
            # to reject it and release the project write lock before editing.
            page.locator('#jobbox .badge', has_text='failed').wait_for()
            page.locator('#jobbox p.danger', has_text='Resolve missing audio').wait_for()
            page.get_by_role('button', name='Back to workspace').click()
            page.get_by_text('· 1 selected', exact=True).wait_for()
            page.get_by_role('link', name='Edit chapter 1', exact=True).click()
            assert text.input_value() == 'The fog lifted above the inlet.'
            # The React clip browser mounts separately from the native text field.
            search = page.get_by_role('searchbox', name='Search clips')
            search.wait_for()
            page.keyboard.press('Control+f')
            assert search.evaluate('el => document.activeElement === el')
            search.fill('Are we there')
            page.get_by_role('checkbox', name='Select visible (1)').press('Space')
            assert page.get_by_role('checkbox', name='Select 002-01').is_checked()
            page.get_by_role('button', name='Reset filters').click()
            page.get_by_role('button', name='Role filter').click()
            page.get_by_role('option', name='narrator', exact=True).click()
            page.locator('[data-clip="001-01"] .spoken-line').click()
            page.keyboard.press('ArrowDown')
            page.get_by_role('heading', name='Clip 003-01').wait_for()
            page.get_by_role('button', name='Reset filters').click()
            page.route('**/chapters/2', lambda route: route.fulfill(status=503, json={'detail': 'Load failed'}))
            page.locator('#chapter').select_option('2')
            page.get_by_text('Load failed', exact=True).wait_for()
            assert page.locator('#chapter').input_value() == '1'
            page.locator('[data-clip="002-01"] .spoken-line').click()
            text.fill('Are we there yet?')
            text.press('ArrowDown')
            assert text.input_value() == 'Are we there yet?'
            text.press('Control+s')
            page.get_by_text('Changes saved').wait_for()
            assert page.request.get(book + '/chapters/1').json()[1]['text'] == 'Are we there yet?'
            assert page.request.get(book + '/chapters/2').json()[1]['text'] == 'Look!'
            page.unroute('**/chapters/2')
            page.get_by_role('button', name='Next chapter', exact=True).click()
            page.locator('#edit textarea').filter(has_text='Beyond the shore, the light returned.').wait_for()
            check_casting(page, root, book)
            check_generation_refresh(page, book)
            for name, field, value in [('Book settings', '#settings input[name=title]', 'Unsaved'),
                                       ('Pacing', '#pace input', '1234')]:
                page.get_by_role('button', name=name, exact=True).click()
                draft = page.locator(field).first
                original = draft.input_value()
                draft.fill(value)
                assert not page.evaluate(may_close)
                page.get_by_role('button', name='Back to workspace').click()
                assert draft.input_value() == value
                draft.fill(original)
                assert page.evaluate(may_close)
            page.get_by_role('button', name='Workspace settings').click()
            page.get_by_role('heading', name='Workspace defaults').wait_for()
            assert page.get_by_label('Qwen batch size').input_value() == '4'
            check_sound_suggestions(page, root, base)
        assert not errors, errors
        browser.close()
        print('Desktop launch, import, editor, shutdown and restart passed')


if __name__ == '__main__':
    main('--bundle' in sys.argv)
