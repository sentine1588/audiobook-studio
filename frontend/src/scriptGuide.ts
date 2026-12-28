/** A manual ChatGPT handoff; Studio never sends a manuscript to a remote service. */
export const scriptGenerationPrompt = `Convert the attached EPUB, PDF or readable manuscript text into a complete, speaker-tagged Audiobook Studio voice plan. Process the ENTIRE book, every chapter in order, not just the first chapter or a sample.

Use the original manuscript as the source of truth. Extract all readable story text; preserve its wording and order, including narrative attributions. Exclude only clearly non-story material such as copyright notices and a table of contents; identify any exclusions. Never summarize, paraphrase, invent missing text, or silently omit pages. If the PDF is scanned, use OCR if possible and flag unreadable pages. If the complete source cannot be read, report that instead of claiming completion.

Maintain one consistent character roster throughout the book. Separate dialogue from narration, infer speakers using surrounding context, and group coherent phrases into manageable clips (usually 5–22 words). Use stable lowercase role IDs with underscores (e.g. narrator, iris, rowan). When processing a sequel, reuse exact role IDs from the prior voice plan or role roster if supplied; do not treat unknown_speaker placeholders as identified returning characters. Keep dialogue attributions with the narrator. If a speaker cannot be determined confidently, use a consistent unknown_speaker ID and list those clip locations for manual review. Do not invent character names.

Return a downloadable UTF-8 JSON file called Voice_Script.json in this exact schema_version 1 format:
{
  "title": "Example Book",
  "schema_version": 1,
  "chapters": {
    "1": {
      "name": "Chapter 1",
      "clips": [
        {"id": "001-01", "par": 1, "source": "Rain began to fall.", "text": "Rain began to fall.", "role": "narrator", "gap": 0.15},
        {"id": "002-01", "par": 2, "source": "Let's go.", "text": "Let's go.", "role": "iris", "gap": 0.15}
      ]
    }
  }
}

Use numbered chapter keys (1, 2, 3, ...); every chapter needs a nonempty clips array. Every clip must have exactly id, par, source, text, role and gap. The clip ID is unique within its chapter and follows 001-01 (3–10 digits, hyphen, 2–8 digits). par is the original one-based paragraph number; multiple clips may share it. source contains the original text span. text is the actual spoken text: preserve the wording, removing dialogue-only quotation marks if needed and applying only explicitly requested pronunciation changes. role is at most 80 characters, starts with a lowercase letter and contains lowercase letters, digits or underscores only. gap is in seconds (default 0.15, 0.075 for short dialogue-to-attribution transitions where appropriate).

Validate that every story word is covered once in source order, IDs are valid and unique within each chapter, and the whole JSON follows the schema. Report the chapter count, clip count, speaker roster, uncertain assignments and any text extraction issues alongside the file. Do not put comments, markdown fences, or extra properties inside clip objects. Do not generate audio.`
