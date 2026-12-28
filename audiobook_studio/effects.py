"""Local, review-only SFX suggestions. No model, network access or story text edits."""
import io
import difflib
import json
import math
import re
import wave
from pathlib import Path

import numpy as np

from . import soundtrack as sound, store as s


# Match events rather than prop names. Filename aliases are deliberately more
# conservative than the text rules: a near miss should prompt manual selection.
def rule(name, pattern, aliases, ambience=False):
    return (name, re.compile(r'\b(?:' + pattern + r')\b', re.I),
            tuple(aliases.split('|')), ambience)


DOOR = r'(?:doors?|hatch(?:es)?|gates?|airlock)'
SABER = r'(?:light\s?sabers?|energy blades?)'
SHOTS = r'(?:blasters?|laser cannons?|laser rifles?)'
NEAR = r'\b[^.?!;]{0,38}?\b'
RULES = (
    rule('Door slam', rf'{DOOR}{NEAR}(?:slammed|banged shut)|slammed{NEAR}{DOOR}',
         'door slam|slamming door|hatch slam'),
    rule('Door opening', rf'{DOOR}{NEAR}(?:slid (?:open|aside)|hissed open|swung open|opened|creaked open)|(?:opened|opening){NEAR}{DOOR}',
         'door open|open door|door opening|sliding door|door slide|hatch open|airlock open'),
    rule('Door closing', rf'{DOOR}{NEAR}(?:slid (?:shut|closed)|hissed shut|swung shut|closed|sealed shut)|(?:closed|shut){NEAR}{DOOR}',
         'door close|door closing|close door|door shut|hatch close|airlock close'),
    rule('Door creak', rf'{DOOR}{NEAR}creaked(?! open)|creaking {DOOR}',
         'door creak|creaky door|creaking door'),
    rule('Footsteps', r'footsteps|footfalls|(?:boots|feet|heels) (?:pounded|clattered|crunched|echoed|thudded|clicked)',
         'footsteps|foot steps|footfalls|walking boots'),
    rule('Knocking', r'(?:knocked|rapped|knocking) (?:on|at|against) (?:the |a )?(?:door|window|gate)|knock at the door',
         'door knock|knocking|knock'),
    rule('Glass breaking', r'(?:glass|window|mirror|bottle) (?:broke|shattered|splintered)|(?:shattering|breaking) glass',
         'glass break|glass shatter|breaking glass|shattering glass|window smash'),
    rule('Metal impact', r'(?:metallic|metal) (?:clang|crash|clank|rattle)|clanging|clanking|clanged|clanked',
         'metal impact|metal clang|clank|metal clank|metal rattle'),
    rule('Splash', r'splashed (?:into|through|down)|(?:loud|heavy|great) splash|water splashed',
         'splash|water splash'),
    rule('Rain', r'rain (?:began|started|fell|poured|pattered|pelted|hammered|lashed)|(?:pouring|falling|steady|heavy) rain|(?:began|started) to rain',
         'rain|rainfall|rain storm', True),
    rule('Thunder', r'(?:boom|rumble|crack|clap|peal) of thunder|thunder (?:boomed|rolled|cracked|rumbled)|thunderclap',
         'thunder|thunderclap|thunder rumble'),
    rule('Wind', r'(?:howling|whistling|screaming|rushing|whipping) wind|wind (?:howled|whistled|roared|whipped)|gust of wind',
         'wind|wind howl|howling wind|wind gust', True),
    rule('Fire crackle', r'(?:fire|flames|campfire) crackled|crackling (?:fire|flames)',
         'fire crackle|crackling fire|campfire', True),
    rule('Birdsong', r'birds? (?:sang|chirped|twittered|trilled)|birdsong|chirping birds',
         'birdsong|bird song|birds chirping|bird chirp', True),
    rule('Alarm', r'(?:alarm|siren|klaxon)s? (?:rang|blared|wailed|sounded|went off|screamed)|(?:wailing|blaring) (?:alarm|siren|klaxon)s?',
         'alarm|siren|klaxon'),
    rule('Electronic beep', r'beep(?:s|ed|ing)?|electronic (?:chirp|bleep|tone)s?|(?:droid|comlink|console|panel) (?:chirped|bleeped)',
         'beep|beeps|bleep|droid chirp|electronic beep'),
    rule('Explosion', r'(?:loud|deafening|violent|huge|fiery|massive|second|third) explosion|explosion (?:rocked|shook|tore|ripped|echoed|erupted)|(?:bomb|grenade|ship|vehicle|mine|tank) exploded|detonated',
         'explosion|blast explosion|detonation'),
    rule('Gunshot', r'gunshots?|(?:rifle|pistol|gun) (?:fired|went off|cracked)|fired (?:a |his |her |the )?(?:shot|pistol|rifle|gun)',
         'gunshot|gun shot|pistol fire|rifle shot'),
    rule('Blaster fire', rf'(?:fired|firing|shots? from){NEAR}{SHOTS}|{SHOTS}{NEAR}(?:fired|blazed|erupted)|blaster (?:bolts?|fire|shots?|blasts?)|laser (?:fire|blasts?|bolts?)',
         'blaster fire|blaster shot|blaster bolt|blaster|laser shot|laser fire|laser blast'),
    rule('Lightsaber ignition', rf'(?:ignited|activated|switched on|flicked on|flicking on|turned on){NEAR}{SABER}|{SABER}{NEAR}(?:ignited|sprang to life|flared to life)|buzzing hiss',
         'lightsaber ignition|lightsaber ignite|lightsaber on|lightsaber power on|saber on|saber ignition|lightsaber activation'),
    rule('Lightsaber shutdown', rf'(?:deactivated|extinguished|switched off|shut off|turned off|turn off){NEAR}{SABER}|{SABER}{NEAR}(?:shut down|winked out|deactivated)',
         'lightsaber off|lightsaber power off|lightsaber shutdown|saber off|lightsaber deactivation'),
    rule('Lightsaber clash', rf'{SABER}{NEAR}(?:clashed|collided|sizzled|struck|crackled)|(?:clash|sizzle) of (?:the )?lightsabers',
         'lightsaber clash|saber clash|lightsaber hit|lightsaber impact'),
    rule('Lightsaber hum', rf'hum of (?:a |the )?{SABER}|{SABER}{NEAR}(?:hummed|buzzed|thrummed)',
         'lightsaber hum|saber hum|lightsaber buzz'),
    rule('Hyperspace jump', r'(?:jumped|leapt|vanished|plunged|accelerated|streaked|flashing|jump|entered) (?:into |to )?hyperspace|stars stretched into (?:lines|streaks)',
         'hyperspace jump|hyperspace|hyperdrive jump'),
    rule('Engine start', r'(?:engines?|motors?) (?:roared|whirred|rumbled|sputtered) to life|(?:started|fired up|revved) (?:the |its |his |her )?engines?',
         'engine start|engines start|engine ignition|engine rev'),
    rule('Engine rumble', r'(?:engines?|motors?) (?:roared|whined|rumbled|hummed)(?! to life)|(?:roar|hum|whine|rumble) of (?:the )?(?:engines?|motors?)',
         'engine rumble|engine roar|engine hum|engine whine', True),
    rule('Servo whine', r'(?:whine|whining|hum) of (?:the )?(?:servos|servomotors)|servos? (?:whined|whirred)',
         'servo whine|servo|servomotor'),
)
NEGATIVE = re.compile(r"\b(?:no|never|not|without|would|could|might|imagined|like|as if|speed of|sound like|remembered|didn['’]t)\b(?:\s+\w+){0,4}\s*$", re.I)


