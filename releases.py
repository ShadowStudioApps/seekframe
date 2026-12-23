"""The release calendar (3.59): what each YouTube channel has scheduled and published, what is about to go wrong, and the
next free slot.

Two sources, merged: YouTube itself (youtube.list_uploads / videos_by_id: read-only, about 3 quota units a channel, cached in
~/.shadow_schedule.json when the owner presses Refresh) and Seekframe's own record of every upload (~/.shadow_uploads.json,
also filled once from the old log lines). The record works offline and knows which file became which video; YouTube knows
what was done in Studio. Warnings: a file uploaded twice, two episodes in one slot, a Short before its full video, copies
with the same title, a publish time that passed while the video stayed private, nothing scheduled ahead.

No Tk and no network here (refresh_channel() and collect() get the youtube module). Times are UTC inside, this PC's zone in texts."""
import collections, datetime as dt, glob, json, logging, os, re, statistics, tempfile, threading
log = logging.getLogger('shadow')

UTC = dt.timezone.utc
SLOT = dt.timedelta(minutes=60)     # two releases closer than this share a slot
RECENT = dt.timedelta(days=45)      # warnings about older videos are noise
CHECK_AGE = dt.timedelta(minutes=10)   # an upload check reads the channel again when the last reading is older
KEEP = dt.timedelta(days=30)        # YouTube API data is refreshed or deleted after 30 days (Developer Policies III.E.4)
RELEASED = ('public', 'scheduled', 'sent', 'missed')   # states that take a place in the calendar
_LOCK = threading.RLock()

# the warnings in English (the MCP server, the upload notes); the window passes them through tr() (test_i18n reads this)
TEXTS = {
    'same_file': 'This file was already uploaded on {0}: {1}',
    'same_title': 'A video with this title is already on the channel: {0}',
    'slot_taken': '"{0}" is already set for {1}',
    'clash': 'Two episodes at {0}: "{1}" and "{2}"',
    'short_first': 'The Short comes out before its full video: "{0}" ({1})',
    'duplicate': '{0} copies of "{1}" on the channel: {2}',
    'missed': 'Still private after its publish time {1}: "{0}"',
    'failed': 'YouTube could not use "{0}"',
    'nothing_ahead': 'Nothing is scheduled. Next free slot: {0}',
    'tag_title': 'The TITLE looks like a list of tags: "{0}"',
    'past': 'Its planned time {0} has passed: it would go up Private, not scheduled.',
}
STATES = {'public': 'Public', 'unlisted': 'Unlisted', 'scheduled': 'Scheduled', 'private': 'Private', 'missed': 'Missed',
          'failed': 'Failed', 'sent': 'Sent'}


# ---------------------------------------------------------------- files (SHADOW_UPLOADS / SHADOW_SCHEDULE / SHADOW_LOG: tests)
def uploads_file(): return os.environ.get('SHADOW_UPLOADS') or os.path.join(os.path.expanduser('~'), '.shadow_uploads.json')
def cache_file(): return os.environ.get('SHADOW_SCHEDULE') or os.path.join(os.path.expanduser('~'), '.shadow_schedule.json')
def log_file(): return os.environ.get('SHADOW_LOG') or os.path.join(os.path.expanduser('~'), 'shadow.log')


def _read(path):
    try:
        with open(path, encoding='utf-8') as f: d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}


def _write(path, obj):
    tmp = f'{path}.{os.getpid()}.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(obj, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


# ---------------------------------------------------------------- small helpers
def parse_time(s):
    """RFC 3339 -> aware UTC datetime, or None."""
    try: t = dt.datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except ValueError: return None
    return (t if t.tzinfo else t.replace(tzinfo=UTC)).astimezone(UTC)


def iso(t): return t.astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')
def when_text(t, tz=None): return t.astimezone(tz).strftime('%a %d %b %H:%M') if t else ''


