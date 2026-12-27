"""A channel video's package (3.60): the 3 thumbnails from the scene's drawThumb(n), the cut Short and the channel template.
Stand-in AI, the installed Chrome, temp folders only."""
import time
import json, os, shutil, struct, sys, tempfile, wave
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, 'tests'))
TMP = tempfile.mkdtemp(prefix='shadow_package_test_')
os.environ.update(SHADOW_LANG='en', SHADOW_LOG=os.path.join(TMP, 'log.txt'), SHADOW_SKILLS=os.path.join(TMP, 'skills'),
                  SHADOW_UPLOADS=os.path.join(TMP, 'uploads.json'), SHADOW_SCHEDULE=os.path.join(TMP, 'schedule.json'),
                  SHADOW_TEMPLATES=os.path.join(TMP, 'templates'))
import ai_tasks as ai, channels, frame_check, youtube as yt
from PIL import Image

fails = []
def check(name, ok, info=''):
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f'  ({info})' if info and not ok else ''))
    if not ok: fails.append(name)

PROFILE = channels.clean(dict(name='My Science', dir=os.path.join(TMP, 'sci'), arabic=False, ai=False))
TPL = open(os.path.join(ROOT, 'assets', 'ai_template.html'), encoding='utf-8').read()

def thumb_js(body):
    """The template with a drawThumb added."""
    return TPL.replace('window.DURATION = 20;', 'window.DURATION = 3;').replace(
        'window.SOUND = {', 'window.drawThumb = (n) => {' + body + '};\nwindow.SOUND = {', 1)

GOOD = """
  g.fillStyle = ['#0b3d91', '#7a1f5c', '#0f6b4f'][n - 1]; g.fillRect(0, 0, W, H);
  g.fillStyle = '#ffd23f'; g.beginPath(); g.arc([0.72, 0.28, 0.5][n - 1] * W, [0.45, 0.45, 0.3][n - 1] * H, 0.2 * H, 0, 7); g.fill();
  text(['WHY BLUE?', 'THE SKY', 'LOOK UP'][n - 1], [0.3, 0.7, 0.5][n - 1] * W, [0.45, 0.45, 0.72][n - 1] * H, 180);
"""

def scene(name, body):
    d = os.path.join(TMP, 'scenes', name); os.makedirs(d, exist_ok=True); p = os.path.join(d, name + '.html')
    open(p, 'w', encoding='utf-8').write(thumb_js(body)); return p

# P1 the pictures, drawn by the installed Chrome
r = frame_check.thumbnails(scene('good', GOOD))
check('P1 three thumbnails at 1280x720, nothing to fix', sorted(r['images']) == [1, 2, 3] and not r['problems']
      and all(i.size == (1280, 720) for i in r['images'].values()), r['problems'])
r = frame_check.thumbnails(scene('same', "g.fillStyle='#124';g.fillRect(0,0,W,H);text('SAME',W/2,H/2,200);"))
check('P1 the same picture three times: one kept, said', sorted(r['images']) == [1] and sum('same as thumbnail 1' in x for x in r['problems']) == 2, r)
r = frame_check.thumbnails(scene('blank', "g.fillStyle='#000';g.fillRect(0,0,W,H);"))
check('P1 a blank picture is not saved', not r['images'] and sum('blank' in x for x in r['problems']) == 3, r['problems'])
r = frame_check.thumbnails(scene('bad', GOOD + "text('tiny words here', W * 0.2, H * 0.1, 20); text('CORNER', W * 0.92, H * 0.93, 90);"), count=1)
check('P1 small text and text where YouTube puts the length are named', any('too small' in x for x in r['problems'])
      and any('bottom-right' in x for x in r['problems']), r['problems'])
r = frame_check.thumbnails(scene('little', "g.fillStyle='#124';g.fillRect(0,0,W,H);g.fillStyle='#fff';g.fillRect(99,99,600,600);text('a small headline',W/2,H/2,50);"), count=1)
check('P1 a headline too small for a thumbnail', any('headline is too small' in x for x in r['problems']), r['problems'])
p = os.path.join(TMP, 'none.html'); open(p, 'w', encoding='utf-8').write(TPL)
r = frame_check.thumbnails(p)
check('P1 no drawThumb', not r['images'] and r['problems'] == ['window.drawThumb(n) is missing'], r)

# P2 the job
class Stub:
    """Writes the narration, the scene (self.scenes in turn), then the JSON of the texts."""
    def __init__(self, scenes, answers=None, script='One. Two.'):
        self.scenes, self.answers, self.script = list(scenes), list(answers or []), script
        self.asked = []; self.cwd = None; self.edit_files = []; self.session_id = None; self.stopped = False
    def ask(self, prompt):
        name = self.edit_files[0] if self.edit_files else ''
        self.asked.append((prompt, self.session_id, name))
        path = os.path.join(self.cwd, name)
        if name.endswith('.script.txt'): open(path, 'w', encoding='utf-8').write(self.script)
        elif name.endswith('.publish.json'):
            a = self.answers.pop(0) if self.answers else None
            if a is None: return dict(ok=False, text='', error='high demand', session_id=None, denials=[])
            open(path, 'w', encoding='utf-8').write(json.dumps(a))
        elif name.endswith('.plan.txt'): pass                 # no usable plan: the scene is made without one
        else:
            open(path, 'w', encoding='utf-8').write(self.scenes.pop(0))
        self.session_id = 'author'
        return dict(ok=True, text='done', error=None, session_id='author', denials=[])
    def stop(self): self.stopped = True

