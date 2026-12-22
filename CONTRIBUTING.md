# Contributing to Audiobook Studio

## Where to make a change

| Area | Start here |
| --- | --- |
| API and job queue | [app.py](audiobook_studio/app.py) handles HTTP requests and starts a [worker](audiobook_studio/worker.py) for each job. |
| Projects and recordings | [store.py](audiobook_studio/store.py) manages the SQLite index and library files. Read the [compatibility notes](docs/compatibility.md) before changing recording keys. |
| Speech and audio | [engine/](audiobook_studio/engine/) handles speech, pacing and mastering. [mix.py](audiobook_studio/mix.py) assembles chapters and [soundtrack.py](audiobook_studio/soundtrack.py) places music and effects. |
| Workspace and editor | [frontend/src/](frontend/src/) contains the React Spectrum workspace at `/studio/` and the desktop editor shell. [frontend/editor/](frontend/editor/) contains the production editor served at `/` with assets under `/web/`. |
| Windows app | [desktop/src/](desktop/src/) contains the Tauri shell. [audiobook_studio/desktop/](audiobook_studio/desktop/) starts the private server and manages GPU setup. |
| Installer and releases | [desktop/scripts/](desktop/scripts/) stages the bundle, checks release notes and tests the installed app. See the [Windows build guide](desktop/README.md) and [implementation plan](docs/windows-plan.md). |
| Test data | [examples/](examples/) contains sample inputs and defaults. [tests/fixtures.py](tests/fixtures.py) creates disposable recordings for tests. |

## Run the editor on Linux or WSL

Run these commands from the repository root with Python 3.12, FFmpeg and FFprobe on your path. The [test dependencies](requirements/tested.lock) support editing and synthetic audio without a GPU.

```bash
python3.12 -m venv .test-env
source .test-env/bin/activate
python -m pip install -r requirements/tested.lock
export STUDIO_PYTHON="$PWD/.test-env/bin/python"
bash start.sh --demo --no-open
```

Open [the editor](http://127.0.0.1:8765/) and select **Import existing project** to load the demo. Stop it with Ctrl+C. Without `--demo`, the launcher uses `STUDIO_ROOT`, which defaults to `~/audiobook-project`. Set it to a disposable library when testing changes.

To try the desktop UI in a browser, run `npm ci --prefix frontend` and `npm run build --prefix frontend` before starting the server. Open [the workspace](http://127.0.0.1:8765/studio/). The desktop shell and clip browser use React Spectrum. The controller in [studio.js](frontend/editor/studio.js) owns audio, chapter changes and unsaved forms. Keep the standalone editor at `/` usable without Node.js.

For an existing Qwen environment, set `STUDIO_PYTHON` to its Python executable and run `bash setup.sh`. The launcher installs missing [web dependencies](requirements/web.txt) in `.web-packages/` inside the checkout.

## Run the checks

Use the activated environment above and Node.js 22.12 or newer. The desktop browser test needs the built workspace in `frontend/dist/`.

```bash
python -m unittest discover -v
python -m tests.ui_check
npm ci --prefix frontend
npm test --prefix frontend
npm run build --prefix frontend
python -m playwright install chromium
python -m tests.ui_check --browser
python -m tests.desktop_check
```

The [Windows workflow](.github/workflows/windows.yml) also runs the desktop check against the staged service, tests the Rust shell and installs the packaged app on a disposable runner.
