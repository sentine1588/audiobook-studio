"""Clip-relative sound placements and bounded-memory, stereo mixing."""
import functools
import hashlib
import json
import math
import os
import shutil
import tempfile
import wave
from collections import defaultdict
from pathlib import Path
import numpy as np
from . import store as s

HZ = 48000
SOURCES = {'music': 'music', 'sfx': 'sound_effects'}

@functools.lru_cache(maxsize=800)
def probe(path, modified, size):
    info = json.loads(s.run('ffprobe','-v','error','-protocol_whitelist','file,pipe',
        '-format_whitelist','wav,mp3,flac,mov,ogg,aac,matroska,webm,aiff,mp4,m4a',
        '-select_streams','a:0','-show_entries','stream=duration:format=duration','-of','json',path,timeout=12))
    streams = info.get('streams',[])
    if not streams:
        raise ValueError('No audio stream.')
    length = float(streams[0].get('duration') or info.get('format',{}).get('duration',0))
    if not math.isfinite(length) or not .001 <= length <= 86400:
        raise ValueError('Could not determine a usable length.')
    with path.open('rb') as f:
        sha = hashlib.file_digest(f,'sha256').hexdigest()
    return dict(length=length, sha=sha)

def describe(path):
    p=s.safe(path)
    stat=p.stat()
    return probe(p,stat.st_mtime_ns,stat.st_size)

def catalog(pid):
    """Expose existing imported assets and register shared folder files once per book."""
    known = {a['path']:a for a in s.query("select * from assets where p=? and kind in ('music','sfx')",pid)}
    rows=[]
    issues=[]
    for kind,folder in SOURCES.items():
        for path in sorted(s.safe(folder).glob('**/*')):
            if path.suffix.lower() not in s.AUDIO or path.is_symlink() or not path.is_file():
                continue
            rel=s.rel(path)
            if rel not in known:
                aid=s.asset(pid,kind,path)
                known[rel]=dict(id=aid,name=path.name,kind=kind)
    for rel,a in known.items():
        try:
            rows.append(dict(id=a['id'],name=a['name'],kind=a['kind'],**describe(rel)))
        except (ValueError, OSError, s.subprocess.SubprocessError) as e:
            issues.append(a['name']+' • '+str(e)[:140])
    return dict(sounds=sorted(rows,key=lambda a:a['name'].lower()),issues=issues)

def getpath(pid,c):
    return s.getasset(pid,c['asset'],c['kind'])

def check_source(pid,c):
    path=getpath(pid,c)
    if not path.is_file():
        raise ValueError('Missing sound file. Replace or mute '+c['name'])
    info=describe(path)
    if info['sha'] != c['sha']:
        raise ValueError('Sound file changed. Replace or mute '+c['name'])
    if c['trim'] >= info['length']:
        raise ValueError('Source start exceeds the length of '+c['name'])
    return path,info

def guide(pid,n):
    """One replaceable, dry listening copy per chapter. Never a take."""
    return s.safe(s.HOME/'listening'/pid/f'{int(n)}.wav')

def timeline(b,n):
    from . import mix
    rows=s.status(b,n)[str(n)]
    missing=[r['id'] for r in rows if not r['take']]
    if not any(r['take'] for r in rows):
        return dict(markers=[],seconds=0,peaks=[],missing=missing,colors={})
    target=guide(b['id'],n)
    s.mkdir(target.parent)
    with tempfile.TemporaryDirectory(dir=target.parent) as td:
        tmp=Path(td)/'dry.wav'
        with mix.waveout(tmp) as w:
            markers,total=mix.emit(w.writeframesraw,rows)
        with wave.open(str(tmp),'rb') as w:
            peaks=[]
            step=max(1,math.ceil(total/6000))
            while raw:=w.readframes(step*512):
                part=np.frombuffer(raw,dtype='<i2')
                peaks.extend((np.abs(np.pad(part.astype('i'),(0,-len(part)%step))).reshape(-1,step).max(axis=1)/32768).round(4).tolist())
        os.replace(tmp,target)
    return dict(markers=markers,seconds=total/s.RATE,peaks=peaks,missing=missing,
                colors=s.speaker_colors(m['role'] for m in markers))