def at_local(day, hour, minute, tz=None):
    """That wall-clock time on that day in `tz` (None = this PC's zone, its own summer-time rules) -> UTC."""
    naive = dt.datetime.combine(day, dt.time(hour, minute))
    return (naive.replace(tzinfo=tz) if tz else naive.astimezone()).astimezone(UTC)


def norm_title(s):
    """Titles compared without case, punctuation, emoji or hashtags."""
    return ' '.join(re.findall(r'\w+', re.sub(r'#\w+', ' ', (s or '').casefold())))


def _name(s): return re.sub(r'\W+', '', (s or '').casefold())
def tag_title(title):
    """Tags pasted into the title (a broken TITLE: line): five or more comma-separated pieces, every one of them short.
    A real title that ends in a list ("Colors Song for Kids | Red, Yellow, ...") starts with a long piece."""
    parts = (title or '').split(',')
    return len(parts) >= 5 and all(len(re.findall(r'\w+', p)) <= 5 for p in parts)


def is_short(title='', file=None, duration=None):
    """A Short: our file is *_shorts.mp4; a video made elsewhere says #shorts or is no longer than a minute."""
    if file: return bool(re.search(r'_shorts(_\d+)?\.mp4$', file, re.I))
    if re.search(r'#shorts?\b', title or '', re.I): return True
    return duration is not None and duration <= 61


def episode_of(file):
    """The full video and its Short of one episode: same folder, same name without _shorts (and without the _2, _3 a second
    render in the episode's own folder gets)."""
    if not file: return None
    folder, name = os.path.split(file)
    stem = re.sub(r'_shorts(_\d+)?$', '', os.path.splitext(name)[0], flags=re.I)
    home = os.path.basename(folder)
    if home and re.fullmatch(re.escape(home) + r'_\d+', stem, re.I): stem = home
    return (os.path.normcase(folder), stem.lower())


# ---------------------------------------------------------------- the upload record
def uploads():
    """Every upload Seekframe made (newest last): dict(id, channel_id, channel, title, file, size, publish_at, privacy, at).
    Until the first upload writes the record, it is read from the old log lines."""
    path = uploads_file()
    d = _read(path).get('uploads', []) if os.path.exists(path) else backfill_from_log(log_file())
    return [u for u in d if isinstance(u, dict) and u.get('id')]


_LOG_UPLOAD = re.compile(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+ INFO (?:youtube|mcp) upload (.+?\.mp4) -> (.+?) '
                         r'https://youtu\.be/([\w-]{11})(.*)$', re.I)


def backfill_from_log(path, skip_dirs=None):
    """The uploads in shadow.log and its one rotated copy (the window and the MCP server logged them). Files under the temp
    folder (test runs) are left out. A file changed after its upload keeps no size, so a new render never matches it."""
    skip = [os.path.normcase(os.path.abspath(d)) + os.sep for d in ([tempfile.gettempdir()] if skip_dirs is None else skip_dirs)]
    lines = []
    for p in (path + '.1', path):
        try:
            with open(p, encoding='utf-8', errors='replace') as f: lines += [l for l in f if 'youtu.be/' in l]
        except OSError: pass
    out = []
    for line in lines:
        m = _LOG_UPLOAD.match(line.rstrip('\r\n'))
        if not m: continue
        when, mp4, channel, vid, rest = m.groups()
        if any(os.path.normcase(os.path.abspath(mp4)).startswith(d) for d in skip): continue
        try: at = dt.datetime.strptime(when, '%Y-%m-%d %H:%M:%S').astimezone(UTC)   # the log's time is local
        except ValueError: continue
        pm = re.search(r'publish=(\S+)', rest)
        try:
            st = os.stat(mp4); size = st.st_size if st.st_mtime <= at.timestamp() + 60 else None
        except OSError: size = None
        out.append(dict(id=vid, channel_id=None, channel=channel, title=None, file=os.path.abspath(mp4), size=size,
                        publish_at=pm.group(1) if pm and pm.group(1) != 'None' else None, privacy=None, at=iso(at)))
    return out


