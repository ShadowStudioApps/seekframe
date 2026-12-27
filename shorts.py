"""A channel video's cut Short (3.60): hook + answer + ending of the full video, 30 to 50 seconds. No Tk, no browser.
The full scene is not written again: the Short is a copy of it with a small block that maps the Short's time to the full
video's, plus its own cut voice and word timings:
  <name>-short.html  <name>-short.wav  <name>-short.words.json   (Format Auto renders it 9:16 as <name>_shorts.mp4)"""
import array, json, os, re, sys, wave
import subtitles

MIN_S, MAX_S = 28, 55          # asked for 30-50; a few seconds either way is still that Short
SKIP_UNDER = 70                # seconds: a "1 minute" video (its voice runs a little over) is its own Short, nothing is cut
FADE_S = 0.03                  # at every cut, in the voice and in the scene's sound
MARK = 'SEEKFRAME-SHORT'
_MARKED = re.compile(r'<!--' + MARK + r' (\{.*?\})-->\s*<script>.*?</script>\s*<!--/' + MARK + r'-->\n?', re.S)
_END = re.compile(r'[.!?]["\')\]]?$')


def plan(words, ranges, duration, entries=()):
    """ranges [[first cue, last cue], ...] (1-based, the cues of subtitles.cues), widened to whole sentences and to whole
    subtitle entries [(first, last), ...] -> [[start, end], ...] in seconds of the full voice. ValueError when the parts do
    not start at the beginning, end at the end and last about 30 to 50 seconds."""
    cues = subtitles.cues(subtitles.words_list(words)); n = len(cues)
    if not isinstance(ranges, list) or not ranges: raise ValueError('"short" is missing')
    ends = sorted({i for i, c in enumerate(cues, 1) if _END.search(c[2])} | {n})
    starts = [1] + [e + 1 for e in ends if e < n]
    wide, last = [], 0
    for r in ranges:
        if not (isinstance(r, list) and len(r) == 2 and all(type(x) is int for x in r) and 1 <= r[0] <= r[1] <= n):
            raise ValueError(f'"short": every part is [first cue, last cue] with cues from 1 to {n}')
        if r[0] <= last: raise ValueError('"short": the parts are in order and do not overlap')
        a, b = r; last = b
        while True:   # a cut never splits a sentence or a subtitle entry
            before = (a, b)
            a = max(s for s in starts if s <= a); b = min(e for e in ends if e >= b)
            for f, l in entries:
                if f <= b and l >= a: a, b = min(a, f), max(b, l)
            if (a, b) == before: break
        while wide and a <= wide[-1][1] + 1:   # parts that now touch are one part
            prev = wide.pop(); a, b = min(a, prev[0]), max(b, prev[1])
        wide.append([a, b])
    if wide[0][0] != 1: raise ValueError('"short": the first part starts at cue 1 (the hook)')
    if wide[-1][1] != n: raise ValueError(f'"short": the last part ends at cue {n} (the ending)')
    segs = []
    for a, b in wide:
        start = 0.0 if a == 1 else max(cues[a - 2][1], cues[a - 1][0] - 0.2)
        end = duration if b == n else min(cues[b][0], cues[b - 1][1] + 0.25)
        segs.append([round(start, 3), round(end, 3)])
    total = seconds(segs)
    if not MIN_S <= total <= MAX_S: raise ValueError(f'"short": the parts last {total:.0f} seconds, choose 30 to 50')
    return segs


def seconds(segs):
    return round(sum(b - a for a, b in segs), 3)


def _moved(t_start, t_end, segs):
    """A span of the full video -> the same span in Short time, or None when it was cut out."""
    off = 0.0
    for a, b in segs:
        if a - 0.01 <= t_start < b:
            return round(max(0.0, t_start - a) + off, 3), round(min(t_end, b) - a + off, 3)
        off += b - a
    return None


def cut_words(words, segs):
    out = []
    for w in subtitles.words_list(words):
        t = _moved(w['s'], w['e'], segs)
        if t: out.append({**w, 's': t[0], 'e': t[1]})
    return out


def cut_lines(lines, segs):
    """Subtitle lines [(start, end, text)] of the full video -> those of the Short."""
    return [(*t, text) for s, e, text in lines for t in [_moved(s, e, segs)] if t]


