"""Python extraction for the backbone map: def and class spans, branch count, declared names."""
import re

from backbone_lex import blank_python


_PY_BRANCH_WORDS = re.compile(r'\b(?:if|elif|for|while|except|and|or)\b')
_PY_DEF_RE = re.compile(r'(?:async\s+)?def\s+(\w+)')
_PY_CLASS_RE = re.compile(r'class\s+(\w+)')


def analyze_python(text):
    code = blank_python(text)
    lines = code.split('\n')
    if lines and lines[-1] == '':
        lines.pop()
    depth = 0
    start_depth = []
    previous = ''
    for line in lines:
        start_depth.append(depth or (1 if previous.endswith('\\') else 0))
        previous = line.rstrip()
        for ch in line:
            if ch in '([{':
                depth += 1
            elif ch in ')]}':
                depth = max(0, depth - 1)
    blank = [not line.strip() for line in lines]
    indent = [len(line) - len(line.lstrip(' \t')) for line in lines]

    openers = {}
    stack = []
    for k, line in enumerate(lines):
        if blank[k] or start_depth[k] > 0:
            continue
        while stack and indent[stack[-1]] >= indent[k]:
            stack.pop()
        openers[k] = stack[-1] if stack else None
        stack.append(k)

    spans = []
    declared = []
    classes = {}
    for k, line in enumerate(lines):
        if k not in openers:
            continue
        body = line.strip()
        d = _PY_DEF_RE.match(body)
        c = _PY_CLASS_RE.match(body)
        parent = openers[k]
        parent_is_top_class = (parent is not None and indent[parent] == 0
                               and _PY_CLASS_RE.match(lines[parent].strip()) is not None)
        if d and (indent[k] == 0 or parent_is_top_class):
            last = k
            for j in range(k + 1, len(lines)):
                if blank[j]:
                    continue
                if start_depth[j] == 0 and indent[j] <= indent[k]:
                    break
                last = j
            spans.append((last - k + 1, d.group(1)))
        if d and indent[k] == 0 and not d.group(1).startswith('_'):
            declared.append(['def ' + d.group(1)])
        elif c and indent[k] == 0 and not c.group(1).startswith('_'):
            entry = ['class ' + c.group(1)]
            declared.append(entry)
            classes[k] = entry
        elif d and parent_is_top_class and parent in classes and not d.group(1).startswith('_'):
            classes[parent].append(d.group(1))
    items = []
    for entry in declared:
        if entry[0].startswith('class ') and len(entry) > 1:
            items.append(entry[0] + ': ' + ', '.join(entry[1:]))
        else:
            items.append(entry[0])
    return spans, len(_PY_BRANCH_WORDS.findall(code)), '; '.join(items)
