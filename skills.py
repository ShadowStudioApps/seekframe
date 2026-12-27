"""Skills for New video (AI) (3.60): a skill is a written guide (SKILL.md) that the AI follows. Seekframe keeps its own copy
of each added one in ~/.shadow_skills/<folder>/SKILL.md (env SHADOW_SKILLS: tests) and sends its text with the request,
so it works with whichever AI is chosen. Only the text: scripts in a skill folder are never copied or run."""
import glob, os, re, shutil

MAX_BYTES = 100_000

def root():
    return os.environ.get('SHADOW_SKILLS') or os.path.join(os.path.expanduser('~'), '.shadow_skills')

def read(path):
    """The guide's text, or None when it is missing, empty or too large."""
    try:
        if os.path.getsize(path) > MAX_BYTES: return None
        with open(path, encoding='utf-8-sig', errors='replace') as f: text = f.read()
    except OSError: return None
    return text if text.strip() else None

def name_of(text, fallback):
    """`name:` from the front matter, else the folder's name."""
    m = re.match(r'---\s*\n(.*?)\n---', text, re.S)
    n = m and re.search(r'^name:[ \t]*(.+)$', m.group(1), re.M)
    name = n.group(1).strip().strip('"\'') if n else ''
    name = re.sub(r'[\\/:<>|*?"]+', ' ', name or fallback)   # a name goes into the request: never something like a path
    return ' '.join(name.split())[:60] or 'skill'

def added():
    """{name: path of its SKILL.md}, by name."""
    out = {}
    for p in sorted(glob.glob(os.path.join(glob.escape(root()), '*', 'SKILL.md'))):
        text = read(p)
        if text: out[name_of(text, os.path.basename(os.path.dirname(p)))] = p
    return dict(sorted(out.items(), key=lambda kv: kv[0].lower()))

def source_of(path):
    """A skill folder or its SKILL.md -> (the file, its name). ValueError('missing' | 'bad')."""
    if os.path.isdir(path): path = os.path.join(path, 'SKILL.md')
    if os.path.basename(path).lower() != 'skill.md' or not os.path.isfile(path): raise ValueError('missing')
    text = read(path)
    if not text: raise ValueError('bad')
    return path, name_of(text, os.path.basename(os.path.dirname(os.path.abspath(path))))

def add(path, reserved=()):
    """Copy the guide in; adding a skill with the same name again replaces it. Returns the name it is listed under."""
    src, name = source_of(path)
    text = read(src)
    if name in reserved:      # never hide one of the built-in styles
        name = f'{name} (skill)'
        head = re.match(r'---\s*\n(.*?)\n---[^\n]*\n?', text, re.S)
        text = f'---\nname: {name}\n---\n' + (text[head.end():] if head else text)
    old = added().get(name)
    if old: folder = os.path.dirname(old)
    else:
        base = re.sub(r'[^\w-]+', '_', name).strip('_') or 'skill'
        folder = os.path.join(root(), base); k = 2
        while os.path.exists(folder): folder = os.path.join(root(), f'{base}_{k}'); k += 1
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, 'SKILL.md'), 'w', encoding='utf-8') as f: f.write(text)
    return name

def remove(name):
    """Delete Seekframe's copy (never the folder it was added from)."""
    p = added().get(name)
    if p: shutil.rmtree(os.path.dirname(p), ignore_errors=True)
    return bool(p)

def find_installed(*names):
    """A skill Claude already has on this PC: ~/.claude/skills/<name>, else the newest copy inside an installed plugin."""
    claude = os.path.join(os.path.expanduser('~'), '.claude')
    for n in names:
        p = os.path.join(claude, 'skills', n, 'SKILL.md')
        if os.path.isfile(p): return p
        # '**' skips folders starting with a dot, so plugins/.trash is never used
        found = glob.glob(os.path.join(glob.escape(claude), 'plugins', '**', 'skills', n, 'SKILL.md'), recursive=True)
        if found: return max(found, key=os.path.getmtime)
    return None
