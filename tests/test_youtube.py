"""youtube.py without Google: a local fake server plays accounts.google.com + the YouTube API (token, channels, resumable
upload with one 503 in the middle). Checks metadata.txt parsing, the videos.insert body, sign-in (loopback + PKCE + state),
token refresh, a chunked upload with resume, cancel, and errors. No network, no real account, temp files only.
Usage: python tests/test_youtube.py     exit 0 = all PASS"""
import base64, hashlib, http.server, json, os, sys, tempfile, threading, urllib.parse, urllib.request
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT)
try: sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception: pass
import youtube as yt

fails = []
def check(name, ok, info=''):
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f'  ({info})' if info and not ok else ''))
    if not ok: fails.append(name)

META = """=== FULL VIDEO (dont-stop-the-car.mp4) ===

TITLE: Don't Stop the Car – Synthwave Road Trip Song (Night Drive)

DESCRIPTION:
Windows down, the night is ours.

0:00 Intro
0:16 Verse 1

TAGS: don't stop the car, synthwave, road trip song
AUDIENCE: Made for Kids = NO
AI: yes (Suno vocals)
PUBLISH: 5:00 AM Sydney time


=== SHORT (dont-stop-the-car_shorts.mp4) ===

TITLE: Don't Stop the Car 🚗 #shorts
DESCRIPTION:
The chorus.
TAGS: synthwave, shorts
AUDIENCE: Made for Kids = YES
"""

# ---------------------------------------------------------------- metadata
m = yt.parse_metadata(META)
check('metadata: two sections', set(m) == {'full', 'short'}, list(m))
check('metadata: title, multi-line description with chapters, tags', m['full']['title'].startswith("Don't Stop the Car –")
      and m['full']['description'] == 'Windows down, the night is ours.\n\n0:00 Intro\n0:16 Verse 1'
      and m['full']['tags'] == ["don't stop the car", 'synthwave', 'road trip song'], m['full'])
check('metadata: Made for Kids NO / YES', m['full']['kids'] is False and m['short']['kids'] is True, (m['full']['kids'], m['short']['kids']))
check('metadata: no sections -> full', list(yt.parse_metadata('TITLE: A\nTAGS: x')) == ['full'])
check('metadata: AI: yes / missing / no', m['full']['ai'] is True and m['short']['ai'] is None
      and yt.parse_metadata('AI: No')['full']['ai'] is False and yt.parse_metadata('AI: maybe')['full']['ai'] is None)
check('metadata: PUBLISH without a date -> no schedule (text kept)', m['full']['publish_at'] is None and m['full']['publish'] == '5:00 AM Sydney time')

# ---------------------------------------------------------------- PUBLISH -> publishAt (UTC)
P = yt.parse_publish
check('publish: "Thu 19 Nov 2026, 5:00 AM Sydney time" -> 18:00Z the day before (AEDT +11)',
      P('Thu 19 Nov 2026, 5:00 AM Sydney time (proposed; change if that slot is taken)') == '2026-11-18T18:00:00Z')
check('publish: Sydney in winter is +10', P('2026-07-01 05:00 Sydney') == '2026-06-30T19:00:00Z')
check('publish: ISO with offset / Z / UTC word / Baghdad / pm', P('2026-06-25T05:00:00+10:00') == '2026-06-24T19:00:00Z'
      and P('2026-11-19 05:00Z') == '2026-11-19T05:00:00Z' and P('Nov 19 2026 17:30 UTC') == '2026-11-19T17:30:00Z'
      and P('19 Nov 2026, 12:00 PM Baghdad') == '2026-11-19T09:00:00Z' and P('Saturday 5 December 2026 9 pm Sydney') == '2026-12-05T10:00:00Z')
check('publish: no date, no time, nonsense -> None', P('5:00 AM Sydney time') is None and P('19 Nov 2026') is None and P('') is None
      and P('31 Feb 2026 5:00') is None)
import datetime as _dt
check('publish: Sydney fallback rule without tz data (first Sunday Oct..Apr = +11)', yt._sydney_offset(_dt.datetime(2026, 11, 19, 5)) == 11
      and yt._sydney_offset(_dt.datetime(2026, 7, 1)) == 10 and yt._sydney_offset(_dt.datetime(2026, 4, 5, 2)) == 11
      and yt._sydney_offset(_dt.datetime(2026, 4, 5, 4)) == 10 and yt._sydney_offset(_dt.datetime(2026, 10, 4, 3)) == 11)
two = yt.parse_metadata('=== FULL ===\nTITLE: a\nPUBLISH: 2030-01-02 05:00 UTC\n=== SHORT ===\nTITLE: b\nPUBLISH: same time as the full video\n')
check('publish: a Short that says "same" takes the full video time', two['short']['publish_at'] == two['full']['publish_at'] == '2030-01-02T05:00:00Z')

tmp = tempfile.mkdtemp(prefix='shadow_yt_'); yt.HOME = tmp
yt.CLIENT_FILE = os.path.join(tmp, 'client.json'); yt.TOKENS_FILE = os.path.join(tmp, 'tokens.json')
os.environ.update(SHADOW_UPLOADS=os.path.join(tmp, 'uploads.json'), SHADOW_SCHEDULE=os.path.join(tmp, 'schedule.json'))   # 3.59: never the owner's record
import releases; releases.log_file = lambda: os.path.join(tmp, 'old.log')
song = os.path.join(tmp, 'song'); os.makedirs(song)
open(os.path.join(song, 'metadata.txt'), 'w', encoding='utf-8').write(META)
out = os.path.join(tmp, 'Music', 'x'); os.makedirs(out)
full_mp4 = os.path.join(out, 'x.mp4'); short_mp4 = os.path.join(out, 'x_shorts.mp4')
data = os.urandom(2_500_000); open(full_mp4, 'wb').write(data); open(short_mp4, 'wb').write(b'1234')
fm, p = yt.metadata_for(full_mp4, [song]); sm, _ = yt.metadata_for(short_mp4, [song])
check('metadata_for: found in the scene folder, full for x.mp4, short for x_shorts.mp4', p and fm['title'].startswith("Don't") and sm['title'].endswith('#shorts'))
check('metadata_for: nothing -> None', yt.metadata_for(full_mp4)[0] is None)
check('thumbnail: none next to the video -> None', yt.find_thumbnail(full_mp4) is None)
thumb1 = os.path.join(out, 'x_thumb.jpg'); open(thumb1, 'wb').write(b'\xff\xd8\xffold')
thumb2 = os.path.join(out, 'x_thumb_2.jpg'); open(thumb2, 'wb').write(b'\xff\xd8\xffnew'); os.utime(thumb1, (1, 1))
open(os.path.join(out, 'x_shorts_thumb.jpg'), 'wb').write(b'\xff\xd8\xffs')
cover = os.path.join(song, 'cover.png'); open(cover, 'wb').write(b'\x89PNG\r\n\x1a\n')
check('thumbnail: newest <video>_thumb*.jpg next to the mp4; a Short gets none by itself',
      yt.find_thumbnail(full_mp4) == thumb2 and yt.find_thumbnail(short_mp4) is None, (yt.find_thumbnail(full_mp4), yt.find_thumbnail(short_mp4)))
