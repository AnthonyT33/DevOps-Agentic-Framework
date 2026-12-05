"""TypeScript lexing and module structure for journey_nextjs.py; nothing here knows App Router rules.

lex() blanks comments and literal interiors. structure() splits a file's top level into named units so that the core
can follow one imported name instead of a whole file. Stdlib only, no ast module, Python 3.8+.

Structure rules (all at bracket depth 0 of the blanked text):
- A declaration (function, class, interface, enum, const/let/var, type) is a symbol; its extent runs from the start of
  the statement to the closing `}` of its body or to the first `;`. `export default function NAME` also gives
  `default` a reference to NAME; an anonymous default function or `export default <expression>;` is the unit
  `default`; `export { a as b }` gives `b` a reference to `a`; `export { a as b } from "./x"` gives `b` a use of
  ("./x", "a").
- Destructuring declarations and names declared more than once are not symbols; their facts go to `module`, which holds
  top-level code outside every symbol and outside import and export-list statements.
- A file whose brackets do not balance, or whose declaration cannot be closed, gets no `symbols` and no `module`.
- A reference is any identifier in a unit's code, `${}` placeholder code included, comments and literal text not. A
  unit's uses are the relative import bindings it references (named, default, or namespace as "*") and its relative
  `import()`/`require()` literals. Type-only imports and exports are ignored.
"""
import bisect
import re

IDENT = r'[A-Za-z_$][\w$]*'
OPEN = '([{'
CLOSE = ')]}'

# ---------------------------------------------------------------- lexing

_CODE_TOKEN = re.compile(r"//|/\*|['\"`]")
_EXPR_TOKEN = re.compile(r"//|/\*|['\"`{}]")


def _blank(out, start, end):
    if out is not None:
        for idx in range(start, end):
            if out[idx] != '\n':
                out[idx] = ' '


def _quoted(text, i, quote, out, lits):
    """A single-line string: it ends at its closing quote or at the newline, whichever comes first."""
    n = len(text)
    k = i + 1
    while k < n and text[k] != quote and text[k] != '\n':
        k += 2 if text[k] == '\\' else 1
    k = min(k, n)
    _blank(out, i + 1, k)
    if k < n and text[k] == quote:
        if lits is not None:
            lits[i] = k + 1
        return k + 1
    return k


def _template(text, i, out, lits, keep):
    n = len(text)
    k = i + 1
    seg = k
    while k < n and text[k] != '`':
        if text[k] == '\\':
            k += 2
        elif text.startswith('${', k):
            if keep:
                _blank(out, seg, k + 2)
            k = _scan(text, k + 2, out if keep else None, None, True, keep)
            if keep:
                seg = k
        else:
            k += 1
    k = min(k, n)
    _blank(out, seg, k)
    if k < n:
        if lits is not None:
            lits[i] = k + 1
        return k + 1
    return k


def _scan(text, i, out, lits, in_expr, keep=False):
    """Walks code from i. With in_expr it stops after the `}` that closes a template placeholder."""
    n = len(text)
    depth = 0
    pattern = _EXPR_TOKEN if in_expr else _CODE_TOKEN
    while i < n:
        m = pattern.search(text, i)
        if not m:
            return n
        i = m.start()
        tok = m.group(0)
        if tok == '//':
            j = text.find('\n', i)
            end = n if j < 0 else j
            _blank(out, i, end)
            i = end
        elif tok == '/*':
            j = text.find('*/', i + 2)
            end = n if j < 0 else j + 2
            _blank(out, i, end)
            i = end
        elif tok == '{':
            depth += 1
            i += 1
        elif tok == '}':
            if depth == 0:
                return i + 1
            depth -= 1
            i += 1
        elif tok == '`':
            i = _template(text, i, out, lits, keep)
        else:
            i = _quoted(text, i, tok, out, lits)
    return n


def lex(text, keep_placeholders=False):
    """Returns (blanked, literals): comments and literal interiors become spaces (newlines kept, quotes kept);
    literals maps the start of each closed string or template to the index after its closing quote. With
    keep_placeholders the code inside `${}` stays visible."""
    out = list(text)
    lits = {}
    _scan(text, 0, out, lits, False, keep_placeholders)
    return ''.join(out), lits


# ---------------------------------------------------------------- brackets

_BRACKETS = re.compile(r'[(){}\[\];]')
_WS = re.compile(r'\s*')


def _ws(s, i):
    return _WS.match(s, i).end()


