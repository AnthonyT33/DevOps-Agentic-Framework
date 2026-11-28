"""C# extractor overlay for the backbone map: type and method spans, branch count, declared names.

Self-contained. Copy next to backbone_map.py and map ".cs" to "csharp" in .claude/backbone.json.
"""
import bisect
import re

def blank_span(out, start, end):
    for idx in range(start, end):
        if out[idx] != '\n':
            out[idx] = ' '


_CS_SPECIAL = re.compile(r'//|/\*|["\'$@#]')


def _scan_char(text, i):
    """Returns the index just past the char literal opening at i, stopping at a newline."""
    n = len(text)
    k = i + 1
    while k < n:
        ch = text[k]
        if ch == '\\':
            k += 2
            continue
        if ch == "'":
            return k + 1
        if ch == '\n':
            break
        k += 1
    return min(k, n)


def _scan_literal(text, k, verbatim, interpolated):
    """Returns the index just past the string whose first content char is at k; a plain string stops at a newline."""
    n = len(text)
    while k < n:
        ch = text[k]
        pair = text[k + 1:k + 2]
        if ch == '\\' and not verbatim:
            k += 2
        elif ch == '"':
            if verbatim and pair == '"':
                k += 2
                continue
            return k + 1
        elif ch == '\n' and not verbatim:
            return k
        elif interpolated and ch in '{}' and pair == ch:
            k += 2
        elif interpolated and ch == '{':
            k = _scan_hole(text, k + 1, verbatim)
        else:
            k += 1
    return n


def _scan_hole(text, k, verbatim):
    """Returns the index just past the interpolation hole whose first content char is at k."""
    n = len(text)
    depth = 1
    while k < n:
        ch = text[k]
        if ch in '$@"':
            j = k
            while j < n and text[j] in '$@':
                j += 1
            if j < n and text[j] == '"':
                prefix = text[k:j]
                k = _scan_literal(text, j + 1, '@' in prefix, '$' in prefix)
            else:
                k = max(j, k + 1)
        elif ch == "'":
            k = _scan_char(text, k)
        elif ch == '\n' and not verbatim:
            return k
        else:
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    return k + 1
            k += 1
    return n


def blank_csharp(text):
    """Replaces comments, string and char literals and preprocessor lines with spaces, keeping newlines."""
    out = list(text)
    n = len(text)
    i = 0
    while i < n:
        m = _CS_SPECIAL.search(text, i)
        if not m:
            break
        i = m.start()
        c = text[i]
        two = text[i:i + 2]
        if two == '//':
            j = text.find('\n', i)
            end = n if j < 0 else j
        elif two == '/*':
            j = text.find('*/', i + 2)
            end = n if j < 0 else j + 2
        elif c == '#':
            if text[text.rfind('\n', 0, i) + 1:i].strip() != '':
                i += 1
                continue
            j = text.find('\n', i)
            end = n if j < 0 else j
        elif c == "'":
            end = _scan_char(text, i)
        else:
            j = i
            while j < n and text[j] in '$@':
                j += 1
            if j >= n or text[j] != '"':
                i += 1
                continue
            prefix = text[i:j]
            end = _scan_literal(text, j + 1, '@' in prefix, '$' in prefix)
        blank_span(out, i, end)
        i = max(end, i + 1)
    return ''.join(out)


_CS_BRANCH_WORDS = re.compile(r'\b(?:if|for|foreach|while|case|catch)\b')
_CS_BRANCH_OPS = re.compile(r'&&|\|\||\?\?=?')
_CS_INTERESTING = re.compile(r'[{};=()\[\]]')
_CS_TYPE_RE = re.compile(
    r'\A\s*(?P<mods>(?:(?:public|private|protected|internal|static|sealed|abstract|partial|readonly|unsafe|new|ref|'
    r'file|extern)\s+)*)(?P<kind>class|struct|interface|enum|record)\s+(?:(?:class|struct)\s+)?(?P<name>@?\w+)')
_CS_NAMESPACE_RE = re.compile(r'\A\s*namespace\s+[\w.]+')
_CS_VISIBLE_RE = re.compile(r'\b(?:public|internal|protected)\b')
_CS_PRIVATE_RE = re.compile(r'\bprivate\b')
_CS_SKIP_MEMBER_RE = re.compile(r'\b(?:operator|event|delegate)\b')


class _Type(object):
    def __init__(self, simple, display, kind, vis, listed, interface):
        self.simple = simple
        self.display = display
        self.kind = kind
        self.vis = vis
        self.listed = listed
        self.interface = interface
        self.members = []


