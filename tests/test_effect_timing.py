"""Optional word timing uses synthetic takes only; no model or GPU required."""
import unittest
from pathlib import Path
from tests.test_studio import setup, app, s, tone, plan, Fake
from audiobook_studio import effects
from audiobook_studio.engine import batch, speech


class WordTimingCases(unittest.TestCase):
    def setUp(self):
        setup()

    def test_word_timestamps_remove_short_clip_padding_and_validate(self):
        chunks = [
            {'text':'padding', 'timestamp':(0,.1)},
            {'text':' A', 'timestamp':(.3,.4)},
            {'text':' door', 'timestamp':(.5,.9)},
            {'text':' slammed','timestamp':(1.,2.)},
            {'text':'?', 'timestamp':(None,None)},
        ]
        words = speech.word_times(chunks, 1.4, .2)
        self.assertEqual(words, [
            dict(word='A', start=.1, end=.2),
            dict(word='door', start=.3, end=.7),
            dict(word='slammed', start=.8, end=1.4),
        ])

    def test_evaluate_records_optional_timing_without_changing_verification(self):
        item=dict(text='A door slammed.', id='001-01', role='narrator')
        path=s.ROOT/'generated.wav'
        words=[dict(word='A',start=.05,end=.13),dict(word='door',start=.35,end=.6),
               dict(word='slammed',start=.9,end=1.2)]
        def hear(_):
            return item['text']
        hear.with_word_times = lambda _: (item['text'], words)
        rows, stats = batch.evaluate(Fake(), [item], [path], hear, 60)
        self.assertEqual(rows[0]['heard'], item['text'])
        self.assertEqual(rows[0]['reason'], '')
        self.assertEqual(rows[0]['word_times'], words)
        del hear.with_word_times
        rows, _ = batch.evaluate(Fake(), [item], [path], hear, 60)
        self.assertEqual(rows[0]['word_times'], [])
        self.assertEqual(rows[0]['reason'], '')

    def test_alignment_prefers_exact_phrase_and_refuses_bad_transcript(self):
        event, _ = next(effects.events(1, dict(text='Then a door slammed.',role='narrator',id='001-01')))
        words = [dict(word=w,start=i/4,end=(i+1)/4)
                 for i,w in enumerate(['Then','a','door','slammed.'])]
        self.assertEqual(effects.align_phrase(event,words,2.),.5)
        words[2]['word']='floor'
        self.assertIsNone(effects.align_phrase(event,words,2.))
        self.assertIsNone(effects.align_phrase(event,[{}],2.))

    def test_existing_cues_preserved_and_realign_only_by_explicit_selected_take(self):
        source=plan()
        source['chapters']['1']['clips'][0]['text']='Then a door slammed.'
        b=s.create(source)
        clip=s.clips(b,1)[0]
        tone(s.ROOT/'sound_effects/DoorSlam01.wav',.5)
        scan=app.scan_effects(b['id'])
        event,=scan['suggestions']
        fx,=scan['files']
        def choice(**kw):
            return app.EffectReview(rev=s.load(b['id'])['rev'], id=event['id'],
                chapter=1,clip=clip['id'],asset=fx['id'],sha=fx['sha'], **kw)
        self.assertEqual(event['timing'],'unavailable')
        app.review_effect(b['id'],'accept',choice(shift=.15,gain=-20,duration=.5))
        b=s.load(b['id'])
        path=s.ROOT/'first.wav'; tone(path,1.4)
        words=[dict(word='Then',start=.01,end=.1),dict(word='a',start=.12,end=.2),
               dict(word='door',start=.7,end=.8),dict(word='slammed',start=.9,end=1.2)]
        take=s.record(b,1,clip,s.vhash(b),path,dict(word_times=words),accepted=True)
        placed,=app.scan_effects(b['id'])['suggestions']
        self.assertEqual((placed['timing'],placed['shift'],placed['suggested_shift']),('whisper',.15,.7))
        self.assertEqual(s.load(b['id'])['soundtrack']['1'][0]['shift'],.15)
        with self.assertRaisesRegex(ValueError, 'changed'):
            app.review_effect(b['id'],'realign',choice(take=take+1))
        app.review_effect(b['id'],'realign',choice(take=take))
        updated,=s.load(b['id'])['soundtrack']['1']
        self.assertEqual((updated['shift'],updated['gain'],updated['duration']),(.7,-20,.5))
        # A newer selected take does not silently move the cue; one with no
        # timestamps cannot be explicitly realigned.
        path=s.ROOT/'second.wav'; tone(path,1.2)
        take2=s.record(s.load(b['id']),1,clip,s.vhash(b),path,{},accepted=True)
        event2,=app.scan_effects(b['id'])['suggestions']
        self.assertEqual((event2['timing'],event2['shift']),('estimated',.7))
        self.assertNotIn('suggested_shift',event2)
        with self.assertRaisesRegex(ValueError, 'timing changed'):
            app.review_effect(b['id'],'realign',choice(take=take2))
        app.review_effect(b['id'],'remove',choice())
        event3,=app.scan_effects(b['id'])['suggestions']
        self.assertEqual(event3['timing'],'estimated')
        self.assertGreater(event3['shift'],0)


if __name__=='__main__':
    unittest.main()
