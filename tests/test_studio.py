"""Isolated tests. No CUDA, network access, model downloads or production writes."""
import os, tempfile, unittest, time, json, zipfile, shutil, wave
from pathlib import Path
from unittest.mock import patch
ROOT = tempfile.TemporaryDirectory()
os.environ['STUDIO_ROOT'] = ROOT.name
from audiobook_studio import app, mix, store as s, worker
from audiobook_studio.paths import EXAMPLES
from tests.fixtures import legacy, narrator_assembly, plan, tone
from fastapi.testclient import TestClient

class Fake:
    """Only installed in injected tests. Produces pure test tones."""

    def __init__(self, limit=8):
        self.calls = []
        self.limit = limit
        self.closed = 0

    def close(self):
        self.closed += 1

    def run(self, job):
        xs, paths, seed, budget = job
        self.calls.append([x['id'] for x in xs])
        if len(xs) > self.limit:
            return ('retry', 'CUDA out of memory' if len(xs) > 2 else 'Timeout')
        rows = []
        for x, f in zip(xs, paths):
            tone(Path(f), 1.4)
            rows.append(dict(id=x['id'], seconds=1.4))
        return ('ok', dict(rows=rows, qwen_seconds=0.15, peak_reserved_gib=1))

def setup():
    assert s.ROOT.samefile(ROOT.name)
    for x in s.ROOT.iterdir():
        if x.is_dir():
            shutil.rmtree(x)
        else:
            x.unlink()
    s.mkdir(s.HOME)
    s.mkdir(app.LOG)
    s.init()

def imported():
    base = legacy(s)
    b = s.scan(s.create(s.read(s.PLAN), legacy=True))
    return (b, base)

def approve_all(b):
    for t in s.query("select * from takes where origin='rejected'"):
        s.approval(b, t['ch'], t['id'])

def call(**kw):
    j = app.Job(**kw)
    i = app.enqueue('existing', j)['id']
    s.execute("update jobs set state='running' where id=?", i)
    worker.main(i)
    job = app.jobs()[0]
    if job['error']:
        raise RuntimeError(job['error'])
    return job