def good(p, cancel=None):
    bad = open(p, encoding='utf-8').read() == 'BAD'
    return dict(ok=not bad, sheet=None, problems=['broken'] if bad else [], notes=[])

ANSWER = dict(title='Why is the sky blue?', description='A hook.', tags=['sky'], short_title='Blue sky', short_description='One line.')

def job(idea, stub, profile=PROFILE, **kw):
    stages = []
    r = ai.new_video(idea, os.path.join(TMP, 'sci'), seconds=30, voice=False, task=stub, check=good, channel=profile,
                     stage=stages.append, shoot=frame_check.thumbnails, **kw)
    return r, stages

def meta(r): return yt.parse_metadata(open(os.path.join(r['folder'], 'metadata.txt'), encoding='utf-8').read())
def thumbs(r): return sorted(f for f in os.listdir(r['folder']) if '_thumb_v' in f)

r, stages = job('sky', st := Stub([thumb_js(GOOD)], [ANSWER]))
check('P2 the scene request asks for drawThumb', 'window.drawThumb(n)' in st.asked[0][0])
check('P2 three files next to the scene, THUMBNAIL names the first', thumbs(r) == ['sky_thumb_v1.jpg', 'sky_thumb_v2.jpg', 'sky_thumb_v3.jpg']
      and meta(r)['full']['thumbnail'] == 'sky_thumb_v1.jpg' and not meta(r)['short']['thumbnail'] and meta(r)['full']['title'], (thumbs(r), meta(r)))
check('P2 the steps, and no extra AI job when they are good', stages == ['scene', 'thumbs', 'text'] and len(st.asked) == 2, (stages, len(st.asked)))
check('P2 the upload would take that file for the video', os.path.basename(yt.find_thumbnail(os.path.join(r['folder'], 'sky.mp4'), meta(r)['full'],
      os.path.join(r['folder'], 'metadata.txt')) or '') == 'sky_thumb_v1.jpg')
check('P2 writing the text again keeps THUMBNAIL', yt.parse_metadata(channels.carry(open(os.path.join(r['folder'], 'metadata.txt'), encoding='utf-8').read(),
      'TITLE: x\nTHUMBNAIL: other.jpg\n=== SHORT ===\nTITLE: y'))['full']['thumbnail'] == 'sky_thumb_v1.jpg')

r, _ = job('rain', st := Stub([thumb_js(''), thumb_js(GOOD)], [ANSWER]))
check('P3 thumbnails that fail are asked again, once, in the author\'s session', thumbs(r) and len(thumbs(r)) == 3 and len(st.asked) == 3
      and st.asked[1][1] == 'author' and 'blank' in st.asked[1][0] and not r['thumb_notes'], (thumbs(r), [a[1:] for a in st.asked], r['thumb_notes']))
r, _ = job('snow', Stub([TPL.replace('window.DURATION = 20;', 'window.DURATION = 3;'), 'BAD'], [ANSWER]))
check('P3 a change that breaks the scene is undone; the video is fine without thumbnails', r['ok'] and not thumbs(r) and r['thumb_notes']
      and open(r['scene'], encoding='utf-8').read() != 'BAD' and not meta(r)['full']['thumbnail'] and meta(r)['full']['title'], (r['ok'], r['thumb_notes'], thumbs(r)))
r, _ = job('wind', Stub([thumb_js(GOOD)]))
check('P3 the text step fails: THUMBNAIL is in metadata.txt already', r['publish'] == 'failed' and meta(r)['full']['thumbnail'] == 'wind_thumb_v1.jpg', r.get('publish'))
r, stages = job('dew', st := Stub([thumb_js(GOOD)]), profile=None)
check('P3 no channel: no thumbnails asked or drawn', not thumbs(r) and 'drawThumb' not in st.asked[0][0] and stages == ['scene'], stages)

# ---------------------------------------------------------------- the cut Short
import render_core as rc, shorts, subtitles, subprocess
import scene_paths as sp

