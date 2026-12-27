"""Shadow's frame check, shared by tools/check_frames.py (CLI), the app's "Check frames" button and `Shadow.exe --check`:
a contact sheet of a few frames in 16:9 and 9:16 plus the scene's problems, in seconds instead of a full render.
HTML: the installed Chrome via Playwright, the scene's folder served like Shadow does (narration is not attached here);
page errors and whether seek(t) is pure (the same time drawn twice must give the same frame).
.blend: Blender renders the frames (blender_core.preview); no purity check (Blender is deterministic), missing textures /
linked files are problems and "no 9:16 camera" is a note.
The 9:16 frames are drawn as wide as the 16:9 ones, with what YouTube's Shorts player may cover tinted (SAFE_ZONE). It is
for the eye: text is only pixels on a canvas, so nothing here claims to know whether a caption sits in the tint."""
import base64, contextlib, functools, http.server, io, os, re, sys, threading, time, urllib.parse
import render_core as rc   # resolve_channel: Chrome, else Edge

DEFAULT_TIMES = '3,25%,50%,75%,end-2'

TILE_H = 260                        # height of a 16:9 tile on the sheet (462x260)
SHORTS_W = round(TILE_H * 16 / 9)   # a 9:16 tile is as wide as a 16:9 one (462x821), so that its text can be read
SHEET_BG = (20, 20, 24)
# What YouTube's player may cover on a 9:16 video, in px of a 1080x1920 frame: Google's "Universal Video Ad Safe Zones"
# diagram (services.google.com/fh/files/misc/universalsafezones-youtube.pdf, read 2026-12-24). It is made for video ADS;
# we found no official figure for ordinary Shorts, so this is the cautious side.
SAFE_ZONE = dict(top=288, bottom=672, left=48, right=192)
TINT, TINT_ALPHA, EDGE = (255, 48, 48), 72, (255, 214, 10)
SHORTS_LEGEND = ("Tinted on 9:16: may be covered by the Shorts player (Google's safe zone for vertical ads: "
                 '{top} px top, {bottom} bottom, {left} left, {right} right of 1080x1920). The tint is only on this sheet.'
                 ).format(**SAFE_ZONE)


# ---- text on the frame (3.60): every fillText on canvas#c is noted with the box it covers, so small / cut / covered text
# can be named. WebGL text and text drawn as paths or on other canvases are not seen.
TEXT_SPY = """(() => { const boxes = window.__textBoxes = [];
  const P = CanvasRenderingContext2D.prototype, fill = P.fillText;
  P.fillText = function (s, x, y, mw) {
    try { if (this.canvas.id === 'c' && this.globalAlpha > 0.6 && String(s).trim()) {
      const m = this.measureText(String(s)), T = this.getTransform(), size = /([0-9.]+)px/.exec(this.font);
      const xs = [], ys = [];
      for (const [px, py] of [[x - m.actualBoundingBoxLeft, y - m.actualBoundingBoxAscent], [x + m.actualBoundingBoxRight, y - m.actualBoundingBoxAscent],
                              [x - m.actualBoundingBoxLeft, y + m.actualBoundingBoxDescent], [x + m.actualBoundingBoxRight, y + m.actualBoundingBoxDescent]]) {
        xs.push(T.a * px + T.c * py + T.e); ys.push(T.b * px + T.d * py + T.f); }
      boxes.push([String(s), Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys), (size ? +size[1] : 0) * Math.hypot(T.c, T.d)]);
    } } catch (e) {}
    return mw === undefined ? fill.call(this, s, x, y) : fill.call(this, s, x, y, mw);
  };
})();"""
CAPTION_BAND = {'16:9': (0.82, 0.94), '9:16': (0.665, 0.735)}   # where captions.js draws, as parts of the height
MIN_TEXT_PX = 32                                                 # at 1080p: smaller is hard to read on a phone


