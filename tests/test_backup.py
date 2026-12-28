"""Portable tests for full-library backup and copy-only recovery."""
import contextlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from tests.test_studio import app, approve_all, call, imported, s, setup
from audiobook_studio import backup
from fastapi.testclient import TestClient


class BackupTests(unittest.TestCase):
    def setUp(self):
        setup()
        self.backups = tempfile.TemporaryDirectory()
        self.addCleanup(self.backups.cleanup)
        self.p = patch.object(backup, 'backup_dir', return_value=Path(self.backups.name))
        self.p.start()
        self.addCleanup(self.p.stop)

    def test_backup_restores_index_voices_choices_and_master_without_touching_source(self):
        b, _ = imported()
        approve_all(b)
        call(kind='master', chapters=[1, 2])
        b = s.load(b['id'])
        master = s.assets(b['id'], 'master')[0]
        take = s.status(b, 1)['1'][1]
        original_rows = {table: s.query('select * from ' + table) for table in
                         ('projects', 'voices', 'takes', 'choices', 'assets', 'history')}
        with TestClient(app.app, base_url='http://127.0.0.1:8765',
                        headers={'x-studio': 'local'}) as c:
            result = c.post('/api/backups')
            self.assertEqual(result.status_code, 200, result.text)
            snap = result.json()
            self.assertGreater(snap['count'], 2)
            self.assertEqual(c.get('/api/backups').json()['backups'][0]['id'], snap['id'])
            self.assertEqual(c.post('/api/backups/restore', json={'id': snap['id']}).status_code, 400)
            # A subsequent edit is not rolled back by restoring a copy.
            s.edit(b, 1, 'gap', dict(clip='002-01', ms=333))
            before = s.load(b['id'])['rev']
            result = c.post('/api/backups/restore', json={'id': snap['id'], 'confirm': True})
            self.assertEqual(result.status_code, 200, result.text)
            restored = Path(result.json()['path'])
            self.addCleanup(shutil.rmtree, restored)
            self.assertNotEqual(restored, s.ROOT)
            self.assertEqual(s.load(b['id'])['rev'], before)
            self.assertEqual(backup.file_hash(restored / master['path']), backup.file_hash(s.ROOT / master['path']))
            self.assertEqual(backup.file_hash(restored / take['path']), backup.file_hash(s.ROOT / take['path']))
            with contextlib.closing(sqlite3.connect(restored / backup.DB)) as db:
                db.row_factory = sqlite3.Row
                for table, expected in original_rows.items():
                    self.assertEqual([dict(x) for x in db.execute('select * from ' + table)], expected)
            # Restore is repeatable and never replaces an earlier restore.
            second = c.post('/api/backups/restore', json={'id': snap['id'], 'confirm': True}).json()
            self.assertNotEqual(second['path'], str(restored))
            self.addCleanup(shutil.rmtree, Path(second['path']))

    def test_active_jobs_corruption_and_traversal_are_rejected(self):
        imported()
        s.execute("insert into jobs(p,rev,kind,state,opts,stats,created,error) values('existing',1,'render','queued','{}','{}',1,'')")
        with self.assertRaisesRegex(ValueError, 'active jobs'):
            backup.create()
        self.assertFalse(list(Path(self.backups.name).iterdir()))
        s.execute("update jobs set state='cancelled'")
        snap = backup.create()
        path = Path(snap['path'])
        m = json.loads((path / backup.MANIFEST).read_text())
        target = path / 'library' / next(key for key in m['files'] if key.endswith('.wav'))
        target.write_bytes(b'corrupted')
        with self.assertRaisesRegex(ValueError, 'failed verification'):
            backup.restore(snap['id'])
        with self.assertRaisesRegex(ValueError, 'Invalid backup ID'):
            backup.restore('../unsafe')
        self.assertFalse(backup.busy.is_set())
        self.assertTrue((s.ROOT / target.relative_to(path / 'library')).is_file())