# 14 sentences of 5 s each: cues 2i+1, 2i+2 are sentence i+1
WORDS = [dict(w=f'w{i}_{j}' + ('.' if j == 4 else ''), s=round(i * 5 + j + 0.0, 2), e=round(i * 5 + j + 0.8, 2)) for i in range(14) for j in range(5)]
CUES = subtitles.cues(WORDS); FULL = 71.5
check('S1 the test words: 28 cues, two a sentence', len(CUES) == 28 and CUES[1][2].endswith('.'), len(CUES))
segs = shorts.plan(WORDS, [[2, 2], [10, 15], [28, 28]], FULL)
check('S1 the parts are widened to whole sentences, from 0 to the end', segs == [[0.0, 5.0], [19.8, 40.0], [64.8, 71.5]], segs)
check('S1 a subtitle entry is never split either', shorts.plan(WORDS, [[1, 2], [9, 14], [27, 28]], FULL, entries=[(13, 16)]) == segs)
check('S1 parts that touch are one', shorts.plan(WORDS, [[1, 2], [3, 8], [25, 28]], FULL) == [[0.0, 20.0], [59.8, 71.5]],
      shorts.plan(WORDS, [[1, 2], [3, 8], [25, 28]], FULL))
for why, ranges in (('no hook', [[3, 8], [23, 28]]), ('no ending', [[1, 8], [9, 14]]), ('too short', [[1, 2], [27, 28]]),
                    ('too long', [[1, 16], [19, 28]]), ('out of order', [[9, 16], [1, 2], [27, 28]]), ('past the end', [[1, 2], [9, 40]]),
                    ('not numbers', [['1', '2']]), ('nothing', None)):
    try: shorts.plan(WORDS, ranges, FULL); check(f'S1 refused: {why}', False)
    except ValueError: check(f'S1 refused: {why}', True)

cw = shorts.cut_words(WORDS, segs)
check('S2 the words of the parts, in Short time', len(cw) == 5 + 20 + 5 and cw[5]['w'] == 'w4_0' and cw[5]['s'] == 5.2 and cw[-1]['w'] == 'w13_4.'
      and all(a['e'] <= b['s'] + 0.001 for a, b in zip(cw, cw[1:])), (len(cw), cw[5]))
moved = shorts.cut_lines([(0.0, 4.8, 'a'), (20.0, 24.8, 'b'), (50.0, 54.8, 'c'), (65.0, 69.8, 'd')], segs)
check('S2 subtitle lines move with their part; cut ones are gone', moved == [(0.0, 4.8, 'a'), (5.2, 10.0, 'b'), (25.4, 30.2, 'd')], moved)
src, dst = os.path.join(TMP, 'full.wav'), os.path.join(TMP, 'cut.wav')
with wave.open(src, 'wb') as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(1000); w.writeframes(struct.pack('<h', 1000) * 70000)
shorts.cut_wav(src, dst, segs)
with wave.open(dst, 'rb') as w: data = struct.unpack(f'<{w.getnframes()}h', w.readframes(w.getnframes()))
check('S2 the voice: the same parts, faded at the cuts, silence past the end', len(data) == 31900 and data[100] == 1000 and data[4999] == 0
      and data[5000] == 0 and data[5100] == 1000 and data[0] == 1000 and data[-1] == 0, (len(data), data[4999:5001]))

THUMB_FN = 'window.drawThumb = (n) => {' + GOOD + '};\n'

def clock_scene(path, extra=''):
    """A picture that shows its own time (and fades at window.DURATION), and a beep at 36 s and at 50 s of the video."""
    s = TPL.replace('window.DURATION = 20;', f'window.DURATION = {FULL};')
    s = s.replace('window.STYLE_SOUND = (k) => {', """window.STYLE_SOUND = (k) => {
  for (const at of [36, 50]) { const o = k.ctx.createOscillator(), v = k.ctx.createGain(); v.gain.value = 0.5; o.frequency.value = 880;
    o.connect(v).connect(k.ctx.destination); o.start(at); o.stop(at + 0.5); }
  return;""", 1)
    s = s.replace('window.SOUND = {', """window.seek = (t) => { g.fillStyle = '#000'; g.fillRect(0, 0, W, H);
  g.globalAlpha = 1 - span(t, window.DURATION - 1, window.DURATION);
  g.fillStyle = `hsl(${(t * 37) % 360},80%,50%)`; g.fillRect(0, 0, W * t / 80, H / 2); text(t.toFixed(2), W / 2, H * 0.6, 120); g.globalAlpha = 1; };
""" + extra + 'window.SOUND = {', 1)
    open(path, 'w', encoding='utf-8').write(s)
    return path

full = clock_scene(os.path.join(TMP, 'clock.html'))
short = shorts.write_scene(full, segs)
check('S3 beside the full scene, with its length noted for the time estimate', short.endswith('clock-short.html')
      and shorts.marked(open(short, encoding='utf-8').read()) == dict(segs=segs, seconds=31.9))

def frames(path, times, extra='window.DURATION'):
    with frame_check.scene_browser(path) as open_page:
        pg, errs = open_page(640, 360)
        pg.goto(rc.scene_url(os.path.basename(path), 'render=1&w=640&h=360'))
        pg.wait_for_function('window.__ready===true', timeout=60000)
        got = [pg.evaluate(f'(()=>{{window.seek({t});return document.getElementById("c").toDataURL()}})()') for t in times]
        return got, pg.evaluate(extra), errs

