"""Audiobook Studio • local API and durable single-consumer queue."""
import asyncio, contextlib, threading, os, sys, subprocess, shutil, json, zipfile, io, re, importlib.util
from importlib.machinery import PathFinder
from typing import Literal
from pathlib import Path
from fastapi import FastAPI, UploadFile, Form, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
from . import store as s
from .engine.studio_platform import lock_exclusive, physical_memory, CONSOLE_FLAGS
from . import soundtrack as sound, effects, headings, backup
from .paths import EDITOR, SERVICE_ROOT, WORKSPACE
import tempfile
import logging
ACTIVE = ('queued', 'running', 'pausing', 'stopping')
LOG = s.mkdir(s.HOME / 'logs')

def gpu_packages():
    path = Path(os.environ.get('STUDIO_GPU_PACKAGES', ''))
    return str(path) if path.is_absolute() and path.is_dir() else None


def worker_env():
    env = dict(os.environ, PYTHONUTF8='1')
    if env.get('STUDIO_WEB_DEPS'):
        env.pop('PYTHONPATH', None)
    packages = gpu_packages()
    if packages:
        env['PYTHONPATH'] = os.pathsep.join(filter(None, [packages, env.get('PYTHONPATH')]))
    return env


def recover():
    # Revoke a previous worker even if its process survived a server failure.
    s.execute("update jobs set state='interrupted',attempt=attempt+1,ended=?,"
              "error='Studio exited during this job. Resume after checking the log.' "
              "where state in ('running','pausing','stopping')", s.stamp())


def claim():
    with s.db(True) as c:
        row = c.execute("select id,attempt from jobs where state='queued' order by id limit 1").fetchone()
        if row is None:
            return None
        i, attempt = row['id'], row['attempt'] + 1
        c.execute("update jobs set state='running',attempt=?,started=?,ended=null,error='' "
                  "where id=?", (attempt, s.stamp(), i))
        return i, attempt


def stop_worker(proc):
    # An active encode or model load may not reach the next cooperative checkpoint.
    try:
        proc.wait(timeout=2)
        return
    except subprocess.TimeoutExpired:
        pass
    if os.name == 'nt':
        taskkill = Path(os.environ['SystemRoot']) / 'System32' / 'taskkill.exe'
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            subprocess.run([str(taskkill), '/PID', str(proc.pid), '/T', '/F'],
                           creationflags=CONSOLE_FLAGS, timeout=2,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        import signal
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    if proc.poll() is None:
        proc.kill()
    proc.wait()


def run_worker(i, attempt, stop):
    args = [sys.executable, '-u', '-m', 'audiobook_studio.worker', str(i), str(attempt)]
    with s.safe(LOG / f'{i}.txt').open('ab') as log:
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=log,
                                stderr=subprocess.STDOUT, cwd=SERVICE_ROOT, env=worker_env(),
                                creationflags=CONSOLE_FLAGS, start_new_session=os.name != 'nt')
        while proc.poll() is None:
            if stop.wait(0.2):
                try:
                    s.execute("update jobs set state='pausing' "
                              "where id=? and attempt=? and state='running'", i, attempt)
                finally:
                    stop_worker(proc)
                return 'Studio closed during this job. Resume after checking the log.'
        return f'Job process exited ({proc.returncode}). Check the log.'


queue_problem = ''


def queue_db(stop, operation):
    """Retry a single database step, never a worker that may have produced audio."""
    global queue_problem
    delay = .25
    while True:
        try:
            result = operation()
            queue_problem = ''
            return result
        except Exception:
            if not queue_problem:
                logging.exception('Queue database operation failed')
            queue_problem = 'Job queue stalled. Retrying library access. Check free space and the service log.'
            if stop.wait(delay):
                return None
            delay = min(delay * 2, 5)


# Only the process holding server.lock may run this queue.
def consume(stop):
    while not stop.wait(0.35):
        current = queue_db(stop, claim)
        if current is None:
            continue
        i, attempt = current
        try:
            error = run_worker(i, attempt, stop)
        except Exception as e:
            error = str(e)
        def reconcile():
            s.execute("update jobs set state='interrupted',ended=?,error=? "
                      "where id=? and attempt=? and state in ('running','stopping','pausing')",
                      s.stamp(), error, i, attempt)
        queue_db(stop, reconcile)


