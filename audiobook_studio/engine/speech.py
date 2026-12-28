"""Offline Qwen synthesis, Whisper verification, and Studio 1.2 recording identities."""
import difflib
import hashlib
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import re
import subprocess
import time
import wave

import numpy as np

from .studio_platform import CONSOLE_FLAGS


MODEL = 'Qwen/Qwen3-TTS-12Hz-1.7B-Base'
DESIGN_MODEL = 'Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign'
ASR = 'openai/whisper-base.en'
# The original Studio 1.2 renderer digest is the compatibility ID for this
# speech pipeline. Keep it stable across packaging, OS and line-ending changes.
# Assign a new ID when generation semantics change incompatibly.
RENDERER = '29cbb236048b63419f97530eca77aefeef686d1af72da839770973e7beff213b'
RATE = 24000


# Alternate names used by Studio 1.2 voice folders.
ALIASES = {
    'tenel_ka': ('tenel_ka', 'tenelka', 'tenel'),
    'luke': ('luke', 'luke_skywalker'),
    'han': ('han', 'han_solo'),
    'em_teedee': ('em_teedee', 'emteedee', 'mt_droid'),
}


STYLE = " Original close-miked audiobook acting; realistic human-like connected speech, no music, dry studio audio, clear words and natural pacing."


def model_source(model_id):
    """Resolve local model files without changing model IDs in project metadata."""
    folder = os.environ.get('STUDIO_MODELS')
    if not folder:
        return model_id
    path = Path(folder).expanduser().resolve() / model_id.rsplit('/', 1)[-1]
    if not path.is_dir():
        raise FileNotFoundError(f'Model directory missing: {path}')
    return str(path)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def words(s):
    s = s.replace('long be fore the twins', 'long before the twins')
    s = s.lower().replace('’', "'").replace("'", "")
    return re.findall(r"[a-z0-9]+", re.sub(r"\b4\b", "four", s))


def normalize(text):
    # Exact matching after a small list of equivalent spoken spellings.
    text = " ".join(words(text))
    text = re.sub(r"\b(?:threepio|threepo|three pee oh|three p o|3po|3 p o)\b", "threepio", text)
    text = re.sub(
        r"\b(?:em teedee|em tee dee|em tee d|em t d|emteedee|mtd|m t d|m tee dee|m teedee)\b", "emteedee", text)
    text = re.sub(r"\b(?:twenty|20)\b", "twenty", text)
    return text


def read_pcm(p):
    with wave.open(str(p), 'rb') as w:
        if (w.getnchannels(), w.getframerate(), w.getsampwidth()) != (1, RATE, 2):
            raise ValueError('Expected mono 24 kHz 16-bit PCM')
        data = w.readframes(w.getnframes())
        if not data or len(data) != 2*w.getnframes():
            raise ValueError('Truncated WAV')
    return data


def write_pcm(p, data):
    tmp = p.with_suffix('.tmp.wav')
    with wave.open(str(tmp), 'wb') as w:
        w.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        w.writeframes(data)
    tmp.replace(p)


def save_json(p, obj):
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding='utf8')
    tmp.replace(p)


def audio_pcm(samples, sr):
    a = np.asarray(samples, dtype=np.float32).reshape(-1)
    if sr != RATE or len(a) < 0.1*RATE or not np.all(np.isfinite(a)) or np.max(abs(a)) < 0.001:
        raise ValueError('Invalid or silent audio')
    # Retain a natural margin around speech. Avoid abrupt joins.
    active = np.flatnonzero(abs(a) > max(0.0005, np.max(abs(a))*0.002))
    a = a[max(0, active[0]-1440):active[-1]+2160].copy()
    if len(a) < 2400:
        raise ValueError('Too little active audio')
    a /= max(1.0, float(np.max(abs(a)))/0.98)
    fade = np.linspace(0, 1, 96)
    a[:96] *= fade
    a[-96:] *= fade[::-1]
    return np.rint(a*32767).astype('<i2').tobytes()


