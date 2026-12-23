"""The release calendar (3.59): releases.py + youtube.list_uploads / videos_by_id. Temp files and a local fake Google server
only: never the network, never the owner's record, log or tokens.
  C1 the upload record: read from the old log lines until the first upload writes it (temp-folder files left out)
  C2 the listing: uploads playlist (two pages) + the record's older ids; one cache entry per channel
  C3 states: public, scheduled, missed, failed, private; a deleted video leaves; no publishAt from YouTube -> the record's
  C4 the channel's rhythm and the next free slots, the same local time on both sides of the summer-time change
  C5 warnings: clash, Short before its full video, duplicates (only once YouTube was read), missed, nothing scheduled
  C6 before an upload: same file, same title, slot already taken by another episode (never by its own Short)
  C7 rendered and not uploaded: newest full + Short per episode, by the record and by title
Usage: python tests/test_releases.py     exit 0 = all PASS"""
import datetime as dt, http.server, json, os, shutil, sys, tempfile, threading, urllib.parse
from zoneinfo import ZoneInfo
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT)
try: sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception: pass
TMP = tempfile.mkdtemp(prefix='shadow_releases_')
os.environ.update(SHADOW_UPLOADS=os.path.join(TMP, 'uploads.json'), SHADOW_SCHEDULE=os.path.join(TMP, 'schedule.json'),
                  SHADOW_LOG=os.path.join(TMP, 'shadow.log'))
import releases as rl, youtube as yt
yt.CLIENT_FILE, yt.TOKENS_FILE = os.path.join(TMP, 'client.json'), os.path.join(TMP, 'tokens.json')
yt.access_token = lambda channel_id, client=None: 'tok-' + channel_id

fails = []
def check(name, ok, info=''):
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f'  ({info})' if info and not ok else ''))
    if not ok: fails.append(name)

SYD = ZoneInfo('Australia/Sydney')
utc = lambda *a: dt.datetime(*a, tzinfo=dt.timezone.utc)
syd = lambda *a: dt.datetime(*a, tzinfo=SYD).astimezone(dt.timezone.utc)
NOW = syd(2027, 3, 29, 12, 0)   # a week before Sydney leaves summer time (4 April 2027)


