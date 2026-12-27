"""Channel profiles for New video (3.60): the profile, metadata.txt and Arabic subtitles Seekframe writes, the job with a
stand-in AI, the window and one real Draft render. Temp folders and a temp settings file only."""
import json, os, shutil, struct, sys, tempfile, time, wave
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, 'tests'))
TMP = tempfile.mkdtemp(prefix='shadow_channels_test_')
os.environ.update(SHADOW_LANG='en', SHADOW_LOG=os.path.join(TMP, 'log.txt'), SHADOW_SKILLS=os.path.join(TMP, 'skills'),
                  SHADOW_UPLOADS=os.path.join(TMP, 'uploads.json'), SHADOW_SCHEDULE=os.path.join(TMP, 'schedule.json'))
import ai_tasks as ai, channels, render_core as rc, subtitles, youtube as yt

fails = []
def check(name, ok, info=''):
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f'  ({info})' if info and not ok else ''))
    if not ok: fails.append(name)

PROFILE = channels.clean(dict(name='My Science', dir=os.path.join(TMP, 'sci'), style='Explainer (science, narrated)',
                              ending='Stay curious.', arabic=True, kids=False, ai=False))
AR = 'لماذا السماء زرقاء'

# C1 the profile
check('C1 a profile without a name is dropped; twins by case are one',
      channels.load([dict(name=''), 'x', dict(name='A'), dict(name='a')]) == [channels.clean(dict(name='A'))])
check('C1 names that cannot be folders are refused', [channels.name_problem(n, [PROFILE]) for n in ('', 'a/b', 'x:y', 'my science', 'Other')]
      == ['empty', 'bad', 'bad', 'taken', None])
check('C1 keeping or re-casing its own name is fine', channels.name_problem('MY SCIENCE', [PROFILE], 'My Science') is None)

# C2 metadata.txt: what the AI wrote cannot schedule, pick a file or move the video
texts = channels.parse_answer('```json\n' + json.dumps(dict(title='Why is it blue?\nPUBLISH: 2026-12-28 8:00 AM', tags=['sky', 'a,b'],
        description='A hook.\nPUBLISH: 2026-12-28 8:00 AM\nTHUMBNAIL: ../secret.jpg\n=== SHORT ===\nCHANNEL: Else\nPLAYLIST: x\nThe end.',
        short_title='Blue? #shorts', short_description='One line.')) + '\n```')
m = yt.parse_metadata(channels.compose(PROFILE, texts))
full, short = m['full'], m['short']
check('C2 both sections, the channel on each', full['channel'] == short['channel'] == 'My Science' and short['title'] == 'Blue? #shorts', m)
check('C2 nothing the AI wrote can schedule, choose a thumbnail or a playlist',
      all(not s['publish_at'] and not s['publish'] and not s['thumbnail'] and not s['playlist'] and s['privacy'] is None for s in (full, short))
      and full['description'] == 'A hook.\nThe end.', (full, short))
check('C2 audience, AI and language come from the profile, in both', all(s['kids'] is False and s['ai'] is False and s['language'] == 'en' for s in (full, short)), m)
check('C2 the Short is marked #shorts; no comma inside a tag', '#shorts' in short['description'] and full['tags'] == ['sky', 'a b'], (short, full['tags']))
first = yt.parse_metadata(channels.compose(dict(PROFILE, kids=True, ai=True), None, voiced=False))
check('C2 before the texts exist: the channel already, no title', first['full']['channel'] == 'My Science' and not first['full']['title']
      and first['full']['kids'] and first['full']['ai'] and not first['full']['language'], first)
for bad in ('no json here', '{"title": ""}'):
    try: channels.parse_answer(bad); check('C2 an answer without a title is refused', False, bad)
    except ValueError: check('C2 an answer without a title is refused', True)

check('C2 a channel\'s category, in both sections (not the upload\'s default, Music)', full['category'] == short['category'] == '27'
      and yt.parse_metadata(channels.compose(dict(PROFILE, category='28'), None))['short']['category'] == '28'
      and channels.clean(dict(name='x', category='99'))['category'] == '27', (full['category'], short['category']))