class Cases(unittest.TestCase):

    def setUp(self):
        setup()

    def test_script_auditions_follow_spoken_edits_and_roles(self):
        b = s.create(plan())
        s.edit(b, 1, 'rule', dict(find='there', replace='here'))
        s.edit(b, 1, 'cast', dict(role='extra', voice=''))
        lines = app.dashboard(b['id'])['auditionLines']
        self.assertEqual(lines['iris'], [dict(text='Are we here?', chapter=1),
                                         dict(text='Look!', chapter=2)])
        self.assertEqual(lines['rowan'], [dict(text='Nearly.', chapter=1)])
        self.assertNotIn('extra', lines)
        self.assertNotIn('…', [line['text'] for line in lines['narrator']])
        self.assertEqual(s.clips(s.load(b['id']), 1)[1]['source'], 'Are we there?')

    def test_script_auditions_prefer_dialogue_and_limit_choices(self):
        line = 'If we leave before dawn, we should reach the river before the first light of morning.'
        rows = [dict(role='pilot', text=t) for t in ['Oh!', line, line, '  ', '…', '?!']]
        self.assertEqual(app.audition_lines({'1': rows})['pilot'],
                         [dict(text=line, chapter=1), dict(text='Oh!', chapter=1)])
        rows.extend(dict(role='pilot', text=f'Order number {n}.') for n in range(10))
        rows.append(dict(role='guard', text='word ' * 100))
        lines = app.audition_lines({'1': rows})
        self.assertEqual(len(lines['pilot']), 5)
        self.assertLessEqual(len(lines['guard'][0]['text'].split()), 36)

    def test_color_persistence_and_upgrade(self):
        s.execute('drop table speaker_colors')
        b = s.create(plan())
        s.init()
        cast = json.loads((EXAMPLES / 'speaker_colors.json').read_text())
        self.assertEqual(s.speaker_colors(cast), cast)
        self.assertEqual(len(set(cast.values())), len(cast))
        custom = s.speaker_colors(['iris', 'new_role', 'rowan'])
        s.init()
        extended = s.speaker_colors([*reversed(cast), 'rowan', 'another', 'iris', 'new_role'])
        self.assertEqual(len(set(extended.values())), len(extended))
        self.assertEqual({k:extended[k] for k in custom}, custom)
        self.assertEqual(b, s.load(b['id']))

    def test_effect_rules_detect_actions_not_dialogue_props_or_comparisons(self):
        from audiobook_studio import effects
        def events(text, role='narrator'):
            clip = dict(text=text, role=role, id='001-01')
            return [item['name'] for item, _ in effects.events(1, clip)]

        self.assertEqual(events('He ignited his lightsaber.'), ['Lightsaber ignition'])
        self.assertEqual(events('The blast doors slid open.'), ['Door opening'])
        self.assertEqual(events('The ship entered hyperspace.'), ['Hyperspace jump'])
        self.assertEqual(events('Blaster bolts streaked overhead.'), ['Blaster fire'])
        self.assertEqual(events('Rain began falling through the trees.'), ['Rain'])
        self.assertEqual(events('A door slammed. Footsteps echoed.'), ['Door slam', 'Footsteps'])
        for line in ['He held his blaster.', 'The door did not open.', 'No footsteps echoed.',
                     'The toy shot upward with the speed of blaster fire.', 'The alarm never sounded.']:
            self.assertEqual(events(line), [], line)
        self.assertEqual(events('The door slammed.', 'iris'), [])

    def test_whole_book_effect_review_before_generation(self):
        book = plan()
        book['chapters']['1']['clips'][0]['text'] = 'The door slammed.'
        book['chapters']['2']['clips'][0]['text'] = 'Rain began falling.'
        b = s.create(book)
        tone(s.ROOT/'music/Rain.wav')
        tone(s.ROOT/'sound_effects/Train.wav')
        tone(s.ROOT/'sound_effects/Door_Slam_02.wav')
        scan = app.scan_effects(b['id'])
        self.assertEqual(scan['rev'], b['rev'])
        self.assertEqual(s.load(b['id']), b)
        door, rain = scan['suggestions']
        self.assertEqual((door['chapter'], rain['chapter']), (1, 2))
        self.assertNotEqual(door['id'], rain['id'])
        self.assertFalse(door['ready'])
        self.assertFalse(rain['asset'])
        self.assertEqual(len(scan['files']), 2)
        file = next(a for a in scan['files'] if a['id']==door['asset'])
        self.assertEqual(file['name'], 'Door_Slam_02.wav')
        def pick(event, **kw):
            return app.EffectReview(rev=s.load(b['id'])['rev'], id=event['id'],
                                    chapter=event['chapter'], clip=event['clip'], **kw)

        choice = pick(door, asset=file['id'], sha=file['sha'], shift=.15, gain=-20)
        with self.assertRaisesRegex(ValueError, 'narration'):
            app.review_effect(b['id'], 'preview', choice)
        with self.assertRaises(ValueError):
            app.review_effect(b['id'], 'reject', pick(dict(rain, id=door['id'])))
        app.review_effect(b['id'], 'accept', choice)
        with self.assertRaisesRegex(ValueError, 'changed'):
            app.review_effect(b['id'], 'accept', choice)
        with self.assertRaisesRegex(ValueError, 'already placed'):
            app.review_effect(b['id'], 'accept', pick(door, asset=file['id'], sha=file['sha']))
        app.review_effect(b['id'], 'reject', pick(rain))
        stored = s.load(b['id'])
        self.assertEqual(stored['chapters'], b['chapters'])
        cue, = stored['soundtrack']['1']
        self.assertEqual((cue['gain'],cue['shift'],cue['clip']), (-20,.15,door['clip']))
        self.assertEqual([x['state'] for x in app.scan_effects(b['id'])['suggestions']], ['placed','rejected'])
        app.review_effect(b['id'], 'restore', pick(rain))
        app.review_effect(b['id'], 'remove', pick(door))
        self.assertEqual([x['state'] for x in app.scan_effects(b['id'])['suggestions']], ['pending','pending'])
        tone(s.ROOT/'sound_effects/Door_Slam_02.wav', 2.1)
        with self.assertRaisesRegex(ValueError, 'changed'):
            app.review_effect(b['id'], 'accept', pick(door, asset=file['id'], sha=file['sha']))
        music = s.assets(b['id'], 'music')[0]
        with self.assertRaises(ValueError):
            app.review_effect(b['id'], 'accept', pick(rain, asset=music['id'], sha=file['sha']))

    def test_effect_preview_mixes_selected_line_without_saving(self):
        import io
        import numpy as np
        b, _ = imported()
        original = s.clips(b, 1)[0]
        # A new spoken line needs a new selected take.
        s.edit(b, 1, 'edit', dict(clip=original['id'], role='narrator', text='Then a door slammed.'))
        take = s.ROOT/'output/new.wav'
        tone(take, 1.4, 330)
        s.record(b, 1, original, s.vhash(b), take, {}, accepted=True)
        tone(s.ROOT/'sound_effects/DoorSlam01.wav', .5, 920)
        scan = app.scan_effects(b['id'])
        item, = scan['suggestions']
        self.assertTrue(item['ready'])
        self.assertGreater(item['shift'], 0)
        fx, = scan['files']
        choice = app.EffectReview(rev=b['rev'], id=item['id'], chapter=1, clip=original['id'],
                                  asset=fx['id'], sha=fx['sha'], shift=.25, duration=.5)
        before = s.load(b['id'])
        response = app.review_effect(b['id'], 'preview', choice)
        self.assertEqual(s.load(b['id']), before)
        with wave.open(io.BytesIO(response.body)) as w:
            self.assertEqual((w.getframerate(),w.getnchannels()), (48000,2))
            y = np.frombuffer(w.readframes(w.getnframes()), '<i2')[::2]
        def power(offset, hz):
            return abs(np.fft.rfft(y[offset:offset+4800])[hz//10])
        self.assertGreater(power(14400, 920), 10*power(0, 920))
        self.assertGreater(power(14400, 330), power(14400, 920))
        app.review_effect(b['id'], 'accept', choice)
        cue, = s.load(b['id'])['soundtrack']['1']
        # A manually placed equivalent must not be removed by suggestion review.
        app.save_audio(b['id'], 1, app.Score(rev=b['rev']+1,cues=[dict(cue,id='a'*16)]))
        placed, = app.scan_effects(b['id'])['suggestions']
        self.assertEqual((placed['anchor'], placed['shift']), (original['id'], .25))
        self.assertFalse(placed['own'])
        self.assertEqual(placed['state'], 'placed')
        with self.assertRaises(ValueError):
            app.review_effect(b['id'], 'remove', choice.model_copy(update={'rev': b['rev']+2}))

    def test_sound_mix(self):
        import numpy as np
        from audiobook_studio import soundtrack
        b, base = imported()
        approve_all(b)
        times=app.timeline('existing',1)
        self.assertEqual(len(times['markers']),5)
        self.assertTrue(times['peaks'])
        f=s.ROOT/'sound_effects/chime.wav'
        tone(f,.6,1530)
        bed=s.ROOT/'music/strings.wav'
        tone(bed,4,980)
        sounds=app.sounds('existing')['sounds']
        self.assertEqual(len(sounds),2)
        def cue(a,t,i,duck=False):
            return dict(id=str(i)*8,kind=a['kind'],name=a['name'],sha=a['sha'],asset=a['id'],
                       clip='002-01',shift=t,duration=2 if duck else .5,trim=.05,gain=-9,
                       fade_in=.03,fade_out=.08,muted=False,loop=duck,duck=duck)
        fx=cue(next(a for a in sounds if a['kind']=='sfx'),.125,1)
        music=cue(next(a for a in sounds if a['kind']=='music'),.0,2,True)
        def save(*args):
            return app.save_audio('existing',1,app.Score(rev=s.load('existing')['rev'],cues=args))
        save(fx,music)
        self.assertEqual(len(app.timeline('existing',1)['cues']),2)
        with self.assertRaises(ValueError):
            save(fx,fx)
        with self.assertRaises(ValueError):
            app.save_audio('existing',1,app.Score(rev=b['rev'],cues=[]))
        with self.assertRaises(ValueError):
            save(dict(fx,clip='missing'))
        b=s.load('existing')
        old=s.status(b,1)['1']
        s.edit(b,1,'gap',dict(clip='002-01',ms=493))
        times=app.timeline('existing',1)
        self.assertAlmostEqual(times['markers'][1]['start'],1.893)
        self.assertEqual([r['take'] for r in old],[r['take'] for r in s.status(b,1)['1']])
        save(fx,music)
        job=call(kind='master',chapters=[1,2],format='wav',dry=True)
        result=s.safe(s.assets('existing','master')[0]['path'])
        self.assertEqual(s.assets('existing','master')[0]['meta']['job'],job['id'])
        self.assertAlmostEqual(s.read(result.parent/'mix.json')['soundtrack'][0]['start'],2.018)
        def strength(t,hz):
            with wave.open(str(result)) as w:
                w.setpos(round(t*48000))
                samples=np.frombuffer(w.readframes(4800),dtype='<i2')[::2]
                return abs(np.fft.rfft(samples)[hz//10])/4800
        self.assertGreater(strength(2.14,1530),80)
        self.assertLess(strength(1.55,1530),15)
        self.assertLess(strength(2.9,1530),15)
        self.assertGreater(strength(2.14,980),50)
        self.assertGreater(strength(2.14,330),80)
        call(kind='preview',chapters=[1],start=2.12,length=1.4,music=music['asset'])
        call(kind='master',chapters=[1],format='mp3',placed=False)
        self.assertEqual(s.read(s.safe(s.assets('existing','master')[0]['path']).parent/'mix.json')['soundtrack'],[])
        save(dict(music,muted=True),fx)
        call(kind='preview',chapters=[1],start=1,length=3)
        tone(f,.5,450)
        with self.assertRaises(ValueError):
            save(fx)
        save(dict(fx,muted=True))
        with self.assertRaises(ValueError):
            save(dict(music,trim=5))

    def test_sound_loops_and_slice(self):
        import numpy as np
        from audiobook_studio import soundtrack as x
        data=np.linspace(-1,1,12000,dtype='f').reshape(-1,2)
        c=dict(loop=True,trim=.01,gain=-3,fade_in=.1,fade_out=.15)
        full=np.zeros((32000,2),'f')
        x.place(full,data,dict(c=c,onset=3000,end=29000))
        self.assertEqual(np.max(abs(full[:3000])),0)
        self.assertEqual(np.max(abs(full[29000:])),0)
        self.assertGreater(np.max(abs(full[24000:26000])),.2)
        part=np.zeros((16000,2),'f')
        x.place(part,data,dict(c=c,onset=-10000,end=16000))
        np.testing.assert_allclose(full[13000:29000],part)
        x.place(part,data,dict(c=c,onset=-10000,end=16000))
        np.testing.assert_allclose(full[13000:29000]*2,part)

    def test_shelf_and_health(self):
        folder=s.mkdir(s.ROOT/'books/02_Night')
        (folder/'script.json').write_text(s.dumps(plan()), encoding='utf8')
        items=app.library()['shelf']
        self.assertEqual(len(items),1)
        pid=app.import_folder(items[0]['key'])['id']
        self.assertFalse(app.library()['shelf'])
        b=s.load(pid)
        s.edit(b,1,'rule',dict(find='Jacen',replace='Jason'))
        self.assertIn(('Jacen','Jason'),app.dictionary())
        self.assertTrue(app.health(pid)['issues'])
        existing,_=imported()
        approve_all(existing)
        app.timeline('existing',1)
        self.assertGreater(app.health('existing')['cache'],0)
        app.clear_listening('existing')
        self.assertFalse(app.health('existing')['cache'])
        self.assertTrue(s.status(existing,1)['1'][0]['take'])

    def test_sound_title_anchor_and_restore(self):
        from audiobook_studio import soundtrack
        b,_=imported()
        approve_all(b)
        tone(s.ROOT/'sound_effects/door.wav',.35)
        sound=app.sounds('existing')['sounds'][0]
        cue=dict(id='11223344',asset=sound['id'],kind='sfx',sha=sound['sha'],name='Door',
            clip='001-01',shift=.13,duration=.33,trim=0,gain=-10,fade_in=0,
            fade_out=.01,muted=False,loop=False,duck=False)
        app.save_audio('existing',1,app.Score(rev=b['rev'],cues=[cue]))
        data=s.load('existing')
        idx={1:{'001-01':dict(start=24.50,end=26.5)}}
        event=soundtrack.schedule(data,{},idx,35,0)[0]
        self.assertEqual(event['onset'],round(24.63*48000))
        self.assertEqual(soundtrack.schedule(data,{},idx,1,25),[])
        self.assertEqual(soundtrack.schedule(data,{},idx,1,24.75)[0]['onset'],-5760)
        self.assertEqual(soundtrack.schedule(data,{}, {2:idx[1]},35,0),[])
        s.edit(data,1,'restore',dict(rev=b['rev']))
        self.assertNotIn('soundtrack',s.load('existing'))


    def test_working_folders(self):
        for name in s.FOLDERS:
            self.assertTrue((s.ROOT / name).is_dir())
        program = s.ROOT / 'scripts/example.py'
        program.write_text("raise SystemExit('Do not auto-run')")
        s.init()
        self.assertTrue(program.is_file())
        b = dict(title='../The Night Crossing')
        job = dict(kind='master', id=1)
        first = s.output_dir(b, job)
        self.assertEqual(first, s.ROOT / 'output/the_night_crossing/master-0001')
        self.assertNotEqual(first, s.output_dir(b, job))
        with patch.object(app.shutil,'which',return_value='/test/explorer.exe'), patch.object(app.subprocess,'Popen') as start:
            self.assertTrue(app.open_folder('scripts'))
            self.assertEqual(start.call_args.args[0], ['/test/explorer.exe', '.'])
            self.assertEqual(start.call_args.kwargs['cwd'], program.parent)

    def test_import_hash_reuse(self):
        b, base = imported()
        self.assertEqual(b['chapters'], plan()['chapters'])
        self.assertEqual(s.status(b, 2)['2'][0]['status'], 'verified')
        self.assertEqual(s.status(b, 1)['1'][1]['status'], 'review')
        count = len(s.query('select id from takes'))
        s.scan(b)
        self.assertEqual(len(s.query('select id from takes')), count)
        approve_all(b)
        before = (base / '001-01.wav').read_bytes()
        with patch.object(s.book, 'recognizer', side_effect=AssertionError):
            call(kind='render', chapters=[1, 2])
        self.assertEqual(before, (base / '001-01.wav').read_bytes())
        tone(base / '001-01.wav', 1.8)
        self.assertNotEqual(s.status(b, 2)['2'][0]['status'], 'verified')
        (base / '001-01.wav').write_bytes(before)
        sig = s.read(base / 'signature.json')
        sig['mode'] = 'embedding'
        s.book.save_json(base / 'signature.json', sig)
        self.assertNotEqual(s.status(b, 2)['2'][0]['status'], 'verified')

    def test_reuse_cast_preview_and_apply(self):
        source, _ = imported()
        approve_all(source)
        source = s.load(source['id'])
        source_snapshot = s.dumps(source)
        old_takes = s.query('select * from takes')
        old_approvals = s.query('select * from approvals')
        new_plan = plan()
        new_plan['chapters']['2']['clips'][1]['role'] = 'new_character'
        target = s.create(new_plan, 'Sequel')
        # A deliberate different assignment must not be replaced.
        target = s.edit(target, 1, 'cast', dict(role='iris', voice=source['cast']['rowan']))
        with TestClient(app.app, base_url='http://127.0.0.1:8765', headers={'x-studio': 'local'}) as c:
            path = '/api/books/' + target['id']
            preview = c.get(path + '/cast-matches', params={'source': source['id']}).json()
            self.assertEqual(preview['target_rev'], target['rev'])
            rows = {r['role']: r for r in preview['rows']}
            self.assertEqual({k: r['state'] for k,r in rows.items()},
                             dict(iris='assigned', narrator='match', new_character='unmatched', rowan='match'))
            self.assertEqual(rows['narrator']['clips'], 3)
            self.assertEqual(rows['narrator']['voice'], source['cast']['narrator'])
            def apply(roles, rev=target['rev'], source_rev=source['rev']):
                return c.post(path + '/edit', json=dict(rev=rev, chapter=1, op='reuse_cast',
                    data=dict(source=source['id'], source_rev=source_rev, roles=roles)))
            for roles in ([], ['narrator','iris'], ['narrator','new_character'], ['rowan','rowan']):
                self.assertFalse(apply(roles).is_success)
                self.assertEqual(s.load(target['id']),target)
            self.assertFalse(apply(['narrator'], source_rev=source['rev']-1).is_success)
            self.assertFalse(apply(['narrator'], rev=target['rev']-1).is_success)
            result = apply(['narrator'])
            self.assertTrue(result.is_success, result.text)
            saved = s.load(target['id'])
            self.assertEqual(saved['cast'],dict(iris=source['cast']['rowan'], narrator=source['cast']['narrator']))
            self.assertEqual(set(saved['assigned']), {'iris','narrator'})
            self.assertEqual(saved['rev'], target['rev']+1)
            self.assertTrue(c.get('/media/voice/'+saved['cast']['narrator']).is_success)
            self.assertFalse(apply(['rowan']).is_success)  # stale target revision
            self.assertEqual(s.edit(saved,1,'restore',dict(rev=target['rev']))['cast'],target['cast'])
        self.assertEqual(s.dumps(s.load(source['id'])),source_snapshot)
        self.assertEqual(s.query('select * from takes'),old_takes)
        self.assertEqual(s.query('select * from approvals'),old_approvals)

    def test_reuse_cast_missing_reference_and_self(self):
        source, _ = imported()
        target = s.create(plan(), 'Sequel')
        with self.assertRaises(ValueError):
            s.cast_matches(target,target)
        (s.ROOT / 'voices/iris/reference.wav').unlink()
        rows = {row['role']:row for row in s.cast_matches(target,source)}
        self.assertEqual(rows['iris']['state'],'unavailable')
        with self.assertRaises(ValueError):
            s.edit(target,1,'reuse_cast',dict(source=source['id'],source_rev=source['rev'],roles=['narrator','iris']))
        self.assertEqual(s.load(target['id'])['cast'],{})

    def test_series_pronunciation_preview_preserves_selected_takes(self):
        source, _ = imported()
        # Add two rules to the earlier book. Its plan changes but its old audio remains.
        source = s.edit(source, 1, 'rule', dict(find='fog', replace='fawg'))
        source = s.edit(source, 1, 'rule', dict(find='Nearly', replace='Near lee'))
        source = s.edit(source, 1, 'rule', dict(find='shore', replace='shor'))
        source = s.edit(source, 1, 'cast', dict(role='unknown_speaker_1', voice=source['cast']['iris']))
        target_plan = plan()
        target_plan['chapters']['2']['clips'][1]['role'] = 'unknown_speaker_1'
        target = s.create(target_plan, 'Sequel')
        target = s.edit(target, 1, 'cast', dict(role='narrator', voice=source['cast']['narrator']))
        # A conflicting target spelling cannot be overwritten.
        target = s.edit(target, 1, 'rule', dict(find='shore', replace='shoar'))
        selected = s.clips(target, 1)[0]
        take = s.ROOT / 'output' / 'selected.wav'
        tone(take)
        s.record(target, 1, selected, s.vhash(target), take, dict(heard=selected['text']), True)
        choice = s.status(target, 1)['1'][0]['take']
        self.assertIsNotNone(choice)
        before = take.read_bytes()
        preview = s.pronunciation_matches(target, source)
        self.assertEqual([row['state'] for row in preview], ['protected', 'match', 'conflict'])
        self.assertEqual(next(r['state'] for r in s.cast_matches(target, source) if r['role']=='unknown_speaker_1'), 'unmatched')
        snapshot = s.load(source['id'])
        with self.assertRaises(ValueError):
            s.edit(target,1,'reuse_cast',dict(source=source['id'],source_rev=source['rev'],roles=['rowan'],rules=[0]))
        target = s.load(target['id'])
        saved = s.edit(target,1,'reuse_cast',dict(source=source['id'],source_rev=source['rev'],roles=['rowan'],rules=[1]))
        self.assertEqual(s.clips(saved,1)[3]['text'], 'Near lee.')
        self.assertEqual(s.clips(saved,1)[3]['source'], 'Nearly.')
        self.assertEqual(s.status(saved,1)['1'][0]['take'], choice)
        self.assertEqual(take.read_bytes(), before)
        self.assertEqual(s.load(source['id']), snapshot)
        self.assertEqual(saved['cast']['rowan'], source['cast']['rowan'])

    def test_chatgpt_script_guide_example_matches_importer(self):
        prompt = (Path(__file__).resolve().parents[1] / 'frontend/src/scriptGuide.ts').read_text(encoding='utf-8')
        example = prompt.split('exact schema_version 1 format:', 1)[1].strip()
        example, _ = json.JSONDecoder().raw_decode(example)
        self.assertEqual(s.validate(example), example)
        b = s.create(example)
        self.assertEqual(s.roles(b), ['iris', 'narrator'])
        self.assertEqual(s.clips(b, 1)[0]['source'], 'Rain began to fall.')

    def test_reference_change_and_recovery(self):
        b, _ = imported()
        approve_all(b)
        f = s.ROOT / 'voices/iris/reference.txt'
        original = f.read_bytes()
        f.write_text('New text')
        self.assertIsNone(s.status(b, 1)['1'][1]['take'])
        self.assertTrue(s.status(b, 1)['1'][0]['take'])
        f.write_bytes(original)
        self.assertTrue(s.status(b, 1)['1'][1]['take'])
        tone(s.ROOT / 'voices/iris/reference.wav', 2)
        self.assertIsNone(s.status(b, 1)['1'][1]['take'])

    def test_narrator_a_and_tsv(self):
        legacy(s)
        items = plan()['chapters']['1']['clips']
        base = next((s.LEGACY / 'chapter_01').glob('sdpa-*'))
        legacy1 = s.mkdir(s.ROOT / 'output/narrator_only') / 'previous'
        base.rename(legacy1)
        x = items[1]
        audio = legacy1 / (x['id'] + '.wav')
        tone(audio)
        s.book.save_json(audio.with_suffix('.json'), dict(item=x, hash=s.book.digest(s.book.read_pcm(audio))))
        narrator_assembly(s.book, legacy1, items)
        b = s.scan(s.create(s.read(s.PLAN), legacy=True))
        self.assertTrue(all((x['take'] for x in s.status(b, 1)['1'])))
        self.assertEqual(len(s.assets('existing', 'assembly')[0]['meta']['markers']), 5)
        tone(legacy1 / 'Heirs_Chapter_01_Narrator_A.wav')
        with self.assertRaises(RuntimeError):
            s.pacing.legacy_chapter_one(s.ROOT, items)

    def test_adaptive_limits(self):
        xs = [dict(x, id=f'{i:03}-01') for i, x in enumerate([plan()['chapters']['1']['clips'][0]] * 8)]
        engine = Fake(1)
        saved = []
        worker.adaptive(engine, lambda f: xs[0]['text'], xs, 8, s.HOME, lambda **kw: None, lambda rows, paths, stats, last: saved.extend((x['item']['id'] for x in rows if not x['reason'])))
        self.assertEqual(saved, [x['id'] for x in xs])
        self.assertGreater(engine.closed, 1)
        self.assertEqual(list(map(len, engine.calls))[:4], [8, 4, 2, 1])

    def test_batch_partial_order_and_mismatch(self):
        xs = plan()['chapters']['2']['clips']
        engine = Fake()
        saved = []
        worker.adaptive(engine, lambda path: xs[0]['text'] if path.name.startswith('001') else 'unrelated', xs, 8, s.HOME, lambda **k: None, lambda rows, *a: saved.extend((x['item']['id'] for x in rows if not x['reason'])))
        self.assertEqual(saved, ['001-01'])
        self.assertEqual(engine.calls, [['002-01', '001-01'], ['002-01'], ['002-01'], ['002-01']])

        class Reversed(Fake):

            def run(self, job):
                k, v = super().run(job)
                v['rows'].reverse()
                return (k, v)
        with self.assertRaises(RuntimeError):
            worker.adaptive(Reversed(), None, xs, 8, s.HOME, lambda **k: None, None)

    def test_alias_and_silence(self):
        for txt, heard in [('Em Teedee went home', 'MTD went home'), ('Threepio, come here', '3PO come here'), ('Twenty creatures', '20 creatures')]:
            self.assertTrue(s.alias_ok({'text': txt}, heard, 1.4))
            self.assertFalse(s.alias_ok({'text': txt}, heard + ' yesterday', 1.4))
            self.assertFalse(s.alias_ok({'text': txt}, heard, 21))
        b, _ = imported()
        call(kind='render', chapters=[1], ids=['005-01'])
        self.assertEqual(mix.pcm(s.status(b, 1)['1'][-1]), bytes(7200))

    def test_immutable_approvals_and_replacement(self):
        b, _ = imported()
        approve_all(b)
        rows = s.status(b, 2)['2']
        before = [r['hash'] for r in rows]
        old = rows[1]['take']

        def hear(path):
            return 'The fog lifted.' if str(path).endswith('reference.wav') else 'The wind is blue.'
        with patch.object(worker, 'engine_for', return_value=Fake()), patch.object(s.book, 'recognizer', return_value=hear):
            job = call(kind='render', chapters=[2], ids=['002-01'])
        self.assertEqual(job['state'], 'review')
        self.assertEqual(s.status(b, 2)['2'][1]['take'], old)
        take = app.takes('existing', 2, '002-01')[0]['id']
        s.approval(b, 2, take)
        self.assertEqual(s.status(b, 2)['2'][1]['take'], take)
        self.assertEqual(s.status(b, 2)['2'][0]['hash'], before[0])
        self.assertEqual(len(s.query('select * from approvals')), 3)
        s.edit(b, 2, 'edit', dict(clip='002-01', text='Different.', role='iris'))
        with self.assertRaises(ValueError):
            s.approval(b, 2, take)
        self.assertIsNone(s.status(b, 2)['2'][1]['take'])
        self.assertEqual(s.status(b, 2)['2'][0]['hash'], before[0])

    def test_edit_restore_and_second_book(self):
        b = s.create(plan())
        xs = s.clips(b, 1)
        source = xs[0]['source']
        prev = b['rev']
        s.edit(b, 1, 'split', dict(clip='001-01', source=3, text=3))
        self.assertEqual(xs[0]['source'] + ' ' + xs[1]['source'], source)
        s.edit(b, 1, 'merge', dict(clip='001-01'))
        self.assertEqual(xs[0]['source'], source)
        s.edit(b, 1, 'rule', dict(find='fog', replace='fawg'))
        self.assertIn('fawg', xs[0]['text'])
        self.assertEqual(xs[0]['source'], source)
        s.edit(b, 1, 'restore', dict(rev=prev))
        self.assertEqual(s.clips(b, 1), plan()['chapters']['1']['clips'])
        s.edit(b, 1, 'append', dict(text='A new chapter.'))
        self.assertEqual(len(b['chapters']), 3)
        self.assertTrue(s.status(b, 3)['3'][0]['inferred'])

    def test_epub_order(self):
        p = s.ROOT / 'test.epub'
        with zipfile.ZipFile(p, 'w') as z:
            z.writestr('META-INF/container.xml', '<container><rootfile full-path="OPS/book.opf"/></container>')
            z.writestr('OPS/book.opf', '<package><title>Skies</title><manifest><item id="a" href="a.xhtml"/><item id="b" href="b.xhtml"/></manifest><spine><itemref idref="b"/><itemref idref="a"/></spine></package>')
            z.writestr('OPS/a.xhtml', '<html><body><p>End.</p></body></html>')
            z.writestr('OPS/b.xhtml', '<html><head><title>Hidden</title></head><body><p>Once <i>upon</i> a time.</p><p>And again.</p></body></html>')
        b = s.create(s.epub(p), inferred=True)
        self.assertEqual([x['source'] for x in s.clips(b, 1)], ['Once upon a time.', 'And again.'])
        self.assertEqual(s.clips(b, 2)[0]['source'], 'End.')

    def test_pacing(self):
        b = s.create(plan())
        for rows, expected in [([('iris', 'Oh—', 1), ('rowan', 'What?', 2)], 50), ([('iris', 'Hi.', 1), ('narrator', 'she said.', 1)], 75), ([('iris', 'Hi.', 1), ('narrator', 'she said.', 1), ('iris', 'Hello.', 1)], 75), ([('iris', 'Hi?', 1), ('narrator', 'she said.', 1), ('rowan', 'Hello.', 2)], 250), ([('iris', 'Hi.', 1), ('rowan', 'Hello.', 2)], 200), ([('iris', 'Hi?', 1), ('rowan', 'Hello.', 2)], 250), ([('narrator', 'Hi', 1), ('narrator', 'there', 1)], 55), ([('narrator', 'Hi.', 1), ('narrator', 'Next.', 1)], 150), ([('narrator', 'Hi.', 1), ('narrator', 'Next.', 2)], 250)]:
            xs = [dict(id=str(i), role=r, text=t, par=p) for i, (r, t, p) in enumerate(rows)]
            self.assertEqual(s.transition(b, 1, xs, len(xs) - 1)[0], expected)

    def test_assembly_and_master(self):
        b, _ = imported()
        with self.assertRaises(ValueError):
            mix.checkrows(s.status(b, 1)['1'])
        approve_all(b)
        s.edit(b, 1, 'gap', dict(clip='002-01', ms=333))
        call(kind='assemble', chapters=[1, 2])
        for a in s.assets('existing', 'assembly'):
            raw = s.book.read_pcm(s.safe(a['path']))
            for m, x in zip(a['meta']['markers'], s.status(b, a['meta']['ch'])[str(a['meta']['ch'])], strict=True):
                data = mix.pcm(x)
                start = m['sample'] * 2
                self.assertEqual(raw[start:start + len(data)], data)
                if a['meta']['ch'] == 1 and x['id'] == '002-01':
                    self.assertEqual(m['ms'], 333)
        first = s.ROOT / 'one.wav'
        second = s.ROOT / 'two.wav'
        tone(first, 4)
        tone(second, 3, 550)
        music = s.asset('existing', 'music', first)
        action = s.asset('existing', 'music', second)
        f = s.ROOT / 'cues.json'
        f.write_text(json.dumps(dict(cues=[dict(start=dict(chapter=1, clip='002-01'), end=dict(chapter=2, clip='001-01'))])))
        cues = s.asset('existing', 'cues', f)
        call(kind='preview', chapters=[1], music=music, action=action, cues=cues, length=3, start=1, offset=0.3)
        call(kind='master', chapters=[1, 2], music=music, action=action, cues=cues, dry=True)
        path = s.safe(s.assets('existing', 'master')[0]['path'])
        info = json.loads(s.run('ffprobe', '-v', 'error', '-show_chapters', '-of', 'json', path))
        self.assertEqual([x['tags']['title'] for x in info['chapters']], ['Chapter 1', 'Chapter 2'])
        self.assertTrue(s.run('ffmpeg', '-v', 'error', '-i', path, '-f', 's16le', '-'))
        for ext in ['mp3', 'wav']:
            call(kind='master', chapters=[2], format=ext)

    def test_queue_resume_cancel_and_restart(self):
        b, _ = imported()
        i = app.enqueue('existing', app.Job(kind='render', chapters=[2]))['id']
        self.assertEqual(app.control(i, 'pause')['state'], 'paused')
        self.assertEqual(app.control(i, 'resume')['state'], 'queued')
        self.assertEqual(app.control(i, 'cancel')['state'], 'cancelled')
        s.execute("update jobs set state='running' where id=?", i)
        app.recover()
        self.assertEqual(app.jobs()[0]['state'], 'interrupted')
        self.assertEqual(app.control(i, 'resume')['state'], 'queued')
        s.execute("update jobs set state='running' where id=?", i)
        with patch.object(worker, 'run_job', side_effect=lambda j, b, o, c, st: (app.control(i, 'pause'), c())):
            worker.main(i)
        self.assertEqual(app.jobs()[0]['state'], 'paused')

    def test_paths(self):
        with self.assertRaises(ValueError):
            s.safe('../outside')
        bad = plan()
        bad['chapters']['1']['clips'][0]['id'] = '../foobar'
        with self.assertRaises(ValueError):
            s.create(bad)
        with self.assertRaises(ValueError):
            app.Job(kind='shell')

    def test_http(self):
        legacy(s)
        with TestClient(app.app, base_url='http://127.0.0.1:8765', headers={'x-studio': 'local'}) as c:
            self.assertEqual(c.post('/api/existing', headers={'origin': 'http://evil.invalid'}).status_code, 403)
            self.assertTrue(c.post('/api/existing').is_success)

            def wait():
                for _ in range(120):
                    j = c.get('/api/jobs').json()[0]
                    if j['state'] not in app.ACTIVE:
                        break
                    time.sleep(0.15)
                self.assertEqual(j['state'], 'complete', j)
            wait()
            self.assertEqual(c.get('/api/books/existing').json()['chapters'][0]['bad'], 1)
            t = c.get('/api/books/existing/takes/1/002-01').json()[0]
            self.assertTrue(c.post('/api/books/existing/approve', json=dict(chapter=1, take=t['id'])).is_success)
            self.assertTrue(c.post('/api/books/existing/jobs', json=dict(kind='assemble', chapters=[1])).is_success)
            wait()
            a = c.get('/api/books/existing').json()['assets'][0]
            self.assertTrue(a['path'].startswith('output/the_night_crossing/chapters-'))
            data = c.get('/api/assets/'+a['id']).json()
            self.assertEqual(set(data['colors']), {'narrator','iris','rowan'})
            self.assertEqual(c.post('/api/folders/other').status_code, 422)
            self.assertEqual(c.get('/media/asset/' + a['id'], headers={'Range': 'bytes=3-30'}).status_code, 206)
            self.assertTrue(c.post('/api/import', files={'file': ('book.json', s.dumps(plan()))}).is_success)
            self.assertTrue(c.post('/api/import', data={'text': 'One paragraph.'}).is_success)
            self.assertEqual(len(c.get('/api/library').json()['books']), 3)
            buf = (s.ROOT / 'voices/iris/reference.wav').read_bytes()
            r = c.post('/api/voice', data=dict(name='Test', script='Hello.'), files={'file': ('v.wav', buf)})
            self.assertTrue(r.is_success, r.text)
            vid = r.json()
            self.assertTrue(s.rel(s.voice(vid)[0]).startswith('voices/test/ref-'))
            self.assertTrue(c.get('/api/voices/' + vid + '/export').is_success)
            self.assertTrue(c.post('/api/books/existing/upload/music', files={'file': ('f.wav', buf)}).is_success)

    def test_override_and_saved_heading(self):
        b, base = imported()
        meta = base / '001-01.json'
        md = s.read(meta)
        md.update(spoken_text_override=True, tts_text='The medical kit.')
        s.book.save_json(meta, md)
        old = s.clips(b, 2)[0]['source']
        headers = [dict(par=i, id=f'chapter-{i:02d}', text=f'Chapter {i}', role='narrator', source='', gap=0.5) for i in (1, 2)]
        sig = dict(model=s.book.MODEL, attention='sdpa', mode='original', narrator=s.vhash(b)['narrator'], items=headers, generation='native-batch-original-v1')
        key = s.book.digest(json.dumps(sig, sort_keys=True).encode())[:16]
        folder = s.mkdir(s.LEGACY / 'chapter_announcements' / key)
        s.book.save_json(folder / 'signature.json', sig)
        for x in headers:
            f = folder / (x['id'] + '.wav')
            tone(f, 0.75)
            s.book.save_json(f.with_suffix('.json'), dict(item=x, hash=s.book.digest(s.book.read_pcm(f))))
        b = s.scan(b)
        self.assertEqual(s.clips(b, 2)[0]['text'], 'The medical kit.')
        self.assertEqual(s.clips(b, 2)[0]['source'], old)
        self.assertTrue(s.status(b, 2)['2'][0]['take'])
        approve_all(b)
        call(kind='master', chapters=[1, 2], gap=0.5, headings=True, dry=True)
        dry = s.book.read_pcm(s.safe(s.assets('existing', 'dry')[0]['path']))
        self.assertTrue(dry.startswith(s.book.read_pcm(folder / 'chapter-01.wav') + bytes(24000)))

    def test_job_progress_pause_and_continuation(self):
        b, _ = imported()
        i = app.enqueue('existing', app.Job(kind='render', chapters=[1, 2], batch=8))['id']
        s.execute("update jobs set state='running' where id=?", i)
        engine = Fake()

        def hear(path):
            if str(path).endswith('reference.wav'):
                return 'The fog lifted.'
            if '/1/takes/' in Path(path).as_posix():
                app.control(i, 'pause')
                return 'Are we there?'
            return 'Look!'
        with patch.object(worker, 'engine_for', return_value=engine), patch.object(s.book, 'recognizer', return_value=hear):
            worker.main(i)
            self.assertEqual(app.jobs()[0]['state'], 'paused')
            self.assertEqual(app.jobs()[0]['stats']['accepted'], 1)
            app.control(i, 'resume')
            s.execute("update jobs set state='running' where id=?", i)
            worker.main(i)
        self.assertEqual(app.jobs()[0]['state'], 'complete')
        self.assertEqual(len(engine.calls), 2)
        self.assertEqual(app.jobs()[0]['stats']['accepted'], 2)
        self.assertTrue(all((x['take'] for rows in s.status(b).values() for x in rows)))

    def test_voice_design_clone_with_mock_engine(self):
        b, _ = imported()

        class Samples:

            def __init__(self, *a, **kw):
                pass

            def close(self):
                pass

            def run(self, job):
                tone(Path(job[3]), 1.2)
                return ('ok', 1.2)
        with patch.object(s.book, 'Engine', Samples), patch.object(s.book, 'recognizer', return_value=lambda f: 'We are ready.'):
            call(kind='design', name='Trial', text='We are ready.', prompt='A calm speaker', count=3)
            options = [v for v in s.voices() if v['name'] == 'Trial']
            self.assertEqual(sorted((v['meta']['option'] for v in options)), list('ABC'))
            self.assertTrue(all(v['path'].startswith('voices/trial/design-') for v in options))
            original = b['cast']['narrator']
            call(kind='clone', text='We are ready.', voice=options[0]['id'])
        self.assertEqual(len(s.assets('existing', 'clone')), 1)
        s.edit(b, 1, 'cast', dict(role='narrator', voice=options[0]['id']))
        self.assertTrue(s.voice(original))
        self.assertFalse(s.status(b, 1)['1'][0]['take'])

    def test_cover_and_one_shot(self):
        b, _ = imported()
        approve_all(b)
        art = s.ROOT / 'art.jpg'
        s.run('ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=teal:s=128x128', '-frames:v', '1', art)
        music = s.ROOT / 'track.wav'
        tone(music, 2)
        b.update(cover=s.asset('existing', 'cover', art), author='Test Author')
        s.save(b, 'Metadata')
        call(kind='master', chapters=[1], music=s.asset('existing', 'music', music), loop=False)
        path = s.safe(s.assets('existing', 'master')[0]['path'])
        info = json.loads(s.run('ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', path))
        self.assertTrue(any((x['disposition']['attached_pic'] for x in info['streams'])))
        self.assertEqual(info['format']['tags']['artist'], 'Test Author')
if __name__ == '__main__':
    unittest.main()
