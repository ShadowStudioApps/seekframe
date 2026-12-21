"""The 3.28 window layout: sidebar + pages (Queue / Settings / About). No real dialog opens (no_dialogs).
  S1 the window opens on the Queue page; the old widgets are all there (tree, Render, status, update button, setup bar)
  S2 show_page switches pages and marks the sidebar row; Settings holds the options, the setup and the language
  S3 the menu button hides / shows the sidebar and the choice is saved (setting 'sidebar'); a saved False starts it hidden
  S4 sidebar rows run their actions (Assistant toggles the panel and is marked while open)
  S5 About shows the version and the links point to the app's GitHub home
  S6 the render options are on the Queue page (3.30); Save to / Folder in Settings
  S11 (3.31) a new version shows a bar + one Windows notification per version; S12 storage places (This PC, clouds, NAS)
  S8 (3.32) AI connections (a row per AI app, tick = connect, notifications) and the AI for the AI jobs; S9 Check access for local / NAS / cloud folders; S10 AI account (subscription default, own API key
     encrypted with DPAPI, asks before paid use, passed to Claude Code only in that mode)
Usage: python tests/test_sidebar.py     exit 0 = all PASS"""
import os, shutil, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.dirname(__file__))
try: sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception: pass
os.environ['SHADOW_LANG'] = 'en'   # 3.20: the tests read the English texts
import app, no_dialogs, updater, render_core as rc

fails = []
def check(name, ok, info=''):
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f'  ({info})' if info and not ok else ''))
    if not ok: fails.append(name)