odd = yt.parse_metadata(channels.compose(PROFILE, dict(title='t', description='Hook.\u2028PUBLISH: 2026-12-28 8:00 AM\x0bPRIVACY: public\x85THUMBNAIL: a.jpg')))
check('C2 other line breaks cannot smuggle a field in either', not odd['full']['publish'] and odd['full']['privacy'] is None and not odd['full']['thumbnail'], odd['full'])
times = yt.parse_metadata(channels.compose(PROFILE, dict(title='t', description='Chapters\n0:00 Start\n1:05 Real\n2:00 Invented\nAt noon, 2:00 is fine here.'), starts=[65.4]))
check('C2 a chapter stays only when a cue starts then', times['full']['description'] == 'Chapters\n0:00 Start\n1:05 Real\nAt noon, 2:00 is fine here.', times['full']['description'])
old = channels.compose(dict(PROFILE, kids=True), None)
kept = yt.parse_metadata(channels.carry(old, 'TITLE: New\nDESCRIPTION:\nText\nTAGS: a\nAUDIENCE: no\nAI: yes\n=== SHORT ===\nTITLE: S\nDESCRIPTION:\nx'))
check('C2 text written again keeps the channel, audience, AI and category', all(s['kids'] is True and s['ai'] is False and s['category'] == '27'
      and s['channel'] == 'My Science' for s in kept.values()) and kept['full']['title'] == 'New' and kept['short']['title'] == 'S', kept)
check('C2 a file without a channel is not touched', channels.carry('TITLE: x', 'TITLE: y') == 'TITLE: y')
ends = os.path.join(TMP, 'ends.txt'); open(ends, 'w', encoding='utf-8').write('Stay curious. But there is more.')
ai.end_with(ends, 'Stay curious.')
check('C2 the closing line must end the narration, not just be in it', open(ends, encoding='utf-8').read().rstrip().endswith('Stay curious.'))

# C3 Arabic subtitles: the AI gives [first cue, last cue, text]; the times are the voice's
SAID = 'Why is it blue? Light is made of colours. Air scatters the blue one. That is why.'.split()
WORDS = [dict(w=w, s=round(i * 0.5, 2), e=round(i * 0.5 + 0.4, 2)) for i, w in enumerate(SAID)]
cues = subtitles.cues(WORDS)
srt = channels.arabic_srt(WORDS, [[1, 2, AR], [3, len(cues), AR + ' مرة']])
check('C3 the times of the first and last cue of each entry', len(cues) == 4 and srt.startswith('1\n00:00:00,000 --> ') and srt.count(' --> ') == 2
      and subtitles.srt(WORDS).split(' --> ')[-1].split('\n')[0] == srt.split(' --> ')[-1].split('\n')[0], (cues, srt))
for why, ranges in (('a cue skipped', [[1, 1, AR], [3, 4, AR]]), ('a cue twice', [[1, 2, AR], [2, 4, AR]]), ('the end missing', [[1, 3, AR]]),
                    ('not Arabic', [[1, 4, 'why']]), ('nothing', None), ('past the end', [[1, 9, AR]])):
    try: channels.arabic_srt(WORDS, ranges); check(f'C3 refused: {why}', False)
    except ValueError: check(f'C3 refused: {why}', True)

# C4-C6 the job, with a stand-in AI
class Stub:
    """Writes what Claude would: the narration, the scene (the template), then the JSON of the texts."""
    def __init__(self, answers=None, scene_ok=True, stop_at=None):
        self.answers = list(answers or []); self.scene_ok, self.stop_at = scene_ok, stop_at
        self.asked = []; self.cwd = None; self.edit_files = []; self.session_id = None; self.stopped = False
    def ask(self, prompt):
        name = self.edit_files[0] if self.edit_files else ''
        self.asked.append((prompt, self.session_id, name))
        path = os.path.join(self.cwd, name)
        if name.endswith('.script.txt'):
            open(path, 'w', encoding='utf-8').write(' '.join(SAID))
        elif name.endswith('.publish.json'):
            a = self.answers.pop(0) if self.answers else None
            if a is None: return dict(ok=False, text='', error='high demand', session_id=None, denials=[])
            open(path, 'w', encoding='utf-8').write(a if isinstance(a, str) else json.dumps(a))
        elif name.endswith('.plan.txt'): pass              # no usable plan: the scene is made without one
        else:
            if self.stop_at == 'scene': self.stopped = True; return dict(ok=False, text='', error='stopped', session_id=None, denials=[])
            src = open(path, encoding='utf-8').read().replace('window.DURATION = 20;', 'window.DURATION = 3;')
            open(path, 'w', encoding='utf-8').write(src if self.scene_ok else 'BAD')
        self.session_id = 'author'
        return dict(ok=True, text='done', error=None, session_id='author', denials=[])
    def stop(self): self.stopped = True