at = lambda t: t if t < 5 else 19.8 + t - 5 if t < 25.2 else 64.8 + t - 25.2
T = [1.0, 6.0, 21.2, 25.5, 31.4]
a, dur, errs = frames(short, T)
b, _, _ = frames(full, [round(at(t), 4) for t in T])
check('S3 every picture of the Short is the full video\'s at that moment', not errs and a == b and len(set(a)) == len(T), (errs, [x == y for x, y in zip(a, b)]))
check('S3 window.DURATION is the Short\'s length from outside', abs(dur - 31.9) < 0.001, dur)
late = clock_scene(os.path.join(TMP, 'late.html'), 'const own = window.seek; delete window.seek; setTimeout(() => { window.seek = own; }, 0);\n')
code = open(late, encoding='utf-8').read().replace('} else { window.seek(0); }', '}')
open(late, 'w', encoding='utf-8').write(code)
_, _, errs = frames(shorts.write_scene(late, segs), [6.0])
check('S3 a scene that only sets seek later is refused (the captions would take the mapping away)', any('window.seek' in e for e in errs), errs)

# S3b as a render sees it: the narration block sits after the Short's and wraps seek again
import app
def narrated(path, words):
    html = app.narrate_module().build_narrated_html(open(path, encoding='utf-8').read(), dst, words, captions=True)
    out = os.path.splitext(path)[0] + '_narrated.html'; open(out, 'w', encoding='utf-8').write(html); return out
def top(path, times):
    with frame_check.scene_browser(path) as open_page:
        pg, errs = open_page(640, 360)
        pg.goto(rc.scene_url(os.path.basename(path), 'render=1&w=640&h=360')); pg.wait_for_function('window.__ready===true', timeout=60000)
        got = [pg.evaluate(f'(()=>{{window.seek({t});return Array.from(document.getElementById("c").getContext("2d").getImageData(0,0,640,216).data).join()}})()') for t in times]
        return got, errs
a, errs = top(narrated(short, cw), T)
b, _ = top(full, [round(at(t), 4) for t in T])
check('S3 with the narration block too, the picture is the full video\'s at that moment', not errs and a == b, (errs, [x == y for x, y in zip(a, b)]))