def lint_text(seen, voiced):
    """seen: [(format, W, H, t, boxes)] -> short notes about text that a viewer would struggle with."""
    found = {}
    def add(fmt, kind, key, line): found.setdefault((fmt, kind), {}).setdefault(key, line)
    for fmt, W, H, t, boxes in seen:
        top, bottom = (v * H for v in CAPTION_BAND[fmt])
        for i, (s, x0, y0, x1, y1, px) in enumerate(boxes):
            q = f'"{s[:40]}"'
            px1080 = px * 1080 / min(W, H)
            if 0 < px1080 < MIN_TEXT_PX and len(s.strip()) > 1:
                add(fmt, 'small', s, f'{fmt}: text too small to read on a phone: {q} ({px1080:.0f} px at t={t:.1f}s, use {MIN_TEXT_PX + 8} or more)')
            if x0 < -4 or y0 < -4 or x1 > W + 4 or y1 > H + 4:
                add(fmt, 'cut', s, f'{fmt}: text cut off by the edge of the frame: {q} (t={t:.1f}s)')
            if voiced and y1 > top + 4 and y0 < bottom - 4:
                add(fmt, 'band', s, f'{fmt}: text under the narration captions: {q} (t={t:.1f}s; captions cover y {CAPTION_BAND[fmt][0]:.2f}-{CAPTION_BAND[fmt][1]:.2f} of the height)')
            for o, ax0, ay0, ax1, ay1, _ in boxes[i + 1:]:
                if o == s: continue
                w, h = min(x1, ax1) - max(x0, ax0), min(y1, ay1) - max(y0, ay0)
                small = min((x1 - x0) * (y1 - y0), (ax1 - ax0) * (ay1 - ay0))
                if w > 0 and h > 0 and small > 0 and w * h > 0.25 * small:
                    add(fmt, 'overlap', (s, o), f'{fmt}: texts drawn over each other: {q} and "{o[:40]}" (t={t:.1f}s)')
    return [line for lines in found.values() for line in list(lines.values())[:3]]


def safe_box(w, h):
    """(left, top, right, bottom) of the part of a 9:16 frame of w x h that nothing covers."""
    z = SAFE_ZONE
    return (round(w * z['left'] / 1080), round(h * z['top'] / 1920),
            w - round(w * z['right'] / 1080), h - round(h * z['bottom'] / 1920))


def shade_covered(tile):
    """A copy of a 9:16 tile with everything outside safe_box() tinted (what is under the tint stays readable) and the safe
    box framed from outside, so the safe part itself keeps its pixels."""
    from PIL import Image, ImageDraw
    l, t, r, b = safe_box(*tile.size)
    mask = Image.new('L', tile.size, TINT_ALPHA); ImageDraw.Draw(mask).rectangle((l, t, r - 1, b - 1), fill=0)
    out = Image.composite(Image.new('RGB', tile.size, TINT), tile, mask)
    ImageDraw.Draw(out).rectangle((l - 2, t - 2, r + 1, b + 1), outline=EDGE, width=2)
    return out


def _legend(width):
    """The line that says what the tint means, wrapped to the sheet's width."""
    from PIL import Image, ImageDraw, ImageFont
    try: font = ImageFont.load_default(size=24)
    except (TypeError, ImportError, OSError): font = ImageFont.load_default()   # Pillow before 10.1 has no size / no FreeType
    lines = ['']
    for word in SHORTS_LEGEND.split():
        line = f'{lines[-1]} {word}'.strip()
        if lines[-1] and font.getlength(line) > width - 48: lines.append(word)
        else: lines[-1] = line
    strip = Image.new('RGB', (width, 30 * len(lines) + 8), SHEET_BG); dr = ImageDraw.Draw(strip)
    dr.rectangle((8, 8, 30, 30), fill=(96, 28, 32), outline=EDGE, width=2)
    for i, line in enumerate(lines): dr.text((40, 6 + 30 * i), line, font=font, fill=(230, 230, 230))
    return strip


def sheet_image(rows):
    """rows: [('16:9' | '9:16', [(seconds, PIL image), ...])] -> the contact sheet as one image, None without frames.
    A 9:16 row of portrait frames gets the big tinted tiles and the legend; a 9:16 row of landscape frames (a scene that
    does not read h) is not a Short and is drawn like a 16:9 one. img.info['shorts'] says whether anything is tinted."""
    from PIL import Image, ImageDraw
    strips = []
    for name, frames in rows:
        if not frames: continue
        shorts = name == '9:16' and all(im.height > im.width for _, im in frames)
        if shorts: tiles = [shade_covered(im.resize((SHORTS_W, round(SHORTS_W * im.height / im.width)))) for _, im in frames]
        else: tiles = [im.resize((round(TILE_H * im.width / im.height), TILE_H)) for _, im in frames]
        row = Image.new('RGB', (sum(t.width for t in tiles) + 8 * len(tiles), max(t.height for t in tiles) + 30), SHEET_BG)
        x = 0; dr = ImageDraw.Draw(row)
        for (t, _), tile in zip(frames, tiles):
            row.paste(tile, (x, 30)); dr.text((x + 4, 8), f'{name}  t={t:.1f}s', fill=(230, 230, 230)); x += tile.width + 8
        strips.append((shorts, row))
    if not strips: return None
    width = max(row.width for _, row in strips); parts = []
    for shorts, row in strips:
        if shorts: parts.append(_legend(width))
        parts.append(row)
    img = Image.new('RGB', (width, sum(p.height for p in parts)), SHEET_BG); y = 0
    for p in parts: img.paste(p, (0, y)); y += p.height
    img.info['shorts'] = any(shorts for shorts, _ in strips)
    return img


