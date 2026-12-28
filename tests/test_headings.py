"""Synthetic generation and mastering tests for independent chapter announcements."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_studio import setup, Fake
from tests.fixtures import plan, tone
from audiobook_studio import app, headings, store as s, worker


def project():
    b = s.create(plan())
    for role in s.roles(b):
        path = s.ROOT / 'voices' / role / 'reference.wav'
        tone(path, 1.5)
        vid = s.addvoice(role, path, 'The fog lifted.')
        s.edit(s.load(b['id']), 1, 'cast', dict(role=role, voice=vid))
    b = s.load(b['id'])
    vh = s.vhash(b)
    for n in map(int, b['chapters']):
        for item in s.clips(b, n):
            path = s.ROOT / 'story' / str(n) / (item['id']+'.wav')
            tone(path, 0.75)
            s.record(b, n, item, vh, path, dict(item=item, heard=item['text']), True)
    return b


def job(b, **kwargs):
    i = app.enqueue(b['id'], app.Job(**kwargs))['id']
    s.execute("update jobs set state='running' where id=?", i)
    worker.main(i)
    return app.jobs()[0]


class AnnouncementTests(unittest.TestCase):
    def setUp(self):
        setup()

    def test_number_verification_rejects_another_chapter_or_extra_words(self):
        self.assertTrue(headings.verified(22, 'Chapter 22.', 1.3))
        self.assertTrue(headings.verified(22, 'Chapter twenty-two.', 1.3))
        self.assertTrue(headings.verified(132, 'Chapter one hundred and thirty-two.', 2.1))
        self.assertFalse(headings.verified(22, 'Chapter 23.', 1.3))
        self.assertFalse(headings.verified(22, 'Chapter two.', 1.3))
        self.assertFalse(headings.verified(22, 'Chapter twenty-two begins.', 1.3))
        self.assertFalse(headings.verified(22, 'Chapter 22.', 0.01))

    def test_generate_reuse_preview_and_export_without_changing_story_takes(self):
        b = project()
        pid = b['id']
        before = s.query('select * from choices where p=?', pid)

        with self.assertRaisesRegex(ValueError, r'chapter\(s\) 1, 2'):
            app.enqueue(pid, app.Job(kind='master', chapters=[1,2], headings=True))

        engine = Fake()
        def hear(f):
            name = Path(f).name
            if name == 'reference.wav':
                return 'The fog lifted.'
            return 'Chapter 1.' if name.startswith('chapter-01') else 'Chapter two.'

        with patch.object(worker, 'engine_for', return_value=engine), patch.object(s.book, 'recognizer', return_value=hear):
            first = job(b, kind='headings', chapters=[1])
            self.assertEqual(first['state'], 'complete', first['error'])
            self.assertEqual(set(headings.ready(b)), {1})
            second = job(b, kind='headings', chapters=[1,2])
            self.assertEqual(second['state'], 'complete', second['error'])
            self.assertEqual(set(headings.ready(b)), {1,2})
            self.assertEqual(engine.calls, [['chapter-01'], ['chapter-02']])
            self.assertEqual(s.query('select * from choices where p=?', pid), before)
        summary = app.dashboard(pid)
        self.assertEqual(set(summary['chapterHeadings']['ready']), {1,2})

        result = job(b, kind='master', chapters=[1,2], headings=True, dry=True)
        self.assertEqual(result['state'], 'complete', result['error'])
        self.assertEqual(result['opts']['gap'], .5)
        assets = s.assets(pid,'dry')
        dry = s.book.read_pcm(s.safe(assets[0]['path']))
        ready = headings.ready(b)
        h1, h2 = [s.book.read_pcm(s.safe(ready[n]['path'])) for n in (1,2)]
        self.assertTrue(dry.startswith(h1 + bytes(s.RATE)))
        # Chapter 2 starts at the spoken announcement, after a half-second gap.
        master = s.safe(s.assets(pid,'master')[0]['path'])
        meta = json.loads((master.parent/'mix.json').read_text())
        start2 = meta['markers'][1][1]
        self.assertEqual(dry[(start2 - s.RATE//2)*2:(start2+s.RATE//2)*2],
                         bytes(s.RATE)+h2[:s.RATE])
        self.assertEqual(s.query('select * from choices where p=?', pid), before)

        # A changed narrator invalidates only the matching-heading option.
        path = s.ROOT / 'voices' / 'another' / 'reference.wav'
        tone(path, 1.5, 410)
        vid = s.addvoice('Another', path, 'The fog lifted.')
        b = s.edit(b, 1, 'cast', dict(role='narrator', voice=vid))
        b = s.load(pid)
        self.assertFalse(headings.ready(b))
        with self.assertRaisesRegex(ValueError,'missing or stale'):
            app.enqueue(pid, app.Job(kind='master', chapters=[1], headings=True))
        no_heading = app.enqueue(pid, app.Job(kind='master', chapters=[1], headings=False))
        self.assertIsInstance(no_heading['id'], int)
        self.assertEqual(len(s.assets(pid,'heading')),2)

    def test_wrong_number_never_saved_and_corruption_invalidates_heading(self):
        b = project()
        with patch.object(worker, 'engine_for', return_value=Fake()), patch.object(s.book, 'recognizer', return_value=lambda f: 'The fog lifted.' if Path(f).name=='reference.wav' else 'Chapter 9.'):
            result = job(b, kind='headings', chapters=[1])
            self.assertEqual(result['state'], 'review')
            self.assertEqual(result['stats']['failed'],1)
            self.assertFalse(headings.ready(b))
        with patch.object(worker, 'engine_for', return_value=Fake()), patch.object(s.book, 'recognizer', return_value=lambda f: 'The fog lifted.' if Path(f).name=='reference.wav' else 'Chapter 1.'):
            result = job(b, kind='headings', chapters=[1])
            self.assertEqual(result['state'], 'complete', result['error'])
        a = headings.ready(b)[1]
        tone(s.safe(a['path']), 0.5, 500)
        self.assertFalse(headings.ready(b))

if __name__ == '__main__':
    unittest.main()
