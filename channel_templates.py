"""A channel's own scene template for New video (3.60): one .html scene the videos of that channel start from, in place of
assets/ai_template.html. Added templates are copied to ~/.shadow_templates (env SHADOW_TEMPLATES: tests).

Locked blocks: the lines from one holding `SEEKFRAME-LOCK name` to the one holding `SEEKFRAME-END name` (in any comment
style) are the channel's: Seekframe puts them back after every change the AI makes, so a presenter or a logo stays as drawn.
Placeholders filled when a video is made: {{TITLE}}, {{WORDS_URL}} (the narration's words.json, '' without a voice),
{{DURATION}} (seconds)."""
import os, re, shutil, tempfile

MAX_CHARS = 200_000            # the whole file is pasted to an AI that cannot read files itself
_OPEN = re.compile(r'SEEKFRAME-LOCK[ \t]+([\w-]+)')
_LOCAL = re.compile(r"""<script[^>]+src\s*=\s*["'](?!https?:|data:|//)|\bfrom\s*["']\.{1,2}/|\bimport\s*\(\s*["']\.{1,2}/""", re.I)


def folder():
    return os.environ.get('SHADOW_TEMPLATES') or os.path.join(os.path.expanduser('~'), '.shadow_templates')


def path(name):
    """The stored template's file, or None."""
    if not name or os.path.basename(name) != name: return None
    p = os.path.join(folder(), name)
    return p if os.path.isfile(p) else None


def read(file):
    with open(file, encoding='utf-8-sig') as f: return f.read(MAX_CHARS + 1)


def locks(text):
    """{name: the block, both marker lines included}, in the order they appear. ValueError when a block is not closed, is
    inside another one or a name repeats."""
    out, name, block = {}, None, []
    for line in text.splitlines(True):
        m = _OPEN.search(line)
        if m:
            if name: raise ValueError(f'the locked block "{m.group(1)}" starts inside "{name}"')
            if m.group(1) in out: raise ValueError(f'two locked blocks are named "{m.group(1)}"')
            name, block = m.group(1), []
        if name:
            block.append(line)
            if re.search(r'SEEKFRAME-END[ \t]+' + re.escape(name) + r'(?![\w-])', line):
                out[name] = ''.join(block); name = None
    if name: raise ValueError(f'the locked block "{name}" has no SEEKFRAME-END {name} line')
    return out


def restore(template, scene):
    """The scene with the template's locked blocks back where its marker lines are. -> (text, [names whose markers are
    gone, doubled or broken])."""
    want = locks(template); lost = []
    for name, block in want.items():
        pat = re.compile(r'^[^\n]*SEEKFRAME-LOCK[ \t]+' + re.escape(name) + r'(?![\w-]).*?SEEKFRAME-END[ \t]+'
                         + re.escape(name) + r'(?![\w-])[^\n]*(?:\n|$)', re.M | re.S)
        found = list(pat.finditer(scene))
        if len(found) != 1: lost.append(name); continue
        m = found[0]
        scene = scene[:m.start()] + (block if block.endswith('\n') or m.group(0)[-1] != '\n' else block + '\n') + scene[m.end():]
    return scene, lost


def fill(text, title, words_url, duration):
    safe = ' '.join(re.sub(r'["\'`\\<>{}$]', ' ', title or '').split())[:80]   # it may land inside a JavaScript string
    for key, value in (('{{TITLE}}', safe), ('{{WORDS_URL}}', words_url), ('{{DURATION}}', str(duration))):
        text = text.replace(key, value)
    return text


def problem(file):
    """Why this file cannot be a channel template, or None."""
    if not file or not os.path.isfile(file): return 'the file was not found'
    if not file.lower().endswith(('.html', '.htm')): return 'it is not an .html scene'
    try: text = read(file)
    except (OSError, UnicodeDecodeError) as e: return f'it could not be read ({type(e).__name__})'
    if len(text) > MAX_CHARS: return f'it is too large (over {MAX_CHARS // 1000} thousand characters)'
    if _LOCAL.search(text): return 'it loads files of its own: a template is one file (CDN links are fine)'
    try: locks(text)
    except ValueError as e: return str(e)
    import render_core as rc
    with tempfile.TemporaryDirectory(prefix='shadow_tpl_') as d:
        p = os.path.join(d, 'template.html')
        with open(p, 'w', encoding='utf-8') as f: f.write(fill(text, 'Title', 'template.words.json', 30))
        found = list(rc.contract_problems(p) or [])
    return '; '.join(found[:3]) if found else None


def add(file):
    """Copy a template into Seekframe's folder -> its stored name. ValueError with the reason when it cannot be one.
    A file of the same name and content is reused; a different one gets _2, _3..."""
    why = problem(file)
    if why: raise ValueError(why)
    os.makedirs(folder(), exist_ok=True)
    stem, ext = os.path.splitext(os.path.basename(file)); name, k = stem + ext, 2
    while os.path.exists(os.path.join(folder(), name)):
        if read(os.path.join(folder(), name)) == read(file): return name
        name, k = f'{stem}_{k}{ext}', k + 1
    shutil.copyfile(file, os.path.join(folder(), name))
    return name