def record(mp4, video_id, channel_id, channel, title, publish_at=None, privacy=None, at=None):
    """Called after every successful upload (youtube.upload_video: the window, the MCP server and the CLI)."""
    try: size = os.path.getsize(mp4)
    except OSError: size = None
    rec = dict(id=video_id, channel_id=channel_id, channel=channel, title=title, file=os.path.abspath(mp4), size=size,
               publish_at=publish_at, privacy=privacy, at=iso(at or dt.datetime.now(UTC)))
    with _LOCK:
        rest = [u for u in uploads() if u['id'] != video_id]
        _write(uploads_file(), dict(version=1, uploads=rest + [rec]))


# ---------------------------------------------------------------- the YouTube listing (cached)
def cache():
    """{channel_id: dict(title, fetched_at, videos [youtube.videos_by_id dicts])}; a reading older than 30 days is deleted."""
    with _LOCK:
        channels = _read(cache_file()).get('channels', {})
        old = dt.datetime.now(UTC) - KEEP
        fresh = {k: v for k, v in channels.items() if (parse_time(v.get('fetched_at')) or old) > old}
        if len(fresh) != len(channels):
            try: _write(cache_file(), dict(version=1, channels=fresh))
            except OSError: pass
        return fresh


def _belongs(u, channel_id, title):
    return u.get('channel_id') == channel_id if u.get('channel_id') else _name(u.get('channel')) == _name(title)


def refresh_channel(yt, channel_id, title, now=None):
    """Read the channel's newest uploads (and any older one in the record) from YouTube into the cache."""
    ids = yt.list_uploads(channel_id)
    seen = set(ids)
    more = [u['id'] for u in uploads() if u['id'] not in seen and _belongs(u, channel_id, title)]
    videos = yt.videos_by_id(channel_id, ids + more)
    with _LOCK:
        channels = cache()
        channels[channel_id] = dict(title=title, fetched_at=iso(now or dt.datetime.now(UTC)), videos=videos)
        _write(cache_file(), dict(version=1, channels=channels))
    return videos


def stale(channel_id, max_age=CHECK_AGE, now=None):
    """True when this channel was never read, or its last reading is older than max_age."""
    at = parse_time((cache().get(channel_id) or {}).get('fetched_at'))
    return at is None or (now or dt.datetime.now(UTC)) - at > max_age


def ensure_fresh(yt, channel_id, title, max_age=CHECK_AGE):
    """Read the channel again before an upload check when the last reading is old (Studio may have scheduled something
    since). None = done or not needed, else why it could not be read (the check then uses what is known)."""
    if not stale(channel_id, max_age): return None
    try: refresh_channel(yt, channel_id, title)
    except Exception as e:
        log.warning('release calendar: %s not read: %s', title, e); return str(e) or type(e).__name__
    return None


def channel_entry(cached, channel_id, title):
    return cached.get(channel_id) or next((c for c in cached.values() if _name(c.get('title')) == _name(title)), None)


def channel_list(cached, ups, signed=()):
    """[(id, title)] of every channel we know: signed in, read before, or uploaded to (old log lines only have the name)."""
    out = {}
    for c in signed: out[_name(c['title'])] = (c['id'], c['title'])
    for cid, c in cached.items(): out.setdefault(_name(c.get('title')), (cid, c.get('title') or cid))
    for u in ups:
        if u.get('channel'): out.setdefault(_name(u['channel']), (u.get('channel_id') or u['channel'], u['channel']))
    return sorted(out.values(), key=lambda x: x[1].casefold())


