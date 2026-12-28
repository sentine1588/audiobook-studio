# Audiobook Studio changelog

## [2.3.0]

### Changes

- Spectrum Casting with character-colored initials, paired audio and transcript staging, and actual character dialogue for auditions.
- Scan the full book for sound effects, review matches and accept only the desired cues. New takes can provide optional local Whisper word timing; explicitly re-align existing suggestions without overwriting other edits.
- Review flagged clips and failed takes across chapters, approve after listening, and advance to the next issue without losing previous recordings.
- Natural dialogue pacing derives character names from each book's cast; manual timing overrides remain intact.
- Safely reuse selected matching cast references and pronunciation rules from earlier books while preserving assignments and selected audio.
- Copy a complete-book ChatGPT script-generation prompt from Library import. No extra bundled language model or API integration.
- Generate independent, verified spoken chapter announcements using the assigned narrator.
- Create verified library backups and restore to a new sibling directory rather than replacing the active library.
- Stabilize Generation tab updates without rebuilding the log or losing keyboard focus.

### Install

Install the Windows x64 test build only after the Windows validation succeeds. The app and existing local model runtime are separate from the library. No additional model download is required if the installed runtime and models are already available.

### Upgrade

Pause or finish active jobs, close Studio, and back up the complete library including its hidden state directory. Install over the prior version using the same Windows user and library root. The installed upgrade smoke test checks the selected take, assigned voice and existing master. Keep the backup until playback and mastering checks pass.

## [2.2.0]

[Download Audiobook Studio for Windows 11 x64](https://github.com/sentine1588/audiobook-studio/releases/download/v2.2.0/Audiobook-Studio-2.2.0-windows-x64.exe) · [Quick start](https://github.com/sentine1588/audiobook-studio/blob/v2.2.0/README.md#your-first-chapter) · [Production guide](https://github.com/sentine1588/audiobook-studio/blob/v2.2.0/docs/production.md)

### Changes

- **Import a book** by dropping an EPUB or JSON voice plan onto the library, or paste a chapter of text. Switch between grid and list views to find a project.
- **Work from one project sidebar** across the new React Spectrum workspace and editor. Select chapters that need attention and monitor generation or assembly without leaving the project.
- **Review dialogue faster.** Press Ctrl+F to find a clip, filter by speaker or status, and use the arrow keys to step through matching clips. Ctrl+S saves edits and Space plays or pauses the timeline.
- **Check the export range first.** Mastering puts the selected chapters, audio format, and export button at the top of the panel.

![Music and effects on the chapter timeline](https://raw.githubusercontent.com/sentine1588/audiobook-studio/v2.2.0/docs/editor.png)

### Install

Download `Audiobook-Studio-2.2.0-windows-x64.exe` from **Assets**, run it under your Windows account, then open **Audiobook Studio** from Start. Python and the audio tools are included.

Editing, playback, and mastering work on the CPU. For local speech generation, use a CUDA-capable NVIDIA GPU and choose **Settings → System & GPU → Install runtime & models**. The initial download requires several gigabytes.

### Upgrade

Pause or finish jobs, close Studio, and back up your whole library, including the hidden `.audiobook-studio` folder. Install over the existing copy under the same Windows account. Leave your library and model folders in place.

Coming from Studio 1.2? Follow the [migration guide](https://github.com/sentine1588/audiobook-studio/blob/v2.2.0/docs/runbook.md#migrate-a-studio-12-library) using a copy of your library.

## [2.1.0]

### Changes

- Set the workspace theme and default Qwen batch size in **Settings → General**. The editor and workspace share these preferences.
- Move a project to Trash from the Library and restore it in **Settings → Trash**. Recordings, exports and project history stay on disk.
- Find hardware and voice setup in **Settings → System & GPU**. Use **Book settings** for individual book metadata and revision history.

### Install

Run `Audiobook-Studio-2.1.0-windows-x64.exe` under your Windows account and open **Audiobook Studio** from Start.

### Upgrade

Pause or finish jobs, close Studio and back up your library. Install over the existing copy using the same account. Keep your project and model folders in place.

## [2.0.0]

### Changes

- Open Audiobook Studio from Start on Windows 11 x64. The installer bundles Python and the audio tools.
- Import a manuscript, select chapters, monitor jobs, and open the production editor from the new workspace.
- Resume interrupted jobs, review missing takes, and export long books with automatic RF64 support for large WAV files.
- Install the optional CUDA runtime and local Qwen and Whisper models from **System**.

### Install

Download `Audiobook-Studio-2.0.0-windows-x64.exe` from the release assets. Run it under your Windows account, then open **Audiobook Studio** from Start. The default library is `%USERPROFILE%\audiobook-project`.

Editing and mastering work on the CPU. For voice generation, use a compatible NVIDIA GPU and open **System** to install the runtime and models. The first download requires several gigabytes.

### Upgrade

Finish or pause jobs, close Studio, and back up the whole library, including the hidden `.audiobook-studio` folder, scripts, voices, and output. Run the installer under the same Windows account. Keep your model directory in place.

For a Studio 1.2 migration, copy the full library to a separate Windows folder. Set the Windows user environment variable `STUDIO_ROOT` to the copy before starting the app. Check the selected takes and play a sample export before resuming production.
