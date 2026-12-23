"""Shadow's frame check, shared by tools/check_frames.py (CLI), the app's "Check frames" button and `Shadow.exe --check`:
a contact sheet of a few frames in 16:9 and 9:16 plus the scene's problems, in seconds instead of a full render.
HTML: the installed Chrome via Playwright, the scene's folder served like Shadow does (narration is not attached here);
page errors and whether seek(t) is pure (the same time drawn twice must give the same frame).
.blend: Blender renders the frames (blender_core.preview); no purity check (Blender is deterministic), missing textures /
linked files are problems and "no 9:16 camera" is a note.
The 9:16 frames are drawn as wide as the 16:9 ones, with what YouTube's Shorts player may cover tinted (SAFE_ZONE). It is
for the eye: text is only pixels on a canvas, so nothing here claims to know whether a caption sits in the tint."""
import base64, functools, http.server, io, os, sys, threading, urllib.parse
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


def check(scene, times=None, out=None, only=None, engine='scene', cancel=None, channel='auto', extra_args=()):
    """Contact sheet + problems for one scene. only: None (both) | '16:9' | '9:16'. engine: .blend only.
    cancel: optional threading.Event, checked between frames. channel/extra_args: Chrome options (tests use software WebGL).
    Returns dict(ok, sheet (path or None), problems [str], notes [str], shorts (the sheet has tinted 9:16 tiles)).
    Never raises for a bad scene (it is a problem)."""
    scene = os.path.abspath(scene); times = times or DEFAULT_TIMES
    if scene.lower().endswith('.blend'):
        import blender_core as bc
        res = bc.preview(scene, frames=times.split(','), out=out, only=only, engine=engine)
        ok = bool(res['ok'])
        return dict(ok=ok, sheet=res.get('sheet'), problems=[] if ok else (res.get('problems') or ['no frames rendered']),
                    notes=list(res.get('warnings') or []), shorts=bool(res.get('shorts')))
    from playwright.sync_api import sync_playwright
    from PIL import Image, ImageChops
    d = os.path.dirname(scene)
    blocked, refused = [], []
    class S(http.server.ThreadingHTTPServer):
        def handle_error(self, request, client_address):   # the browser dropping a connection is normal
            if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)): super().handle_error(request, client_address)
    srv = S(('127.0.0.1', 0), functools.partial(rc.SceneHandler, directory=d, page=os.path.basename(scene), refused=refused))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    rows, problems, notes = [], [], []
    sizes = [s for s in ((1920, 1080, '16:9'), (1080, 1920, '9:16')) if not only or s[2] == only]
    decode = lambda u: Image.open(io.BytesIO(base64.b64decode(u.split(',')[1]))).convert('RGB')
    try:
        with sync_playwright() as p:
            kw = dict(args=rc.scene_browser_args(srv.server_address[1], extra_args))
            channel = rc.resolve_channel(channel)
            if channel: kw['channel'] = channel
            b = p.chromium.launch(**kw)
            try:
                for W, H, name in sizes:
                    if cancel is not None and cancel.is_set(): break
                    pg = b.new_page(viewport={'width': 1280, 'height': 720}); errs = []
                    pg.add_init_script(rc.RENDER_INIT_JS)   # the sheet shows what the render will draw (same seed / Date)
                    pg.add_init_script(rc.SCENE_LOCK_JS); rc.watch_network(pg, blocked)
                    pg.on('pageerror', lambda e: errs.append(str(e)))
                    pg.goto(rc.scene_url(os.path.basename(scene), f'render=1&s=4&w={W}&h={H}'))
                    try: pg.wait_for_function('window.__ready===true', timeout=120000)
                    except Exception:
                        problems.append(f'{name}: the scene never became ready {errs[:2]}'); pg.close(); continue
                    dur = pg.evaluate('window.DURATION')
                    if not isinstance(dur, (int, float)) or dur <= 0:
                        problems.append(f'{name}: window.DURATION is not a positive number ({dur!r})'); pg.close(); continue
                    if not pg.evaluate('typeof window.seek === "function"'):
                        problems.append(f'{name}: window.seek(t) is missing'); pg.close(); continue
                    tl = parse_times(times, dur); frames = []
                    for t in tl:
                        if cancel is not None and cancel.is_set(): break
                        u = pg.evaluate(f'(()=>{{window.seek({t});return document.getElementById("c").toDataURL("image/jpeg",0.9)}})()')
                        frames.append((t, decode(u)))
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
            finally:
                b.close()
    except Exception as e:   # Chrome missing, Playwright broken...: one problem line instead of a crash
        problems.append(f'{type(e).__name__}: {(str(e).strip().splitlines() or [""])[0]}')
    finally:
        srv.shutdown()
    sheet = None; img = sheet_image(rows)
    shorts = img is not None and img.info['shorts']
    if img is not None:
        sheet = out or sheet_path(scene)
        try: img.save(sheet, quality=88)
        except OSError as e: problems.append(f'could not write the contact sheet: {e}'); sheet = None
    if rc.scene_blocks(blocked, refused): notes.append(rc.scene_blocks(blocked, refused))
    if cancel is not None and cancel.is_set(): problems.append('cancelled')
    if not rows and not problems: problems.append('no frames drawn')
    return dict(ok=not problems, sheet=sheet, problems=problems, notes=notes, shorts=shorts)
