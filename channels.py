"""Channel profiles for New video, and what Seekframe writes for one (3.60): metadata.txt and Arabic subtitles. Pure: no Tk.
The AI supplies texts only (a JSON answer); every field that YouTube or Seekframe acts on is written here, so an answer can
never schedule an upload, name a file or move a video to another channel."""
import json, os, re
import subtitles
from scene_paths import safe_rel_folder

ARABIC = re.compile(r'[\u0600-\u06ff]')
# YouTube categories a channel can choose (id -> the name the form shows)
CATEGORIES = {'27': 'Education', '28': 'Science and technology', '24': 'Entertainment', '1': 'Film and animation', '10': 'Music'}
CHAPTER = re.compile(r'^\s*[-*\u2022(\[]?\s*((?:\d{1,2}:)?\d{1,2}:\d{2})\b')
KEPT = re.compile(r'^\s*(AUDIENCE|AI|CATEGORY|LANGUAGE|CHANNEL|THUMBNAIL)\s*:', re.I)


def clean(p):
    """One stored profile with every field and its type, or None."""
    if not isinstance(p, dict): return None
    name = ' '.join(str(p.get('name') or '').split())
    if not name: return None
    return dict(name=name, dir=str(p.get('dir') or ''), style=str(p.get('style') or ''),
                ending=' '.join(str(p.get('ending') or '').split()), arabic=bool(p.get('arabic')), kids=bool(p.get('kids')),
                ai=bool(p.get('ai', True)), template=os.path.basename(str(p.get('template') or '')),
                category=str(p.get('category')) if str(p.get('category')) in CATEGORIES else '27')


def load(stored):
    out, seen = [], set()
    for p in stored if isinstance(stored, list) else []:
        c = clean(p)
        if c and c['name'].casefold() not in seen: seen.add(c['name'].casefold()); out.append(c)
    return out


def find(stored, name):
    n = (name or '').casefold()
    return next((p for p in load(stored) if p['name'].casefold() == n), None) if n else None


def name_problem(name, stored, editing=None):
    """'empty' | 'bad' (it cannot be a folder name as written) | 'taken' | None. editing: the profile's old name."""
    name = ' '.join((name or '').split())
    if not name: return 'empty'
    if safe_rel_folder(name) != name or re.search(r'[\\/]', name) or name[0] in '"\'' or name[-1] in '"\'': return 'bad'
    old = (editing or '').casefold()
    if name.casefold() != old and find(stored, name): return 'taken'
    return None


# ---------------------------------------------------------------- metadata.txt
def _line(s, limit):
    return ' '.join(str(s or '').split())[:limit].strip()


def clock(seconds):
    """A cue's start as a chapter time (m:ss)."""
    return f'{int(seconds) // 60}:{int(seconds) % 60:02d}'


def _seconds(t):
    n = 0
    for part in t.split(':'): n = n * 60 + int(part)
    return n


def _body(s, starts=(), chapters=True):
    """A description that cannot add a field or a section of its own, and whose chapter times are real ones: a line that
    starts with a time stays only when a subtitle cue starts then (or at 0:00); chapters=False drops them all."""
    import youtube
    keep = [l.rstrip() for l in str(s or '').splitlines()]   # the same line breaks youtube.parse_metadata reads
    keep = [l for l in keep if not (youtube._FIELD.match(l.strip()) or l.strip().startswith('==='))]
    real = {0} | {int(x) for x in starts}
    keep = [l for l in keep if not (CHAPTER.match(l) and (not chapters or _seconds(CHAPTER.match(l).group(1)) not in real))]
    return '\n'.join(keep).strip()[:4000]


def _tags(v):
    items = v if isinstance(v, list) else str(v or '').split(',')
    return [t for t in (_line(x, 60).replace(',', ' ') for x in items) if t][:15]


def parse_answer(text):
    """The AI's JSON (a code fence around it is allowed) -> dict. ValueError when there is no usable title."""
    t = (text or '').strip()
    m = re.search(r'\{.*\}', t, re.S)
    if not m: raise ValueError('the answer is not JSON')
    d = json.loads(m.group(0))
    if not isinstance(d, dict) or not _line(d.get('title'), 100): raise ValueError('the answer has no title')
    return d


