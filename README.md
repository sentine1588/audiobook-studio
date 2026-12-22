<p align="center">
  <img src="desktop/startup/studio.svg" width="72" alt="">
</p>

<h1 align="center">Audiobook Studio</h1>

<p align="center">
  Turn a manuscript into a full-cast audiobook on your Windows PC.
</p>

<p align="center">
  <a href="#installation"><strong>Install</strong></a> ·
  <a href="#your-first-chapter">Quick start</a> ·
  <a href="docs/production.md">Production guide</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

<p align="center">
  <a href="https://github.com/sentine1588/audiobook-studio/actions/workflows/windows.yml"><img src="https://github.com/sentine1588/audiobook-studio/actions/workflows/windows.yml/badge.svg?branch=main" alt="Windows desktop build and tests"></a>
</p>

![The Night Crossing in the editor, with a harbor bell sound effect lined up under the narrator’s words “The bell rang twice and fell silent.”](docs/editor.png)

Import an EPUB, paste text, or open a speaker-tagged script. Studio generates English narration locally and exports **M4B with chapter markers**, **MP3**, or **WAV**. Your manuscript, voice samples, and recordings stay on your machine.

## Features

- **Cast by character.** Describe a voice for Qwen3-TTS or supply a reference recording and transcript. Reuse voices across a series.
- **Retake a single line.** Whisper flags possible mismatches. Compare takes, fix a pronunciation, or retry a line without regenerating the chapter.
- **Time sounds to dialogue.** Anchor music and effects to a spoken line. If you lengthen an earlier pause, the sound moves with the line.
- **Keep the original.** Edit spoken text separately from the manuscript, restore earlier revisions, and save a speech-only WAV alongside the final mix.

## Installation

Audiobook Studio runs on **Windows 11 x64**. Editing, playback, and mastering work on the CPU. The installer includes Python and the audio tools.

Builds from `main` are **unsigned test builds**. Look for published installers under [Releases](https://github.com/sentine1588/audiobook-studio/releases).

1. Sign in to GitHub and open the latest successful [Windows build on main](https://github.com/sentine1588/audiobook-studio/actions/workflows/windows.yml?query=branch%3Amain+event%3Apush).
2. Under **Artifacts**, download **Audiobook-Studio-Windows-x64**. Extract the ZIP and run the `.exe`.
3. Open **Audiobook Studio** from the Start menu.

**Speech generation requires a CUDA-capable NVIDIA GPU.** Choose **Settings → System & GPU → Install runtime & models**. The initial download is several gigabytes. After setup, Qwen3-TTS and Whisper run offline.

[Build from source](desktop/README.md) · [Use existing models](docs/runbook.md#generate-speech-locally) · [Migrate a Studio 1.2 library](docs/runbook.md#migrate-a-studio-12-library)

## Your first chapter

Try [The Night Crossing](examples/Night_Crossing.json), a two-chapter script with parts for a narrator, Iris, and Rowan. Each line is already tagged with its speaker.

1. Download the raw JSON file from GitHub, then choose **Library → Import book → From file**. Select the file and click **Create project**.
2. Open **Voice Studio**. For each role, choose **Design a voice** or **Import reference**, listen to the result, and assign a voice.
3. Return to the project overview, select just Chapter 1, and click **Generate missing**.
4. Open **Audio review** to listen and resolve flagged lines. Use **Retry selected** for another take.
5. In **Mastering**, choose **Selected chapters** and click **Export audiobook**.

See the [production guide](docs/production.md) for speaker assignments, pronunciation, pacing, music, and export settings. For backups, interrupted jobs, and GPU troubleshooting, see [setup and recovery](docs/runbook.md).
