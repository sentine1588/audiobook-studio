# Studio 1.2 compatibility

Studio retains the original renderer identifier across Windows packaging, source refactoring and line-ending changes. A change to speech generation semantics requires a new identifier.

- [`speech.py`](../audiobook_studio/engine/speech.py) handles model loading, reference identity, PCM, transcript grading, spelling normalization and VoiceDesign.
- [`batch.py`](../audiobook_studio/engine/batch.py) handles native batches and benchmark measurements. The worker commits accepted takes before splitting failed batches.
- [`pacing.py`](../audiobook_studio/engine/pacing.py) classifies transitions and verifies the original alternate Chapter 1 narration against its timing file.
- [`mastering.py`](../audiobook_studio/engine/mastering.py) prepares music loops and checks exported chapter markers. [`mix.py`](../audiobook_studio/mix.py) assembles selected audio and applies the mix.

## Preservation rules

The initial linked-project scan uses `Heirs_of_the_Force_Full_Voice_Script.json`, approved role pairs and canonical aliases. It checks the stored signature against the renderer hash, model, original mode, attention, hashed directory name, per-role reference and exact original item. The recorded PCM digest must match. Compatible sibling renders can contribute matching items. Studio binds the separate Narrator A fallback to the initial reference hashes after waveform and marker verification. That older format cannot independently prove which reference file originally produced a recording. If these current references differ from the original cast, review Chapter 1 before production.

The importer reads rejected take logs, alternate spoken text stored in `tts_text`, timing TSVs, batch reports, saved masters and compatible chapter announcement caches. The optional legacy title cache requires an exact matching narrator signature and accepted PCM. The app can include those saved announcements. It does not synthesize missing headings automatically. A changed original plan requires a fresh JSON import as a separate book. Scans leave originals in place. A project with a different actual renderer hash should be inspected for compatibility before generating missing lines.

Opening a library adds any missing speaker colors, worker attempt counters and editor preference storage. Theme and mix changes are independent of project revisions. Keep the entire project root together, including voices, output, scripts and the hidden Studio folder. Book snapshots, job states and take choices are transactional. Paths are relative to a selected workspace. Studio uses new directories for each job or resumed attempt and indexes approved audio by book, chapter, stable clip ID, text, role, reference hash, model, renderer and attention. The loaded renderer and its fixed default decoding settings define the speech version. Pauses and mastering options stay outside that key. Failed replacements preserve the last valid take for the same text and voice. Editing the words or changing the voice makes the previous take historical until the matching settings are restored. Assembly validates PCM again. A stale file is never restored from a status count alone.

Use the original terminal workflow or Studio as the authority for a particular production pass. Existing CLI output can be rescanned. New Studio changes do not rewrite original command-line caches, reference pairs or masters. To roll back the application, stop it and retain the hidden Studio directory with your backup. Your original CLI remains usable.

## Music & SFX

Cue lists live in each project revision, keyed by chapter. Earlier projects start with an empty list. Studio Mastering resolves cue anchors against the selected takes and pacing. Original command-line exports ignore the Studio timeline.

## Operational limits

Use one running Studio instance per production library. The queue holds the active CLI render locks and one Studio GPU lock per root. Separate unrelated roots on the same machine cannot coordinate through that lock. Jobs use cooperative stop points. Imported legacy audio depends on the source files remaining accessible. Studio streams raw PCM during mastering and supports RF64 for oversized WAV exports. Chapter listening copies still use standard WAV. Check free disk space before long renders and use shorter chapter groups for exceptionally long books. Track levels and automatic speech verification should always receive a listening pass.
