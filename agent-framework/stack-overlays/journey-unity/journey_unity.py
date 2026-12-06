"""Unity (C#) extractor for journey_map.py. Needs backbone_csharp.py (the backbone-csharp overlay) in the same folder.

Definitions:
- Screen: a file under the routes root whose name ends in Panel or View (case-sensitive, longer than the suffix).
  Its route is "/" + the file name; folders are dropped.
- Navigation edge: a construction `new <qualifier.>NamePanel(`, whose verb is the enclosing type member ("new" when
  there is none), or a configured navigation call whose first argument is a plain "..." literal.
- Backend call: a configured `member_of` or `call` spelling.
- Import: any identifier starting A-Z, resolved to <Identifier><extension> in the importer's folder or a parent.

Limits: an edge reached through a callback is credited to the file holding the construction, not to the screen that
invokes the callback. A type declared in a file of another name, or only in a sibling folder, is not followed.
Target-typed `new(...)`, construction without `(`, generic panel types, navigation.jsx_href and backend catalogs are
not supported. A comment inside a verbatim interpolation hole can confuse the lexer.

Comments, strings, chars and preprocessor lines are blanked before matching.
"""
import importlib.util
import os
import posixpath
import re


def _load_lexer():
    """Loads backbone_csharp.py (it provides blank_csharp) from this file's own folder, so sys.path settings do not
    matter. In this repository's layout it sits in the sibling backbone-csharp overlay folder, which is tried second."""
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.path.join(here, 'backbone_csharp.py'),
                 os.path.join(here, os.pardir, 'backbone-csharp', 'backbone_csharp.py')):
        if os.path.isfile(path):
            spec = importlib.util.spec_from_file_location('journey_unity_lex', path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module.blank_csharp
    raise ImportError('backbone_csharp.py not found next to journey_unity.py; copy it from stack-overlays/backbone-csharp/')


_blank_csharp = _load_lexer()

_SCREEN_SUFFIXES = ('Panel', 'View')
_NAME = r'[^\W\d]\w*'
_IDENTIFIER = re.compile(r'\A' + _NAME + r'\Z')
_IMPORT = re.compile(r'(?<!\w)[A-Z]\w*')
_CONSTRUCTION = re.compile(r'(?<![\w@])new\s+(' + _NAME + r'(?:\s*(?:\.|::)\s*' + _NAME + r')*)\s*\(')
_LEADING_TRIVIA = re.compile(r'(?:\s|//[^\n]*|/\*.*?\*/)*', re.S)
_PLAIN_LITERAL = re.compile(r'"((?:[^"\\\n]|\\.)*)"\Z')


# ---------------------------------------------------------------- screens and targets

def classify(stem):
    """stem is a path under the routes root without its extension. Returns ('route', pattern) or None."""
    base = stem.rsplit('/', 1)[-1]
    if any(base.endswith(suffix) and len(base) > len(suffix) for suffix in _SCREEN_SUFFIXES):
        return 'route', '/' + base
    return None


def match_route(target, patterns):
    pattern = '/' + target
    return pattern if pattern in patterns else None


def display_target(target):
    return '/' + target


def resolve_import(spec, importer, extensions, exists):
    """The nearest <spec><extension> file from the importer's folder up to the repository root, or None."""
    if not _IDENTIFIER.match(spec):
        return None
    folder = posixpath.dirname(importer)
    while True:
        for extension in extensions:
            candidate = posixpath.join(folder, spec + extension)
            if exists(candidate):
                return candidate
        if not folder:
            return None
        folder = posixpath.dirname(folder)


def catalog_names(text, start):
    raise ValueError('the unity extractor has no catalog support')


# ---------------------------------------------------------------- enclosing members

_STRUCTURE = re.compile(r'[{}()\[\];=]')
_ASSIGN_NEXT = re.compile(r'\s*=')
_WHERE = re.compile(r'\bwhere\b')
_TYPE_HEADER = re.compile(r'(?<![\w@])(?:class|struct|interface|record|enum|namespace)\s+[^\W\d]')
_HEADER_TOKEN = re.compile(_NAME + r'|[<>\[\](){=]')
_MODIFIERS = frozenset(('public', 'private', 'protected', 'internal', 'static', 'readonly', 'override', 'virtual',
                        'abstract', 'sealed', 'async', 'unsafe', 'new', 'extern', 'partial', 'required', 'ref'))


def _without_attributes(header):
    text = header.lstrip()
    while text.startswith('['):
        depth = 0
        for index, char in enumerate(text):
            depth += {'[': 1, ']': -1}.get(char, 0)
            if depth == 0:
                break
        if depth:
            return ''
        text = text[index + 1:].lstrip()
    return text


def _is_type_header(header):
    # A `where T : class where U : ...` constraint would otherwise read as a type declaration.
    return bool(_TYPE_HEADER.search(_WHERE.split(_without_attributes(header))[0]))


def _member_name(header):
    """The name a type member declares: the last identifier before its parameter list, `=`, body or end."""
    name = None
    depth = 0
    for token in _HEADER_TOKEN.findall(_without_attributes(header)):
        if token == '(':
            # A parenthesis that follows no name opens a tuple type, not a parameter list.
            if depth == 0 and name is not None and name not in _MODIFIERS:
                return name
            depth += 1
        elif token in ('<', '['):
            depth += 1
        elif token in ('>', ']', ')'):
            depth -= 1
        elif depth == 0:
            if token in ('{', '='):
                return name
            name = token
    return name


class _Segment:
    """The member declaration being read at namespace or type level."""

    def __init__(self, start):
        self.start = start
        self.depth = 0
        self.assigned = False


def _enclosing_members(code, positions):
    """Maps each position in the blanked code to the name of the type member containing it, or None."""
    pending = sorted(positions, reverse=True)
    found = {}
    outer = []
    segment = _Segment(0)
    body = 0
    member = None

    def settle(limit):
        while pending and pending[-1] < limit:
            at = pending.pop()
            found[at] = member if body else _member_name(code[segment.start:at])

    for match in _STRUCTURE.finditer(code):
        at = match.start()
        char = match.group(0)
        settle(at)
        if body:
            if char == '{':
                body += 1
            elif char == '}':
                body -= 1
                # An initializer or expression body goes on after its braces, up to the `;`.
                if not (body or segment.depth or segment.assigned or _ASSIGN_NEXT.match(code, at + 1)):
                    segment = _Segment(at + 1)
        elif char == '{':
            header = code[segment.start:at]
            if _is_type_header(header):
                outer.append(segment)
                segment = _Segment(at + 1)
            else:
                body = 1
                member = _member_name(header)
        elif char == '}':
            if outer:
                outer.pop()
            segment = _Segment(at + 1)
        elif char in '([':
            segment.depth += 1
        elif char in ')]':
            segment.depth = max(0, segment.depth - 1)
        elif char == ';' and not segment.depth:
            segment = _Segment(at + 1)
        elif char == '=' and not segment.depth:
            segment.assigned = True
    settle(len(code) + 1)
    return found


# ---------------------------------------------------------------- call sites

def _dotted(name):
    return r'\s*\.\s*'.join(re.escape(part) for part in name.split('.'))


def _flat(expr):
    return re.sub(r'\s+', ' ', expr).strip()


def _first_argument(text, code, pos):
    """The original text of the first argument of a call whose `(` ends just before pos; '' when there is none."""
    depth = 0
    end = pos
    while end < len(code):
        char = code[end]
        if char in '([{':
            depth += 1
        elif char in ')]}':
            if depth == 0:
                break
            depth -= 1
        elif char == ',' and depth == 0:
            break
        end += 1
    # Bounds come from the blanked code, but a string is blank there, so the argument is cut from the original.
    raw = text[pos:end]
    return raw[_LEADING_TRIVIA.match(raw).end():].rstrip()


def _literal(argument):
    match = _PLAIN_LITERAL.match(argument)
    return match.group(1) if match else None


def _navigation(text, code, calls):
    """[(verb, expr, target|None)] in source order."""
    sites = []
    constructions = []
    for match in _CONSTRUCTION.finditer(code):
        written = re.sub(r'\s+', '', match.group(1))
        target = re.split(r'\.|::', written)[-1]
        if target.endswith('Panel') and len(target) > len('Panel'):
            constructions.append((match.start(), written, target))
    members = _enclosing_members(code, [start for start, _, _ in constructions])
    for start, written, target in constructions:
        sites.append((start, (members[start] or 'new', written, target)))
    for name in calls:
        for match in re.finditer(r'(?<!\w)' + _dotted(name) + r'\s*\(', code):
            argument = _first_argument(text, code, match.end())
            if argument:
                fact = (name.rsplit('.', 1)[-1], _flat(argument), _literal(argument))
                sites.append((match.start(), fact))
    return [fact for _, fact in sorted(sites, key=lambda site: site[0])]


def _backend_calls(text, code, entries):
    """[(kind, name|None, expr)]."""
    calls = []
    for entry in entries:
        if 'call' in entry:
            for match in re.finditer(r'(?<!\w)' + _dotted(entry['call']) + r'\s*\(', code):
                argument = _first_argument(text, code, match.end())
                if argument:
                    calls.append((entry['kind'], _literal(argument), _flat(argument)))
        else:
            pattern = r'(?<!\w)' + _dotted(entry['member_of']) + r'\s*\??\.\s*(' + _NAME + r')\s*\('
            for match in re.finditer(pattern, code):
                calls.append((entry['kind'], match.group(1), match.group(1)))
    return calls


def analyze(text, cfg):
    """Returns {'imports': [spec], 'nav': [(verb, expr, target|None)], 'calls': [(kind, name|None, expr)]}."""
    if cfg['navigation']['jsx_href']:
        raise ValueError('navigation.jsx_href is not supported by the unity extractor; leave it empty')
    code = _blank_csharp(text)
    return {
        'imports': sorted(set(_IMPORT.findall(code))),
        'nav': _navigation(text, code, cfg['navigation']['calls']),
        'calls': _backend_calls(text, code, cfg['backend']),
    }