def schedule(b,opts,index,duration,offset):
    """Integer samples in the output timebase. A preview can begin mid-fade."""
    if not opts.get('placed',True):
        return []
    start=round(offset*HZ)
    stop=start+round(duration*HZ)
    out=[]
    for n,timing in index.items():
        chapter_end=round(max(m['end'] for m in timing.values())*HZ)
        for cue in b.get('soundtrack',{}).get(str(n),[]):
            if cue['muted']:
                continue
            if cue['clip'] not in timing:
                raise ValueError(f"Chapter {n}: place {cue['name']} again. Clip {cue['clip']} was removed.")
            onset=round((timing[cue['clip']]['start']+cue['shift'])*HZ)
            if onset>=chapter_end:
                raise ValueError(f"Chapter {n}: move {cue['name']} inside the chapter.")
            end=min(chapter_end,onset+round(cue['duration']*HZ))
            if onset>=stop or end<=start:
                continue
            path,info=check_source(b['id'],cue)
            out.append(dict(n=n,c=cue,path=path,info=info,onset=onset-start,end=end-start))
    return out

def place(bus,audio,event):
    """Mix a single clip without allocating silence for its start delay."""
    c=event['c']
    trim=round(c['trim']*HZ)
    length=len(audio)-trim
    if length<1:
        raise ValueError('Trim starts after the decoded audio ends: '+c['name'])
    start=event['onset']
    stop=event['end'] if c['loop'] else min(event['end'],start+length)
    fade_in=max(1,round(c['fade_in']*HZ))
    fade_out=max(1,round(c['fade_out']*HZ))
    gain=10**(c['gain']/20)
    cross=min(round(.02*HZ),length//4) if c['loop'] else 0
    loop_len=length-cross
    for a in range(max(0,start),min(stop,len(bus)),65536):
        z=min(a+65536,stop,len(bus))
        pos=np.arange(a-start,z-start)
        env=np.minimum(1.,np.minimum((pos+1)/fade_in,(stop-start-pos)/fade_out))
        if not c['loop']:
            block=audio[trim+a-start:trim+z-start]
        else:
            idx=np.where(pos<length,pos,cross+(pos-length)%loop_len)
            block=audio[trim+idx]
            seam=idx>=loop_len
            if seam.any():
                j=idx[seam]-loop_len
                t=((j+1)/(cross+1))[:,None]
                block[seam]=block[seam]*(1-t)+audio[trim+j]*t
        bus[a:z]+=block*(gain*env[:,None])

def buses(events,temp,duration,check):
    """At most two sparse stereo stems and one decoded source on disk."""
    groups=defaultdict(list)
    for e in events:
        groups[e['path']].append(e)
    paths={}
    frames=round(duration*HZ)
    for i,(path,group) in enumerate(groups.items()):
        check(phase=f'Layering sound {i+1} of {len(groups)}')
        info=group[0]['info']
        need=HZ*8*(info['length']+sum((min(e['end'],frames)-max(0,e['onset']))/HZ for e in group))
        if shutil.disk_usage(temp).free<need+32000000:
            raise ValueError('Insufficient space to mix the selected sounds.')
        raw=temp/'source.f32'
        s.convert(path,'-map','0:a:0','-vn','-ac','2','-ar',str(HZ),'-f','f32le',raw)
        if not raw.stat().st_size:
            raise ValueError('Empty audio: '+path.name)
        audio=np.memmap(raw,mode='r',dtype='<f4').reshape(-1,2)
        for e in group:
            key=e['c']['duck']
            if key not in paths:
                paths[key]=temp/('ducked.f32' if key else 'direct.f32')
                with paths[key].open('xb') as f:
                    f.truncate(frames*8)
            bus=np.memmap(paths[key],mode='r+',dtype='<f4',shape=(frames,2))
            place(bus,audio,e)
            del bus
        del audio
        raw.unlink()
    return paths
