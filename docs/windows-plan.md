# Audiobook Studio for Windows

The first release targets one author, Windows 11 x64 and one local NVIDIA GPU. The desktop application should open from Start, keep books on disk, and support the full path from a manuscript to an M4B without WSL.

## Implementation order

1. Protect the library. Preserve compatible Studio 1.2 recording keys and relative paths, guard explicit take choices, and test recovery from a previous worker. Use a copy of the library for migration testing.
2. Port the backend. Replace Unix file locks and memory queries, support UTF-8 and native paths, and keep CPU-only editing and mastering available without GPU dependencies.
3. Build a Tauri 2 window. Start a private Python service on an assigned loopback port, show startup errors, and coordinate shutdown with the worker. Bundle the app separately from the large, independently installed model assets.
4. Build the React, TypeScript and Vite workspace. Connect library, import, chapter selection and jobs to the existing API. Retain the complete editor, including audio, pacing, voices and mastering, during incremental migration.
5. Integrate and test. Exercise the browser workflow, run regression tests, and provide a Windows build and smoke checks. Before client rollout, compare voice generation, transcription, throughput, recovery, take selection and final export on the client's RTX 5090 with a backup of the existing project.
6. Publish downloadable releases. Keep pull request and main branch builds as validation artifacts. When a version tag such as `v1.0.0` is pushed, GitHub Actions must build and test the Windows installer, create a GitHub Release, attach the downloadable `.exe`, and publish release notes. Maintain a human-readable changelog in the repository and use its matching version entry in the release notes. Failed validation must prevent publication.

## Release criteria

A clean Windows install must use private dependencies and launch without a terminal. Closing and reopening must preserve edits, recordings and job history. A missing chosen take must block mastering. Updates must leave user projects and local models intact. Validate offline generation on the target GPU and sign the installer before general distribution. Each versioned GitHub Release must include the Windows installer and clear install and upgrade notes so users can download the app from the repository's Releases page. Future work includes migrating remaining editor screens to React, evaluating persistent GPU model residency against measured performance, and supporting other platforms.