def match(blanked, i):
    """Index of the bracket that closes the one at i, or -1."""
    depth = 0
    for k in range(i, len(blanked)):
        ch = blanked[k]
        if ch in OPEN:
            depth += 1
        elif ch in CLOSE:
            depth -= 1
            if depth == 0:
                return k
    return -1


def _skip_angles(blanked, k):
    """Index after the `<...>` type-parameter list at k, or -1."""
    depth = 0
    for j in range(k, len(blanked)):
        ch = blanked[j]
        if ch == '<':
            depth += 1
        elif ch == '>' and blanked[j - 1] != '=':
            depth -= 1
            if depth == 0:
                return j + 1
    return -1


def _is_body(blanked, start, pos):
    """A `{` after `:`, `<`, `,`, `|`, `&`, `=`, `(` or `?` opens a type literal, not a body."""
    k = pos - 1
    while k >= start and blanked[k].isspace():
        k -= 1
    return k < start or blanked[k] not in ':<,|&=(?'


_NEXT_DECL = re.compile(r'\n(?:export|import|function|async\s+function|class|const|let|var|type|interface|enum)\b')


def _extent(blanked, i, body):
    """End of the statement that starts at i: after its first depth-0 `;`, or with body after the `}` that closes
    its first body brace. -1 when brackets do not balance, or when a statement without a body runs into a column-0
    declaration before it ends (a missing `;`, or one hidden by a regex literal)."""
    depth = 0
    in_body = False
    prev = i
    for m in _BRACKETS.finditer(blanked, i):
        ch = m.group(0)
        if not body and depth == 0 and _NEXT_DECL.search(blanked, prev, m.start()):
            return -1
        prev = m.end()
        if ch in OPEN:
            if ch == '{' and body and depth == 0 and _is_body(blanked, i, m.start()):
                in_body = True
            depth += 1
        elif ch in CLOSE:
            depth -= 1
            if depth < 0:
                return -1
            if depth == 0 and in_body:
                return m.end()
        elif depth == 0:
            return m.end()
    if depth != 0 or in_body or (not body and _NEXT_DECL.search(blanked, prev)):
        return -1
    return len(blanked)


_CONTINUES = re.compile(r'\s*(?:[.,;:?)\]&|=<>+*%]|else\b|catch\b|finally\b|while\b|\()')


def _plain_end(blanked, i):
    """End of a statement this module does not read: after a depth-0 `;`, or after a `}` that nothing continues."""
    depth = 0
    for m in _BRACKETS.finditer(blanked, i):
        ch = m.group(0)
        if ch in OPEN:
            depth += 1
        elif ch in CLOSE:
            depth -= 1
            if depth < 0:
                return -1
            if depth == 0 and ch == '}' and not _CONTINUES.match(blanked, m.end()):
                return m.end()
        elif depth == 0:
            return m.end()
    return len(blanked) if depth == 0 else -1


# ---------------------------------------------------------------- import and export statements

_FROM = re.compile(r'\bfrom\s*(?=[\'"])')
_FROM_HERE = re.compile(r'\s*from\s*(?=[\'"])')
_IMPORT = re.compile(r'(?<![\w$.])import(?![\w$])(?!\s*[(.])')
_EXPORT_FORM = re.compile(r'(?<![\w$.])export\s*(?P<type>type\b\s*)?(?:(?P<star>\*(?:\s*as\s+' + IDENT
                          + r')?)|(?P<brace>\{))')
_DYNAMIC = re.compile(r'\b(?:require|import)\s*\(\s*(?=[\'"])')
_DEFAULT_IMPORT = re.compile(r'(' + IDENT + r')\s*(?:,\s*|\Z)')
_NAMESPACE = re.compile(r'\*\s*as\s+(' + IDENT + ')')
_SPECIFIER = re.compile(r'(?P<type>type\s+(?!as\b))?(?P<name>' + IDENT + r')(?:\s+as\s+(?P<alias>' + IDENT
                        + r'))?\Z')


def _specifiers(inner):
    """(name, alias or name) for each non-type specifier of a `{ ... }` list."""
    found = []
    for item in inner.split(','):
        m = _SPECIFIER.match(item.strip())
        if m and not m.group('type'):
            found.append((m.group('name'), m.group('alias') or m.group('name')))
    return found


def _relative(spec):
    return spec is not None and spec.startswith('.')


