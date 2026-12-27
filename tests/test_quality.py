"""The quality pass of New video (3.60): measuring text on the frames, the review sheets, the template's drawing kit and
the second look (a stand-in instead of the AI). Temp folders only."""
import json, os, shutil, sys, tempfile, wave
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix='shadow_quality_test_')
os.environ.update(SHADOW_LANG='en', SHADOW_LOG=os.path.join(TMP, 'log.txt'), SHADOW_SKILLS=os.path.join(TMP, 'skills'))
import ai_tasks, frame_check, quality, shadow_util

fails = []
def check(name, ok, info=''):
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f'  ({info})' if info and not ok else ''))
    if not ok: fails.append(name)

def box(s, x, y, w, h, px): return [s, x, y, x + w, y + h, px]

# Q1 what the measurements name
def lint(boxes, fmt='9:16', voiced=True):
    W, H = (1080, 1920) if fmt == '9:16' else (1920, 1080)
    return frame_check.lint_text([(fmt, W, H, 2.0, boxes)], voiced)
check('Q1 small text', any('too small' in x for x in lint([box('tiny words', 100, 300, 120, 20, 20)])))
check('Q1 cut text', any('cut off' in x for x in lint([box('half outside', 900, 300, 300, 60, 60)])))
check('Q1 text under the captions, only when there is a voice', any('captions' in x for x in lint([box('low label', 100, 1320, 300, 60, 60)]))
      and not lint([box('low label', 100, 1320, 300, 60, 60)], voiced=False))
check('Q1 two texts over each other; the same text drawn twice is one', any('over each other' in x for x in lint([box('one', 100, 300, 200, 60, 60), box('two', 120, 310, 200, 60, 60)]))
      and not lint([box('same', 100, 300, 200, 60, 60), box('same', 102, 302, 200, 60, 60)]))
check('Q1 good text: nothing to say', not lint([box('a good title', 140, 400, 800, 110, 100)]))

# Q2 the template and its drawing kit: draws in both formats with no problem and nothing to fix
tpl = open(ai_tasks.template_path(), encoding='utf-8').read()
kit = tpl.replace("  g.globalAlpha = 1;\n};", """  g.globalAlpha = 1;
  glow(W / 2, H * 0.45, 200 * U, '255,210,80'); arrow(STAGE.x, STAGE.y, W / 2, H * 0.45, pop(t, 1));
  label('A label that is long enough to need wrapping onto a second line on a phone', W / 2, STAGE.y + STAGE.h * 0.85, 48, { maxW: STAGE.w * 0.8 });
};""")
kit_path = os.path.join(TMP, 'kit.html'); open(kit_path, 'w', encoding='utf-8').write(kit)
r = frame_check.check(kit_path, times='3,8', out=os.path.join(TMP, 'kit.jpg'))
check('Q2 the kit draws cleanly in 16:9 and 9:16', kit != tpl and r['ok'] and not [n for n in r['notes'] if 'text' in n], (r['problems'], r['notes']))

# Q3 measured on a real page: tiny text and a still picture are named
bad_path = os.path.join(TMP, 'bad.html')
open(bad_path, 'w', encoding='utf-8').write(tpl.replace("window.seek = (t) => {", "window.seek = (t) => { g.fillStyle = '#000'; g.fillRect(0, 0, W, H); text('very tiny footnote', W / 2, H / 2, 14); return;"))
r = frame_check.check(bad_path, times='3', out=os.path.join(TMP, 'bad.jpg'))
check('Q3 check frames notes tiny text (a note, not a problem)', r['ok'] and any('very tiny footnote' in n for n in r['notes']), r)

