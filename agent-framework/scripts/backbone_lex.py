"""Comment and string blanking for the backbone map (Python): replaces them with spaces, keeping newlines."""
import re


def blank_span(out, start, end):
    for idx in range(start, end):
        if out[idx] != '\n':
            out[idx] = ' '


_PY_SPECIAL = re.compile(r'[#\'"]')


def blank_python(text):
    """Replaces comments and string literals (any prefix, triple-quoted too) with spaces, keeping newlines."""
    out = list(text)
    n = len(text)
    i = 0
    while i < n:
        m = _PY_SPECIAL.search(text, i)
        if not m:
            break
        i = m.start()
        c = text[i]
        if c == '#':
            j = text.find('\n', i)
            end = n if j < 0 else j
        elif text[i:i + 3] == c * 3:
            k = i + 3
            end = n
            while k < n:
                if text[k] == '\\':
                    k += 2
                elif text.startswith(c * 3, k):
                    end = k + 3
                    break
                else:
                    k += 1
        else:
            k = i + 1
            end = n
            while k < n:
                ch = text[k]
                if ch == '\\':
                    k += 2
                elif ch == c:
                    end = k + 1
                    break
                elif ch == '\n':
                    end = k
                    break
                else:
                    k += 1
        end = min(end, n)
        blank_span(out, i, end)
        i = max(end, i + 1)
    return ''.join(out)


_SQL_SPECIAL = re.compile(r'--|/\*|\'|\$[A-Za-z_]*\$')


def blank_sql(text):
    """Blanks SQL comments, single-quoted strings and dollar-quoted bodies; double-quoted identifiers stay."""
    out = list(text)
    n = len(text)
    i = 0
    while i < n:
        m = _SQL_SPECIAL.search(text, i)
        if not m:
            break
        i = m.start()
        tok = m.group(0)
        if tok == '--':
            j = text.find('\n', i)
            end = n if j < 0 else j
        elif tok == '/*':
            j = text.find('*/', i + 2)
            end = n if j < 0 else j + 2
        elif tok == "'":
            escapes = i > 0 and text[i - 1] in 'eE'
            k = i + 1
            end = n
            while k < n:
                if escapes and text[k] == '\\':
                    k += 2
                elif text[k] == "'":
                    if text[k + 1:k + 2] == "'":
                        k += 2
                    else:
                        end = k + 1
                        break
                else:
                    k += 1
        else:
            j = text.find(tok, i + len(tok))
            end = n if j < 0 else j + len(tok)
        end = min(end, n)
        blank_span(out, i, end)
        i = max(end, i + 1)
    return ''.join(out)