def events(chapter, clip):
    if clip['role'] not in ('narrator', 'narration') and not clip['role'].startswith('narrator_'):
        return
    text = clip['text']
    for name, pattern, aliases, ambience in RULES:
        for hit in pattern.finditer(text):
            if re.search(r'\b(?:like|speed of|as if)\b', hit[0], re.I):
                continue
            if NEGATIVE.search(text[max(0, hit.start()-64):hit.start()]) or re.search(
                    r"\b(?:not|never|would|could|might|didn['’]t)\b", hit[0], re.I):
                continue
            key = s.digest([chapter, clip['id'], clip['role'], text, name])[:32]
            yield dict(id=key, chapter=chapter, clip=clip['id'], text=text, phrase=hit[0],
                       name=name, ambience=ambience, position=hit.start()), aliases
            break


def filenames(files):
    for asset in files:
        stem = re.sub(r'([a-z])([A-Z])', r'\1 \2', Path(asset['name']).stem)
        tokens = re.findall(r'[a-z]+', re.sub(r'light[ _-]+saber', 'lightsaber', stem.lower()))
        yield ' ' + ' '.join(tokens) + ' ', asset['id']


TOKEN = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)


def word_key(word):
    return word.casefold().replace("'", "").replace('’', '')


def align_phrase(event, timings, duration):
    """Return a conservative estimate of the phrase's first spoken word."""
    script = list(TOKEN.finditer(event['text']))
    start = event['position']
    end = start + len(event['phrase'])
    phrase = [i for i, m in enumerate(script) if m.start() < end and m.end() > start]
    if not phrase or not isinstance(timings, list) or len(timings) > 256:
        return None
    heard, starts = [], []
    for timing in timings:
        try:
            ts, te = timing['start'], timing['end']
            matches = TOKEN.findall(timing['word'])
            if not matches:
                continue
            if (len(matches) != 1 or not all(math.isfinite(t) for t in (ts, te)) or
                not 0 <= ts < te <= duration + .001 or (starts and ts < starts[-1])):
                return None
            heard.append(word_key(matches[0]))
            starts.append(ts)
        except (KeyError, ValueError, TypeError):
            return None
    words = [word_key(m.group()) for m in script]
    matcher = difflib.SequenceMatcher(None, words, heard, autojunk=False)
    if words != heard and matcher.ratio() < .8:
        return None
    # Match all words in the phrase in a single, contiguous recognized run.
    # When the surrounding transcript differs, repeated phrases are ambiguous.
    target = words[phrase[0]:phrase[-1]+1]
    if words != heard and sum(heard[i:i+len(target)] == target for i in range(len(heard))) != 1:
        return None
    for a,b,n in matcher.get_matching_blocks():
        if a <= phrase[0] and phrase[-1] < a+n:
            return round(starts[b+phrase[0]-a], 3)
    return None