def cut_wav(src, dst, segs):
    """The voice of the Short: the same parts of src, joined with short fades. 16-bit WAV (what the voice maker writes)."""
    with wave.open(src, 'rb') as w:
        ch, width, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
        if width != 2: raise ValueError('the voice is not a 16-bit WAV')
        data = array.array('h', w.readframes(w.getnframes()))
    if sys.byteorder == 'big': data.byteswap()
    total, fade, out = len(data) // ch, int(FADE_S * rate), array.array('h')
    for k, (a, b) in enumerate(segs):
        i, j = int(a * rate), int(b * rate)
        part = data[i * ch:min(j, total) * ch]
        part.extend([0] * ((j - i) * ch - len(part)))   # the video runs a little past the voice: silence
        n = j - i
        for f in range(min(fade, n)):
            g = f / fade
            for c in range(ch):
                if k: part[f * ch + c] = int(part[f * ch + c] * g)
                if k < len(segs) - 1: part[(n - 1 - f) * ch + c] = int(part[(n - 1 - f) * ch + c] * g)
        out.extend(part)
    if sys.byteorder == 'big': out.byteswap()
    with wave.open(dst, 'wb') as w:
        w.setnchannels(ch); w.setsampwidth(2); w.setframerate(rate); w.writeframes(out.tobytes())


# The block. It runs after the scene's own script and before Seekframe's narration block, so the captions draw in Short time
# over a picture drawn in full-video time. window.DURATION is the Short's length from outside, and the full video's while the
# scene's own seek / sound code runs (a fade at the end of the video stays at the end of the video).
_SCRIPT = """(function(){
 const SEGS=%s, LEN=SEGS.reduce((n,p)=>n+p[1]-p[0],0);
 const at=(t)=>{ let off=0; for(let i=0;i<SEGS.length;i++){ const a=SEGS[i][0], b=SEGS[i][1];
   if(t<off+(b-a)||i===SEGS.length-1) return a+Math.min(t-off,b-a); off+=b-a; } return t; };
 let full=window.DURATION, inside=0;
 Object.defineProperty(window,'DURATION',{configurable:true,enumerable:true,get(){return inside?full:LEN;},set(v){full=v;}});
 const whole=(f)=>function(){ inside++; try{ return f.apply(this,arguments); } finally{ inside--; } };
 let seek; const before=window.seek;
 if(typeof before!=='function') throw new Error('the Short needs window.seek set as the page loads');   // the captions wrap it next
 Object.defineProperty(window,'seek',{configurable:true,enumerable:true,get(){return seek;},
   set(f){ const g=whole(f); seek=(t)=>g.call(window,at(t)); }});
 window.seek=before;
 window.THUMBNAIL_T=1.5;
 const S=window.SOUND;
 if(!S||typeof S.renderOffline!=='function') throw new Error('the Short needs the scene\\'s SOUND kit');
 const render=S.renderOffline;
 S.renderOffline=async function(fn,duration,sr,opts){     // the whole score, then the same parts of it
   const r=await render.call(S,whole(fn),full,sr,opts), rate=r.sr||sr||48000, fade=Math.round(rate*%s);
   const frames=Math.ceil(LEN*rate), out=new Float32Array(frames*2); let to=0, peak=0;
   SEGS.forEach((p,k)=>{ const from=Math.round(p[0]*rate), n=Math.round(p[1]*rate)-from;
     for(let i=0;i<n&&to+i<frames;i++){ let g=1; if(k>0&&i<fade) g=i/fade; if(k<SEGS.length-1&&n-i<fade) g=Math.min(g,(n-i)/fade);
       for(let c=0;c<2;c++){ const v=(r.inter[2*(from+i)+c]||0)*g; out[2*(to+i)+c]=v; peak=Math.max(peak,Math.abs(v)); } }
     to+=n; });
   return {inter:out,peak:peak,frames:frames,sr:rate}; };
})();"""


def paths(scene):
    """(the Short's scene, voice, word timings) beside the full scene."""
    base, ext = os.path.splitext(scene)
    return base + '-short' + ext, base + '-short.wav', base + '-short.words.json'


def marked(html):
    """{'segs': [...], 'seconds': n} of a Short scene, or None."""
    m = _MARKED.search(html or '')
    if not m: return None
    try:
        d = json.loads(m.group(1))
        return d if float(d['seconds']) > 0 and d['segs'] else None
    except (ValueError, KeyError, TypeError):
        return None


def write_scene(scene, segs):
    """<name>-short.html from the full scene as it is now. -> its path."""
    with open(scene, encoding='utf-8', newline='') as f: html = f.read()
    info = json.dumps({'segs': segs, 'seconds': seconds(segs)})
    block = (f'<!--{MARK} {info}-->\n<script>\n' + _SCRIPT % (json.dumps(segs), FADE_S) + f'\n</script>\n<!--/{MARK}-->\n')
    i = html.rfind('</body>')
    out = paths(scene)[0]
    with open(out, 'w', encoding='utf-8', newline='') as f: f.write(html[:i] + block + html[i:] if i >= 0 else html + '\n' + block)
    return out


def rebuild(scene):
    """The full scene changed (AI... > Fix): write its Short again with the same cuts. -> the path, or None."""
    short = paths(scene)[0]
    try:
        with open(short, encoding='utf-8') as f: info = marked(f.read())
    except OSError: return None
    return write_scene(scene, info['segs']) if info else None