def touch(path, data=b'x', mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f: f.write(data)
    if mtime: os.utime(path, (mtime, mtime))
    return path


# ---------------------------------------------------------------- C1
SAVE = os.path.join(TMP, 'out')
old = touch(os.path.join(SAVE, 'Chan', 'ep1', 'ep1.mp4'), b'12345', mtime=utc(2027, 3, 1).timestamp())
changed = touch(os.path.join(SAVE, 'Chan', 'ep1', 'ep1_shorts.mp4'), b'99', mtime=utc(2027, 3, 5).timestamp())   # rendered again later
with open(os.environ['SHADOW_LOG'], 'w', encoding='utf-8') as f:
    f.write(f'2027-03-02 10:00:00,123 INFO youtube upload {old} -> Chan https://youtu.be/AAAAAAAAAAA thumb=set publish=2027-03-05T21:00:00Z\n'
            f'2027-03-02 10:05:00,000 INFO mcp upload {changed} -> Chan https://youtu.be/BBBBBBBBBBB\n'
            f'2027-03-02 10:06:00,000 INFO youtube upload {os.path.join(tempfile.gettempdir(), "t", "x.mp4")} -> Chan https://youtu.be/CCCCCCCCCCC publish=None\n'
            '2027-03-02 10:07:00,000 WARNING youtube upload x.mp4: network\n'
            '2027-03-02 10:08:00,000 INFO mcp upload 1a2b started: x.mp4 -> Chan\n')
rows = rl.backfill_from_log(os.environ['SHADOW_LOG'], skip_dirs=[os.path.join(tempfile.gettempdir(), 't')])
check('C1 upload lines of the window and the MCP server, temp-folder files left out', [r['id'] for r in rows] == ['AAAAAAAAAAA', 'BBBBBBBBBBB'], rows)
check('C1 publish time, channel, size only for a file unchanged since', rows[0]['publish_at'] == '2027-03-05T21:00:00Z' and rows[0]['channel'] == 'Chan'
      and rows[0]['size'] == 5 and rows[1]['size'] is None and rows[1]['publish_at'] is None, rows)
rl.backfill_from_log.__defaults__ = ([os.path.join(tempfile.gettempdir(), 't')],)   # our files live in temp: skip only "t"
check('C1 no record yet -> uploads() reads the log, writes nothing', len(rl.uploads()) == 2 and not os.path.exists(os.environ['SHADOW_UPLOADS']))
new = touch(os.path.join(SAVE, 'Chan', 'ep2', 'ep2.mp4'), b'abc')
rl.record(new, 'DDDDDDDDDDD', 'UC1', 'Chan', 'Episode two', publish_at=None, privacy='private')
rl.record(new, 'DDDDDDDDDDD', 'UC1', 'Chan', 'Episode two', publish_at=None, privacy='private')
ids = [u['id'] for u in rl.uploads()]
check('C1 record() keeps the old uploads and never twice the same video', ids == ['AAAAAAAAAAA', 'BBBBBBBBBBB', 'DDDDDDDDDDD'], ids)

# ---------------------------------------------------------------- C2: a fake Data API
def video(i, title, privacy='public', published=None, publish_at=None, upload_status='processed', duration='PT3M5S', views=7):
    return dict(id=i, snippet=dict(title=title, publishedAt=published or '2027-03-01T00:00:00Z'),
                status=dict(privacyStatus=privacy, uploadStatus=upload_status, **({'publishAt': publish_at} if publish_at else {})),
                contentDetails=dict(duration=duration), statistics=dict(viewCount=str(views)))

S = dict(videos={}, pages=[[], []], asked=[])

class Fake(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        S['asked'].append((u.path, q, self.headers.get('Authorization')))
        if u.path == '/api/channels': d = {'items': [{'id': 'UC1', 'contentDetails': {'relatedPlaylists': {'uploads': 'UU1'}}}]}
        elif u.path == '/api/playlistItems':
            n = 1 if q.get('pageToken') == 'p2' else 0
            d = {'items': [{'contentDetails': {'videoId': i}} for i in S['pages'][n]], **({'nextPageToken': 'p2'} if n == 0 and S['pages'][1] else {})}
        elif u.path == '/api/videos': d = {'items': [S['videos'][i] for i in q['id'].split(',') if i in S['videos']]}
        else: d = {}
        body = json.dumps(d).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass

srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Fake); threading.Thread(target=srv.serve_forever, daemon=True).start()
yt.API = f'http://127.0.0.1:{srv.server_address[1]}/api'
S['videos'] = {v['id']: v for v in [
    video('AAAAAAAAAAA', 'Episode one', published='2027-03-05T21:00:00Z'),
    video('DDDDDDDDDDD', 'Episode two', privacy='private', publish_at='2027-03-31T21:00:00Z'),
    video('EEEEEEEEEEE', 'Studio upload #shorts', published='2027-03-27T21:00:00Z', duration='PT45S'),
    video('FFFFFFFFFFF', 'Broken', privacy='private', upload_status='rejected'),
    video('GGGGGGGGGGG', 'Leftover', privacy='private'),
]}
S['pages'] = [['DDDDDDDDDDD', 'EEEEEEEEEEE'], ['FFFFFFFFFFF', 'GGGGGGGGGGG']]
vids = rl.refresh_channel(yt, 'UC1', 'Chan', now=NOW)
asked = [q.get('id', '') for p, q, _ in S['asked'] if p == '/api/videos']
check('C2 both playlist pages and the record\'s older ids (not listed) are asked', sorted(v['id'] for v in vids) == sorted(S['videos'])
      and 'AAAAAAAAAAA' in asked[0] and 'BBBBBBBBBBB' in asked[0], asked)
check('C2 the channel\'s own token is sent', all(a == 'Bearer tok-UC1' for _, _, a in S['asked']))
v = next(v for v in vids if v['id'] == 'EEEEEEEEEEE')
check('C2 duration and views read', v['duration'] == 45 and v['views'] == 7, v)
check('C2 cached', rl.cache()['UC1']['title'] == 'Chan' and len(rl.cache()['UC1']['videos']) == 5)

# ---------------------------------------------------------------- C3
rels = rl.releases('UC1', 'Chan', rl.cache(), rl.uploads(), NOW)
by = {r['id']: r for r in rels}
check('C3 states: public / scheduled / failed / private', (by['AAAAAAAAAAA']['state'], by['DDDDDDDDDDD']['state'], by['FFFFFFFFFFF']['state'],
      by['GGGGGGGGGGG']['state']) == ('public', 'scheduled', 'failed', 'private'), {k: r['state'] for k, r in by.items()})
check('C3 a record YouTube no longer has leaves the calendar', 'BBBBBBBBBBB' not in by, list(by))
check('C3 the Short by its file name or #shorts', by['EEEEEEEEEEE']['short'] and not by['AAAAAAAAAAA']['short'])
later = rl.releases('UC1', 'Chan', rl.cache(), rl.uploads(), utc(2027, 4, 2))
check('C3 past its time and still private -> missed', {r['id']: r['state'] for r in later}['DDDDDDDDDDD'] == 'missed')
nopub = {'UC1': dict(rl.cache()['UC1'], videos=[dict(v, publish_at=None) for v in rl.cache()['UC1']['videos']])}
rec = [dict(u, publish_at='2027-03-31T21:00:00Z') if u['id'] == 'DDDDDDDDDDD' else u for u in rl.uploads()]
check('C3 YouTube gives no publishAt at all -> the record\'s', {r['id']: r['state'] for r in rl.releases('UC1', 'Chan', nopub, rec, NOW)}['DDDDDDDDDDD'] == 'scheduled')

# ---------------------------------------------------------------- C4: every 2 days at 08:00 Sydney
def rel(i, when, state='public', short=False, title=None, episode=None):
    return dict(id=i, title=title or i, state=state, when=when, short=short, episode=episode, file=None, views=None, at=when, source='youtube')

hist = [rel(f'f{d}', syd(2027, 3, d, 8, 0)) for d in (19, 21, 23, 25, 27, 29)] + [rel(f's{d}', syd(2027, 3, d, 18, 30), short=True) for d in (25, 27)]
hist.append(rel('next', syd(2027, 3, 31, 8, 0), 'scheduled'))
h = rl.rhythm(hist, SYD, NOW)
check('C4 rhythm from the full videos: 08:00, every 2 days, one a day', h == dict(times=[(8, 0)], gap=2, per_day=1), h)
free = rl.next_free(hist, SYD, NOW, count=3)
check('C4 next free: 2, 4, 6 April at 08:00 local (31 March is taken)', [f.astimezone(SYD).strftime('%m-%d %H:%M') for f in free]
      == ['04-02 08:00', '04-04 08:00', '04-06 08:00'], [f.astimezone(SYD) for f in free])
check('C4 the local time stays across the summer-time change (21:00Z before 4 April, 22:00Z after)',
      [f.hour for f in free] == [21, 22, 22], free)
check('C4 no history -> no slot', rl.next_free([], SYD, NOW) == [] and rl.rhythm([], SYD, NOW) is None)

# ---------------------------------------------------------------- C5
def kinds(rows_, **kw): return sorted(w['kind'] for w in rl.warnings(rows_, NOW, SYD, **kw))
e1, e2 = ('c', 'ep1'), ('c', 'ep2')
slot = syd(2027, 4, 2, 8, 0)
two = [rel('a', slot, 'scheduled', episode=e1, title='One'), rel('b', slot, 'scheduled', episode=e2, title='Two'),
       rel('as', slot, 'scheduled', short=True, episode=e1, title='One'), rel('bs', slot, 'scheduled', short=True, episode=e2, title='Two')]
check('C5 two episodes in one slot -> one clash (their Shorts share it by design)', kinds(two) == ['clash'], kinds(two))
early = [rel('full', syd(2027, 4, 2, 8, 0), 'scheduled', episode=e1, title='One'), rel('sh', syd(2027, 3, 28, 8, 0), 'public', short=True, episode=e1, title='One x')]
check('C5 the Short comes out before its full video', kinds(early) == ['short_first'], kinds(early))
studio = early + [rel('copy', syd(2027, 3, 28, 8, 0), 'public', title='One')]
studio[0] = dict(studio[0], state='private', when=None)   # the app's upload stayed private; Studio published a copy
check('C5 not when a copy with the same title is public; the two copies are reported', kinds(studio) == ['duplicate'], kinds(studio))
check('C5 duplicates only once YouTube was read (the record keeps deleted videos)', kinds(studio, complete=False) == [])
miss = [rel('m', syd(2027, 3, 20, 8, 0), 'missed', title='Gone'), rel('x', syd(2027, 3, 1, 8, 0), 'failed', title='Bad')]
check('C5 missed and failed', kinds(miss) == ['failed', 'missed'], kinds(miss))
quiet = [rel(f'q{d}', syd(2027, 3, d, 8, 0), title=f'Q{d}') for d in (20, 23, 26)]
w = rl.warnings(quiet, NOW, SYD)
check('C5 nothing scheduled -> says the next free slot', [x['kind'] for x in w] == ['nothing_ahead'] and rl.text(w[0]).endswith('Tue 30 Mar 08:00'),
      [rl.text(x) for x in w])
tags = [rel('t', syd(2027, 3, 28, 8, 0), title='proxmox, home server, old pc, virtual machine, home lab, shorts'),
        rel('u', syd(2027, 3, 28, 9, 0), title='Colors with the Little Sky Whale 🐋🌈 Colors Song for Kids | Red, Yellow, Blue, Green, Orange, Purple')]
check('C5 a video on the channel whose title is a list of tags is reported', [(x['kind'], x['ids']) for x in rl.warnings(tags, NOW, SYD)] == [('tag_title', ['t'])],
      rl.warnings(tags, NOW, SYD))
check('C5 every warning has a readable English text', all(rl.text(x) for x in rl.warnings(two + early + studio + miss, NOW, SYD)))

# ---------------------------------------------------------------- C6
full2 = touch(os.path.join(SAVE, 'Chan', 'ep3', 'ep3.mp4'), b'zzzz')
short3 = touch(os.path.join(SAVE, 'Chan', 'ep3', 'ep3_shorts.mp4'), b'zz')
ch = dict(id='UC1', title='Chan')
got = rl.check_upload(new, ch, 'Another title', None, now=NOW, tz=SYD)
check('C6 the same file again', [g['kind'] for g in got] == ['same_file'] and 'youtu.be/DDDDDDDDDDD' in rl.text(got[0]), got)
got = rl.check_upload(full2, ch, 'Episode Two!', None, now=NOW, tz=SYD)
check('C6 a title already on the channel', [g['kind'] for g in got] == ['same_title'], got)
got = rl.check_upload(full2, ch, 'Fresh', '2027-03-31T21:00:00Z', now=NOW, tz=SYD)
check('C6 the slot is taken by another episode', [g['kind'] for g in got] == ['slot_taken'] and 'Episode two' in rl.text(got[0]), got)
rl.record(full2, 'HHHHHHHHHHH', 'UC1', 'Chan', 'Fresh', publish_at='2027-04-02T21:00:00Z', privacy='private', at=NOW + dt.timedelta(minutes=1))
got = rl.check_upload(short3, ch, 'Fresh #shorts', '2027-04-02T21:00:00Z', now=NOW + dt.timedelta(minutes=2), tz=SYD)
check('C6 the Short takes its own full video\'s slot: no warning', got == [], got)

# ---------------------------------------------------------------- C7
import youtube
for name, meta in (('ep5', 'CHANNEL: Chan\nTITLE: Brand new\nPUBLISH: 2027-04-08 08:00 Sydney\n\n=== SHORT ===\nTITLE: Brand new short\n'),
                   ('ep6', 'CHANNEL: Chan\nTITLE: Episode two\n'), ('ep7', 'CHANNEL: Nobody\nTITLE: Unknown channel\n')):
    folder = os.path.join(SAVE, 'Chan', name); os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, 'metadata.txt'), 'w', encoding='utf-8') as f: f.write(meta)
    touch(os.path.join(folder, name + '.mp4'), mtime=NOW.timestamp() - 3600)
    touch(os.path.join(folder, name + '_shorts.mp4'), mtime=NOW.timestamp() - 3000)