def parse_times(spec, dur):
    """'3,25%,end-2' -> seconds inside the scene (a number, a percentage of DURATION, or end-N)."""
    out = []
    for s in spec.split(','):
        s = s.strip()
        t = dur * float(s[:-1]) / 100 if s.endswith('%') else dur - float(s[4:]) if s.startswith('end-') else float(s)
        out.append(round(min(max(t, 0.0), max(dur - 1 / 30, 0)), 3))
    return out


def sheet_path(scene):
    """Where the contact sheet goes by default: <scene>.check.jpg next to the scene."""
    return os.path.splitext(os.path.abspath(scene))[0] + '.check.jpg'


@contextlib.contextmanager
def scene_browser(scene, channel='auto', extra_args=(), blocked=None, refused=None):
    """Chrome locked down as a render is (the scene's own server, no other network). Yields open(W, H, spy) ->
    (page, page errors), the page not yet loaded."""
    from playwright.sync_api import sync_playwright
    d = os.path.dirname(scene)
    class S(http.server.ThreadingHTTPServer):
        def handle_error(self, request, client_address):   # the browser dropping a connection is normal
            if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)): super().handle_error(request, client_address)
    srv = S(('127.0.0.1', 0), functools.partial(rc.SceneHandler, directory=d, page=os.path.basename(scene),
                                                refused=[] if refused is None else refused))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            kw = dict(args=rc.scene_browser_args(srv.server_address[1], extra_args))
            channel = rc.resolve_channel(channel)
            if channel: kw['channel'] = channel
            b = p.chromium.launch(**kw)
            def open_page(W, H, spy=False):
                pg = b.new_page(viewport={'width': 1280, 'height': 720}); errs = []
                pg.add_init_script(rc.RENDER_INIT_JS)   # the same seed / Date as the render
                pg.add_init_script(rc.SCENE_LOCK_JS); rc.watch_network(pg, [] if blocked is None else blocked)
                if spy: pg.add_init_script(TEXT_SPY)
                pg.on('pageerror', lambda e: errs.append(str(e)))
                return pg, errs
            try: yield open_page
            finally: b.close()
    finally:
        srv.shutdown()


READY_S = 120        # how long a scene may take to set window.__ready
AFTER_ERROR_S = 15   # ...and how much longer once the page has thrown: a script that did not even start never gets ready


def wait_ready(pg, errs):
    """True once window.__ready is true. A page error alone is not the end (a scene can throw something harmless and
    still load), but it shortens the wait from READY_S to AFTER_ERROR_S."""
    from playwright.sync_api import TimeoutError as NotYet
    end = time.monotonic() + READY_S; failed = False
    while True:
        try: pg.wait_for_function('window.__ready===true', timeout=500); return True
        except NotYet: pass
        except Exception: return False   # the page crashed or was closed
        if errs and not failed: failed = True; end = min(end, time.monotonic() + AFTER_ERROR_S)
        if time.monotonic() >= end: return False


THUMB_AT = (1920, 1080)        # drawn at this size, saved at 1280x720
THUMB_MIN_HEAD = 90            # px at 1080p: the biggest words of a thumbnail


def _thumb_notes(n, boxes, W, H):
    """What is wrong with the words of one thumbnail."""
    out = [line.replace('16:9:', f'thumbnail {n}:', 1) for line in lint_text([('16:9', W, H, 0.0, boxes)], False)]
    out = [re.sub(r' at t=0\.0s,|\(t=0\.0s\)| t=0\.0s', '', line) for line in out]
    biggest = max((px * 1080 / min(W, H) for *_, px in boxes), default=0)
    if boxes and 0 < biggest < THUMB_MIN_HEAD:
        out.append(f'thumbnail {n}: the headline is too small ({biggest:.0f} px): use 140 px or more')
    for s, x0, y0, x1, y1, _ in boxes:
        if x1 > 0.82 * W and y1 > 0.84 * H:
            out.append(f'thumbnail {n}: "{s[:40]}" is in the bottom-right corner, where YouTube shows the length'); break
    return out


