"""Explicit desktop-only installation. No package or model downloads at startup."""
import functools
import hashlib
import json
import uuid
import os
from pathlib import Path
import stat
import subprocess
import sys
import threading
import traceback

from ..paths import SERVICE_ROOT

LOCK = SERVICE_ROOT / 'requirements/gpu.lock'
TOOLS = SERVICE_ROOT.parent / 'tools'
UV = TOOLS / 'uv.exe'
DATA = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'com.audiobookstudio.desktop'
MODELS = Path(os.environ.get('STUDIO_MODELS') or DATA / 'models').expanduser().resolve()
MANIFEST = json.loads(Path(__file__).with_name('models.json').read_text(encoding='utf8'))
REVISION = {repo: entry['revision'] for repo, entry in MANIFEST.items()}
verified = {}
# New lock files get new directories, leaving the previous runtime usable on rollback.
VERSION = hashlib.sha256(LOCK.read_bytes()).hexdigest()[:12]
PACKAGES = DATA / ('gpu-' + VERSION)
state = ('idle', '')
mutex = threading.Lock()


def configure():
    if os.name == 'nt' and UV.is_file():
        os.environ.update(STUDIO_GPU_PACKAGES=str(PACKAGES), STUDIO_MODELS=str(MODELS))


@functools.lru_cache(maxsize=256)
def checksum(path, identity):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def model_identity(folder, repo):
    identity = []
    try:
        for name, (size, expected) in MANIFEST[repo]['files'].items():
            path = folder / name
            info = path.stat()
            if not stat.S_ISREG(info.st_mode) or info.st_size != size:
                return None
            stamp = (info.st_dev, info.st_ino, size, info.st_mtime_ns, info.st_ctime_ns)
            if checksum(path, stamp) != expected:
                return None
            identity.append(stamp)
    except OSError:
        return None
    return tuple(identity)


def running():
    return state[0] == 'running'


def status():
    phase, message = state
    if phase == 'idle' and (PACKAGES / '.cuda-pending').is_file():
        phase = 'failed'
        message = 'CUDA validation did not finish successfully. Check your NVIDIA driver and retry.'
    installed, damaged, loaded = [], [], []
    for repo in REVISION:
        folder = MODELS / Path(repo).name
        identity = model_identity(folder, repo)
        if identity:
            installed.append(folder.name)
            if verified.get(repo) == identity:
                loaded.append(folder.name)
        elif folder.exists():
            damaged.append(folder.name)
    return dict(available=os.name == 'nt' and UV.is_file(),
                state=phase, message=message, models=str(MODELS),
                runtime=(PACKAGES / '.complete').is_file(),
                installed=installed, damaged=damaged, verified=loaded)


def run(args, packages=None):
    env = dict(os.environ, HF_HUB_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_IMPLICIT_TOKEN='1',
               HF_HUB_DISABLE_PROGRESS_BARS='1', UV_NO_PROGRESS='1')
    if packages:
        env['PYTHONPATH'] = str(packages)
    subprocess.run(args, env=env, check=True, stdin=subprocess.DEVNULL,
                   stdout=sys.stderr, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def install_runtime():
    global state
    if not (PACKAGES / '.complete').is_file():
        state = ('running', 'Installing the Windows CUDA and speech libraries…')
        staging = PACKAGES.with_suffix('.partial')
        run([UV, '--no-config', 'pip', 'install', '--python', sys.executable,
             '--target', staging, '--torch-backend', 'cu128', '--require-hashes',
             '--reinstall', '-r', LOCK])
        run([sys.executable, '-c', 'import torch, torchaudio, qwen_tts, transformers'], staging)
        (staging / '.complete').touch()
        (staging / '.cuda-pending').touch()
        staging.rename(PACKAGES)
    else:
        (PACKAGES / '.cuda-pending').touch()
    state = ('running', 'Checking CUDA on this computer…')
    run([sys.executable, '-c',
         "import torch; torch.ones(1, device='cuda:0').add_(1); torch.cuda.synchronize()"], PACKAGES)
    (PACKAGES / '.cuda-pending').unlink()


def install_model(repo, repair=False):
    global state
    target = MODELS / Path(repo).name
    if model_identity(target, repo):
        return
    if target.exists() and not repair:
        raise ValueError(f'Incomplete model folder. Move it aside or restore the files in {target}.')
    MODELS.mkdir(parents=True, exist_ok=True)
    staging = target.with_suffix(target.suffix + '.partial')
    state = ('running', 'Downloading ' + target.name + '…')
    run([sys.executable, '-c',
         'import sys; from huggingface_hub import snapshot_download; '
         'snapshot_download(sys.argv[1], revision=sys.argv[2], local_dir=sys.argv[3], '
         'allow_patterns=["*.json","*.txt","*.safetensors"], max_workers=3)',
         repo, REVISION[repo], staging], PACKAGES)
    if not model_identity(staging, repo):
        if staging.exists():
            staging.rename(staging.with_name(staging.name + '-invalid-' + uuid.uuid4().hex[:10]))
        raise ValueError('Model files incomplete or damaged. Retry setup for ' + target.name)
    backup = None
    if target.exists():
        if not repair:
            raise ValueError('Model folder changed during setup. Check ' + str(target))
        backup = target.with_name(target.name + '.backup-' + uuid.uuid4().hex[:10])
        target.rename(backup)
    try:
        staging.rename(target)
    except OSError:
        if backup and not target.exists():
            backup.rename(target)
        raise


def verify_load(repo):
    global state
    path = MODELS / Path(repo).name
    state = ('running', 'Testing offline loading of ' + path.name + '…')
    verified.pop(repo, None)
    identity = model_identity(path, repo)
    if not identity:
        raise ValueError('Damaged model. Repair ' + path.name)
    # Load each model in a fresh process, releasing VRAM between checks.
    probe = (
        "import torch; from qwen_tts import Qwen3TTSModel; "
        "Qwen3TTSModel.from_pretrained(sys.argv[1], device_map='cuda:0', "
        "dtype=torch.bfloat16, attn_implementation='sdpa')"
        if repo.startswith('Qwen/') else
        "from transformers import pipeline; "
        "pipeline('automatic-speech-recognition', model=sys.argv[1], device=0)"
    )
    run([sys.executable, '-c',
         "import os,sys; os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1'); " + probe,
         str(path)], PACKAGES)
    if model_identity(path, repo) != identity:
        raise ValueError('Model changed while loading. Retry verification.')
    verified[repo] = identity


def install(models, repair=False):
    global state
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        from ..engine.studio_platform import lock_exclusive
        with (DATA / 'setup.lock').open('a') as lock:
            lock_exclusive(lock)
            install_runtime()
            if models:
                for repo in REVISION:
                    install_model(repo, repair)
                for repo in REVISION:
                    verify_load(repo)
        state = ('complete', 'Offline model loading verified.' if models else 'CUDA check passed.')
    except Exception as exc:
        traceback.print_exc()
        reason = str(exc) if isinstance(exc, ValueError) else 'Check your driver, connection and free space.'
        state = ('failed', f'{state[1]} {reason} See {DATA / "desktop.log"}.')


def start(models, repair=False):
    global state
    with mutex:
        if os.name != 'nt' or not UV.is_file():
            raise RuntimeError('GPU setup requires the installed Windows application.')
        if running():
            raise RuntimeError('Setup is already running.')
        state = ('running', 'Preparing GPU setup…')
        threading.Thread(target=install, args=(models, repair), daemon=True).start()
        return status()