def _import_records(text, blanked, lits):
    """(start, end, kind, spec, items) per import statement: kind 'import' (items are (local, imported)) or
    'effect'. Type-only imports give 'import' with no items."""
    found = []
    for m in _IMPORT.finditer(blanked):
        k = _ws(blanked, m.end())
        if k in lits:
            found.append((m.start(), lits[k], 'effect', text[k + 1:lits[k] - 1], []))
            continue
        f = _FROM.search(blanked, k)
        if not f or f.end() not in lits or ';' in blanked[k:f.start()]:
            continue
        clause = blanked[k:f.start()].strip()
        spec = text[f.end() + 1:lits[f.end()] - 1]
        items = []
        if not re.match(r'type\s+(?!from\b)(?=[{*\w$])', clause) and _relative(spec):
            d = _DEFAULT_IMPORT.match(clause)
            if d:
                items.append((d.group(1), 'default'))
            rest = clause[d.end():] if d else clause
            ns = _NAMESPACE.match(rest)
            if ns:
                items.append((ns.group(1), '*'))
            elif rest.startswith('{'):
                items += [(alias, name) for name, alias in _specifiers(rest[1:rest.rfind('}')])]
        found.append((m.start(), lits[f.end()], 'import', spec, items))
    return found


def _export_records(text, blanked, lits):
    """(start, end, kind, spec, items): 'from' (items are (imported, exported)), 'star', 'list' (items are
    (local, exported)) or 'skip' for a type-only statement."""
    found = []
    for m in _EXPORT_FORM.finditer(blanked):
        if m.group('star'):
            f = _FROM_HERE.match(blanked, m.end())
            if f and f.end() in lits:
                kind = 'skip' if m.group('type') else 'star'
                found.append((m.start(), lits[f.end()], kind, text[f.end() + 1:lits[f.end()] - 1], []))
            continue
        close = match(blanked, m.end() - 1)
        if close < 0:
            continue
        items = [] if m.group('type') else _specifiers(blanked[m.end():close])
        f = _FROM_HERE.match(blanked, close + 1)
        if f and f.end() in lits:
            kind = 'skip' if m.group('type') else 'from'
            found.append((m.start(), lits[f.end()], kind, text[f.end() + 1:lits[f.end()] - 1], items))
        else:
            found.append((m.start(), close + 1, 'skip' if m.group('type') else 'list', None, items))
    return found


def _file_uses(text, blanked, lits, records):
    uses = set()
    for _, _, kind, spec, items in records:
        if not _relative(spec):
            continue
        if kind == 'import':
            uses.update((spec, name) for _, name in items)
        elif kind == 'from':
            uses.update((spec, name) for name, _ in items)
        elif kind in ('effect', 'star'):
            uses.add((spec, '*'))
    for m in _DYNAMIC.finditer(blanked):
        if m.end() in lits and text[m.end() + 1:m.end() + 2] == '.':
            uses.add((text[m.end() + 1:lits[m.end()] - 1], '*'))
    return sorted(uses)


# ---------------------------------------------------------------- declarations

_EXPORT = re.compile(r'export\b\s*')
_DEFAULT = re.compile(r'default\b\s*')
_HEAD = re.compile(
    r'(?:declare\s+)?(?:(?P<fn>(?:async\s+)?function\b\s*\*?)|(?P<blk>(?:abstract\s+)?class\b|interface\b|'
    r'(?:const\s+)?enum\b)|(?P<var>const|let|var)\b|(?P<type>type\b))\s*(?P<name>' + IDENT + ')?')
_TYPE_ALIAS = re.compile(r'\s*[=<]')
_WORD = re.compile(IDENT)


def _declaration(blanked, pos, decls):
    """Reads the statement at pos, appending (name, start, end) to decls. Returns its end, or -1."""
    k = pos
    exported = _EXPORT.match(blanked, k)
    if exported:
        k = exported.end()
    default = _DEFAULT.match(blanked, k) if exported else None
    if default:
        k = default.end()
    head = _HEAD.match(blanked, k)
    name = head.group('name') if head else None
    if head and (head.group('fn') or head.group('blk')) and (name or default):
        k = head.end()
        if blanked.startswith('<', k):
            k = _skip_angles(blanked, k)
            if k < 0:
                return -1
        end = _extent(blanked, k, True)
        if end >= 0:
            decls.append((name or 'default', pos, end))
            if name and default:
                decls.append((None, name, 'default'))
        return end
    if head and head.group('var') and not default:
        end = _extent(blanked, head.end(), False)
        if end >= 0 and name:
            decls.append((name, pos, end))
        return end
    if head and head.group('type') and name and not default and _TYPE_ALIAS.match(blanked, head.end()):
        end = _extent(blanked, head.end(), False)
        if end >= 0:
            decls.append((name, pos, end))
        return end
    if default:
        end = _extent(blanked, k, False)
        if end >= 0:
            decls.append(('default', pos, end))
        return end
    return _plain_end(blanked, pos)