def compose(profile, texts=None, voiced=True, starts=(), thumb=None):
    """metadata.txt for one New video. texts None = only the channel's own fields (written first, so the render already
    goes to the channel's folder when a later step fails). starts: the cue start times (chapter times are checked).
    thumb: the file name of the video's thumbnail (not the Short's), written only when there is one."""
    out = []
    for head, pre in (('FULL VIDEO', ''), ('SHORT', 'short_')):
        out.append(f'=== {head} ===')
        if texts:
            title = _line(texts.get(pre + 'title') or texts.get('title'), 100)
            desc = _body(texts.get(pre + 'description') or texts.get('description'), starts, chapters=not pre)   # a Short has none
            if pre and '#shorts' not in desc.lower(): desc = (desc + '\n#shorts').strip()
            out += [f'TITLE: {title}', 'DESCRIPTION:', desc, f"TAGS: {', '.join(_tags(texts.get('tags')))}"]
        out += [f"AUDIENCE: {'yes' if profile['kids'] else 'no'}", f"AI: {'yes' if profile['ai'] else 'no'}", f"CATEGORY: {profile['category']}"]
        if voiced: out.append('LANGUAGE: en')
        if not pre and thumb: out.append(f'THUMBNAIL: {thumb}')
        if not pre: out.append(f"CHANNEL: {profile['name']}")
        out.append('')
    return '\n'.join(out)


def carry(old, new):
    """A metadata.txt written again (AI... > Write YouTube text) keeps what the channel decided: the old file's CHANNEL,
    AUDIENCE, AI, CATEGORY and LANGUAGE, in the video's and the Short's section (THUMBNAIL: the video's only). Without a
    CHANNEL: new is left as it is."""
    import youtube
    m = youtube.parse_metadata(old or '')
    f = m.get('full') or {}
    if not f.get('channel'): return new
    fields = [f"{key}: {'yes' if f[k] else 'no'}" for key, k in (('AUDIENCE', 'kids'), ('AI', 'ai')) if f.get(k) is not None]
    fields += [f'{key}: {f[k]}' for key, k in (('CATEGORY', 'category'), ('LANGUAGE', 'language')) if f.get(k)]
    blocks = [[]]
    for line in (new or '').splitlines():
        if KEPT.match(line): continue
        if re.match(r'^\s*===+.*===+\s*$', line) and any(x.strip() for x in blocks[-1]): blocks.append([])
        blocks[-1].append(line)
    out = []
    for i, block in enumerate(blocks):
        while block and not block[-1].strip(): block.pop()
        out += block + fields
        if i == 0: out += ([f"THUMBNAIL: {f['thumbnail']}"] if f.get('thumbnail') else []) + [f"CHANNEL: {f['channel']}"]
        out.append('')
    return '\n'.join(out)


# ---------------------------------------------------------------- Arabic subtitles
def arabic_srt(words, ranges):
    """arabic_lines() as .srt text."""
    return subtitles.format_srt(arabic_lines(words, ranges)[0])


def arabic_lines(words, ranges):
    """words (words.json) + [[first cue, last cue, text], ...] (1-based, the cues of subtitles.cues) -> ([(start, end,
    text)], [(first, last)]). ValueError when a cue is skipped or repeated, or a text is empty or not Arabic."""
    cues = subtitles.cues(subtitles.words_list(words))
    if not isinstance(ranges, list) or not ranges: raise ValueError('"arabic" is missing')
    lines, entries, want = [], [], 1
    for r in ranges:
        if isinstance(r, dict): r = [r.get('first'), r.get('last'), r.get('text')]
        if not (isinstance(r, list) and len(r) == 3 and type(r[0]) is int and type(r[1]) is int):
            raise ValueError('every entry is [first cue, last cue, "Arabic text"]')
        a, b, text = r[0], r[1], _line(r[2], 400).replace('-->', ' ')
        if a != want or b < a or b > len(cues): raise ValueError(f'entry starting at cue {a}: cue {want} of {len(cues)} comes next')
        if not ARABIC.search(text): raise ValueError(f'cue {a}: the text is not Arabic')
        lines.append((cues[a - 1][0], cues[b - 1][1], text)); entries.append((a, b)); want = b + 1
    if want != len(cues) + 1: raise ValueError(f'cues {want}..{len(cues)} are not translated')
    return lines, entries
