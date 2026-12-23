"""3.39 per-channel output folders: CHANNEL: <name> in the metadata.txt next to the scene. Temp folders only (never scenes/).
  H1 scene_channel: read from metadata.txt next to the scene, Windows-safe, '' without it
  H2 category_folder: CHANNEL wins over Folder (Auto / a name / None); no CHANNEL = the old behaviour
  H3 output_place: the full scene and its -short scene share <channel>\\<name>\\ (name.mp4 + name_shorts.mp4)
  H4 render_scene (real renders, Draft): both videos in one folder, plus <name>_thumb_v*.jpg and metadata.txt copied
     next to them; a second render does not copy again; no CHANNEL: nothing copied, Folder/Auto as before
  H5 youtube: CHANNEL: read (the Short section takes the full one's), matched to a signed-in channel by title (case,
     spaces, signs ignored); prepare() picks it when no channel is given; an unknown one is refused with what to do
  H6 the YouTube dialog picks the channel itself, or warns that it is not signed in; MCP plan shows channel + folder;
     the queue's Folder column shows the channel
Usage: python tests/test_channel_folders.py     exit 0 = all PASS"""
import json, os, shutil, sys, tempfile, time
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(0, os.path.join(ROOT, 'tools'))
try: sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception: pass
os.environ['SHADOW_LANG'] = 'en'
import render_core as rc, scene_paths as sp, youtube as yt
import releases   # 3.59
releases.refresh_channel = lambda *a, **k: []   # the dialog's reading: no network in this test

fails = []
def check(name, ok, info=''):
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f'  ({info})' if info and not ok else ''))
    if not ok: fails.append(name)

TMP = tempfile.mkdtemp(prefix='shadow_channel_')
FIX = os.path.join(ROOT, 'tests', 'fixtures', 'webgl_min.html')
yt.CLIENT_FILE = os.path.join(TMP, 'client.json'); yt.TOKENS_FILE = os.path.join(TMP, 'tokens.json')   # never the real sign-ins
os.environ.update(SHADOW_UPLOADS=os.path.join(TMP, 'uploads.json'), SHADOW_SCHEDULE=os.path.join(TMP, 'schedule.json'),   # 3.59: nor the
                  SHADOW_LOG=os.path.join(TMP, 'shadow.log'))   # owner's upload record or log