# Q4 the sheets the reviewer sees: captions drawn, both formats, nothing left behind but the sheets
folder = os.path.join(TMP, 'video'); os.makedirs(folder)
scene = os.path.join(folder, 'v.html'); open(scene, 'w', encoding='utf-8').write(tpl)
wav, words = os.path.join(folder, 'v.wav'), os.path.join(folder, 'v.words.json')
with wave.open(wav, 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b'\0\0' * 8000 * 12)
said = 'Why is it blue? Light is made of colours. Air scatters the blue one. That is why.'.split()
json.dump({'words': [dict(w=x, s=round(i * 0.6, 2), e=round(i * 0.6 + 0.5, 2)) for i, x in enumerate(said)]}, open(words, 'w'))
shots = quality.review_shots(scene, wav, words, 13.0, narrate=shadow_util.narrate_module())
from PIL import Image
check('Q4 one sheet per format', shots and [os.path.basename(p) for p in shots['sheets']] == ['review_16x9.jpg', 'review_9x16.jpg'], shots)
check('Q4 moments from the narration, with what is said there', shots['times'][0] == 0.6 and len(shots['times']) >= 4 and any(shots['lines']), shots)
a = Image.new('RGB', (640, 360), (10, 20, 40)); b = a.copy(); b.paste((250, 220, 90), (100, 100, 200, 200))
check('Q4 a still picture is told from a moving one', quality.still(a, a.copy()) and not quality.still(a, b))
frozen_path = os.path.join(folder, 'frozen.html')
open(frozen_path, 'w', encoding='utf-8').write(tpl.replace("window.seek = (t) => {", "window.seek = (t) => { g.fillStyle = '#123'; g.fillRect(0, 0, W, H); return;"))
frozen = quality.review_shots(frozen_path, duration=13.0)
check('Q4 a frozen scene is named', any('nothing moves' in n for n in frozen['notes']), frozen['notes'])
os.remove(frozen_path)
left = sorted(f for f in os.listdir(folder) if f not in ('v.html', 'v.wav', 'v.words.json', 'review_16x9.jpg', 'review_9x16.jpg'))
check('Q4 no temporary files left', not left, left)

# Q5 the second look
class Stub:
    stopped = False
    def __init__(self, verdict, breaks=False): self.verdict, self.breaks, self.asked = verdict, breaks, []; self.session_id = None; self.edit_files = []
    def ask(self, prompt):
        self.asked.append((prompt, self.session_id, list(self.edit_files)))
        if prompt.startswith('Job: review'): return dict(ok=True, text=self.verdict, error=None, session_id='reviewer', denials=[])
        self.session_id = 'author'
        with open(os.path.join(self.cwd, self.edit_files[0]), 'a', encoding='utf-8') as f: f.write('\n<!-- BROKEN -->' if self.breaks and 'reviewer' in prompt else '\n<!-- ok -->')
        return dict(ok=True, text='done', error=None, session_id='author', denials=[])
def good(p, cancel=None):
    bad = 'BROKEN' in open(p, encoding='utf-8').read()
    return dict(ok=not bad, problems=['broken'] if bad else [], notes=[], sheet=None)
def shots_stub(scene, wav, words, duration):
    p = os.path.join(os.path.dirname(scene), 'review_16x9.jpg'); open(p, 'wb').write(b'x')
    return dict(sheets=[p], times=[0.6], lines=['hello'], notes=['16:9: text too small'])
def run(stub, review=shots_stub):
    return ai_tasks.new_video('rain', os.path.join(TMP, 'out'), voice=False, task=stub, check=good, review=review), stub

r, s = run(Stub('VERDICT: APPROVED'))
check('Q5 approved: the scene is left alone', r['ok'] and r['review'] == 'approved' and len(s.asked) == 2, (r['review'], len(s.asked)))
check('Q5 the reviewer is a fresh context that may edit nothing', s.asked[1][1] is None and s.asked[1][2] == [] and 'VERDICT' in s.asked[1][0] and 'text too small' in s.asked[1][0])
r, s = run(Stub('VERDICT: FIX\n1. t=0.6 both: empty -> fill it'))
check('Q5 the author gets the list in its own session and improves', r['review'] == 'improved' and s.asked[2][1] == 'author' and 'fill it' in s.asked[2][0]
      and s.asked[2][2] == [os.path.basename(r['scene'])] and '<!-- ok -->' in open(r['scene'], encoding='utf-8').read(), (r['review'], s.asked[2][1:]))
r, s = run(Stub('VERDICT: FIX\n1. x -> y', breaks=True))
check('Q5 a change that breaks the checks is thrown away', r['ok'] and r['review'] == 'kept first version' and 'BROKEN' not in open(r['scene'], encoding='utf-8').read(), r['review'])
check('Q5 the sheets are removed', not os.path.exists(os.path.join(r['folder'], 'review_16x9.jpg')))
def crash(*a): raise RuntimeError('no browser')
r, s = run(Stub('VERDICT: FIX'), review=crash)
check('Q5 no frames: the video is still made', r['ok'] and r['review'] == 'skipped', r)
r, s = run(Stub('x'), review=None)
check('Q5 switched off: one job, as before', len(s.asked) == 1 and 'review' not in r, len(s.asked))
check('Q6 every new scene job carries the craft guide and the caption band', 'Making the picture' in s.asked[0][0] and 'drawing kit' in s.asked[0][0])