check('thumbnail: THUMBNAIL: in metadata.txt (relative to it) wins, also for a Short; missing file -> None',
      yt.find_thumbnail(short_mp4, {'thumbnail': 'cover.png'}, os.path.join(song, 'metadata.txt')) == cover
      and yt.find_thumbnail(full_mp4, {'thumbnail': 'gone.jpg'}, os.path.join(song, 'metadata.txt')) is None)

# 3.55: THUMBNAIL: from metadata.txt only inside the media folders and only a real image
meta_txt = os.path.join(song, 'metadata.txt'); secret = os.path.join(tmp, 'secret.jpg'); open(secret, 'wb').write(b'\xff\xd8\xffsecret')
text_png = os.path.join(song, 'keys.png'); open(text_png, 'wb').write(b'password=123')
for bad, why in ((secret, 'outside'), (os.path.join('..', 'secret.jpg'), 'outside'), (r'\\evil.invalid\s\x.jpg', 'outside'), ('keys.png', 'not a JPG or PNG')):
    got = yt.metadata_thumbnail(full_mp4, {'thumbnail': bad}, meta_txt)
    check(f'thumbnail (3.55) refused: {bad} ({why})', got[0] is None and why in got[1] and yt.find_thumbnail(full_mp4, {'thumbnail': bad}, meta_txt) is None, got)
looked = []; real_isfile = os.path.isfile; os.path.isfile = lambda p: (looked.append(p), real_isfile(p))[1]
try: yt.metadata_thumbnail(full_mp4, {'thumbnail': r'\\evil.invalid\s\x.jpg'}, meta_txt)
finally: os.path.isfile = real_isfile
check('thumbnail (3.55): a network path outside the folders is never looked at', looked == [], looked)
check('thumbnail (3.55): next to the video works too (absolute path)', yt.metadata_thumbnail(full_mp4, {'thumbnail': thumb2}, meta_txt) == (thumb2, None))
fake_dir = os.path.join(tmp, 'fake_newest'); os.makedirs(fake_dir); v = os.path.join(fake_dir, 'v.mp4'); open(v, 'wb').write(b'x')
old_ok = os.path.join(fake_dir, 'v_thumb.jpg'); open(old_ok, 'wb').write(b'\xff\xd8\xffold'); os.utime(old_ok, (1, 1))
newest = os.path.join(fake_dir, 'v_thumb_2.jpg'); open(newest, 'wb').write(b'RIFFxxxxWEBP')
check('thumbnail (3.55): a newest *_thumb.jpg that is not JPG/PNG is not silently swapped for an older one', yt.find_thumbnail(v) == newest)
try: yt.set_thumbnail('VID', 'UC_moon', text_png); check('set_thumbnail (3.55) refuses a non-image before sending', False)
except yt.YouTubeError as e: check('set_thumbnail (3.55) refuses a non-image before sending', 'not a JPG or PNG' in str(e), e)

# ---------------------------------------------------------------- body
b = yt.video_body('A <b>' + 'x' * 200, 'd>', ['t1', 'two words', 'z' * 600], 'private', False, '10')
check('body: title cleaned + cut to 100, < > removed, tag limit 500', len(b['snippet']['title']) == 100 and '<' not in b['snippet']['title']
      and b['snippet']['description'] == 'd' and b['snippet']['tags'] == ['t1', 'two words'], b['snippet'])
check('body: private + made for kids flag', b['status'] == {'privacyStatus': 'private', 'selfDeclaredMadeForKids': False})
b2 = yt.video_body('a', privacy='public', ai=True, publish_at='2030-01-02T05:00:00Z')
check('body: ai -> containsSyntheticMedia, publish_at -> publishAt and forced Private', b2['status'] == {'privacyStatus': 'private',
      'selfDeclaredMadeForKids': False, 'containsSyntheticMedia': True, 'publishAt': '2030-01-02T05:00:00Z'}, b2['status'])
check('body: ai False is sent, ai None is left out', yt.video_body('a', ai=False)['status'].get('containsSyntheticMedia') is False
      and 'containsSyntheticMedia' not in yt.video_body('a')['status'])
for bad in (dict(title=''), dict(title='a', privacy='secret')):
    try: yt.video_body(**bad); check(f'body rejects {bad}', False)
    except yt.YouTubeError: check(f'body rejects {bad}', True)