# S4 the job
def voice70(py, script, wav, words):
    with wave.open(wav, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(struct.pack('<h', 0) * 8000 * 70)
    json.dump({'words': WORDS}, open(words, 'w'))

AR = 'جملة'
ARABIC = [[2 * i + 1, 2 * i + 2, f'{AR} {i + 1}'] for i in range(14)]
GOOD_SHORT = dict(ANSWER, description='Hook.\n0:00 Start\n0:20 Middle', arabic=ARABIC, short=[[1, 2], [9, 16], [27, 28]])
SHORT_PROFILE = dict(PROFILE, arabic=True)
def vjob(idea, answers, check_fn=None, maker=None):
    stages = []
    src = open(clock_scene(os.path.join(TMP, 'tpl.html')), encoding='utf-8').read()
    st = Stub([src], answers, script=' '.join(w['w'] for w in WORDS))
    r = ai.new_video(idea, os.path.join(TMP, 'sci'), seconds=120, voice_py='py', voice_maker=maker or voice70, task=st,
                     check=check_fn or (lambda p, cancel=None: frame_check.check(p, cancel=cancel, only='9:16', times='1,50%')),
                     channel=SHORT_PROFILE, stage=stages.append)
    return r, st, stages

def read(r, name): return open(os.path.join(r['folder'], name), encoding='utf-8').read()

r, st, stages = vjob('tide', [GOOD_SHORT])
have = sorted(os.listdir(r['folder']))
check('S4 the job cuts the Short: scene, voice and words beside the full ones', r['ok'] and r['short'] and r['short'].endswith('tide-short.html')
      and {'tide-short.html', 'tide-short.wav', 'tide-short.words.json'} <= set(have) and not any('check' in f and 'short' in f for f in have), (r.get('short_note'), have))
check('S4 asked in the same text job, after the text step', stages == ['script', 'voice', 'scene', 'text', 'short'] and len(st.asked) == 3
      and '"short"' in st.asked[-1][0], (stages, len(st.asked)))
ar_short, ar_full = read(r, 'tide_shorts.ar.srt'), read(r, 'tide.ar.srt')
check('S4 the Short\'s Arabic subtitles are cut and retimed', ar_full.count(' --> ') == 14 and ar_short.count(' --> ') == 6
      and f'{AR} 1\n' in ar_short and f'{AR} 5\n' in ar_short and f'{AR} 3\n' not in ar_short and '00:00:05,200 --> 00:00:10,000' in ar_short, ar_short[:200])
m = meta(r)
check('S4 the Short\'s description has no chapters; the video keeps them', '0:20' in m['full']['description'] and '0:' not in m['short']['description'], (m['short'], m['full']))
check('S4 the queue row knows the Short\'s length', abs(__import__('app').scene_duration_guess(r['short']) - 31.9) < 0.01)

r, st, _ = vjob('wave', [dict(GOOD_SHORT, short=[[1, 2], [27, 28]]), GOOD_SHORT])
check('S5 a Short of the wrong length is asked again, then used', r['short'] and 'seconds' in st.asked[-1][0], (r.get('short'), st.asked[-1][0][:120]))
r, st, stages = vjob('foam', [dict(GOOD_SHORT, short=None)] * 2)
check('S5 twice unusable: the Arabic and the texts stay, the Short\'s subtitles are the full ones, said', r['ok'] and not r['short']
      and r['short_note'] == 'failed' and r['publish'] == 'written' and read(r, 'foam.ar.srt') == read(r, 'foam_shorts.ar.srt')
      and meta(r)['full']['title'] and 'short' not in stages, (r.get('short_note'), r.get('publish'), stages))
def fails_short(p, cancel=None):
    bad = p.endswith('-short.html')
    return dict(ok=not bad, sheet=None, problems=['broken'] if bad else [], notes=[])
r, _, _ = vjob('surf', [GOOD_SHORT], check_fn=fails_short)
check('S5 a Short that does not pass the check is removed, subtitles put back', r['ok'] and not r['short'] and r['short_note'] == 'failed'
      and not [f for f in os.listdir(r['folder']) if '-short' in f] and read(r, 'surf.ar.srt') == read(r, 'surf_shorts.ar.srt'), os.listdir(r['folder']))
def voice30(py, script, wav, words):
    voice70(py, script, wav, words)
    with wave.open(wav, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(struct.pack('<h', 0) * 8000 * 30)
    json.dump({'words': WORDS[:30]}, open(words, 'w'))
r, st, stages = vjob('reef', [dict(ANSWER, arabic=ARABIC[:6])], maker=voice30)
check('S5 a video of a minute or less is not cut, nor asked for one', r['ok'] and r['publish'] == 'written' and not r['short'] and not r['short_note']
      and '"short"' not in st.asked[-1][0] and read(r, 'reef.ar.srt') == read(r, 'reef_shorts.ar.srt') and 'short' not in stages, (r.get('publish'), stages))

r, st, stages = vjob('short why tides', [dict(ANSWER, arabic=ARABIC)])
check('S5 a Short-named video is its own 9:16: nothing is cut or asked for', r['ok'] and not r['short'] and not r['short_note']
      and '"short"' not in st.asked[-1][0] and r['publish'] == 'written', (r.get('short'), r.get('short_note'), r['scene']))

# S6 AI... > Fix changes the full scene: its Short follows
r, _, _ = vjob('kelp', [GOOD_SHORT])
work = ai.work_copy(r['scene']); open(work, 'a', encoding='utf-8').write('<!-- fixed -->\n')
ai.apply_fix(r['scene'], work)
check('S6 the Short gets the fix, with the same cuts', '<!-- fixed -->' in read(r, 'kelp-short.html')
      and shorts.marked(read(r, 'kelp-short.html'))['segs'] == [[0.0, 5.0], [19.8, 40.0], [64.8, 71.5]])

# S7 the whole package, the way the owner uses it: the job's two scenes into the queue, both rendered in Draft
import no_dialogs
app.CFG = os.path.join(TMP, 'settings.json'); app.LOG = os.path.join(TMP, 'l.log'); app.LOG_DIR = os.path.join(TMP, 'logs'); app.close_log()
no_dialogs.block(app)
json.dump(dict(out=os.path.join(TMP, 'out')), open(app.CFG, 'w'))
def with_thumbs(p, cancel=None): return frame_check.check(p, cancel=cancel, only='9:16', times='1,50%')
st = Stub([open(clock_scene(os.path.join(TMP, 'pkg.html'), THUMB_FN), encoding='utf-8').read()], [GOOD_SHORT], script=' '.join(w['w'] for w in WORDS))
r = ai.new_video('coral', os.path.join(TMP, 'sci'), seconds=120, voice_py='py', voice_maker=voice70, task=st, check=with_thumbs,
                 channel=SHORT_PROFILE, shoot=frame_check.thumbnails)
w = app.App(); w.withdraw(); w.check_window_off = True
try:
    w._add(r['scene']); w._add(r['short']); w.refresh_audio()
    check('S7 both rows are in the queue, each with its own voice', list(w.files) == [r['scene'], r['short']]
          and w.narr[r['short']]['wav'].endswith('coral-short.wav') and w.narr[r['scene']]['wav'].endswith('coral.wav'), (w.files, dict(w.narr)))
    opts = dict(vertical=False, format=app.FORMAT_AUTO, sound='generated', audio_file=None, capture='jpeg', folder=app.FOLDER_AUTO)
    got = [app.render_scene(f, rc.PRESETS['Draft (fast, 720p)'], os.path.join(TMP, 'out'),
                            dict(opts, vertical=sp.format_vertical(f, sp.FORMAT_AUTO)), narr=w.narr.get(f)) for f in (r['scene'], r['short'])]
    dest = os.path.join(TMP, 'out', 'My Science', 'coral')
    have = sorted(os.listdir(dest)) if os.path.isdir(dest) else []
    check('S7 one folder: both videos, 3 thumbnails, both Arabic files, metadata.txt', all(x['status'] == 'done' for x in got)
          and {'coral.mp4', 'coral_shorts.mp4', 'coral_thumb_v1.jpg', 'coral_thumb_v2.jpg', 'coral_thumb_v3.jpg', 'coral.ar.srt',
               'coral_shorts.ar.srt', 'metadata.txt'} <= set(have), ([x.get('error') for x in got], have))
    for mp4, size, length in (('coral.mp4', (1280, 720), FULL), ('coral_shorts.mp4', (720, 1280), 31.9)):
        p = os.path.join(dest, mp4)
        info = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=width,height', '-of', 'json', p],
                                         capture_output=True, text=True).stdout or '{}')
        have_size = next(((x['width'], x['height']) for x in info.get('streams', []) if x.get('width')), None)
        check(f'S7 {mp4}: {size[0]}x{size[1]}, {length} s', have_size == size and abs(float(info['format']['duration']) - length) < 0.15, info)
    pcm = subprocess.run(['ffmpeg', '-v', 'error', '-i', os.path.join(dest, 'coral_shorts.mp4'), '-ac', '1', '-ar', '1000', '-f', 's16le', '-'], capture_output=True).stdout
    a = struct.unpack(f'<{len(pcm) // 2}h', pcm[:len(pcm) // 2 * 2])
    loud = [i / 10 for i in range(len(a) // 100) if max(abs(v) for v in a[i * 100:(i + 1) * 100]) > 1500]
    check('S7 the beep of 36 s is heard at its place in the Short; the cut one of 50 s is not', loud and min(loud) >= 21.0 and max(loud) <= 21.8, loud)
    check('S7 the Episode column is complete on both rows', all(not w._episode(f)['missing'] for f in (r['scene'], r['short'])),
          [w._episode(f) for f in (r['scene'], r['short'])])
finally:
    w.destroy(); app.close_log()

# ---------------------------------------------------------------- the channel's own template
import channel_templates as ct

PRESENTER = """// SEEKFRAME-LOCK presenter
function presenter(t) { g.fillStyle = '#ff00ff'; g.fillRect(20 * U, 20 * U, 120 * U, 120 * U); }
// SEEKFRAME-END presenter
"""
TAIL = """// SEEKFRAME-LOCK tail
const own = window.seek; window.seek = (t) => { own(t); presenter(t); };
// SEEKFRAME-END tail
"""
def template_html():
    """Like a real channel template: words loaded after the page, DURATION set then, a locked presenter drawn over everything."""
    s = TPL.replace('<title>TITLE</title>', '<title>{{TITLE}}</title>').replace('window.DURATION = 20;', PRESENTER + 'window.DURATION = 20;', 1)
    s = s.replace('window.SOUND = {', TAIL + 'window.SOUND = {', 1)
    s = s.replace("} else { window.seek(0); }\nwindow.__ready = true;", """}
(async () => {
  const url = '{{WORDS_URL}}';
  const words = url ? (await (await fetch(url)).json()).words : [];
  window.DURATION = words.length ? Math.max({{DURATION}}, words[words.length - 1].e) : {{DURATION}};
  window.seek(0); window.__ready = true;
})();""")
    return s

locked = ct.locks(template_html())
check('T1 the locked blocks, marker lines included', list(locked) == ['presenter', 'tail'] and locked['presenter'] == PRESENTER and locked['tail'] == TAIL, locked)
tampered = template_html().replace("'#ff00ff'", "'#000000'").replace('own(t); presenter(t);', 'own(t);')
fixed, lost = ct.restore(template_html(), tampered)
check('T1 the blocks come back; the rest stays the author\'s', fixed == template_html() and not lost)
fixed, lost = ct.restore(template_html(), tampered.replace('// SEEKFRAME-END presenter\n', ''))
check('T1 a block without its marker lines is named', lost == ['presenter'] and 'own(t); presenter(t);' in fixed, lost)
for why, text in (('not closed', 'SEEKFRAME-LOCK a\nx'), ('twice', 'SEEKFRAME-LOCK a\nSEEKFRAME-END a\nSEEKFRAME-LOCK a\nSEEKFRAME-END a'),
                  ('inside another', 'SEEKFRAME-LOCK a\nSEEKFRAME-LOCK b\nSEEKFRAME-END b\nSEEKFRAME-END a')):
    try: ct.locks(text); check(f'T1 refused: {why}', False)
    except ValueError: check(f'T1 refused: {why}', True)

def saved(name, text):
    p = os.path.join(TMP, name); open(p, 'w', encoding='utf-8').write(text); return p

good_file = saved('my_show.html', template_html())
check('T2 a good template is accepted', ct.problem(good_file) is None, ct.problem(good_file))
for why, name, text in (('not a scene', 'x.html', '<html></html>'), ('its own files', 'y.html', template_html().replace('<script>', '<script src="lib.js"></script><script>', 1)),
                        ('an open block', 'z.html', template_html().replace('// SEEKFRAME-END tail', '')), ('too large', 'w.html', template_html() + ' ' * 200001),
                        ('not .html', 'v.txt', template_html())):
    check(f'T2 refused: {why}', ct.problem(saved(name, text)))
first = ct.add(good_file)
check('T2 copied into Seekframe\'s folder; the same file again is the same template', first == 'my_show.html' and ct.add(good_file) == first and ct.path(first))
check('T2 a changed file of the same name is kept beside the old one', ct.add(saved('my_show.html', template_html() + '\n')) == 'my_show_2.html')
check('T2 a stored name is a plain file name', ct.path('../x.html') is None and channels.clean(dict(name='a', template='..\\..\\x.html'))['template'] == 'x.html')
check('T2 filled: the title cannot break out of a JavaScript string', ct.fill("'{{TITLE}}' {{WORDS_URL}} {{DURATION}}", "it's \"a\" </script> ${x}", 'a.words.json', 7.5)
      == "'it s a /script x' a.words.json 7.5", ct.fill('{{TITLE}}', "it's \"a\" </script> ${x}", '', 1))

SHOW = dict(SHORT_PROFILE, template=first)
class Editor(Stub):
    """Changes the scene that is there, as an author would."""
    def ask(self, prompt):
        name = self.edit_files[0]
        if name.endswith('.html'):
            p = os.path.join(self.cwd, name); before = open(p, encoding='utf-8').read(); self.seen.append(before)
            self.scenes.insert(0, self.changes.pop(0)(before))
        return super().ask(prompt)
    def __init__(self, changes, answers):
        super().__init__([], answers, script=' '.join(w['w'] for w in WORDS)); self.changes, self.seen = list(changes), []

def run(idea, st, profile=SHOW, **kw):
    return ai.new_video(idea, os.path.join(TMP, 'sci'), seconds=120, voice_py='py', voice_maker=voice70, task=st,
                        check=lambda p, cancel=None: frame_check.check(p, cancel=cancel, only='9:16', times='1,50%'), channel=profile, **kw)

st = Editor([lambda s: s.replace("'#ff00ff'", "'#000000'").replace('own(t); presenter(t);', 'own(t);').replace("'TITLE', W / 2", "'Tides', W / 2")], [GOOD_SHORT])
r = run('the tides', st)
made = open(r['scene'], encoding='utf-8').read()
check('T3 the job starts from the channel\'s template, filled in', '<title>the tides</title>' in st.seen[0] and "'the_tides.words.json'" in st.seen[0]
      and '{{' not in st.seen[0] and "channel's own template" in st.asked[1][0] and 'STAGE, CAP' not in st.asked[1][0], st.seen[0][:80])
check('T3 what the author changed in a locked block is put back; the rest is kept', r['ok'] and PRESENTER in made and TAIL in made and "'Tides', W / 2" in made, r.get('problems'))
def pixel(path, t):
    with frame_check.scene_browser(path) as open_page:
        pg, errs = open_page(1280, 720)
        pg.goto(rc.scene_url(os.path.basename(path), 'render=1&w=1280&h=720')); pg.wait_for_function('window.__ready===true', timeout=60000)
        return pg.evaluate(f'(()=>{{window.seek({t});return Array.from(document.getElementById("c").getContext("2d").getImageData(50,50,1,1).data)}})()'), pg.evaluate('window.DURATION'), errs
px, dur, errs = pixel(r['scene'], 12)
check('T3 the presenter is on the picture', px[:3] == [255, 0, 255] and not errs, (px, errs))
check('T3 its Short is cut too, presenter and all', r['short'] and r.get('publish') == 'written', (r.get('short_note'), r.get('publish')))
if r['short']:
    px, dur, errs = pixel(r['short'], 6)
    check('T3 a template that loads its words later: the Short has its own length and the presenter', abs(dur - 31.9) < 0.001 and px[:3] == [255, 0, 255] and not errs, (dur, px, errs))

st = Editor([lambda s: s.replace('// SEEKFRAME-LOCK presenter\n', ''), lambda s: s.replace('function presenter', '// SEEKFRAME-LOCK presenter\nfunction presenter', 1)], [GOOD_SHORT])
r = run('the moon', st)
check('T4 removed marker lines are sent back with the block, then fine', r['ok'] and r['rounds'] == 2 and 'locked block "presenter"' in st.asked[2][0]
      and "fillRect(20 * U" in st.asked[2][0], (r['ok'], r['rounds'], r.get('problems')))
r = run('gone', Stub([], script='x'), profile=dict(SHOW, template='missing.html'))
check('T5 a template that is gone stops the job before the AI is asked', not r['ok'] and 'missing.html' in r['error'] and r['folder'] is None, r)

# T5b AI... > Fix on a template video: the locked blocks stay
base = run('the sun', Editor([lambda x: x], [GOOD_SHORT]))
class Fixer(Stub):
    def ask(self, prompt):
        p = os.path.join(self.cwd, self.edit_files[0]); text = open(p, encoding='utf-8').read()
        open(p, 'w', encoding='utf-8').write(text.replace("'#ff00ff'", "'#000000'") + '<!-- mended -->\n')
        return dict(ok=True, text='done', error=None, session_id='f', denials=[])
fx = ai.fix_scene(base['scene'], ['something'], task=Fixer([]), check=good)
mended = open(fx['work'], encoding='utf-8').read()
check('T5 a fix cannot change a locked block either', fx['ok'] and PRESENTER in mended and '<!-- mended -->' in mended, (fx.get('error'), fx.get('problems')))

# T5c the second look (on by default) keeps the locked blocks while it improves the scene
class Reviewed(Editor):
    def ask(self, prompt):
        if prompt.startswith('Job: review'): return dict(ok=True, text='VERDICT: FIX\n- brighter', error=None, session_id='r', denials=[])
        return super().ask(prompt)
def shots(scene, wav, words, duration):
    p = os.path.join(os.path.dirname(scene), 'review_16x9.jpg'); open(p, 'wb').write(b'x')
    return dict(sheets=[p], times=[0.6], lines=['hello'], notes=[])
st = Reviewed([lambda s: s, lambda s: s.replace("'#ff00ff'", "'#000000'").replace("'TITLE', W / 2", "'Brighter', W / 2")], [GOOD_SHORT])
r = run('the stars', st, review=shots)
made = open(r['scene'], encoding='utf-8').read()
check('T5 the second look cannot change a locked block; its other change is kept', r['ok'] and r.get('review') == 'improved' and PRESENTER in made
      and "'Brighter', W / 2" in made and r['short'], (r.get('review'), r.get('problems'), r.get('short_note')))

# T6 the channel form
import dialogs
json.dump(dict(out=os.path.join(TMP, 'out'), ai=dict(dir=os.path.join(TMP, 'general'), engine='claude')), open(app.CFG, 'w'))
no_dialogs.block(app)
w = app.App(); w.withdraw(); w.check_window_off = True
try:
    w.ai_voice = 'py'; dlg = w.open_new_video(); w.update()
    form = dlg.add_channel(); form.name.set('My Show'); form.template.set(os.path.join(TMP, 'x.html'))
    check('T6 a file that is no template stays in the form, with the reason', form.save() is False and 'template' in form.msg.cget('text') and dlg.channel is None, form.msg.cget('text'))
    form.template.set(good_file); form.save(); w.update()
    stored = json.load(open(app.CFG, encoding='utf-8'))['ai']['channels'][0]['template']
    check('T6 the chosen file is copied and its name saved', stored and ct.path(stored), stored)
    again = dlg.edit_channel(); check('T6 editing shows it; saving keeps it', again.template.get() == stored and again.save() and dlg.channel['template'] == stored, again.template.get())
    # T7 New video from the window: both scenes land in the queue
    dlg.close(); w.ai_voice_maker = voice70; w.ai_check = lambda p, cancel=None: frame_check.check(p, cancel=cancel, only='9:16', times='1,50%')
    real_task = ai.Task
    src = open(clock_scene(os.path.join(TMP, 'win.html')), encoding='utf-8').read()
    ai.Task = lambda cwd, files=(), **kw: Stub([src], [GOOD_SHORT], script=' '.join(x['w'] for x in WORDS))
    w.cfg_ai['review'] = False; w.cfg_ai['channels'] = [channels.clean(dict(SHORT_PROFILE, dir=os.path.join(TMP, 'win')))]; w.cfg_ai['channel'] = SHORT_PROFILE['name']
    dlg = w.open_new_video(); w.update(); dlg.idea.insert('1.0', 'glaciers'); dlg.length.set('3 minutes')
    th = dlg.start(); th.join(120)
    for _ in range(40): w.update(); time.sleep(0.05)
    queued = [os.path.basename(f) for f in w.files]
    check('T7 the window queues the full scene and the Short', queued == ['glaciers.html', 'glaciers-short.html'], (queued, dlg.out.get('1.0', 'end')[-400:]))
    ai.Task = real_task; dlg.close()
finally:
    w.destroy(); app.close_log()

shutil.rmtree(TMP, ignore_errors=True)
print(f'\n{"ALL PASS" if not fails else f"{len(fails)} FAIL: " + ", ".join(fails)}')
sys.exit(1 if fails else 0)
