"""Local index and immutable media adapter."""
import os, json, sqlite3, re, uuid, zlib, time, contextlib, zipfile, functools, wave, subprocess, posixpath
from contextvars import ContextVar
from pathlib import Path
from html.parser import HTMLParser
from xml.etree import ElementTree as ET
from urllib.parse import unquote
import numpy as np
from .engine import speech as book, pacing
from .engine.speech import normalize
from .engine.studio_platform import CONSOLE_FLAGS
from .paths import EXAMPLES

ROOT = Path(os.environ.get('STUDIO_ROOT', '~/audiobook-project')).expanduser().resolve()
ROOT.mkdir(exist_ok=True, parents=True)

def safe(p):
    p = ROOT / Path(p)
    if not p.resolve().is_relative_to(ROOT):
        raise ValueError('Path outside library')
    return p

def rel(p):
    # Asset IDs and migrated Studio 1.2 databases use slash-separated paths.
    return safe(p).relative_to(ROOT).as_posix()

def mkdir(p):
    safe(p).mkdir(parents=True, exist_ok=True, mode=0o700)
    return p
HOME = mkdir(safe('.audiobook-studio'))
FOLDERS = ('voices', 'output', 'scripts', 'music', 'sound_effects', 'books')

def label_path(name):
    # Labels are for navigation only. Never use a book title as a path.
    label = re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')[:64] or 'untitled'
    return '_' + label if re.fullmatch(r'con|prn|aux|nul|com[0-9]|lpt[0-9]', label) else label

def fresh_dir(parent, name):
    """Allocate new media without overwriting an existing job or reference."""
    mkdir(parent)
    path = safe(parent / name)
    while True:
        try:
            path.mkdir(mode=0o700)
            return path
        except FileExistsError:
            path = safe(parent / (name + '-' + uid()[:10]))

def reference_dir(name, version=None):
    return fresh_dir(ROOT / 'voices' / label_path(name), version or 'ref-' + uid()[:10])

def output_dir(b, job):
    group = {'render':'takes', 'headings':'announcements', 'assemble':'chapters', 'partial':'playback',
             'preview':'preview', 'master':'master', 'clone':'test', 'benchmark':'benchmark'}
    return fresh_dir(ROOT / 'output' / label_path(b['title']),
                     f"{group[job['kind']]}-{job['id']:04d}")
PLAN_NAME = 'Heirs_of_the_Force_Full_Voice_Script.json'
PLAN = safe(Path('scripts') / PLAN_NAME)
if not PLAN.is_file():
    PLAN = safe(PLAN_NAME)
LEGACY = safe('output/heirs_full_book')
RENDERER = book.RENDERER
RATE = book.RATE
GAPS = {'within a sentence': 55, 'dialogue to attribution': 75, 'attribution to resumed dialogue': 75, 'sentence or ordinary transition': 150, 'speaker change': 200, 'question response': 250, 'new narration paragraph': 250, 'interruption': 50}

def transition(b, n, items, i, tag=None):
    if not i:
        return (0, 'opening')
    if tag is None:
        tag = pacing.tag_pattern(tuple(roles(b)))
    ms, why = pacing.transition(items, i, tag)
    rule = {'different speaker after attribution': 'speaker change', 'question response after attribution': 'question response'}.get(why, why)
    k = str(n) + '/' + items[i]['id']
    return (b['overrides'][k], 'manual') if k in b['overrides'] else (b['gaps'].get(rule, ms), why)

def uid():
    return uuid.uuid4().hex

def dumps(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(',', ':'))

def read(p):
    return json.loads(safe(p).read_text(encoding='utf-8-sig'))

def digest(x):
    return book.digest(json.dumps(x, sort_keys=True, ensure_ascii=False).encode())

def stamp():
    return round(time.time(), 3)


class StaleAttempt(Exception):
    """A recovered or replaced worker must not publish results."""


_attempt = ContextVar('worker_attempt', default=None)


@contextlib.contextmanager
def worker_attempt(job_id, attempt):
    token = _attempt.set((job_id, attempt))
    try:
        yield
    finally:
        _attempt.reset(token)


@contextlib.contextmanager
def db(write=False):
    c = sqlite3.connect(safe(HOME / 'index.sqlite'), timeout=30)
    c.row_factory = sqlite3.Row
    try:
        if write:
            c.execute('begin immediate')
            # Check ownership under the write lock for every worker mutation,
            # including choices, projects and assets, not just final job state.
            owner = _attempt.get()
            if owner is not None and not c.execute(
                "select 1 from jobs where id=? and attempt=? "
                "and state in ('running','pausing','stopping')", owner
            ).fetchone():
                raise StaleAttempt
        yield c
        c.commit()
    finally:
        c.close()

def query(sql, *args):
    with db() as c:
        return [dict(x) for x in c.execute(sql, args)]

def one(sql, *args):
    rs = query(sql, *args)
    if not rs:
        raise ValueError('Item is unavailable. Refresh.')
    return rs[0]