# ---------------------------------------------------------------- fake Google
S = dict(received=bytearray(), fail_once=True, puts=0, meta=None, refreshes=0, token_posts=[], thumbs=[], captions=[], pl_items=[])
class Fake(http.server.BaseHTTPRequestHandler):
    def _send(self, code, body=b'', headers=()):
        self.send_response(code)
        for k, v in headers: self.send_header(k, v)
        self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0); body = self.rfile.read(n)
        if self.path.startswith('/token'):
            f = dict(urllib.parse.parse_qsl(body.decode())); S['token_posts'].append(f)
            if f.get('grant_type') == 'authorization_code':
                ok = f.get('code') == 'CODE1' and base64.urlsafe_b64encode(hashlib.sha256(f['code_verifier'].encode()).digest()).rstrip(b'=').decode() == S['challenge']
                return self._send(200 if ok else 400, json.dumps(dict(access_token='AT1', refresh_token='RT1', expires_in=3600) if ok else dict(error='invalid_grant')).encode())
            if f.get('refresh_token') == 'RT1': S['refreshes'] += 1; return self._send(200, json.dumps(dict(access_token='AT2', expires_in=3600)).encode())
            return self._send(400, b'{"error":"invalid_grant"}')
        if self.path.startswith('/thumb'):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            S['thumbs'].append(dict(video=q.get('videoId'), body=body, ctype=self.headers.get('Content-Type'), auth=self.headers.get('Authorization')))
            if S.get('thumb_403'): return self._send(403, b'{"error":{"message":"The authenticated user doesnt have permissions to upload and set custom video thumbnails.","errors":[{"reason":"forbidden"}]}}')
            return self._send(200, b'{"items":[{"default":{"url":"x"}}]}')
        if self.path.startswith('/captions'):   # 3.38 captions.insert (multipart/related)
            S['captions'].append(dict(path=self.path, ctype=self.headers.get('Content-Type'), body=body, auth=self.headers.get('Authorization')))
            return self._send(200, b'{"id":"CAP1"}')
        if self.path.startswith('/api/playlistItems'):
            S['pl_items'].append(json.loads(body)['snippet']); return self._send(200, b'{"id":"PLI1"}')
        if self.path.startswith('/upload'):
            S['meta'] = json.loads(body); S['upload_auth'] = self.headers.get('Authorization')
            return self._send(200, b'', [('Location', f'http://127.0.0.1:{PORT}/session1')])
        self._send(404)
    def do_GET(self):
        if self.path.startswith('/api/playlists'):   # two pages: the wanted one is on the second
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            if q.get('pageToken') == 'P2': return self._send(200, json.dumps(dict(items=[dict(id='PL2', snippet=dict(title='Moon Songs'))])).encode())
            return self._send(200, json.dumps(dict(items=[dict(id='PL1', snippet=dict(title='Other'))], nextPageToken='P2')).encode())
        if self.path.startswith('/api/channels'):
            ok = self.headers.get('Authorization') in ('Bearer AT1', 'Bearer AT2')
            if 'contentDetails' in self.path:   # 3.59: the release calendar asks for the uploads playlist
                S['channel_reads'] = S.get('channel_reads', 0) + 1
                return self._send(200 if ok else 401, json.dumps(dict(items=[dict(contentDetails=dict(relatedPlaylists=dict(uploads='UU_moon')))])).encode())
            return self._send(200 if ok else 401, json.dumps(dict(items=[dict(id='UC_moon', snippet=dict(title='Moon Shift'))])).encode())
        if self.path.startswith('/api/playlistItems'):
            return self._send(200, b'{"items":[]}')
        if self.path.startswith('/api/videos'):   # every asked id is still there (private, not scheduled)
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            return self._send(200, json.dumps(dict(items=[dict(id=i, snippet=dict(title='Older ' + i), status=dict(privacyStatus='private', uploadStatus='processed'),
                                                              contentDetails=dict(duration='PT4M')) for i in q.get('id', '').split(',') if i])).encode())
        self._send(404)
    def do_PUT(self):
        n = int(self.headers.get('Content-Length') or 0); body = self.rfile.read(n); S['puts'] += 1
        rng = self.headers.get('Content-Range', '')
        if rng.startswith('bytes */'):
            return self._send(308, b'', [('Range', f"bytes=0-{len(S['received']) - 1}")] if S['received'] else [])
        if S['fail_once'] and len(S['received']) >= 1_000_000:
            S['fail_once'] = False; return self._send(503, b'{"error":{"message":"busy"}}')
        start = int(rng.split(' ')[1].split('-')[0]); total = int(rng.split('/')[1])
        if start != len(S['received']): return self._send(400, b'{"error":{"message":"bad offset"}}')
        S['received'] += body
        if len(S['received']) == total:
            return self._send(200, json.dumps(dict(id='VID123', status=dict(privacyStatus='private'))).encode())
        return self._send(308, b'', [('Range', f"bytes=0-{len(S['received']) - 1}")])
    def log_message(self, *a): pass

srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Fake); PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f'http://127.0.0.1:{PORT}'
yt.TOKEN_URL = base + '/token'; yt.API = base + '/api'; yt.UPLOAD_URL = base + '/upload'; yt.AUTH_URL = base + '/auth'
yt.THUMB_URL = base + '/thumb'; yt.CAPTION_URL = base + '/captions'

try:
    yt.load_client(); check('no client file -> clear error', False)
except yt.YouTubeError as e: check('no client file -> clear error', 'OAuth client' in str(e), e)
json.dump({'installed': {'client_id': 'CID', 'client_secret': 'SEC'}}, open(yt.CLIENT_FILE, 'w'))
check('client file read (installed JSON from Google Cloud)', yt.load_client() == {'client_id': 'CID', 'client_secret': 'SEC'})

def fake_browser(url):
    """What Google does: the user signs in, Google redirects to the loopback address with ?code&state."""
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
    S['challenge'] = q['code_challenge']; S['auth_q'] = q
    def go(): urllib.request.urlopen(q['redirect_uri'] + '/?' + urllib.parse.urlencode(dict(code='CODE1', state=q['state'])), timeout=5).read()
    threading.Thread(target=go, daemon=True).start()
    return True
ch = yt.sign_in(open_browser=fake_browser, timeout=20)
q = S['auth_q']
check('sign-in URL: loopback 127.0.0.1, PKCE S256, offline, upload + readonly + force-ssl (3.38) scopes', q['redirect_uri'].startswith('http://127.0.0.1:')
      and q['code_challenge_method'] == 'S256' and q['access_type'] == 'offline' and 'youtube.upload' in q['scope'] and 'youtube.readonly' in q['scope']
      and 'youtube.force-ssl' in q['scope'], q)
check('sign-in (3.38): the granted scopes are stored, so captions/playlists are allowed', yt.has_force_ssl('UC_moon'), yt.load_tokens()['UC_moon'].get('scopes'))
check('sign-in: channel found and refresh token stored (no password anywhere)', ch == {'id': 'UC_moon', 'title': 'Moon Shift'}
      and yt.load_tokens()['UC_moon']['refresh_token'] == 'RT1' and 'password' not in open(yt.TOKENS_FILE).read().lower())
check('channels() / find_channel by name, any case', yt.channels() == [ch] and yt.find_channel('moon shift')['id'] == 'UC_moon')

def bad_browser(url):
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
    threading.Thread(target=lambda: urllib.request.urlopen(q['redirect_uri'] + '/?code=X&state=WRONG', timeout=5).read(), daemon=True).start()
try: yt.sign_in(open_browser=bad_browser, timeout=10); check('sign-in with a wrong state is refused', False)
except yt.YouTubeError as e: check('sign-in with a wrong state is refused', 'state' in str(e), e)

t = yt.load_tokens(); t['UC_moon']['expires'] = 0; yt.save_tokens(t)
check('expired access token -> refreshed with the refresh token', yt.access_token('UC_moon') == 'AT2' and S['refreshes'] == 1)

prog = []; yt.CHUNK = 512 * 1024   # 5 chunks, the 503 hits the third
r = yt.upload_video(full_mp4, 'Moon Shift', candidates=[song], progress=lambda d, tot: prog.append(d))
check('upload: whole file arrived byte for byte (chunks + one 503 resumed)', bytes(S['received']) == data and not S['fail_once'], len(S['received']))
rec = releases.uploads()
check('upload (3.59): written to the upload record (id, channel, title, file, size)', len(rec) == 1 and rec[0]['id'] == 'VID123'
      and rec[0]['channel'] == 'Moon Shift' and rec[0]['file'] == full_mp4 and rec[0]['size'] == len(data) and rec[0]['title'] == r['title'], rec)
check('upload: metadata from metadata.txt, private, not for kids, AI label, no schedule, music category', S['meta']['snippet']['title'].startswith("Don't Stop the Car –")
      and S['meta']['status'] == {'privacyStatus': 'private', 'selfDeclaredMadeForKids': False, 'containsSyntheticMedia': True}
      and S['meta']['snippet']['categoryId'] == '10', S['meta'])