touch(os.path.join(SAVE, 'Chan', 'ep5', 'ep5_2.mp4'), mtime=NOW.timestamp() - 60)   # a newer render of the full video
ready = rl.ready_to_upload(SAVE, rl.cache(), rl.uploads(), youtube.parse_metadata, now=NOW)
got = [(os.path.basename(r['mp4']), r['channel']) for r in ready]
check('C7 newest full + Short of new episodes on a read channel; uploaded files, titles on the channel and unread channels left out',
      got == [('ep5_2.mp4', 'Chan'), ('ep5_shorts.mp4', 'Chan'), ('ep6_shorts.mp4', 'Chan')], got)
check('C7 with title and publish time from metadata.txt', ready[0]['title'] == 'Brand new' and ready[0]['publish_at'] == '2027-04-07T22:00:00Z', ready[0])

# C8 a reading older than 30 days is deleted from disk (YouTube's storage rule)
old_iso = rl.iso(dt.datetime.now(rl.UTC) - dt.timedelta(days=31)); new_iso = rl.iso(dt.datetime.now(rl.UTC) - dt.timedelta(days=2))
with open(rl.cache_file(), 'w', encoding='utf-8') as f:
    json.dump(dict(version=1, channels={'UCold': dict(title='Old', fetched_at=old_iso, videos=[]), 'UCnew': dict(title='New', fetched_at=new_iso, videos=[])}), f)
