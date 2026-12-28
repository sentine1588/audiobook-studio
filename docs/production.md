# Production guide

[Quick start](../README.md#your-first-chapter) · [Setup and recovery](runbook.md) · [Compatibility](compatibility.md)

## Prepare the script

Choose **Library → Import book** or drop one EPUB or JSON voice plan onto the library. Check the title and choose **Create project**. Each import creates a separate project.

| Source | What to check |
| --- | --- |
| EPUB | Studio reads UTF-8 XHTML in spine order. Each entry with readable text becomes a chapter. Check headings, front matter, footnotes, and skipped entries. Scans and encrypted books need a readable text source. |
| Pasted text | Start each paragraph on a new line. The paste creates one chapter. Use **Add a chapter** in **Script** for the next one. |
| [Studio voice plan](../examples/Night_Crossing.json) | A v1 JSON plan preserves speaker assignments. To link a Studio 1.2 plan to its recordings, follow the [migration guide](runbook.md#migrate-a-studio-12-library). |

### Generate a full-cast script with ChatGPT (optional)

For automatic speaker identification without downloading another model, open **Library → Import book → Generate a voice script with ChatGPT**. Attach a readable EPUB or PDF you have permission to process in ChatGPT, copy the included prompt, and request the whole book. If EPUB upload is unavailable, use a text-selectable PDF or UTF-8 manuscript text with chapter headings. For a sequel, supply the prior role roster or voice plan so the same characters keep their exact IDs. Download the resulting `Voice_Script.json` and import that JSON here. Follow the report for any unreadable pages or uncertain speakers, and review the assignments before generation.

This is a manual handoff: using the prompt is optional, and Studio does not send books to ChatGPT or require an API key. PDF is not a direct Studio import format. You can still import EPUB or paste text and tag speakers yourself.

In **Script**, check the speaker on each line. EPUB and pasted text start with provisional narrator assignments. Use **Confirm this chapter** after reviewing them.

- **Split** a line where the speaker changes. You can choose different word boundaries for the original and spoken text. To merge lines, they must be adjacent and share a paragraph and role.
- **Pronunciations** replaces a whole word throughout the book, matching case. Try the new spelling on one line first. Changing spoken text keeps the source intact and requires fresh audio for the affected lines.
- **Book settings → Revision history** lets you restore an earlier script. **Export voice plan** saves a JSON copy without recordings or approvals.

## Cast the book

**Voice Studio** shares voice references across your library. Each book has its own cast. To reuse assignments from a previous book, choose **Reuse previous cast**, select a source book, review the exact role matches, and apply the selected references. Existing assignments are kept, unavailable references and unknown-speaker placeholders are skipped, and no audio is generated. Select optional pronunciation rules from the same source; conflicting rules and rules affecting approved audio are protected and skipped. Book revisions retain the previous cast.

- **Design voice** fills **Audition text** with a line spoken by the selected character. Use **Try another** to cycle through up to five lines, or edit the text without changing the script. **Use script** restores the suggested line. Characters without dialogue get sample text. Describe the voice, accent, and delivery, then generate three to five readings to compare.
- **Import reference** takes a clean recording you have permission to use and an exact transcript. Aim for 5–15 seconds. Trim in seconds, leaving the end at zero to use the rest of the file. The trimmed sample can be at most 29 seconds. Studio keeps the original upload.

Use **Test clone** to hear a new sentence before assigning a voice. Listen for likeness, accent, and pronunciation. Changing a role’s reference requires new takes for that role. To transfer a voice, export its ZIP and import the extracted WAV and transcript on the other machine.

## Generate and review takes

Select chapters in **Overview**. Search narrows the list while keeping your selection. **Select for review** selects chapters with flagged clips or speaker checks. The **Selection** panel shows the next action and job progress. **Generate missing** fills gaps and replaces invalid clips. The disk estimate assumes 2.5 words per second and excludes retries.

Open **Audio review** to compare takes against the source and Whisper transcript. Filter by speaker or status, search by clip ID or text, or jump to a time on the speaker timeline. Flag issues as you listen.

Choose **Review whole book** to move through flagged clips, rejected or failed takes and provisional speaker checks in chapter order. Approving a take or resolving the current issue advances to the next clip, even across chapter boundaries. If a separate flag or speaker check remains, resolve it or use Next issue to skip it for now. **Retry & next** queues a replacement without leaving review; queued items reappear if the retry fails. Use Refresh queue to review fresh recordings. Unstarted, unflagged clips remain in Generation; the queue does not regenerate them automatically.

- To replace a reading, check its box and choose **Retry selected**. **Select visible** checks all clips matching the current filters. A failed retry leaves the earlier take available. Choose **Keep current performance** to resolve the failure if the earlier take sounds right.
- To accept a transcript mismatch, listen to every word before choosing **Approve after listening**. **Accept exact alias** checks normalized words and duration.
- To hear an unfinished chapter, build partial playback. Missing clips are skipped, so timestamps can change when the chapter is complete. Use the version menu to compare assemblies.

In the desktop editor, the keyboard icon opens the shortcut list. Move focus outside text fields and controls to use the navigation keys.

| Shortcut | Action |
| --- | --- |
| Ctrl+F | Find a clip in Script or Audio review |
| Ctrl+S | Save clip edits, pacing, book settings or sound cues |
| Up / Down | Move through clips that match the filters |
| Alt+Up / Alt+Down | Switch chapters |
| Space | Play or pause the timeline |

**Job queue** runs one job at a time per library. Rejection counts include repeated attempts at the same line. Pause and cancel take effect at checkpoints, which can take time during model loading or encoding. See [recovering an interrupted job](runbook.md#recovery).

<details>
<summary>Batch size and generation settings</summary>

Set the default SDPA batch size in **Settings → General**, or choose 1, 2, 4, 8, or **Auto** on the project. Use **Benchmark** to compare throughput on your GPU. **Book settings** also offers FlashAttention 2 for single clips. Changing the backend changes which cached takes match.

Qwen uses CUDA, bfloat16, transcript-conditioned prompts per role, temperature 0.75, top-p 0.95, repetition penalty 1.05, and `non_streaming_mode=False`. The worker groups lines by word count and restores script order for assembly. Whisper checks mono 16 kHz audio against the script and duration limits.

</details>

## Adjust pacing

**Pacing** adds silence in milliseconds between clips. Short dialogue attributions such as “Vera said” or “asked Dr. Vega” use the character role IDs in the current book and common speech tags, rather than a fixed list of characters. Change a book-wide rule or override a single transition. Clear an override to restore automatic timing. Pauses inside the recording remain audible. Pacing changes reuse the selected speech recordings, but update assembly and onward timing. Choose **Assemble** to save a new chapter version with timing and gap files.

## Music and sound effects

### Find effects in the script

In **Music & SFX**, save any timeline edits, then choose **Scan for sound effects**. The scan runs locally across all chapters, even before you generate narration. It uses English phrases in narrator lines (`narrator`, `narration` and `narrator_…`) to identify actions such as a door slamming, a lightsaber igniting or rain starting. It can miss events or suggest a sound for a figurative description. Review the highlighted words in context.

1. Search by effect or script text, or filter by chapter. **Matched** means a filename in your effects library fits the suggestion. Names such as `Door_Slam_01.wav` and `Lightsaber_Ignition.wav` help. For **Missing file**, choose an existing recording or **Import effect**. An import adds the file to the shared library.
2. Listen with **Hear effect**. Set the delay from the start of the line, volume, duration and looping. New narration stores optional word timestamps during verification using the existing Whisper model. If the selected take has matching timestamps for the highlighted phrase, the initial delay uses that estimated onset; older takes or uncertain matches fall back to a position-based estimate. **Preview with narration** plays up to 20 seconds of that take and the proposed effect. Without a take the delay starts at zero. Check the timing by listening after generation.
3. **Accept & save** immediately adds a cue to the line. The cue follows that line when pacing changes. Open **Placed** to jump to the timeline once narration is available. When a new take provides word timing, **Use word timing** explicitly replaces the saved delay for a scanner-created cue on its original line while preserving other cue settings. Rescanning never moves an existing cue or changes a manually placed effect. **Reject** hides the suggestion on future scans of that line. Use **Rejected** to restore it.

Scanning and previewing leave the script, saved cues and rendered audio unchanged. Rescanning recognizes previously accepted cues and matching manual placements. To hear everything together, use the chapter preview below.

### Edit the timeline

1. In **Audio review**, pause near a line and choose **Place sound**, or open **Music & SFX**. The editor builds a temporary listening copy from selected takes. Fill any gaps before rendering.
2. Choose **Music** or **Effects** and select **Import audio**. WAV, MP3, M4A, and FLAC are supported. The upload limit is 512 MB per request. To share files between books, place them in `music/` or `sound_effects/` and rescan.
3. Click the waveform or jump to a time. Use the play button to audition a file, then press **+** to place it. Gold blocks are music and purple blocks are effects.
4. Drag a block or set precise boundaries with **Start here** and **End here**. **Start in file** skips part of the original recording. **Loop** repeats it. **Lower under speech** reduces the volume during dialogue.
5. Choose **Save cues** before leaving. **Render 25 s preview** also saves and starts the preview up to three seconds before the playhead.

For example, to play forest ambience from 01:10 to 01:42, place it at 01:10, seek to 01:42, and choose **End here**. Loop the file if it lasts less than 32 seconds. Add a twig snap at 01:23.500 and preview the overlap.

### Timing and playback

Each cue follows a speech clip at a fixed offset. Changing an earlier pause moves the clip and cue together. The cue keeps its duration, so recheck the end after editing dialogue. Move or remove a cue before merging away its anchor. Restore, replace, or mute missing audio sources.

**Play** approximates volume changes for a quick timing check. Render a preview for long files over 20 minutes, formats the player cannot decode, and an accurate mix with fades, looping, ducking, and peak limiting. The editor timeline excludes chapter announcements and gaps. Listen to the final export to verify transitions.

### Continuous background music

Timeline cues stop at chapter boundaries. For music that spans chapters, use **Normal track** in **Mastering**. Add an **Action track** and a [v1 cue map](../examples/Heirs_Music_Cues.json) to switch music for particular scenes. The first and last clips in each interval are inclusive. Transitions happen inside the interval.

Music offsets are in seconds. Looping blends the seam. With looping off, the track plays once and ends in silence. Export adjacent chapters together to check the transition.

## Export

Set the title, author, series, and JPEG or PNG cover in **Book settings**. Resolve missing takes, failed replacements, flags, and provisional speakers for every chapter you plan to export. **Mastering** checks the selected audio files again before mixing.

| Format | Audio | Use |
| --- | --- | --- |
| M4B | 160 kbps AAC, 48 kHz stereo | Audiobook with ordered chapter markers and cover art |
| MP3 | 192 kbps, 48 kHz stereo | Playback on general-purpose audio players |
| WAV | 16-bit PCM, 48 kHz stereo | Further editing, with RF64 for large files and no embedded cover |

- Leave **Include placed sounds** on for timeline cues. Set both background tracks to **None** if you already placed all the music. For speech alone, also turn off placed sounds.
- Select **Keep a separate dry WAV** for an additional unprocessed 24 kHz mono speech file.
- To add spoken chapter numbers, assign a narrator in Voice Studio and select **Generate missing announcements** in Mastering. This separate job generates and verifies only missing or outdated announcements for the export range; existing story takes are not replaced. The verified announcements can be played individually. Check **Include spoken chapter announcements** to include them, or uncheck it to export without announcements. Changing narrator or attention settings invalidates incompatible announcements; the older audio remains on disk. Use **Generate preview chapter announcement** if the preview covers a chapter outside the selected export range.
- Start with a 90-second preview. The defaults are −18 LUFS for speech, −30 LUFS for music, and a two-second chapter gap. Spoken announcements use a half-second chapter gap by default and a fixed half-second pause before the story. Ducking defaults to a 0.09 threshold, 2:1 ratio, 65 ms attack, and 700 ms release. Limiting and ducking can change final loudness.

## Manage your library

Open **Settings → General** to find the library folder and choose a theme. Studio stores the application and models separately. Close Studio before backing up the entire library, including the hidden `.audiobook-studio` folder.

```text
audiobook-project/
  books/               EPUBs and scripts, one folder per book
  music/               shared music and ambience
  sound_effects/       shared effects
  voices/              references, transcripts, and auditions
  output/              original recordings, takes, chapters, and masters
  scripts/             original voice plans and utilities
  .audiobook-studio/   index, preferences, imports, logs, and older media
```

Place an EPUB or `script.json` in `books/<book name>/` to see it under **Available to import**. If both appear, choose the JSON to keep speaker assignments. Speaker colors persist across books. You can copy pronunciation rules from another book and review them before applying them.

Use **Book settings → Project health & storage** to find missing files, inspect take sizes, or clear temporary listening copies. Keep linked originals in place. After an external render, choose **Rescan original cache** on the linked project.

To remove a book from the library, finish or pause active jobs, then click the trash icon on the book’s card. Trash keeps the files on disk. Restore the book, recordings, and job history from **Settings → Trash**.
