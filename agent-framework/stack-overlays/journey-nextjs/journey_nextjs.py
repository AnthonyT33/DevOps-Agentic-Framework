"""Next.js App Router extractor for journey_map.py.

Everything that knows TypeScript or App Router file rules lives here: comment and string blanking, route files,
navigation targets, backend call sites, relative imports and catalog keys. Stdlib only, no ast module, Python 3.8+.

Contract used by journey_map.py: classify(), analyze(), match_route(), display_target(), resolve_import(),
catalog_names().

Lexing and module structure (per-name `uses`, `symbols`, `module`) live in the sibling journey_ts_scopes.py, loaded by
path.

Next.js rules:
- page.* and route.* files are both `route` nodes (a request handler is a route, so a form post, its redirect and
  its RPC calls read as one journey); the file name tells them apart. layout.* files are `layout` nodes that keep
  their route-group segments, so nested layouts do not collide. A directory starting with `_` is private, and any
  other file name (page.test, not-found, ...) is not a route file.
- An `<a>` or `<form>` contributes its top-level `href=` and `action=` attributes, each one navigation fact whose
  verb is the tag name. `data-action=` and `formAction=` are not read.
- A conditional navigation argument (`c ? "/a" : "/b"`) is one navigation fact per branch; `?.` and `??` are not
  conditionals, a conditional inside a template placeholder is not split, and an unresolvable branch is reported
  unresolved.
- A configured call or backend name is not read when it is a member of another object (`NextResponse.redirect(`,
  `ctx.supabase.rpc(`) or when it is being declared (`function redirectResponse(`).

Known limits (report-only, by design):
- Targets built by a helper (`href={buildHref(x)}`) are reported as unresolved.
- `Location:` header literals in a response are not read.
- Colocated `*.test.ts(x)` files under the scan roots are scanned: the core's exclude matches path prefixes only.
- An unescaped apostrophe in JSX text starts a string that blanks the rest of its line, including an href on it.
- The module-level code of a file imported for a name the reached function never references is not included.
- Parallel, intercepting and catch-all routes are not modelled; a catch-all reads as one dynamic segment.
"""
import importlib.util
import os
import posixpath
import re


