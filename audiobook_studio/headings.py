"""Independent, narrator-bound cache for spoken chapter-number announcements."""
import re
from . import store as s
from .engine import speech as book


_SMALL = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()


def number_words(n):
    """English chapter numbers (the importer permits up to six digits)."""
    if n < 20:
        return _SMALL[n]
    if n < 100:
        q, r = divmod(n, 10)
        return _TENS[q] + (' ' + number_words(r) if r else '')
    unit, label = (1000, 'thousand') if n >= 1000 else (100, 'hundred')
    q, r = divmod(n, unit)
    return number_words(q) + ' ' + label + (' ' + number_words(r) if r else '')


def transcript(n):
    return 'Chapter ' + number_words(n)


def verified(n, heard, seconds):
    """Never allow a near-match to a different chapter number."""
    if not isinstance(heard, str) or not isinstance(seconds, (int, float)):
        return False
    clean = re.sub(r'(?<=\d),(?=\d)', '', heard.lower())
    words = re.findall(r'[a-z0-9]+', clean)
    spelled = transcript(n).lower().split()
    normalized = [w for i, w in enumerate(words)
                  if w != 'and' or not i or words[i-1] not in ('hundred', 'thousand')]
    return (book.grade({'text': transcript(n)}, seconds, transcript(n)) == '' and
            (words == ['chapter', str(n)] or normalized == spelled))


def ready(b, vh=None):
    """Return the newest compatible intact asset per chapter, not merely newest."""
    vh = s.vhash(b) if vh is None else vh
    narrator = vh.get('narrator')
    result = {}
    if not narrator:
        return result
    for a in s.assets(b['id'], 'heading'):
        m = a['meta']
        n = m.get('ch')
        if type(n) is not int or str(n) not in b['chapters'] or n in result or m.get('voice') != narrator:
            continue
        if m.get('generation') == 'studio-heading-v1':
            if (m.get('renderer'), m.get('model'), m.get('attention'), m.get('text')) != (
                    book.RENDERER, book.MODEL, b['attention'], transcript(n)):
                continue
            if not verified(n, m.get('heard', ''), m.get('seconds', 0)):
                continue
        elif not (b['id'] == 'existing' and b['attention'] == 'sdpa' and 'generation' not in m):
            # Older imported headings were registered only after the existing
            # cache scan verified their original model, narrator and PCM.
            continue
        try:
            path = s.safe(a['path'])
            st = path.stat()
            if s.pcmhash(str(path), (st.st_ino, st.st_ctime_ns, st.st_mtime_ns, st.st_size)) == m.get('hash'):
                result[n] = a
        except (OSError, ValueError, EOFError, s.wave.Error):
            pass
    return result


def require(b, nums, vh=None):
    vh = s.vhash(b) if vh is None else vh
    if not vh.get('narrator'):
        raise ValueError('Assign an available narrator in Voice Studio before including spoken chapter announcements, or export without announcements.')
    assets = ready(b, vh)
    missing = [str(n) for n in nums if n not in assets]
    if missing:
        raise ValueError('Generate missing or stale spoken announcements for chapter(s) ' +
                         ', '.join(missing) + ', or export without announcements.')
    return assets
