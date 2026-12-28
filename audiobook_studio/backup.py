"""Verified, independent library snapshots. Live libraries are never replaced."""
import contextlib
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import sqlite3
import stat
import threading
import time
import uuid

from . import store as s

busy = threading.Event()
DB = '.audiobook-studio/index.sqlite'
MANIFEST = 'manifest.json'
# SQLite's online backup captures WAL contents; these live handles are not data.
TRANSIENT = {
    DB, DB + '-wal', DB + '-shm', DB + '-journal',
    '.audiobook-studio/server.lock', '.audiobook-studio/gpu.lock',
}


def linked(path):
    return path.is_symlink() or getattr(path, 'is_junction', lambda: False)()


def backup_dir():
    folder = s.ROOT.with_name(s.ROOT.name + '-backups')
    if linked(folder):
        raise ValueError('The backup directory cannot be a link or junction.')
    return folder


def inventory(root, *, live=False):
    """Enumerate only regular files; do not follow symlinks or junctions."""
    if linked(root) or not root.is_dir():
        raise ValueError('Choose a regular directory, not a link.')
    files, dirs = {}, set()
    def fail(error):
        raise error
    for parent, names, leaves in os.walk(root, followlinks=False, onerror=fail):
        parent = Path(parent)
        for name in names:
            p = parent / name
            if linked(p):
                raise ValueError('Move linked folders out of the library before backup: ' + str(p))
            dirs.add(p.relative_to(root).as_posix())
        for name in leaves:
            p = parent / name
            key = p.relative_to(root).as_posix()
            if live and key in TRANSIENT:
                continue
            if linked(p) or not stat.S_ISREG(p.stat().st_mode):
                raise ValueError('Only regular files can be backed up: ' + str(p))
            files[key] = p
    return files, dirs


def fingerprint(path):
    st = path.stat()
    return (st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino)


def copy_checked(source, destination):
    before = fingerprint(source)
    digest = hashlib.sha256()
    with source.open('rb') as stream, destination.open('xb') as out:
        while block := stream.read(1024 * 1024):
            digest.update(block)
            out.write(block)
    if before != fingerprint(source):
        raise ValueError('A file changed during backup or restore. Stop external renderers and retry.')
    return dict(size=before[0], sha256=digest.hexdigest())


def file_hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as f:
        while block := f.read(1024 * 1024):
            digest.update(block)
    return dict(size=path.stat().st_size, sha256=digest.hexdigest())


def check_database(path):
    # Immutable mode avoids adding WAL/SHM files to a verified snapshot.
    try:
        with contextlib.closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
            if db.execute('pragma integrity_check').fetchall() != [('ok',)]:
                raise ValueError('Backup library index failed its integrity check.')
            have = {x[0] for x in db.execute("select name from sqlite_master where type='table'")}
    except sqlite3.DatabaseError as error:
        raise ValueError('Backup library index failed its integrity check.') from error
    if not {'projects', 'voices', 'takes', 'choices', 'assets', 'history'} <= have:
        raise ValueError('Not an Audiobook Studio library index.')


def copy_db(destination):
    # Online backup sees committed state even when the live database uses WAL.
    # HTTP writes are serialized and jobs are inactive during the copy.
    with contextlib.closing(sqlite3.connect(str(s.HOME / 'index.sqlite'))) as source:
        with contextlib.closing(sqlite3.connect(str(destination))) as target:
            source.backup(target)
            target.execute('pragma journal_mode=delete')
    # Close both connections before renaming on Windows.
    check_database(destination)


def free_space(dest, needed):
    if shutil.disk_usage(dest).free < needed:
        raise ValueError('Not enough free space for a complete library copy.')


def require_idle():
    if s.query("select 1 from jobs where state in ('queued','running','pausing','stopping') limit 1"):
        raise ValueError('Pause or finish all active jobs before backing up or restoring.')


def new_id():
    return time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:10]


def snapshot_path(ident):
    if not isinstance(ident, str) or not re.fullmatch(r'\d{8}-\d{6}-[a-f0-9]{10}', ident):
        raise ValueError('Invalid backup ID.')
    path = backup_dir() / ident
    if linked(path):
        raise ValueError('Backup cannot be a link.')
    return path