def thumbnails(scene, count=3, channel='auto', extra_args=()):
    """The scene's window.drawThumb(n), n = 1..count, each alone on a fresh page. -> dict(images={n: PIL 1280x720},
    problems=[str]). A missing, blank or repeated picture is not returned. Never raises for a bad scene."""
    from PIL import Image, ImageChops
    scene = os.path.abspath(scene); images, problems, small = {}, [], {}
    W, H = THUMB_AT
    try:
        with scene_browser(scene, channel, extra_args) as open_page:
            for n in range(1, count + 1):
                pg, errs = open_page(W, H, spy=True)
                pg.goto(rc.scene_url(os.path.basename(scene), f'render=1&s=4&w={W}&h={H}'))
                if not wait_ready(pg, errs):
                    problems.append(f'thumbnails: the scene never became ready {errs[:2]}'); pg.close(); break
                if not pg.evaluate('typeof window.drawThumb === "function"'):
                    problems.append('window.drawThumb(n) is missing'); pg.close(); break
                try:
                    url, boxes = pg.evaluate(f'(()=>{{const b=window.__textBoxes;if(b)b.length=0;window.drawThumb({n});'
                                             'return [document.getElementById("c").toDataURL("image/png"),b?b.slice(0,200):[]]})()')
                except Exception as e:
                    problems.append(f'thumbnail {n}: drawThumb({n}) failed: {(str(e).strip().splitlines() or [""])[0]}'); pg.close(); continue
                if errs: problems.append(f'thumbnail {n}: page errors {errs[:2]}')
                pg.close()
                img = Image.open(io.BytesIO(base64.b64decode(url.split(',')[1]))).convert('RGB')
                thumb = img.resize((192, 108)); lo, hi = thumb.convert('L').getextrema()
                if hi - lo < 40:
                    problems.append(f'thumbnail {n}: it is blank or nearly one colour'); continue
                same = next((m for m, other in small.items()
                             if sum(ImageChops.difference(thumb, other).convert('L').histogram()[12:]) < 0.05 * 192 * 108), None)
                if same:
                    problems.append(f'thumbnail {n}: it looks the same as thumbnail {same}: make it a different composition'); continue
                problems += _thumb_notes(n, boxes, W, H)
                small[n] = thumb; images[n] = img.resize((1280, 720), Image.LANCZOS)
    except Exception as e:
        problems.append(f'thumbnails: {type(e).__name__}: {(str(e).strip().splitlines() or [""])[0]}')
    return dict(images=images, problems=problems)


# the score at a low sample rate, as a narrated render asks for it (3.60): errors only, nothing is kept
SOUND_JS = """async () => {
  if (typeof window.STYLE_SOUND !== 'function' || !window.SOUND || typeof window.SOUND.renderOffline !== 'function') return;
  await window.SOUND.renderOffline((k) => window.STYLE_SOUND(k), window.DURATION, 8000, {voiceover: true});
}"""