check('upload: result has the video id + Studio link', r['id'] == 'VID123' and r['studio'].endswith('/VID123/edit') and r['privacy'] == 'private', r)
check('upload: progress reached 100%', prog and prog[-1] == len(data))
check('upload: thumbnail set on that video (newest _thumb, jpeg, signed in)', r['thumb'] == 'set' and len(S['thumbs']) == 1
      and S['thumbs'][0]['video'] == 'VID123' and S['thumbs'][0]['body'] == b'\xff\xd8\xffnew' and S['thumbs'][0]['ctype'] == 'image/jpeg'
      and S['thumbs'][0]['auth'] == 'Bearer AT2', (r.get('thumb'), S['thumbs']))

def again(**kw):
    S['received'] = bytearray(); S['thumbs'] = []
    return yt.upload_video(full_mp4, 'Moon Shift', candidates=[song], **kw)
r = again(overrides=dict(publish_at='2030-01-02T05:00:00Z', ai=False), thumbnail=False)
check('upload: scheduled (publishAt, Private), AI override False, thumbnail off -> no thumbnails call',
      S['meta']['status'].get('publishAt') == '2030-01-02T05:00:00Z' and S['meta']['status']['containsSyntheticMedia'] is False
      and r['publish_at'] == '2030-01-02T05:00:00Z' and not S['thumbs'] and r['thumb'] is None, (S['meta']['status'], r))
r = again(overrides=dict(publish_at='2001-01-01T00:00:00Z'), thumbnail=cover)
check('upload: a time already past is not sent; an explicit PNG thumbnail', 'publishAt' not in S['meta']['status'] and r['publish_at'] is None
      and S['thumbs'] and S['thumbs'][0]['ctype'] == 'image/png', (S['meta']['status'], S['thumbs']))
r = again(overrides=dict(publish_at='2030-01-02T05:00:00Z'), schedule=False)
check('upload: schedule=False ignores publish_at', 'publishAt' not in S['meta']['status'])
S['thumb_403'] = True; r = again()
check('upload: thumbnail refused (unverified channel) -> video still uploaded, thumb says why', r['id'] == 'VID123'
      and r['thumb'].startswith('error') and 'verif' in r['thumb'], r.get('thumb'))
S['thumb_403'] = False
big = os.path.join(out, 'big.jpg'); open(big, 'wb').write(b'\xff\xd8\xff' + b'\0' * yt.THUMB_MAX)
try: yt.set_thumbnail('VID123', 'UC_moon', big); check('thumbnail over 2 MB refused before sending', False)
except yt.YouTubeError as e: check('thumbnail over 2 MB refused before sending', '2 MB' in str(e), e)

ev = threading.Event(); ev.set(); S['received'] = bytearray()
try: yt.upload(full_mp4, 'UC_moon', b, cancel=ev); check('cancel stops the upload', False)
except yt.YouTubeError as e: check('cancel stops the upload', 'cancel' in str(e), e)

t = yt.load_tokens(); t['UC_moon'].update(expires=0, refresh_token='GONE'); yt.save_tokens(t)
try: yt.access_token('UC_moon'); check('revoked/expired permission -> "sign in again"', False)
except yt.YouTubeError as e: check('revoked/expired permission -> "sign in again"', 'sign in again' in str(e), e)
try: yt.find_channel('Waddle Club'); check('unknown channel -> error naming the signed-in ones', False)
except yt.YouTubeError as e: check('unknown channel -> error naming the signed-in ones', 'Moon Shift' in str(e), e)

# ---------------------------------------------------------------- 3.38 captions, language, playlist
t = yt.load_tokens(); t['UC_moon'].update(refresh_token='RT1', expires=0); yt.save_tokens(t)
p3 = yt.parse_metadata('TITLE: a\nLANGUAGE: ar\nPLAYLIST: Moon Songs\n')['full']
check('metadata (3.38): LANGUAGE: and PLAYLIST: read; missing -> None / empty', p3['language'] == 'ar' and p3['playlist'] == 'Moon Songs'
      and yt.parse_metadata('TITLE: a')['full']['language'] is None and yt.parse_metadata('TITLE: a')['full']['playlist'] == '', p3)
check('body (3.38): no LANGUAGE: -> defaultLanguage + defaultAudioLanguage en', yt.prepare(full_mp4, 'Moon Shift', {'title': 'a'})[1]['snippet']
      .get('defaultLanguage') == 'en' and yt.prepare(full_mp4, 'Moon Shift', {'title': 'a'})[1]['snippet'].get('defaultAudioLanguage') == 'en')
srt = os.path.splitext(full_mp4)[0] + '.srt'
open(srt, 'w', encoding='utf-8').write('1\n00:00:00,000 --> 00:00:01,500\nHello there\n')
check('find_captions: <video>.srt next to the mp4; the Short has none', yt.find_captions(full_mp4) == srt and yt.find_captions(short_mp4) is None)
ar_srt = os.path.splitext(full_mp4)[0] + '.ar.srt'; ar_short = os.path.splitext(short_mp4)[0] + '.ar.srt'
open(ar_srt, 'w', encoding='utf-8').write('1\n00:00:00,000 --> 00:00:01,500\nمرحبا\n')
open(ar_short, 'w', encoding='utf-8').write('1\n00:00:00,000 --> 00:00:01,000\nقصير\n')
check('find_captions_ar (3.40): <video>.ar.srt and <video>_shorts.ar.srt; English stays <video>.srt', yt.find_captions_ar(full_mp4) == ar_srt
      and yt.find_captions_ar(short_mp4) == ar_short and yt.find_captions(full_mp4) == srt)
meta3 = dict(fm); meta3.update(language='ar', playlist='moon songs')
S['captions'] = []; S['pl_items'] = []
r = again(meta=meta3, thumbnail=False)
check('upload (3.38): LANGUAGE: ar -> defaultLanguage + defaultAudioLanguage ar', S['meta']['snippet'].get('defaultLanguage') == 'ar'
      and S['meta']['snippet'].get('defaultAudioLanguage') == 'ar' and r['language'] == 'ar', S['meta']['snippet'])
cap = S['captions'][0] if S['captions'] else {}
check('upload (3.38): <video>.srt sent as English captions (captions.insert multipart: snippet + file, signed in)', r['captions'] == 'set'
      and len(S['captions']) == 2 and 'uploadType=multipart' in cap['path'] and cap['ctype'].startswith('multipart/related; boundary=')
      and b'"videoId": "VID123"' in cap['body'] and b'"language": "en"' in cap['body'] and b'Hello there' in cap['body']
      and cap['auth'] == 'Bearer AT2', (r.get('captions'), cap.get('path')))