def releases(channel_id, title, cached, ups, now=None):
    """Every video of one channel we know about, newest first: dict(id, title, state (see STATES), when (UTC or None), short,
    episode, file, views, at, source 'youtube'|'seekframe')."""
    now = now or dt.datetime.now(UTC)
    entry = channel_entry(cached, channel_id, title) or {}
    fetched = parse_time(entry.get('fetched_at'))
    vids = {v['id']: v for v in entry.get('videos', []) if v.get('id')}
    mine = {u['id']: u for u in ups if _belongs(u, channel_id, title)}
    # if YouTube gave no publishAt at all, the record's one is used for the videos still private
    told = any(v.get('publish_at') for v in vids.values())
    out = []
    for vid in list(vids) + [i for i in mine if i not in vids]:
        v, u = vids.get(vid), mine.get(vid)
        if v is None:
            at = parse_time(u.get('at'))
            if fetched and at and at < fetched - dt.timedelta(minutes=10): continue   # YouTube was asked and has it no more
        if v and v.get('upload_status') == 'deleted': continue
        pub = parse_time((v or u).get('publish_at') or (None if told or not u else u.get('publish_at')))
        if v and v.get('upload_status') in ('failed', 'rejected'): state, when = 'failed', pub
        elif v and v.get('privacy') in ('public', 'unlisted'): state, when = v['privacy'], parse_time(v.get('published_at'))
        elif v: state, when = (('scheduled' if pub > now - SLOT else 'missed'), pub) if pub else ('private', None)
        elif pub: state, when = ('scheduled' if pub > now else 'sent'), pub
        elif u.get('privacy') in ('public', 'unlisted'): state, when = u['privacy'], parse_time(u.get('at'))
        else: state, when = 'private', None
        file = (u or {}).get('file')
        name = (v or {}).get('title') or (u or {}).get('title') or os.path.splitext(os.path.basename(file or vid))[0]
        out.append(dict(id=vid, title=name, state=state, when=when, short=is_short(name, file, (v or {}).get('duration')),
                        episode=episode_of(file), file=file, views=(v or {}).get('views'),
                        at=parse_time((u or {}).get('at')) or parse_time((v or {}).get('published_at')),
                        source='youtube' if v else 'seekframe'))
    return sorted(out, key=lambda r: r['when'] or r['at'] or dt.datetime.min.replace(tzinfo=UTC), reverse=True)


# ---------------------------------------------------------------- rhythm, free slots, warnings
def rhythm(rels, tz=None, now=None):
    """The channel's habit, from its full videos of the last and next 60 days (Shorts when it has nothing else):
    dict(times [(hour, minute) local], gap (days between release days), per_day). None without releases."""
    now = now or dt.datetime.now(UTC)
    pool = [r for r in rels if r['when'] and r['state'] in RELEASED and abs(r['when'] - now) <= dt.timedelta(days=60)]
    pool = sorted([r for r in pool if not r['short']] or pool, key=lambda r: r['when'])[-24:]
    if not pool: return None
    local = [r['when'].astimezone(tz) for r in pool]
    count = collections.Counter((t.hour, t.minute - t.minute % 5) for t in local)
    times = sorted(t for t, n in count.items() if n >= max(2, len(local) / 4)) or [count.most_common(1)[0][0]]
    days = sorted({t.date() for t in local})
    gaps = [(b - a).days for a, b in zip(days, days[1:])]
    per_day = min(max(1, round(len(local) / len(days))), len(times))
    return dict(times=times, gap=max(1, round(statistics.median(gaps))) if gaps else 1, per_day=per_day)


def next_free(rels, tz=None, now=None, count=1, habit=None):
    """The next `count` free release slots (UTC) in the channel's own rhythm: a day is taken when it is full or closer than
    the usual gap to another release. [] without history."""
    now = now or dt.datetime.now(UTC)
    habit = habit or rhythm(rels, tz, now)
    if not habit: return []
    full = [r for r in rels if r['when'] and r['state'] in RELEASED and not r['short']]
    busy = {}
    for r in full or [r for r in rels if r['when'] and r['state'] in RELEASED]:
        busy.setdefault(r['when'].astimezone(tz).date(), []).append(r['when'])
    out, day = [], now.astimezone(tz).date()
    for _ in range(400):
        if len(out) >= count: break
        if day in busy or not any(0 < abs((day - d).days) < habit['gap'] for d in busy):
            for h, m in habit['times']:
                taken = busy.get(day, [])
                if len(out) >= count or len(taken) >= habit['per_day']: break
                slot = at_local(day, h, m, tz)
                if slot > now + SLOT and not any(abs(slot - x) < SLOT for x in taken):
                    out.append(slot); busy.setdefault(day, []).append(slot)
        day += dt.timedelta(days=1)
    return out