class _CsFile(object):
    def __init__(self, text):
        self.code = blank_csharp(text)
        self.newlines = [m.start() for m in re.finditer('\n', self.code)]
        self.match = {}
        stack = []
        for m in re.finditer(r'[{}]', self.code):
            if m.group() == '{':
                stack.append(m.start())
            elif stack:
                self.match[stack.pop()] = m.start()
        self.types = []
        self.spans = []
        self.region(0, len(self.code), None, True)

    def line_of(self, idx):
        return bisect.bisect_left(self.newlines, idx) + 1

    @staticmethod
    def strip_attributes(header):
        text = header.lstrip()
        while text.startswith('['):
            depth = 0
            end = -1
            for k, ch in enumerate(text):
                if ch == '[':
                    depth += 1
                elif ch == ']':
                    depth -= 1
                    if depth == 0:
                        end = k
                        break
            if end < 0:
                return '', len(header)
            text = text[end + 1:].lstrip()
        return text, len(header) - len(text)

    def skip_to_semicolon(self, i, end):
        depth = 0
        while i < end:
            ch = self.code[i]
            if ch in '({[':
                depth += 1
            elif ch in ')}]':
                depth -= 1
            elif ch == ';' and depth <= 0:
                return i
            i += 1
        return end

    def region(self, start, end, ctx, top_level):
        code = self.code
        i = start
        hdr = start
        pdepth = 0
        while True:
            m = _CS_INTERESTING.search(code, i, end)
            if not m:
                break
            i = m.start()
            ch = code[i]
            if ch in '([':
                pdepth += 1
                i += 1
            elif ch in ')]':
                pdepth = max(0, pdepth - 1)
                i += 1
            elif pdepth > 0:
                i += 1
            elif ch == '{':
                close = min(self.match.get(i, end), end)
                self.on_block(hdr, i, close, ctx, top_level)
                i = close + 1
                hdr = i
            elif ch == '}':
                i += 1
                hdr = i
            elif ch == ';':
                self.on_semicolon(hdr, i, ctx, top_level)
                i += 1
                hdr = i
            else:
                nxt = code[i + 1:i + 2]
                prv = code[i - 1:i] if i > start else ''
                if nxt == '=':
                    i += 2
                elif nxt == '>':
                    self.on_arrow(hdr, i, ctx)
                    i = self.skip_to_semicolon(i + 2, end) + 1
                    hdr = i
                elif prv and prv in '!<>':
                    i += 1
                else:
                    i = self.skip_to_semicolon(i + 1, end) + 1
                    hdr = i

    def type_info(self, header, ctx, top_level):
        text, _ = self.strip_attributes(header)
        m = _CS_TYPE_RE.match(text)
        if not m:
            return None
        mods = m.group('mods').split()
        if 'private' in mods:
            vis = 'private'
        else:
            words = [w for w in mods if w in ('public', 'internal', 'protected')]
            vis = ' '.join(words) if words else ('internal' if top_level else 'private')
        name = m.group('name')
        listed = vis != 'private' and (top_level or (ctx is not None and ctx.listed))
        display = name if top_level or ctx is None else ctx.display + '.' + name
        kind = m.group('kind')
        return _Type(name, display, kind, vis, listed, kind == 'interface')

    def classify(self, header, ctx):
        """Returns (kind, name, name_offset, visible) for a type member header, or None."""
        text, shift = self.strip_attributes(header)
        if not text or _CS_SKIP_MEMBER_RE.search(text):
            return None
        paren = text.find('(')
        if paren >= 0:
            before = text[:paren].rstrip()
            if before.endswith('>'):
                depth = 0
                for k in range(len(before) - 1, -1, -1):
                    if before[k] == '>':
                        depth += 1
                    elif before[k] == '<':
                        depth -= 1
                        if depth == 0:
                            before = before[:k].rstrip()
                            break
            m = re.search(r'(\w+)$', before)
            if not m or before[:m.start()].rstrip().endswith('~'):
                return None
            kind = 'method'
            scope = text[:paren]
        else:
            if re.search(r'\bthis\b', text):
                return None
            m = re.search(r'(\w+)\s*$', text)
            if not m or len(re.findall(r'\w+', text)) < 2:
                return None
            kind = 'property'
            scope = text
        visible = ctx.interface or (bool(_CS_VISIBLE_RE.search(scope)) and not _CS_PRIVATE_RE.search(scope))
        return kind, m.group(1), shift + m.start(1), visible

    def add_member(self, ctx, info):
        kind, name, _, visible = info
        if kind == 'method' and name == ctx.simple:
            return
        if ctx.listed and visible and name not in ctx.members:
            ctx.members.append(name)

    def on_block(self, hdr, open_idx, close_idx, ctx, top_level):
        header = self.code[hdr:open_idx]
        info = self.type_info(header, ctx, top_level) if (ctx is None or ctx.kind != 'enum') else None
        if info is not None:
            self.types.append(info)
            if info.kind != 'enum':
                self.region(open_idx + 1, close_idx, info, False)
            return
        if ctx is None:
            if _CS_NAMESPACE_RE.match(self.strip_attributes(header)[0]):
                self.region(open_idx + 1, close_idx, None, True)
            return
        member = self.classify(header, ctx)
        if member is None:
            return
        if member[0] == 'method':
            start = self.line_of(hdr + member[2])
            self.spans.append((self.line_of(close_idx) - start + 1, member[1]))
        self.add_member(ctx, member)

    def on_semicolon(self, hdr, idx, ctx, top_level):
        header = self.code[hdr:idx]
        info = self.type_info(header, ctx, top_level) if (ctx is None or ctx.kind != 'enum') else None
        if info is not None:
            self.types.append(info)
            return
        if ctx is None:
            return
        member = self.classify(header, ctx)
        if member is not None and member[0] == 'method':
            self.add_member(ctx, member)

    def on_arrow(self, hdr, idx, ctx):
        if ctx is None:
            return
        member = self.classify(self.code[hdr:idx], ctx)
        if member is not None:
            self.add_member(ctx, member)

    def declares(self):
        items = []
        for t in self.types:
            if not t.listed:
                continue
            item = '%s %s %s' % (t.vis, t.kind, t.display)
            if t.members:
                item += ': ' + ', '.join(t.members)
            items.append(item)
        return '; '.join(items)


def analyze_csharp(text):
    parsed = _CsFile(text)
    code = parsed.code
    branches = len(_CS_BRANCH_WORDS.findall(code)) + len(_CS_BRANCH_OPS.findall(code))
    return parsed.spans, branches, parsed.declares()