TMP = tempfile.mkdtemp(prefix='shadow_sidebar_'); app.LOG = os.path.join(TMP, 'l.log'); app.close_log()
no_dialogs.block(app)
saved = {}; app.save_cfg = lambda d: saved.update(d)
app.load_cfg = lambda: {}   # never the owner's own settings (his AI choice, theme, ...)
app.App.start_update_check = lambda *a, **k: None
w = app.App()
try:
    w.update()
    check('S1 opens on the Queue page', w.page == 'queue' and w.page_title.cget('text') == 'Queue')
    check('S1 the old widgets are all still there', all(hasattr(w, n) for n in ('tree', 'go', 'stop', 'stop_cur', 'status', 'bar', 'eta_lbl', 'yt_btn',
          'check_btn', 'narr_btn', 'update_btn', 'selftest_btn', 'env_lbls', 'folder_box', 'lang_box', 'theme_btn', 'ai_btn', 'proj_btn')))
    check('S1 Check for updates lives on the About page only (3.31: not in the sidebar)', w.update_btn.winfo_manager() == 'pack'
          and str(w.update_btn).startswith(str(w.pages['about'])) and not [c for c in w.side.winfo_children() if c.winfo_class() == 'TButton'])
    w.show_page('settings'); w.update()
    check('S2 Settings page shown, row marked', w.page == 'settings' and w.page_title.cget('text') == 'Settings'
          and w._nav_selected('settings') and not w._nav_selected('queue'))
    inside = lambda wid, page: str(wid).startswith(str(w.pages[page]))
    check('S2 Settings holds the options, the setup and the language', inside(w.folder_box, 'settings') and inside(w.selftest_btn, 'settings')
          and inside(w.lang_box, 'settings') and inside(w.go, 'queue') and inside(w.tree, 'queue'))
    w.show_page('nonsense'); check('S2 an unknown page is ignored', w.page == 'settings')
    w.toggle_sidebar(); w.update()
    check('S3 the menu button hides the sidebar and saves it', not w.side.winfo_manager() and saved.get('sidebar') is False)
    w.toggle_sidebar(); w.update()
    check('S3 and shows it again, left of the pages', w.side.winfo_manager() == 'pack' and saved.get('sidebar') is True
          and w.pack_slaves().index(w.side) < w.pack_slaves().index(w.body))
    import time as _t
    t0 = _t.perf_counter()
    for i in range(30): w.show_page(('settings', 'about', 'queue')[i % 3]); w.update()
    ms = (_t.perf_counter() - t0) * 1000 / 30
    check('S7 switching pages stays under 150 ms on average (3.30 measured ~95 ms; the theme draws every widget on show)', ms < 150, f'{ms:.1f} ms')
    called = []
    real = w.toggle_assistant
    w.geometry('+0+0'); w.update()
    need = w.winfo_reqwidth() + w.ai_frame.winfo_reqwidth() + 14; scr = w.winfo_screenwidth() - 8
    w.geometry(f'{min(scr, max(need + 40, w.winfo_reqwidth()))}x900'); w.update(); w0 = w.winfo_width()
    w.nav['assistant'].invoke(); w.update()
    check('S4 opening the Assistant in a wide enough window does not resize it (3.31: no squeezed table)',
          w.winfo_width() == w0 if w0 >= need else w.winfo_width() <= w.winfo_screenwidth(), f'{w0} -> {w.winfo_width()} (needs {need}, screen {scr + 8})')
    check('S4 the Assistant row opens the panel and is marked', w.ai_open and w._nav_selected('assistant') and w.ai_frame.winfo_manager() == 'pack')
    w.nav['assistant'].invoke(); w.update()
    check('S4 and closes it again, same window width', not w.ai_open and not w._nav_selected('assistant') and w.winfo_width() == w0, w.winfo_width())
    w.geometry(f'{w.winfo_reqwidth()}x900'); w.update(); n0 = w.winfo_width()
    w.toggle_assistant(); w.update()
    fits = need <= scr
    check('S4 a narrow window grows once to fit the panel (pages keep their width when the screen is wide enough), never past the screen',
          w.winfo_width() > n0 and w.winfo_width() <= w.winfo_screenwidth() and (not fits or w.body.winfo_width() >= w.body.winfo_reqwidth() - 2),
          f'{n0} -> {w.winfo_width()}, body {w.body.winfo_width()}/{w.body.winfo_reqwidth()}, screen {scr + 8}')
    w.toggle_assistant(); w.update()
    check('S4 and gives the room back on close', abs(w.winfo_width() - n0) <= 2, f'{n0} -> {w.winfo_width()}')
    w.nav['queue'].invoke(); w.update(); check('S4 the Queue row opens the Queue page', w.page == 'queue')
    w.show_page('about'); w.update()
    texts = []
    def walk(x):
        try: texts.append(str(x.cget('text')))
        except Exception: pass
        for c in x.winfo_children(): walk(c)
    walk(w.pages['about'])
    check('S5 About shows the name, version and studio', 'Seekframe' in texts and f'Version {rc.VERSION}' in texts and 'by Shadow Studio' in texts, texts[:8])
    check('S5 the links are there', all(t in texts for t in ('GitHub page', 'User guide', "What's new", 'Report a problem', 'Privacy policy', 'Shadow Studio')))
    opened = []; app.webbrowser.open = lambda u: opened.append(u)
    for b in w.pages['about'].winfo_children()[0].winfo_children():
        for c in b.winfo_children():
            if getattr(c, 'cget', None) and c.winfo_class() == 'TButton' and c.cget('text') == 'GitHub page': c.invoke()
    check('S5 GitHub page opens the app home', opened == [f'https://github.com/{updater.REPO}'], opened)
    opened.clear(); w.studio_lbl.event_generate('<Button-1>'); w.update()
    check('S5 the Shadow Studio mark sits at the bottom of the sidebar and opens the studio page', w.studio_logo is not None
          and w.studio_box.winfo_manager() == 'pack' and opened == ['https://github.com/' + updater.REPO.split('/')[0]], opened)
    # S6 (3.30): the render options are on the Queue page again
    combos = [c for c in w.pages['queue'].winfo_children() if c.winfo_class() == 'TLabelframe' and c.cget('text') == 'Options']
    names = [x.cget('text') for x in combos[0].winfo_children() if x.winfo_class() == 'TLabel'] if combos else []
    check('S6 Quality, Format, Sound, Capture and Blender are on the Queue page', combos and all(n in names for n in ('Quality', 'Format', 'Sound', 'Capture', 'Blender')), names)
    check('S6 Save to and Folder stay in Settings', str(w.folder_box).startswith(str(w.pages['settings'])))
    # S11 (3.31) a new version: a bar under the header + one Windows notification per version
    toasts = []; real_notify = app.notify; app.notify = lambda *a, **k: toasts.append(a)
    try:
        check('S11 no update bar without an update', not w.update_bar.winfo_manager())
        rel = dict(version='99.0', notes='x', page='https://example.invalid/r')
        w.show_update(rel); w.update()
        check('S11 the update bar shows the new version', w.update_bar.winfo_manager() == 'pack' and '99.0' in w.update_lbl.cget('text'))
        check('S11 a Windows notification once, remembered in settings', len(toasts) == 1 and saved.get('update_seen') == '99.0', (toasts, saved.get('update_seen')))
        w.hide_update_bar(); w.show_update(rel); w.update()
        check('S11 the same version again: bar back, no second notification', w.update_bar.winfo_manager() == 'pack' and len(toasts) == 1)
        w.hide_update_bar(); w.update(); check('S11 Later hides the bar', not w.update_bar.winfo_manager())
        check('S11 the About button says Update to v99.0', w.update_btn.cget('text') == 'Update to v99.0')
    finally:
        app.notify = real_notify; w.update_rel = None
    # S12 storage places: This PC + NAS (3.34: no cloud-app buttons)
    home = os.path.join(TMP, 'home'); os.makedirs(os.path.join(home, 'Dropbox')); os.makedirs(os.path.join(home, 'Box'))
    pl = app.storage_places({'USERPROFILE': home})
    names = [l for l, _ in pl]
    check('S12 only This PC (the Videos folder), no cloud-app buttons', pl == [('This PC', os.path.join(home, 'Videos'))], pl)
    check('S12 the Settings page has This PC + NAS + Check access', [b.cget('text') for b in w.cloud_btns] == ['This PC', 'Network drive (NAS)...']
          and w.storage_btn.winfo_manager() == 'grid')
    picked = os.path.join(TMP, 'nas share'); os.makedirs(picked)
    r = w.use_storage('nas', pick=lambda **k: picked)
    check('S12 NAS asks for the folder and uses it as is', w.out_dir.get() == os.path.normpath(picked) and r and r['ok'], (w.out_dir.get(), r))
    check('S12 a cloud app not found: Cancel changes nothing', w.use_storage(None, 'Google Drive', pick=lambda **k: '') is None and w.out_dir.get() == os.path.normpath(picked))
    w.use_storage(os.path.join(home, 'Dropbox')); check('S12 a found cloud saves in the Seekframe folder of the cloud', w.out_dir.get() == os.path.join(home, 'Dropbox', 'Seekframe'))
    # S8 (3.32) AI connections: a row per AI app on this PC, tick = connected, a notification when one connects / starts using it
    toasts = []; T = lambda *a, **k: toasts.append(a)
    mk = lambda key, inst, conn, use: dict(key=key, name=app.ai_clients.BY_KEY[key].name, installed=inst, connected=conn, using=use)
    w._using_prev = None
    st = [mk('claude_code', True, True, 2), mk('claude_desktop', True, False, 0), mk('cursor', False, False, 0), mk('vscode', False, False, 0),
          mk('windsurf', False, False, 0), mk('gemini', True, False, 0), mk('codex', True, False, 0)]
    w.show_mcp(st, toast=T); w.update()
    r = w.cli_rows
    check('S8 Claude Code: ticked, green, "In use now (2)"', r['claude_code']['var'].get() and str(r['claude_code']['dot'].cget('foreground')) == '#3fb950'
          and r['claude_code']['st'].cget('text') == 'In use now (2)')
    check('S8 Claude Desktop / Gemini / Codex shown, not ticked', all(r[k]['cb'].winfo_manager() == 'grid' and not r[k]['var'].get() for k in ('claude_desktop', 'gemini', 'codex')))
    check('S8 apps not on this PC (3.43): hidden behind "Show more" by default',
          not r['cursor']['cb'].winfo_manager() and not r['cursor']['inst'].winfo_manager()
          and w.cli_more_btn.winfo_manager() == 'pack' and 'Show more' in w.cli_more_btn.cget('text'))
    w.toggle_cli_more(); w.update()
    check('S8 clicking "Show more" reveals not-installed apps with tick box off, "Not installed" + Copy install command',
          r['cursor']['cb'].winfo_manager() == 'grid' and r['cursor']['cb'].instate(['disabled']) and r['cursor']['st'].cget('text') == 'Not installed'
          and r['cursor']['inst'].winfo_manager() == 'grid' and not r['claude_code']['inst'].winfo_manager()
          and w.cli_more_btn.cget('text') == 'Show less')
    clip = []; w.clipboard_clear = lambda: clip.clear(); w.clipboard_append = lambda x: clip.append(x)   # never the owner's real clipboard
    cmd = w.copy_install('cursor'); w.update()
    check('S8 Copy install command puts the winget command on the clipboard and says what to do', cmd == 'winget install -e --id Anysphere.Cursor'
          and clip == [cmd] and cmd in r['cursor']['st'].cget('text'))
    w.show_mcp(st, toast=T); check('S8 a re-check keeps the "copied" hint', cmd in r['cursor']['st'].cget('text'))
    check('S8 no notification on the first check', toasts == [])
    st[1] = mk('claude_desktop', True, True, 1); w.show_mcp(st, toast=T); w.update()
    check('S8 an app that starts using Seekframe: one notification', len(toasts) == 1 and 'Claude Desktop is now using Seekframe.' in toasts[0], toasts)
    w.show_mcp(st, toast=T); check('S8 still in use: no second notification', len(toasts) == 1)
    home = os.path.join(TMP, 'aihome')
    r['cursor']['var'].set(True); w.on_client('cursor', wait=True, toast=T, home=home); w.update()
    w.update(); import time as _t; _t.sleep(0.3); w.update()
    cfg = os.path.join(home, '.cursor', 'mcp.json')
    check('S8 ticking an app writes its config and notifies', os.path.isfile(cfg) and 'shadow' in open(cfg).read() and r['cursor']['var'].get()
          and any('Cursor can use Seekframe now' in x[1] for x in toasts), (os.path.isfile(cfg), toasts))
    r['cursor']['var'].set(False); w.on_client('cursor', wait=True, toast=T, home=home); w.update(); _t.sleep(0.3); w.update()
    check('S8 un-ticking removes it again', 'shadow' not in open(cfg).read() and not r['cursor']['var'].get())
    # which AI does Seekframe's own AI buttons
    check('S8 Claude Code does the AI jobs by default', w.engine.get() == 'claude' and app.ai_tasks.ENGINE == 'claude', (w.engine.get(), app.ai_tasks.ENGINE, w.cfg_ai))
    n0 = len(toasts)
    w.engine.set('gemini'); ok = w.on_engine(ready=lambda c: (False, 'not signed in'), toast=T)
    check('S8 an AI that is not ready is refused, the choice stays', ok is False and w.engine.get() == 'claude' and app.ai_tasks.ENGINE == 'claude'
          and 'not signed in' in w.engine_lbl.cget('text') and len(toasts) == n0)
    try:
        w.engine.set('gemini'); ok = w.on_engine(ready=lambda c: (True, 'ok'), toast=T)
        check('S8 switching to Gemini: saved, used by the AI jobs, notified', ok and app.ai_tasks.ENGINE == 'gemini' and saved['ai'].get('engine') == 'gemini'
              and len(toasts) == n0 + 1 and 'Gemini CLI' in toasts[-1][1] and 'Gemini CLI' in w.engine_lbl.cget('text'))
    finally:
        w.engine.set('claude'); w.on_engine(ready=lambda c: (True, 'ok'), toast=T)
    # S9 storage: a folder that works, one that cannot be written
    ok = app.storage_check(os.path.join(TMP, 'videos out'))
    check('S9 Check access: a writable folder is OK with free space', ok['ok'] and ok['kind'] == 'local' and ok['free_gb'] > 0, ok)
    bad = app.storage_check(os.path.join(TMP, 'file.txt', 'sub')) if open(os.path.join(TMP, 'file.txt'), 'w').close() is None else None
    check('S9 a path that cannot be a folder is reported, never raised', bad and not bad['ok'] and bad['message'], bad)
    check('S9 a server-share address (two backslashes) is a network drive', app.storage_kind('\\\\NAS\\Videos') == 'network')
    # S10 AI account: subscription by default, the API key asks first, the key is stored encrypted and passed to Claude Code
    import assistant
    real_key = assistant.KEY_FILE; assistant.KEY_FILE = os.path.join(TMP, 'key.bin')   # never the user's real key file
    try:
        check('S10 subscription is the default', w.ai_auth.get() == 'subscription' and assistant.AUTH_MODE == 'subscription')
        w.ai_auth.set('api_key'); w.on_ai_auth(ask=lambda *a: False)
        check('S10 saying No to the cost question keeps the subscription', w.ai_auth.get() == 'subscription' and assistant.AUTH_MODE == 'subscription')
        w.key_var.set('not a key'); check('S10 a wrong key is refused', w.save_key(ask=lambda *a: False) is False and not os.path.exists(assistant.KEY_FILE))
        key = 'sk-ant-api03-' + 'k' * 40 + 'WXYZ'; w.key_var.set(key)
        check('S10 a key is saved encrypted and cleared from the screen', w.save_key(ask=lambda *a: False) and w.key_var.get() == ''
              and key.encode() not in open(assistant.KEY_FILE, 'rb').read() and assistant.load_api_key() == key)
        w.ai_auth.set('api_key'); w.on_ai_auth(ask=lambda *a: True)
        env = assistant.clean_env({'PATH': 'x', 'CLAUDE_CODE_USE_BEDROCK': '1'})
        ok_, msg = assistant.check_ready('claude')
        check('S10 API key mode: Claude Code gets the key, cloud switches still removed', env.get('ANTHROPIC_API_KEY') == key
              and 'CLAUDE_CODE_USE_BEDROCK' not in env and ok_ and 'WXYZ' in msg and key not in msg, msg)
        check('S10 the screen shows only a hint of the key', 'WXYZ' in w.key_lbl.cget('text') and key not in w.key_lbl.cget('text'))
        w.remove_key()
        check('S10 Remove key: file gone, back to the subscription, no key passed', not os.path.exists(assistant.KEY_FILE)
              and assistant.AUTH_MODE == 'subscription' and 'ANTHROPIC_API_KEY' not in assistant.clean_env({'ANTHROPIC_API_KEY': 'sk-ant-x'}))
        # S10 (3.34) the sign-in row follows the AI chosen above: Gemini gets its own account / API key choice
        real_gk = app.ai_tasks.GEMINI_KEY_FILE; app.ai_tasks.GEMINI_KEY_FILE = os.path.join(TMP, 'gkey.bin')
        try:
            w.engine.set('gemini'); w.on_engine(ready=lambda c: (True, 'ok'), toast=lambda *a: None)
            check('S10 Gemini chosen: the row says how Gemini signs in, its own account by default', 'Gemini CLI' in w.auth_title.cget('text')
                  and w.ai_auth.get() == 'subscription' and app.ai_tasks.GEMINI_AUTH == 'account')
            os.remove(assistant.KEY_FILE) if os.path.exists(assistant.KEY_FILE) else None
            ak = 'sk-ant-api03-' + 'a' * 40 + 'ANTH'; w.key_var.set(ak)
            check('S10 (3.34) an Anthropic key typed while Gemini is chosen is recognised and kept for Claude Code',
                  w.save_key(ask=lambda *a: False) and assistant.load_api_key() == ak and not os.path.exists(app.ai_tasks.GEMINI_KEY_FILE)
                  and 'Anthropic' in w.key_lbl.cget('text') and 'Claude Code' in w.key_lbl.cget('text'), w.key_lbl.cget('text'))
            w.key_var.set('sk-proj-' + 'o' * 40); check('S10 an OpenAI key is refused with the reason', w.save_key(ask=lambda *a: False) is False and 'OpenAI' in w.key_lbl.cget('text'))
            w.key_var.set('hello'); check('S10 an unknown key is refused, saying what keys look like', w.save_key(ask=lambda *a: False) is False and 'sk-ant-' in w.key_lbl.cget('text') and 'AIza' in w.key_lbl.cget('text'))
            gk = 'AIza' + 'g' * 35; w.key_var.set(gk)
            check('S10 a Google AI Studio key is saved encrypted', w.save_key(ask=lambda *a: False) and gk.encode() not in open(app.ai_tasks.GEMINI_KEY_FILE, 'rb').read()
                  and app.ai_tasks.load_gemini_key() == gk and w.key_var.get() == '')
            w.ai_auth.set('api_key'); w.on_ai_auth(ask=lambda *a: True)
            check('S10 Gemini API key mode saved apart from Claude\'s', app.ai_tasks.GEMINI_AUTH == 'api_key' and saved['ai'].get('gemini_auth') == 'api_key'
                  and assistant.AUTH_MODE == 'subscription')
            w.show_account('gemini', (True, 'signed in with Google')); w.ai_auth.set('subscription'); w.on_ai_auth()
            check('S10 sign-in mode shows the AI\'s own sign-in state', 'signed in with Google' in w.key_lbl.cget('text'))
            ran = []
            check('S10 Sign in... opens the AI\'s own sign-in in a console window', w.ai_login(popen=lambda c, **k: ran.append((c, k))) and ran
                  and ran[0][1].get('creationflags') == getattr(app.subprocess, 'CREATE_NEW_CONSOLE', 0) and 'Re-check' in w.key_lbl.cget('text'))
            w.ai_auth.set('api_key'); w.on_ai_auth(ask=lambda *a: True)
            w.remove_key()
            check('S10 Remove key (Gemini): file gone, back to its own sign-in', not os.path.exists(app.ai_tasks.GEMINI_KEY_FILE) and app.ai_tasks.GEMINI_AUTH == 'account')
            w.engine.set('claude'); w.on_engine(ready=lambda c: (True, 'ok'), toast=lambda *a: None)
            check('S10 back to Claude Code: the row shows Claude\'s choice again', 'Claude Code' in w.auth_title.cget('text') and w.ai_auth.get() == 'subscription')
            ran = []; real_cmd = app.ai_tasks.login_command
            app.ai_tasks.login_command = lambda e: ['claude', 'auth', 'login'] if e == 'claude' else None
            try: w.ai_login(popen=lambda c, **k: ran.append(c))
            finally: app.ai_tasks.login_command = real_cmd
            check('S10 Sign in... for Claude Code runs claude auth login', ran == [['claude', 'auth', 'login']], ran)
        finally:
            app.ai_tasks.GEMINI_KEY_FILE = real_gk; app.ai_tasks.GEMINI_AUTH = 'account'; app.ai_tasks.ENGINE = 'claude'
    finally:
        assistant.KEY_FILE = real_key; assistant.AUTH_MODE = 'subscription'
    # S13 (3.42) small minsize (Windows Snap) + auto-hide sidebar when narrow without touching saved 'sidebar' + Queue reflow
    mw, mh = w.minsize()
    exp_mw, exp_mh = int(w.winfo_fpixels('4.5i')), int(w.winfo_fpixels('4i'))
    check('S13 minsize is ~4.5i x 4i, not the wide content width', abs(mw - exp_mw) <= 2 and abs(mh - exp_mh) <= 2
          and mw < w._side_need, f'minsize={(mw, mh)}, expected={(exp_mw, exp_mh)}, side_need={w._side_need}')
    w.show_page('queue'); saved.clear()
    narrow_w = max(mw + 20, min(w._side_need - 120, w.winfo_screenwidth() // 2))
    w.geometry(f'{narrow_w}x{max(mh + 40, 1020)}+0+0'); w.update()
    check('S13 narrower than sidebar + page hides the sidebar automatically without changing the saved setting',
          not w.side.winfo_manager() and w.side_open is True and 'sidebar' not in saved,
          f'w={w.winfo_width()}, need={w._side_need}, side={w.side.winfo_manager()!r}, saved={saved}')
    w.toggle_sidebar(); w.update()
    check('S13 menu button still shows the sidebar while narrow', bool(w.side.winfo_manager()) and w.side_open is True)
    w.toggle_sidebar(); w.update()
    check('S13 menu button hides it again while narrow without changing side_open',
          not w.side.winfo_manager() and w.side_open is True and 'sidebar' not in saved)
    wide_w = min(w.winfo_screenwidth() - 20, w._side_need + 60)
    w.geometry(f'{wide_w}x{max(mh + 40, 1020)}+0+0'); w.update()
    check('S13 widening back shows the sidebar again automatically',
          bool(w.side.winfo_manager()) if wide_w >= w._side_need else True,
          f'w={w.winfo_width()}, need={w._side_need}, side={w.side.winfo_manager()!r}')
    # Queue at narrow width (near minsize): the film reel stays, buttons/Options/checks wrap
    w.geometry(f'{mw + 30}x{max(mh + 40, 1020)}+0+0'); w.update()
    check('S13 narrow Queue wraps buttons and Options (action buttons fit or wrap)',
          w._bt_cols == 3 and w._opt_cols == 1 and w._act_frame.winfo_reqwidth() <= w.winfo_width(),
          (w._bt_cols, w._opt_cols, w._act_cols, w._act_frame.winfo_reqwidth(), w.winfo_width()))
    # S14 (3.43) window redesign: colored sidebar tiles + headings, status tags, button icons, Options summary, Settings sections
    check('S14 sidebar has colored Pillow icon tiles and Create / Publish / Help headings',
          all(getattr(w.nav[k], '_tile', None) is not None for k in ('queue', 'new', 'ai', 'youtube', 'cloud', 'assistant', 'settings', 'about'))
          and [h.cget('text') for h in w._side_headings] == ['CREATE', 'PUBLISH', 'HELP'])
    check('S14 Treeview status tags map Done / Rendering / Error / Skipped / Queued',
          w._status_tag('Done · QC OK') == 'st_done' and w._status_tag('Rendering 50%') == 'st_run'
          and w._status_tag('Checking...') == 'st_run' and w._status_tag('Error') == 'st_err'
          and w._status_tag('Skipped (up to date)') == 'st_warn' and w._status_tag('Cancelled') == 'st_warn'
          and w._status_tag('Queued') == 'st_queued')
    check('S14 main buttons have Pillow icons',
          all(getattr(b, '_icon_img', None) is not None for b in (w.go, w.add_btn, w.add_folder_btn, w.check_btn, w.narr_btn, w.open_out_btn, w.yt_btn, w.stop_menu_btn, w.more_btn)))
    check('S14 Options starts collapsed to a summary line + Change button',
          not w._opt_frame.winfo_manager() and w.opt_toggle_btn.cget('text') == 'Change' and '·' in w.opt_summary.cget('text'))
    w.toggle_options(); w.update()
    check('S14 Change expands the Options panel and toggles to Done', w._opt_frame.winfo_manager() == 'pack' and w.opt_toggle_btn.cget('text') == 'Done')
    w.toggle_options(); w.update()
    check('S14 Done collapses Options again', not w._opt_frame.winfo_manager() and w.opt_toggle_btn.cget('text') == 'Change')
    w.show_page('settings'); w.show_settings_section('general'); w.update()
    check('S14 Settings section list shows one section at a time (General holds the 3 checkboxes + Open log)',
          w.set_section == 'general' and w.set_sections['general'].winfo_manager() == 'pack'
          and not w.set_sections['save'].winfo_manager() and len(w._chk_list) == 3
          and str(w.open_log_btn).startswith(str(w.set_sections['general'])))
    # S15 (3.45) non-blocking warnings after a queue run: no popup, warning sign in Status column, click / right-click shows them,
    # count in status bar, real render failures keep their error dialog
    w.show_page('queue'); w.update()
    f_warn = os.path.normpath(os.path.join(TMP, 'warn_scene.html'))
    f_ok = os.path.normpath(os.path.join(TMP, 'ok_scene.html'))
    open(f_warn, 'w', encoding='utf-8').write('<canvas id=c></canvas>')
    open(f_ok, 'w', encoding='utf-8').write('<canvas id=c></canvas>')
    w._add(f_warn); w._add(f_ok); w.update()
    w.row_warnings[f_warn] = ['warn_scene.html: QC WARN - loudness', 'warn_scene.html: fallback audio used']
    w.q.put(('row', f_warn, 'Done · QC WARN', '0:04'))
    w.q.put(('row', f_ok, 'Done · QC OK', '0:04'))
    w.q.put(('end', [os.path.join(TMP, 'warn_scene.mp4'), os.path.join(TMP, 'ok_scene.mp4')], [],
             ['warn_scene.html: QC WARN - loudness', 'warn_scene.html: fallback audio used'], False, []))
    calls_before = len(no_dialogs.CALLS)
    real_notify_s15 = app.notify; app.notify = lambda *a, **k: None
    try:
        w.poll(); w.update()
    finally:
        app.notify = real_notify_s15
    new_calls = no_dialogs.CALLS[calls_before:]
    st_warn_row = w.tree.item(w.rows[f_warn], 'values')[1]
    st_ok_row = w.tree.item(w.rows[f_ok], 'values')[1]
    check('S15 batch warnings: no showwarning popup, warning sign only on warned row, count in status bar',
          not any('showwarning' in c for c in new_calls)
          and app.WARN_MARK in st_warn_row and app.WARN_MARK not in st_ok_row
          and '2 warning' in w.status.cget('text'),
          (new_calls, st_warn_row, st_ok_row, w.status.cget('text')))
    # Clicking the Status column of the warned row opens its warning window; clean row does not
    bb_w = w.tree.bbox(w.rows[f_warn], 'status')
    bb_o = w.tree.bbox(w.rows[f_ok], 'status')
    class _Ev: pass
    if bb_w:
        e = _Ev(); e.x = bb_w[0] + bb_w[2] // 2; e.y = bb_w[1] + bb_w[3] // 2
        w._on_tree_click(e); w.update()
    else:
        w.show_row_warnings(f_warn); w.update()
    ww = w._warn_win
    wtxt = ww._warn_text.get('1.0', 'end').strip() if ww and ww.winfo_exists() else ''
    check('S15 clicking warning sign opens non-blocking window with that scene warnings',
          ww is not None and ww.winfo_exists() and 'loudness' in wtxt and 'fallback audio' in wtxt, wtxt)
    if ww and ww.winfo_exists(): ww.destroy()
    if bb_o:
        e2 = _Ev(); e2.x = bb_o[0] + bb_o[2] // 2; e2.y = bb_o[1] + bb_o[3] // 2; w._warn_win = None
        w._on_tree_click(e2); w.update()
        check('S15 clicking clean row Status column does not open warnings window', w._warn_win is None)
    # Right-click menu enables Show warnings on warned row and disables it on clean row
    import tkinter as _tk
    real_popup = _tk.Menu.tk_popup; _tk.Menu.tk_popup = lambda *a, **k: None
    try:
        ev = _Ev(); ev.x_root = 0; ev.y_root = 0
        w.tree.selection_set(w.rows[f_warn]); ev.y = (bb_w[1] + bb_w[3] // 2) if bb_w else 0
        w._on_tree_right_click(ev)
        idx_w = next(i for i in range(w.tree_menu.index('end') + 1) if w.tree_menu.type(i) == 'command' and w.tree_menu.entrycget(i, 'label') == 'Show warnings')
        en_warn = w.tree_menu.entrycget(idx_w, 'state')
        w.tree.selection_set(w.rows[f_ok]); ev.y = (bb_o[1] + 4) if bb_o else 0
        w._on_tree_right_click(ev)
        idx_o = next(i for i in range(w.tree_menu.index('end') + 1) if w.tree_menu.type(i) == 'command' and w.tree_menu.entrycget(i, 'label') == 'Show warnings')
        en_ok = w.tree_menu.entrycget(idx_o, 'state')
    finally:
        _tk.Menu.tk_popup = real_popup
    check('S15 right-click Show warnings enabled for warned row, disabled for clean row',
          en_warn == 'normal' and en_ok == 'disabled', (en_warn, en_ok))
    # Real render failures still show the error dialog
    calls_before2 = len(no_dialogs.CALLS)
    real_notify_s15 = app.notify; app.notify = lambda *a, **k: None
    w.q.put(('end', [], ['bad.html: render crashed'], [], False, []))
    try:
        w.poll(); w.update()
    finally:
        app.notify = real_notify_s15
    check('S15 real render failure still opens showerror dialog',
          any('showerror' in c for c in no_dialogs.CALLS[calls_before2:]), no_dialogs.CALLS[calls_before2:])
    # Removing a warned row clears its stored warnings
    w.tree.selection_set(w.rows[f_warn]); w.remove()
    check('S15 removing a row clears its stored warnings', f_warn not in w.row_warnings)
    w.tree.selection_set(w.rows[f_ok]); w.remove()
    # S16 (3.52) one queue view: the film reel carries everything the table showed; Orbit and the switcher are gone
    class _HEv: state = 0
    def click(path, state=0, kind='card'):
        box = next(b for k_, p_, b in w._reel_hits if k_ == kind and p_ == path)
        ev = _HEv(); ev.state = state; ev.x = box[0] + 6; ev.y = box[1] + 6 - w.reel_cv.canvasy(0); w._on_reel_click(ev); w.update()
    texts = lambda tag: [w.reel_cv.itemcget(i, 'text') for i in w.reel_cv.find_withtag(tag)]
    batch = [f'bq_why_is_it_cold_when_earth_is_closest_{n}{s_}.html' for n in range(3) for s_ in ('', '-short')]
    b_paths = []
    for bn in batch:
        bp = os.path.normpath(os.path.join(TMP, bn)); open(bp, 'w', encoding='utf-8').write('<canvas id=c></canvas>')
        w._add(bp); b_paths.append(bp)
    w.fmt.set(app.FORMAT_AUTO); w.refresh_audio(); w.update()
    check('S16 the queue shows the film reel only: no view switcher, no table on screen, 6+ files stay in the reel',
          bool(w.reel_frame.winfo_manager()) and not w.tree_box.winfo_manager() and not hasattr(w, 'view_bar')
          and not hasattr(w, 'orbit_cv') and sum(k_ == 'card' for k_, _, _ in w._reel_hits) == 6)
    saved.clear(); w.show_queue_view('orbit'); w.update(); w.show_queue_view('table'); w.update()
    check("S16 a saved 'orbit' / 'table' view just shows the reel", bool(w.reel_frame.winfo_manager())
          and not w.tree_box.winfo_manager() and w.queue_view == 'reel' and saved.get('queue_view') == 'reel', (w.queue_view, saved))
    check('S16 every card shows the folder (the one table column the reel did not have)',
          all('Video' in t_ for t_ in texts('rmeta')) and len(texts('rmeta')) == 6, texts('rmeta'))
    click(b_paths[0])
    check('S16 click selects one card', w._selected_path() == b_paths[0])
    click(b_paths[2], state=0x0004)
    check('S16 Ctrl+click adds a second card', set(w.tree.selection()) == {w.rows[b_paths[0]], w.rows[b_paths[2]]}, w.tree.selection())
    click(b_paths[2], state=0x0004)
    check('S16 Ctrl+click again takes it out', set(w.tree.selection()) == {w.rows[b_paths[0]]}, w.tree.selection())
    click(b_paths[0]); click(b_paths[2], state=0x0001)
    check('S16 Shift+click selects the range', list(w.tree.selection()) == [w.rows[p_] for p_ in b_paths[:3]], w.tree.selection())
    w.reel_cv.focus_force(); w.reel_cv.event_generate('<Down>'); w.update()
    check('S16 Down arrow selects the next card', w._selected_path() is not None, w.tree.selection())
    ev_a = _HEv(); ev_a.keysym = 'Arabic_sheen'; ev_a.keycode = 65; w._on_reel_ctrl(ev_a); w.update()
    check('S16 Ctrl+A (any keyboard layout) selects all cards', len(w.tree.selection()) == 6, w.tree.selection())
    click(b_paths[0]); click(b_paths[1], state=0x0004)
    w.reel_cv.focus_force(); w.reel_cv.event_generate('<Delete>'); w.update()
    check('S16 Delete on the reel removes both selected scenes', w.files == b_paths[2:], w.files)
    # S17 (3.52) long names are cut in the middle and the status badge is never dropped, also in a narrow window
    w.set_row(b_paths[2], 'Done · QC Warn · thumb'); w.geometry(f'{mw + 30}x{max(mh + 40, 1020)}+0+0'); w.update(); w.update()
    names, all_t = texts('rname'), [w.reel_cv.itemcget(i, 'text') for i in w.reel_cv.find_all() if w.reel_cv.type(i) == 'text']
    check('S17 narrow window: -short stays visible in cut names', any('…' in n_ for n_ in names)
          and sum(n_.endswith('-short.html') for n_ in names) == 2, names)
    check('S17 narrow window: the full status is still on the card', 'Done · QC Warn · thumb' in all_t, all_t)
    err_hex = w.STATUS_COLORS['light']['st_err'].lstrip('#')
    er, eg, eb = int(err_hex[0:2], 16), int(err_hex[2:4], 16), int(err_hex[4:6], 16)
    check('S17 light theme Error row color is red (not amber)', er > 180 and er > eg + 100 and er > eb + 100, w.STATUS_COLORS['light']['st_err'])
    w.show_page('settings'); w.update()
    check('S17 header counts hide on Settings', not w.tele_bar.winfo_manager())
    w.show_page('queue'); w.update()
    # S18 (3.51) middle_truncate, Film Reel v1 thumbnail fallback, dark orange accent
    mt_short = app.middle_truncate('bq_what_if_the_sun_disappeared-short.html', 28)
    mt_voice = app.middle_truncate('bq_what_if_the_sun_disappeared-short.html [voice]', 34)
    check('S18 middle_truncate keeps -short.html and [voice] visible',
          mt_short.endswith('-short.html') and '…' in mt_short and len(mt_short) <= 28
          and mt_voice.endswith('-short.html [voice]') and len(mt_voice) <= 34, (mt_short, mt_voice))
    from PIL import Image as _PIm
    td = os.path.join(TMP, 'reel_thumb_ep'); os.makedirs(td, exist_ok=True)
    ep_html = os.path.normpath(os.path.join(td, 'ocean.html'))
    sh_html = os.path.normpath(os.path.join(td, 'short_ocean.html'))
    nt_html = os.path.normpath(os.path.join(td, 'no_thumb.html'))
    for p_ in (ep_html, sh_html, nt_html): open(p_, 'w', encoding='utf-8').write('<canvas id=c></canvas>')
    _PIm.new('RGB', (160, 90), (20, 120, 200)).save(os.path.join(td, 'ocean_thumb_v1.jpg'))
    _PIm.new('RGB', (90, 160), (200, 80, 30)).save(os.path.join(td, 'short_ocean_thumb_v1.jpg'))
    check('S18 find_reel_thumb finds v1 thumb for 16:9 and short_ v1 thumb for 9:16, None when missing',
          app.find_reel_thumb(ep_html, False).endswith('ocean_thumb_v1.jpg')
          and app.find_reel_thumb(sh_html, True).endswith('short_ocean_thumb_v1.jpg')
          and app.find_reel_thumb(nt_html, False) is None)
    w.clear(); w.fmt.set(app.FORMAT_AUTO)
    w._add(ep_html); w._add(sh_html); w._add(nt_html); w.update()
    img_items = [i for i in w.reel_cv.find_all() if w.reel_cv.type(i) == 'image']
    check('S18 Film Reel draws thumbnail images for existing v1 thumbs and fallback block otherwise', len(img_items) == 2, len(img_items))
    check('S18 dark theme Accent.TButton recolored to orange', getattr(w, '_dark_accent_tinted', False) is True)
    w.clear(); w.update()
finally:
    w.destroy()
# S3: a saved hidden sidebar starts hidden
app.load_cfg = lambda: {'sidebar': False}
w2 = app.App(); w2.withdraw()
try:
    w2.update()
    check('S3 a saved hidden sidebar starts hidden', not w2.side.winfo_manager() and w2.side_open is False)
    check('S16 the queue view is the film reel', w2.queue_view == 'reel', w2.queue_view)
finally:
    w2.destroy(); app.close_log(); shutil.rmtree(TMP, ignore_errors=True)
check('S0 no real dialog opened', not [c for c in no_dialogs.CALLS if c.startswith('ask')], no_dialogs.CALLS)
print(f'\n{"ALL PASS" if not fails else f"{len(fails)} FAIL: " + ", ".join(fails)}')
sys.exit(1 if fails else 0)
