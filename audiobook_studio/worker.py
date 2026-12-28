"""One isolated job. Qwen uses the bundle's own spawned GPU worker."""
import os, sys, traceback, time, contextlib, json
from . import store as s
from .engine import batch, speech as book
from .engine.studio_platform import lock_exclusive
os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1')

class Stopped(Exception):
    pass


def finish(conn, i, stats, state, error=''):
    current = conn.execute('select state from jobs where id=?', (i,)).fetchone()[0]
    if current in ('pausing', 'stopping'):
        state = 'paused' if current == 'pausing' else 'cancelled'
        error = ''
    conn.execute('update jobs set state=?,stats=?,ended=?,error=? where id=?',
                 (state, s.dumps(stats), s.stamp(), error, i))


class FlashEngine(book.Engine):

    def run(self, job):
        group, paths, seed, timeout = job
        if len(group) != 1:
            raise ValueError('Flash mode requires a single clip.')
        x = group[0]
        start = time.monotonic()
        k, v = super().run((x['role'], x['text'], seed, paths[0], timeout))
        if k != 'ok':
            return (k, v)
        return ('ok', dict(rows=[dict(id=x['id'], seconds=v)], qwen_seconds=time.monotonic() - start, peak_reserved_gib=0.0))

def engine_for(b, refs):
    if b['attention'] == 'flash_attention_2':
        return FlashEngine(book.worker, refs, 'flash_attention_2')
    return book.Engine(batch.batch_worker, refs)