def manifest(path):
    p = path / MANIFEST
    if linked(p) or not p.is_file():
        raise ValueError('Missing backup manifest.')
    m = json.loads(p.read_text(encoding='utf8'))
    if m.get('version') != 1 or m.get('id') != path.name or not isinstance(m.get('files'), dict) or not isinstance(m.get('directories'), list) or DB not in m['files']:
        raise ValueError('Invalid or unsupported backup manifest.')
    return m


def list_backups():
    root = backup_dir()
    items = []
    if root.is_dir():
        for entry in sorted(root.iterdir(), reverse=True):
            try:
                p = snapshot_path(entry.name)
                m = manifest(p)
                items.append(dict(id=m['id'], path=str(p), created=m['created'],
                                  count=len(m['files']), bytes=m['bytes']))
            except (ValueError, OSError, KeyError, TypeError, AttributeError):
                # Incomplete/foreign folders do not appear as restorable backups.
                continue
    return dict(root=str(root), backups=items)


def create():
    if busy.is_set():
        raise ValueError('Another backup or restore is active.')
    busy.set()
    staging = None
    try:
        require_idle()
        root = backup_dir()
        root.mkdir(exist_ok=True)
        ident = new_id()
        final = snapshot_path(ident)
        staging = root / ('.partial-' + ident)
        staging.mkdir()
        content = staging / 'library'
        content.mkdir()
        files, dirs = inventory(s.ROOT, live=True)
        states = {key: fingerprint(path) for key, path in files.items()}
        free_space(root, sum(v[0] for v in states.values()) +
                   sum(p.stat().st_size for p in (s.HOME / 'index.sqlite', s.HOME / 'index.sqlite-wal') if p.is_file()))
        for directory in sorted(dirs):
            (content / directory).mkdir(exist_ok=True, parents=True)
        index = content / DB
        index.parent.mkdir(exist_ok=True, parents=True)
        copy_db(index)
        records = {DB: file_hash(index)}
        for key, path in sorted(files.items()):
            records[key] = copy_checked(path, content / key)
        current, current_dirs = inventory(s.ROOT, live=True)
        if current_dirs != dirs or set(current) != set(files) or any(
                fingerprint(current[key]) != before for key, before in states.items()):
            raise ValueError('Library files changed during backup. Stop external renderers and retry.')
        # Re-read the stored bytes before declaring success.
        for key, path in inventory(content)[0].items():
            if records[key] != file_hash(path):
                raise ValueError('Backup file verification failed: ' + key)
        m = dict(version=1, id=ident, created=time.time(), files=records,
                 directories=sorted(dirs), bytes=sum(x['size'] for x in records.values()))
        (staging / MANIFEST).write_text(json.dumps(m, ensure_ascii=False), encoding='utf8')
        if final.exists():
            raise ValueError('Backup destination already exists.')
        staging.rename(final)
        staging = None
        return dict(id=ident, path=str(final), bytes=m['bytes'], count=len(records), created=m['created'])
    finally:
        if staging is not None and staging.exists():
            shutil.rmtree(staging)
        busy.clear()


def restore(ident):
    if busy.is_set():
        raise ValueError('Another backup or restore is active.')
    busy.set()
    staging = None
    try:
        require_idle()
        source = snapshot_path(ident)
        m = manifest(source)
        content = source / 'library'
        files, dirs = inventory(content)
        if set(files) != set(m['files']) or dirs != set(m['directories']):
            raise ValueError('Backup is incomplete or contains unexpected files.')
        # The output is a new sibling, never the active root or an existing folder.
        final = s.ROOT.with_name(s.ROOT.name + '-restored-' + new_id())
        staging = final.with_name('.partial-' + final.name)
        free_space(s.ROOT.parent, sum(p.stat().st_size for p in files.values()))
        staging.mkdir()
        for directory in sorted(dirs):
            (staging / directory).mkdir(exist_ok=True, parents=True)
        for key, path in sorted(files.items()):
            if copy_checked(path, staging / key) != m['files'][key]:
                raise ValueError('Backup file failed verification: ' + key)
        for key, path in inventory(staging)[0].items():
            if file_hash(path) != m['files'][key]:
                raise ValueError('Restored file failed verification: ' + key)
        check_database(staging / DB)
        if final.exists():
            raise ValueError('Restore destination already exists.')
        staging.rename(final)
        staging = None
        return dict(path=str(final))
    finally:
        if staging is not None and staging.exists():
            shutil.rmtree(staging)
        busy.clear()