kept = rl.cache()
with open(rl.cache_file(), encoding='utf-8') as f: on_disk = json.load(f)['channels']
check('C8 a reading older than 30 days is deleted, a newer one kept', set(kept) == {'UCnew'} and set(on_disk) == {'UCnew'}, (set(kept), set(on_disk)))

# C9 before an upload check the channel is read again when the last reading is old
reads, real_refresh = [], rl.refresh_channel
def put(at):
    with open(rl.cache_file(), 'w', encoding='utf-8') as f: json.dump(dict(version=1, channels={'UC1': dict(title='Chan', fetched_at=at, videos=[])}), f)
def fake_refresh(ytm, cid, title, now=None): reads.append(cid); put(rl.iso(dt.datetime.now(rl.UTC)))
rl.refresh_channel = fake_refresh
if os.path.isfile(rl.cache_file()): os.remove(rl.cache_file())
a1 = rl.ensure_fresh(yt, 'UC1', 'Chan'); a2 = rl.ensure_fresh(yt, 'UC1', 'Chan')
put(rl.iso(dt.datetime.now(rl.UTC) - dt.timedelta(minutes=11))); a3 = rl.ensure_fresh(yt, 'UC1', 'Chan')
def broken(*a, **k): raise OSError('offline')
rl.refresh_channel = broken
put(rl.iso(dt.datetime.now(rl.UTC) - dt.timedelta(minutes=11))); a4 = rl.ensure_fresh(yt, 'UC1', 'Chan')
rl.refresh_channel = real_refresh
check('C9 never read or older than 10 minutes -> read; fresh -> not; a failure says why', (reads, a1, a2, a3, a4) == (['UC1', 'UC1'], None, None, None, 'offline'),
      (reads, a1, a2, a3, a4))

srv.shutdown()
shutil.rmtree(TMP, ignore_errors=True)
print(f'\n{"ALL PASS" if not fails else f"{len(fails)} FAIL: " + ", ".join(fails)}')
sys.exit(1 if fails else 0)
