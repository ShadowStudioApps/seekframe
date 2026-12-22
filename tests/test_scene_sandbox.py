"""3.56: a scene is a program, so the render browser gives it only the asset files of its own folder and the usual CDNs.
Everything in a temp folder. The "outside world" is a local server on 127.0.0.2, so nothing leaves this PC.
  S1 the file server: assets (also in a subfolder) load; other files, hidden files, listings, escapes and links out do not
  S2 render: the scene loads its own assets, cannot reach another server (address, other local port, WebSocket, image,
     WebRTC), and the warning names what was blocked
  S3 frame_check does the same, and a scene that never becomes ready says what it was refused
Usage: python tests/test_scene_sandbox.py     exit 0 = all PASS"""
import functools, http.client, http.server, json, os, shutil, socket, subprocess, sys, tempfile, threading
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT)
try: sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception: pass
import render_core as rc
import frame_check

fails = []
def check(name, ok, info=''):
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f'  ({info})' if info and not ok else ''))
    if not ok: fails.append(name)

TMP = tempfile.mkdtemp(prefix='shadow_sandbox_test_')
D = os.path.join(TMP, 'scene folder'); OUT = os.path.join(TMP, 'outside'); os.makedirs(os.path.join(D, 'lib')); os.makedirs(os.path.join(D, '.git')); os.makedirs(OUT)
def put(path, data=b'x'):
    with open(path, 'wb') as f: f.write(data)
for n in ('passwords.txt', '.env', 'metadata.txt', 'other.html', 'my.shadow', 'a.js', 'lib/b.json', '.git/config.json', '.hidden.js'): put(os.path.join(D, n), b'data')
put(os.path.join(OUT, 'secret.json'), b'data'); put(os.path.join(D, '.shadow_narr_1_x.html'), b'page')
linked = subprocess.run(['cmd', '/c', 'mklink', '/J', os.path.join(D, 'link'), OUT], capture_output=True).returncode == 0 if os.name == 'nt' else False

# ---------------------------------------------------------------- S1
refused = []
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(rc.SceneHandler, directory=D, page='.shadow_narr_1_x.html', refused=refused))
threading.Thread(target=srv.serve_forever, daemon=True).start()
def get(path, method='GET'):
    c = http.client.HTTPConnection('127.0.0.1', srv.server_address[1], timeout=10); c.request(method, path); r = c.getresponse(); r.read(); c.close()
    return r.status
check('S1 assets load, also from a subfolder, and the hidden page that was selected',
      [get(p) for p in ('/a.js', '/lib/b.json', '/a.js?v=2', '/.shadow_narr_1_x.html?render=1')] == [200] * 4)
for p in ('/passwords.txt', '/.env', '/metadata.txt', '/other.html', '/my.shadow', '/', '/lib', '/lib/', '/.git/config.json', '/.hidden.js',
          '/..%2foutside%2fsecret.json', '/%2e%2e/outside/secret.json', '/lib%5c..%5c..%5coutside%5csecret.json', '/a.js::$DATA', '/.env.', '/passwords.txt%20'):
    got = (get(p), get(p, 'HEAD'))
    check(f'S1 refused: {p}', got == (404, 404), got)
if linked: check('S1 refused: a junction that leads outside the folder', get('/link/secret.json') == 404)
else: print('SKIP S1 junction (mklink not available)')
check('S1 refused names are collected', 'passwords.txt' in refused and '.env' in refused, refused[:4])
srv.shutdown(); srv.server_close()

