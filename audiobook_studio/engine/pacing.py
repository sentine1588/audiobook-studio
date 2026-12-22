"""Contextual dialogue pacing and verification of legacy narrator recordings."""
import re

from . import speech as book


SUBJECT = (
    r"(?:he|she|they|it|jason|jacen|jaina|tenel\s+ka|raynar|luke(?:\s+skywalker)?|"
    r"han(?:\s+solo)?|em[-\s]*tee[-\s]*dee|em\s+teedee|tionne|qorl|peckhum|"
    r"(?:their|his|her|the twins')\s+(?:father|mother|uncle|brother|sister|friend)|"
    r"(?:the|his|her)\s+(?:young|little|small|miniature|old|older|tall|former)?\s*"
    r"(?:droid|translator|pilot|jedi|twins|girl|boy|woman|man|soldier|trooper|companion|father|friend))"
)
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
TAG = re.compile(r"^\s*(?:" + SUBJECT + ADVERB + r"\s+" + VERB +
                 r"|" + VERB + ADVERB + r"\s+" + SUBJECT + r")\b", re.I)


def is_dialogue_tag(previous, current):
    return (previous["role"] != "narrator" and current["role"] == "narrator"
            and previous["par"] == current["par"]
            and TAG.match(current["text"].lstrip('“”"\'')) is not None)


def ending(item):
    # Dialogue source may have closing quotation marks after punctuation.
    return item["text"].rstrip().rstrip('”"’').rstrip()


def transition(items, i):
    previous, current = items[i-1], items[i]
    a, b = previous["role"], current["role"]
    same_par = previous["par"] == current["par"]
    end = ending(previous)
    if a != "narrator" and a != b and end.endswith(("—", "–", "--")):
        return 50, "interruption"
    if is_dialogue_tag(previous, current):
        return 75, "dialogue to attribution"
    # A speech attribution is tied to the immediately preceding speaker.
    # If a different character responds after that attribution, allow a beat.
    if i >= 2 and a == "narrator" and b != "narrator" and is_dialogue_tag(items[i-2], previous):
        earlier = items[i-2]
        if earlier["role"] != b:
            if ending(earlier).endswith("?"):
                return 250, "question response after attribution"
            return 200, "different speaker after attribution"
        if same_par:
            return 75, "attribution to resumed dialogue"
    if a != "narrator" and b != "narrator" and a != b:
        if end.endswith("?"):
            return 250, "question response"
        return 200, "speaker change"
    if b == "narrator" and not same_par:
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