def suggest_slots(rels, need, planned=(), now=None, tz=None):
    """A free slot for each key of `need`, in order, one each, in the channel's rhythm; `planned` = times the same batch
    already takes. {key: UTC time} (keys without a slot are left out)."""
    taken = [dict(when=t, state='scheduled', short=False) for t in planned]
    habit = rhythm(rels, tz, now)
    return dict(zip(need, next_free(rels + taken, tz, now, count=len(need), habit=habit)))


def warnings(rels, now=None, tz=None, complete=True):
    """What needs the owner's eye on one channel, most urgent first: [dict(kind (a TEXTS key), ids, args (for the text))].
    complete=False (never read from YouTube) leaves out what only YouTube can know."""
    now = now or dt.datetime.now(UTC)
    recent = lambda r: (r['when'] or r['at'] or now) >= now - RECENT
    live = [r for r in rels if r['state'] != 'failed']
    out = []
    for r in rels:
        if r['state'] in ('failed', 'missed') and recent(r):
            out.append(dict(kind=r['state'], ids=[r['id']], args=[r['title'], when_text(r['when'], tz)]))
    out += [dict(kind='tag_title', ids=[r['id']], args=[r['title'][:60]]) for r in live if recent(r) and tag_title(r['title'])]
    ahead = sorted((r for r in live if r['state'] == 'scheduled' and not r['short']), key=lambda r: r['when'])
    for a, b in zip(ahead, ahead[1:]):
        if b['when'] - a['when'] < SLOT:
            out.append(dict(kind='clash', ids=[a['id'], b['id']], args=[when_text(a['when'], tz), a['title'], b['title']]))
    for s in live:   # a Short that comes out while its full video does not (or later)
        if not s['short'] or not s['episode'] or s['state'] not in ('public', 'scheduled', 'sent') or not recent(s): continue
        fulls = [r for r in live if not r['short'] and r['episode'] == s['episode']]
        if not fulls: continue
        titles = {norm_title(r['title']) for r in fulls}   # a copy re-uploaded in Studio counts too
        same = fulls + [r for r in live if not r['short'] and norm_title(r['title']) in titles]
        if any(r['state'] in ('public', 'unlisted') or (r['when'] and r['when'] <= s['when'] + SLOT) for r in same): continue
        out.append(dict(kind='short_first', ids=[s['id']] + [r['id'] for r in fulls], args=[fulls[0]['title'], when_text(s['when'], tz)]))
    groups = {}
    for r in live if complete else []:   # "on the channel" is YouTube's to say: the record keeps deleted videos too
        if norm_title(r['title']): groups.setdefault((norm_title(r['title']), r['short']), []).append(r)
    for g in groups.values():
        if len(g) > 1 and any(recent(r) for r in g):
            states = ', '.join(STATES[r['state']] for r in g)
            out.append(dict(kind='duplicate', ids=[r['id'] for r in g], args=[len(g), g[0]['title'], states], states=[r['state'] for r in g]))
    released = [r for r in live if r['when'] and now - RECENT <= r['when'] <= now and r['state'] in RELEASED]
    if complete and len(released) >= 3 and not any(r['state'] == 'scheduled' for r in live):
        slot = next_free(rels, tz, now)
        if slot: out.append(dict(kind='nothing_ahead', ids=[], args=[when_text(slot[0], tz)]))
    return out