META = 'CHANNEL: Bright Questions\n=== FULL ===\nTITLE: Why is the sea salty?\nAI: yes\n=== SHORT ===\nTITLE: Salty sea #shorts\n'
try:
    ep = os.path.join(TMP, 'episodes', 'salty'); os.makedirs(ep)
    full, short = os.path.join(ep, 'salty.html'), os.path.join(ep, 'salty-short.html')
    for p in (full, short): shutil.copyfile(FIX, p)
    for i in (1, 2, 3): open(os.path.join(ep, f'salty_thumb_v{i}.jpg'), 'wb').write(b'\xff\xd8thumb%d' % i)
    open(os.path.join(ep, 'other_thumb_v1.jpg'), 'wb').write(b'x')
    open(os.path.join(ep, 'metadata.txt'), 'w', encoding='utf-8').write(META)
    for n, txt in (('salty.ar.srt', 'مرحبا'), ('salty_shorts.ar.srt', 'قصير')):   # 3.40 Arabic captions of the video and the Short
        open(os.path.join(ep, n), 'w', encoding='utf-8').write(f'1\n00:00:00,000 --> 00:00:01,000\n{txt}\n')
    # H1
    check('H1 CHANNEL: read from metadata.txt next to the scene (also for the -short scene)', sp.scene_channel(full) == 'Bright Questions' == sp.scene_channel(short))
    odd = os.path.join(TMP, 'odd'); os.makedirs(odd); open(os.path.join(odd, 'a.html'), 'w').close()
    for text, want in (('CHANNEL: Moon: Shift/Music?', 'Moon Shift Music'), ('channel:  "CON" ', '_CON'), ('CHANNEL: ..', ''), ('TITLE: x', '')):
        open(os.path.join(odd, 'metadata.txt'), 'w').write(text + '\n')
        check(f'H1 Windows-safe name: {text!r} -> {want!r}', sp.scene_channel(os.path.join(odd, 'a.html')) == want, sp.scene_channel(os.path.join(odd, 'a.html')))
    os.remove(os.path.join(odd, 'metadata.txt'))
    check('H1 no metadata.txt -> no channel', sp.scene_channel(os.path.join(odd, 'a.html')) == '')
    # H2
    check('H2 CHANNEL wins over Folder Auto / a folder name / None', all(sp.category_folder(full, c) == 'Bright Questions'
          for c in (sp.FOLDER_AUTO, 'Video', sp.FOLDER_NONE, None)))
    check('H2 without CHANNEL: Folder works as before', sp.category_folder(os.path.join(odd, 'a.html'), sp.FOLDER_AUTO) == 'Video'
          and sp.category_folder(os.path.join(odd, 'a.html'), sp.FOLDER_NONE) == '')
    # H3
    m = sp.category_folder(full, sp.FOLDER_AUTO)
    check('H3 the video and its Short share <channel>\\<name>', sp.output_place(full, False, m) == (os.path.join('Bright Questions', 'salty'), 'salty')
          and sp.output_place(short, True, m) == (os.path.join('Bright Questions', 'salty'), 'salty_shorts'), (sp.output_place(full, False, m), sp.output_place(short, True, m)))
    check('H3 channel_files: only this episode\'s thumbnails + metadata.txt', [os.path.basename(p) for p in sp.channel_files(short)]
          == ['salty_thumb_v1.jpg', 'salty_thumb_v2.jpg', 'salty_thumb_v3.jpg', 'salty.ar.srt', 'salty_shorts.ar.srt', 'metadata.txt'], sp.channel_files(short))
    # H4 real renders
    import app, no_dialogs
    app.LOG = os.path.join(TMP, 'l.log'); app.close_log(); no_dialogs.block(app)
    out = os.path.join(TMP, 'out'); DRAFT = rc.PRESETS['Draft (fast, 720p)']
    opts = dict(vertical=False, format=app.FORMAT_AUTO, sound='none', audio_file=None, capture='jpeg', folder=app.FOLDER_AUTO)
    r1 = app.render_scene(full, DRAFT, out, dict(opts)); r2 = app.render_scene(short, DRAFT, out, dict(opts))
    d = os.path.join(out, 'Bright Questions', 'salty')
    have = sorted(os.listdir(d)) if os.path.isdir(d) else []
    check('H4 both renders done, into <Save to>\\Bright Questions\\salty', r1['status'] == r2['status'] == 'done'
          and r1['mp4'] == os.path.join(d, 'salty.mp4') and r2['mp4'] == os.path.join(d, 'salty_shorts.mp4'), (r1['error'], r2['error'], r1['mp4'], r2['mp4']))
    check('H4 one folder: video + Short + 3 thumbnails + both Arabic .srt + metadata.txt', {'salty.mp4', 'salty_shorts.mp4', 'salty_thumb_v1.jpg',
          'salty_thumb_v2.jpg', 'salty_thumb_v3.jpg', 'salty.ar.srt', 'salty_shorts.ar.srt', 'metadata.txt'} <= set(have) and 'other_thumb_v1.jpg' not in have, have)
    check('H4 copied files are the originals (byte for byte); the second render copies nothing again', open(os.path.join(d, 'salty_thumb_v2.jpg'), 'rb').read() == b'\xff\xd8thumb2'
          and len(r1.get('copied') or []) == 6 and not r2.get('copied'), (r1.get('copied'), r2.get('copied')))
    plain = os.path.join(TMP, 'plain'); os.makedirs(plain); pf = os.path.join(plain, 'plain.html'); shutil.copyfile(FIX, pf)
    open(os.path.join(plain, 'plain_thumb_v1.jpg'), 'wb').write(b'x')
    r3 = app.render_scene(pf, DRAFT, out, dict(opts))
    check('H4 no CHANNEL: Folder/Auto as before (Video\\plain), nothing copied', r3['status'] == 'done' and r3['mp4'] == os.path.join(out, 'Video', 'plain', 'plain.mp4')
          and not r3.get('copied') and sorted(os.listdir(os.path.dirname(r3['mp4']))) == ['plain.mp4', 'plain.qc.txt'], (r3['mp4'], os.listdir(os.path.dirname(r3['mp4'])) if r3['mp4'] else None))
    # H5 youtube
    pm = yt.parse_metadata(META)
    check('H5 CHANNEL: read; the Short section takes the full one\'s', pm['full']['channel'] == 'Bright Questions' and pm['short']['channel'] == 'Bright Questions', pm)
    yt.save_tokens({'UC_bq': dict(title='Bright Questions', refresh_token='R1', scopes=list(yt.SCOPES)),
                    'UC_moon': dict(title='Moon Shift Music', refresh_token='R2', scopes=list(yt.SCOPES))})
    check('H5 channel_match: case, spaces and signs ignored; a unique part matches; unknown -> None',
          yt.channel_match('bright-questions')['id'] == 'UC_bq' and yt.channel_match('Moon Shift')['id'] == 'UC_moon'
          and yt.channel_match('Waddle Club') is None and yt.channel_match('') is None)
    ch, body, img, notes, ex = yt.prepare(r2['mp4'], None, None, thumbnail=False)
    check('H5 prepare: no channel given -> CHANNEL: from the metadata.txt next to the Short; its Short title', ch['id'] == 'UC_bq'
          and body['snippet']['title'] == 'Salty sea #shorts' and any('CHANNEL' in n for n in notes), (ch, body['snippet']['title'], notes))
    check('H5 (3.40) the copied Arabic captions are what the upload of each video sends', ex['captions_ar'] == os.path.join(d, 'salty_shorts.ar.srt')
          and yt.prepare(r1['mp4'], None, None, thumbnail=False)[4]['captions_ar'] == os.path.join(d, 'salty.ar.srt'), ex)
    check('H5 prepare: a channel chosen by hand wins', yt.prepare(r2['mp4'], 'Moon Shift Music', None, thumbnail=False)[0]['id'] == 'UC_moon')
    try: yt.prepare(r2['mp4'], None, dict(title='x', channel='Waddle Club')); check('H5 unknown CHANNEL refused', False)
    except yt.YouTubeError as e: check('H5 unknown CHANNEL refused, saying to sign in and naming the signed-in ones', 'no signed-in channel' in str(e) and 'Sign in' in str(e) and 'Bright Questions' in str(e), e)
    import mcp_server as ms
    pv = ms.upload_settings(r1['mp4'])['view']
    check('H5 shadow_upload_preview picks the channel from CHANNEL:', pv['channel'] == 'Bright Questions', pv)
    try: ms.upload_settings(r1['mp4'], meta=os.path.join(odd, 'none.txt')); bad = False
    except ValueError: bad = True
    check('H5 (setup) a missing meta file is still refused', bad)
    # H6 window + plan
    pr = ms.plan_scene(full, app.FORMAT_AUTO, 'none', folder_choice=app.FOLDER_AUTO)
    check('H6 MCP plan shows the channel and its folder', pr['channel'] == 'Bright Questions' and pr['folder'] == os.path.join('Bright Questions', 'salty'), pr)
    saved = {}; app.save_cfg = lambda dd: saved.update(dd); app.load_cfg = lambda: {}
    app.App.start_update_check = lambda *a, **k: None
    w = app.App()
    try:
        w.update()
        for f in (full, pf): w._add(f)
        w.refresh_audio(); w.update()
        cells = [w.tree.set(w.rows[f], 'folder') for f in (full, pf)]
        check('H6 queue Folder column: the channel, else the Folder/Auto category', cells == ['Bright Questions', 'Video'], cells)
        dlg = app.YouTubeDialog(w, [(r1['mp4'], full), (r2['mp4'], short)]); w.update()
        check('H6 YouTube dialog picks the channel from CHANNEL:', dlg.channel.get() == 'Bright Questions', dlg.channel.get())
        dlg.top.destroy()
        yt.save_tokens({'UC_moon': dict(title='Moon Shift Music', refresh_token='R2', scopes=list(yt.SCOPES))})
        dlg = app.YouTubeDialog(w, [(r1['mp4'], full)]); w.update()
        check('H6 not signed in: the dialog warns and picks nothing', dlg.channel.get() == '' and 'not signed in' in dlg.msg.cget('text'), (dlg.channel.get(), dlg.msg.cget('text')))
        dlg.top.destroy()
        check('H6 no real dialog opened', not [c for c in no_dialogs.CALLS if c.startswith('ask')], no_dialogs.CALLS)
        # H7 (3.47) Episode check column in queue (temp folders only)
        ec_ok = sp.episode_check(full)
        check('H7 complete episode with CHANNEL: -> complete, no missing files', ec_ok and ec_ok['complete'] and ec_ok['missing'] == [], ec_ok)
        check('H7 scene without CHANNEL: -> None (shows nothing)', sp.episode_check(pf) is None)
        # incomplete episode: missing TITLE, 2 thumbs, both .ar.srt
        inc_d = os.path.join(TMP, 'episodes', 'inc'); os.makedirs(inc_d)
        inc = os.path.join(inc_d, 'inc.html'); shutil.copyfile(FIX, inc)
        open(os.path.join(inc_d, 'metadata.txt'), 'w', encoding='utf-8').write('CHANNEL: Bright Questions\n')
        open(os.path.join(inc_d, 'inc_thumb_v1.jpg'), 'wb').write(b'\xff\xd8a')
        ec_inc = sp.episode_check(inc)
        check('H7 incomplete episode reports TITLE, thumbs (1/3), and both .ar.srt',
              ec_inc and not ec_inc['complete']
              and 'metadata.txt (TITLE)' in ec_inc['missing']
              and any('inc_thumb_v*.jpg (1/3)' == m for m in ec_inc['missing'])
              and 'inc.ar.srt' in ec_inc['missing'] and 'inc_shorts.ar.srt' in ec_inc['missing'], ec_inc)
        # song episode (Moon Shift / Music): needs no subtitles
        song_d = os.path.join(TMP, 'episodes', 'song'); os.makedirs(song_d)
        song_f = os.path.join(song_d, 'night.html'); shutil.copyfile(FIX, song_f)
        open(os.path.join(song_d, 'metadata.txt'), 'w', encoding='utf-8').write('CHANNEL: Moon Shift Music\nTITLE: Night Drive\n')
        for n in ('night_thumb_v1.jpg', 'short_night_thumb_v1.jpg'): open(os.path.join(song_d, n), 'wb').write(b'\xff\xd8s')   # 3.48: a song has 2
        ec_song = sp.episode_check(song_f)
        check('H7 song episode (Moon Shift / Music) needs no subtitles -> Complete',
              ec_song and ec_song['is_song'] and ec_song['complete'] and ec_song['missing'] == [], ec_song)
        # queue column values (index 7, last in values) + clicking the cell lists missing files
        for f_ in (inc, song_f): w._add(f_)
        w.show_queue_view('reel', save=False)
        w.refresh_audio(); w.update()
        ep_vals = [w.tree.item(w.rows[f_], 'values')[7] for f_ in (full, pf, inc, song_f)]
        check('H7 queue Episode column (index 7): Complete / blank / Missing (4) / Complete',
              ep_vals == ['Complete', '', 'Missing (4)', 'Complete'], ep_vals)
        bb = w.tree.bbox(w.rows[inc], 'episode')
        class _Ev: pass
        if bb:
            e = _Ev(); e.x = bb[0] + bb[2] // 2; e.y = bb[1] + bb[3] // 2
            w._on_tree_click(e); w.update()
        else:
            w.show_episode_missing(inc); w.update()
        ew = w._ep_win
        etxt = ew._ep_text.get('1.0', 'end').strip() if ew and ew.winfo_exists() else ''
        check('H7 clicking Episode cell opens non-blocking window listing missing files',
              ew is not None and ew.winfo_exists() and 'metadata.txt (TITLE)' in etxt
              and 'inc_thumb_v*.jpg (1/3)' in etxt and 'inc.ar.srt' in etxt and 'inc_shorts.ar.srt' in etxt, etxt)
        if ew and ew.winfo_exists(): ew.destroy()
        # incomplete episode never blocks rendering
        r_inc = app.render_scene(inc, DRAFT, out, dict(opts))
        check('H7 incomplete episode still renders (never blocks)', r_inc['status'] == 'done', r_inc['error'])
    finally:
        w.destroy()
finally:
    try:
        import app as _a; _a.close_log()
    except Exception: pass
    shutil.rmtree(TMP, ignore_errors=True)
print('ALL PASS' if not fails else f'{len(fails)} FAIL: {fails}')
sys.exit(1 if fails else 0)
