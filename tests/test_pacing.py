"""Script-specific dialogue pacing and sample-accurate assembly regression."""
import unittest

from tests import test_studio as suite
from tests.fixtures import tone
from audiobook_studio.engine import pacing
from audiobook_studio import mix, store as s


def clip(i, text, role="narrator", par=1, source=None):
    return dict(id=f"{i:03}-01", par=par, role=role, gap=.15,
                text=text, source=text if source is None else source)


class PacingCases(unittest.TestCase):
    def test_attribution_uses_active_names(self):
        tag = pacing.tag_pattern(("narrator", "vera_sun", "o_neil", "dr_vega", "ro_beebee", "unknown_speaker_1"))
        dialog = clip(1, "Wait!", "vera_sun")
        for line in ("Vera Sun asked.", "Vera softly asked.", "asked Sun.",
                     "asked Vera Sun.", "asked Vera-Sun.", "O’Neil replied.", "Dr. Vega said.",
                     "Ro-Bee-Bee replied.", "she whispered.",
                     "the guard replied.", "I said.", "  “Vera replied."):
            with self.subTest(line=line):
                self.assertEqual(pacing.transition([dialog, clip(2, line)], 1, tag),
                                 (75, "dialogue to attribution"))
        for line in ("Jacen said.", "Vera Sun ran.", "Vera Sunshine asked.",
                     "Something that Vera asked startled him.", "unknown speaker 1 said.",
                     "He walked away."):
            with self.subTest(line=line):
                self.assertEqual(pacing.transition([dialog, clip(2, line)], 1, tag),
                                 (150, "sentence or ordinary transition"))
        # Different paragraph or dialogue rather than narration remains distinct.
        self.assertEqual(pacing.transition([dialog, clip(2, "Vera said.", par=2)], 1, tag),
                         (250, "new narration paragraph"))
        self.assertEqual(pacing.transition([dialog, clip(2, "Vera said.", "o_neil")], 1, tag),
                         (200, "speaker change"))
        # Pronunciation-only edits can change a name in the spoken text.
        self.assertEqual(pacing.transition([dialog, clip(2, "Veera Sahn replied.",
                                                       source="Vera Sun replied.")], 1, tag),
                         (75, "dialogue to attribution"))

    def test_resumed_dialogue_and_narrator_alias(self):
        dialog = clip(1, "Where?", "vera_sun")
        attribution = clip(2, "Vera Sun asked.", "narrator_alternate")
        self.assertEqual(pacing.transition([dialog, attribution], 1),
                         (75, "dialogue to attribution"))
        self.assertEqual(pacing.transition([dialog, attribution, clip(3, "There?", "vera_sun")], 2),
                         (75, "attribution to resumed dialogue"))
        self.assertEqual(pacing.transition([dialog, attribution, clip(3, "Here.", "o_neil", par=2)], 2),
                         (250, "question response after attribution"))
        self.assertEqual(pacing.transition([clip(1, "Look.", "vera_sun"), attribution,
                                           clip(3, "Okay.", "o_neil")], 2),
                         (200, "different speaker after attribution"))

    def test_assembly_reuses_selected_audio_and_manual_gap(self):
        suite.setup()
        book = s.create(dict(title="Pacing regression", schema_version=1, chapters={
            "1": dict(clips=[clip(1, "Wait!", "vera_sun"),
                             clip(2, "Vera Sun replied."),
                             clip(3, "Now.", "vera_sun"),
                             clip(4, "The rain fell.", par=2)]),
            "2": dict(clips=[clip(1, "Here.", "o_neil"),
                             clip(2, "asked O’Neil.")])
        }))
        hashes = s.vhash(book)
        keys = []
        for chapter in book["chapters"]:
            for line in s.clips(book, chapter):
                path = s.ROOT / "output" / str(chapter) / (line["id"] + ".wav")
                tone(path, .1)
                s.record(book, int(chapter), line, hashes, path,
                         {"heard": line["text"]}, accepted=True)
                keys.append(s.speechkey(book, chapter, line, hashes))
        before = s.status(book)
        self.assertEqual([line["ms"] for line in before["1"]], [0, 75, 75, 250])
        self.assertEqual([line["ms"] for line in before["2"]], [0, 75])
        s.edit(book, 1, "gap", dict(clip="002-01", ms=650))
        s.edit(book, 1, "pace", dict(values={"attribution to resumed dialogue": 82}))
        book = s.load(book["id"])
        after = s.status(book)
        self.assertEqual([row["ms"] for row in after["1"]], [0, 650, 82, 250])
        self.assertEqual(after["1"][1]["why"], "manual")
        self.assertEqual([s.speechkey(book, ch, line, hashes) for ch in book["chapters"]
                          for line in s.clips(book, ch)], keys)
        self.assertEqual([(x["take"], x["path"], x["hash"]) for rows in before.values() for x in rows],
                         [(x["take"], x["path"], x["hash"]) for rows in after.values() for x in rows])
        folder = s.mkdir(s.ROOT / "output" / "pacing_assembly")
        mix.chapter(book, 1, after["1"], folder, partial=False)
        assembly, = s.assets(book["id"], "assembly")
        marks = assembly["meta"]["markers"]
        self.assertEqual([m["ms"] for m in marks], [0, 650, 82, 250])
        self.assertEqual(marks[1]["sample"], round(.1 * s.RATE) + round(.650 * s.RATE))
        data = s.book.read_pcm(s.safe(assembly["path"]))
        for mark, row in zip(marks, after["1"], strict=True):
            raw = mix.pcm(row)
            self.assertEqual(data[2 * mark["sample"]:2 * mark["sample"] + len(raw)], raw)