def _load_scopes():
    """Loads the sibling journey_ts_scopes.py by path, so sys.path (and PYTHONSAFEPATH) is irrelevant."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'journey_ts_scopes.py')
    spec = importlib.util.spec_from_file_location('journey_ts_scopes', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


scopes = _load_scopes()
lex = scopes.lex
_IDENT = scopes.IDENT
_OPEN = scopes.OPEN
_CLOSE = scopes.CLOSE


# ---------------------------------------------------------------- routes

def classify(stem):
    """stem is a path under the routes root without its extension. Returns ('route'|'layout', pattern) or None."""
    parts = stem.split('/')
    base = parts[-1]
    dirs = parts[:-1]
    if any(d.startswith('_') for d in dirs):
        return None
    if base == 'layout':
        return 'layout', '/' + '/'.join(dirs)
    if base in ('page', 'route'):
        return 'route', '/' + '/'.join(d for d in dirs if not (d.startswith('(') and d.endswith(')')))
    return None


def _segments(pattern):
    return [] if pattern == '/' else pattern[1:].split('/')


def _dynamic(segment):
    return len(segment) > 2 and segment[0] == '[' and segment[-1] == ']'


def match_route(target, patterns):
    """target is a tuple of segments (text, or None for a placeholder). Returns the matching route pattern or None.
    Static beats dynamic at the first position where candidates differ."""
    cands = []
    for pattern in patterns:
        segs = _segments(pattern)
        if len(segs) != len(target):
            continue
        if all(_dynamic(r) if t is None else (_dynamic(r) or r == t) for r, t in zip(segs, target)):
            cands.append(segs)
    for pos in range(len(target)):
        static = [c for c in cands if not _dynamic(c[pos])]
        if static and len(static) < len(cands):
            cands = static
    return ('/' + '/'.join(sorted(cands)[0])) if cands else None


def display_target(target):
    return '/' + '/'.join('${}' if s is None else s for s in target)


# ---------------------------------------------------------------- targets

_CONST = re.compile(r'\bconst\s+(' + _IDENT + r')\s*(?::[^=;\n]+)?=(?!=)')


def _consts(text, blanked, lits):
    """Names bound exactly once with `const NAME = <literal>`: name -> (content, is_template)."""
    count = {}
    found = {}
    for m in _CONST.finditer(blanked):
        name = m.group(1)
        count[name] = count.get(name, 0) + 1
        pos = m.end()
        while pos < len(blanked) and blanked[pos] in ' \t\n':
            pos += 1
        end = lits.get(pos)
        if end is None:
            continue
        tail = end
        while tail < len(blanked) and blanked[tail] in ' \t':
            tail += 1
        if tail >= len(blanked) or blanked[tail] in ';\n,)':
            found[name] = (text[pos + 1:end - 1], text[pos] == '`')
    return dict((k, v) for k, v in found.items() if count[k] == 1)


def _placeholder_end(content, i):
    """Index after the `}` that closes the `{` at i, or -1."""
    depth = 0
    for k in range(i, len(content)):
        if content[k] == '{':
            depth += 1
        elif content[k] == '}':
            depth -= 1
            if depth == 0:
                return k + 1
    return -1


def _parts(content, is_template):
    """Splits literal text from `${...}` placeholders (None). Returns None when a placeholder is unclosed."""
    parts = []
    buf = ''
    i = 0
    while i < len(content):
        if is_template and content.startswith('${', i):
            end = _placeholder_end(content, i + 1)
            if end < 0:
                return None
            if buf:
                parts.append(buf)
                buf = ''
            parts.append(None)
            i = end
        else:
            buf += content[i]
            i += 1
    if buf:
        parts.append(buf)
    return parts


def _target_from(content, is_template, consts):
    if is_template:
        m = re.match(r'\$\{\s*(' + _IDENT + r')\s*\}', content)
        if m:
            bound = consts.get(m.group(1))
            if bound is None:
                return None
            content = bound[0] + content[m.end():]
    parts = _parts(content, is_template)
    if not parts or parts[0] is None or not parts[0].startswith('/'):
        return None
    cut = []
    for part in parts:
        if part is None:
            cut.append(part)
            continue
        stop = min([k for k in (part.find('?'), part.find('#')) if k >= 0] or [len(part)])
        cut.append(part[:stop])
        if stop < len(part):
            break
    segs = []
    cur = []
    for part in cut:
        if part is None:
            cur.append(None)
            continue
        for k, piece in enumerate(part.split('/')):
            if k > 0:
                segs.append(cur)
                cur = []
            if piece:
                cur.append(piece)
    segs.append(cur)
    segs = segs[1:]
    if segs and not segs[-1]:
        segs = segs[:-1]
    if any(len(s) != 1 for s in segs):
        return None
    return tuple(s[0] for s in segs)


def _resolve(text, lits, consts, start, end):
    """The route segments a navigation argument names, or None when it cannot be read statically."""
    expr = text[start:end]
    if start in lits and lits[start] == end:
        return _target_from(expr[1:-1], expr[0] == '`', consts)
    if re.fullmatch(_IDENT, expr):
        bound = consts.get(expr)
        if bound is not None:
            return _target_from(bound[0], bound[1], {})
    return None


def _conditional(blanked, start, end):
    """(question, colon) of the first depth-0 `?` that is not `?.` or `??`, with its matching `:`; or None."""
    depth = 0
    nest = 0
    q = -1
    k = start
    while k < end:
        ch = blanked[k]
        if ch in _OPEN:
            depth += 1
        elif ch in _CLOSE:
            depth -= 1
        elif depth == 0 and ch == '?':
            after = blanked[k + 1:k + 2]
            if after == '?' or (after == '.' and not blanked[k + 2:k + 3].isdigit()):
                k += 2
                continue
            if q < 0:
                q = k
            else:
                nest += 1
        elif depth == 0 and ch == ':' and q >= 0:
            if nest == 0:
                return q, k
            nest -= 1
        k += 1
    return None


def _branches(text, blanked, lits, consts, start, end, branch=False):
    """(expression, target) for each literal branch of a navigation argument; an argument that is not a
    conditional is its own single branch. A branch inside one pair of parentheses is unwrapped first."""
    while start < end and blanked[start].isspace():
        start += 1
    while end > start and blanked[end - 1].isspace():
        end -= 1
    if branch and blanked[start:start + 1] == '(' and scopes.match(blanked, start) == end - 1:
        return _branches(text, blanked, lits, consts, start + 1, end - 1, True)
    cond = _conditional(blanked, start, end)
    if cond is None:
        return [(_flat(text[start:end]), _resolve(text, lits, consts, start, end))]
    return (_branches(text, blanked, lits, consts, cond[0] + 1, cond[1], True)
            + _branches(text, blanked, lits, consts, cond[1] + 1, end, True))


# ---------------------------------------------------------------- call sites

def _first_arg(blanked, pos):
    """Bounds of the first argument of a call whose `(` ends just before pos; None when empty."""
    n = len(blanked)
    while pos < n and blanked[pos].isspace():
        pos += 1
    depth = 0
    k = pos
    while k < n:
        ch = blanked[k]
        if ch in _OPEN:
            depth += 1
        elif ch in _CLOSE:
            if depth == 0:
                break
            depth -= 1
        elif ch == ',' and depth == 0:
            break
        k += 1
    end = k
    while end > pos and blanked[end - 1].isspace():
        end -= 1
    return (pos, end) if end > pos else None


def _dotted(name):
    return r'\s*\.\s*'.join(re.escape(p) for p in name.split('.'))


def _flat(expr):
    return re.sub(r'\s+', ' ', expr).strip()


def _tag_bounds(blanked, pos):
    """End of the opening tag that starts its attributes at pos (index of the closing `>`), or -1."""
    depth = 0
    for k in range(pos, len(blanked)):
        ch = blanked[k]
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
        elif ch == '>' and depth == 0:
            return k
    return -1


def _attr_value(blanked, lits, pos, end, name):
    """Bounds of the expression in a top-level `name=` attribute between pos and end, or None. The name counts
    only when whitespace comes before it."""
    depth = 0
    attr = re.compile(re.escape(name) + r'\s*=\s*')
    k = pos
    while k < end:
        ch = blanked[k]
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
        elif depth == 0 and ch == name[0] and blanked[k - 1].isspace():
            m = attr.match(blanked, k)
            if m:
                v = m.end()
                if v in lits:
                    return v, lits[v]
                if v < len(blanked) and blanked[v] == '{':
                    close = _brace_close(blanked, v)
                    inner = blanked[v + 1:close]
                    return v + 1 + (len(inner) - len(inner.lstrip())), v + 1 + len(inner.rstrip())
                return None
        k += 1
    return None


def _declared_or_member(blanked, start):
    """True when the name at start is a member of another object or the name in a `function` declaration."""
    k = start
    while k > 0 and blanked[k - 1].isspace():
        k -= 1
    if k > 0 and blanked[k - 1] == '.':
        return True
    return re.search(r'(?<![\w$])function$', blanked[:k]) is not None and k < start


def _brace_close(blanked, pos):
    depth = 0
    for k in range(pos, len(blanked)):
        if blanked[k] == '{':
            depth += 1
        elif blanked[k] == '}':
            depth -= 1
            if depth == 0:
                return k
    return len(blanked)


def _imports(text, blanked, lits):
    found = set()
    for pattern in (r'\bfrom\s*(?=[\'"])', r'\bimport\s*(?=[\'"])', r'\b(?:require|import)\s*\(\s*(?=[\'"])'):
        for m in re.finditer(pattern, blanked):
            pos = m.end()
            if pos in lits and text[pos + 1:pos + 2] == '.':
                found.add(text[pos + 1:lits[pos] - 1])
    return sorted(found)


def analyze(text, cfg):
    """Returns {'imports': [spec], 'nav': [(verb, expr, target|None)], 'calls': [(kind, name|None, expr)]}."""
    blanked, lits = lex(text)
    consts = _consts(text, blanked, lits)
    nav = []
    for name in cfg['navigation']['calls']:
        for m in re.finditer(r'(?<![\w$])' + _dotted(name) + r'\s*\(', blanked):
            if _declared_or_member(blanked, m.start()):
                continue
            bounds = _first_arg(blanked, m.end())
            if bounds:
                nav.extend((m.start(), (name.rsplit('.', 1)[-1], expr, target))
                           for expr, target in _branches(text, blanked, lits, consts, *bounds))
    for name in cfg['navigation']['jsx_href']:
        for m in re.finditer(r'<' + re.escape(name) + r'(?![\w$.:-])', blanked):
            end = _tag_bounds(blanked, m.end())
            if end < 0:
                continue
            for attr in ('href', 'action'):
                bounds = _attr_value(blanked, lits, m.end(), end, attr)
                if bounds:
                    nav.extend((m.start(), (name, expr, target))
                               for expr, target in _branches(text, blanked, lits, consts, *bounds))
    calls = []
    for entry in cfg['backend']:
        if 'call' in entry:
            for m in re.finditer(r'(?<![\w$])' + _dotted(entry['call']) + r'\s*\(', blanked):
                if _declared_or_member(blanked, m.start()):
                    continue
                bounds = _first_arg(blanked, m.end())
                if not bounds:
                    continue
                s, e = bounds
                literal = s in lits and lits[s] == e and '${' not in text[s:e]
                calls.append((m.start(), (entry['kind'], text[s + 1:e - 1] if literal else None, _flat(text[s:e]))))
        else:
            pattern = r'(?<![\w$])' + _dotted(entry['member_of']) + r'\s*\.\s*(' + _IDENT + r')\s*\('
            for m in re.finditer(pattern, blanked):
                calls.append((m.start(), (entry['kind'], m.group(1), m.group(1))))
    result = {'imports': _imports(text, blanked, lits), 'nav': [fact for _, fact in nav],
              'calls': [fact for _, fact in calls]}
    result.update(scopes.structure(text, blanked, lits, nav, calls))
    return result


def resolve_import(spec, importer, extensions, exists):
    """The repository path a relative import names (spec + ext, then spec/index + ext), or None."""
    if not spec.startswith('.'):
        return None
    base = posixpath.normpath(posixpath.join(posixpath.dirname(importer), spec))
    if base.startswith('..') or base.startswith('/'):
        return None
    for candidate in [base + ext for ext in extensions] + [base + '/index' + ext for ext in extensions]:
        if exists(candidate):
            return candidate
    return None


# ---------------------------------------------------------------- catalog

def catalog_names(text, start):
    """The keys one level inside the `{` block opened on the line matching start. Raises ValueError."""
    blanked, lits = lex(text)
    m = re.compile(start, re.M).search(blanked)
    if not m:
        raise ValueError('no line matches %r' % start)
    open_at = blanked.find('{', m.start())
    if open_at < 0:
        raise ValueError('no "{" at or after the line matching %r' % start)
    names = set()
    depth = 0
    prev = ''
    k = open_at
    n = len(blanked)
    ident = re.compile(_IDENT)
    while k < n:
        ch = blanked[k]
        if ch in _OPEN:
            depth += 1
        elif ch in _CLOSE:
            depth -= 1
            if depth == 0:
                break
        elif depth == 1 and prev in ('{', ',') and not ch.isspace():
            key = None
            if k in lits:
                tail = lits[k]
                key = text[k + 1:tail - 1]
            else:
                m = ident.match(blanked, k)
                if m:
                    tail = m.end()
                    key = m.group(0)
            if key is not None:
                after = tail
                while after < n and blanked[after].isspace():
                    after += 1
                if after < n and blanked[after] == ':':
                    names.add(key)
                k = tail
                prev = 'k'
                continue
        if not ch.isspace():
            prev = ch
        k += 1
    return sorted(names)