def execute(sql, *args):
    with db(True) as c:
        return c.execute(sql, args).lastrowid

def init():
    for name in FOLDERS:
        mkdir(ROOT / name)
    defaults = json.loads((EXAMPLES / 'speaker_colors.json').read_text(encoding='utf8'))
    with db() as c:
        c.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,title TEXT,rev INTEGER,data TEXT);
        CREATE TABLE IF NOT EXISTS project_trash(p TEXT PRIMARY KEY, at REAL NOT NULL);
        CREATE VIEW IF NOT EXISTS active_projects AS
            SELECT * FROM projects WHERE id NOT IN (SELECT p FROM project_trash);
        CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY,p TEXT,rev INTEGER,at REAL,note TEXT,snapshot BLOB,UNIQUE(p,rev));
        CREATE TABLE IF NOT EXISTS voices(id TEXT PRIMARY KEY,name TEXT,path TEXT,script TEXT,hash TEXT,at REAL,meta TEXT);
        CREATE TABLE IF NOT EXISTS takes(id INTEGER PRIMARY KEY,p TEXT,ch INTEGER,clip TEXT,key TEXT,path TEXT,hash TEXT,meta TEXT,accepted INTEGER,at REAL,origin TEXT,UNIQUE(p,key,path,hash));
        CREATE INDEX IF NOT EXISTS take_idx ON takes(p,ch,clip,key);
        CREATE TABLE IF NOT EXISTS choices(p TEXT,key TEXT,take INTEGER,at REAL,how TEXT,PRIMARY KEY(p,key));
        CREATE TABLE IF NOT EXISTS approvals(id INTEGER PRIMARY KEY,p TEXT,key TEXT,take INTEGER,at REAL,how TEXT);
        CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY AUTOINCREMENT,p TEXT,rev INTEGER,kind TEXT,state TEXT,opts TEXT,stats TEXT,created REAL,started REAL,ended REAL,error TEXT,attempt INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY,p TEXT,kind TEXT,path TEXT,name TEXT,at REAL,meta TEXT);
        CREATE TABLE IF NOT EXISTS preferences(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS speaker_colors(role TEXT PRIMARY KEY, color TEXT UNIQUE NOT NULL);
        ''')
        c.execute('begin immediate')
        if 'attempt' not in {row['name'] for row in c.execute('pragma table_info(jobs)')}:
            c.execute('alter table jobs add column attempt integer not null default 0')
        if c.execute('pragma user_version').fetchone()[0] < 2:
            c.execute('pragma user_version=2')
        c.executemany('insert or ignore into speaker_colors values(?,?)', defaults.items())

def speaker_colors(names):
    """Stable across books and browsers, including older imported assemblies."""
    import colorsys
    names = set(names)
    with db(True) as c:
        known = dict(c.execute('select role,color from speaker_colors'))
        used = set(known.values())
        for name in sorted(names - known.keys()):
            # Pick a contrasting unused color without ever reassigning a speaker.
            seed = zlib.crc32(name.encode())
            def candidates():
                for i in range(128):
                    hue = (seed / 2**32 + i * 0.618033989) % 1
                    rgb = colorsys.hls_to_rgb(hue, (0.52, 0.67, 0.76)[i % 3], 0.64)
                    yield tuple(round(v * 255) for v in rgb)
            occupied = [tuple(bytes.fromhex(x[1:])) for x in used]
            def distance(rgb):
                r, g, b = rgb
                return min((2*(r-x)**2 + 3*(g-y)**2 + (b-z)**2 for x,y,z in occupied), default=0)
            color = '#' + bytes(max(candidates(), key=distance)).hex().upper()
            while color in used:
                color = '#' + uid()[:6].upper()
            c.execute('insert into speaker_colors values(?,?)', (name, color))
            known[name] = color
            used.add(color)
    return {key:known[key] for key in names}

def require_active(conn, pid):
    if conn.execute('select 1 from project_trash where p=?', (pid,)).fetchone():
        raise ValueError('Restore this project from Settings → Trash first.')


def load(pid):
    r = one('select * from active_projects where id=?', pid)
    return dict(json.loads(r['data']), id=pid, rev=r['rev'])

def save(b, note, job=-1):
    data = dumps({k: v for k, v in b.items() if k not in ('id', 'rev')})
    with db(True) as c:
        p = b['id']
        require_active(c, p)
        prev = c.execute('select * from projects where id=?', (p,)).fetchone()
        if prev and prev['rev'] != b['rev']:
            raise ValueError('Refresh this book before editing.')
        if c.execute("select 1 from jobs where p=? and id!=? and state in ('queued','running','pausing','stopping')", (p, job)).fetchone():
            raise ValueError('Finish or pause queued work before editing.')
        if prev:
            c.execute('insert into history(p,rev,at,note,snapshot) values(?,?,?,?,?)', (p, prev['rev'], stamp(), note, zlib.compress(prev['data'].encode())))
        b['rev'] += 1
        c.execute('insert or replace into projects values(?,?,?,?)', (p, b['title'], b['rev'], data))
    return b

def role(r):
    if not isinstance(r, str) or not re.fullmatch('[a-z][a-z0-9_]{0,79}', r):
        raise ValueError('Use lowercase role names with underscores.')
    return r

def clips(b, n):
    return b['chapters'][str(n)]['clips']

def roles(b):
    return sorted({x['role'] for ch in b['chapters'].values() for x in ch['clips']} | set(b.get('cast', {})))

def validate(plan):
    if plan.get('schema_version') != 1 or not isinstance(plan.get('chapters'), dict) or (not plan['chapters']):
        raise ValueError('Expected a v1 plan with chapters.')
    for n, ch in plan['chapters'].items():
        if not re.fullmatch('[1-9][0-9]{0,5}', n) or not isinstance(ch, dict) or (not ch.get('clips')):
            raise ValueError('Each numbered chapter needs clips.')
        seen = set()
        for x in ch['clips']:
            if not isinstance(x, dict) or set(x) != set('id par source text role gap'.split()) or (not isinstance(x['par'], int)) or (not isinstance(x['source'], str)) or (not isinstance(x['text'], str)) or (not x['text'].strip()) or (not 0 <= float(x['gap']) <= 5):
                raise ValueError('Malformed clip in chapter ' + n)
            role(x['role'])
            if not re.fullmatch('[0-9]{3,10}-[0-9]{2,8}', x['id']) or x['id'] in seen:
                raise ValueError('Invalid or duplicate clip ID in chapter ' + n)
            seen.add(x['id'])
    return plan

def chunks(t):
    while len(t.split()) > 22:
        br = list(re.finditer('\\s+', t))
        i = min(range(6, 21), key=lambda j: abs(j - 15) - (12 if t[br[j].start() - 1] in '.!?;:,' else 0))
        yield t[:br[i].start()]
        t = t[br[i].end():]
    yield t

def chapter(pars, name=''):
    return dict(name=name, clips=[dict(id=f'{i:03}-{j:02}', par=i, role='narrator', source=t, text=t, gap=0.15) for i, p in enumerate(pars, 1) for j, t in enumerate(chunks(p), 1)])

class Paragraphs(HTMLParser):

    def __init__(self):
        super().__init__()
        self.out = []
        self.buf = []
        self.hide = 0
        self.name = ''

    def flush(self):
        t = ' '.join(''.join(self.buf).split())
        self.buf = []
        if t:
            self.out.append(t)

    def handle_data(self, d):
        if not self.hide:
            self.buf.append(d)

    def handle_starttag(self, t, a):
        t = t.split(':')[-1]
        if t in ('script', 'head', 'style', 'svg'):
            self.hide += 1
        if t in 'p div li br section blockquote article tr h1 h2 h3 h4 h5 h6 hr pre'.split():
            self.flush()

    def handle_endtag(self, t):
        t = t.split(':')[-1]
        if t in ('script', 'head', 'style', 'svg'):
            self.hide = max(0, self.hide - 1)
        elif t in ('h1', 'h2', 'h3') and (not self.name):
            self.flush()
            self.name = self.out[-1] if self.out else ''
        else:
            self.handle_starttag(t, [])

def epub(path):
    with zipfile.ZipFile(path) as z:
        if sum((a.file_size for a in z.infolist())) > 500000000:
            raise ValueError('EPUB expands beyond 500 MB')
        op = ET.fromstring(z.read('META-INF/container.xml')).find('.//{*}rootfile').get('full-path')
        pkg = ET.fromstring(z.read(op))
        files = {x.get('id'): x.get('href') for x in pkg.findall('.//{*}manifest/{*}item')}
        cs = {}
        skipped = []
        for x in pkg.findall('.//{*}spine/{*}itemref'):
            file = posixpath.normpath(posixpath.join(posixpath.dirname(op), unquote(files[x.get('idref')].split('#')[0])))
            parser = Paragraphs()
            parser.feed(z.read(file).decode('utf-8-sig'))
            parser.close()
            parser.flush()
            if parser.out:
                cs[str(len(cs) + 1)] = chapter(parser.out, parser.name)
            else:
                skipped.append(file)
        return dict(title=pkg.findtext('.//{*}title') or 'Imported book', schema_version=1, chapters=cs, skipped=skipped)

def create(plan, title='', legacy=False, inferred=False):
    validate(plan)
    pid = 'existing' if legacy else uid()
    b = dict(id=pid, rev=0, title=str(title or plan.get('title') or 'Untitled')[:180], chapters=plan['chapters'], schema_version=1, cast={}, gaps=GAPS.copy(), overrides={}, flags={}, rules=[], inferred=inferred, reviewed=[], attention='sdpa', skipped=plan.get('skipped', []), author='', series='', cover='')
    if legacy:
        if query("select 1 from projects where id='existing'"):
            raise ValueError('Already imported. Use Rescan.')
        b['source_hash'] = digest(plan)
    save(b, 'Created')
    return b

def asset(pid, kind, path, name=None, *, conn=None, **meta):
    path = safe(path)
    aid = digest([pid, kind, rel(path)])[:24]
    sql = 'insert or replace into assets values(?,?,?,?,?,?,?)'
    values = (aid, pid, kind, rel(path), name or path.name, stamp(), dumps(meta))
    if conn is None:
        execute(sql, *values)
    else:
        conn.execute(sql, values)
    return aid

def assets(pid, kind=None):
    rs = query('select * from assets where p=?' + (' and kind=?' if kind else '') + ' order by at desc', *([pid, kind] if kind else [pid]))
    return [dict(x, meta=json.loads(x['meta'])) for x in rs if safe(x['path']).is_file()]

def getasset(pid, aid, kind=None):
    x = one('select * from assets where id=? and p=?', aid, pid)
    if kind and x['kind'] != kind:
        raise ValueError('Incorrect media type.')
    return safe(x['path'])

def run(*args, timeout=3600):
    r = subprocess.run(list(map(str, args)), capture_output=True, timeout=timeout,
                       creationflags=CONSOLE_FLAGS)
    if r.returncode:
        raise ValueError(r.stderr.decode(errors='replace')[-1200:] or 'Media processing failed')
    return r.stdout

def convert(path, *args):
    return run('ffmpeg', '-nostdin', '-v', 'error', '-protocol_whitelist', 'file,pipe', '-format_whitelist', 'wav,mp3,flac,mov,ogg,aac,matroska,webm,aiff,image2,png_pipe,jpeg_pipe,mp4,m4a', '-i', safe(path), *args, timeout=180)

def audio_info(path):
    raw = convert(path, '-vn', '-ac', '1', '-ar', '24000', '-t', '30', '-f', 's16le', '-')
    a = np.frombuffer(raw, dtype='<i2').astype(float) / 32768
    if len(a) < RATE // 2 or len(a) > 29 * RATE or abs(a).max() < 0.001:
        raise ValueError('Use a non-silent mono reference between 0.5 and 29 seconds.')
    return dict(seconds=round(len(a) / RATE, 3), rms=round(10 * np.log10(np.mean(a * a)), 1), rate=24000, peaks=np.round([np.max(abs(x)) for x in np.array_split(a, 180)], 3).tolist())

def addvoice(name, path, text, **meta):
    if not text.strip():
        raise ValueError('A matching transcript is required.')
    info = audio_info(path)
    with wave.open(str(path)) as w:
        if w.getnchannels() != 1:
            raise ValueError('Use a mono reference')
        info['rate'] = w.getframerate()
    sha = book.voice_hash((path, text))
    vid = digest([name, rel(path), sha])[:24]
    execute('insert or ignore into voices values(?,?,?,?,?,?,?)', vid, name, rel(path), text, sha, stamp(), dumps(dict(meta, **info)))
    return vid

def discover_voices(names):
    found = {}
    for r in names:
        for alias in book.ALIASES.get(r, (r,)):
            d = safe(ROOT / 'voices' / role(alias))
            f = safe(d / 'reference.wav')
            t = safe(d / 'reference.txt')
            if f.is_file() and t.is_file():
                try:
                    found[r] = addvoice(r, f, t.read_text(encoding='utf-8-sig').strip(), legacy=True)
                except (ValueError, wave.Error, OSError) as e:
                    print('Invalid reference', r, e)
                break
    return found

def voice(v):
    x = one('select * from voices where id=?', v)
    f = safe(x['path'])
    ref = (str(f), x['script'])
    if not f.exists() or book.voice_hash(ref) != x['hash'] or (json.loads(x['meta']).get('legacy') and safe(f.with_suffix('.txt')).read_text(encoding='utf-8-sig').strip() != x['script']):
        raise ValueError('Changed reference. Rescan or assign a new version.')
    return ref

def voices():
    out = []
    for x in query('select * from voices order by at desc'):
        try:
            voice(x['id'])
            ok = True
        except (ValueError, OSError):
            ok = False
        out.append(dict(x, meta=json.loads(x['meta']), available=ok))
    return out

def cast_matches(target, source):
    """Preview exact role matches from a user-selected book, never replacing cast."""
    if target['id'] == source['id']:
        raise ValueError('Choose a different source book.')
    available = {v['id']: v for v in voices()}
    counts = {}
    for chapter in target['chapters'].values():
        for clip in chapter['clips']:
            if not silent(clip):
                role_id = clip['role']
                counts[role_id] = counts.get(role_id, 0) + 1
    rows = []
    for r in roles(target):
        vid = source['cast'].get(r)
        ref = available.get(vid)
        if target['cast'].get(r):
            state = 'assigned'
        elif r == 'unknown_speaker' or r.startswith('unknown_speaker_') or not vid:
            state = 'unmatched'
        elif not ref or not ref['available']:
            state = 'unavailable'
        else:
            state = 'match'
        rows.append(dict(role=r, voice=vid or '', name=ref['name'] if ref else '',
                         state=state, clips=counts.get(r, 0)))
    return rows


def pronunciation_matches(target, source):
    """Preview only substitutions that preserve currently selected audio and existing rules."""
    if target['id'] == source['id']:
        raise ValueError('Choose a different source book.')
    protected = {(n, row['id']) for n, rows in status(target).items()
                 for row in rows if row['take']}
    existing = {tuple(pair) for pair in target.get('rules', [])}
    rows = []
    for i, (find, replace) in enumerate(source.get('rules', [])):
        pattern = re.compile(r'(?<!\w)' + re.escape(find) + r'(?!\w)')
        affected = [(n, x['id']) for n, chapter in target['chapters'].items()
                    for x in chapter['clips'] if pattern.sub(lambda _: replace, x['text']) != x['text']]
        if (find, replace) in existing:
            state = 'existing'
        elif any(a == find and z != replace for a, z in existing):
            state = 'conflict'
        elif not affected:
            state = 'absent'
        elif any(key in protected for key in affected):
            state = 'protected'
        else:
            state = 'match'
        rows.append(dict(index=i, find=find, replace=replace, state=state))
    return rows


def apply_pronunciation(book, find, replace):
    pattern = re.compile(r'(?<!\w)' + re.escape(find) + r'(?!\w)')
    for chapter in book['chapters'].values():
        for clip in chapter['clips']:
            clip['text'] = pattern.sub(lambda _: replace, clip['text'])
    book['rules'].append([find, replace])


def vhash(b):
    byid = {x['id']: x['hash'] for x in voices() if x['available']}
    return {r: byid.get(v) for r, v in b['cast'].items()}

def silent(x):
    return not any((ch.isalnum() for ch in x['text']))

# Chapter number and clip ID identify a line. Pacing belongs to the assembly.
def speechkey(b, n, x, vh):
    return str(n) + '-' + digest([RENDERER, book.MODEL, 'original', b['attention'], vh.get(x['role']) if not silent(x) else 'silence', x['role'], x['text'], x['id']])

def record(b, n, x, vh, path, row, accepted=False, origin='studio', c=None):
    sha = row.get('hash', '')
    if path and (not sha):
        sha = book.digest(book.read_pcm(safe(path)))
    args = (b['id'], n, x['id'], speechkey(b, n, x, vh), rel(path) if path else 'error/' + uid(), sha, dumps(row), int(accepted), stamp(), origin)
    sql = 'insert or ignore into takes(p,ch,clip,key,path,hash,meta,accepted,at,origin) values(?,?,?,?,?,?,?,?,?,?)'

    def put(conn):
        i = conn.execute(sql, args).lastrowid
        if accepted and origin == 'studio':
            conn.execute('insert or replace into choices values(?,?,?,?,?)', (b['id'], args[3], i, stamp(), 'verified'))
        return i
    if c is not None:
        return put(c)
    with db(True) as conn:
        return put(conn)

@functools.lru_cache(maxsize=20000)
def pcmhash(path, st):
    return book.digest(book.read_pcm(Path(path)))

@functools.lru_cache(maxsize=512)
def signature(p, at):
    sig = read(p)
    return sig['attention'] + '-' + digest(sig)[:16]

def valid(t):
    try:
        f = safe(t['path'])
        st = f.stat()
        if not t['hash'] or pcmhash(str(f), (st.st_ino, st.st_ctime_ns, st.st_mtime_ns, st.st_size)) != t['hash']:
            return False
        if t['origin'] in ('legacy', 'narrator A'):
            md = read(f.with_suffix('.json'))
            prior = json.loads(t['meta'])
            if any((md.get(k) != prior.get(k) for k in ('item', 'tts_text', 'spoken_text_override'))) or md.get('hash') != t['hash']:
                return False
            if t['origin'] == 'legacy':
                sp = safe(f.parent / 'signature.json')
                s = sp.stat()
                if signature(str(sp), (s.st_ino, s.st_ctime_ns, s.st_mtime_ns, s.st_size)) != f.parent.name:
                    return False
        return True
    except (ValueError, OSError, EOFError, wave.Error, KeyError, TypeError, AttributeError):
        return False

# Integrity comes from the WAV and sidecar. SQLite stores paths and choices.
def status(b, n=None, vh=None):
    vh = vhash(b) if vh is None else vh
    allrows = query('select t.*,c.take choice,coalesce(c.take=t.id,0) chosen,c.how,c.at decision from takes t left join choices c on c.p=t.p and c.key=t.key where t.p=?' + (' and t.ch=?' if n else '') + ' order by chosen desc,t.accepted desc,t.id desc', *([b['id'], n] if n else [b['id']]))
    idx = {}
    for t in allrows:
        idx.setdefault(t['key'], []).append(t)
    result = {}
    tag = pacing.tag_pattern(tuple(roles(b)))
    for ch in [str(n)] if n else b['chapters']:
        xs = clips(b, ch)
        rows = []
        for i, x in enumerate(xs):
            ts = idx.get(speechkey(b, ch, x, vh), [])
            # Only a book without a selection can default to a verified take.
            # A missing selection must block mastering until explicitly replaced.
            winner = next((t for t in ts
                           if (t['chosen'] or (t['choice'] is None and t['accepted']))
                           and valid(t)), None)
            gap, why = transition(b, ch, xs, i, tag)
            flag = b['flags'].get(ch + '/' + x['id'], '')
            meta = json.loads(winner['meta']) if winner else {}
            rows.append(dict(x, ms=gap, why=why, take_job=meta.get('job'), replacement_failed=bool(winner and any((not t['accepted'] and t['id'] > winner['id'] and (t['origin'] == 'studio') and (t['at'] > max(winner['at'], winner['decision'] or 0)) for t in ts))), take=winner and winner['id'], heard=meta.get('heard', ''), status='verified' if winner else 'review' if ts else 'missing', flag=flag, inferred=b['inferred'] and ch + '/' + x['id'] not in b['reviewed'], path=winner and winner['path'], hash=winner and winner['hash']))
        result[ch] = rows
    return result

def approval(b, n, take, how='listener'):
    t = one('select * from takes where p=? and ch=? and id=?', b['id'], n, take)
    x = next((x for x in clips(b, n) if x['id'] == t['clip']), None)
    if not x or t['key'] != speechkey(b, n, x, vhash(b)) or (not valid(t)):
        raise ValueError('Only intact takes with the current text, voice and settings can be approved.')
    with db(True) as c:
        require_active(c, b['id'])
        if c.execute("select 1 from jobs where p=? and state in ('running','queued','stopping','pausing')", (b['id'],)).fetchone():
            raise ValueError('Wait for the active job before approving.')
        if c.execute('select rev from projects where id=?', (b['id'],)).fetchone()[0] != b['rev']:
            raise ValueError('Project changed. Refresh first.')
        args = (b['id'], t['key'], take, stamp(), how)
        c.execute('insert or replace into choices values(?,?,?,?,?)', args)
        c.execute('insert into approvals(p,key,take,at,how) values(?,?,?,?,?)', args)

def alias_ok(x, heard, seconds):
    return bool(normalize(x['text'])) and normalize(x['text']) == normalize(heard) and (not book.grade(x, seconds, x['text']))

def scan(b, job=-1):
    if b['id'] != 'existing':
        raise ValueError('Only the imported root has an engine cache.')
    original = validate(read(PLAN))
    if digest(original) != b['source_hash']:
        raise ValueError('The original plan changed. Import the revised JSON as a separate book to preserve edits.')
    found = discover_voices(roles(b))
    for r, v in found.items():
        if not b['cast'].get(r) or (r not in b.get('assigned', []) and one('select path from voices where id=?', b['cast'][r])['path'].startswith('voices/')):
            b['cast'][r] = v
    vh = vhash(b)
    messages = []
    count = 0
    for n, ch in original['chapters'].items():
        items = ch['clips']
        byid = {x['id']: x for x in items}
        folders = []
        complete = False
        root = safe(LEGACY / f'chapter_{int(n):02d}')
        for f in sorted(root.glob('*/signature.json')):
            try:
                sig = read(f)
                if (sig['renderer'], sig['model'], sig['mode'], sig['attention']) != (RENDERER, book.MODEL, 'original', 'sdpa') or f.parent.name != 'sdpa-' + digest(sig)[:16]:
                    continue
                good = [x for x in sig['clips'] if x == byid.get(x['id']) and vh.get(x['role']) and (sig['voice_hashes'].get(x['role']) == vh[x['role']])]
                if good:
                    exact = good == items and sig['clips'] == items
                    folders.append((int(exact), f.parent, good, 'legacy'))
                    if exact and n == '1':
                        complete = all((book.cached(f.parent, x) for x in items))
            except (ValueError, OSError, KeyError, TypeError):
                continue
        if n == '1' and (not complete) and all((vh.get(x['role']) for x in items)):
            try:
                safe(ROOT / 'output/narrator_only')
                # The legacy format has no per-role hashes. Bind once to the import references.
                folder = pacing.legacy_chapter_one(ROOT, items)
                if not b.get('chapter_one_binding'):
                    b['chapter_one_binding'] = {r: vh[r] for r in {x['role'] for x in items}}
                folders.append((2, safe(folder), [x for x in items if b['chapter_one_binding'].get(x['role']) == vh[x['role']]], 'narrator A'))
                messages.append('Chapter 1 • verified Narrator A against the finished waveform and timing TSV.')
            except RuntimeError:
                pass
        with db(True) as conn:
            for rank, base, good, origin in sorted(folders):
                for x in good:
                    f = safe(base / (x['id'] + '.wav'))
                    safe(f.with_suffix('.json'))
                    if book.cached(base, x):
                        md = read(f.with_suffix('.json'))
                        # The replacement script keeps the original item and records separate spoken text.
                        spoken = md.get('tts_text') if md.get('spoken_text_override') else None
                        item = x
                        if isinstance(spoken, str) and spoken.strip():
                            item = dict(x, text=spoken)
                            for active in clips(b, n):
                                if active == x:
                                    active['text'] = spoken
                        record(dict(b, attention='sdpa'), int(n), item, vh, f, md, True, origin, conn)
                        count += 1
                goodmap = {x['id']: x for x in good}
                log = safe(base / 'attempts.jsonl')
                if log.exists():
                    for line in log.read_text(encoding='utf8', errors='replace').splitlines():
                        try:
                            row = json.loads(line)
                            x = row['item']
                            name = row['take']
                            if not row.get('reason') or x != goodmap.get(x['id']) or Path(name).name != name or (not name.endswith('.wav')):
                                continue
                            f = safe(base / 'takes' / name)
                            if f.is_file():
                                record(dict(b, attention='sdpa'), int(n), x, vh, f, row, False, 'rejected', conn)
                        except (OSError, ValueError, KeyError, TypeError, wave.Error, EOFError):
                            continue
        for _, base, good, origin in folders:
            for f in base.glob('*_timing.tsv'):
                audio = f.with_name(f.name[:-11] + '.wav')
                if not safe(audio).is_file():
                    continue
                try:
                    markers = []
                    for line in safe(f).read_text(encoding='utf8').splitlines():
                        sec, i, r, t = line.split('\t', 3)
                        if byid[i]['role'] != r or byid[i]['text'] != t:
                            raise ValueError()
                        markers.append(dict(id=i, role=r, text=t, start=float(sec)))
                    if [m['id'] for m in markers] == list(byid):
                        asset(b['id'], 'assembly', audio, ch=int(n), markers=markers, imported=True)
                except (KeyError, OSError, ValueError):
                    pass
    for f in safe(ROOT / 'music').glob('*'):
        if f.suffix.lower() in AUDIO and f.is_file():
            asset(b['id'], 'music', f)
    for f in safe(LEGACY / 'mastered').glob('*'):
        if f.suffix.lower() in ('.m4b', '.wav', '.mp3', '.m4a') and f.is_file():
            asset(b['id'], 'master', f, imported=True)
    for f in LEGACY.glob('batch_benchmark/*/summary.json'):
        try:
            report = read(f)
            asset(b['id'], 'benchmark', f, results=report['results'], selected=report['selected_size'])
        except (ValueError, KeyError, OSError):
            pass
    if safe(LEGACY / 'chapter_announcements').is_dir() and vh.get('narrator'):
        for f in LEGACY.glob('chapter_announcements/*/signature.json'):
            try:
                sig = read(f)
                if sig['model'] != book.MODEL or sig['narrator'] != vh['narrator'] or sig['attention'] != 'sdpa' or (sig['mode'] != 'original') or (sig['generation'] != 'native-batch-original-v1') or (f.parent.name != digest(sig)[:16]):
                    continue
                for x in sig['items']:
                    if re.fullmatch('chapter-[0-9]+', x['id']) and x['id'] == f"chapter-{x['par']:02d}" and book.cached(f.parent, x):
                        asset(b['id'], 'heading', f.parent / (x['id'] + '.wav'), ch=x['par'], voice=vh['narrator'], hash=read(f.parent / (x['id'] + '.json'))['hash'])
            except (OSError, ValueError, KeyError):
                continue
    b['scan'] = [f'{count} verified cache candidates • {len(found)} reference pairs', *messages]
    if safe(ROOT / 'heirs_full_book.py').is_file() and book.digest((ROOT / 'heirs_full_book.py').read_bytes()) != RENDERER:
        b['scan'].append('The local renderer differs from the supplied engine. Incompatible signatures were skipped.')
    save(b, 'Rescanned original cache', job)
    return b
AUDIO = {'.wav', '.flac', '.ogg', '.mp3', '.m4a', '.aac', '.aif', '.aiff', '.webm'}

def edit(b, n, op, data):
    ch = str(n)
    xs = clips(b, n)
    ident = data.get('clip', '')
    k = ch + '/' + ident

    def at():
        for i, x in enumerate(xs):
            if ident == x['id']:
                return i
        raise ValueError('Select an existing clip.')

    def mark(i):
        if i not in b['reviewed']:
            b['reviewed'].append(i)
    if op == 'edit':
        x = xs[at()]
        t = data['text']
        if not isinstance(t, str) or not t.strip():
            raise ValueError('Enter spoken text.')
        x.update(text=t, role=role(data['role']))
        mark(k)
    elif op == 'review':
        for x in xs:
            mark(ch + '/' + x['id'])
    elif op == 'split':
        i = at()
        x = xs[i]
        y = x.copy()
        for field in ('source', 'text'):
            words = list(re.finditer('\\S+', x[field]))
            cut = int(data[field])
            if not 0 < cut < len(words):
                raise ValueError('Choose a word boundary for both source and spoken text.')
            a = words[cut].start()
            y[field] = x[field][a:]
            x[field] = x[field][:a].rstrip()
        high = b.setdefault('highwater', {})
        high[ch] = max(high.get(ch, 0), max((int(v['id'].split('-')[0]) for v in xs))) + 1
        y['id'] = f'{high[ch]:03}-01'
        xs.insert(i + 1, y)
    elif op == 'merge':
        i = at()
        x = xs[i]
        if i + 1 == len(xs) or xs[i + 1]['par'] != x['par'] or xs[i + 1]['role'] != x['role']:
            raise ValueError('Merge two adjacent clips in the same paragraph and role.')
        if any(c['clip']==xs[i+1]['id'] for c in b.get('soundtrack',{}).get(ch,[])):
            raise ValueError('Move the music or sound effects on the second clip before merging.')
        y = xs.pop(i + 1)
        for field in ('source', 'text'):
            x[field] += ' ' + y[field]
        b['overrides'].pop(ch + '/' + y['id'], None)
    elif op == 'cast':
        r = role(data['role'])
        v = data['voice']
        if v:
            voice(v)
        b['cast'][r] = v
        if r not in b.setdefault('assigned', []):
            b['assigned'].append(r)
    elif op == 'reuse_cast':
        source = load(data.get('source', ''))
        if source['rev'] != data.get('source_rev'):
            raise ValueError('Source book changed. Preview the cast again.')
        selected = data.get('roles', [])
        rules = data.get('rules', [])
        if (not isinstance(selected, list) or not isinstance(rules, list) or
                not (selected or rules) or
                any(not isinstance(r, str) for r in selected) or
                any(type(i) is not int for i in rules) or
                len(set(selected)) != len(selected) or len(set(rules)) != len(rules)):
            raise ValueError('Select at least one matching role or pronunciation.')
        matches = {row['role']: row['voice'] for row in cast_matches(b, source)
                   if row['state'] == 'match'}
        if not set(selected).issubset(matches):
            raise ValueError('A selected reference is no longer available or the role is already assigned. Preview again.')
        for r in selected:
            voice(matches[r])
        eligible = {row['index'] for row in pronunciation_matches(b, source)
                    if row['state'] == 'match'} if rules else set()
        if not set(rules).issubset(eligible):
            raise ValueError('A pronunciation conflicts or affects approved audio. Preview again.')
        # Preserve source rule order. Re-check after each substitution so cascading
        # rules cannot silently affect a protected clip or an existing spelling.
        for i in sorted(rules):
            match = next(row for row in pronunciation_matches(b, source) if row['index'] == i)
            if match['state'] != 'match':
                raise ValueError('Selected pronunciations conflict after combining. Apply separately.')
            apply_pronunciation(b, match['find'], match['replace'])
        for r in selected:
            b['cast'][r] = matches[r]
            if r not in b.setdefault('assigned', []):
                b['assigned'].append(r)
    elif op == 'rule':
        a, z = (data['find'].strip(), data['replace'].strip())
        if not a or not z:
            raise ValueError('Enter both spellings.')
        apply_pronunciation(b, a, z)
    elif op == 'pace':
        for name, value in data['values'].items():
            if name not in GAPS or not 0 <= int(value) <= 5000:
                raise ValueError('Enter 0–5000 ms.')
            b['gaps'][name] = int(value)
    elif op == 'gap':
        at()
        v = data['ms']
        if v == '':
            b['overrides'].pop(k, None)
        elif 0 <= int(v) <= 5000:
            b['overrides'][k] = int(v)
        else:
            raise ValueError('Enter 0–5000 ms.')
    elif op == 'flag':
        at()
        b['flags'][k] = str(data['note'])[:1000]
    elif op == 'settings':
        if data['attention'] not in ('sdpa', 'flash_attention_2'):
            raise ValueError('Unsupported attention method')
        if not data['title'].strip():
            raise ValueError('Provide a title.')
        for key_name in ('title', 'series', 'author', 'attention'):
            b[key_name] = str(data[key_name])[:180]
    elif op == 'append':
        ch = str(max(map(int, b['chapters'])) + 1)
        pars = [x.strip() for x in data['text'].splitlines() if x.strip()]
        if not pars:
            raise ValueError('Paste chapter text.')
        b['chapters'][ch] = chapter(pars, str(data.get('name', ''))[:120])
        if not b['inferred']:
            b['reviewed'] = [f"{n}/{x['id']}" for n, v in b['chapters'].items() if n != ch for x in v['clips']]
            b['inferred'] = True
    elif op == 'restore':
        prev = json.loads(zlib.decompress(one('select snapshot from history where p=? and rev=?', b['id'], int(data['rev']))['snapshot']))
        b.pop('soundtrack',None)
        b.update(prev)
    else:
        raise ValueError('Unknown edit')
    validate(b)
    return save(b, op + ' ' + k)
