"""The Schedule page (3.59): every YouTube channel on one calendar (public, scheduled, the next free slot), what needs the
owner's attention, and what is rendered but not uploaded yet. The data comes from releases.py (Seekframe's upload record +
what YouTube says); this module only draws it. Reading YouTube and the folders runs in a thread."""
import datetime as dt, logging, os, threading, webbrowser
import tkinter as tk
from tkinter import ttk
import releases as rl
from i18n import t as tr
log = logging.getLogger('shadow')

DAYS = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')
STALE = dt.timedelta(hours=1)   # opening the page reads YouTube again when the last reading is older
STATE_COLOR = {'public': 'ok', 'unlisted': 'ok', 'sent': 'ok', 'scheduled': 'acc', 'missed': 'err', 'failed': 'err'}
WARN_COLOR = {'clash': 'err', 'missed': 'err', 'failed': 'err', 'same_file': 'err', 'short_first': 'warn', 'duplicate': 'warn',
              'slot_taken': 'warn', 'same_title': 'warn', 'tag_title': 'err', 'past': 'warn', 'nothing_ahead': 'info'}


def round_rect(c, x0, y0, x1, y1, r, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return c.create_polygon(pts, smooth=True, **kw)


class SchedulePage:
    def __init__(self, app, page):
        self.app, self.data, self.busy, self.error, self.tips = app, None, False, '', {}
        self.k = app.winfo_fpixels('1i') / 96
        P = round(14 * self.k)
        cv = tk.Canvas(page, highlightthickness=0, bd=0, height=200, width=200)
        vs = ttk.Scrollbar(page, orient='vertical', command=cv.yview); cv.configure(yscrollcommand=vs.set)
        vs.pack(side='right', fill='y'); cv.pack(side='left', fill='both', expand=True)
        body = ttk.Frame(cv, padding=(P, 2, P, P)); win = cv.create_window(0, 0, window=body, anchor='nw')
        body.bind('<Configure>', lambda e: cv.configure(scrollregion=cv.bbox('all')))
        cv.bind('<Configure>', lambda e: (cv.itemconfigure(win, width=e.width), self._on_width(e.width)))
        def wheel(e):
            if cv.yview() != (0.0, 1.0): cv.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), 'units')
        cv.bind('<Enter>', lambda e: cv.bind_all('<MouseWheel>', wheel)); cv.bind('<Leave>', lambda e: cv.unbind_all('<MouseWheel>'))
        app.scroll_canvases = getattr(app, 'scroll_canvases', []) + [cv]
        self.scroller = cv
        top = ttk.Frame(body); top.pack(fill='x')
        self.refresh_btn = ttk.Button(top, text=tr('Refresh from YouTube'), command=self.refresh); self.refresh_btn.pack(side='left')
        self.status = ttk.Label(top, text='', foreground='#888'); self.status.pack(side='left', padx=10)
        self.grid = tk.Canvas(body, highlightthickness=0, bd=0, height=40, width=200)
        self.grid.pack(fill='x', pady=(P, 2))
        self.grid.bind('<Motion>', self._hover); self.grid.bind('<Leave>', lambda e: self.info.config(text=''))
        self.grid.bind('<Button-1>', self._click)
        self.info = ttk.Label(body, text='', foreground='#888'); self.info.pack(fill='x')
        self.attention = ttk.Frame(body); self.attention.pack(fill='x', pady=(P, 0))
        self.ready_box = ttk.Frame(body); self.ready_box.pack(fill='x', pady=(P, 0))
        self.wrap = []          # labels that follow the page width
        self._width, self._redraw, self._theme = 0, None, app.theme

    # ------------------------------------------------------------ data
    def show(self):
        """The page was opened: draw what is known now, then read YouTube again when that is old."""
        self.load(then=self._auto_refresh)

    def _in_thread(self, work, done):
        box = {}
        def run():
            try: box['r'] = work()
            except Exception as e:
                log.exception('schedule'); box['e'] = e
        th = threading.Thread(target=run, daemon=True); th.start()
        def poll():
            if th.is_alive(): self.app.after(60, poll); return
            done(box.get('r'), box.get('e'))
        self.app.after(60, poll)

    def load(self, then=None):
        import youtube as yt
        out_dir = self.app.out_dir.get()
        def done(data, err):
            if err: self.status.config(text=str(err)); return
            self.data = data; self.render()
            if then: then()
        self._in_thread(lambda: rl.collect(yt, out_dir), done)

    def _auto_refresh(self):
        d = self.data
        stale = [r for r in d['rows'] if r['signed'] and (not r['fetched'] or d['now'] - r['fetched'] > STALE)]
        if stale and not self.busy and not self.error: self.refresh()

    def refresh(self):
        """Read every signed-in channel from YouTube (read-only, a few quota units each) in a thread."""
        import youtube as yt
        if self.busy: return
        signed = yt.channels()
        if not signed:
            self.status.config(text=tr('Sign in to a channel first (YouTube... > Sign in...).')); return
        self.busy = True; self.refresh_btn.config(state='disabled'); self.status.config(text=tr('Reading your channels from YouTube...'))
        def work():
            errors = []
            for c in signed:
                try: rl.refresh_channel(yt, c['id'], c['title'])
                except Exception as e:
                    log.warning('schedule refresh %s: %s', c['title'], e); errors.append(f"{c['title']}: {e}")
            return errors
        def done(errors, err):
            self.busy = False; self.refresh_btn.config(state='normal')
            self.error = '; '.join(errors or ([str(err)] if err else []))
            self.load()
        self._in_thread(work, done)

    # ------------------------------------------------------------ drawing
    def _colors(self): return self.app.HORIZON_COLORS['dark' if self.app.theme == 'dark' else 'light']

    def _on_width(self, width):
        if abs(width - self._width) < 8: return
        self._width = width
        for lb, pad in self.wrap:
            if lb.winfo_exists(): lb.config(wraplength=max(200, width - pad))
        if self._redraw: self.app.after_cancel(self._redraw)
        self._redraw = self.app.after(60, self.draw_grid)

    def paint(self):
        """Theme change: draw again in the new colours."""
        if self.data and self._theme != self.app.theme: self.render()

    def render(self):
        d, self._theme = self.data, self.app.theme
        fetched = [r['fetched'] for r in d['rows'] if r['fetched']]
        if self.busy: text = tr('Reading your channels from YouTube...')
        elif self.error: text = self.error
        elif fetched: text = tr('Read from YouTube: {0}', rl.when_text(min(fetched)))
        elif d['rows']: text = tr('Not read from YouTube yet: this is Seekframe\'s own upload record.')
        else: text = tr('Sign in to your channels (YouTube... > Sign in...), then press Refresh from YouTube.')
        self.status.config(text=text)
        self.wrap = []
        self.draw_grid(); self._render_warnings(); self._render_ready()

    def draw_grid(self):
        self._redraw = None
        c, d = self.grid, self.data
        c.delete('all'); self.tips = {}
        if not d or not d['rows']:
            c.config(height=1); return
        col, k = self._colors(), self.k
        w = max(c.winfo_width(), self._width - round(28 * k), 320)
        label_w = min(round(180 * k), w // 3)
        n = int(max(7, min(18, (w - label_w) // round(44 * k))))
        day_w = (w - label_w) / n
        today = d['now'].astimezone().date()
        first = today - dt.timedelta(days=3 if n >= 10 else 1)
        head_h, row_h, pill_h = round(40 * k), round(52 * k), round(19 * k)
        height = head_h + row_h * len(d['rows']) + round(22 * k)
        c.config(height=height, background=col['surf'])
        x_of = lambda i: label_w + i * day_w
        t_i = (today - first).days
        c.create_rectangle(x_of(t_i), 0, x_of(t_i + 1), head_h + row_h * len(d['rows']), fill=col['acc_dim'], width=0)
        for i in range(n):
            day = first + dt.timedelta(days=i); cx = x_of(i) + day_w / 2
            c.create_text(cx, head_h * 0.3, text=tr(DAYS[day.weekday()]), fill=col['muted'], font='SunValleyCaptionFont')
            c.create_text(cx, head_h * 0.7, text=str(day.day), fill=col['fg'], font='SunValleyBodyFont')
        for r, row in enumerate(d['rows']):
            y = head_h + r * row_h
            c.create_line(0, y, w, y, fill=col['line'])
            c.create_text(round(10 * k), y + row_h / 2, anchor='w', text=row['title'], fill=col['fg'], font='SunValleyBodyFont', width=label_w - round(14 * k))
            days = {}
            for rel in row['rels']:
                if not rel['when'] or rel['state'] not in STATE_COLOR: continue
                local = rel['when'].astimezone()
                i = (local.date() - first).days
                if 0 <= i < n: days.setdefault(i, {}).setdefault(local.strftime('%H:%M'), []).append(rel)
            for slot in row['free']:
                local = slot.astimezone(); i = (local.date() - first).days
                if 0 <= i < n and local.strftime('%H:%M') not in days.get(i, {}):
                    j = len(days.get(i, {}))
                    y0 = y + round(6 * k) + j * (pill_h + round(3 * k))
                    tag = f'free{r}_{i}_{j}'
                    c.create_rectangle(x_of(i) + 2, y0, x_of(i + 1) - 2, y0 + pill_h, outline=col['muted'], dash=(3, 2), tags=(tag,))
                    c.create_text(x_of(i) + day_w / 2, y0 + pill_h / 2, text=local.strftime('%H:%M'), fill=col['muted'], font='SunValleyCaptionFont', tags=(tag,))
                    self.tips[tag] = (tr('{0}: free slot {1}', row['title'], rl.when_text(slot)), None)
            for i, groups in days.items():
                for j, (hm, group) in enumerate(sorted(groups.items())[:2]):
                    group = sorted(group, key=lambda x: x['short'])
                    fulls = [x for x in group if not x['short']]
                    worst = min(group, key=lambda x: {'err': 0, 'acc': 1, 'ok': 2}[STATE_COLOR[x['state']]])
                    color = col[STATE_COLOR[worst['state']]]
                    y0 = y + round(6 * k) + j * (pill_h + round(3 * k))
                    tag = f'p{r}_{i}_{j}'
                    round_rect(c, x_of(i) + 2, y0, x_of(i + 1) - 2, y0 + pill_h, round(7 * k), fill=color if fulls else col['surf'],
                               outline=color, width=1 if fulls else 2, tags=(tag,))
                    c.create_text(x_of(i) + day_w / 2, y0 + pill_h / 2, text=hm, fill=col['acc_fg'] if fulls else col['fg'],
                                  font='SunValleyCaptionFont', tags=(tag,))
                    if fulls and len(group) > len(fulls):   # the Short goes out with it
                        c.create_oval(x_of(i + 1) - round(8 * k), y0 - round(2 * k), x_of(i + 1) - 1, y0 + round(5 * k), fill=col['fg'], outline=color, tags=(tag,))
                    if len(fulls) > 1:   # two episodes in one slot
                        c.create_text(x_of(i) + round(7 * k), y0 + pill_h / 2, text='!', fill=col['acc_fg'], font='SunValleyBodyStrongFont', tags=(tag,))
                    names = ' · '.join((tr('Short: {0}', x['title']) if x['short'] else f"{tr(rl.STATES[x['state']])}: {x['title']}") for x in group)
                    self.tips[tag] = (f"{row['title']} · {rl.when_text(group[0]['when'])} · {names}", group[0]['id'])
        y = head_h + row_h * len(d['rows'])
        c.create_line(0, y, w, y, fill=col['line'])
        x = round(10 * k); ly = y + round(11 * k)
        for label, fill, outline in ((tr('Public'), col['ok'], col['ok']), (tr('Scheduled'), col['acc'], col['acc']),
                                     (tr('Needs attention'), col['err'], col['err']), (tr('Short only'), col['surf'], col['acc']),
                                     (tr('Free slot'), col['surf'], col['muted']), (tr('With its Short'), None, col['fg'])):
            if fill is None: c.create_oval(x + round(2 * k), ly - round(4 * k), x + round(9 * k), ly + round(3 * k), fill=outline, outline=outline)
            else: c.create_rectangle(x, ly - round(5 * k), x + round(10 * k), ly + round(5 * k), fill=fill, outline=outline,
                                     dash=(2, 1) if outline == col['muted'] else None)
            item = c.create_text(x + round(14 * k), ly, anchor='w', text=label, fill=col['muted'], font='SunValleyCaptionFont')
            x = c.bbox(item)[2] + round(14 * k)

    def _tag_at(self, e):
        for item in reversed(self.grid.find_overlapping(e.x, e.y, e.x, e.y)):
            for tag in self.grid.gettags(item):
                if tag in self.tips: return tag
        return None

    def _hover(self, e):
        tag = self._tag_at(e)
        self.info.config(text=self.tips[tag][0] if tag else '')
        self.grid.config(cursor='hand2' if tag and self.tips[tag][1] else '')

    def _click(self, e):
        tag = self._tag_at(e)
        if tag and self.tips[tag][1]: webbrowser.open(f'https://youtu.be/{self.tips[tag][1]}')

    def _heading(self, box, text):
        ttk.Label(box, text=text, font='SunValleyBodyStrongFont').pack(anchor='w', pady=(0, 4))

    def _line(self, box, color, text, buttons=(), detail=''):
        """A row: a colored dot, the text (and a quieter second line; both wrap with the page), buttons on the right."""
        row = ttk.Frame(box); row.pack(fill='x', pady=3)
        dot = tk.Label(row, text='●', foreground=self._colors()[color], background=ttk.Style(self.app).lookup('TFrame', 'background') or None,
                       font='SunValleyBodyFont')
        dot.pack(side='left', anchor='n', padx=(0, 6))
        for label, cmd in reversed(buttons):
            ttk.Button(row, text=label, command=cmd).pack(side='right', anchor='n', padx=(6, 0))
        texts = ttk.Frame(row); texts.pack(side='left', fill='x', expand=True, anchor='w')
        pad = round((60 + 110 * len(buttons)) * self.k)
        for s, muted in ((text, False), (detail, True)):
            if not s: continue
            lb = ttk.Label(texts, text=s, justify='left', foreground='#888' if muted else '')
            lb.pack(anchor='w', fill='x'); self.wrap.append((lb, pad)); lb.config(wraplength=max(200, (self._width or 700) - pad))

    def _render_warnings(self):
        box = self.attention
        for child in box.winfo_children(): child.destroy()
        rows = self.data['rows']
        if not rows: return
        self._heading(box, tr('Needs attention'))
        found = 0
        for row in rows:
            for w in row['warnings']:
                found += 1
                studio = []
                if w['ids']:
                    pick = w['ids'][0]
                    if w['kind'] == 'duplicate':   # the copy that is not public is usually the leftover
                        pick = next((i for i, s in zip(w['ids'], w['states']) if s not in ('public', 'unlisted')), pick)
                    studio = [(tr('Open in Studio'), lambda v=pick: webbrowser.open(f'https://studio.youtube.com/video/{v}/edit'))]
                self._line(box, WARN_COLOR[w['kind']], f"{row['title']}: {rl.text(w, tr)}", studio)
        if not found:
            self._line(box, 'ok', tr('Nothing to fix.') if any(r['complete'] for r in rows) else tr('Press Refresh from YouTube to check your channels.'))

    def _render_ready(self):
        box = self.ready_box
        for child in box.winfo_children(): child.destroy()
        ready = self.data['ready']
        if not ready: return
        self._heading(box, tr('Rendered, not uploaded yet'))
        for e in ready[:12]:
            if e['shorts'] and len(e['mp4s']) > 1: kind = tr('full video + Short')
            elif e['shorts']: kind = tr('Short only')
            else: kind = tr('full video')
            facts, notes, color = [kind], [], 'info'
            for note in e['notes']:
                if color != 'err': color = WARN_COLOR[note['kind']]
                notes.append(rl.text(note, tr))
            if e['publish_at'] and not any(n['kind'] == 'past' for n in e['notes']): facts.append(tr('planned {0}', rl.when_text(e['publish_at'])))
            elif not e['publish_at']: facts.append(tr('no PUBLISH time'))
            if e['suggest']: facts.append(tr('suggested: {0}', rl.when_text(e['suggest'])))
            self._line(box, color, f"{e['channel']} · {e['title']}", detail='\n'.join([' · '.join(facts)] + notes),
                       buttons=[(tr('Upload...'), lambda m=e['mp4s']: self.app.open_youtube_dialog([(p, None) for p in m])),
                                (tr('Folder'), lambda f=e['folder']: self.app.open_folder_path(f))])