def _walk(blanked, edges):
    """Top-level declarations as (name, start, end), and (None, local, exported) alias entries; None when the file
    cannot be split."""
    decls = []
    pos = _ws(blanked, 0)
    n = len(blanked)
    while pos < n:
        if pos in edges:
            end = edges[pos][1]
            if edges[pos][2] == 'list':
                decls.extend((None, local, exp) for local, exp in edges[pos][4] if local != exp)
        else:
            end = _declaration(blanked, pos, decls)
        if end < 0:
            return None
        pos = _ws(blanked, max(end, pos + 1))
    return decls


# ---------------------------------------------------------------- units

def _merge(spans):
    merged = []
    for s, e in sorted(spans):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(e, merged[-1][1]))
        else:
            merged.append((s, e))
    return merged


def _regions(spans, size):
    out = []
    pos = 0
    for s, e in _merge(spans):
        if s > pos:
            out.append((pos, s))
        pos = max(pos, e)
    if pos < size:
        out.append((pos, size))
    return out


def structure(text, blanked, lits, nav, calls):
    """Adds the per-unit view of a file. nav and calls are lists of (position, fact). Returns {'uses': [...]} plus
    'symbols' ({name: unit}) and 'module' (a unit) when the file can be split; a unit is
    {'nav', 'calls', 'uses', 'refs'}."""
    imports = _import_records(text, blanked, lits)
    exports = _export_records(text, blanked, lits)
    result = {'uses': _file_uses(text, blanked, lits, imports + exports)}
    edges = dict((rec[0], rec) for rec in imports + exports)
    decls = _walk(blanked, edges)
    if decls is None:
        return result
    binds = {}
    for _, _, kind, spec, items in imports:
        if kind == 'import':
            binds.update((local, (spec, name)) for local, name in items)
    counts = {}
    for name, _, extra in decls:
        key = extra if name is None else name
        counts[key] = counts.get(key, 0) + 1
    froms = [(spec, name, exp) for _, _, kind, spec, items in exports if kind == 'from' for name, exp in items]
    for _, _, exp in froms:
        counts[exp] = counts.get(exp, 0) + 1
    names = set(k for k, c in counts.items() if c == 1)
    spans = sorted((s, e, name) for name, s, e in decls if name is not None and name in names)
    code = lex(text, True)[0]

    def unit(regions, own):
        found = {'nav': [], 'calls': [], 'uses': set(), 'refs': set()}
        for s, e in regions:
            for m in _WORD.finditer(code, s, e):
                word = m.group(0)
                if word != own and word != 'default':
                    if word in names:
                        found['refs'].add(word)
                    if word in binds:
                        found['uses'].add(binds[word])
            for m in _DYNAMIC.finditer(code, s, e):
                if m.end() in lits and text[m.end() + 1:m.end() + 2] == '.':
                    found['uses'].add((text[m.end() + 1:lits[m.end()] - 1], '*'))
        return found

    units = dict((name, unit([(s, e)], name)) for s, e, name in spans)
    for name in names:
        units.setdefault(name, {'nav': [], 'calls': [], 'uses': set(), 'refs': set()})
    for name, local, exp in decls:
        if name is not None:
            continue
        if exp in units:
            if local in names:
                units[exp]['refs'].add(local)
            elif local in binds:
                units[exp]['uses'].add(binds[local])
    for spec, name, exp in froms:
        if exp in units and _relative(spec):
            units[exp]['uses'].add((spec, name))
    module = unit(_regions([(s, e) for s, e, _ in spans] + [(r[0], r[1]) for r in imports + exports], len(text)), None)
    starts = [s for s, _, _ in spans]
    for key, facts in (('nav', nav), ('calls', calls)):
        for pos, fact in facts:
            i = bisect.bisect_right(starts, pos) - 1
            home = units[spans[i][2]] if i >= 0 and pos < spans[i][1] else module
            home[key].append(fact)
    for one in list(units.values()) + [module]:
        one['uses'] = sorted(one['uses'])
        one['refs'] = sorted(one['refs'])
    result['symbols'] = units
    result['module'] = module
    return result
