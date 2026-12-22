# Windows desktop shell

Audiobook Studio uses Tauri 2 and WebView2. The shell starts one private Python process, shows the local startup page, then opens the React library on the loopback port selected by that process. The editor, API and media all use this same origin. This webview has no Tauri commands or remote capabilities.

## Development on Windows 11 x64

Use the [Windows prerequisites for Tauri](https://v2.tauri.app/start/prerequisites/), a current stable MSVC Rust toolchain, Python 3.12, Node 22.12 or newer, and FFmpeg with FFprobe on PATH. Run the following in PowerShell from the repository root. The example uses a new, disposable project folder and the CPU workflow.

```powershell
py -3.12 -m venv .test-env
$env:STUDIO_PYTHON = (Resolve-Path .test-env\Scripts\python.exe).Path
& $env:STUDIO_PYTHON -m pip install -r requirements/web.txt numpy
$env:STUDIO_SERVICE_DIR = (Get-Location).Path
$env:STUDIO_ROOT = Join-Path $env:TEMP ("studio-test-" + [guid]::NewGuid().ToString())
npm ci --prefix frontend
npm run build --prefix frontend
Push-Location desktop
cargo test --locked
cargo run --locked
Pop-Location
```

The shell runs `python -m audiobook_studio.desktop.server` from the service directory. In a checkout, set `STUDIO_SERVICE_DIR` to the repository root as shown above. Rebuild the frontend after changes. Debug builds accept the absolute interpreter path and service directory above. Release builds always use the packaged runtime and service. Both respect `STUDIO_ROOT`. Clear the temporary environment overrides or start a fresh PowerShell session before testing a real library.

## Installer

After building the frontend, run `py -3.12 desktop/scripts/stage.py` from the repository root. It downloads the pinned media archives, checks their digests and stages the service and runtime in these ignored folders.

| Build input | Installed beside the executable |
| --- | --- |
| `desktop/bundle/runtime/` | `runtime/python.exe` and private Python packages |
| `desktop/bundle/service/` | `service/audiobook_studio/`, frontend assets, examples and GPU lockfile |
| `desktop/bundle/tools/` | Local media tools and package installer |

From `desktop/`, use the Tauri 2 CLI to build the per-user NSIS installer.

```powershell
npx --yes @tauri-apps/cli@2.13.1 build --ci
```

The installer goes under `desktop/target/release/bundle/nsis/` unless a different Cargo target directory is configured. Model downloads and CUDA packages are managed separately from the installer.

## Validation and releases

Pull requests and pushes to `main` run the [Windows workflow](../.github/workflows/windows.yml). It builds the React workspace, stages dependencies, runs the Python, browser and Rust tests, then packages the installer. On the disposable runner, `desktop/scripts/smoke.ps1` installs the executable, checks the WebView2 library, imports a project, scans disposable recordings, exports a two-chapter M4B and verifies its markers before and after a native restart. Successful builds produce an **Audiobook-Studio-Windows-x64** artifact.

To prepare a release, match the versions in `desktop/Cargo.toml` and `frontend/package.json`, refresh both lockfiles and add one `## [X.Y.Z]` entry in [CHANGELOG.md](../CHANGELOG.md) with **Install** and **Upgrade** sections. Pushing the matching `vX.Y.Z` tag runs validation and publishes the tested installer with those notes. A failed run can resume an unpublished draft. A published version requires a new version and tag.

Configure the repository secrets `WINDOWS_CERTIFICATE_BASE64` (base64 PFX with a private key) and `WINDOWS_CERTIFICATE_PASSWORD` for signed releases. The workflow verifies the installer signature and timestamp before installation. Leaving both unset creates an unsigned prerelease. An incomplete configuration fails the build.

## Smoke test on a clean Windows account

1. Install and launch from Start. Check that the library opens in one window without a console or browser tab. Verify an import using a filename with spaces and Unicode.
2. Open a project and use a media download link. Confirm that WebView2 downloads a playable file. When a saved book exists, reopen Studio and confirm that it is still listed.
3. Change an unsaved sound cue, close the window and decline the confirmation. Confirm the cue is still editable. Save it, then start a disposable job and repeat while the queue is active.
4. Accept the close prompt. Confirm that the service and its child processes exit. Reopen Studio and check the job state in Generation.
5. On a disposable library, end the desktop process from Task Manager during a job. Confirm the service tree exits and recovery is available at relaunch.

The service writes diagnostics to `%LOCALAPPDATA%\com.audiobookstudio.desktop\desktop.log`. Copy this log before relaunching. Python emits `STUDIO_READY <port>` on startup. Each native close request sends `?` to stdin and waits for a fresh `STUDIO_BUSY 1` or `STUDIO_BUSY 0` on stdout. Closing its stdin requests shutdown. Studio allows eight seconds for cleanup, then closes the Windows job object to stop remaining child processes.
