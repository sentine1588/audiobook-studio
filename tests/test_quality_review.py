"""Quality queue: synthetic projects and existing verified takes only."""
import unittest
from unittest.mock import patch
from tests.test_studio import app, s, worker, setup, imported, approve_all, Fake, call
from tests.fixtures import plan


class QualityReview(unittest.TestCase):
    def setUp(self):
        setup()

    def test_queue_distinguishes_duplicate_clip_ids_across_chapters(self):
        b, _ = imported()
        before = s.query('select * from choices')
        items = app.quality_review(b['id'])['issues']
        self.assertEqual([(x['chapter'], x['clip']) for x in items], [(1, '002-01'), (2, '002-01')])
        self.assertEqual(s.query('select * from choices'), before)
        take = app.takes(b['id'], 1, '002-01')[0]['id']
        s.approval(s.load(b['id']), 1, take)
        self.assertEqual(app.quality_review(b['id'])['issues'], items[1:])
        self.assertEqual(s.status(b, 2)['2'][1]['status'], 'review')

    def test_flag_and_speaker_checks_but_no_unstarted_clip(self):
        b = s.create(plan())
        self.assertEqual(app.quality_review(b['id'])['issues'], [])
        b = s.edit(b, 1, 'flag', dict(clip='001-01', note='Listen again'))
        self.assertEqual(app.quality_review(b['id'])['issues'], [dict(chapter=1, clip='001-01', reasons=['Flagged'])])
        other = s.create(plan(), inferred=True)
        self.assertEqual(len(app.quality_review(other['id'])['issues']), 7)
        s.edit(other, 1, 'review', {})
        self.assertEqual([x['chapter'] for x in app.quality_review(other['id'])['issues']], [2, 2])

    def test_failed_replacement_preserves_chosen_take(self):
        b, _ = imported()
        approve_all(b)
        old = s.status(b, 2)['2'][1]['take']
        def hear(path):
            return 'The fog lifted.' if str(path).endswith('reference.wav') else 'The wind is blue.'
        with patch.object(worker, 'engine_for', return_value=Fake()), patch.object(s.book, 'recognizer', return_value=hear):
            call(kind='render', chapters=[2], ids=['002-01'])
        self.assertEqual(s.status(b, 2)['2'][1]['take'], old)
        self.assertEqual(app.quality_review(b['id'])['issues'], [dict(chapter=2, clip='002-01', reasons=['Replacement failed'])])
        s.approval(s.load(b['id']), 2, old)
        self.assertEqual(app.quality_review(b['id'])['issues'], [])
        self.assertEqual(s.status(b, 2)['2'][1]['take'], old)