# ---------------------------------------------------------------- the "outside world"
hits, udp = [], []
class Far(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        hits.append(self.path); self.send_response(200); self.send_header('Access-Control-Allow-Origin', '*'); self.send_header('Content-Length', '0'); self.end_headers()
def serve(ip):
    s = http.server.ThreadingHTTPServer((ip, 0), Far); threading.Thread(target=s.serve_forever, daemon=True).start(); return s.server_address[1]
far = serve('127.0.0.2'); local = serve('127.0.0.1')
u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.bind(('127.0.0.2', 0)); uport = u.getsockname()[1]
def rx():
    while True:
        try: udp.append(u.recvfrom(3000)[0])
        except OSError: return
threading.Thread(target=rx, daemon=True).start()

SCENE = '''<!doctype html><canvas id="c" width="1280" height="720"></canvas><script type="module">
const got = [];
const t = async (label, f) => { try { await f(); got.push(label + ':ok') } catch (e) { got.push(label + ':no') } };
await t('js', async () => { if (!(await fetch('a.js')).ok) throw 0 });
await t('sub', async () => { if (!(await fetch('lib/b.json')).ok) throw 0 });
await t('txt', async () => { if (!(await fetch('passwords.txt')).ok) throw 0 });
await t('far', () => fetch('http://127.0.0.2:FAR/fetch', {mode: 'no-cors'}));
await t('local', () => fetch('http://127.0.0.1:LOCAL/local', {mode: 'no-cors'}));
await t('ws', () => new Promise((y, n) => { const w = new WebSocket('ws://127.0.0.2:FAR/ws'); w.onopen = y; w.onerror = n }));
await t('rtc', async () => { const f = document.createElement('iframe'); document.body.appendChild(f);
  const c = new f.contentWindow.RTCPeerConnection({iceServers: [{urls: 'stun:127.0.0.2:UDP'}]}); c.createDataChannel('x'); await c.setLocalDescription(await c.createOffer()) });
new Image().src = 'http://127.0.0.2:FAR/img';
await new Promise(r => setTimeout(r, 1500));
const g = document.getElementById('c').getContext('2d');
window.DURATION = 0.2; window.seek = () => { g.fillStyle = '#000'; g.fillRect(0, 0, 1280, 720); g.fillStyle = '#fff'; g.fillText(got.join(' '), 20, 40) };
document.title = got.join(' ');
if (!got.includes('js:ok') || !got.includes('sub:ok')) throw new Error('own files missing: ' + got);
if (got.some(x => x.endsWith(':ok') && !['js:ok', 'sub:ok'].includes(x))) throw new Error('LEAK ' + got);
window.__ready = true;
</script>'''.replace('FAR', str(far)).replace('LOCAL', str(local)).replace('UDP', str(uport))
S = os.path.join(D, 'scene.html'); put(S, SCENE.encode())
KW = dict(channel=None, extra_args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader'])

# ---------------------------------------------------------------- S2
info = {}; rc.READY_TIMEOUT_MS = 30000
try:
    rc.render(S, os.path.join(TMP, 'out.mp4'), dict(w=640, samples=1), sound='none', info=info, workers=2, **KW)
    check('S2 the scene renders with its own assets and reaches nothing else', True)
except Exception as e: check('S2 the scene renders with its own assets and reaches nothing else', False, str(e)[:300])
warn = ' '.join(info.get('warnings') or [])
check('S2 nothing arrived outside (HTTP, WebSocket, image, UDP)', hits == [] and udp == [], (hits, len(udp)))
check('S2 the warning names the blocked server and the refused file', f'127.0.0.2:{far}' in warn and 'passwords.txt' in warn, warn)

# ---------------------------------------------------------------- S3
r = frame_check.check(S, only='16:9', out=os.path.join(TMP, 'sheet.jpg'), **KW)
check('S3 frame_check: same limits, and a note names them', r['ok'] and hits == [] and udp == [] and any('passwords.txt' in n for n in r['notes']), (r['problems'], r['notes'], hits))
BAD = os.path.join(D, 'bad.html'); put(BAD, b"<canvas id=c></canvas><script>fetch('passwords.txt').then(r=>{if(r.ok)window.__ready=true});/* window.__ready seek DURATION */</script>")
rc.READY_TIMEOUT_MS = 4000
try: rc.render(BAD, os.path.join(TMP, 'bad.mp4'), dict(w=640, samples=1), sound='none', **KW); check('S3 a scene that needs a refused file says so', False)
except RuntimeError as e: check('S3 a scene that needs a refused file says so', 'passwords.txt' in str(e), str(e)[:300])
u.close()
if linked: os.rmdir(os.path.join(D, 'link'))   # remove the junction itself before the tree
shutil.rmtree(TMP, ignore_errors=True)
print('\nALL PASS' if not fails else f'\n{len(fails)} FAIL: {fails}'); sys.exit(1 if fails else 0)