def timing_for_take(event, row):
    if not row or not row.get('take'):
        return dict(shift=0, timing='unavailable', take=None)
    take = row['take']
    try:
        with wave.open(str(s.safe(row['path'])), 'rb') as wav:
            length = wav.getnframes()/wav.getframerate()
    except (OSError, EOFError, wave.Error, ValueError):
        return dict(shift=0, timing='unavailable', take=None)
    fallback = round(min(15, length * event['position']/len(event['text'])), 3)
    stored = s.one('select meta from takes where id=?', take)
    try:
        words = json.loads(stored['meta']).get('word_times', []) if stored else []
        aligned = align_phrase(event, words, length)
    except (ValueError, TypeError, AttributeError):
        aligned = None
    if aligned is not None:
        return dict(shift=aligned, timing='whisper', take=take)
    return dict(shift=fallback, timing='estimated', take=take)


def scan(book):
    catalog = sound.catalog(book['id'])
    files = [a for a in catalog['sounds'] if a['kind'] == 'sfx']
    names = list(filenames(files))
    rejected = set(book.get('rejected_sfx', []))
    matches = {}
    results = []
    for n, chapter in book['chapters'].items():
        existing = book.get('soundtrack', {}).get(n, [])
        for clip in chapter['clips']:
            for event, aliases in events(int(n), clip):
                if aliases not in matches:
                    matches[aliases] = list(dict.fromkeys(
                        aid for alias in aliases for filename, aid in names if ' '+alias+' ' in filename))
                ids = matches[aliases]
                placed = next((c for c in existing if c['id'] == event['id']), None)
                if not placed:
                    placed = next((c for c in existing if c['clip'] == clip['id'] and c['asset'] in ids), None)
                if placed:
                    event.update(anchor=placed['clip'], shift=placed['shift'])
                state = 'placed' if placed else 'rejected' if event['id'] in rejected else 'pending'
                results.append(dict(event, state=state, asset=placed['asset'] if placed else next(iter(ids), ''),
                                    own=bool(placed and placed['id'] == event['id'])))
    # Use the selected takes only. No chapter mixes or timing files are required.
    takes = {(int(n), row['id']): row for n, rows in s.status(book).items()
             for row in rows if row['take']} if results else {}
    for item in results:
        row = takes.get((item['chapter'], item['clip']))
        timing = timing_for_take(item, row)
        item.update(ready=bool(timing['take']), timing=timing['timing'], take=timing['take'])
        if item['state'] == 'placed':
            # Existing placements retain their offset. Only scanner-owned
            # cues whose anchor still matches the original line can realign.
            if (item['own'] and item.get('anchor') == item['clip'] and
                    timing['timing'] == 'whisper'):
                item['suggested_shift'] = timing['shift']
        else:
            item['shift'] = timing['shift']
    return dict(rev=book['rev'], suggestions=results, files=files, issues=catalog['issues'])


def audition(take, path, cue):
    """Short in-memory clip preview. Never writes a job, take, cue or export."""
    def decode(source):
        raw = s.convert(source, '-vn', '-t', '20', '-ar', str(sound.HZ), '-ac', '2', '-f', 'f32le', '-')
        return np.frombuffer(raw, dtype='<f4').reshape(-1, 2)
    voice, fx = decode(take), decode(path)
    onset = round(cue['shift'] * sound.HZ)
    if onset >= len(voice):
        raise ValueError('Move the effect earlier to hear it during this line.')
    end = onset + round(cue['duration'] * sound.HZ)
    bus = np.zeros((min(20*sound.HZ, max(len(voice), end)), 2), dtype=np.float32)
    bus[:len(voice)] = voice
    sound.place(bus, fx, dict(c=cue, onset=onset, end=end))
    out = io.BytesIO()
    with wave.open(out, 'wb') as w:
        w.setparams((2, 2, sound.HZ, 0, 'NONE', ''))
        w.writeframes((np.clip(bus, -1, 1) * 32767).astype('<i2').tobytes())
    return out.getvalue()
