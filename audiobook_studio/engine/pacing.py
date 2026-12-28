"""Contextual dialogue pacing and verification of legacy narrator recordings."""
import functools
import re

from . import speech as book


# Common speech-tag subjects work regardless of the book's cast. Names come
# from each script's role IDs, not from a seed book or a voice reference name.
SUBJECT = (
    r"(?:he|she|they|it|I|you|we|"
    r"(?:their|his|her|my|our|your|the twins['’])\s+(?:father|mother|uncle|brother|sister|friend)|"
    r"(?:the|his|her|their|my|our|your)\s+(?:(?:young|little|small|miniature|old|older|tall|former)\s+)?"
    r"(?:droid|translator|pilot|twins|girl|boy|woman|man|soldier|trooper|companion|father|friend|"
    r"guard|captain|officer|teacher|doctor|child|stranger))"
)
# Do not interpret a title, determiner or placeholder as a shortened name.
ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "prof", "st"}
NOT_SHORT_NAME = ABBREVIATIONS | {"a", "an", "the", "sir", "lady", "lord", "captain",
                                  "doctor", "professor", "unknown", "speaker"}
VERB = (
    r"(?:said|asked|answered|replied|responded|added|continued|interrupted|"
    r"whispered|murmured|muttered|mumbled|shouted|yelled|cried|exclaimed|"
    r"called|screamed|shrieked|hissed|growled|snapped|retorted|"
    r"assured|explained|agreed|suggested|warned|begged|insisted|"
    r"told|admitted|observed|remarked|protested|complained|"
    r"announced|declared|repeated|commanded|ordered|promised|"
    r"chuckled|gasped|sputtered|stammered|inquired|translated|"
    r"confirmed|concluded|offered|commented|corrected|reported|"
    r"grumbled|reminded|pleaded|put\s+in|spoke\s+up|piped\s+up)"
)
ADVERB = r"(?:\s+(?:then|finally|quietly|softly|calmly|quickly|simply|slowly|immediately|nervously|eagerly|firmly|dryly|gravely|hesitantly))?"

def is_narrator(role):
    return role in ("narrator", "narration") or role.startswith("narrator_")


@functools.lru_cache(maxsize=64)
def tag_pattern(role_ids):
    """Compile one reusable attribution pattern for an active roster.

    Role IDs are stable lowercase identifiers, often with underscores for
    spaces. Match full names and, when sensible, their first or last word.
    Treat separators flexibly for names written with hyphens or apostrophes.
    """
    aliases = set()
    for role in role_ids:
        if is_narrator(role) or role.startswith("unknown_speaker"):
            continue
        words = [w for w in role.split("_") if w]
        if not words:
            continue
        aliases.add(tuple(words))
        if len(words) > 1:
            for word in (words[0], words[-1]):
                if word.isalpha() and len(word) > 1 and word not in NOT_SHORT_NAME:
                    aliases.add((word,))
    def spelling(part):
        # A role slug can omit internal hyphens and apostrophes (e.g. Bo-Bee),
        # and abbreviated titles can keep their period in the manuscript.
        word = r"[-'’]?".join(map(re.escape, part))
        return word + (r"\.?" if part in ABBREVIATIONS else "")
    names = [r"[\s_\-'’]+".join(map(spelling, parts))
             for parts in sorted(aliases, key=lambda xs: (-sum(map(len, xs)), xs))]
    subject = "(?:" + "|".join([SUBJECT, *names]) + ")"
    return re.compile(r"^\s*(?:" + subject + ADVERB + r"\s+" + VERB +
                      r"|" + VERB + ADVERB + r"\s+" + subject + r")\b", re.I)


def is_dialogue_tag(previous, current, tag=None):
    if (is_narrator(previous["role"]) or not is_narrator(current["role"])
            or previous["par"] != current["par"]):
        return False
    if tag is None:
        tag = tag_pattern((previous["role"],))
    # "source" retains the manuscript spelling even after pronunciation
    # overrides alter the spoken text (for example, a character's name).
    return any(tag.match(value.lstrip().lstrip('“”‘’"\'')) is not None
               for value in (current["text"], current.get("source", "")))


def ending(item):
    # Dialogue source may have closing quotation marks after punctuation.
    return item["text"].rstrip().rstrip('”"’').rstrip()


def transition(items, i, tag=None):
    if tag is None:
        tag = tag_pattern(tuple(sorted({item["role"] for item in items})))
    previous, current = items[i-1], items[i]
    a, b = previous["role"], current["role"]
    same_par = previous["par"] == current["par"]
    a_narrator, b_narrator = is_narrator(a), is_narrator(b)
    end = ending(previous)
    if not a_narrator and a != b and end.endswith(("—", "–", "--")):
        return 50, "interruption"
    if is_dialogue_tag(previous, current, tag):
        return 75, "dialogue to attribution"
    # A speech attribution is tied to the immediately preceding speaker.
    # If a different character responds after that attribution, allow a beat.
    if i >= 2 and a_narrator and not b_narrator and is_dialogue_tag(items[i-2], previous, tag):
        earlier = items[i-2]
        if earlier["role"] != b:
            if ending(earlier).endswith("?"):
                return 250, "question response after attribution"
            return 200, "different speaker after attribution"
        if same_par:
            return 75, "attribution to resumed dialogue"
    if not a_narrator and not b_narrator and a != b:
        if end.endswith("?"):
            return 250, "question response"
        return 200, "speaker change"
    if b_narrator and not same_par:
        return 250, "new narration paragraph"
    if a == b and same_par and not end.endswith((".", "?", "!", "…")):
        return 55, "within a sentence"
    return 150, "sentence or ordinary transition"


def legacy_chapter_one(root, items):
    # The approved Chapter 1 narrator A was assembled by narrator_only.py.
    directory = root / "output" / "narrator_only"
    candidates = sorted(directory.glob("*/Heirs_Chapter_01_Narrator_A.wav"),
                        key=lambda p: p.stat().st_mtime_ns, reverse=True)
    for master in candidates:
        base = master.parent
        try:
            if not all(book.cached(base, x) for x in items):
                continue
            # Ensure the individual clips are the same audio as the completed
            # chapter, including the user's selected narrator A.
            pcm = book.read_pcm(master)
            timing = master.with_name(master.stem+"_timing.tsv")
            stamps = {}
            for line in timing.read_text(encoding="utf8").splitlines():
                stamp, ident, role, text = line.split("\t", 3)
                stamps[ident] = (round(float(stamp)*book.RATE), role, text)
            for x in items:
                start, role, text = stamps[x["id"]]
                if (role, text) != (x["role"], x["text"]):
                    raise ValueError("Clip text differs from the completed chapter")
                data = book.read_pcm(base/(x["id"]+".wav"))
                if pcm.find(data, max(0, 2*(start-13)), 2*(start+13)+len(data)) < 0:
                    raise ValueError("Clip audio differs from the completed chapter")
            print("Using verified original Chapter 1 narrator A:", master, flush=True)
            return base
        except (OSError, ValueError, KeyError, EOFError):
            continue
    raise RuntimeError("No completed Chapter 1 narrator A render with matching verified clips was found")
