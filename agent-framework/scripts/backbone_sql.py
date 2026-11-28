"""SQL extraction for the backbone map: the objects a file creates, alters or drops (no spans, no branches)."""
import re

from backbone_lex import blank_sql

MAX_ITEMS = 16
_KINDS = (r'function|table|view|materialized\s+view|trigger|index|type|policy|schema|extension|sequence|domain|'
          r'role|publication')
_NAME = r'("[^"]+"|[\w$]+)(?:\.("[^"]+"|[\w$]+))?'
_STATEMENT = re.compile(
    r'\b(create|alter|drop)\s+(?:or\s+replace\s+)?(?:unique\s+)?(?:temp(?:orary)?\s+|unlogged\s+)?(' + _KINDS +
    r')\s+(?:concurrently\s+)?(?:if\s+(?:not\s+)?exists\s+)?' + _NAME, re.IGNORECASE)


def analyze_sql(text):
    """Returns ([], 0, declares): created objects plain, altered and dropped ones with their verb, each once.

    Objects created inside a dollar-quoted body (a function's own DDL) are not listed: the body is blanked."""
    code = blank_sql(text)
    items = []
    for m in _STATEMENT.finditer(code):
        verb = m.group(1).lower()
        kind = re.sub(r'\s+', ' ', m.group(2).lower())
        name = m.group(3) + '.' + m.group(4) if m.group(4) else m.group(3)
        item = (kind + ' ' + name) if verb == 'create' else (verb + ' ' + kind + ' ' + name)
        if item not in items:
            items.append(item)
    if len(items) > MAX_ITEMS:
        items = items[:MAX_ITEMS] + ['+%d more' % (len(items) - MAX_ITEMS)]
    return [], 0, '; '.join(items)