cap_ar = S['captions'][1] if len(S['captions']) > 1 else {}
check('upload (3.40): <video>.ar.srt sent as a second track, language ar, after the English one', r['captions_ar'] == 'set'
      and len(S['captions']) == 2 and b'"language": "ar"' in cap_ar['body'] and 'مرحبا'.encode() in cap_ar['body']
      and b'"videoId": "VID123"' in cap_ar['body'], (r.get('captions_ar'), len(S['captions'])))
check('upload (3.38): added to the playlist found by title (any case, second page)', r['playlist'] == 'moon songs'
      and S['pl_items'] == [{'playlistId': 'PL2', 'resourceId': {'kind': 'youtube#video', 'videoId': 'VID123'}}], (r.get('playlist'), S['pl_items']))
S['captions'] = []; S['pl_items'] = []
r = again(meta=dict(meta3, playlist='No Such List'), thumbnail=False, captions=False, captions_ar=False)
check('upload (3.38): an unknown playlist never fails the upload, says why; captions=False sends none', r['id'] == 'VID123'
      and r['playlist'].startswith('error') and 'No Such List' in r['playlist'] and not S['pl_items'] and not S['captions'] and r['captions'] is None, r)
os.rename(srt, srt + '.off'); S['captions'] = []
r = again(meta=dict(meta3, playlist=''), thumbnail=False)
check('upload (3.40): only the Arabic file there -> only the Arabic track; no English one', r['captions'] is None and r['captions_ar'] == 'set'
      and len(S['captions']) == 1 and b'"language": "ar"' in S['captions'][0]['body'], (r.get('captions'), r.get('captions_ar')))
os.rename(srt + '.off', srt); os.remove(ar_srt); S['captions'] = []
r = again(meta=dict(meta3, playlist=''), thumbnail=False)
check('upload (3.40): no .ar.srt -> skipped, English only', r['captions'] == 'set' and r['captions_ar'] is None and len(S['captions']) == 1)
open(ar_srt, 'w', encoding='utf-8').write('1\n00:00:00,000 --> 00:00:01,500\nمرحبا\n')
t = yt.load_tokens(); t['UC_moon'].pop('scopes', None); yt.save_tokens(t)   # a sign-in from before 3.38
notes = yt.prepare(full_mp4, 'Moon Shift', meta3)[3]
check('old sign-in: the preview notes say to sign in again for captions/playlists', yt.SIGN_IN_AGAIN in notes, notes)
S['captions'] = []; S['pl_items'] = []
r = again(meta=meta3, thumbnail=False)
check('old sign-in: the video still uploads; captions / playlist say "sign in again", nothing sent for them', r['id'] == 'VID123'
      and bytes(S['received']) == data and r['captions'] == yt.SIGN_IN_AGAIN and r['playlist'] == yt.SIGN_IN_AGAIN and r['captions_ar'] == yt.SIGN_IN_AGAIN
      and not S['captions'] and not S['pl_items'] and 'sign in again' in yt.SIGN_IN_AGAIN, r)
t = yt.load_tokens(); t['UC_moon']['scopes'] = list(yt.SCOPES); yt.save_tokens(t)
os.remove(srt); os.remove(ar_srt)

# ---------------------------------------------------------------- MCP: shadow_upload_preview / shadow_upload (tools/mcp_server.py)
t = yt.load_tokens(); t['UC_moon'].update(refresh_token='RT1', expires=0); yt.save_tokens(t)
sys.path.insert(0, os.path.join(ROOT, 'tools')); import time as _time
import mcp_server as ms
check('mcp: same youtube module as the test (fake Google applies)', ms.yt is yt)
os.environ['SHADOW_MCP_DIR'] = tmp   # 3.53: approval secret and used list in the temp folder, never the real profile
S['received'] = bytearray(); S['thumbs'] = []; S['meta'] = None
pv = ms.upload_settings(full_mp4, scene=os.path.join(song, 'x.html'))['view']
check('mcp preview (3.59): the channel was read from YouTube before the notes, without trouble', S.get('channel_reads') == 1
      and not any('could not be read' in n for n in pv['notes']), (S.get('channel_reads'), pv['notes']))
check('mcp preview: metadata.txt next to the scene, title, AI label, thumbnail, private, nothing sent',
      pv['title'] == fm['title'] and pv['ai_label'] is True and pv['thumbnail'] == thumb2 and pv['privacy'] == 'private'
      and pv['channel'] == 'Moon Shift' and pv['metadata'].endswith('metadata.txt') and S['meta'] is None and not S['received'], pv)
check('mcp preview: notes say PUBLISH has no date', any('no date' in n for n in pv['notes']), pv['notes'])
check('mcp preview (3.38): language en, no captions file, no playlist, allowed', pv['language'] == 'en' and pv['captions'] is None
      and pv['playlist'] is None and pv['captions_playlists_allowed'] is True, pv)
pv2 = ms.upload_settings(short_mp4, scene=os.path.join(song, 'x.html'), ai='no', thumbnail='none', publish='2030-01-02 05:00 UTC')['view']
check('mcp preview: Short section, ai=no, thumbnail=none, publish text -> UTC + Private', pv2['title'] == sm['title'] and pv2['ai_label'] is False
      and pv2['thumbnail'] is None and pv2['publish_at_utc'] == '2030-01-02T05:00:00Z' and pv2['privacy'] == 'private', pv2)
check('mcp preview (3.40): the Short shows its own Arabic captions file, the full video none', pv2['captions_ar'] == ar_short and pv['captions_ar'] is None, (pv.get('captions_ar'), pv2.get('captions_ar')))
for bad, why in ((dict(video=os.path.join(out, 'x.mov')), '.mp4'), (dict(video=full_mp4, publish='tomorrow'), 'no date'),
                 (dict(video=full_mp4, ai='maybe'), "'auto'"), (dict(video=full_mp4, channel='Waddle Club'), 'not signed in'),
                 (dict(video=os.path.join(out, 'gone.mp4')), 'not found'), (dict(video=full_mp4, meta=os.path.join(tmp, 'none.txt')), 'not found')):
    try: ms.upload_settings(**bad); check(f'mcp preview refuses {why}', False)
    except (ValueError, yt.YouTubeError) as e: check(f'mcp preview refuses {why}', why in str(e), e)
s_ = ms.upload_settings(full_mp4, scene=os.path.join(song, 'x.html'), publish='2030-01-02 05:00 UTC')
u = ms.Upload(s_['view'], s_['args']); ms.UPLOADS[u.id] = u; ms.UPLOAD_ORDER.append(u.id); u.thread.join(60)
snap = ms.get_upload().snapshot()
check('mcp upload: done, the whole file, the previewed body (title, AI, publishAt), thumbnail set, links',
      snap['state'] == 'done' and snap['percent'] == 100 and bytes(S['received']) == data and S['meta']['snippet']['title'] == fm['title']
      and S['meta']['status'].get('containsSyntheticMedia') is True and S['meta']['status'].get('publishAt') == '2030-01-02T05:00:00Z'
      and snap['thumbnail'] == 'set' and snap['studio'].endswith('/VID123/edit') and snap['scheduled_utc'] == '2030-01-02T05:00:00Z', snap)
