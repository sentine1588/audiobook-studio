"""Verified sample-accurate chapter assembly and versioned mastering."""
import json, wave, shutil, tempfile
from . import store as s
from . import soundtrack
from pathlib import Path
from .engine import mastering, speech as book
from .paths import EXAMPLES
from .store import RATE

def disk(path, need):
    if shutil.disk_usage(path).free < need + 32000000:
        raise ValueError(f'Free at least {(need + 32000000) / 2 ** 30:.2f} GiB for this job.')

def checkrows(rows):
    bad = [x['id'] for x in rows if not x['take'] or x['flag'] or x['inferred'] or x['replacement_failed']]
    if bad:
        raise ValueError('Resolve missing audio, failed replacements, speaker reviews and flags first. Clips ' + ', '.join(bad[:12]))

def pcm(x):
    raw = book.read_pcm(s.safe(x['path']))
    if book.digest(raw) != x['hash']:
        raise ValueError('Audio changed while assembling. Rescan.')
    return raw

def waveout(path):
    w = wave.open(str(path), 'wb')
    w.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
    return w

# All positions and inserted pauses use integer frames at the engine sample rate.
def emit(write, rows, base=0):
    markers = []
    total = base
    for x in rows:
        if not x['take']:
            continue
        gap = x['ms'] if markers else 0
        n = round(RATE * gap / 1000)
        write(bytes(2 * n))
        total += n
        data = pcm(x)
        markers.append(dict(id=x['id'], role=x['role'], text=x['text'], start=total / RATE, end=(total + len(data) // 2) / RATE, sample=total, ms=gap, why=x['why'], take=x['take'], heard=x['heard']))
        write(data)
        total += len(data) // 2
    if not markers:
        raise ValueError('There are no verified clips in this chapter yet.')
    return (markers, total)

def chapter(b, n, rows, folder, partial):
    if not partial:
        checkrows(rows)
    path = folder / f"Chapter_{n:02d}{('_partial' if partial else '')}.wav"
    with waveout(path) as w:
        marks, total = emit(w.writeframesraw, rows)
    timing = path.with_name(path.stem + '_timing.tsv')
    gaps = path.with_name(path.stem + '_gaps.tsv')
    with timing.open('w', encoding='utf8') as f, gaps.open('w', encoding='utf8') as g:
        print('previous_id\tnext_id\tgap_ms\ttype', file=g)
        for i, m in enumerate(marks):
            print(f"{m['start']:.6f}", m['id'], m['role'], ' '.join(m['text'].split()), file=f, sep='\t')
            if i:
                print(marks[i - 1]['id'], m['id'], m['ms'], m['why'], file=g, sep='\t')
    meta = dict(ch=n, partial=partial, markers=marks, seconds=total / RATE, rev=b['rev'], signature=s.digest([(x['hash'], x['ms']) for x in rows]))
    book.save_json(path.with_suffix('.json'), meta)
    s.asset(b['id'], 'assembly', path, **meta)

def music(path, folder, o, level):
    s.mkdir(folder)
    # Restrict user input before passing PCM to the engine loop builder.
    raw = folder / 'source.wav'
    s.convert(path, '-vn', '-ac', '2', '-ar', '48000', '-c:a', 'pcm_s16le', raw)
    if o['loop']:
        return mastering.music_loop(raw, folder, level)
    out = folder / 'once.wav'
    mastering.ffmpeg('-i', raw, '-af', f'loudnorm=I={level}:TP=-6:LRA=11,aresample=48000', '-ac', '2', out)
    return out

def spans(b, o, index, seconds, offset):
    if not o['action']:
        return []
    data = s.read(s.getasset(b['id'], o['cues'], 'cues')) if o['cues'] else json.loads((EXAMPLES / 'Heirs_Music_Cues.json').read_text())
    if not o['cues'] and b['id'] != 'existing':
        raise ValueError('Upload a cue map for this book.')
    out = []
    for c in data['cues']:
        a, z = (c['start'], c['end'])
        na, nz = (int(a['chapter']), int(z['chapter']))
        if not any((na <= k <= nz for k in index)):
            continue

        def point(n, x, end):
            if n not in index:
                return seconds + 10 if end else -10
            if 'paragraph' in x and (not any((t['id'] == x['clip'] and t['par'] == x['paragraph'] for t in s.clips(b, n)))):
                raise ValueError('Cue no longer matches the plan. Review ' + x['clip'])
            return index[n][x['clip']]['end' if end else 'start'] - offset
        start = point(na, a, False)
        stop = point(nz, z, True)
        if stop <= 0 or start >= seconds:
            continue
        if start >= stop or (out and start < out[-1][1]):
            raise ValueError('Action cues must be ordered without overlaps.')
        out.append((start, stop, max(0.05, float(c.get('fade_in_seconds', 2.5))), max(0.05, float(c.get('fade_out_seconds', 3.5)))))
    return out

def speech_input(path):
    # Whole books can exceed the 32-bit RIFF chunk size. The scratch file is
    # the exact 16-bit little-endian mono sample stream used by emit().
    return ['-f', 's16le', '-ar', str(RATE), '-ac', '1', '-i', path]


def encode(b, o, dry, meta, duration, out, temp, index, offset, stems):
    args = speech_input(dry) + ['-f', 'ffmetadata', '-i', meta]
    num = 2
    vf = f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,loudnorm=I={o['speech']}:TP=-2:LRA=11,aresample=48000"
    if o['music'] or True in stems:
        vf += ',asplit=2[v][key];'
    elif stems:
        vf += '[v];'
    if o['music']:
        beds = [o['music']] + ([o['action']] if o['action'] else [])
        cues = spans(b, o, index, duration, offset)
        expr = '0' + ''.join((f'+max(0,min(1,min((t-({a:.6f}))/{u:.5f},({z:.6f}-t)/{v:.5f})))' for a, z, u, v in cues))
        for i, aid in enumerate(beds):
            path = music(s.getasset(b['id'], aid, 'music'), temp / str(i), o, o['level'] if not i else o['action_level'])
            with wave.open(str(path)) as w:
                length = w.getnframes() / w.getframerate()
            if o['loop']:
                args += ['-stream_loop', '-1']
            seek = o['offset'] + (offset if o['loop'] else 0)
            if not o['loop'] and seek >= length:
                raise ValueError('Music offset is past the track end.')
            args += ['-ss', str(seek % length), '-i', path]
            vf += f'[{num}:a]apad,atrim=duration={duration:.6f},asetpts=PTS-STARTPTS'
            if len(beds) > 1:
                vf += ",volume='" + ('1-(' + expr + ')' if i == 0 else expr) + "':eval=frame"
            vf += f'[bed{i}];'
            num += 1
        vf += '[bed0][bed1]amix=inputs=2:normalize=0,' if len(beds) > 1 else '[bed0]'
        fade = min(4.0, duration / 4)
        vf += f'afade=t=in:d={min(2.0, fade)},afade=t=out:st={duration - fade}:d={fade}[bed];'
    inputs=['[v]']
    for duck,path in stems.items():
        args += ['-f','f32le','-ar','48000','-ac','2','-i',path]
        vf += f'[{num}:a]aformat=channel_layouts=stereo[fx{int(duck)}];'
        num+=1
    if o['music'] or True in stems:
        if o['music'] and True in stems:
            vf += '[bed][fx1]amix=inputs=2:normalize=0[together];'
            music_in='[together]'
        else:
            music_in='[bed]' if o['music'] else '[fx1]'
        vf += f"{music_in}[key]sidechaincompress=threshold={o['threshold']}:ratio={o['ratio']}:attack={o['attack']}:release={o['release']}[duck];"
        inputs.append('[duck]')
    if False in stems:
        inputs.append('[fx0]')
    if len(inputs)>1:
        vf += ''.join(inputs)+f'amix=inputs={len(inputs)}:duration=first:normalize=0'
    vf += ',alimiter=limit=0.89:level=0:latency=1[out]'
    art = bool(b['cover'] and out.suffix != '.wav')
    if art:
        args += ['-i', s.getasset(b['id'], b['cover'], 'cover')]
    args += ['-filter_complex', vf, '-map', '[out]']
    if art:
        args += ['-map', f'{num}:v:0', '-c:v', 'copy', '-disposition:v:0', 'attached_pic']
    args += ['-map_metadata', '1', '-map_chapters', '1', '-t', f'{duration:.6f}', '-metadata', 'title=' + b['title'], '-metadata', 'artist=' + b['author'], '-metadata', 'album=' + (b['series'] or b['title']), '-metadata', 'genre=Audiobook', '-ar', '48000', '-ac', '2']
    if out.suffix == '.wav':
        args += ['-c:a', 'pcm_s16le', '-rf64', 'auto']
    elif out.suffix == '.mp3':
        args += ['-c:a', 'libmp3lame', '-b:a', '192k', '-id3v2_version', '3']
    else:
        args += ['-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', '-f', 'mp4']
    mastering.ffmpeg(*args, out)

def build(b, o, kind, folder, check, publish):
    pid = b['id']
    nums = o['chapters']
    vh = s.vhash(b)
    rows = {}
    for n in nums:
        check(phase='Verifying audio', chapter=n)
        rows[n] = s.status(b, n, vh)[str(n)]
        if kind != 'partial':
            checkrows(rows[n])
    size = sum((s.safe(x['path']).stat().st_size for xs in rows.values() for x in xs if x['path']))
    multiplier = 6 if o['format'] == 'wav' and kind == 'master' else 2
    if o['dry'] and kind in ('master', 'preview'):
        multiplier += 1
    disk(folder, size * multiplier + sum((s.getasset(pid, o[k], 'music').stat().st_size * 20 for k in ('music', 'action') if o[k])))
    if kind in ('partial', 'assemble'):
        for i, n in enumerate(nums):
            check(phase='Assembling', chapter=n, done=i, total=len(nums))
            chapter(b, n, rows[n], folder, kind == 'partial')
        check(done=len(nums))
        return
    preview = kind == 'preview'
    heads = {a['meta']['ch']: a for a in s.assets(pid, 'heading')}
    with tempfile.TemporaryDirectory(dir=folder) as d:
        temp = Path(d)
        dry = temp / 'speech.s16le'
        marks = []
        total = 0
        index = {}
        with dry.open('wb') as w:
            for i, n in enumerate(nums):
                check(phase='Assembling speech', chapter=n, done=i, total=len(nums))
                start = total
                if o['headings']:
                    h = heads.get(n)
                    if not h or h['meta']['voice'] != vh.get('narrator'):
                        raise ValueError(f'No matching verified announcement for chapter {n}.')
                    data = book.read_pcm(s.safe(h['path']))
                    if book.digest(data) != h['meta']['hash']:
                        raise ValueError('Announcement changed.')
                    w.write(data)
                    w.write(bytes(RATE))
                    total += len(data) // 2 + RATE // 2
                ms, total = emit(w.write, rows[n], total)
                index[n] = {m['id']: m for m in ms}
                if i < len(nums) - 1:
                    gap = round(o['gap'] * RATE)
                    w.write(bytes(2 * gap))
                    total += gap
                marks.append((n, start, total))
        offset = 0
        if preview:
            src = dry
            dry = temp / 'selection.s16le'
            a = round(o['start'] * RATE)
            total = min(total - a, round(o['length'] * RATE))
            if total <= 0:
                raise ValueError('Preview begins after the chapter ends.')
            with src.open('rb') as f:
                f.seek(2 * a)
                dry.write_bytes(f.read(2 * total))
            src.unlink()
            offset = a / RATE
            marks = [(nums[0], 0, total)]
        if dry.stat().st_size != 2 * total:
            raise ValueError('Incomplete speech data.')
        seconds = total / RATE
        meta = temp / 'chapters.ffmeta'
        meta.write_text(';FFMETADATA1\n' + ''.join((f'[CHAPTER]\nTIMEBASE=1/{RATE}\nSTART={a}\nEND={z}\ntitle=Chapter {n}\n' for n, a, z in marks)), encoding='utf8', newline='\n')
        out = temp / (f'Preview_{nums[0]:02}.m4a' if preview else 'Audiobook.' + o['format'])
        check(phase='Mixing and encoding')
        events=soundtrack.schedule(b,o,index,seconds,offset)
        stems=soundtrack.buses(events,temp,seconds,check)
        encode(b, o, dry, meta, seconds, out, temp, index, offset,stems)
        check(phase='Checking export')
        info = json.loads(s.run('ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', out))
        if not any((x['codec_type'] == 'audio' and x['channels'] == 2 and (x['sample_rate'] == '48000') for x in info['streams'])) or abs(float(info['format']['duration']) - seconds) > 0.5:
            raise ValueError('Export stream or duration mismatch')
        if out.suffix in ('.m4a', '.m4b'):
            mastering.verify(out, marks, seconds)
        if o['dry']:
            check(phase='Saving speech')
            disk(temp, dry.stat().st_size)
            speech = temp / 'Speech.wav'
            # Stream copy preserves the exact source samples and only switches
            # from regular WAV to RF64 when the output outgrows RIFF.
            mastering.ffmpeg(*speech_input(dry), '-c:a', 'copy', '-rf64', 'auto', speech)
            check(phase='Checking export')
        book.save_json(temp / 'mix.json', dict(options=o, soundtrack=[dict(chapter=e['n'],start=e['onset']/48000,end=e['end']/48000,**e['c']) for e in events], markers=marks, seconds=seconds, revision=b['rev'], timing=index))
        with publish() as conn:
            final = folder / out.name
            out.replace(final)
            meta.replace(folder / meta.name)
            (temp / 'mix.json').replace(folder / 'mix.json')
            s.asset(pid, kind, final, conn=conn, job=o['job'], seconds=seconds, chapters=nums, settings=o, rev=b['rev'])
            if o['dry']:
                dest = folder / 'Speech.wav'
                speech.replace(dest)
                s.asset(pid, 'dry', dest, conn=conn, job=o['job'], seconds=seconds)
        print(f'Verified {final.name} • {seconds:.2f} seconds', flush=True)
