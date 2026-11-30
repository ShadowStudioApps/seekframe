"""Long narrated scenes (3.41): the sound leaves the page in small binary chunks, not as one base64 string (a 665 s scene
crashed Playwright's driver with TargetClosedError). Fixtures only, temp folder; renders at most 1 s of video, the sound in full.
  L1 _AudioSink: chunks in order, a repeated chunk ignored, a gap refused, cancel -> 409
  L2 the wav equals the page's samples clipped and truncated to 16 bit (several chunks, odd last chunk)
  L3 a 16 min narrated scene (too long for the old one-string transfer) renders: full-length wav, the voice at its end, audio in the mp4
  L4 cancel while the sound is being sent -> Cancelled, no mp4 / .part left
Usage: python tests/test_long_audio.py     exit 0 = all PASS"""
import array, math, os, shutil, struct, subprocess, sys, tempfile, threading, wave
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, 'tools', 'narrate')); sys.path.insert(0, os.path.dirname(__file__))
try: sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception: pass
import render_core as rc
import make_narrated_scene as mn
from regression import KW

fails = []
def check(name, ok, info=''):
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f'  ({info})' if info and not ok else ''))
    if not ok: fails.append(name)

TMP = tempfile.mkdtemp(prefix='shadow_long_audio_test_')
SW = dict(channel=KW['channel'], extra_args=KW['extra_args'])
P = dict(w=320, samples=1)
FIX = os.path.join(ROOT, 'tests', 'fixtures', 'narr_2d.html')

# render() deletes its temp folder: keep a copy of the wav it hands to loudnorm
KEPT = os.path.join(TMP, 'raw_copy.wav'); real_ff = rc._ff
def keep_ff(cmd):
    for a in cmd:
        if os.path.basename(a) == 'raw.wav': shutil.copy(a, KEPT)
    real_ff(cmd)
rc._ff = keep_ff

def pcm(path):
    with wave.open(path, 'rb') as w:
        a = array.array('h'); a.frombytes(w.readframes(w.getnframes())); return a, w.getnframes(), w.getnchannels(), w.getframerate()

try:
    # ---------------------------------------------------------------- L1
    cancel = threading.Event(); s = rc._AudioSink(cancel); p = os.path.join(TMP, 's.wav'); s.open(p)
    codes = [s.put(0, struct.pack('<2h', 1, 2)), s.put(0, struct.pack('<2h', 9, 9))]
    try: s.put(2, bytes(4)); gap = False
    except ValueError: gap = True
    codes.append(s.put(1, struct.pack('<2h', 3, 4)))
    cancel.set(); codes.append(s.put(2, bytes(4))); s.close()
    check('L1 chunks in order, repeat ignored, gap refused, cancel -> 409', codes == [204, 204, 204, 409] and gap and list(pcm(p)[0]) == [1, 2, 3, 4], (codes, gap))

    # ---------------------------------------------------------------- L2
    # a scene whose track is a known ramp past full scale, longer than two chunks, not a multiple of the chunk
    html = open(FIX, encoding='utf-8').read()
    ramp = html.replace('window.seek(0); window.__ready = true;', '''SOUND.renderOffline = async (fn, d, sr) => { const n = Math.ceil(d * sr), inter = new Float32Array(n * 2);
  for (let i = 0; i < inter.length; i++) inter[i] = ((i % 4001) - 2000) / 1600; return {inter, frames: n, sr}; };
window.DURATION = 12.5; window.seek(0); window.__ready = true;''')
    src = os.path.join(TMP, 'ramp.html'); open(src, 'w', encoding='utf-8').write(ramp)
    rc.render(src, os.path.join(TMP, 'ramp.mp4'), P, max_frames=3, **SW)
    got = pcm(KEPT)[0]; f32 = array.array('f', (((i % 4001) - 2000) / 1600 for i in range(600000 * 2)))
    want = array.array('h', (int(max(-1.0, min(1.0, v)) * 32767) for v in f32))
    check('L2 wav = the page samples, clipped to 16 bit', len(want) > rc.AUDIO_CHUNK and got == want, (len(got), len(want)))

    # ---------------------------------------------------------------- L3
    D = 960   # 16 min: 369 MB of float samples, 492 million characters as base64
    voice = os.path.join(TMP, 'voice.wav')
    with wave.open(voice, 'wb') as w:   # silent narration with a 1 s beep (1 kHz) 10 s before the end
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
        w.writeframes(bytes(2 * 24000 * (D - 10)))
        w.writeframes(b''.join(struct.pack('<h', int(16000 * math.sin(2 * math.pi * 1000 * i / 24000))) for i in range(24000)))
        w.writeframes(bytes(2 * 24000 * 9))
    long = html.replace('window.DURATION = 4;', f'window.DURATION = {D};')
    long = mn.build_narrated_html(long, voice, [{'w': 'beep', 's': D - 10, 'e': D - 9}])
    src = os.path.join(TMP, 'long.html'); open(src, 'w', encoding='utf-8').write(long)
    os.remove(KEPT); out = os.path.join(TMP, 'long.mp4'); info = {}
    rc.render(src, out, P, max_frames=30, info=info, **SW)
    a, frames, ch, sr = pcm(KEPT)
    check('L3 the whole 16 min reached the wav', (frames, ch, sr, info.get('sound'), info.get('scene_duration')) == (D * 48000, 2, 48000, 'generated', D), (frames, ch, sr, info))
    peak = lambda t0, t1: max(map(abs, a[int(t0 * 96000):int(t1 * 96000)]))
    before, beep = peak(D - 12, D - 10.5), peak(D - 9.8, D - 9.2)
    check('L3 the narration is in it, 10 s before the end', beep > 10000 and before < 3000, (before, beep))
    probe = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=codec_name', '-of', 'csv=p=0', out], capture_output=True, text=True).stdout.strip()
    check('L3 the mp4 has audio', probe == 'aac', probe)

    # ---------------------------------------------------------------- L4
    class CancelAfter(rc._AudioSink):
        def put(self, i, data):
            if i == 2: self.cancel.set()
            return super().put(i, data)
    real_sink, rc._AudioSink = rc._AudioSink, CancelAfter
    out = os.path.join(TMP, 'cancel.mp4')
    try: rc.render(src, out, P, max_frames=30, cancel=threading.Event(), **SW); r = 'rendered'
    except rc.Cancelled: r = 'cancelled'
    finally: rc._AudioSink = real_sink
    check('L4 cancel during the sound -> Cancelled, nothing left', r == 'cancelled' and not os.path.exists(out) and not os.path.exists(rc._part_path(out)), r)
finally:
    rc._ff = real_ff
    shutil.rmtree(TMP, ignore_errors=True)

print('\n' + ('all PASS' if not fails else f'{len(fails)} FAIL: ' + ', '.join(fails)))
sys.exit(1 if fails else 0)
