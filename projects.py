"""Project files (.shadow): the queue (scenes in order, each row's narration) and its options as JSON, with paths relative
to the project file. Split out of app.py (3.16); app.py imports these names back."""
import json, os, re
import render_core as rc

PROJECT_EXT = '.shadow'   # project file: the queue + its options (JSON)

PROJECT_VERSION = 1

def _rel(p, base):
    """p relative to base when it is on the same drive (a project folder can be moved / copied), else absolute."""
    try: return os.path.relpath(p, base)
    except ValueError: return p

def write_project(path, data):
    """Save project_data() as JSON; file paths relative to the project's folder. Written via a temp file + rename."""
    base = os.path.dirname(os.path.abspath(path)); rel = lambda p: _rel(p, base) if isinstance(p, str) and p else p
    narr = {rel(f): {k: (rel(v) if k in ('wav', 'words') else v) for k, v in n.items()} for f, n in data['narration'].items()}
    o = dict(data['options']); o['sound_file'] = rel(o.get('sound_file') or '')
    out = dict(shadow_project=PROJECT_VERSION, shadow_version=rc.VERSION, files=[rel(f) for f in data['files']], narration=narr, options=o)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(out, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)

# 3.54: a .shadow file can come from someone else. Looking at a network path (even "does it exist?") makes Windows contact
# that computer and can hand it the user's sign-in hash, so every imported path is judged as TEXT first.
DEVICE = 'device'   # \\.\... or \\?\GLOBALROOT...: never taken from a project file

def network_root(p):
    """'\\\\host\\share' (lower case) for a network path, DEVICE for a device path, None for a local one (a drive letter,
    also a mapped drive the user set up himself, or a relative path). No filesystem access."""
    if not isinstance(p, str): return None
    s = p.strip().strip('"').strip().replace('/', '\\')   # some places strip() a folder before using it
    if s.startswith('\\??\\'): return DEVICE
    if not s.startswith('\\\\'): return None
    parts = [x for x in s[2:].split('\\')]
    if parts and parts[0] in ('?', '.'):
        if parts[0] == '?' and len(parts) > 1 and re.fullmatch(r'[A-Za-z]:', parts[1]): return None   # \\?\C:\...
        if parts[0] == '?' and len(parts) > 3 and parts[1].upper() == 'UNC': parts = parts[2:]
        else: return DEVICE
    host, share = (parts + ['', ''])[:2]
    return f'\\\\{host}\\{share}'.lower()

def _project_paths(data):
    """Every path a project brings with it."""
    o = data['options']
    out = list(data['files']) + [o.get('sound_file'), o.get('save_to')]
    for f, n in data['narration'].items(): out += [f, n.get('wav'), n.get('words')]
    return [p for p in out if isinstance(p, str) and p]

def unapproved_shares(data, trusted):
    """The network shares a project points at that are not in `trusted` (roots as network_root() gives them), sorted."""
    ok = {r for r in trusted if r}
    return sorted({r for r in map(network_root, _project_paths(data)) if r and r != DEVICE and r not in ok})

def without_paths(data, blocked):
    """`data` without every path on a blocked share (or a device path): (clean data, [left-out paths])."""
    blocked = set(blocked) | {DEVICE}; dropped = []
    def keep(p):
        if network_root(p) in blocked:
            if p not in dropped: dropped.append(p)
            return False
        return True
    o = dict(data['options'])
    for k in ('sound_file', 'save_to'):
        if o.get(k) and not keep(o[k]): o.pop(k)
    narr = {f: n for f, n in data['narration'].items() if keep(f) and all([keep(n.get('wav')), keep(n.get('words'))])}
    return dict(files=[f for f in data['files'] if keep(f)], narration=narr, options=o), dropped

def read_project(path):
    """A .shadow file -> dict(files (absolute, in order), narration {file: settings}, options). Raises ValueError when it is
    not a Shadow project."""
    with open(path, encoding='utf-8-sig') as f: d = json.load(f)
    if not isinstance(d, dict) or 'shadow_project' not in d or not isinstance(d.get('files'), list): raise ValueError('not a Seekframe project file')
    base = os.path.dirname(os.path.abspath(path))
    ab = lambda p: os.path.normpath(os.path.join(base, p)) if isinstance(p, str) and p else p
    narr = {ab(f): {k: (ab(v) if k in ('wav', 'words') else v) for k, v in (n or {}).items()} for f, n in (d.get('narration') or {}).items()}
    o = dict(d.get('options') or {}); o['sound_file'] = ab(o.get('sound_file') or '') or ''
    return dict(files=[ab(f) for f in d['files'] if isinstance(f, str)], narration=narr, options=o)
