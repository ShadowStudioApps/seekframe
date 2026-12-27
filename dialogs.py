"""The smaller windows of the Shadow app: YouTube... (YouTubeDialog), Narration... (NarrationDialog) and the Check frames
result (CheckWindow), AI... (AIWindow, 3.19) and New video (AI) (NewVideoDialog, 3.19). Split out of app.py (3.16); app.py imports them back (app.YouTubeDialog etc.).
They only use the App instance they are given and the helpers below - nothing from app.py's module state."""
import logging, os, threading, time, webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import blender_core as bc
import skills     # 3.60: the user's skills for New video (AI)
import releases   # 3.59: what the channel already has (duplicates, taken slots) and the next free slot
import job_progress   # 3.60: which step a New video job is at, how long is left
import channels   # 3.60: channel profiles (New video)
import channel_templates
from scene_paths import scene_for_mp4
from shadow_util import dark_titlebar, narrate_module, open_path, style_input, style_output
from i18n import t as tr   # 3.20: what the user reads is translated (i18n.py)
import i18n
log = logging.getLogger('shadow')

class YouTubeDialog:
    """YouTube...: upload rendered videos to a signed-in channel (youtube.py, YouTube Data API, your own OAuth client).
    Titles / descriptions / tags / Made for Kids come from metadata.txt next to the video or next to its scene ('=== SHORT ===' section
    for *_shorts.mp4). Privacy defaults to Private. Until the Google Cloud project passes YouTube's audit, YouTube keeps every
    API upload Private whatever is chosen. upload() runs in a thread; tests call add()/start() with youtube.py patched."""
    def __init__(self, app, items):
        import youtube as ytm
        self.app, self.ytm, self.items, self.cancel, self.busy, self.last = app, ytm, [], threading.Event(), False, None
        self.reading, self.read_errors = False, {}   # 3.59: the channel is read again before the check (read_channel)
        t = self.top = tk.Toplevel(app); t.title(tr('Upload to YouTube')); t.transient(app); t.minsize(640, 360)
        f = ttk.Frame(t, padding=14); f.pack(fill='both', expand=True)
        ttk.Label(f, text=tr('Channel')).grid(row=0, column=0, sticky='w')
        self.channel = tk.StringVar(); self.ch_box = ttk.Combobox(f, textvariable=self.channel, state='readonly', width=34)
        self.ch_box.grid(row=0, column=1, sticky='w', padx=8)
        ttk.Button(f, text=tr('Sign in...'), command=self.sign_in).grid(row=0, column=2, sticky='w')
        self.tree = ttk.Treeview(f, columns=('title', 'when', 'extras', 'status'), height=6)
        for c, w, txt in (('#0', 200, 'Video'), ('title', 240, 'Title (metadata.txt)'), ('when', 120, 'Publish'),
                          ('extras', 190, 'Language / captions / playlist'), ('status', max(170, round(app.winfo_fpixels('1i') * 1.5)), 'Status')):
            self.tree.heading(c, text=tr(txt)); self.tree.column(c, width=w, stretch=c != 'status')   # status: room for '⚠ Already uploaded'
        self.tree.grid(row=1, column=0, columnspan=4, sticky='nsew', pady=10)
        self.tree.bind('<Double-1>', lambda e: self.open_selected())
        self.tree.bind('<<TreeviewSelect>>', lambda e: self.show_source())
        self.ask = lambda title, text: messagebox.askyesno(title, text, parent=self.top)   # tests replace it
        ttk.Label(f, text=tr('Privacy')).grid(row=2, column=0, sticky='w')
        self.privacy = tk.StringVar(value='private')
        i18n.Combo(f, self.privacy, list(ytm.PRIVACY), width=12).grid(row=2, column=1, sticky='w', padx=8)
        self.kids = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text=tr('Made for kids'), variable=self.kids).grid(row=2, column=2, sticky='w')
        self.ai, self.thumb, self.sched = tk.BooleanVar(value=False), tk.BooleanVar(value=True), tk.BooleanVar(value=True)
        opt = ttk.Frame(f); opt.grid(row=3, column=0, columnspan=4, sticky='w', pady=(6, 0))
        ttk.Checkbutton(opt, text=tr('Altered or synthetic (AI) content'), variable=self.ai).pack(side='left')
        ttk.Checkbutton(opt, text=tr('Set thumbnail (*_thumb.jpg)'), variable=self.thumb).pack(side='left', padx=12)
        ttk.Checkbutton(opt, text=tr('Schedule (PUBLISH: time)'), variable=self.sched).pack(side='left')
        # 3.38: English captions from <video>.srt and the PLAYLIST: playlist (both need the youtube.force-ssl sign-in)
        self.capt, self.plist = tk.BooleanVar(value=True), tk.BooleanVar(value=True)
        opt2 = ttk.Frame(f); opt2.grid(row=4, column=0, columnspan=4, sticky='w', pady=(6, 0))
        ttk.Checkbutton(opt2, text=tr('Upload captions (<video>.srt English, <video>.ar.srt Arabic)'), variable=self.capt).pack(side='left')
        ttk.Checkbutton(opt2, text=tr('Add to playlist (PLAYLIST:)'), variable=self.plist).pack(side='left', padx=12)
        self.ch_box.bind('<<ComboboxSelected>>', lambda e: self.scope_note())
        ttk.Label(f, text=tr('If your Google project has not passed the YouTube API audit, YouTube keeps API uploads Private.'),
                  foreground='#888').grid(row=5, column=0, columnspan=4, sticky='w', pady=(6, 0))
        self.warn = ttk.Label(f, text='', foreground='#d29922', wraplength=600, justify='left')   # 3.59: the release calendar's findings
        self.warn.grid(row=6, column=0, columnspan=4, sticky='w', pady=(4, 0))
        f.bind('<Configure>', lambda e: self.warn.config(wraplength=max(300, e.width - 40)))
        self.bar = ttk.Progressbar(f, maximum=100); self.bar.grid(row=7, column=0, columnspan=4, sticky='we', pady=(10, 0))
        self.msg = ttk.Label(f, text='', foreground='#888'); self.msg.grid(row=8, column=0, columnspan=4, sticky='w')
        bt = ttk.Frame(f); bt.grid(row=9, column=0, columnspan=4, sticky='we', pady=(10, 0))
        ttk.Button(bt, text=tr('Add video...'), command=self.pick).pack(side='left')
        ttk.Button(bt, text=tr('Remove'), command=self.remove).pack(side='left', padx=6)
        self.studio_btn = ttk.Button(bt, text=tr('Open in Studio'), command=self.open_selected, state='disabled'); self.studio_btn.pack(side='left')
        self.slot_btn = ttk.Button(bt, text=tr('Use the next free time'), command=self.use_free_slots, state='disabled'); self.slot_btn.pack(side='left', padx=6)
        ttk.Button(bt, text=tr('Close'), command=self.close).pack(side='right')
        self.up_btn = ttk.Button(bt, text=tr('Upload'), style='Accent.TButton', command=self.start); self.up_btn.pack(side='right', padx=6)
        f.columnconfigure(3, weight=1); f.rowconfigure(1, weight=1)
        t.protocol('WM_DELETE_WINDOW', self.close); t.bind('<Escape>', lambda e: self.close())
        dark_titlebar(t, app.theme == 'dark')
        self.refresh_channels()
        for mp4, scene in items: self.add(mp4, scene)
        if not self.items: self.msg.config(text=tr('Render first, or "Add video..." to pick mp4 files.'))
        else: self.auto_channel() or self.scope_note()
        self.channel.trace_add('write', lambda *_: (self.read_channel(), self.check_all()))
        self.sched.trace_add('write', lambda *_: self.check_all())
        self.read_channel(); self.check_all()

    def refresh_channels(self, select=None):
        ch = self.ytm.channels(); names = [c['title'] for c in ch]
        self.ch_box.config(values=names)
        if select: self.channel.set(select)
        elif self.channel.get() not in names: self.channel.set(names[0] if len(names) == 1 else '')
        try: self.ytm.load_client()
        except self.ytm.YouTubeError as e: self.msg.config(text=str(e))

    def add(self, mp4, scene=None):
        """One video row. Its metadata.txt is looked for next to the video, then next to its scene: the row's scene, or for
        "Add video..." the queued scene that makes this file (scene_for_mp4), so a picked mp4 still gets its metadata."""
        mp4 = os.path.normpath(mp4)   # the file picker gives C:/... - the same file must not be listed twice
        if any(os.path.normcase(i['mp4']) == os.path.normcase(mp4) for i in self.items): return
        scene = scene or scene_for_mp4(mp4, getattr(self.app, 'files', []))
        it = dict(mp4=mp4, scene=scene, cands=[os.path.dirname(scene)] if scene else [], meta=None, src=None, result=None,
                  slot=None, issues=[])   # slot: a free time the owner chose with "Use the next free time"
        it['iid'] = self.tree.insert('', 'end', text=os.path.basename(mp4), values=('', '', 'Ready'))
        self.items.append(it); self.load_meta(it)
        meta = it['meta']
        if meta and meta.get('kids') is not None and len(self.items) == 1: self.kids.set(bool(meta['kids']))
        if meta and meta.get('ai') is not None and len(self.items) == 1: self.ai.set(bool(meta['ai']))

    def load_meta(self, it):
        """(Re)read the row's metadata.txt from disk (also right before Upload: a file written after the dialog opened counts)."""
        it['meta'], it['src'] = self.ytm.metadata_for(it['mp4'], it['cands'])
        m = it['meta'] or {}
        self.tree.set(it['iid'], 'title', m.get('title') or '(no metadata.txt: file name)')
        self.tree.set(it['iid'], 'when', self.when_text({'publish_at': it['slot']} if it['slot'] else m))
        self.tree.set(it['iid'], 'extras', self.extras_text(it))

    ISSUES = {'same_file': 'Already uploaded', 'same_title': 'Title on the channel', 'slot_taken': 'Time taken',
              'past': 'Time passed', 'tag_title': 'Check the title', 'clash': 'Same time'}

    def _channel_dict(self):
        return next((c for c in self.ytm.channels() if c['title'] == self.channel.get()), None)

    def _title_of(self, it):
        return (it['meta'] or {}).get('title') or os.path.splitext(os.path.basename(it['mp4']))[0]

    def _time_of(self, it):
        return (it['slot'] or (it['meta'] or {}).get('publish_at')) if self.sched.get() else None

    def read_channel(self):
        """3.59: a channel not read in the last 10 minutes is read again before the check (Studio may have scheduled videos
        since). Upload and "Use the next free time" wait for it, at most 20 s."""
        ch = self._channel_dict()
        if not ch or self.busy or self.reading or ch['id'] in self.read_errors or not releases.stale(ch['id']): return
        self.reading, self.read_errors[ch['id']] = True, ''   # one try per channel: no retry loop when it fails
        self.up_btn.config(state='disabled'); self.slot_btn.config(state='disabled')
        box, started = {}, time.monotonic()
        th = threading.Thread(target=lambda: box.update(why=releases.ensure_fresh(self.ytm, ch['id'], ch['title'])), daemon=True)
        th.start()
        def poll():
            if not self.top.winfo_exists(): return
            if th.is_alive() and time.monotonic() - started < 20: self.app.after(100, poll); return
            why = 'timeout' if th.is_alive() else box.get('why')
            if why: self.read_errors[ch['id']] = tr('The channel could not be read from YouTube, so this check may miss videos added in Studio: {0}', why)
            self.reading = False; self.up_btn.config(state='normal')
            self.check_all(); self.read_channel()   # the channel may have been changed while reading
        self.app.after(100, poll)

    def check_all(self):
        """3.59: before anything goes out: already uploaded, a title already on the channel, the time taken by another
        episode or already passed (releases.check_upload + two episodes of this batch in one slot)."""
        if self.busy: return []   # the Status column shows the running upload
        ch = self._channel_dict()
        todo = [i for i in self.items if not i['result']]
        for it in todo:
            it['issues'] = []
            if ch:
                try: it['issues'] = releases.check_upload(it['mp4'], ch, self._title_of(it), self._time_of(it))
                except Exception: log.exception('release check')
        for w in releases.batch_clashes([(i['mp4'], self._title_of(i), self._time_of(i)) for i in todo]):
            for it in todo:
                if self._title_of(it) == w['args'][2]: it['issues'].append(w)
        for it in todo:
            if self.tree.exists(it['iid']):
                self.tree.set(it['iid'], 'status', '⚠ ' + tr(self.ISSUES[it['issues'][0]['kind']]) if it['issues'] else 'Ready')
        lines = list(dict.fromkeys(f"{os.path.basename(it['mp4'])}: {releases.text(w, tr)}" for it in todo for w in it['issues']))
        head = tr('Reading your channels from YouTube...') if self.reading else self.read_errors.get(ch['id'], '') if ch else ''
        self.warn.config(text='\n'.join(x for x in (head, '\n'.join(lines[:4]), f'(+{len(lines) - 4})' if len(lines) > 4 else '') if x))
        movable = ch and not self.reading and self.sched.get() and any(self._needs_time(i) for i in todo)
        self.slot_btn.config(state='normal' if movable else 'disabled')
        return lines

    def _needs_time(self, it):
        return not self._time_of(it) or any(w['kind'] in ('past', 'slot_taken', 'clash') for w in it['issues'])

    def use_free_slots(self):
        """The owner's click: give every episode that has no usable time the channel's next free slots (full + Short together)."""
        ch = self._channel_dict()
        if not ch or self.busy: return
        todo = [i for i in self.items if not i['result']]
        episodes = list(dict.fromkeys(releases.episode_of(i['mp4']) for i in todo if self._needs_time(i)))
        planned = [releases.parse_time(self._time_of(i)) for i in todo
                   if releases.episode_of(i['mp4']) not in episodes and self._time_of(i)]
        rels = releases.releases(ch['id'], ch['title'], releases.cache(), releases.uploads())
        slots = releases.suggest_slots(rels, episodes, planned)
        if not slots:
            self.msg.config(text=tr('No free time to suggest yet: open Schedule and press Refresh from YouTube.')); return
        for it in todo:
            slot = slots.get(releases.episode_of(it['mp4']))
            if slot: it['slot'] = releases.iso(slot); self.tree.set(it['iid'], 'when', self.when_text({'publish_at': it['slot']}))
        self.check_all()
        self.msg.config(text=tr('New times set for this upload only (metadata.txt is not changed).'))

    def auto_channel(self):
        """3.39: CHANNEL: in the rows' metadata.txt picks the channel (matched by title to a signed-in one). Returns the
        warning shown when it names a channel that is not signed in (or the rows name different channels), else None."""
        want = sorted({(i['meta'] or {}).get('channel') for i in self.items} - {None, ''})
        if not want: return None
        if len(want) > 1:
            w = tr('These videos are for different channels ({0}): upload them one channel at a time.', ', '.join(want))
            self.msg.config(text=w, foreground='#d29922'); return w
        ch = self.ytm.channel_match(want[0])
        if ch: self.channel.set(ch['title']); return None
        w = tr('metadata.txt says CHANNEL: {0}, which is not signed in: press Sign in... for that channel.', want[0])
        self.channel.set(''); self.msg.config(text=w, foreground='#d29922'); return w

    def extras_text(self, it):
        """Extras column: the LANGUAGE: code (en when none), 'captions' when <video>.srt is there, the PLAYLIST: title."""
        m = it['meta'] or {}
        parts = [m.get('language') or 'en'] + ([tr('captions')] if self.ytm.find_captions(it['mp4']) else []) \
                + ([tr('Arabic captions')] if self.ytm.find_captions_ar(it['mp4']) else [])
        if m.get('playlist'): parts.append(tr('playlist: {0}', m['playlist']))
        if m.get('thumbnail') or self.ytm.find_thumbnail(it['mp4'], m, it['src']):   # 3.55: what will be attached, before Upload
            img = self.ytm.find_thumbnail(it['mp4'], m, it['src'])
            if img and not self.ytm.image_type(img): img = None
            parts.append(tr('thumbnail: {0}', os.path.basename(img)) if img else tr('thumbnail not used'))
        return ' · '.join(parts)

    def scope_note(self):
        """A channel signed in before 3.38 cannot add captions / playlists: say so (the upload itself still works)."""
        ch = next((c for c in self.ytm.channels() if c['title'] == self.channel.get()), None)
        want = any(self.ytm.find_captions(i['mp4']) or self.ytm.find_captions_ar(i['mp4']) or (i['meta'] or {}).get('playlist') for i in self.items)
        if ch and want and not self.ytm.has_force_ssl(ch['id']):
            self.msg.config(text=tr('Sign in again (Sign in...) to add captions and playlists for {0}: its sign-in is older. Uploading still works.', ch['title']))
            return True
        return False

    def show_source(self):
        """Status line for the selected row: which metadata.txt its upload will use."""
        sel = set(self.tree.selection()); it = next((i for i in self.items if i['iid'] in sel), None)
        if not it: return
        text = (f"metadata: {it['src']}" if it['src'] else 'no metadata.txt next to this video'
                + (f" or its scene ({os.path.basename(it['scene'])})" if it['scene'] else ' (and no queued scene makes it)'))
        img = self.ytm.find_thumbnail(it['mp4'], it['meta'], it['src'])   # 3.55: the file that will be sent, or why none
        why = None if img else self.ytm.metadata_thumbnail(it['mp4'], it['meta'], it['src'])[1]
        if img and not self.ytm.image_type(img): img, why = None, f'thumbnail is not a JPG or PNG image: {img}'
        if img or why: text += '\n' + (tr('thumbnail: {0}', img) if img else why)
        self.msg.config(text=text)

    @staticmethod
    def when_text(meta):
        """Publish column: the PUBLISH: time in this PC's zone, '' without PUBLISH:, '(not a date)' when it has no date + time."""
        m = meta or {}
        if m.get('publish_at'):
            import datetime
            t = datetime.datetime.strptime(m['publish_at'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc).astimezone()
            return t.strftime('%a %d %b %H:%M')
        return '(not a date)' if m.get('publish') else ''

    def pick(self):
        for p in filedialog.askopenfilenames(parent=self.top, filetypes=[('MP4 video', '*.mp4')], initialdir=self.app.out_dir.get()): self.add(p)
        self.auto_channel(); self.check_all()

    def remove(self):
        if self.busy: return
        sel = set(self.tree.selection())
        for it in [i for i in self.items if i['iid'] in sel]: self.tree.delete(it['iid']); self.items.remove(it)
        self.check_all()

    def sign_in(self):
        if self.busy: return
        self.msg.config(text=tr('Sign in on the Google page that opened in your browser...'))
        def work():
            try: ch = self.ytm.sign_in(); self.top.after(0, lambda: (self.read_errors.clear(), self.refresh_channels(ch['title']), self.msg.config(text=tr('Signed in: {0}', ch['title']))))
            except Exception as e: self.top.after(0, lambda e=e: self.msg.config(text=tr('Sign-in failed: {0}', e)))
        threading.Thread(target=work, daemon=True).start()

    def start(self, wait=False):
        """Upload every video that is not uploaded yet. wait=True (tests) runs in this thread."""
        if self.busy:
            self.cancel.set(); self.msg.config(text=tr('Stopping after the current chunk...')); return
        todo = [i for i in self.items if not i['result']]
        if not todo: self.msg.config(text=tr('Nothing to upload.')); return
        if not self.channel.get(): self.msg.config(text=tr('Choose a channel (or Sign in...).')); return
        for it in todo: self.load_meta(it)   # what is on disk now, not what was there when the dialog opened
        bare = [os.path.basename(i['mp4']) for i in todo if not i['meta']]
        if bare and not self.ask('YouTube', 'No metadata.txt found for:\n\n' + '\n'.join(bare) +
                                 '\n\nThey would be uploaded with the file name as title and no description, tags or schedule. Upload them anyway?'):
            self.msg.config(text=tr('Put metadata.txt next to the video or its scene, then press Upload.')); return
        found = self.check_all()
        if found and not self.ask('YouTube', tr('Before uploading:') + '\n\n' + '\n'.join(found) + '\n\n' + tr('Upload anyway?')):
            self.msg.config(text=tr('Not uploaded.')); return
        self.busy = True; self.cancel.clear(); self.up_btn.config(text=tr('Stop')); ch = self.channel.get()
        privacy, kids, ai, thumb, sched = self.privacy.get(), self.kids.get(), self.ai.get(), self.thumb.get(), self.sched.get()
        capt, plist = self.capt.get(), self.plist.get()
        bad_thumb = []
        def set_row(it, status): self.top.after(0, lambda: self.tree.set(it['iid'], 'status', status))
        def work():
            ok = 0
            for n, it in enumerate(todo):
                set_row(it, 'Uploading 0%')
                def prog(d, t, it=it, n=n):
                    pct = d * 100 // max(t, 1); set_row(it, f'Uploading {pct}%')
                    self.top.after(0, lambda: self.bar.config(value=(n + d / max(t, 1)) * 100 / len(todo)))
                try:
                    r = self.ytm.upload_video(it['mp4'], ch, it['meta'] or {}, privacy, progress=prog, cancel=self.cancel,
                                              overrides=dict(kids=kids, privacy=privacy, ai=ai, **({'publish_at': it['slot']} if it['slot'] else {})), meta_path=it['src'],
                                              thumbnail=thumb, schedule=sched, captions=capt, playlist=plist, captions_ar=capt)
                    it['result'] = r; self.last = r; ok += 1
                    extra = (['scheduled'] if r.get('publish_at') else []) + (['thumbnail'] if r.get('thumb') == 'set' else [])
                    if str(r.get('thumb') or '').startswith('error'): extra.append('no thumbnail'); bad_thumb.append('Thumbnail not set: ' + r['thumb'][7:])
                    if r.get('captions') == 'set': extra.append('captions')
                    if r.get('captions_ar') == 'set': extra.append('Arabic captions')
                    if r.get('playlist') and r['playlist'] != self.ytm.SIGN_IN_AGAIN and not str(r['playlist']).startswith('error'): extra.append('playlist')
                    for k, lab in (('captions', 'captions'), ('captions_ar', 'Arabic captions'), ('playlist', 'playlist')):
                        v = str(r.get(k) or '')
                        if v == self.ytm.SIGN_IN_AGAIN: extra.append(f'no {lab}: sign in again'); bad_thumb.append(tr('Captions and playlists need a new sign-in (Sign in...) for this channel.'))
                        elif v.startswith('error'): extra.append(f'no {lab}'); bad_thumb.append(f'{lab.capitalize()} not added: ' + v[7:])
                    set_row(it, f"Done ({', '.join([r.get('privacy') or privacy] + extra)})")
                    log.info('youtube upload %s -> %s %s thumb=%s publish=%s', it['mp4'], r['channel'], r['url'], r.get('thumb'), r.get('publish_at'))
                except Exception as e:
                    set_row(it, 'Stopped' if self.cancel.is_set() else 'Error'); log.warning('youtube upload %s: %s', it['mp4'], e)
                    self.top.after(0, lambda e=e: self.msg.config(text=str(e)))
                    if self.cancel.is_set(): break
            def end():
                self.busy = False; self.up_btn.config(text=tr('Upload'))
                if ok:
                    self.studio_btn.config(state='normal')
                    self.msg.config(text=f'{ok} uploaded to {ch}. Double-click a row to open it in YouTube Studio.'
                                    + (f' {bad_thumb[-1]}' if bad_thumb else ''))
                    page = getattr(self.app, 'schedule', None)   # 3.59: an upload started from the Schedule page shows there
                    if page and getattr(self.app, 'page', '') == 'schedule': page.load()
            self.top.after(0, end)
        if wait: work()
        else: threading.Thread(target=work, daemon=True).start()

    def open_selected(self):
        sel = set(self.tree.selection())
        it = next((i for i in self.items if i['iid'] in sel and i['result']), None) or (self.last and {'result': self.last})
        if it: webbrowser.open(it['result']['studio'])

    def close(self):
        if self.busy and not messagebox.askyesno(tr('YouTube'), tr('An upload is running. Stop it and close?'), parent=self.top): return
        self.cancel.set(); self.top.destroy()

class NarrationDialog:
    """Small dialog for one queue row: narration WAV, words.json, style, captions; OK / Remove narration / Cancel.
    Plain ttk widgets, so it follows the app's sv-ttk dark/light theme; the title bar follows it too.
    ok() / remove() / cancel() are the button handlers (tests call them directly)."""
    def __init__(self, app, path):
        self.app, self.path = app, path
        cur = app.narr.get(path) or {}
        base = os.path.splitext(path)[0]
        guess = lambda ext: base + ext if os.path.isfile(base + ext) else ''
        self.wav = tk.StringVar(value=cur.get('wav') or guess('.wav'))
        w = cur.get('words'); self.words = tk.StringVar(value=w if isinstance(w, str) else guess('.words.json'))
        self.style = tk.StringVar(value=cur.get('style', 'pop'))
        self.captions = tk.BooleanVar(value=cur.get('captions', True))
        t = self.top = tk.Toplevel(app); t.title(tr('Narration - {0}', os.path.basename(path))); t.transient(app); t.resizable(False, False)
        f = ttk.Frame(t, padding=14); f.pack(fill='both', expand=True)
        for r, (label, var, pick) in enumerate((('Voice (WAV)', self.wav, self.pick_wav), ('Words (words.json)', self.words, self.pick_words))):
            ttk.Label(f, text=label).grid(row=r, column=0, sticky='w', pady=4)
            ttk.Entry(f, textvariable=var, width=46).grid(row=r, column=1, sticky='we', padx=8, pady=4)
            ttk.Button(f, text=tr('Browse...'), command=pick).grid(row=r, column=2, pady=4)
        ttk.Label(f, text=tr('Caption style')).grid(row=2, column=0, sticky='w', pady=4)
        ttk.Combobox(f, textvariable=self.style, values=list(narrate_module().STYLES), state='readonly', width=12).grid(row=2, column=1, sticky='w', padx=8, pady=4)
        ttk.Checkbutton(f, text=tr('Word captions (2D scenes; WebGL scenes get the voice only)'), variable=self.captions).grid(row=3, column=1, columnspan=2, sticky='w', padx=8, pady=4)
        bt = ttk.Frame(f); bt.grid(row=4, column=0, columnspan=3, sticky='e', pady=(10, 0))
        ttk.Button(bt, text=tr('OK'), style='Accent.TButton', command=self.ok).pack(side='left')
        ttk.Button(bt, text=tr('Remove narration'), command=self.remove, state='normal' if path in app.narr else 'disabled').pack(side='left', padx=6)
        ttk.Button(bt, text=tr('Cancel'), command=self.cancel).pack(side='left')
        t.protocol('WM_DELETE_WINDOW', self.cancel); t.bind('<Escape>', lambda e: self.cancel())
        dark_titlebar(t, app.theme == 'dark')
        try: t.grab_set()
        except tk.TclError: pass   # the main window may be hidden (tests)
    def pick_wav(self):
        p = filedialog.askopenfilename(parent=self.top, filetypes=[('WAV', '*.wav'), ('Audio', '*.wav *.mp3 *.m4a *.flac *.ogg')])
        if p: self.wav.set(p)
    def pick_words(self):
        p = filedialog.askopenfilename(parent=self.top, filetypes=[('Word timings', '*.json')])
        if p: self.words.set(p)
    def ok(self):
        err = self.app.set_narration(self.path, self.wav.get().strip(), self.words.get().strip(), style=self.style.get(), captions=self.captions.get())
        if err:
            messagebox.showerror(tr('Narration'), err, parent=self.top); return err   # stays open to fix it
        self.app.status.config(text=tr('{0}: narration set ({1})', os.path.basename(self.path), self.style.get())); self.close(); return None
    def remove(self):
        self.app.clear_narration(self.path); self.app.status.config(text=tr('{0}: narration removed', os.path.basename(self.path))); self.close()
    def cancel(self): self.close()
    def close(self):
        try: self.top.grab_release()
        except tk.TclError: pass
        self.top.destroy(); self.app._update_narr_btn()

class CheckWindow:
    """Result of 'Check frames' for one scene: the contact sheet (scaled to fit), OK or the problems (page errors, impure
    seek(t), never ready...), notes, and Open image / Close. Follows the app's theme."""
    def __init__(self, app, path, res):
        self.app, self.path, self.res = app, path, res
        t = self.top = tk.Toplevel(app); t.title(tr('Frame check - {0}', os.path.basename(path))); t.transient(app)
        f = ttk.Frame(t, padding=12); f.pack(fill='both', expand=True)
        self.photo = None
        if res.get('sheet') and os.path.isfile(res['sheet']):
            try:
                import base64, io
                from PIL import Image
                with Image.open(res['sheet']) as f0: im = f0.copy()   # closed at once: an open file would stay locked on Windows
                k = app.winfo_fpixels('1i') / 96
                # a sheet with Shorts tiles is tall: leave the screen room for the text and the buttons under it
                im.thumbnail((round(1100 * k), min(round(560 * k), app.winfo_screenheight() - round(320 * k))))
                buf = io.BytesIO(); im.save(buf, 'PNG')   # Tk reads PNG itself: no PIL.ImageTk needed
                self.photo = tk.PhotoImage(master=t, data=base64.b64encode(buf.getvalue()).decode('ascii'), format='png')
                ttk.Label(f, image=self.photo).pack(anchor='w')
            except Exception:
                log.exception('check window image')
        if self.photo and res.get('shorts'):   # the legend inside the sheet stays English: the CLI and MCP share that image
            ttk.Label(f, text=tr('Red on the 9:16 frames: the Shorts player may cover that area.'),
                      wraplength=round(1100 * app.winfo_fpixels('1i') / 96)).pack(anchor='w', pady=(8, 0))
        ok = res.get('ok')
        lines = (['OK: no page errors, seek(t) is pure.' if not bc.is_blend(path) else 'OK: no problems.'] if ok
                 else ['Problems:'] + [f'  • {p}' for p in res.get('problems') or []])
        lines += [f'Note: {n}' for n in res.get('notes') or []]
        if res.get('sheet'): lines.append(f'Sheet: {res["sheet"]}')
        ttk.Label(f, text='\n'.join(lines), justify='left', wraplength=round(1100 * app.winfo_fpixels('1i') / 96),
                  foreground='#3fb950' if ok else '#f85149').pack(anchor='w', pady=(8, 0))
        bt = ttk.Frame(f); bt.pack(anchor='e', pady=(10, 0))
        ttk.Button(bt, text=tr('Open image'), command=self.open_image, state='normal' if res.get('sheet') else 'disabled').pack(side='left')
        if not ok and path.lower().endswith(('.html', '.htm')) and hasattr(app, 'open_ai'):   # 3.19: straight to the AI window
            ttk.Button(bt, text=tr('Fix with AI...'), command=lambda: (self.close(), app.open_ai([path], list(res.get('problems') or [])))).pack(side='left', padx=(6, 0))
        ttk.Button(bt, text=tr('Close'), style='Accent.TButton', command=self.close).pack(side='left', padx=(6, 0))
        t.protocol('WM_DELETE_WINDOW', self.close); t.bind('<Escape>', lambda e: self.close())
        dark_titlebar(t, app.theme == 'dark')
    def open_image(self):
        if self.res.get('sheet'): open_path(self.res['sheet'])
    def close(self): self.top.destroy()
class AIPicker:
    """3.37: which AI does this job - only the AIs installed and signed in on this PC (ai_tasks.available_engines, found in
    a thread). The choice is app.engine / ai_tasks.ENGINE (setting ai.engine), the same in every AI window.
    app.ai_available = [(key, name)] (tests) skips the search; with app.ai_task_kw (tests) only the current AI is shown."""
    def __init__(self, parent, app, on_change=None):
        import queue
        import ai_tasks
        self.app, self.ai, self.on_change, self.q = app, ai_tasks, on_change, queue.Queue()
        self.frame = ttk.Frame(parent); self.btns = {}
        ttk.Label(self.frame, text=tr('AI:')).pack(side='left')
        self.box = ttk.Frame(self.frame); self.box.pack(side='left')
        self.msg = ttk.Label(self.frame, text=tr('looking for your AIs...'), foreground='#888'); self.msg.pack(side='left', padx=(10, 0))
        avail = getattr(app, 'ai_available', None)
        if avail is None and getattr(app, 'ai_task_kw', None) is not None: avail = [(ai_tasks.ENGINE, ai_tasks.ENGINES[ai_tasks.ENGINE])]
        if avail is not None: self.show(avail)
        else:
            threading.Thread(target=lambda: self.q.put(ai_tasks.available_engines()), daemon=True).start()
            self._wait()
    def _wait(self):
        try: avail = self.q.get_nowait()
        except Exception:
            try: self.frame.after(150, self._wait)
            except tk.TclError: pass
            return
        self.show(avail)
    def show(self, avail):
        if not self.frame.winfo_exists(): return
        for w in self.box.winfo_children(): w.destroy()
        self.btns = {}
        if not avail:
            self.msg.config(text=tr('No AI is signed in on this PC: Settings > AI connections shows how.'), foreground='#f85149'); return
        keys = [k for k, _ in avail]
        if self.ai.ENGINE not in keys:   # the saved AI is gone or signed out: take the first one that works
            self.app.engine.set(keys[0]); self.app.on_engine(ready=lambda *a: (True, ''), toast=lambda *a: None)
        self.app.engine.set(self.ai.ENGINE)
        for k, n in avail:
            rb = ttk.Radiobutton(self.box, text=n, value=k, variable=self.app.engine, command=self.pick)
            rb.pack(side='left', padx=(10, 0)); self.btns[k] = rb
        self.msg.config(text='')
        if self.on_change: self.on_change()
    def pick(self):
        ok = self.app.on_engine(toast=lambda *a: None)
        self.msg.config(text='' if ok else self.app.engine_lbl.cget('text'), foreground='#f85149')
        if self.on_change: self.on_change()
        return ok
    def lock(self, on):   # no switching while a job runs
        for b in self.btns.values(): b.state(['disabled'] if on else ['!disabled'])


class Working:
    """3.37: a moving bar + the time since the job started, so it is plain that the AI is working."""
    def __init__(self, parent):
        self.frame = ttk.Frame(parent)
        self.bar = ttk.Progressbar(self.frame, mode='indeterminate', length=180)
        self.clock = ttk.Label(self.frame, text='', foreground='#888', width=7)
        self.t0 = None; self.job = None
    def start(self):
        import time
        self.t0 = time.time()
        self.bar.config(mode='indeterminate', value=0)
        self.bar.pack(side='left'); self.clock.pack(side='left', padx=(8, 0)); self.bar.start(12); self._tick()
    def set(self, fraction):   # None = how far is unknown: the moving bar
        moving = str(self.bar.cget('mode')) == 'indeterminate'
        if fraction is None:
            if not moving: self.bar.config(mode='indeterminate', value=0); self.bar.start(12)
            return
        if moving: self.bar.stop(); self.bar.config(mode='determinate')
        self.bar.config(value=100 * fraction)
    def _tick(self):
        import time
        if self.t0 is None: return
        s = int(time.time() - self.t0); self.clock.config(text=f'{s // 60}:{s % 60:02d}')
        try: self.job = self.frame.after(1000, self._tick)
        except tk.TclError: pass
    def stop(self):
        self.t0 = None
        try:
            if self.job: self.frame.after_cancel(self.job)
            self.bar.stop(); self.bar.pack_forget(); self.clock.pack_forget()
        except tk.TclError: pass
        self.job = None
    @property
    def running(self): return self.t0 is not None


class AIWindow:
    """AI... (3.19, Smart Shadow): Claude through the installed Claude Code on the owner's subscription (ai_tasks.py).
      Fix the scene  - Claude repairs a copy of the selected HTML scene (the problems Shadow found + the owner's own note);
                       Shadow checks the copy itself after each round; the original changes only on Apply (backup kept in
                       <folder>/.shadow_backup/), Discard throws the copy away.
      YouTube text   - Claude looks at the row's rendered video and writes metadata.txt next to it (asks before replacing one).
    The work runs in a thread; this window polls its own queue. app.ai_task_kw: tests pass exe/popen/ready here;
    app.ai_check: tests replace Check frames."""
    def __init__(self, app, path, problems=(), mp4=None):
        import queue
        import ai_tasks
        self.app, self.path, self.mp4, self.ai = app, path, mp4, ai_tasks
        self.q = queue.Queue(); self.task = None; self.thread = None; self.fix = None; self.result_file = None
        self.html = path.lower().endswith(('.html', '.htm'))
        t = self.top = tk.Toplevel(app); t.title(tr('AI - {0}', os.path.basename(path))); t.transient(app); t.minsize(680, 520)
        f = ttk.Frame(t, padding=14); f.pack(fill='both', expand=True); f.columnconfigure(0, weight=1)
        ttk.Label(f, text=os.path.basename(path), font=('Segoe UI', 11, 'bold')).grid(row=0, column=0, sticky='w')
        ttk.Label(f, text=tr('What is wrong (Seekframe fills in what it found; add your own words, in any language):'),
                  foreground='#888').grid(row=1, column=0, sticky='w', pady=(8, 2))
        self.note = tk.Text(f, height=5, wrap='word', relief='solid', borderwidth=1, padx=8, pady=6, font='SunValleyBodyFont', undo=True); self.note.grid(row=2, column=0, sticky='nsew')
        style_input(self.note, app.theme == 'dark', hint=tr('Type here what is wrong with the scene...'))
        if problems: self.note.insert('1.0', '\n'.join(f'- {p}' for p in problems))
        hold = ttk.Frame(f); hold.grid(row=3, column=0, sticky='w', pady=8)
        self.picker = AIPicker(hold, app); self.picker.frame.pack(anchor='w')
        bt = ttk.Frame(hold); bt.pack(anchor='w', pady=(8, 0))
        self.fix_btn = ttk.Button(bt, text=tr('Fix the scene'), style='Accent.TButton', command=self.start_fix)
        self.fix_btn.pack(side='left')
        self.meta_btn = ttk.Button(bt, text=tr('Write YouTube text'), command=self.start_meta); self.meta_btn.pack(side='left', padx=(6, 0))
        self.stop_btn = ttk.Button(bt, text=tr('Stop'), command=self.stop); self.stop_btn.pack(side='left', padx=(6, 0))
        hint = [] if self.html else ['Fix works on HTML scenes only.']
        if not mp4: hint.append('YouTube text needs a rendered video of this row (render it first).')
        ttk.Label(f, text='  '.join(hint) or tr('The AI reads files and changes nothing in your scene until you press Apply.'),
                  foreground='#888').grid(row=4, column=0, sticky='w')
        sr = ttk.Frame(f); sr.grid(row=5, column=0, sticky='w', pady=(6, 2))
        self.working = Working(sr); self.working.frame.pack(side='left')
        self.status = ttk.Label(sr, text=''); self.status.pack(side='left', padx=(8, 0))
        self.out = tk.Text(f, height=14, wrap='word', state='disabled', relief='solid', borderwidth=1, padx=8, pady=6, font='SunValleyBodyFont'); self.out.grid(row=6, column=0, sticky='nsew'); f.rowconfigure(6, weight=1)
        style_output(self.out, app.theme == 'dark')
        ab = ttk.Frame(f); ab.grid(row=7, column=0, sticky='e', pady=(10, 0))
        self.apply_btn = ttk.Button(ab, text=tr('Apply fix'), style='Accent.TButton', command=self.apply); self.apply_btn.pack(side='left')
        self.discard_btn = ttk.Button(ab, text=tr('Discard'), command=self.discard); self.discard_btn.pack(side='left', padx=(6, 0))
        self.open_btn = ttk.Button(ab, text=tr('Open file'), command=self.open_result); self.open_btn.pack(side='left', padx=(6, 0))
        ttk.Button(ab, text=tr('Close'), command=self.close).pack(side='left', padx=(6, 0))
        self.busy(False); self.apply_btn.config(state='disabled'); self.discard_btn.config(state='disabled'); self.open_btn.config(state='disabled')
        t.protocol('WM_DELETE_WINDOW', self.close); t.bind('<Escape>', lambda e: self.close())
        dark_titlebar(t, app.theme == 'dark')
        self._poll()

    # -------------------------------------------------- helpers
    def note_lines(self):
        return [l.strip().lstrip('-•').strip() for l in self.note.get('1.0', 'end').splitlines() if l.strip()]
    def write(self, s, clear=False):
        self.out.config(state='normal')
        if clear: self.out.delete('1.0', 'end')
        self.out.insert('end', s); self.out.see('end'); self.out.config(state='disabled')
    def busy(self, on):
        self.fix_btn.config(state='normal' if self.html and not on else 'disabled')
        self.meta_btn.config(state='normal' if self.mp4 and not on else 'disabled')
        self.stop_btn.config(state='normal' if on else 'disabled')
        if on: self.apply_btn.config(state='disabled'); self.discard_btn.config(state='disabled')
        if hasattr(self, 'working'):
            (self.working.start if on else self.working.stop)(); self.picker.lock(on)
    def new_task(self, lang):
        kw = dict(getattr(self.app, 'ai_task_kw', {}))
        self.task = self.ai.Task(os.path.dirname(os.path.abspath(self.path)), (), on_event=lambda *e: self.q.put(('ev',) + e), lang=lang, **kw)
        return self.task
    @property
    def NOTE_LANG(self):   # 3.20: else the app's own language
        return f"the language the owner wrote his own words in, else {i18n.name()}"

    # -------------------------------------------------- Fix the scene
    def start_fix(self):
        if self.thread and self.thread.is_alive() or not self.html: return None
        self.discard(quiet=True)
        notes = self.note_lines(); self.busy(True); self.write('', clear=True)
        check = getattr(self.app, 'ai_check', None)
        if check is None:
            import frame_check
            kw = dict(getattr(self.app, 'check_kw', {}))
            check = lambda p, cancel=None: frame_check.check(p, cancel=cancel, **kw)
        task = self.new_task(self.NOTE_LANG)
        def run():
            try: r = self.ai.fix_scene(self.path, notes, task=task, check=check, progress=lambda s: self.q.put(('status', s)))
            except Exception as e:
                log.exception('AI fix'); r = dict(ok=False, work=None, error=f'{type(e).__name__}: {e}', summary='', problems=[], rounds=0)
            self.q.put(('fix_done', r))
        self.thread = threading.Thread(target=run, daemon=True); self.thread.start()
        return self.thread
    def fix_done(self, r):
        self.busy(False); self.fix = r
        self.write('\n\n' + (r.get('summary') or '').strip() + '\n')
        has_copy = bool(r.get('work') and os.path.isfile(r['work']))
        if has_copy:
            d = self.ai.diff_lines(self.path, r['work'], 200)
            self.write('\nChanges (- before, + after):\n' + ('\n'.join(d) if d else '(no change)') + '\n')
        if r['ok']:
            self.status.config(text=tr('Fixed in {0} round(s); Seekframe checked the copy: OK. Press Apply to use it.', r['rounds']), foreground='#3fb950')
        else:
            left = r.get('problems') or []
            self.status.config(text=tr('Not fixed: {0}', r.get('error') or '; '.join(left[:3])), foreground='#f85149')
        self.apply_btn.config(state='normal' if has_copy and r.get('error') not in ('stopped',) else 'disabled')
        self.discard_btn.config(state='normal' if has_copy else 'disabled')
        log.info('AI fix %s: ok=%s rounds=%s left=%s error=%s', self.path, r['ok'], r.get('rounds'), r.get('problems'), r.get('error'))
    def apply(self, ask=None):
        r = self.fix
        if not r or not r.get('work') or not os.path.isfile(r['work']): return None
        if not r['ok'] and not (ask or messagebox.askyesno)('Apply fix', 'The fix is not complete (see the message). Use the changed scene anyway?', parent=self.top):
            return None
        bak = self.ai.apply_fix(self.path, r['work']); self.fix = None
        self.apply_btn.config(state='disabled'); self.discard_btn.config(state='disabled')
        self.status.config(text=tr('Applied. The original is kept in {0}', bak), foreground='#3fb950')
        self.result_file = self.path; self.open_btn.config(state='normal')
        try: self.app.ai_applied(self.path)
        except Exception: log.exception('ai_applied')
        return bak
    def discard(self, quiet=False):
        if self.fix and self.fix.get('work'): self.ai.discard(self.fix['work'])
        self.fix = None; self.apply_btn.config(state='disabled'); self.discard_btn.config(state='disabled')
        if not quiet: self.status.config(text=tr('Discarded: the scene is unchanged.'), foreground='')

    # -------------------------------------------------- YouTube text
    def start_meta(self, ask=None):
        if self.thread and self.thread.is_alive() or not self.mp4: return None
        replace = False
        if os.path.isfile(os.path.join(os.path.dirname(self.mp4), 'metadata.txt')):
            a = (ask or messagebox.askyesnocancel)('YouTube text', 'metadata.txt is already next to this video.\n\nYes = replace it '
                                                   '(the old one is kept in .shadow_backup)\nNo = write metadata_2.txt beside it', parent=self.top)
            if a is None: return None
            replace = bool(a)
        notes = '\n'.join(self.note_lines()); self.busy(True); self.write('', clear=True)
        scene = self.path if self.html else None
        task = self.new_task('English')
        def run():
            try: r = self.ai.write_metadata(self.mp4, scene=scene, notes=notes, replace=replace, task=task, progress=lambda s: self.q.put(('status', s)))
            except Exception as e:
                log.exception('AI metadata'); r = dict(ok=False, path=None, text='', summary='', error=f'{type(e).__name__}: {e}')
            self.q.put(('meta_done', r))
        self.thread = threading.Thread(target=run, daemon=True); self.thread.start()
        return self.thread
    def meta_done(self, r):
        self.busy(False)
        if r.get('text'): self.write('\n' + r['text'] + '\n')
        if r['ok']: self.status.config(text=tr('Written: {0}  (YouTube... uses metadata.txt)', r['path']), foreground='#3fb950')
        else: self.status.config(text=tr('No YouTube text: {0}', r.get('error')), foreground='#f85149')
        if r.get('path'): self.result_file = r['path']; self.open_btn.config(state='normal')
        log.info('AI metadata %s: ok=%s path=%s error=%s', self.mp4, r['ok'], r.get('path'), r.get('error'))

    # -------------------------------------------------- common
    def _poll(self):
        try:
            while True:
                m = self.q.get_nowait()
                if m[0] == 'status': self.status.config(text=m[1], foreground='')
                elif m[0] == 'ev':
                    if m[1] == 'text': self.write(m[2])
                    elif m[1] == 'tool': self.write(f'\n[{m[2]}]\n')
                    elif m[1] == 'denied': self.write(f'\n[refused: {m[2]}]\n')
                    elif m[1] == 'status': self.status.config(text=m[2], foreground='')
                elif m[0] == 'fix_done': self.fix_done(m[1])
                elif m[0] == 'meta_done': self.meta_done(m[1])
        except Exception as e:
            if type(e).__name__ != 'Empty': log.exception('AI window')
        try:
            if self.top.winfo_exists(): self.top.after(150, self._poll)
        except tk.TclError:
            pass
    def stop(self):
        if self.task: self.task.stop()
        self.status.config(text=tr('Stopping...'), foreground='')
    def open_result(self):
        if self.result_file: open_path(self.result_file)
    def close(self):
        if self.thread and self.thread.is_alive(): self.stop()
        if self.fix and self.fix.get('work'): self.ai.discard(self.fix['work'])
        self.top.destroy()
class NewVideoDialog:
    """New video (AI) (3.19): an idea -> ai_tasks.new_video() -> a new scene folder under the chosen folder (the narration,
    the voice + word timings when a Kokoro voice is installed, and the scene, checked by Shadow) -> added to the queue.
    The work runs in a thread; this window polls its own queue. app.ai_task_kw / app.ai_check / app.ai_voice: tests."""
    def __init__(self, app):
        import queue
        import ai_tasks
        self.app, self.ai, self.q = app, ai_tasks, queue.Queue()
        self.task = None; self.thread = None; self.result = None
        t = self.top = tk.Toplevel(app); t.title(tr('New video (AI)')); t.transient(app); t.minsize(680, 560)
        f = ttk.Frame(t, padding=14); f.pack(fill='both', expand=True); f.columnconfigure(1, weight=1)
        ttk.Label(f, text=tr('Your idea (any language): what the video is about, and anything it must show or say')).grid(row=0, column=0, columnspan=3, sticky='w')
        self.idea = tk.Text(f, height=4, wrap='word', relief='solid', borderwidth=1, padx=8, pady=6, font='SunValleyBodyFont', undo=True); self.idea.grid(row=1, column=0, columnspan=3, sticky='nsew', pady=(2, 8))
        style_input(self.idea, app.theme == 'dark', hint=tr('Type or paste your idea here...'))   # 3.35: clearly a box to type in
        self.style = tk.StringVar(value=app.cfg_ai.get('style') if app.cfg_ai.get('style') in ai_tasks.styles() else next(iter(ai_tasks.STYLES)))
        self.length = tk.StringVar(value=app.cfg_ai.get('length') if app.cfg_ai.get('length') in ai_tasks.LENGTHS else '1 minute')
        self.voice = tk.BooleanVar(value=app.cfg_ai.get('voice', True))
        self.root = tk.StringVar(value=app.cfg_ai.get('dir') or os.path.join(os.path.expanduser('~'), 'Videos', 'Seekframe scenes'))
        combos = {}
        ttk.Label(f, text=tr('Channel')).grid(row=2, column=0, sticky='w', pady=3)
        self.channel_box = ttk.Combobox(f, state='readonly', width=34); self.channel_box.grid(row=2, column=1, sticky='w', padx=8)
        ch = ttk.Frame(f); ch.grid(row=2, column=2, sticky='w', pady=(0, 3)); self.channel_btns = []
        for text, cmd in (('Add channel...', self.add_channel), ('Edit...', self.edit_channel), ('Remove channel', self.remove_channel)):
            b = ttk.Button(ch, text=tr(text), command=cmd); b.pack(side='left', padx=(0, 6)); self.channel_btns.append(b)
        for r, (lbl, var, vals) in enumerate((('Style', self.style, ai_tasks.styles()), ('Length', self.length, list(ai_tasks.LENGTHS))), start=3):
            ttk.Label(f, text=tr(lbl)).grid(row=r, column=0, sticky='w', pady=3)
            combos[lbl] = i18n.Combo(f, var, vals, width=34); combos[lbl].grid(row=r, column=1, sticky='w', padx=8)
        self.style_box = combos['Style']
        sk = ttk.Frame(f); sk.grid(row=3, column=2, sticky='w')   # 3.60: the user's own skills
        ttk.Button(sk, text=tr('Add skill...'), command=self.add_skill).pack(side='left')
        self.remove_skill_btn = ttk.Button(sk, text=tr('Remove skill'), command=self.remove_skill)
        self.remove_skill_btn.pack(side='left', padx=(6, 0))
        self.style.trace_add('write', lambda *_: self._skill_buttons()); self._skill_buttons()
        self.voice_py = getattr(app, 'ai_voice', None)
        self.voice_cb = ttk.Checkbutton(f, text=tr('English voice + word captions (Kokoro, free, on this PC)'), variable=self.voice)
        self.voice_cb.grid(row=5, column=0, columnspan=2, sticky='w', pady=3)
        self.voice_lbl = ttk.Label(f, text=tr('looking for the voice...'), foreground='#888'); self.voice_lbl.grid(row=5, column=2, sticky='w')
        ttk.Label(f, text=tr('Save scenes in')).grid(row=6, column=0, sticky='w', pady=3)
        ttk.Entry(f, textvariable=self.root).grid(row=6, column=1, sticky='we', padx=8)
        ttk.Button(f, text=tr('Choose...'), command=self.choose_root).grid(row=6, column=2, sticky='w')
        hold = ttk.Frame(f); hold.grid(row=7, column=0, columnspan=3, sticky='w', pady=8)
        self.picker = AIPicker(hold, app, on_change=self._ai_hint); self.picker.frame.pack(anchor='w')
        self.review = tk.BooleanVar(value=app.cfg_ai.get('review', True))   # 3.60: the second look
        ttk.Checkbutton(hold, text=tr('Second look: the AI judges its own frames and improves them (better, slower)'), variable=self.review).pack(anchor='w', pady=(6, 0))
        self.facts = tk.BooleanVar(value=app.cfg_ai.get('facts', True))   # 3.60: the one job that gets web search
        ttk.Checkbutton(hold, text=tr('Check the facts on the web before the voice is made (the AI searches the internet)'), variable=self.facts).pack(anchor='w', pady=(2, 0))
        bt = ttk.Frame(hold); bt.pack(anchor='w', pady=(8, 0))
        self.go_btn = ttk.Button(bt, text=tr('Make the video'), style='Accent.TButton', command=self.start); self.go_btn.pack(side='left')
        self.stop_btn = ttk.Button(bt, text=tr('Stop'), command=self.stop, state='disabled'); self.stop_btn.pack(side='left', padx=(6, 0))
        self.hint_lbl = ttk.Label(bt, text='', foreground='#888'); self.hint_lbl.pack(side='left', padx=(10, 0)); self._ai_hint()
        sr = ttk.Frame(f); sr.grid(row=8, column=0, columnspan=3, sticky='w')
        self.job = None   # job_progress.Job while a video is being made
        self.line = ttk.Frame(sr); self.line.pack(anchor='w')
        self.step_lbl = ttk.Label(sr, text='', justify='left')
        self.working = Working(self.line); self.working.frame.pack(side='left')
        self.status = ttk.Label(self.line, text=''); self.status.pack(side='left', padx=(8, 0))
        self.out = tk.Text(f, height=12, wrap='word', state='disabled', relief='solid', borderwidth=1, padx=8, pady=6, font='SunValleyBodyFont'); self.out.grid(row=9, column=0, columnspan=3, sticky='nsew', pady=(4, 0))
        style_output(self.out, app.theme == 'dark')   # the progress log: flat, nothing to type in
        f.rowconfigure(9, weight=1)
        ab = ttk.Frame(f); ab.grid(row=10, column=0, columnspan=3, sticky='e', pady=(10, 0))
        self.check_btn = ttk.Button(ab, text=tr('Check frames'), command=self.check, state='disabled'); self.check_btn.pack(side='left')
        self.folder_btn = ttk.Button(ab, text=tr('Open folder'), command=self.open_folder, state='disabled'); self.folder_btn.pack(side='left', padx=(6, 0))
        ttk.Button(ab, text=tr('Close'), command=self.close).pack(side='left', padx=(6, 0))
        t.protocol('WM_DELETE_WINDOW', self.close); t.bind('<Escape>', lambda e: self.close())
        dark_titlebar(t, app.theme == 'dark')
        self.channel_box.bind('<<ComboboxSelected>>', lambda e: self.pick_channel(self.channel_box.current()))
        self.channel = None; self.show_channels(app.cfg_ai.get('channel'))
        t.after(150, lambda: t.winfo_exists() and self.idea.focus_set())   # the cursor starts in the idea box
        if self.voice_py is None:   # finding a Python with Kokoro takes a few seconds: not on the UI thread
            threading.Thread(target=lambda: self.q.put(('voice', ai_tasks.find_voice_python(app.cfg_ai.get('voice_python')))), daemon=True).start()
        else:
            self.q.put(('voice', self.voice_py or None))
        self._poll()

    # ---------------------------------------------------------------- channels (3.60)
    def show_channels(self, name=None):
        """Fill the list and choose `name` ('' / unknown = no channel)."""
        self.channels = channels.load(self.app.cfg_ai.get('channels'))
        self.channel_box.config(values=[tr('No channel')] + [p['name'] for p in self.channels])
        names = [p['name'] for p in self.channels]
        self.pick_channel(names.index(name) + 1 if name in names else 0, opening=self.channel is None and name not in names)
    def general_dir(self):
        """Where scenes go without a channel (and for a channel with no folder of its own)."""
        return self.app.cfg_ai.get('dir') or os.path.join(os.path.expanduser('~'), 'Videos', 'Seekframe scenes')
    def pick_channel(self, index, opening=False):
        """0 = no channel. A channel fills in its Style and folder; both can still be changed for one video."""
        was, self.channel = self.channel, self.channels[index - 1] if index > 0 else None
        self.channel_box.current(max(0, index))
        for b in self.channel_btns[1:]: b.config(state='normal' if self.channel else 'disabled')
        if self.channel:
            if self.channel['style'] in self.ai.styles(): self.style.set(self.channel['style'])
            self.root.set(self.channel['dir'] or self.general_dir())
        elif was:   # back to the folder used without a channel
            self.root.set(self.general_dir())
        if not opening:
            self.app.cfg_ai['channel'] = self.channel['name'] if self.channel else ''; self.app.save()
    def add_channel(self):
        return ChannelDialog(self, None)
    def edit_channel(self):
        return ChannelDialog(self, self.channel) if self.channel else None
    def save_channel(self, profile, old=None):
        kept = [p for p in self.channels if p['name'] != old]
        at = next((i for i, p in enumerate(self.channels) if p['name'] == old), len(kept))
        kept.insert(at, profile)
        self.app.cfg_ai['channels'] = kept; self.app.save()
        self.channel = None; self.show_channels(profile['name'])
        self.app.refresh_audio()
    def remove_channel(self):
        p = self.channel
        if not p or not messagebox.askyesno(tr('Remove channel'), tr('Remove the channel "{0}" from Seekframe? Its videos and folders are not touched.', p['name']), parent=self.top): return
        self.app.cfg_ai['channels'] = [x for x in self.channels if x['name'] != p['name']]
        self.show_channels(''); self.app.refresh_audio()

    def choose_root(self):
        d = filedialog.askdirectory(parent=self.top, initialdir=self.root.get())
        if d: self.root.set(d)
    def _skill_buttons(self):   # only an added skill can be removed
        self.remove_skill_btn.config(state='disabled' if self.style.get() in self.ai.STYLES else 'normal')
    def _say(self, text, bad=False):
        self.status.config(text=text, foreground='#f85149' if bad else '#3fb950')
    def add_skill(self):
        start = os.path.join(os.path.expanduser('~'), '.claude', 'skills')
        d = filedialog.askdirectory(parent=self.top, title=tr('Choose a skill folder (it has a SKILL.md)'),
                                    initialdir=start if os.path.isdir(start) else os.path.expanduser('~'))
        if not d: return None
        try:
            name = skills.source_of(d)[1]
            if not messagebox.askyesno(tr('Add skill...'), tr('The AI follows the instructions written in a skill. Add only skills you trust.\n\nAdd "{0}"?', name), parent=self.top):
                return None
            name = skills.add(d, reserved=self.ai.STYLES)
        except ValueError:
            self._say(tr('That folder has no usable SKILL.md (missing, empty or too large).'), bad=True); return None
        except OSError as e:
            self._say(tr('Cannot add that skill: {0}', e), bad=True); return None
        self.style_box.set_values(self.ai.styles()); self.style.set(name); self._say(tr('Skill added: {0}', name))
        return name
    def remove_skill(self):
        name = self.style.get()
        if name in self.ai.STYLES: return
        if not messagebox.askyesno(tr('Remove skill'), tr('Remove the skill "{0}" from Seekframe? The folder it came from is not touched.', name), parent=self.top): return
        skills.remove(name)
        self.style_box.set_values(self.ai.styles()); self.style.set(next(iter(self.ai.STYLES))); self.status.config(text='')
    def write(self, s, clear=False):
        self.out.config(state='normal')
        if clear: self.out.delete('1.0', 'end')
        self.out.insert('end', s); self.out.see('end'); self.out.config(state='disabled')
    def busy(self, on):
        self.go_btn.config(state='disabled' if on else 'normal'); self.stop_btn.config(state='normal' if on else 'disabled')
        if on: self.working.start(); self.step_lbl.config(text=''); self.step_lbl.pack(anchor='w', before=self.line)
        else: self.working.stop(); self.step_lbl.pack_forget()
        self.picker.lock(on)
    def show_step(self):
        s = self.job and self.job.state()
        if not s: return
        self.working.set(None if s['fraction'] is None else max(0.02, s['fraction']))
        text = tr('Step {0} of {1}: {2}', s['step'], s['of'], tr(job_progress.LABELS[s['key']]))
        if s['percent'] is None: more = tr('no time estimate yet: Seekframe learns it from this video')
        elif s['over']: more = tr('longer than usual')
        elif s['left'] < 60: more = tr('{0}% - less than a minute left', s['percent'])
        else: more = tr('{0}% - about {1} min left', s['percent'], int(s['left'] / 60 + 0.5))
        text += '  -  ' + more
        if s['key'] != 'voice' and s['quiet'] >= 180:
            q = int(s['quiet'])
            text += '\n' + tr('Nothing new from {0} for {1} (a long step can be quiet).', self.ai.ai_name(self.engine), f'{q // 60}:{q % 60:02d}')
        if self.step_lbl.cget('text') != text: self.step_lbl.config(text=text)
    def _ai_hint(self):
        if hasattr(self, 'hint_lbl'):
            self.hint_lbl.config(text=tr('{0} writes the script and the scene; Seekframe makes the voice and checks every frame.', self.ai.ai_name()))

    def start(self):
        if self.thread and self.thread.is_alive(): return None
        idea = self.idea.get('1.0', 'end').strip()
        if not idea: self.status.config(text=tr('Write the idea first.'), foreground='#f85149'); return None
        root = self.root.get().strip()
        try: os.makedirs(root, exist_ok=True)
        except OSError as e: self.status.config(text=tr('Cannot use that folder: {0}', e), foreground='#f85149'); return None
        channel = dict(self.channel) if self.channel else None
        self.app.cfg_ai.update(style=self.style.get(), length=self.length.get(), voice=self.voice.get(), review=self.review.get(), facts=self.facts.get())
        if not channel: self.app.cfg_ai['dir'] = root   # a channel's folder never becomes the general one
        self.app.save()
        voice_py = self.voice_py if self.voice.get() else None
        self.busy(True); self.write('', clear=True); self.result = None
        self.check_btn.config(state='disabled'); self.folder_btn.config(state='disabled')
        check = getattr(self.app, 'ai_check', None)
        if check is None:
            import frame_check
            kw = dict(getattr(self.app, 'check_kw', {}))
            check = lambda p, cancel=None: frame_check.check(p, cancel=cancel, sound=True, **kw)
        review = None
        if self.review.get():   # tests give app.ai_review; with a stand-in check there are no real frames to judge
            review = getattr(self.app, 'ai_review', None)
            if review is None and getattr(self.app, 'ai_check', None) is None:
                import functools, quality, frame_check
                narrate = narrate_module()
                full = functools.partial(frame_check.check, **dict(getattr(self.app, 'check_kw', {})))   # takes times / keep_frames
                review = lambda scene, wav, words, duration: quality.review_shots(scene, wav, words, duration, check=full, narrate=narrate)
        self.task = self.ai.Task(root, (), on_event=lambda *e: self.q.put(('ev',) + e), lang='the language of the idea',
                                 **dict(getattr(self.app, 'ai_task_kw', {})))
        seconds = self.ai.LENGTHS[self.length.get()]; self.engine = self.ai.ENGINE
        self.times_key = job_progress.key(self.engine, seconds, bool(voice_py), review is not None)
        facts = bool(voice_py) and self.facts.get()
        self.job = job_progress.Job(job_progress.plan(bool(voice_py), review is not None, channel is not None, bool(voice_py) and seconds > 60,
                                                      shots=True, facts=facts),
                                    job_progress.expected(self.times_key, self.app.cfg_ai.get('timings')))
        args = dict(style=self.style.get(), seconds=seconds, voice=bool(voice_py), voice_py=voice_py, shots=True, fact_check=facts,
                    task=self.task, check=check, review=review, progress=lambda s: self.q.put(('status', s)),
                    stage=lambda k: self.q.put(('stage', k)), channel=channel)
        if channel:   # its 3 thumbnails; tests give app.ai_shoot (a stand-in check draws nothing to take them from)
            shoot = getattr(self.app, 'ai_shoot', None)
            if shoot is None and getattr(self.app, 'ai_check', None) is None:
                import functools, frame_check
                shoot = functools.partial(frame_check.thumbnails, **dict(getattr(self.app, 'check_kw', {})))
            args['shoot'] = shoot
        self.made_for = channel
        if getattr(self.app, 'ai_voice_maker', None): args['voice_maker'] = self.app.ai_voice_maker
        def run():
            try: r = self.ai.new_video(idea, root, **args)
            except Exception as e:
                log.exception('new video'); r = dict(ok=False, scene=None, folder=None, error=f'{type(e).__name__}: {e}', summary='', problems=[])
            self.q.put(('done', r))
        self.thread = threading.Thread(target=run, daemon=True); self.thread.start()
        return self.thread

    def show_facts(self, r):
        """What the web check found; without one, what the AI itself was unsure of (from memory)."""
        c = r.get('checked') or {}
        lines = ''.join(f'- {tr("Wrong") if k == "WRONG" else tr("Not confirmed")}: {said} -> {note}' + (f'  {src}' if src else '') + '\n'
                        for k, said, note, src in c.get('items') or [])
        if c.get('state') == 'ok': self.write('\n' + tr('Facts checked on the web: nothing to correct.') + '\n')
        elif c.get('state') == 'corrected': self.write('\n' + tr('Facts checked on the web. The narration was corrected:') + '\n' + lines)
        elif c.get('state') == 'found': self.write('\n' + tr('Facts to check before publishing:') + '\n' + lines)
        else:
            if c: self.write('\n' + tr('The facts were not checked on the web: {0}', tr(c.get('why') or '')) + '\n')
            if r.get('facts'): self.write('\n' + tr('Facts to check before publishing:') + '\n' + r['facts'].strip() + '\n')

    def done(self, r):
        self.busy(False); self.result = r
        job, self.job = self.job, None
        if job and r.get('ok') and not self.task.stopped:   # only a finished video says how long the steps take
            job.close()
            cut = {'skipped': ('look', 'improve'), 'kept first version': ('improve',)}.get(r.get('review'), ())
            if r.get('publish') == 'failed': cut += ('text',)   # a quick refusal is not how long the texts take
            if (r.get('checked') or {}).get('state') == 'skipped': cut += ('facts',)
            if not r.get('plan'): cut += ('plan',)
            took = {k: v for k, v in job.took.items() if k not in cut}
            self.app.cfg_ai['timings'] = job_progress.learn(self.app.cfg_ai.get('timings'), self.times_key, took); self.app.save()
        if r.get('summary'): self.write('\n\n' + r['summary'].strip() + '\n')
        self.show_facts(r)
        second = {'approved': tr('Second look: the reviewer approved the video.'),
                  'improved': tr('Second look: the scene was changed after these remarks. Watch it: not every point may be solved.'),
                  'kept first version': tr('Second look: the change did not pass the checks, so the first version was kept.'),
                  'skipped': tr('Second look: it could not run; the video was not reviewed.')}
        if r.get('review'): self.write('\n' + second[r['review']] + '\n' + ((r.get('verdict') or '').strip() + '\n' if r.get('verdict') else ''))
        if self.made_for and r.get('publish'):
            name = self.made_for['name']
            done = {'written': tr('YouTube text written for {0} (metadata.txt).', name),
                    'no subtitles': tr('metadata.txt is written, but the Arabic subtitles failed: add them before uploading.'),
                    'failed': tr('The YouTube text could not be written: use AI... > Write YouTube text after rendering.')}[r['publish']]
            if r['publish'] == 'written' and self.made_for['arabic'] and r.get('words'): done += ' ' + tr('Arabic subtitles are ready.')
            self.write('\n' + done + '\n')
        if r.get('short'): self.write(tr('The Short was cut and is in the queue too.') + '\n')
        if r.get('short_note'): self.write(tr('The Short could not be cut: render the full scene in 9:16 instead.') + '\n')
        if r.get('thumbs'): self.write(tr('Thumbnails saved next to the scene: {0}', len(r['thumbs'])) + '\n')
        if r.get('thumb_notes'): self.write(tr('Check the thumbnails:') + '\n' + '\n'.join(f'- {x}' for x in r['thumb_notes']) + '\n')
        scene = r.get('scene')
        if scene and os.path.isfile(scene) and r.get('ok'):
            self.app._add(scene)
            if r.get('short'): self.app._add(r['short'])
            self.app.refresh_audio()
            self.status.config(text=f'Ready: {os.path.basename(scene)} is in the queue ({r.get("duration")} s'
                               + (', with voice + captions' if r.get('words') else '') + '). Look at it, then Render.', foreground='#3fb950')
        elif scene and os.path.isfile(scene):
            left = r.get('problems') or []
            self.status.config(text=tr('Made, but not clean: {0}. Use AI... > Fix, or Check frames.', r.get('error') or '; '.join(left[:2])), foreground='#f85149')
            if r.get('error') != 'stopped': self.app._add(scene); self.app.refresh_audio()
        else:
            self.status.config(text=tr('No video: {0}', r.get('error')), foreground='#f85149')
        st = 'normal' if scene and os.path.isfile(scene) else 'disabled'
        self.check_btn.config(state=st); self.folder_btn.config(state='normal' if r.get('folder') else 'disabled')
        log.info('new video: ok=%s scene=%s rounds=%s left=%s error=%s', r.get('ok'), scene, r.get('rounds'), r.get('problems'), r.get('error'))
    def check(self):
        if self.result and self.result.get('scene'): self.app.check_frames([self.result['scene']])
    def open_folder(self):
        if self.result and self.result.get('folder'): open_path(self.result['folder'])

    def _poll(self):
        import queue as _q
        try:
            while True:
                m = self.q.get_nowait()
                if m[0] == 'status':
                    if self.job: self.job.sign()   # Seekframe's own work (voice, checks) is not the AI being silent
                    self.status.config(text=m[1], foreground='')
                elif m[0] == 'voice':
                    self.voice_py = m[1]
                    if m[1]: self.voice_lbl.config(text=tr('voice found'))
                    else:
                        self.voice.set(False); self.voice_cb.config(state='disabled')
                        self.voice_lbl.config(text=tr('not installed: music only (see the guide to add a voice)'))
                elif m[0] == 'stage':
                    if self.job: self.job.stage(m[1])
                elif m[0] == 'ev':
                    if self.job: self.job.sign()
                    if m[1] == 'text': self.write(m[2])
                    elif m[1] == 'tool': self.write(f'\n[{m[2]}]\n')
                    elif m[1] == 'denied': self.write(f'\n[refused: {m[2]}]\n')
                    elif m[1] == 'status': self.status.config(text=m[2], foreground='')
                elif m[0] == 'done': self.done(m[1])
        except _q.Empty:
            pass
        except Exception:
            log.exception('new video window')
        try:
            if self.top.winfo_exists(): self.show_step(); self.top.after(150, self._poll)
        except tk.TclError:
            pass
    def stop(self):
        if self.task: self.task.stop()
        self.status.config(text=tr('Stopping...'), foreground='')
    def close(self):
        if self.thread and self.thread.is_alive(): self.stop()
        self.top.destroy()


class ChannelDialog:
    """New video > Add channel... / Edit... (3.60): one channel profile (channels.py), saved in the app's settings."""
    def __init__(self, parent, profile=None):
        self.parent, self.old = parent, profile['name'] if profile else None
        p = profile or dict(name='', dir=parent.general_dir(), style=parent.style.get(), ending='', arabic=False, kids=False, ai=True,
                            category='27', template='')
        app = parent.app
        t = self.top = tk.Toplevel(parent.top); t.title(tr('Edit channel') if profile else tr('Add channel...')); t.transient(parent.top)
        t.resizable(False, False)
        f = ttk.Frame(t, padding=14); f.pack(fill='both', expand=True)
        self.name, self.dir = tk.StringVar(value=p['name']), tk.StringVar(value=p['dir'])
        styles = parent.ai.styles()
        self.style = tk.StringVar(value=p['style'] if p['style'] in styles else styles[0])
        self.ending = tk.StringVar(value=p['ending'])
        self.category = tk.StringVar(value=channels.CATEGORIES[p['category']])
        self.template = tk.StringVar(value=p.get('template', ''))
        self.arabic, self.kids, self.ai = (tk.BooleanVar(value=p[k]) for k in ('arabic', 'kids', 'ai'))
        rows = (('Channel name', self.name), ('Save scenes in', self.dir), ('Style', self.style), ('Closing line', self.ending),
                ('YouTube category', self.category))
        for r, (label, var) in enumerate(rows):
            ttk.Label(f, text=tr(label)).grid(row=r * 2, column=0, sticky='w', pady=3)
            if label in ('Style', 'YouTube category'):
                i18n.Combo(f, var, styles if label == 'Style' else list(channels.CATEGORIES.values()), width=34).grid(row=r * 2, column=1, sticky='w', padx=8)
            else: ttk.Entry(f, textvariable=var, width=44).grid(row=r * 2, column=1, sticky='we', padx=8)
        ttk.Button(f, text=tr('Choose...'), command=self.choose).grid(row=2, column=2, sticky='w')
        grey = dict(foreground='#888', wraplength=520, justify='left')
        ttk.Label(f, text=tr('Write it exactly as on YouTube. Finished videos go to the folder of this name under Save to.'), **grey).grid(row=1, column=1, columnspan=2, sticky='w', padx=8)
        ttk.Label(f, text=tr('Optional: the last sentence of every video, in English.'), **grey).grid(row=7, column=1, columnspan=2, sticky='w', padx=8)
        ttk.Label(f, text=tr('Channel template')).grid(row=10, column=0, sticky='w', pady=3)
        ttk.Entry(f, textvariable=self.template, width=44).grid(row=10, column=1, sticky='we', padx=8)
        tb = ttk.Frame(f); tb.grid(row=10, column=2, sticky='w')
        ttk.Button(tb, text=tr('Choose...'), command=self.choose_template).pack(side='left')
        ttk.Button(tb, text=tr('Remove'), command=lambda: self.template.set('')).pack(side='left', padx=(6, 0))
        ttk.Label(f, text=tr('Optional: a scene of your own (one .html file) that every video of this channel starts from.'), **grey).grid(row=11, column=1, columnspan=2, sticky='w', padx=8)
        for r, (label, var) in enumerate((('Arabic subtitles too (.ar.srt)', self.arabic), ('Made for kids', self.kids),
                                          ("Tell YouTube it has altered or synthetic (AI) content", self.ai)), start=12):
            ttk.Checkbutton(f, text=tr(label), variable=var).grid(row=r, column=0, columnspan=3, sticky='w')
        self.msg = ttk.Label(f, text='', foreground='#f85149', wraplength=640, justify='left'); self.msg.grid(row=15, column=0, columnspan=3, sticky='w', pady=(6, 0))
        bt = ttk.Frame(f); bt.grid(row=16, column=0, columnspan=3, sticky='e', pady=(8, 0))
        ttk.Button(bt, text=tr('Save'), style='Accent.TButton', command=self.save).pack(side='left')
        ttk.Button(bt, text=tr('Cancel'), command=t.destroy).pack(side='left', padx=(6, 0))
        t.bind('<Escape>', lambda e: t.destroy()); t.bind('<Return>', lambda e: self.save())
        dark_titlebar(t, app.theme == 'dark')

    def choose(self):
        d = filedialog.askdirectory(parent=self.top, initialdir=self.dir.get() or os.path.expanduser('~'))
        if d: self.dir.set(d)

    def choose_template(self):
        p = filedialog.askopenfilename(parent=self.top, filetypes=[('HTML', '*.html *.htm')])
        if p: self.template.set(p)

    def save(self):
        problem = channels.name_problem(self.name.get(), self.parent.channels, self.old)
        if problem:
            self.msg.config(text={'empty': tr('Write the channel name.'), 'taken': tr('There is a channel with this name already.'),
                                  'bad': tr('This name cannot be a folder name: avoid \\ / : * ? " < > |')}[problem])
            return False
        template = self.template.get().strip()
        if template and not channel_templates.path(template):   # a file the user chose: checked, then copied
            try: template = channel_templates.add(template)
            except (ValueError, OSError) as e:
                self.msg.config(text=tr('This file cannot be a channel template: {0}', e)); return False
        profile = channels.clean(dict(name=self.name.get(), dir=self.dir.get().strip(), style=self.style.get(), ending=self.ending.get(),
                                      arabic=self.arabic.get(), kids=self.kids.get(), ai=self.ai.get(), template=template,
                                      category=next(k for k, v in channels.CATEGORIES.items() if v == self.category.get())))
        self.top.destroy(); self.parent.save_channel(profile, self.old)
        return True


class CloudDialog:
    """3.33 "Cloud...": browse a signed-in cloud account (cloud.py / rclone) and add scenes or videos to the queue.
    A chosen file brings its whole folder (a scene needs the song, voice and pictures next to it) into
    <Videos>\\Seekframe cloud\\<Provider>\\<path>; at the top of an account only the chosen files come (not the whole
    drive). A chosen folder is downloaded and its scenes are added like Add folder. Listing and downloading run in a
    thread; open(path) / add() are the handlers (tests call them with wait=True)."""
    BIG = 1 << 30   # ask before downloading more than 1 GB

    def __init__(self, app, rc=None, accounts=None):
        import cloud
        self.app, self.cloud = app, cloud
        self.rc = rc or cloud.Rclone()
        accts = accounts if accounts is not None else self.rc.accounts()
        self.keys = [k for k, _, _, _ in cloud.PROVIDERS if k in accts]
        self.path = ''; self.items = []; self.busy = False; self.cancel = threading.Event()
        t = self.top = tk.Toplevel(app); t.title(tr('Add from the cloud')); t.transient(app); t.geometry('760x520'); t.minsize(560, 360)
        f = ttk.Frame(t, padding=12); f.pack(fill='both', expand=True)
        top = ttk.Frame(f); top.pack(fill='x')
        self.acct = tk.StringVar(value=cloud.LABEL[self.keys[0]] if self.keys else '')
        self.acct_box = ttk.Combobox(top, textvariable=self.acct, values=[cloud.LABEL[k] for k in self.keys], state='readonly', width=18)
        self.acct_box.pack(side='left'); self.acct_box.bind('<<ComboboxSelected>>', lambda e: self.open(''))
        ttk.Button(top, text=tr('Up'), command=self.go_up).pack(side='left', padx=6)
        self.path_lbl = ttk.Label(top, text='/', foreground='#888'); self.path_lbl.pack(side='left', padx=6)
        box = ttk.Frame(f); box.pack(fill='both', expand=True, pady=8)
        self.tree = ttk.Treeview(box, columns=('size', 'date'), selectmode='extended')
        self.tree.heading('#0', text=tr('Name')); self.tree.heading('size', text=tr('Size')); self.tree.heading('date', text=tr('Modified'))
        self.tree.column('#0', width=420); self.tree.column('size', width=90, anchor='e'); self.tree.column('date', width=140)
        sb = ttk.Scrollbar(box, orient='vertical', command=self.tree.yview); self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side='left', fill='both', expand=True); sb.pack(side='right', fill='y')
        self.tree.bind('<Double-1>', lambda e: self.open_selected())
        self.bar = ttk.Progressbar(f, maximum=1000); self.bar.pack(fill='x')
        bt = ttk.Frame(f); bt.pack(fill='x', pady=(8, 0))
        self.status = ttk.Label(bt, text=tr('Pick a scene, a video or a folder. Its whole folder is downloaded with it.'), foreground='#888')
        self.status.pack(side='left')
        ttk.Button(bt, text=tr('Close'), command=self.close).pack(side='right')
        self.add_btn = ttk.Button(bt, text=tr('Add to queue'), style='Accent.TButton', command=self.add); self.add_btn.pack(side='right', padx=6)
        t.protocol('WM_DELETE_WINDOW', self.close); t.bind('<Escape>', lambda e: self.close())
        dark_titlebar(t, app.theme == 'dark')
        if self.keys: self.open('')
        else: self.status.config(text=tr('Sign in to a cloud account first (Settings > Cloud accounts).'), foreground='#d29922')

    def key(self):
        return next((k for k in self.keys if self.cloud.LABEL[k] == self.acct.get()), None)

    def _bg(self, work, done, wait=False):
        """work() in a thread, done(result or exception) back on the Tk thread; wait=True runs both here (tests)."""
        if wait:
            try: res = work()
            except Exception as e: res = e
            done(res); return
        def run():
            try: res = work()
            except Exception as e: res = e
            try: self.top.after(0, lambda: done(res))
            except Exception: pass
        threading.Thread(target=run, daemon=True).start()

    def open(self, path, wait=False):
        key = self.key()
        if not key: return
        self.status.config(text=tr('Loading...'), foreground='#888')
        def show(res):
            if isinstance(res, Exception):
                self.status.config(text=tr('Could not open the folder: {0}', res), foreground='#f85149'); return
            self.path, self.items = path, res
            self.path_lbl.config(text='/' + path)
            self.tree.delete(*self.tree.get_children())
            for i, d in enumerate(res):
                name = ('📁 ' if d.get('IsDir') else '') + d.get('Name', '')
                size = '' if d.get('IsDir') else _size(d.get('Size', 0))
                self.tree.insert('', 'end', iid=str(i), text=name, values=(size, (d.get('ModTime') or '')[:16].replace('T', ' ')))
            self.status.config(text=tr('{0} items', len(res)), foreground='#888')
        self._bg(lambda: self.rc.listdir(key, path), show, wait)

    def go_up(self):
        if self.path: self.open('/'.join(self.path.split('/')[:-1]))

    def full(self, d):
        return f"{self.path}/{d['Name']}" if self.path else d['Name']

    def open_selected(self):
        sel = self.tree.selection()
        if len(sel) == 1 and self.items[int(sel[0])].get('IsDir'): self.open(self.full(self.items[int(sel[0])]))

    def add(self, wait=False, ask=None):
        """Download what is selected and add it to the queue. Returns the local files added (filled when wait=True)."""
        key = self.key(); items = [self.items[int(i)] for i in self.tree.selection()]
        if not key or not items or self.busy: return []
        okext = self.cloud.SCENE_EXT + self.cloud.MEDIA_EXT
        folders = sorted({self.full(d) for d in items if d.get('IsDir')})
        files = [self.full(d) for d in items if not d.get('IsDir') and os.path.splitext(d['Name'])[1].lower() in okext]
        if not folders and not files:
            self.status.config(text=tr('Pick a scene (.html / .blend), a video or a folder.'), foreground='#d29922'); return []
        # (remote path, local target, one file?): a file brings its whole folder, except at the top of the account
        if files and self.path:
            jobs = [(j, self.cloud.cache_dir(key, j), False) for j in sorted(set(folders) | {self.path})]
        else:
            jobs = [(j, self.cloud.cache_dir(key, j), False) for j in folders] + \
                   [(p, os.path.join(self.cloud.cache_dir(key, ''), os.path.basename(p)), True) for p in files]
        here = self.cloud.cache_dir(key, self.path)
        self.busy = True; self.add_btn.state(['disabled']); self.cancel.clear()
        out = []
        def work():
            sizes = [self.rc.size(key, j)[0] for j, _, _ in jobs]; total = sum(sizes)
            if total > self.BIG and not (ask or (lambda: messagebox.askyesno(tr('Add from the cloud'), tr('This downloads {0}. Continue?', _size(total)), parent=self.top)))():
                return 'no'
            base = 0
            for (j, dest, one), sz in zip(jobs, sizes):
                if wait: prog = lambda a, b: None
                else: prog = lambda a, b, base=base: self.top.after(0, lambda: self.bar.config(value=1000 * (base + a) / max(total, 1)))
                ok, msg = self.rc.copy(f'{key}:{j}', dest, progress=prog, cancel=self.cancel, one_file=one)
                if not ok: raise RuntimeError(msg)
                base += sz
            return 'ok'
        def finish(res):
            self.busy = False; self.add_btn.state(['!disabled']); self.bar.config(value=0)
            if res == 'no': self.status.config(text=tr('Nothing downloaded.'), foreground='#888'); return
            if isinstance(res, Exception):
                self.status.config(text=tr('Download failed: {0}', res), foreground='#f85149'); return
            before = set(self.app.files)
            for p in files: self.app._add(os.path.join(here, os.path.basename(p)))
            for d in folders: self.app.add_folder(self.cloud.cache_dir(key, d), ask=ask)
            out.extend(f for f in self.app.files if f not in before)
            self.status.config(text=tr('{0} added to the queue.', len(out)), foreground='#3fb950')
        self._bg(work, finish, wait)
        return out

    def close(self):
        self.cancel.set()
        try: self.top.destroy()
        except tk.TclError: pass


def _size(n):
    n = float(n or 0)
    for u in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or u == 'GB': return f'{n:.0f} {u}' if u == 'B' else f'{n:.1f} {u}'
        n /= 1024