def check(scene, times=None, out=None, only=None, engine='scene', cancel=None, channel='auto', extra_args=(),
          text_notes=True, keep_frames=False, sound=False):
    """Contact sheet + problems for one scene. only: None (both) | '16:9' | '9:16'. engine: .blend only.
    cancel: optional threading.Event, checked between frames. channel/extra_args: Chrome options (tests use software WebGL).
    Returns dict(ok, sheet (path or None), problems [str], notes [str], shorts (the sheet has tinted 9:16 tiles)).
    text_notes: add lint_text() lines to the notes. keep_frames: also return frames = {format: [(t, PIL image)]}.
    sound: also run window.STYLE_SOUND once (drawing never does: a broken score would only fail at Render).
    Never raises for a bad scene (it is a problem)."""
    scene = os.path.abspath(scene); times = times or DEFAULT_TIMES
    if scene.lower().endswith('.blend'):
        import blender_core as bc
        res = bc.preview(scene, frames=times.split(','), out=out, only=only, engine=engine)
        ok = bool(res['ok'])
        return dict(ok=ok, sheet=res.get('sheet'), problems=[] if ok else (res.get('problems') or ['no frames rendered']),
                    notes=list(res.get('warnings') or []), shorts=bool(res.get('shorts')))
    from PIL import Image, ImageChops
    blocked, refused = [], []
    rows, problems, notes, seen = [], [], [], []
    heard = not sound
    sizes = [s for s in ((1920, 1080, '16:9'), (1080, 1920, '9:16')) if not only or s[2] == only]
    decode = lambda u: Image.open(io.BytesIO(base64.b64decode(u.split(',')[1]))).convert('RGB')
    try:
        with scene_browser(scene, channel, extra_args, blocked, refused) as open_page:
            for W, H, name in sizes:
                if cancel is not None and cancel.is_set(): break
                pg, errs = open_page(W, H, spy=text_notes)
                pg.goto(rc.scene_url(os.path.basename(scene), f'render=1&s=4&w={W}&h={H}'))
                if not wait_ready(pg, errs):
                    problems.append(f'{name}: the scene never became ready {errs[:2]}'); pg.close(); continue
                dur = pg.evaluate('window.DURATION')
                if not isinstance(dur, (int, float)) or dur <= 0:
                    problems.append(f'{name}: window.DURATION is not a positive number ({dur!r})'); pg.close(); continue
                if not pg.evaluate('typeof window.seek === "function"'):
                    problems.append(f'{name}: window.seek(t) is missing'); pg.close(); continue
                if not heard:
                    heard = True
                    try: pg.evaluate(SOUND_JS)
                    except Exception as e:
                        problems.append(f'sound: STYLE_SOUND failed: {(str(e).strip().splitlines() or [""])[0]}')
                tl = parse_times(times, dur); frames = []
                for t in tl:
                    if cancel is not None and cancel.is_set(): break
                    u, boxes = pg.evaluate(f'(()=>{{const b=window.__textBoxes;if(b)b.length=0;window.seek({t});'
                                           f'return [document.getElementById("c").toDataURL("image/jpeg",0.9),b?b.slice(0,200):[]]}})()')
                    frames.append((t, decode(u)))
                    if boxes: seen.append((name, W, H, t, boxes))
                mid = tl[len(tl) // 2]
                one = pg.evaluate(f'(()=>{{window.seek({mid});return document.getElementById("c").toDataURL()}})()')
                two = pg.evaluate(f'(()=>{{window.seek(0);window.seek({mid});return document.getElementById("c").toDataURL()}})()')
                if one != two:   # Chrome's GPU canvas can differ by 1-2 levels in a few pixels between draws (measured); that is not impurity
                    im1, im2 = decode(one), decode(two)
                    dif = ImageChops.difference(im1, im2); worst = max(c[1] for c in dif.getextrema())
                    changed = sum(dif.convert('L').point(lambda v: 255 if v > 0 else 0).histogram()[255:]) / (im1.width * im1.height)
                    if worst > 4 or changed > 0.0005:
                        problems.append(f'{name}: seek(t) is NOT pure - the same time drew different frames ({changed:.2%} of pixels, up to {worst} levels: Math.random / real-time state?)')
                    else:
                        notes.append(f'{name}: tiny GPU rounding difference between two draws ({worst} levels, {changed:.4%} of pixels) - fine')
                if errs: problems.append(f'{name}: page errors {errs[:3]}')
                rows.append((name, frames)); pg.close()
    except Exception as e:   # Chrome missing, Playwright broken...: one problem line instead of a crash
        problems.append(f'{type(e).__name__}: {(str(e).strip().splitlines() or [""])[0]}')
    sheet = None; img = sheet_image(rows)
    shorts = img is not None and img.info['shorts']
    if img is not None:
        sheet = out or sheet_path(scene)
        try: img.save(sheet, quality=88)
        except OSError as e: problems.append(f'could not write the contact sheet: {e}'); sheet = None
    if seen: notes += lint_text(seen, os.path.isfile(os.path.splitext(scene)[0] + '.words.json'))
    if rc.scene_blocks(blocked, refused): notes.append(rc.scene_blocks(blocked, refused))
    if cancel is not None and cancel.is_set(): problems.append('cancelled')
    if not rows and not problems: problems.append('no frames drawn')
    res = dict(ok=not problems, sheet=sheet, problems=problems, notes=notes, shorts=shorts)
    if keep_frames: res['frames'] = dict(rows)
    return res
