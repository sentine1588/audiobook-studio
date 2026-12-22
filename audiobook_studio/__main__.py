"""WSL entry point. Keep optional web packages outside the existing Qwen environment."""
import argparse
from pathlib import Path
import sys, os, shutil, subprocess, tempfile, time

from .paths import SERVICE_ROOT

PYTHON = sys.executable
WEB = SERVICE_ROOT / ".web-packages"
CHECK = """from importlib.metadata import version
import fastapi, uvicorn, starlette, pydantic, multipart
assert hasattr(pydantic.BaseModel, "model_dump")
assert tuple(map(int,version("starlette").split(".")[:2])) >= (0,39)
"""

def web_env():
    env = dict(os.environ)
    if WEB.is_dir():
        env.update(PYTHONPATH=str(WEB), STUDIO_WEB_DEPS="1")
    return env

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup",action="store_true",help="Check the runtime and install only missing web dependencies privately.")
    parser.add_argument("--no-open",action="store_true")
    parser.add_argument("--demo",action="store_true",help="Use a separate temporary test project containing tones.")
    parser.add_argument("--test",action="store_true",help="Run isolated unit and integration tests.")
    a = parser.parse_args()
    if sys.version_info < (3,12):
        raise SystemExit("Use your Python 3.12 Qwen environment.")
    import importlib.util
    if not importlib.util.find_spec("numpy"):
        raise SystemExit("NumPy is missing. Select your working Qwen interpreter with STUDIO_PYTHON.")
    for exe in ("ffmpeg","ffprobe"):
        if not shutil.which(exe):
            raise SystemExit("Missing "+exe+". Install Ubuntu's ffmpeg package first.")
    ready = subprocess.run([PYTHON,"-c",CHECK],env=web_env(),capture_output=True)
    if ready.returncode:
        if not a.setup:
            raise SystemExit("Web packages required. Run bash setup.sh in this directory once.")
        with tempfile.TemporaryDirectory(dir=SERVICE_ROOT) as tmp:
            target = Path(tmp) / "web"
            subprocess.run([PYTHON,"-m","pip","install","--disable-pip-version-check","--only-binary=:all:",
                            "--target",str(target),"-r",str(SERVICE_ROOT/"requirements/web.txt")],check=True)
            subprocess.run([PYTHON,"-c",CHECK],env=dict(os.environ,PYTHONPATH=str(target)),check=True)
            if WEB.exists():
                WEB.rename(SERVICE_ROOT/(".web-previous-"+str(time.time_ns())))
            target.rename(WEB)
    if a.setup:
        print("Web dependencies ready. The existing environment was left unchanged.")
        for mod in ("torch","qwen_tts","transformers","soundfile"):
            print(mod,"available" if importlib.util.find_spec(mod) else "missing for generation")
        print("Start with bash start.sh")
        return
    if a.test:
        os.execve(PYTHON,[PYTHON,"-m","unittest","discover","-v"],web_env())
    if a.demo:
        os.environ["STUDIO_ROOT"] = tempfile.mkdtemp(prefix="studio-tones-")
        from . import store
        from tests.fixtures import legacy,tone
        legacy(store)
        tone(store.ROOT/"music"/"Test tone.wav",5,220)
        print("Synthetic test audio only. Demo folder:",store.ROOT,flush=True)
    port = int(os.environ.get("STUDIO_PORT",8765))
    if not 1024 <= port <= 65535:
        raise SystemExit("Use a port between 1024 and 65535.")
    url = f"http://127.0.0.1:{port}"
    print("Open",url,"in your Windows browser. Leave this terminal open.",flush=True)
    if not a.no_open and shutil.which('powershell.exe'):
        # The loopback URL contains only the verified integer port.
        command = ("for ($i=0; $i -lt 30; $i++) { try { "
                   f"$r = Invoke-WebRequest -UseBasicParsing -Uri '{url}/api/library' -TimeoutSec 1; "
                   f"if ($r.StatusCode -eq 200) {{ Start-Process '{url}'; break }} "
                   "} catch {} ; Start-Sleep -Milliseconds 500 }")
        subprocess.Popen(["powershell.exe","-NoProfile","-NonInteractive","-Command",command],
                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    os.execve(PYTHON,[PYTHON,"-m","audiobook_studio.app"],web_env())
if __name__ == '__main__':
    main()