# Commit accepted rows independently and divide only failures into smaller batches.
def adaptive(engine, hear, items, size, directory, check, commit):
    active = size

    def attempt(group, tries=0):
        nonlocal active
        check(batch=len(group), current=group[0]['id'], phase='Generating')
        paths = [directory / (x['id'] + '-' + s.uid() + '.wav') for x in group]
        rows, stats = batch.evaluate(engine, group, paths, hear, 120 if len(group) > 1 else 60)
        retry = []
        for row, path in zip(rows, paths, strict=True):
            x = row['item']
            if row['reason'] in ('transcript mismatch', 'word count mismatch') and s.alias_ok(x, row['heard'], row['seconds']):
                row.update(original_rejection=row['reason'], reason='', spelling_verified=True)
            if row['reason']:
                retry.append(x)
                print('Retry', x['id'], row['reason'], flush=True)
        commit(rows, paths, stats, len(group) == 1 and tries == 2)
        if retry and len(group) > 1:
            half = max(1, len(group) // 2)
            if len(retry) == len(group) and all((r['seconds'] == 0 for r in rows)):
                active = min(active, half)
            for sub in batch.batches(retry, half):
                attempt(sub)
        elif retry and tries < 2:
            attempt(retry, tries + 1)
    ordered = batch.ordered(items)
    i = 0
    while i < len(items):
        group = ordered[i:i + active]
        attempt(group)
        i += len(group)

def generate_headings(b, nums, folder, job, check, stats):
    from . import headings
    vh = s.vhash(b)
    voice = vh.get('narrator')
    if not voice:
        raise ValueError('Assign an available narrator in Voice Studio.')
    cached = headings.ready(b, vh)
    done = sum(n in cached for n in nums)
    stats.update(total=len(nums), done=done, failed=0, failed_clips=[])
    if done == len(nums):
        print('All selected chapter announcements are verified.', flush=True)
        return
    check(phase='Loading Whisper', total=len(nums), done=done)
    hear = book.recognizer('gpu')
    ref = s.voice(b['cast']['narrator'])
    if book.similarity(ref[1], hear(ref[0])) < 0.72:
        raise ValueError('Check the reference transcript for narrator.')
    engine = engine_for(b, {'narrator': ref})
    try:
        for n in nums:
            if n in cached:
                continue
            text = headings.transcript(n)
            item = dict(id=f'chapter-{n:02d}', role='narrator', text=text)
            for attempt in range(3):
                check(phase='Generating chapter announcement', chapter=n, current=item['id'])
                path = folder / (item['id'] + '-' + s.uid() + '.wav')
                result, data = engine.run(([item], [str(path)], int.from_bytes(os.urandom(4), 'big'), 60))
                if result != 'ok':
                    engine.close()
                    print(f'Chapter {n}: {data}', flush=True)
                    continue
                row = data['rows'][0]
                if row.get('reason') or row.get('id') != item['id'] or not path.is_file():
                    continue
                pcm = book.read_pcm(path)
                seconds = len(pcm) / 2 / book.RATE
                heard = hear(path) if seconds < 29 else ''
                if not headings.verified(n, heard, seconds):
                    print(f'Chapter {n}: announcement did not match number ({heard})', flush=True)
                    continue
                check(phase='Saving verified announcement', chapter=n)
                meta = dict(ch=n, voice=voice, hash=book.digest(pcm), text=text, heard=heard, seconds=seconds,
                            generation='studio-heading-v1', renderer=book.RENDERER, model=book.MODEL,
                            attention=b['attention'], job=job['id'])
                book.save_json(path.with_suffix('.json'), meta)
                s.asset(b['id'], 'heading', path, f'Chapter {n} announcement', **meta)
                print(f'Chapter {n}: announcement verified', flush=True)
                break
            else:
                stats['failed'] += 1
                stats['failed_clips'].append(item['id'])
            stats['done'] += 1
            check()
    finally:
        engine.close()


def run_job(job, b, o, check, stats):
    from . import mix
    kind = job['kind']
    pid = b['id']
    nums = o['chapters']
    stats['run_count'] = stats.get('run_count', 0) + 1
    if kind == 'scan':
        check(phase='Checking legacy PCM and signatures')
        s.scan(b, job['id'])
        return
    if kind != 'design':
        folder = s.output_dir(b, job)
    if kind == 'headings':
        generate_headings(b, nums, folder, job, check, stats)
        return
    if kind in ('assemble', 'partial', 'preview', 'master'):
        o=dict(o,job=job['id'])
        @contextlib.contextmanager
        def publish():
            # A cancel/pause either wins before this transaction or sees a
            # completed job. Both export assets become visible together.
            check(phase='Publishing export', done=len(nums), total=len(nums))
            with s.db(True) as conn:
                current = conn.execute('select state from jobs where id=?', (job['id'],)).fetchone()[0]
                if current != 'running':
                    raise Stopped(current)
                yield conn
                finish(conn, job['id'], stats, 'complete')

        mix.build(b, o, kind, folder, check, publish)
        return kind in ('preview', 'master')
    if kind in ('design', 'clone'):
        isdesign = kind == 'design'
        name = o['name']
        text = o['text'].strip()
        if not text:
            raise ValueError('Provide test dialogue.')
        if isdesign:
            prompt = o['prompt'].strip()
            if not prompt:
                raise ValueError('Enter a delivery prompt.')
            engine = book.Engine(book.design_worker)
        else:
            engine = book.Engine(book.worker, {'custom': s.voice(o['voice'])})
        check(phase='Loading Whisper')
        hear = book.recognizer('gpu')
        count = o['count'] if isdesign else 1
        try:
            for i in range(stats.get('done', 0), count):
                check(phase='Voice audition', total=count, current=chr(65 + i))
                seed = int.from_bytes(os.urandom(4), 'big')
                if isdesign:
                    option = f"design-{job['id']:04d}-{chr(65+i)}"
                    path = s.reference_dir(name, option) / 'reference.wav'
                else:
                    path = folder / 'test.wav'
                result, sec = engine.run((prompt if isdesign else 'custom', text, seed, str(path), 60))
                if result != 'ok':
                    raise ValueError(str(sec))
                heard = hear(path) if sec < 29 else ''
                reason = book.grade({'text': text}, sec, heard)
                if isdesign:
                    path.with_suffix('.txt').write_text(text, encoding='utf8')
                    s.addvoice(name, path, text, prompt=prompt + book.STYLE, seed=seed, option=chr(65 + i), model=book.DESIGN_MODEL, attention='sdpa', heard=heard, reason=reason, job=job['id'])
                else:
                    s.asset(pid, 'clone', path, name + ' • test', voice=o['voice'], heard=heard, text=text, reason=reason, seed=seed)
                print(chr(65 + i), reason or 'Transcript passed', heard, flush=True)
                stats['done'] = i + 1
        finally:
            engine.close()
        return
    vh = s.vhash(b)
    work = {}
    reset = set(o['ids'])
    done = set()
    failed = set()
    # A valid take from this job is itself a durable success checkpoint, even
    # after a crash between recording the take and updating progress.
    protected = set()
    if reset:
        newer = 'id > ?' if 'approval_id' in stats else 'at >= ?'
        protected = {r['key'] for r in s.query(
            'select key from approvals where p=? and ' + newer,
            pid, stats.get('approval_id', job['created']))}
    stats.update(failed=0, failed_clips=[])
    for n in nums:
        rows = s.status(b, n, vh)[str(n)]
        todo = []
        for item, r in zip(s.clips(b, n), rows, strict=True):
            if reset and item['id'] not in reset:
                continue
            entry = f"{n}/{item['id']}"
            if kind == 'render' and r['take']:
                if r['take_job'] == job['id'] or (reset and s.speechkey(b, n, item, vh) in protected):
                    done.add(entry)
                    continue
                if not reset:
                    continue
            if s.silent(item):
                if kind == 'render':
                    path = folder / (s.uid() + '.wav')
                    pcm = bytes(round(s.RATE * 0.15) * 2)
                    book.write_pcm(path, pcm)
                    s.record(b, n, item, vh, path, dict(item=item, hash=book.digest(pcm), seconds=0.15, reason='Punctuation pause', job=job['id']), True)
                    done.add(entry)
                continue
            todo.append(item)
        work[n] = todo
    total = sum(map(len, work.values())) + len(done)
    stats.update(done=len(done), total=total)
    roles = {x['role'] for xs in work.values() for x in xs}
    if not roles:
        print('No speech pending. Verified takes have been reused.', flush=True)
        return
    missing = sorted((r for r in roles if not vh.get(r)))
    if missing:
        raise ValueError('Assign references in Voice Studio for ' + ', '.join(missing))
    refs = {r: s.voice(b['cast'][r]) for r in roles}
    check(phase='Loading Whisper', total=total, done=len(done))
    hear = book.recognizer('gpu')
    for r, (f, t) in refs.items():
        check(phase='Checking ' + r)
        if book.similarity(t, hear(f)) < 0.72:
            raise ValueError('Check the reference transcript for ' + r)
    engine = engine_for(b, refs)
    size = o['batch']
    if b['attention'] != 'sdpa':
        if kind == 'benchmark':
            raise ValueError('Switch to SDPA to benchmark native batches.')
        size = 1
    try:
        if not size or kind == 'benchmark':
            check(phase='Benchmarking')

            class Checked:

                def run(self, j):
                    check(batch=len(j[0]))
                    return engine.run(j)

                def close(self):
                    engine.close()
            report = batch.benchmark(Checked(), refs, batch.sample(work, nums), hear, folder, 120)
            s.asset(pid, 'benchmark', next(folder.glob('batch_benchmark/*/summary.json')), results=report['results'], selected=report['selected_size'])
            size = report['selected_size']
            if kind == 'benchmark':
                return
        for n, xs in work.items():
            if not xs:
                continue
            check(chapter=n, phase='Preparing batch')
            dest = s.mkdir(folder / str(n) / 'takes')

            def commit(rows, paths, metrics, last):
                for row, path in zip(rows, paths, strict=True):
                    item = row['item']
                    good = not row['reason']
                    if path.is_file():
                        row['hash'] = book.digest(book.read_pcm(path))
                        book.save_json(path.with_suffix('.json'), row)
                    elif good:
                        raise RuntimeError('Missing generated WAV')
                    row['job'] = job['id']
                    s.record(b, n, item, vh, path if path.is_file() else None, row, good)
                    with (dest.parent / 'attempts.jsonl').open('a', encoding='utf8') as f:
                        print(s.dumps(row), file=f)
                    if good or last:
                        done.add(f"{n}/{item['id']}")
                    label = 'accepted' if good else 'rejected'
                    stats[label] = stats.get(label, 0) + 1
                    if not good and last:
                        failed.add(f"{n}/{item['id']}")
                    elif not good:
                        stats['retries'] = stats.get('retries', 0) + 1
                stats.update(done=len(done), failed=len(failed), failed_clips=sorted(failed),
                             calls=stats.get('calls', 0) + 1)
                for k in ('qwen_seconds', 'verification_seconds'):
                    stats[k] = stats.get(k, 0) + metrics[k]
                print(f"Chapter {n} • {len(done)}/{total} • batch {len(rows)} • {metrics['qwen_seconds']:.2f}s Qwen • {metrics['verification_seconds']:.2f}s verification", flush=True)
                book.save_json(dest.parent / 'metrics.json', stats)
                check()
            adaptive(engine, hear, xs, size, dest, check, commit)
    finally:
        engine.close()

@contextlib.contextmanager
def locks():
    with contextlib.ExitStack() as stack:
        for p in (s.HOME / 'gpu.lock', s.mkdir(s.LEGACY) / 'render.lock', s.ROOT / 'output/heirs_v3_3/render.lock'):
            if not p.parent.is_dir():
                continue
            f = stack.enter_context(s.safe(p).open('a'))
            try:
                lock_exclusive(f)
            except BlockingIOError:
                raise ValueError('Another renderer is active. Finish it and resume this job.')
        yield

def main(i, attempt=None):
    job = s.one('select * from jobs where id=?', i)
    if attempt is None:
        attempt = job['attempt']
    try:
        with s.worker_attempt(i, attempt):
            execute_job(job)
    except s.StaleAttempt:
        print('This job attempt is no longer active.', flush=True)


def execute_job(job):
    i = job['id']
    stats = json.loads(job['stats'])
    start = time.monotonic()
    prev = stats.get('elapsed', 0)

    def check(**kw):
        stats.update(kw, elapsed=prev + time.monotonic() - start)
        s.execute('update jobs set stats=? where id=?', s.dumps(stats), i)
        st = s.one('select state from jobs where id=?', i)['state']
        if st != 'running':
            raise Stopped(st)
    state = 'complete'
    err = ''
    try:
        with locks():
            check(phase='Starting')
            b = s.load(job['p'])
            if job['rev'] != b['rev']:
                raise ValueError('Project changed. Start a fresh job.')
            if run_job(job, b, json.loads(job['opts']), check, stats):
                return  # Export publication already committed the terminal state.
            if stats.get('failed'):
                state = 'review'
    except s.StaleAttempt:
        raise
    except Stopped as e:
        state = 'paused' if str(e) == 'pausing' else 'cancelled'
    except (Exception, SystemExit) as e:
        traceback.print_exc()
        state = 'failed'
        err = str(e) or type(e).__name__
    stats['elapsed'] = prev + time.monotonic() - start
    with s.db(True) as conn:
        finish(conn, i, stats, state, err)
if __name__ == '__main__':
    main(int(sys.argv[1]), int(sys.argv[2]))