def text(w, tr=None):
    """A warning as a sentence; tr = the window's translator (i18n.t)."""
    template = TEXTS[w['kind']]
    args = w.get('args', [])
    if tr:
        args = [', '.join(tr(STATES[s]) for s in w['states']) if w['kind'] == 'duplicate' and i == 2 else a for i, a in enumerate(args)]
        return tr(template, *args)
    return template.format(*args)


def batch_clashes(items, tz=None):
    """Different episodes set for one slot among videos about to be uploaded together: items [(mp4, title, publish_at)]."""
    fulls = sorted(((parse_time(p), episode_of(mp4), title) for mp4, title, p in items if p and not is_short(title, mp4)), key=lambda x: x[0])
    return [dict(kind='clash', ids=[], args=[when_text(a[0], tz), a[2], b[2]]) for a, b in zip(fulls, fulls[1:])
            if b[0] - a[0] < SLOT and a[1] != b[1]]


def check_upload(mp4, channel, title, publish_at=None, now=None, tz=None):
    """Before an upload to `channel` (dict(id, title)): what is wrong with it - [dict(kind same_file|same_title|slot_taken|
    tag_title|past, ids, args)]. Offline: the record and the last YouTube listing."""
    now = now or dt.datetime.now(UTC)
    ups = uploads()
    rels = releases(channel['id'], channel['title'], cache(), ups, now)
    known = {r['id']: r for r in rels}
    path = os.path.abspath(mp4)
    name = os.path.basename(os.path.normcase(path))
    try: size = os.path.getsize(mp4)
    except OSError: size = None
    out, seen = [], set()
    if tag_title(title): out.append(dict(kind='tag_title', ids=[], args=[title[:60]]))
    for u in reversed(ups):   # the newest upload of this very file (name + size); older copies are only marked as seen
        if size and u.get('size') == size and os.path.basename(os.path.normcase(u.get('file') or '')) == name and u['id'] in known:
            if not out or out[-1]['kind'] != 'same_file':
                out.append(dict(kind='same_file', ids=[u['id']], args=[when_text(parse_time(u.get('at')), tz), f"https://youtu.be/{u['id']}"]))
            seen.add(u['id'])
    short, episode = is_short(title, path), episode_of(path)
    for r in rels:
        if r['id'] not in seen and r['state'] != 'failed' and r['short'] == short and norm_title(title) and norm_title(r['title']) == norm_title(title):
            out.append(dict(kind='same_title', ids=[r['id']], args=[f"https://youtu.be/{r['id']}"])); seen.add(r['id'])
    slot = parse_time(publish_at) if publish_at else None
    if slot and slot <= now + dt.timedelta(minutes=5):   # prepare() drops it: the video would go up Private, unscheduled
        out.append(dict(kind='past', ids=[], args=[when_text(slot, tz)])); slot = None
    if slot and not short:
        for r in rels:
            if (r['id'] not in seen and r['state'] == 'scheduled' and not r['short'] and r['episode'] != episode
                    and abs(r['when'] - slot) < SLOT):
                out.append(dict(kind='slot_taken', ids=[r['id']], args=[r['title'], when_text(r['when'], tz)]))
    return out


