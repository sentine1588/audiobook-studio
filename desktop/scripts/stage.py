"""Stage portable Windows x64 resources for Tauri, after npm run build."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / 'desktop/bundle'
PYTHON = '3.12.16'
ARCHIVES = {
    'uv': ('https://github.com/astral-sh/uv/releases/download/0.14.0/uv-x86_64-pc-windows-msvc.zip',
           '4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f'),
    'ffmpeg': ('https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip',
               'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'),
    'sox': ('https://downloads.sourceforge.net/project/sox/sox/14.4.2/sox-14.4.2-win32.zip',
            '8072cc147cf1a3b3713b8b97d6844bb9389e211ab9e1101e432193fad6ae6662'),
}


def fetch_tools(tmp, tools):
    tools.mkdir()
    for name, (url, digest) in ARCHIVES.items():
        archive = tmp / (name + '.zip')
        print('Downloading', name, flush=True)
        with urllib.request.urlopen(url, timeout=120) as response, archive.open('wb') as out:
            shutil.copyfileobj(response, out)
        with archive.open('rb') as f:
            if hashlib.file_digest(f, 'sha256').hexdigest() != digest:
                raise ValueError('Unexpected download checksum for ' + name)
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                file = Path(info.filename)
                if info.is_dir():
                    continue
                if file.name in ('ffmpeg.exe', 'ffprobe.exe', 'sox.exe', 'uv.exe') or file.suffix == '.dll':
                    dest = tools / file.name
                elif file.name.lower().startswith(('license', 'copyright', 'copying', 'readme', 'notice')):
                    dest = tools / name / file.name
                    dest.parent.mkdir(exist_ok=True)
                else:
                    continue
                with z.open(info) as src, dest.open('wb') as out:
                    shutil.copyfileobj(src, out)
    for exe in ('uv', 'ffmpeg', 'ffprobe', 'sox'):
        if not (tools / (exe + '.exe')).is_file():
            raise FileNotFoundError(exe)


def stage_runtime(tmp, tools, runtime):
    uv = tools / 'uv.exe'
    managed = tmp / 'python'
    subprocess.run([uv, 'python', 'install', PYTHON, '--install-dir', managed,
                    '--no-bin', '--no-registry'], check=True)
    source = managed / f'cpython-{PYTHON}-windows-x86_64-none'
    if not (source / 'python.exe').is_file():
        # The suffix varies with the interpreter's ABI.
        source, = [p for p in managed.glob(f'cpython-{PYTHON}-*') if (p / 'python.exe').is_file()]
    shutil.copytree(source, runtime)
    python = runtime / 'python.exe'
    subprocess.run([uv, '--no-config', 'pip', 'install', '--python', python,
                    '--target', runtime / 'Lib/site-packages',
                    '--only-binary', ':all:', '-r', ROOT / 'requirements/web.txt',
                    '--constraint', ROOT / 'requirements/tested.lock', 'numpy', 'colorama==0.4.6'], check=True)


def stage_service(service):
    service.mkdir()
    for folder in ('audiobook_studio', 'examples', 'frontend/editor', 'frontend/dist'):
        shutil.copytree(ROOT / folder, service / folder,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*:Zone.Identifier'))
    (service / 'requirements').mkdir()
    shutil.copy2(ROOT / 'requirements/gpu.lock', service / 'requirements')


def main():
    if sys.platform != 'win32' or sys.maxsize < 2**32:
        raise SystemExit('Stage on Windows x64 with 64-bit Python.')
    if not all((ROOT / 'frontend/dist' / name).is_file() for name in ('index.html', 'editor.html')):
        raise SystemExit('Run npm run build in frontend first.')
    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        fetch_tools(tmp, tmp / 'tools')
        stage_runtime(tmp, tmp / 'tools', tmp / 'runtime')
        stage_service(tmp / 'service')
        for folder in ('runtime', 'tools', 'service'):
            target = BUNDLE / folder
            if target.exists():
                for path in target.iterdir():
                    if path.name != '.keep':
                        if path.is_dir():
                            shutil.rmtree(path)
                        else:
                            path.unlink()
            shutil.copytree(tmp / folder, target, dirs_exist_ok=True)
    print('Windows bundle ready in', BUNDLE)


if __name__ == '__main__':
    main()