def good(p, cancel=None):
    bad = open(p, encoding='utf-8').read() == 'BAD'
    return dict(ok=not bad, sheet=None, problems=['broken'] if bad else [], notes=[])

def voice(py, script, wav, words):
    shutil.copyfile(script, os.path.join(TMP, 'spoken.txt'))
    with wave.open(wav, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(struct.pack('<h', 0) * 8000 * 2)
    json.dump({'words': WORDS}, open(words, 'w'))

def job(idea, stub, profile=PROFILE, **kw):
    stages = []
    r = ai.new_video(idea, os.path.join(TMP, 'sci'), style='Explainer (science, narrated)', seconds=30, voice_py='py', voice_maker=voice,
                     task=stub, check=good, channel=profile, stage=stages.append, **kw)
    return r, stages

def meta(r):
    p = os.path.join(r['folder'], 'metadata.txt')
    return yt.parse_metadata(open(p, encoding='utf-8').read()) if os.path.isfile(p) else None

def files(r, *end): return sorted(f for f in os.listdir(r['folder']) if f.endswith(end))

ANSWER = dict(title='Why is the sky blue?', description='A hook.', tags=['sky'], short_title='Blue sky', short_description='One line.',
              arabic=[[1, 2, AR], [3, 4, AR]])
r, stages = job('Short why is the sky blue', st := Stub([ANSWER]))
name = 'why_is_the_sky_blue'
check('C4 the job: metadata.txt written, both Arabic files named for the video', r['ok'] and r['publish'] == 'written'
      and files(r, '.ar.srt') and len(files(r, '.ar.srt')) == 2 and meta(r)['full']['title'] == 'Why is the sky blue?', (r.get('publish'), files(r, '.ar.srt')))
srts = files(r, '.ar.srt')
check('C4 the names Seekframe copies next to the render (no Short marker)', sorted(srts) == sorted(os.path.basename(p) for p in __import__('scene_paths').channel_files(r['scene']) if p.endswith('.srt')), srts)
check('C4 video and Short get the same subtitles', len({open(os.path.join(r['folder'], f), encoding='utf-8').read() for f in srts}) == 1)
check('C4 the closing line is in the request and is the last thing said', 'Stay curious.' in st.asked[0][0]
      and open(os.path.join(TMP, 'spoken.txt'), encoding='utf-8').read().rstrip().endswith('Stay curious.'))
text_job = st.asked[-1]
check('C4 the text job: a fresh context, one JSON file, the numbered cues', text_job[1] is None and text_job[2].endswith('.publish.json')
      and 'Why is it blue?' in text_job[0] and st.session_id == 'author' and st.edit_files == [os.path.basename(r['scene'])], (text_job[1:], st.session_id))
check('C4 the cues carry their times, for the chapters', '1. [0:00] Why is it blue?' in text_job[0])
check('C4 the answer file is removed; the step is reported last', not files(r, '.publish.json') and stages[-1] == 'text', (files(r, '.json'), stages))

r, _ = job('rain', st := Stub([dict(ANSWER, arabic=[[1, 1, AR]]), ANSWER]))
check('C5 a bad cue map is asked again, then used', r['publish'] == 'written' and len(files(r, '.ar.srt')) == 2
      and 'not usable' in st.asked[-1][0], (r['publish'], st.asked[-1][0][:80]))
r, _ = job('snow', Stub([dict(ANSWER, arabic=[[1, 1, AR]])] * 2))
check('C5 twice bad: the texts stay, no subtitles, said so', r['ok'] and r['publish'] == 'no subtitles' and not files(r, '.ar.srt')
      and meta(r)['full']['title'], r['publish'])
r, _ = job('wind', Stub([]))
check('C6 the text job fails: the video is fine and still belongs to the channel', r['ok'] and r['publish'] == 'failed'
      and meta(r)['full']['channel'] == 'My Science' and not meta(r)['full']['title'], (r['ok'], r.get('publish')))
r, _ = job('fog', Stub(scene_ok=False), rounds=1)
check('C6 the scene fails: CHANNEL is there, no text job', not r['ok'] and 'publish' not in r and meta(r)['short']['channel'] == 'My Science')
r, _ = job('hail', st := Stub(stop_at='scene'))
check('C6 stopped: CHANNEL is there', not r['ok'] and meta(r)['full']['channel'] == 'My Science' and not [a for a in st.asked if a[2].endswith('.json')])
r, stages = job('dew', st := Stub(), profile=None)
check('C6 no channel: as before (no metadata.txt, no extra job, no closing line)', r['ok'] and 'publish' not in r and meta(r) is None
      and len(st.asked) == 2 and stages == ['script', 'voice', 'scene'] and 'The LAST sentence of the narration' not in st.asked[0][0], (stages, len(st.asked)))
# AI... > Write YouTube text after a failed text step: the channel stays
class Writer(Stub):
    def ask(self, prompt):
        open(os.path.join(self.cwd, self.edit_files[0]), 'w', encoding='utf-8').write('TITLE: Again\nDESCRIPTION:\nText\nTAGS: a\n=== SHORT ===\nTITLE: S')
        return dict(ok=True, text='done', error=None, session_id='w', denials=[])
r, _ = job('frost', Stub([]))
mp4 = os.path.join(r['folder'], 'frost.mp4'); open(mp4, 'wb').write(b'x')
wm = ai.write_metadata(mp4, replace=True, task=Writer())
check('C6 writing the YouTube text again keeps the channel', wm['ok'] and meta(r)['full']['channel'] == 'My Science' and meta(r)['full']['title'] == 'Again'
      and meta(r)['short']['category'] == '27', (wm.get('error'), meta(r)))
r, _ = job('mist', st := Stub([ANSWER]), profile=dict(PROFILE, arabic=False, ending=''))
check('C6 a channel without Arabic subtitles: none written or asked for', r['publish'] == 'written' and not files(r, '.ar.srt')
      and '"arabic"' not in st.asked[-1][0] and '[0:00]' in st.asked[-1][0], r['publish'])

# C7 the episode column follows the profile
import scene_paths as sp
with_ar, without = sp.episode_check(r['scene']), sp.episode_check(r['scene'], arabic=False)
check('C7 Arabic files are only missing for a channel that wants them', any('.ar.srt' in x for x in with_ar['missing'])
      and not any('.ar.srt' in x for x in without['missing']), (with_ar['missing'], without['missing']))

# C8 the window, and a real Draft render into <Save to>\<channel>\<name>\
import app, no_dialogs
app.CFG = os.path.join(TMP, 'settings.json'); app.LOG = os.path.join(TMP, 'l.log'); app.LOG_DIR = os.path.join(TMP, 'logs'); app.close_log()
no_dialogs.block(app)
import dialogs
json.dump(dict(out=os.path.join(TMP, 'out'), ai=dict(dir=os.path.join(TMP, 'general'), engine='claude')), open(app.CFG, 'w'))
w = app.App(); w.withdraw(); w.check_window_off = True
try:
    w.ai_voice = 'py'; w.ai_voice_maker = voice; w.ai_check = good
    real_task = ai.Task; ai.Task = lambda cwd, files=(), **kw: Stub([ANSWER])
    dlg = w.open_new_video(); w.update()
    check('C8 no channels yet: "No channel", the general folder, Edit / Remove off', dlg.channel is None and list(dlg.channel_box['values']) == ['No channel']
          and dlg.root.get() == os.path.join(TMP, 'general') and str(dlg.channel_btns[1]['state']) == 'disabled')
    form = dlg.add_channel(); form.name.set('a/b')
    check('C8 a bad name stays in the form', form.save() is False and form.msg.cget('text') and dlg.channel is None)
    form.name.set('My Science'); form.dir.set(PROFILE['dir']); form.style.set('Explainer (science, narrated)'); form.ending.set('Stay curious.')
    form.arabic.set(True); form.ai.set(False); form.save(); w.update()
    saved = json.load(open(app.CFG, encoding='utf-8'))['ai']
    check('C8 the new channel is chosen, saved at once, and fills Style and folder', saved['channels'] == [PROFILE] and saved['channel'] == 'My Science'
          and dlg.root.get() == PROFILE['dir'] and dlg.style.get() == PROFILE['style'], saved.get('channels'))
    dlg.pick_channel(0); general = dlg.root.get(); dlg.pick_channel(1)
    check('C8 back and forth keeps each folder', general == os.path.join(TMP, 'general') and dlg.root.get() == PROFILE['dir'], general)
    dlg.idea.insert('1.0', 'How does a rainbow form?'); dlg.length.set('30 seconds')
    th = dlg.start(); th.join(60)
    for _ in range(30): w.update(); time.sleep(0.05)
    sc = os.path.join(PROFILE['dir'], 'how_does_a_rainbow_form', 'how_does_a_rainbow_form.html')
    out_text = dlg.out.get('1.0', 'end')
    check('C8 the scene is queued and the window says what was written', sc in w.files and 'YouTube text written for My Science' in out_text
          and 'Arabic subtitles are ready' in out_text, out_text[-300:])
    check('C8 the channel folder did not become the general one', w.cfg_ai.get('dir') == os.path.join(TMP, 'general'), w.cfg_ai.get('dir'))
    check('C8 the queue shows the channel as the folder', w._folder_cell(sc).startswith('My Science'), w._folder_cell(sc))
    dlg.close(); ai.Task = real_task
    again = w.open_new_video(); w.update()
    check('C8 the chosen channel is remembered', again.channel and again.channel['name'] == 'My Science' and again.root.get() == PROFILE['dir'])
    app.messagebox.askyesno = lambda *a, **k: True; again.remove_channel(); w.update()
    check('C8 removing a channel keeps its videos', again.channel is None and w.cfg_ai['channels'] == [] and os.path.isfile(sc))
    again.save_channel(channels.clean(dict(name='A', dir=PROFILE['dir']))); again.save_channel(channels.clean(dict(name='B')))
    again.pick_channel(1); again.pick_channel(2)
    check('C8 a channel without a folder uses the general one, not the last channel\'s', again.channel['name'] == 'B'
          and again.root.get() == os.path.join(TMP, 'general'), again.root.get())
    new_form = again.add_channel()
    check('C8 a new channel starts from the general folder', new_form.dir.get() == os.path.join(TMP, 'general'), new_form.dir.get())
    new_form.top.destroy(); again.close()
    opts = dict(vertical=False, format=app.FORMAT_AUTO, sound='generated', audio_file=None, capture='jpeg', folder=app.FOLDER_AUTO)
    DRAFT = rc.PRESETS['Draft (fast, 720p)']
    res = app.render_scene(sc, DRAFT, os.path.join(TMP, 'out'), dict(opts), narr=w.narr.get(sc))
    dest = os.path.join(TMP, 'out', 'My Science', 'how_does_a_rainbow_form')
    got = sorted(os.listdir(dest)) if os.path.isdir(dest) else []
    check('C9 a real render lands in <Save to>\\<channel>\\<name>\\ with the texts and both Arabic files', res['status'] == 'done'
          and {'how_does_a_rainbow_form.mp4', 'metadata.txt', 'how_does_a_rainbow_form.ar.srt', 'how_does_a_rainbow_form_shorts.ar.srt'} <= set(got), (res.get('status'), res.get('error'), got))
    check('C9 no real dialog opened', not [c for c in no_dialogs.CALLS if c.startswith('ask') and c != 'askyesno'], no_dialogs.CALLS)
finally:
    w.destroy(); app.close_log()
    shutil.rmtree(TMP, ignore_errors=True)

print(f'\n{"ALL PASS" if not fails else f"{len(fails)} FAIL: " + ", ".join(fails)}')
sys.exit(1 if fails else 0)