def worker(conn, refs, attention='sdpa'):
    try:
        import torch
        from qwen_tts import Qwen3TTSModel
        if not torch.cuda.is_available():
            raise RuntimeError('CUDA unavailable in active Python environment')
        model = Qwen3TTSModel.from_pretrained(
            model_source(MODEL), device_map='cuda:0', dtype=torch.bfloat16, attn_implementation=attention
        )
        conn.send(('ready', torch.cuda.get_device_name(0)))
        prompts = {}
        while True:
            job = conn.recv()
            if job is None:
                break
            role, text, seed, path, seconds = job
            if role not in prompts:
                ref, script = refs[role]
                prompts[role] = model.create_voice_clone_prompt(
                    ref_audio=ref, ref_text=script, x_vector_only_mode=False
                )
            torch.manual_seed(seed)
            deadline = time.monotonic()+seconds

            def check_time(*_):
                if time.monotonic() > deadline:
                    raise TimeoutError('Speech generation exceeded time budget')
            talker = getattr(getattr(model, 'model', None), 'talker', None)
            hook = talker.register_forward_hook(check_time) if talker is not None else None
            try:
                with torch.inference_mode():
                    wavs, sr = model.generate_voice_clone(
                        text=text, language='English', non_streaming_mode=False,
                        voice_clone_prompt=prompts[role], temperature=0.75, top_p=0.95,
                        repetition_penalty=1.05,
                    )
                data = audio_pcm(wavs[0], sr)
                write_pcm(Path(path), data)
                conn.send(('ok', len(data)/2/RATE))
            except (TimeoutError, ValueError) as e:
                conn.send(('retry', str(e)))
            finally:
                if hook is not None:
                    hook.remove()
    except (KeyboardInterrupt, EOFError, BrokenPipeError):
        pass
    except Exception:
        import traceback
        conn.send(('fatal', traceback.format_exc()))
    finally:
        conn.close()


class Engine:
    def __init__(self, target, *args):
        self.target = target
        self.args = args
        self.proc = self.pipe = None

    def close(self, force=False):
        if self.proc is None:
            return
        if not force and self.proc.is_alive():
            try:
                self.pipe.send(None)
            except (OSError, EOFError):
                pass
            self.proc.join(5)
        if self.proc.is_alive():
            self.proc.terminate()
            self.proc.join(4)
        if self.proc.is_alive():
            self.proc.kill()
            self.proc.join(5)
        if self.proc.is_alive():
            raise RuntimeError('Worker failed to exit')
        self.proc.join()
        self.proc.close()
        self.pipe.close()
        self.proc = self.pipe = None

    def run(self, job, grace=20):
        if self.proc is None:
            ctx = mp.get_context('spawn')
            self.pipe, child = ctx.Pipe()
            self.proc = ctx.Process(target=self.target, args=(child, *self.args))
            self.proc.start()
            child.close()
            if not self.pipe.poll(300):
                raise RuntimeError('Qwen model load timed out')
            msg, value = self.pipe.recv()
            if msg != 'ready':
                raise RuntimeError(value)
            print('Qwen ready on', value, flush=True)
        try:
            self.pipe.send(job)
            if not self.pipe.poll(job[-1]+grace):
                self.close(force=True)
                return 'retry', 'Unresponsive worker stopped'
            kind, value = self.pipe.recv()
        except (EOFError, OSError):
            self.close(force=True)
            return 'retry', 'Worker exited unexpectedly'
        if kind == 'fatal':
            raise RuntimeError(value)
        return kind, value


def recognizer(device='gpu'):
    import torch
    if device == 'gpu' and not torch.cuda.is_available():
        raise SystemExit('Whisper needs CUDA. Check your NVIDIA driver and voice generation setup.')

    from transformers import pipeline
    gpu = device == 'gpu'
    print('Loading Whisper on', device.upper(), flush=True)
    asr = pipeline('automatic-speech-recognition', model=model_source(ASR), device=0 if gpu else -1)
    actual = next(asr.model.parameters()).device
    if actual.type != ('cuda' if gpu else 'cpu'):
        raise RuntimeError(f'Unexpected Whisper device {actual}')
    print('Whisper ready on', torch.cuda.get_device_name(0) if gpu else 'CPU', actual, flush=True)

    timing_available = True

    def recognize(p, timestamps=False):
        nonlocal timing_available
        raw = subprocess.check_output(
            ['ffmpeg', '-nostdin', '-loglevel', 'error', '-i', str(p),
             '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'],
            creationflags=CONSOLE_FLAGS,
        )
        audio = np.frombuffer(raw, dtype='<f4').copy()
        if len(audio) > 30*16000:
            raise ValueError(f'{p} exceeds 30 seconds')
        duration = len(audio)/16000
        lead = 0
        if len(audio) < 32000:
            lead = .2
            audio = np.pad(audio, (3200, 32000-len(audio)))
        if timestamps and timing_available:
            try:
                result = asr(audio, return_timestamps='word', generate_kwargs={'do_sample': False})
                return result['text'].strip(), word_times(result.get('chunks', []), duration, lead)
            except (ValueError, RuntimeError, TypeError, KeyError, NotImplementedError):
                # Timing is optional. Older model runtimes may support only
                # transcript output; keep generation verification usable.
                timing_available = False
                print('Whisper word timing unavailable; using transcript only for this job.', flush=True)
        return asr(audio, generate_kwargs={'do_sample': False})['text'].strip(), []

    def hear(p):
        return recognize(p)[0]

    hear.with_word_times = lambda p: recognize(p, timestamps=True)
    return hear


