# Windows setup and recovery

## Install or upgrade

1. Download the Windows x64 installer from [GitHub Releases](https://github.com/sentine1588/audiobook-studio/releases). Unsigned prereleases are for testing. For upgrades, pause or finish active jobs, close Studio and back up your library.
2. Run the installer under your Windows account. Launch **Audiobook Studio** from Start. Check the project folder under **Settings → General**. The default is `%USERPROFILE%\audiobook-project`. To use another folder, set `STUDIO_ROOT` in Windows user environment variables before launching.
3. Import a book or open a project from **Library**. Editing, playback, assembly and mastering use the bundled runtime and media tools.

## Back up or restore a library

In **Settings → General → Library backup & recovery**, pause or finish active jobs and stop any external renderer, then choose **Create verified backup**. Keep Studio open until verification completes. The snapshot contains the complete library, including the SQLite index (with committed WAL contents), originals, references, selected takes, approval history and exports. Live lock files and SQLite sidecars are not copied. The operation never replaces production files; linked folders are rejected. Allow enough free disk space for the whole library.

The backup appears in a sibling `<library>-backups` folder. Copy that folder to another drive to protect against drive failure. Return an intact backup folder to this location to restore it. **Restore copy** verifies the index and file hashes, copies to a new sibling `<library>-restored-…` folder, and reports the path. It never overwrites the active library. Close Studio, set `STUDIO_ROOT` to the reported path using Windows user environment variables, then restart. Move back to the original root by restoring its environment variable. Models and application files are managed separately.

The Windows installer smoke test accepts a published baseline installer and installs the candidate over the same disposable application directory to verify the selected take, cast, project revision and mastered audio survive. A run without a previous installer tests same-build reinstall only.

## Migrate a Studio 1.2 library

Close Studio and any separate renderers before copying. Keep an intact backup. Copy the library to a separate Windows folder, including `.audiobook-studio`, books, scripts, voices, music, sound effects, output and any original root-level voice plan. Preserve relative paths. The old Python environment and application files are unnecessary.

Set `STUDIO_ROOT` to the copy. Projects with a Studio index appear automatically. If you only have the original voice plan and its cache, choose **Import existing project** and wait for the scan to finish. Check **Book settings → Project health & storage**, chapter counts, selected takes and voice assignments against the backup. A missing or changed chosen take requires review. Restore its original file or approve a replacement in **Audio review**.

Assemble a verified chapter, check several speakers and compare the transition timing. Use **Mastering** to export an M4B with matching settings and check the duration, chapter markers and audible transitions. Keep the backup until these checks pass.

## Generate speech locally

Open **Settings → System & GPU** and choose **Install runtime & models**. Setup downloads several gigabytes. Keep Studio open until the CUDA check and downloads finish. If the models are already available, choose **Install runtime only**. Use complete directories under the displayed location or set `STUDIO_MODELS` to their parent folder before launch.

- `Qwen3-TTS-12Hz-1.7B-Base`
- `Qwen3-TTS-12Hz-1.7B-VoiceDesign`
- `whisper-base.en`

Use **Check GPU** after a driver update. **Files verified** means every required file matches the size and SHA-256 digest for the pinned revision in the [model manifest](../audiobook_studio/desktop/models.json). **Verify offline model loading** loads each model on the GPU in a separate local process. **Loaded offline** lasts for the current session while the files remain unchanged. Use **Repair models** for incomplete, damaged or incompatible files. Studio verifies a new download before moving the original directory to a sibling `.backup-…` folder. Keep space available for both copies. Check `%LOCALAPPDATA%\com.audiobookstudio.desktop\desktop.log` before relaunching for details.

For an offline GPU check, disconnect after setup and open a disposable project with a short script. Design a voice or import a reference you have permission to use. Listen to a clone test, assign the voice and run **Benchmark** with enough lines to exercise batches of eight. Compare the Whisper transcript, accepted clips and elapsed generation time with the previous setup. Run **Generate missing**, pause, resume and retry a single clip. Verify that the surrounding takes stay selected. Listen to the finished export before using the new setup for production.

## Recovery

Use **Job queue** to pause or cancel work. Model loading and encoding can take time to reach a checkpoint. On reopening, inspect the log of any interrupted job and resume it. If the project revision changed, start a new job from the current revision. **Book settings → Revision history** restores a saved script and configuration. **Audio review** lets you select an older compatible performance.

To roll back a migration, close Studio and reopen your original backup with the previous application. A voice plan export alone omits recordings, approvals and history.