# Q8 which step, how long is left (job_progress) and the order new_video reports the steps in
import job_progress as jp
clock = [0.0]
job = jp.Job(jp.plan(True, True), dict(script=40, voice=20, scene=400, look=100, improve=300), now=lambda: clock[0])
check('Q8 the steps of a job', job.steps == ['script', 'voice', 'scene', 'look', 'improve'] and jp.plan(False, False) == ['scene'], job.steps)
check('Q8 nothing to say before the first step', job.state() is None)
job.stage('script'); clock[0] = 40; job.stage('voice'); clock[0] = 60; job.stage('scene'); clock[0] = 260
s = job.state()
check('Q8 step 3 of 5 with percent and time left', (s['step'], s['of'], s['percent'], s['left']) == (3, 5, 30, 600), s)
check('Q8 silence is counted from the last sign of the AI', s['quiet'] == 200, s['quiet']); job.sign(); check('Q8 a sign ends it', job.state()['quiet'] == 0)
clock[0] = 960; s = job.state()
check('Q8 a long step says so and the bar holds', s['over'] and s['percent'] == int(440 / 860 * 100), s)
job.stage('look'); job.close()
check('Q8 what each step took', job.took == {'script': 40, 'voice': 20, 'scene': 900, 'look': 0}, job.took)
job = jp.Job(jp.plan(True, False), {}, now=lambda: 0); job.stage('voice'); s = job.state()
check('Q8 never timed: the step only, no invented percentage', s['percent'] is None and s['left'] is None and s['fraction'] is None, s)
clock = [0.0]
job = jp.Job(jp.plan(False, True), dict(scene=100, look=100), now=lambda: clock[0]); job.stage('scene'); s = job.state()
check('Q8 a reviewer who always approved so far: still a time, without improving', s['left'] == 200, s)
job.stage('look'); clock[0] = 90; before = job.state()['fraction']; job.stage('improve'); s = job.state()
check('Q8 improving starts untimed: the step only', s['percent'] is None and s['of'] == 3, s)
job = jp.Job(jp.plan(False, True), dict(scene=100, look=100, improve=200), now=lambda: clock[0]); job.stage('scene'); job.shown = 0.6; job.stage('look')
check('Q8 the bar never goes back', job.state()['fraction'] == 0.6, job.state())
k = jp.key('gemini', 180, True, True)
h = jp.learn({}, k, {'scene': 100}); h = jp.learn(h, k, {'scene': 300, 'look': 50})
check('Q8 earlier videos are remembered per AI and length', jp.expected(k, h) == {'scene': 200, 'look': 50} and jp.expected(jp.key('codex', 180, True, True), h) == {}, h)
def stages(stub, review=shots_stub, **kw):
    got = []
    ai_tasks.new_video('rain', os.path.join(TMP, 'out'), task=stub, check=good, review=review, stage=got.append, **kw)
    return got
check('Q8 approved: no improving step', stages(Stub('VERDICT: APPROVED'), voice=False) == ['scene', 'look'])
check('Q8 fixed: improving is reported', stages(Stub('VERDICT: FIX' + chr(10) + '1. bigger'), voice=False) == ['scene', 'look', 'improve'])
check('Q8 second look off: the scene only', stages(Stub('x'), review=None, voice=False) == ['scene'])

# Q7 the path the app really takes: the New video window, the real frame check and review sheets (only the AI is a stand-in)
import app, no_dialogs, struct, time
app.CFG = os.path.join(TMP, 'cfg.json'); app.LOG = os.path.join(TMP, 'app.log'); app.LOG_DIR = os.path.join(TMP, 'logs'); app.close_log()
no_dialogs.block(app)

def fake_voice(py, script, wav, words):
    with wave.open(wav, 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b'\0\0' * 8000 * 10)
    json.dump({'words': [{'w': 'Why', 's': 0.3, 'e': 0.5}, {'w': 'blue?', 's': 9.0, 'e': 9.6}]}, open(words, 'w'))

seen = []
class Author:
    stopped = False; session_id = None
    def __init__(self, cwd, files=(), **kw): self.cwd, self.edit_files = cwd, list(files)
    def ask(self, prompt):
        if prompt.startswith('Job: review'):
            seen.extend(sorted(f for f in os.listdir(self.cwd) if f.startswith('review_')))
            return dict(ok=True, text='VERDICT: APPROVED', error=None, session_id='r', denials=[])
        for name in self.edit_files:
            if name.endswith('.script.txt'): open(os.path.join(self.cwd, name), 'w', encoding='utf-8').write('Why blue?')
        return dict(ok=True, text='done', error=None, session_id='a', denials=[])
    def stop(self): pass