def word_times(chunks, duration, lead=0):
    """Convert optional Whisper word chunks to bounded take-local offsets."""
    words = []
    for chunk in chunks[:256]:
        try:
            text = chunk['text'].strip()
            start, end = chunk['timestamp']
            if not text or len(text) > 120 or not all(math.isfinite(x) for x in (start, end)):
                continue
            if end <= lead or start >= duration + lead or end <= start:
                continue
            start, end = max(0, start-lead), min(duration, end-lead)
            if words and start < words[-1]['start']:
                return []
            words.append(dict(word=text, start=round(start, 3), end=round(end, 3)))
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
    return words


def similarity(expected, actual):
    def normalize(s):
        a = ' '.join(words(s))
        a = re.sub(r'\bjasons\b', 'jacens', a)
        for x, y in [('jason', 'jacen'), ('jaina', 'jana'), ('jaya', 'jana'), ('rayner', 'raynar'), ('yav in', 'yavin')]:
            a = re.sub(r'\b'+x+r'\b', y, a)
        return a.replace(' ', '')
    return difflib.SequenceMatcher(None, normalize(expected), normalize(actual), autojunk=False).ratio()


def grade(item, sec, heard):
    n = len(words(item['text']))
    if sec < max(0.14, n*0.15) or sec > max(3.2, n*0.69+1.5):
        return 'unusual duration'
    if not words(heard):
        return 'no speech detected'
    if similarity(item['text'], heard) < (0.65 if n <= 3 else 0.84):
        return 'transcript mismatch'
    if abs(len(words(heard))-n) > max(1, n*0.25):
        return 'word count mismatch'
    return ''


def cached(base, item):
    f = base/(item['id']+'.wav')
    try:
        meta = json.loads(f.with_suffix('.json').read_text(encoding='utf8'))
        return meta.get('item') == item and meta.get('hash') == digest(read_pcm(f))
    except (OSError, ValueError, TypeError, EOFError, wave.Error):
        return False


def voice_hash(ref):
    f, text = ref
    return digest(Path(f).read_bytes()+b'\x00'+text.encode('utf8'))


def design_worker(conn):
    try:
        import torch
        from qwen_tts import Qwen3TTSModel
        if not torch.cuda.is_available():
            raise RuntimeError('CUDA unavailable')
        model = Qwen3TTSModel.from_pretrained(
            model_source(DESIGN_MODEL), device_map='cuda:0', dtype=torch.bfloat16, attn_implementation='sdpa'
        )
        conn.send(('ready', torch.cuda.get_device_name(0)))
        while True:
            job = conn.recv()
            if job is None:
                break
            prompt, text, seed, path, _ = job
            torch.manual_seed(seed)
            with torch.inference_mode():
                wavs, sr = model.generate_voice_design(
                    text=text, language='English', instruct=prompt + STYLE)
            try:
                raw = audio_pcm(wavs[0], sr)
                write_pcm(Path(path), raw)
                conn.send(('ok', len(raw)/2/RATE))
            except ValueError as exc:
                conn.send(('retry', str(exc)))
    except (KeyboardInterrupt, EOFError, BrokenPipeError):
        pass
    except Exception:
        import traceback
        conn.send(('fatal', traceback.format_exc()))
    finally:
        conn.close()