# ---------------------------------------------------------------- rendered, not uploaded yet
def ready_to_upload(out_dir, cached, ups, parse_metadata, now=None, days=30):
    """Episodes under Save to (<channel>/<episode>/ with metadata.txt), newest full video and Short of each, that are neither
    in the record nor on YouTube by title. Only file times and metadata.txt are read (OneDrive downloads no video)."""
    now = now or dt.datetime.now(UTC)
    sent = {os.path.basename(u.get('file') or '').casefold() for u in ups}
    out = []
    for meta_path in glob.glob(os.path.join(glob.escape(out_dir or '.'), '*', '*', 'metadata.txt')):
        folder = os.path.dirname(meta_path)
        newest = {}
        try:
            with os.scandir(folder) as entries:
                for e in entries:
                    low = e.name.lower()
                    if not low.endswith('.mp4') or low.endswith('.part.mp4'): continue
                    short, mtime = is_short(file=e.name), e.stat().st_mtime
                    if mtime > newest.get(short, (0, None))[0]: newest[short] = (mtime, e.path)
        except OSError: continue
        if not newest or max(m for m, _ in newest.values()) < now.timestamp() - days * 86400: continue
        try:
            with open(meta_path, encoding='utf-8-sig') as f: meta = parse_metadata(f.read())
        except (OSError, ValueError): continue
        for short, (mtime, path) in sorted(newest.items()):
            own = meta.get('short' if short else 'full')
            sec = own or meta.get('full') or {}
            channel = sec.get('channel') or (meta.get('full') or {}).get('channel') or os.path.basename(os.path.dirname(folder))
            entry = next((c for c in cached.values() if _name(c.get('title')) == _name(channel)), None)
            if entry is None or os.path.basename(path).casefold() in sent: continue   # not read from YouTube: cannot tell
            title = sec.get('title') or os.path.splitext(os.path.basename(path))[0]
            there = entry.get('videos', [])   # sent by other means (Studio, another tool)? A Short without a title of its own
            if short and not own: there = [v for v in there if is_short(v.get('title'), None, v.get('duration'))]   # is only a Short
            if norm_title(title) in {norm_title(v.get('title')) for v in there}: continue
            out.append(dict(mp4=path, channel=entry['title'], title=title, publish_at=sec.get('publish_at'), short=short, mtime=mtime))
    return sorted(out, key=lambda x: (-x['mtime'], x['short']))


# ---------------------------------------------------------------- everything at once (the Schedule page, the MCP tool)
def collect(yt, out_dir, now=None):
    """Every channel (releases, warnings, free slots) and what is rendered but not uploaded, from the record, the cached
    listing and the folders under Save to (no network)."""
    now = now or dt.datetime.now(UTC)
    ups, cached, signed = uploads(), cache(), yt.channels()
    rows = []
    for cid, title in channel_list(cached, ups, signed):
        entry = channel_entry(cached, cid, title)
        rels = releases(cid, title, cached, ups, now)
        rows.append(dict(id=cid, title=title, rels=rels, complete=entry is not None, fetched=parse_time((entry or {}).get('fetched_at')),
                         signed=any(c['id'] == cid for c in signed),
                         warnings=warnings(rels, now, complete=entry is not None), free=next_free(rels, now=now, count=4)))
    by_name = {_name(r['title']): r for r in rows}
    ready = {}
    for item in ready_to_upload(out_dir, cached, ups, yt.parse_metadata, now):
        e = ready.setdefault(os.path.dirname(item['mp4']), dict(items=[], channel=item['channel']))
        e['items'].append(item)
    out = []
    for folder, e in ready.items():
        items = sorted(e['items'], key=lambda x: x['short'])
        head, row = items[0], by_name.get(_name(e['channel']))
        notes = check_upload(head['mp4'], row, head['title'], head['publish_at'], now=now) if row else []
        out.append(dict(folder=folder, channel=e['channel'], title=head['title'], publish_at=parse_time(head['publish_at']) if head['publish_at'] else None,
                        mp4s=[i['mp4'] for i in items], shorts=sum(i['short'] for i in items), notes=notes, suggest=None,
                        mtime=max(i['mtime'] for i in items)))
    for row in rows:   # a publishing plan: episodes without a usable time get the channel's next free slots, oldest plan first
        mine = sorted((e for e in out if e['channel'] == row['title']), key=lambda e: (e['publish_at'] or now, e['mtime']))
        need = [i for i, e in enumerate(mine) if not e['publish_at'] or any(n['kind'] in ('past', 'slot_taken') for n in e['notes'])]
        planned = [e['publish_at'] for i, e in enumerate(mine) if i not in need]
        for i, slot in suggest_slots(row['rels'], need, planned, now=now).items(): mine[i]['suggest'] = slot
    out.sort(key=lambda e: (e['channel'], e['suggest'] or e['publish_at'] or now))
    return dict(now=now, rows=rows, ready=out, signed=len(signed))