real_task = ai_tasks.Task
w = app.App(); w.withdraw(); w.check_window_off = True
try:
    w.ai_voice = 'py'; w.ai_voice_maker = fake_voice; ai_tasks.Task = Author
    dlg = w.open_new_video(); w.update()
    dlg.idea.insert('1.0', 'Why is it blue?'); dlg.root.set(os.path.join(TMP, 'window')); dlg.length.set('30 seconds')
    for _ in range(5): w.update(); time.sleep(0.05)
    steps = []; worker = dlg.start(); limit = time.time() + 240
    while worker.is_alive() and time.time() < limit:
        w.update(); steps.append(dlg.step_lbl.cget('text')); time.sleep(0.02)
    for _ in range(30): w.update(); time.sleep(0.05)
    shown = list(dict.fromkeys(x.split('  -  ')[0] for x in steps if x))
    check('Q9 the window names the step while it works', 'Step 5 of 7: Building the scene' in shown and 'Step 6 of 7: Second look: judging the frames' in shown, shown)
    check('Q9 the step line is gone when the job ends', not dlg.step_lbl.winfo_manager() and dlg.job is None)
    check('Q9 the times are remembered for next time', set(w.cfg_ai.get('timings', {}).get('claude|30|voice|review', {})) == {'script', 'voice', 'scene', 'look'}, w.cfg_ai.get('timings'))
    said = dlg.out.get('1.0', 'end')
    check('Q7 the second look is on and really ran in the app', dlg.review.get() and 'the reviewer approved' in said, said[-600:])
    check('Q7 the reviewer had both sheets', seen == ['review_16x9.jpg', 'review_9x16.jpg'], seen)
    check('Q7 no real dialog opened', not [c for c in no_dialogs.CALLS if c.startswith('ask')], no_dialogs.CALLS)
    dlg.close()

    # Q10 an AI never timed: the moving bar; the next video has a time; a Stop while improving teaches nothing
    import threading
    gate = threading.Event(); gate.set()
    class Slow(Author):
        verdict = 'VERDICT: APPROVED'; hold = False
        def ask(self, prompt):
            if prompt.startswith('Job: review'): return dict(ok=True, text=Slow.verdict, error=None, session_id='r', denials=[])
            if Slow.hold and prompt.startswith('A reviewer'): gate.wait(60)
            return super().ask(prompt)
        def stop(self): self.stopped = True; gate.set()
    ai_tasks.Task = Slow; ai_tasks.ENGINE = 'codex'; w.cfg_ai.pop('timings', None)
    def make(stop_at=None):
        d = w.open_new_video(); w.update(); d.idea.insert('1.0', 'Why is it blue?'); d.root.set(os.path.join(TMP, 'window'))
        d.length.set('30 seconds'); got = []; t = d.start(); limit = time.time() + 240
        while t.is_alive() and time.time() < limit:
            w.update(); text = d.step_lbl.cget('text')
            if text: got.append((text, str(d.working.bar.cget('mode'))))
            if stop_at and stop_at in text: d.stop(); stop_at = None
            time.sleep(0.02)
        for _ in range(30): w.update(); time.sleep(0.05)
        d.close(); return got
    first = make()
    check('Q10 never timed: the step, no percentage, a moving bar', first and all('%' not in x and m == 'indeterminate' for x, m in first), first[-3:])
    second = make()
    check('Q10 the next video has a time and a filling bar', any('%' in x and m == 'determinate' for x, m in second), second[-3:])
    Slow.verdict = 'VERDICT: FIX' + chr(10) + '1. bigger'; Slow.hold = True; gate.clear(); kept = dict(w.cfg_ai['timings'])
    third = make(stop_at='improving the scene')
    check('Q10 stopped while improving: nothing is learnt', any('improving the scene' in x for x, _ in third) and w.cfg_ai['timings'] == kept, (kept, w.cfg_ai['timings']))
finally:
    ai_tasks.ENGINE = 'claude'; ai_tasks.Task = real_task; w.destroy(); app.close_log()

shutil.rmtree(TMP, ignore_errors=True)
print('ALL PASS' if not fails else f'FAILED: {fails}')
sys.exit(1 if fails else 0)