S['received'] = bytearray(); u2 = ms.Upload(s_['view'], s_['args']); u2.cancel.set(); u2.thread.join(30)
check('mcp upload cancel -> state cancelled, error says cancelled', u2.snapshot()['state'] == 'cancelled' and 'cancel' in u2.snapshot()['error'], u2.snapshot())
# 3.53: shadow_upload only with the approval of a preview of exactly the same upload, through the real tools
import asyncio as _aio
server = ms.build_server()
def tool(name, **a):
    res = _aio.run(server.call_tool(name, a))
    content = getattr(res, 'content', None) or (res[0] if isinstance(res, tuple) else res)
    return json.loads(content[0].text)
def started(r):
    if r.get('upload_id'): ms.UPLOADS[r['upload_id']].thread.join(60)
    return r
same = dict(video=full_mp4, scene=os.path.join(song, 'x.html'), publish='2030-01-02 05:00 UTC')
S['received'] = bytearray(); S['meta'] = None
ok_ = tool('shadow_upload_preview', **same)['approval']
for label, r, why in (('no approval', started(tool('shadow_upload', **same)), 'no approval'),
                      ('a made-up approval', started(tool('shadow_upload', **same, approval='9999999999.abc')), 'different upload'),
                      ('changed privacy', started(tool('shadow_upload', **same, approval=ok_, privacy='public')), 'different upload'),
                      ('an expired approval', started(tool('shadow_upload', **same, approval=ms.make_approval(ms.upload_settings(**same), now=_time.time() - 3600))), 'expired')):
    check(f'mcp upload (3.53) refused: {label}', not r.get('started') and why in r.get('error', ''), r)
check('mcp upload (3.53): the refused calls sent nothing', S['meta'] is None and not S['received'])
r = started(tool('shadow_upload', **same, approval=ok_))
check('mcp upload (3.53): the previewed upload with its approval starts and finishes', r.get('started') is True
      and ms.UPLOADS[r['upload_id']].state == 'done' and bytes(S['received']) == data, r)
r = started(tool('shadow_upload', **same, approval=ok_))
check('mcp upload (3.53): the same approval does not work twice', not r.get('started') and 'already used' in r.get('error', ''), r)
ok2 = tool('shadow_upload_preview', **same)['approval']; os.utime(full_mp4, (_time.time(), _time.time() + 5))
r = started(tool('shadow_upload', **same, approval=ok2))
check('mcp upload (3.53): the video file changed after the preview -> refused', not r.get('started') and 'different upload' in r.get('error', ''), r)
del os.environ['SHADOW_MCP_DIR']
cal = tool('shadow_schedule', out_dir=out)
moon = next((c for c in cal['channels'] if c['channel'] == 'Moon Shift'), None)
check('mcp shadow_schedule (3.59): the channel with the uploads of this run, read-only, no network', moon is not None
      and any(v['id'] == 'VID123' for v in moon['videos'] + moon['private_not_scheduled']) and 'errors' not in cal, cal)
import assistant
check('assistant: shadow_schedule pre-approved', 'mcp__shadow__shadow_schedule' in assistant.SAFE_TOOLS)
pv3 = ms.upload_settings(full_mp4, scene=os.path.join(song, 'x.html'))['view']
check('mcp preview (3.59): the notes say the file was already uploaded', any(n.startswith('This file was already uploaded') for n in pv3['notes']), pv3['notes'])
import assistant as A
check('assistant: preview/progress/cancel/channels pre-approved, shadow_upload only by "Allow once"',
      {'mcp__shadow__shadow_upload_preview', 'mcp__shadow__shadow_youtube', 'mcp__shadow__shadow_upload_progress'} <= set(A.SAFE_TOOLS)
      and 'mcp__shadow__shadow_upload' not in A.SAFE_TOOLS and 'mcp__shadow__shadow_upload' in A.ASK_TOOLS)

srv.shutdown()