@contextlib.asynccontextmanager
async def lifespan(app):
    with s.safe(s.HOME / 'server.lock').open('a') as f:
        lock_exclusive(f)
        s.init()
        app.state.write_lock = asyncio.Lock()
        recover()
        stop = threading.Event()
        thread = threading.Thread(target=consume, args=(stop,), daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            # Keep the exclusive server lock until the queue has stopped.
            thread.join()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

@app.middleware('http')
async def local(req: Request, call_next):
    host = req.headers.get('host', '')
    if not re.fullmatch('(127\\.0\\.0\\.1|localhost)(:\\d+)?', host) or req.headers.get('origin', 'http://' + host) != 'http://' + host or req.headers.get('sec-fetch-site', 'none') == 'cross-site' or (req.method == 'POST' and req.headers.get('x-studio') != 'local'):
        return JSONResponse({'detail': 'Local access only'}, 403)
    if int(req.headers.get('content-length', '0')) > 512 * 1024 * 1024:
        return JSONResponse({'detail': 'File exceeds 512 MB'}, 413)
    try:
        # Backup/restore is a local maintenance operation. Serialize writes so
        # no new job, upload or metadata mutation can enter while copying.
        if req.method == 'POST' and backup.busy.is_set():
            return JSONResponse({'detail': 'Library backup or restore in progress.'}, 409)
        if req.method == 'POST' and hasattr(app.state, 'write_lock'):
            async with app.state.write_lock:
                res = await call_next(req)
        elif backup.busy.is_set() and re.fullmatch(r'/api/books/[^/]+', req.url.path):
            return JSONResponse({'detail': 'Library backup or restore in progress.'}, 409)
        else:
            res = await call_next(req)
    except (ValueError, KeyError, AttributeError, TypeError, IndexError, OSError, zipfile.BadZipFile, s.ET.ParseError, s.wave.Error, subprocess.SubprocessError) as e:
        return JSONResponse({'detail': str(e) or 'Invalid file or option'}, 400)
    res.headers['X-Content-Type-Options'] = 'nosniff'
    res.headers['Content-Security-Policy'] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; media-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    res.headers['Cache-Control'] = 'no-store'
    return res

class Model(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)


class Preferences(Model):
    theme: Literal['light', 'dark'] | None = None
    batch: Literal[0, 1, 2, 4, 8] | None = None
    book: str | None = None
    mix: dict[str, str | float | bool] | None = None


@app.get('/api/preferences')
def preferences():
    values = {row['key']: json.loads(row['value'])
              for row in s.query('select key, value from preferences')}
    return dict(theme=values.pop('theme', ''), batch=values.pop('batch', 8), mixes=values)


@app.post('/api/preferences')
def save_preferences(change: Preferences):
    # The private desktop port changes on restart. Keep editor state with
    # the library, independently of the production revision and job queue.
    updates = []
    if change.theme is not None:
        updates.append(('theme', s.dumps(change.theme)))
    if change.batch is not None:
        updates.append(('batch', s.dumps(change.batch)))
    if change.book is not None or change.mix is not None:
        if not change.book or change.mix is None:
            raise ValueError('Include the project and its mix settings together.')
        s.one('select id from active_projects where id=?', change.book)
        updates.append((change.book, s.dumps(change.mix)))
    with s.db(True) as conn:
        conn.executemany('insert or replace into preferences(key, value) values(?, ?)', updates)
    return preferences()


class Job(Model):
    kind: Literal['scan', 'render', 'benchmark', 'design', 'clone', 'partial', 'assemble', 'preview', 'master', 'headings']
    chapters: list[int] = []
    ids: list[str] = []
    batch: Literal[0, 1, 2, 4, 8] = 8
    name: str = Field('Audition', max_length=90)
    prompt: str = Field('', max_length=4000)
    text: str = Field('', max_length=2500)
    count: Literal[3, 4, 5] = 3
    voice: str = ''
    format: Literal['wav', 'm4b', 'mp3'] = 'm4b'
    music: str = ''
    action: str = ''
    cues: str = ''
    headings: bool = False
    dry: bool = False
    placed: bool = True
    loop: bool = True
    level: float = Field(-30, ge=-45, le=-20)
    action_level: float = Field(-30, ge=-45, le=-20)
    speech: float = Field(-18, ge=-30, le=-12)
    threshold: float = Field(0.09, ge=0.001, le=1)
    attack: float = Field(65, ge=1, le=1000)
    release: float = Field(700, ge=20, le=4000)
    ratio: float = Field(2, ge=1, le=10)
    gap: float = Field(2, ge=0, le=15)
    offset: float = Field(0, ge=0, le=86400)
    start: float = Field(0, ge=0, le=86400)
    length: float = Field(90, ge=1, le=600)

class Edit(Model):
    rev: int
    chapter: int
    op: Literal['edit', 'merge', 'split', 'review', 'cast', 'reuse_cast', 'rule', 'gap', 'pace', 'settings', 'flag', 'append', 'restore']
    data: dict

class Approve(Model):
    take: int
    chapter: int
    mode: Literal['listener', 'alias'] = 'listener'

def busy(pid):
    return bool(s.query("select id from jobs where p=? and state in ('queued','running','pausing','stopping')", pid))

@app.post('/api/books/{pid}/jobs')
def enqueue(pid: str, j: Job):
    b = s.load(pid)
    opts = j.model_dump()
    if j.kind == 'render' and (not j.ids) and (j.batch == 0) and (b['attention'] != 'sdpa'):
        raise ValueError('Auto benchmark requires SDPA.')
    if j.kind not in ('scan', 'design', 'clone') and (not j.chapters):
        raise ValueError('Select chapters first.')
    if j.kind == 'preview' and len(j.chapters) != 1:
        raise ValueError('Select one preview chapter.')
    if j.action and (not j.music):
        raise ValueError('Select the normal track too.')
    if set(map(str, j.chapters)) - set(b['chapters']):
        raise ValueError('Unknown chapter.')
    opts['chapters'] = [int(n) for n in b['chapters'] if int(n) in j.chapters]
    if j.kind == 'headings' and not s.vhash(b).get('narrator'):
        raise ValueError('Assign an available narrator in Voice Studio before generating chapter announcements.')
    if j.kind in ('preview', 'master') and j.headings:
        headings.require(b, opts['chapters'])
        if 'gap' not in j.model_fields_set:
            opts['gap'] = 0.5
    if j.ids and (len(j.chapters) != 1 or set(j.ids) - {x['id'] for x in s.clips(b, j.chapters[0])}):
        raise ValueError('Invalid selection.')
    if j.kind == 'scan' and busy(pid) or s.query("select id from jobs where p=? and kind='scan' and state in ('queued','running')", pid):
        raise ValueError('Wait for the active scan or production job.')
    with s.db(True) as c:
        s.require_active(c, pid)
        stats = {}
        if j.kind == 'render' and j.ids:
            # Compare durable approval IDs even when two decisions share a timestamp.
            stats['approval_id'] = c.execute('select coalesce(max(id),0) from approvals').fetchone()[0]
        i = c.execute("insert into jobs(p,rev,kind,state,opts,stats,created,error) values(?,?,?,'queued',?,?,?,'')",
                      (pid, b['rev'], j.kind, s.dumps(opts), s.dumps(stats), s.stamp())).lastrowid
    return dict(id=i)

@app.post('/api/jobs/{i}/{action}')
def control(i: int, action: Literal['pause', 'cancel', 'resume']):
    with s.db(True) as c:
        j = c.execute('select * from jobs where id=?', (i,)).fetchone()
        if not j:
            raise ValueError('Unknown job')
        s.require_active(c, j['p'])
        old = j['state']
        if action == 'resume' and old in ('paused', 'cancelled', 'interrupted', 'failed', 'review'):
            if j['rev'] != c.execute('select rev from projects where id=?', (j['p'],)).fetchone()[0]:
                raise ValueError('The book changed. Start a new job from the current version.')
            state = 'queued'
        elif action == 'pause' and old in ('queued', 'running'):
            state = 'paused' if old == 'queued' else 'pausing'
        elif action == 'cancel' and old in (*ACTIVE, 'paused'):
            state = 'cancelled' if old in ('paused', 'queued') else 'stopping'
        else:
            raise ValueError('This job has already changed state.')
        c.execute('update jobs set state=?,ended=?,error=? where id=?', (state, s.stamp() if state in ('cancelled', 'paused') else None, '', i))
    return dict(state=state)

@app.get('/api/jobs/{i}/log')
def logs(i: int):
    f = s.safe(LOG / f'{i}.txt')
    if not f.exists():
        return ''
    with f.open('rb') as fp:
        fp.seek(max(0, f.stat().st_size - 16000))
        return fp.read().decode(errors='replace')

@app.get('/api/jobs')
def jobs():
    out = s.query('select j.*,p.title from jobs j join active_projects p on j.p=p.id order by j.id desc')
    for j in out:
        j['opts'] = json.loads(j['opts'])
        stats = j['stats'] = json.loads(j['stats'])
        stats.pop('finished', None)
        stats.pop('approval_id', None)
        stats.pop('failed_clips', None)
        if j['state'] in ('running', 'pausing', 'stopping'):
            stats['elapsed'] = max(stats.get('elapsed', 0), s.stamp() - j['started'])
    return out

@app.get('/api/system')
def system():
    try:
        gpu = s.run('nvidia-smi', '--query-gpu=name,utilization.gpu,memory.used,memory.total', '--format=csv,noheader,nounits', '-i', '0', timeout=3).decode().strip().split(', ')
        gpu = dict(name=gpu[0], usage=int(gpu[1]), used=int(gpu[2]), total=int(gpu[3]))
    except Exception:
        gpu = None
    packages = gpu_packages()
    modules = {
        name: importlib.util.find_spec(name) is not None or (
            packages is not None and PathFinder.find_spec(name, [packages]) is not None
        )
        for name in ('torch', 'transformers', 'qwen_tts', 'flash_attn', 'soundfile')
    }
    return dict(queue_error=queue_problem, root=str(s.ROOT), free=shutil.disk_usage(s.HOME).free, ram=physical_memory(), cpu=os.cpu_count(), gpu=gpu, python=sys.version.split()[0], tools={k: bool(shutil.which(k)) for k in ('ffmpeg', 'ffprobe', 'sox')}, modules=modules)

def shelf():
    folder=s.safe('books')
    imported={x['path'] for x in s.query("select path from assets where kind='source'")}
    for path in sorted(folder.glob('*/*')):
        if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
            continue
        if path.suffix.lower()!='.epub' and path.name!='script.json':
            continue
        if s.rel(path) in imported:
            continue
        yield dict(key=s.digest(s.rel(path))[:24],name=path.parent.name,file=path.name)

@app.post('/api/shelf/{key}')
def import_folder(key: str):
    item=next((v for v in shelf() if v['key']==key),None)
    if not item:
        raise ValueError('Refresh Library to see available books.')
    folder=s.safe(Path('books')/item['name'])
    path=s.safe(folder/item['file'])
    epub=path.suffix.lower()=='.epub'
    data=s.epub(path) if epub else s.read(path)
    b=s.create(data,title=data.get('title') or item['name'],inferred=epub)
    s.asset(b['id'],'source',path)
    return dict(id=b['id'])

@app.get('/api/pronunciations')
def dictionary():
    pairs=set()
    for row in s.query('select data from active_projects'):
        pairs.update(tuple(v) for v in json.loads(row['data']).get('rules',[]))
    return sorted(pairs)

@app.get('/api/books/{pid}/health')
def health(pid:str):
    b=s.load(pid)
    missing=[]
    used=set()
    inactive=set()
    def count(path):
        return path.stat().st_size if path.is_file() else 0
    for v in s.roles(b):
        try:
            s.voice(b['cast'][v])
        except (KeyError,ValueError,OSError):
            missing.append('Voice • '+v)
    status=s.status(b)
    for n,rows in status.items():
        absent=[x['id'] for x in rows if not x['take']]
        if absent:
            missing.append(f'Chapter {n} • {len(absent)} missing or unverified, starting at {absent[0]}')
        used.update(x['path'] for x in rows if x['take'])
    for group in b.get('soundtrack',{}).values():
        for cue in group:
            if not cue['muted']:
                try:
                    sound.check_source(pid,cue)
                except (ValueError,OSError,subprocess.SubprocessError):
                    missing.append('Check sound • '+cue['name'])
    for x in s.query('select path from takes where p=?',pid):
        if x['path'] not in used:
            inactive.add(x['path'])
    if pid=='existing' and not s.PLAN.is_file():
        missing.append('Missing original voice plan')
    for a in s.query("select path,name from assets where p=? and kind in ('source','assembly','master','heading','cover')",pid):
        if not s.safe(a['path']).is_file():
            missing.append('Missing file • '+a['name'])
    return dict(issues=missing,current=sum(count(s.safe(p)) for p in used),
                other=sum(count(s.safe(p)) for p in inactive),
                cache=sum(count(sound.guide(pid,n)) for n in status))

@app.post('/api/books/{pid}/clear-listening')
def clear_listening(pid:str):
    b=s.load(pid)
    for n in b['chapters']:
        p=sound.guide(b['id'],n)
        if p.is_file() and not p.is_symlink():
            p.unlink()
    return True

@app.get('/api/library')
def library():
    projects = s.query('select p.id,p.title,p.rev,t.at from projects p '
                       'left join project_trash t on t.p=p.id order by t.at desc,p.rowid desc')
    trash = [p for p in projects if p['at'] is not None]
    books = [dict(id=p['id'], title=p['title'], rev=p['rev']) for p in projects if p['at'] is None]
    return dict(shelf=list(shelf()), books=books, trash=trash, root=str(s.ROOT),
                existing=s.PLAN.is_file() and not any(p['id'] == 'existing' for p in trash),
                defaults=s.GAPS, explorer=bool(shutil.which('explorer.exe')))


@app.get('/api/backups')
def list_backups():
    return backup.list_backups()


@app.post('/api/backups')
def create_backup():
    return backup.create()


class RestoreBackup(Model):
    id: str
    confirm: bool = False


@app.post('/api/backups/restore')
def restore_backup(options: RestoreBackup):
    if not options.confirm:
        raise ValueError('Confirm restoring a copy to a new folder.')
    return backup.restore(options.id)


@app.post('/api/books/{pid}/trash')
def trash_project(pid: str):
    # Serialize with job enqueue and resume. Media, history and choices stay intact.
    with s.db(True) as c:
        if not c.execute('select 1 from active_projects where id=?', (pid,)).fetchone():
            raise ValueError('Project unavailable. Refresh the library.')
        if c.execute("select 1 from jobs where p=? and state in ('queued','running','pausing','stopping')",
                     (pid,)).fetchone():
            raise ValueError('Pause or finish active jobs before moving this project to Trash.')
        c.execute('insert into project_trash values(?,?)', (pid, s.stamp()))
    return True


@app.post('/api/books/{pid}/restore')
def restore_project(pid: str):
    with s.db(True) as c:
        if not c.execute('delete from project_trash where p=?', (pid,)).rowcount:
            raise ValueError('This project is no longer in Trash. Refresh the library.')
    return True

@app.post('/api/folders/{name}')
def open_folder(name: Literal['voices','output','scripts','music','sound_effects','books']):
    explorer = shutil.which('explorer.exe')
    if not explorer:
        raise ValueError('Windows Explorer is unavailable. Copy the folder path instead.')
    folder = s.mkdir(s.safe(name))
    # A fixed Explorer invocation with a local working directory, never a shell.
    subprocess.Popen([explorer, '.'], cwd=folder, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True

@app.post('/api/existing')
def existing():
    if not s.PLAN.is_file():
        raise ValueError('The full voice plan was not found in the configured root.')
    b = s.create(s.read(s.PLAN), legacy=True)
    enqueue(b['id'], Job(kind='scan'))
    return {'id': b['id']}

def upload(f, allowed):
    suffix = Path(f.filename or '').suffix.lower()
    if suffix not in allowed:
        raise ValueError('Expected ' + ', '.join(sorted(allowed)))
    folder = s.mkdir(s.HOME / 'imports' / s.uid())
    p = folder / ('original' + suffix)
    with p.open('xb') as out:
        shutil.copyfileobj(f.file, out)
    return p

@app.post('/api/import')
def import_book(file: UploadFile | None=None, title: str=Form(''), text: str=Form('')):
    if file:
        path = upload(file, {'.json', '.epub'})
        plan = s.epub(path) if path.suffix == '.epub' else s.read(path)
        b = s.create(plan, title, inferred=path.suffix == '.epub')
        s.asset(b['id'], 'source', path, Path(file.filename).name)
    else:
        pars = [x.strip() for x in text.splitlines() if x.strip()]
        if not pars:
            raise ValueError('Choose an EPUB or JSON, or paste chapter text.')
        b = s.create(dict(chapters={'1': s.chapter(pars)}, schema_version=1), title, inferred=True)
    return {'id': b['id']}

def audition_lines(chapters):
    """A small set of distinct spoken lines for each role, in preference order."""
    candidates = {}
    for chapter, rows in chapters.items():
        for row in rows:
            # Use the current spoken text, including edits and pronunciation rules.
            text = row['text'].strip()
            if len(text) > 240:
                # Keep an excerpt of unusually long imported paragraphs.
                text = re.sub(r'\s+\S*$', '', text[:240]).strip()
            if len(text.split()) > 36:
                text = next(s.chunks(text)).strip()
            if not any(c.isalnum() for c in text):
                continue
            candidates.setdefault(row['role'], {}).setdefault(text, int(chapter))

    def rank(text):
        # Prefer a complete line of dialogue over a fragment or short interjection.
        complete = text.rstrip('”’"\'»)]').endswith(('.', '?', '!'))
        return abs(len(text.split()) - 22) + (0 if complete else 6)

    return {
        role: [dict(text=text, chapter=lines[text]) for text in sorted(lines, key=rank)[:5]]
        for role, lines in candidates.items()
    }


@app.get('/api/books/{pid}')
def dashboard(pid: str):
    b = s.load(pid)
    voices = s.voices()
    available = {v['id']: v['hash'] for v in voices if v['available']}
    hashes = {role: available.get(voice) for role, voice in b['cast'].items()}
    rs = s.status(b, vh=hashes)
    chapters = []
    for n, xs in rs.items():
        complete = sum((bool(x['take']) for x in xs))
        bad = sum((x['status'] == 'review' or bool(x['flag']) or x['replacement_failed'] for x in xs))
        missing = {x['role'] for x in xs if not x['take'] and not s.silent(x)
                   and not hashes.get(x['role'])}
        chapters.append(dict(
            n=int(n), name=str(b['chapters'][n].get('name') or ''), total=len(xs),
            done=complete, bad=bad, unassigned=sorted(missing),
            inferred=sum(x['inferred'] for x in xs),
            bytes=sum(s.safe(x['path']).stat().st_size for x in xs if x['take']),
            estimated=sum(len(x['text'].split()) * 19200 for x in xs if not x['take'])
        ))
    b['roles'] = s.roles(b)
    b['speakerColors'] = s.speaker_colors(b['roles'])
    b['auditionLines'] = audition_lines(rs)
    b['chapterHeadings'] = dict(narrator=bool(hashes.get('narrator')), ready={n:a['id'] for n,a in headings.ready(b, hashes).items()})
    b['chapters'] = chapters
    b.pop('reviewed')
    b['assets'] = [dict(x, meta={k: v for k, v in x['meta'].items() if k != 'markers'}) for x in s.assets(pid)]
    b['history'] = s.query('select rev,at,note from history where p=? order by rev desc', pid)
    b['voices'] = voices
    return b

@app.get('/api/books/{pid}/plan')
def plan(pid: str):
    b = s.load(pid)
    return Response(s.dumps(dict(title=b['title'], schema_version=1, chapters=b['chapters'])), media_type='application/json', headers={'Content-Disposition': 'attachment; filename="Voice_Script.json"'})

@app.get('/api/books/{pid}/chapters/{n}')
def getchapter(pid: str, n: int):
    return s.status(s.load(pid), n)[str(n)]

@app.get('/api/books/{pid}/quality-review')
def quality_review(pid: str):
    """Return actionable issues in manuscript order, without changing the cast or takes."""
    b = s.load(pid)
    result = []
    for n, rows in sorted(s.status(b).items(), key=lambda entry: int(entry[0])):
        for x in rows:
            reasons = []
            if x['flag']:
                reasons.append('Flagged')
            if x['replacement_failed']:
                reasons.append('Replacement failed')
            if x['status'] == 'review':
                reasons.append('Needs a valid take')
            if x['inferred']:
                reasons.append('Check speaker')
            if reasons:
                result.append(dict(chapter=int(n), clip=x['id'], reasons=reasons))
    return dict(rev=b['rev'], issues=result)


@app.get('/api/books/{pid}/takes/{n}/{ident}')
def takes(pid: str, n: int, ident: str):
    b = s.load(pid)
    x = next((x for x in s.clips(b, n) if x['id'] == ident), None)
    if not x:
        raise ValueError('Unknown clip')
    key = s.speechkey(b, n, x, s.vhash(b))
    rows = s.query('select * from takes where p=? and ch=? and clip=? order by id desc', pid, n, ident)
    for t in rows:
        t['valid'] = s.valid(t)
        t['current'] = t['key'] == key
        t['meta'] = json.loads(t['meta'])
        t['history'] = s.query('select at,how from approvals where take=? order by at desc', t['id'])
        if t['valid']:
            t['seconds'] = len(s.book.read_pcm(s.safe(t['path']))) / 48000
            t['alias'] = t['meta'].get('reason') in ('transcript mismatch', 'word count mismatch') and s.alias_ok(x, t['meta'].get('heard', ''), t['seconds'])
    return rows

@app.post('/api/books/{pid}/approve')
def approve(pid: str, a: Approve):
    if busy(pid):
        raise ValueError('Finish the active job before choosing a take.')
    b = s.load(pid)
    if a.mode == 'alias':
        t = s.one('select * from takes where id=? and p=?', a.take, pid)
        if not any((x['id'] == a.take and x.get('alias') for x in takes(pid, a.chapter, t['clip']))):
            raise ValueError('Transcript or duration differs.')
    s.approval(b, a.chapter, a.take, a.mode)
    return True

@app.get('/api/books/{pid}/cast-matches')
def cast_matches(pid: str, source: str):
    target = s.load(pid)
    previous = s.load(source)
    return dict(source_rev=previous['rev'], target_rev=target['rev'],
                rows=s.cast_matches(target, previous), rules=s.pronunciation_matches(target, previous))


@app.post('/api/books/{pid}/edit')
def edit(pid: str, e: Edit):
    b = s.load(pid)
    if b['rev'] != e.rev:
        raise ValueError('This book changed in another window. Refresh before editing.')
    return s.edit(b, e.chapter, e.op, e.data)['rev']

@app.post('/api/voice')
def reference(file: UploadFile | None=None, name: str=Form(...), script: str=Form(...), start: float=Form(0), end: float=Form(0), parent: str=Form('')):
    if start < 0 or (end and (end <= start or end - start > 29)):
        raise ValueError('Check the trim range.')
    if file:
        source = upload(file, s.AUDIO)
    elif parent:
        source = Path(s.voice(parent)[0])
    else:
        raise ValueError('Choose a reference recording.')
    d = s.reference_dir(name.strip()[:90] or 'Reference')
    wav = d / 'reference.wav'
    s.convert(source, '-vn', '-ss', str(start), '-t', str(end - start if end else 30), '-ar', '24000', '-ac', '1', '-c:a', 'pcm_s16le', wav)
    (d / 'reference.txt').write_text(script.strip() + '\n', encoding='utf8')
    return s.addvoice(name.strip()[:90] or 'Reference', wav, script.strip(), source=s.rel(source), parent=parent)

@app.get('/api/voices/{v}/export')
def exportvoice(v: str):
    f, t = s.voice(v)
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        z.write(f, 'reference.wav')
        z.writestr('reference.txt', t + '\n')
    return Response(out.getvalue(), media_type='application/zip', headers={'Content-Disposition': 'attachment; filename="reference.zip"'})

@app.post('/api/books/{pid}/upload/{kind}')
def uploadmedia(pid: str, kind: Literal['cover', 'music', 'sfx', 'cues'], file: UploadFile):
    b = s.load(pid)
    if kind in sound.SOURCES:
        name=Path(file.filename or 'audio').name
        suffix=Path(name).suffix.lower()
        if suffix not in s.AUDIO:
            raise ValueError('Choose a supported audio file.')
        folder=s.mkdir(s.safe(sound.SOURCES[kind]))
        stem=re.sub(r'[^A-Za-z0-9 _.-]+','_',Path(name).stem).strip('. ')[:100] or 'sound'
        with tempfile.TemporaryDirectory(dir=folder) as td:
            tmp=Path(td)/('upload'+suffix)
            with tmp.open('xb') as output:
                shutil.copyfileobj(file.file,output)
            info=sound.describe(tmp)
            s.convert(tmp,'-t','1','-map','0:a:0','-f','null','-')
            f=s.safe(folder/(stem+suffix))
            if f.exists():
                f=s.safe(folder/(stem+'-'+s.uid()[:8]+suffix))
            os.link(tmp,f)
        return s.asset(pid,kind,f,f.name,**info)
    f = upload(file, {'cover': {'.jpg', '.jpeg', '.png'}, 'cues': {'.json'}}[kind])
    if kind == 'cues':
        data = s.read(f)
        if data.get('schema_version') != 1 or not data.get('cues'):
            raise ValueError('Expected a v1 music cue map.')
        for x in data['cues']:
            for k in ('start', 'end'):
                if x[k]['clip'] not in {i['id'] for i in s.clips(b, int(x[k]['chapter']))}:
                    raise ValueError('Missing cue clip.')
    if kind == 'cover':
        jpg = f.parent / 'cover.jpg'
        s.convert(f, '-frames:v', '1', '-vf', 'scale=1200:1200:force_original_aspect_ratio=decrease', jpg)
        f = jpg
    aid = s.asset(pid, kind, f, Path(file.filename).name)
    if kind == 'cover':
        b['cover'] = aid
        s.save(b, 'Cover artwork')
    return aid


class Placement(Model):
    id: str = Field(pattern=r'^[a-f0-9]{8,40}$')
    asset: str = Field(pattern=r'^[a-f0-9]{24}$')
    kind: Literal['music','sfx']
    clip: str = Field(max_length=40)
    name: str = Field(min_length=1,max_length=180)
    sha: str = Field(pattern=r'^[a-f0-9]{64}$')
    shift: float = Field(ge=0,le=86400)
    duration: float = Field(ge=.001,le=86400)
    trim: float = Field(ge=0,le=86400)
    gain: float = Field(ge=-60,le=0)
    fade_in: float = Field(ge=0,le=86400)
    fade_out: float = Field(ge=0,le=86400)
    muted: bool
    loop: bool
    duck: bool


class EffectReview(Model):
    rev: int
    chapter: int = Field(ge=1)
    clip: str = Field(max_length=40)
    id: str = Field(pattern=r'^[a-f0-9]{32}$')
    asset: str = ''
    sha: str = ''
    gain: float = Field(-15, ge=-60, le=0)
    shift: float = Field(0, ge=0, le=60)
    duration: float = Field(2, ge=.001, le=120)
    loop: bool = False
    take: int | None = None


@app.post('/api/books/{pid}/sound-suggestions')
def scan_effects(pid: str):
    return effects.scan(s.load(pid))


@app.post('/api/books/{pid}/sound-suggestions/{action}')
def review_effect(pid: str, action: Literal['accept', 'reject', 'restore', 'preview', 'remove', 'realign'],
                  item: EffectReview):
    b = s.load(pid)
    if b['rev'] != item.rev:
        raise ValueError('The book changed. Rescan before reviewing this line.')
    clip = next((x for x in s.clips(b, item.chapter) if x['id'] == item.clip), None)
    event = next((e for e, _ in effects.events(item.chapter, clip) if e['id'] == item.id), None) if clip else None
    if not event:
        raise ValueError('This suggestion no longer matches the script. Rescan the book.')

    n = str(item.chapter)
    cues = b.get('soundtrack', {}).get(n, [])
    placed = next((c for c in cues if c['id'] == item.id), None)
    rejected = set(b.get('rejected_sfx', []))
    if action == 'realign':
        if not placed or placed['kind'] != 'sfx' or placed['clip'] != item.clip:
            raise ValueError('Only scanner-owned cues on the original line can realign.')
        row = next(x for x in s.status(b, item.chapter)[n] if x['id'] == item.clip)
        timing = effects.timing_for_take(event, row)
        if timing['timing'] != 'whisper' or timing['take'] != item.take:
            raise ValueError('The selected take or word timing changed. Rescan first.')
        placed['shift'] = timing['shift']
    elif action == 'remove':
        if not placed or placed['kind'] != 'sfx':
            raise ValueError('No placement from this suggestion exists.')
        cues.remove(placed)
    elif placed:
        raise ValueError('This suggestion is already placed.')
    elif action in ('reject', 'restore'):
        if action == 'reject':
            rejected.add(item.id)
        else:
            rejected.discard(item.id)
        b['rejected_sfx'] = sorted(rejected)
    else:
        if item.id in rejected:
            raise ValueError('Restore the suggestion before using it.')
        asset = s.one("select name from assets where p=? and id=? and kind='sfx'", pid, item.asset)
        fade = min(.4, item.duration/4) if item.loop else 0
        cue = Placement(id=item.id, kind='sfx', clip=item.clip, asset=item.asset, sha=item.sha,
                        name=asset['name'][:180], trim=0, duration=item.duration, shift=item.shift,
                        gain=item.gain, loop=item.loop, fade_in=fade, fade_out=fade,
                        muted=False, duck=False).model_dump()
        path, info = sound.check_source(pid, cue)
        if not item.loop:
            cue['duration'] = min(item.duration, info['length'])
        if action == 'preview':
            row = next(x for x in s.status(b, item.chapter)[n] if x['id'] == item.clip)
            if not row['take']:
                raise ValueError('Generate or select narration for this line first.')
            return Response(effects.audition(s.safe(row['path']), path, cue), media_type='audio/wav')
        if len(cues) >= 2000 or any(c['clip'] == item.clip and c['asset'] == item.asset for c in cues):
            raise ValueError('Check existing cues before placing this effect again.')
        b.setdefault('soundtrack', {}).setdefault(n, []).append(cue)
    return dict(rev=s.save(b, f'SFX • {action} • {event["name"]} • {n}/{item.clip}')['rev'])


class Score(Model):
    rev: int
    cues: list[Placement] = Field(max_length=2000)

@app.post('/api/books/{pid}/sounds')
def sounds(pid: str):
    return sound.catalog(s.load(pid)['id'])

@app.post('/api/books/{pid}/sound/{n}')
def timeline(pid: str,n: int):
    b=s.load(pid)
    return dict(rev=b['rev'],cues=b.get('soundtrack',{}).get(str(n),[]),**sound.timeline(b,n))

@app.get('/api/books/{pid}/listen/{n}')
def listen(pid: str,n: int):
    b=s.load(pid)
    s.clips(b,n)
    return FileResponse(sound.guide(b['id'],n),media_type='audio/wav')

@app.post('/api/books/{pid}/sound/{n}/save')
def save_audio(pid:str,n:int,payload:Score):
    b=s.load(pid)
    if b['rev']!=payload.rev:
        raise ValueError('This book changed. Reopen the sound editor before saving.')
    ids={x['id'] for x in s.clips(b,n)}
    cues=[a.model_dump() for a in payload.cues]
    if len(set(c['id'] for c in cues))!=len(cues):
        raise ValueError('Duplicate cue IDs.')
    for c in cues:
        if c['clip'] not in ids:
            raise ValueError('Choose an existing speech clip.')
        if not c['muted']:
            sound.check_source(pid,c)
    b.setdefault('soundtrack',{})[str(n)]=cues
    return dict(rev=s.save(b,'Music & SFX • chapter '+str(n))['rev'])

@app.get('/api/assets/{aid}')
def details(aid: str):
    row = s.one("select meta from assets where id=? and kind='assembly'", aid)
    data = json.loads(row['meta'])
    data['colors'] = s.speaker_colors(m['role'] for m in data['markers'])
    return data

@app.get('/media/{kind}/{ident}')
def media(kind: Literal['voice', 'take', 'asset'], ident: str, download: bool=False):
    if kind == 'voice':
        path = Path(s.voice(ident)[0])
    elif kind == 'take':
        t = s.one('select * from takes where id=?', int(ident))
        if not s.valid(t):
            raise ValueError('Audio unavailable or changed.')
        path = s.safe(t['path'])
    else:
        path = s.safe(s.one('select path from assets where id=?', ident)['path'])
    if path.suffix.lower() not in s.AUDIO | {'.jpg', '.m4b', '.json', '.epub'}:
        raise ValueError('Unrecognized artifact.')
    return FileResponse(path, filename=path.name if download else None, media_type={'.m4b': 'audio/mp4', '.m4a': 'audio/mp4', '.wav': 'audio/wav'}.get(path.suffix.lower()))

# Source checkouts can still run the standalone editor before the first Vite build.
workspace_ready = all((WORKSPACE / name).is_file() for name in ('index.html', 'editor.html'))
if workspace_ready:
    app.mount('/studio', StaticFiles(directory=WORKSPACE, html=True))


@app.get('/')
def home(request: Request):
    if workspace_ready and 'book' in request.query_params:
        return FileResponse(WORKSPACE / 'editor.html')
    return FileResponse(EDITOR / 'index.html')
app.mount('/web', StaticFiles(directory=EDITOR))
if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=int(os.environ.get('STUDIO_PORT', 8765)), access_log=False)