# ---------------------------------------------------------------- the YouTube... dialog (upload faked)
try:
    os.environ['SHADOW_LANG'] = 'en'   # 3.20: the tests read the English texts
    import app
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import no_dialogs; no_dialogs.block(app)   # never a real window on the screen
    real_log = app.LOG; stat = lambda p: (os.path.getsize(p), os.path.getmtime(p)) if os.path.isfile(p) else None; real_before = stat(real_log)
    app.LOG = os.path.join(tmp, 'shadow.log'); app.LOG_DIR = os.path.join(tmp, 'logs')   # never the real ~/shadow.log
    for h in list(app.log.handlers): app.log.removeHandler(h)
    a = app.App(); a.withdraw()
    scene = os.path.join(song, 'x.html'); open(scene, 'w').close()
    a.files = [scene]; a.out_mp4 = {scene: [full_mp4, short_mp4, os.path.join(out, 'gone.mp4')]}
    check('dialog items: the rendered videos of the rows (missing files skipped)', a.youtube_items() == [(full_mp4, scene), (short_mp4, scene)], a.youtube_items())
    calls = []
    def fake_upload(mp4, channel=None, meta=None, privacy='private', candidates=(), progress=lambda d, t: None, cancel=None, overrides=None,
                    meta_path=None, thumbnail=True, schedule=True, captions=True, playlist=True, captions_ar=True):
        calls.append(dict(mp4=os.path.basename(mp4), channel=channel, title=(meta or {}).get('title'), meta_path=meta_path,
                          thumbnail=thumbnail, schedule=schedule, captions=captions, playlist=playlist, captions_ar=captions_ar, **(overrides or {})))
        progress(5, 10); progress(10, 10)
        sh = mp4.endswith('_shorts.mp4')
        return dict(id='V' + str(len(calls)), url='u', studio='https://studio.youtube.com/video/V/edit', privacy='private', title='t', channel=channel,
                    publish_at=None if sh else '2030-01-02T05:00:00Z', thumb='error: 403 verify' if sh else 'set')
    t = yt.load_tokens(); t['UC_moon'] = dict(title='Moon Shift', refresh_token='RT1'); yt.save_tokens(t)
    reads, studio = [], []   # 3.59: the dialog reads the channel before its check; the stand-in writes `studio` as the listing
    def fake_read(ytm, cid, title, now=None):
        reads.append(cid)
        releases._write(releases.cache_file(), dict(version=1, channels={cid: dict(title=title,
                        fetched_at=releases.iso(_dt.datetime.now(_dt.timezone.utc)), videos=list(studio))}))
    releases.refresh_channel = fake_read
    def settle(dlg):
        end_ = _time.time() + 10
        while dlg.reading and _time.time() < end_: a.update(); _time.sleep(0.02)
        a.update()
    loads = []; a.schedule.load = lambda then=None: loads.append(1)
    os.remove(os.environ['SHADOW_UPLOADS'])   # 3.59: the uploads above are in the record; these rows must start clean
    d = a.open_youtube_dialog(); d.ytm.upload_video = fake_upload
    check('dialog: titles from metadata.txt in the scene folder, Made for Kids from it, Private, channel preselected',
          [d.tree.set(i['iid'], 'title') for i in d.items] == [fm['title'], sm['title']] and d.kids.get() is False
          and d.privacy.get() == 'private' and d.channel.get() == 'Moon Shift', [d.tree.set(i['iid'], 'title') for i in d.items])
    settle(d); a.page = 'schedule'
    d.start(wait=True); a.update()
    check('dialog (3.59): an upload while the Schedule page is open reloads it', loads == [1], loads)
    a.page = 'queue'
    check('dialog upload: both videos, right section each, private, to Moon Shift', [(c['mp4'], c['title'], c['privacy'], c['channel']) for c in calls]
          == [('x.mp4', fm['title'], 'private', 'Moon Shift'), ('x_shorts.mp4', sm['title'], 'private', 'Moon Shift')], calls)
    check('dialog: AI checkbox from metadata.txt, thumbnail + schedule on, passed with the metadata path',
          [(c['ai'], c['thumbnail'], c['schedule'], bool(c['meta_path'])) for c in calls] == [(True, True, True, True)] * 2, calls)
    check('dialog: Publish column ("(not a date)" for "5:00 AM Sydney time")', d.tree.set(d.items[0]['iid'], 'when') == '(not a date)'
          and d.when_text({'publish_at': '2030-01-02T05:00:00Z'}).count(':') == 1 and d.when_text(None) == '', d.tree.set(d.items[0]['iid'], 'when'))
    st = [d.tree.set(i['iid'], 'status') for i in d.items]
    check('dialog: rows say Done (+ scheduled, thumbnail / no thumbnail), Upload button back, Open in Studio enabled',
          st == ['Done (private, scheduled, thumbnail)', 'Done (private, no thumbnail)']
          and d.up_btn.cget('text') == 'Upload' and str(d.studio_btn.cget('state')) == 'normal' and 'Thumbnail not set' in d.msg.cget('text'), st)
    n = len(calls); d.start(wait=True); a.update()
    check('dialog: a second Upload does not upload the same videos again', len(calls) == n)
    check('dialog (3.38): captions + playlist on by default and passed to the upload', all(c['captions'] is True and c['playlist'] is True for c in calls), calls)
    check('dialog (3.38): Extras column shows the language (en when no LANGUAGE:)', d.tree.set(d.items[0]['iid'], 'extras') == 'en · thumbnail: x_thumb_2.jpg', d.tree.set(d.items[0]['iid'], 'extras'))
    open(os.path.splitext(full_mp4)[0] + '.srt', 'w').write('1\n00:00:00,000 --> 00:00:01,000\nx\n')
    d.items[0]['meta'] = dict(d.items[0]['meta'], playlist='Moon Songs')
    d.tree.set(d.items[0]['iid'], 'extras', d.extras_text(d.items[0]))
    check('dialog (3.38): Extras shows captions (<video>.srt) and the playlist', d.tree.set(d.items[0]['iid'], 'extras') == 'en · captions · playlist: Moon Songs · thumbnail: x_thumb_2.jpg',
          d.tree.set(d.items[0]['iid'], 'extras'))
    check('dialog (3.40): the Short row shows its Arabic captions', 'Arabic captions' in d.extras_text(d.items[1]), d.extras_text(d.items[1]))
    check('dialog (3.40): Upload captions covers both tracks (captions_ar passed)', all(c.get('captions_ar') is True for c in calls), calls)
    sh_thumb = os.path.join(out, 'x_shorts_thumb.jpg')
    d.tree.selection_set(d.items[0]['iid']); d.show_source()
    check('dialog (3.55): the row and the status line show the thumbnail that will be sent', 'thumbnail: ' in d.extras_text(d.items[0])
          and 'thumbnail: ' in d.msg.cget('text'), (d.extras_text(d.items[0]), d.msg.cget('text')))
    d.items[0]['meta'] = dict(d.items[0]['meta'], thumbnail=secret); d.show_source()
    check('dialog (3.55): a thumbnail outside the folders shows as not used, with why', 'thumbnail not used' in d.extras_text(d.items[0])
          and 'outside' in d.msg.cget('text'), (d.extras_text(d.items[0]), d.msg.cget('text')))
    d.items[0]['meta'] = dict(d.items[0]['meta'], thumbnail='')
    check('dialog (3.38): a channel signed in before 3.38 gets the "sign in again" note', d.scope_note() and 'Sign in again' in d.msg.cget('text'), d.msg.cget('text'))
    t = yt.load_tokens(); t['UC_moon']['scopes'] = list(yt.SCOPES); yt.save_tokens(t)
    d.msg.config(text=''); check('dialog (3.38): no note once signed in with the new permission', not d.scope_note() and d.msg.cget('text') == '')
    os.remove(os.path.splitext(full_mp4)[0] + '.srt')
    d.top.destroy()

    # the 2026-11-20 Bright Questions case: videos picked with "Add video..." (C:/ paths), metadata.txt only next to the scenes,
    # written after the dialog was opened
    bq = os.path.join(tmp, 'scenes', 'bq'); vids = os.path.join(tmp, 'Videos', 'Video', 'bq'); os.makedirs(bq); os.makedirs(vids)
    for nme in ('bq.html', 'bq-short.html'): open(os.path.join(bq, nme), 'w').close()
    for nme in ('bq.mp4', 'bq_shorts.mp4'): open(os.path.join(vids, nme), 'wb').write(b'x')
    a.files = [os.path.join(bq, 'bq.html'), os.path.join(bq, 'bq-short.html')]; a.out_mp4 = {}
    calls.clear(); d2 = app.YouTubeDialog(a, []); d2.ytm.upload_video = fake_upload; asked = []
    d2.add(os.path.join(vids, 'bq.mp4').replace('\\', '/')); d2.add(os.path.join(vids, 'bq.mp4')); d2.add(os.path.join(vids, 'bq_shorts.mp4').replace('\\', '/'))
    check('dialog: "Add video..." finds each video\'s scene in the queue (Short -> the -short scene); C:/ and C:\\ paths are one row',
          [os.path.basename(i['scene'] or '') for i in d2.items] == ['bq.html', 'bq-short.html'], [(i['mp4'], i['scene']) for i in d2.items])
    d2.ask = lambda t, x: asked.append(x) or False
    d2.start(wait=True); a.update()
    check('dialog: no metadata.txt anywhere -> asks first, naming both videos; No = nothing uploaded', calls == [] and asked
          and 'bq.mp4' in asked[0] and 'bq_shorts.mp4' in asked[0] and not d2.busy, (calls, asked))
    open(os.path.join(bq, 'metadata.txt'), 'w', encoding='utf-8').write(META)   # written while the dialog is open
    d2.tree.selection_set(d2.items[0]['iid']); d2.show_source()
    check('dialog: the status line names the metadata.txt that will be used (read again from disk)', 'no metadata.txt' in d2.msg.cget('text'))
    asked.clear(); d2.start(wait=True); a.update()
    check('dialog: metadata.txt written after opening is used at Upload (no question), right section per video', asked == []
          and [(c['mp4'], c['title'], bool(c['meta_path'])) for c in calls] == [('bq.mp4', fm['title'], True), ('bq_shorts.mp4', sm['title'], True)], (asked, calls))
    d2.tree.selection_set(d2.items[1]['iid']); d2.show_source()
    check('dialog: status line shows the scene folder metadata.txt', d2.msg.cget('text') == f"metadata: {os.path.join(bq, 'metadata.txt')}", d2.msg.cget('text'))
    check('scene_for_mp4: _2 suffix, short_ prefix, exact names with _2, no match', app.scene_for_mp4('C:/v/bq_2.mp4', a.files).endswith('bq.html')
          and app.scene_for_mp4('x/ocean_shorts.mp4', ['s/short_ocean.html']) == 's/short_ocean.html'
          and app.scene_for_mp4('x/ocean_2.mp4', ['s/ocean.html', 's/ocean_2.html']) == 's/ocean_2.html' and app.scene_for_mp4('x/zzz.mp4', a.files) is None)
    d2.top.destroy()

    # 3.59: the dialog says what the channel already has, and offers the next free time (only on the owner's click)
    releases.record(full_mp4, 'OLDUPLOAD01', 'UC_moon', 'Moon Shift', 'Something else')
    for i, days in enumerate((6, 4, 2)):   # the channel's rhythm: every 2 days at 05:00 UTC
        day = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=days)).strftime('%Y-%m-%d')
        releases.record(full_mp4, f'PAST{i:07d}', 'UC_moon', 'Moon Shift', f'Older {i}', publish_at=f'{day}T05:00:00Z')
    calls.clear(); d3 = app.YouTubeDialog(a, [(full_mp4, None)]); d3.ytm.upload_video = fake_upload; d3.channel.set('Moon Shift')
    d3.items[0]['meta'] = dict(d3.items[0]['meta'] or {}, publish_at='2020-01-01T05:00:00Z'); d3.check_all()
    st = d3.tree.set(d3.items[0]['iid'], 'status')
    check('dialog (3.59): status and warning say already uploaded / time passed', st.startswith('⚠') and 'already uploaded' in d3.warn.cget('text')
          and 'has passed' in d3.warn.cget('text') and str(d3.slot_btn.cget('state')) == 'normal', (st, d3.warn.cget('text')))
    asked = []; d3.ask = lambda t_, x: asked.append(x) or False
    d3.load_meta = lambda it: None   # keep the past time above (Upload reads metadata.txt again)
    d3.start(wait=True); a.update()
    check('dialog (3.59): Upload asks first, naming the problem; No = nothing uploaded', calls == [] and asked and 'already uploaded' in asked[-1], (calls, asked))
    d3.use_free_slots()
    slot = d3.items[0]['slot']
    check('dialog (3.59): "Use the next free time" sets a future time for this upload only', slot and slot > releases.iso(_dt.datetime.now(_dt.timezone.utc))
          and d3.tree.set(d3.items[0]['iid'], 'when') == d3.when_text({'publish_at': slot}), (slot, d3.tree.set(d3.items[0]['iid'], 'when')))
    d3.ask = lambda t_, x: True; d3.start(wait=True); a.update()
    check('dialog (3.59): the chosen time goes to the upload', calls and calls[-1].get('publish_at') == slot, calls)
    d3.top.destroy()

    # 3.59: the channel is read again before the check, so a video scheduled in Studio since the last reading counts
    os.remove(releases.cache_file()); taken = releases.iso(_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=9))
    studio.append(dict(id='STUDIO00001', title='Made in Studio', privacy='private', publish_at=taken, upload_status='processed', duration=600))
    reads.clear(); d4 = app.YouTubeDialog(a, [(full_mp4, None)])
    check('dialog (3.59): never read -> Upload waits while the channel is read', d4.reading and str(d4.up_btn.cget('state')) == 'disabled'
          and 'Reading' in d4.warn.cget('text'), (d4.reading, str(d4.up_btn.cget('state')), d4.warn.cget('text')))
    settle(d4); d4.items[0]['meta'] = dict(d4.items[0]['meta'] or {}, publish_at=taken); d4.check_all()
    check('dialog (3.59): then the Studio video\'s time is known as taken, Upload is back', reads == ['UC_moon'] and str(d4.up_btn.cget('state')) == 'normal'
          and '"Made in Studio" is already set for' in d4.warn.cget('text'), (reads, d4.warn.cget('text')))
    d4.channel.set('Moon Shift'); a.update()
    check('dialog (3.59): choosing the channel again does not read it twice', reads == ['UC_moon'] and not d4.reading, reads)
    d4.top.destroy()
    def broken(ytm, cid, title, now=None): raise OSError('no network')
    os.remove(releases.cache_file()); releases.refresh_channel = broken
    d5 = app.YouTubeDialog(a, [(full_mp4, None)]); settle(d5)
    check('dialog (3.59): reading fails -> says so once, Upload still possible', 'could not be read' in d5.warn.cget('text') and 'no network' in d5.warn.cget('text')
          and str(d5.up_btn.cget('state')) == 'normal' and not d5.reading, (str(d5.up_btn.cget('state')), d5.warn.cget('text')))
    d5.top.destroy(); a.destroy()
    for h in list(app.log.handlers): h.close(); app.log.removeHandler(h)
    tlog = open(app.LOG, encoding='utf-8').read() if os.path.isfile(app.LOG) else ''
    check('log: upload lines went to the temp log, the real ~/shadow.log is untouched', 'youtube upload' in tlog and stat(real_log) == real_before,
          (len(tlog), real_before, stat(real_log)))
except Exception as e:
    import traceback; traceback.print_exc(); check('dialog test ran', False, e)

sys.modules['app'].close_log() if 'app' in sys.modules else None   # shadow.log in the temp folder is open: close it first
import shutil; shutil.rmtree(tmp, ignore_errors=True)
print('\nALL PASS' if not fails else f'\n{len(fails)} FAIL: {fails}'); sys.exit(1 if fails else 0)
