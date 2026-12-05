#!/usr/bin/env python3
"""Writes (or checks) the deterministic user-journey map under docs/journeys/.

Usage: python3 scripts/journey_map.py [--check] [--root DIR] [--config PATH]

Config: .claude/journeys.json under the root (see templates/journeys.json.template); required. It names an extractor
(journey_<name>.py next to this script; the Expo Router one ships under stack-overlays/journey-expo-router/) that
knows the stack's route files, navigation calls, backend calls and import syntax. This core is stack-agnostic: it
follows imports to a configured depth, joins the facts into screens, navigation edges and backend calls, and
derives three warn-only findings (no inbound navigation, target matches no route, backend call no route reaches).
Markdown rendering lives in the sibling journey_render.py, loaded when the command runs.

An extractor's analyze() may add optional keys that make an import contribute only the names it uses; without them
a followed file counts whole, as before. `uses`: sorted unique (spec, name) pairs for every relative runtime import
(name is an export, 'default' or '*' for the whole module). `symbols`: {name: unit}, present only when the file can be
split into named top-level units. `module`: one unit for top-level code outside every symbol. A unit is {'nav',
'calls', 'uses', 'refs'} (refs are same-file symbol names). Reaching a name contributes the module unit plus the
units it references, transitively; a name the file does not isolate falls back to the whole file.

Stdlib only and version-independent (no ast module), so the output is byte-identical on Python 3.8 and later.
Exit codes: 0 in sync or written, 1 stale (--check), 2 usage or input error. Findings never change the exit code.
Exit 2 also covers: two files that give the same route or layout (for example foo.tsx and foo/index.tsx; the
message names both files), a missing sibling module, an output directory that cannot be written (for example
docs/journeys/areas exists as a file) and any unexpected failure. Every error line starts with "journey_map: ", so
exit 1 only ever means "stale". --check never writes.
"""
import importlib.util
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load_sibling(name):
    """Loads <name>.py from this script's own directory (not from sys.path, so PYTHONSAFEPATH is irrelevant).
    Called from run(), never at import time, so a missing file is a usage error (exit 2), not a crash (exit 1)."""
    path = os.path.join(HERE, name + '.py')
    if not os.path.isfile(path):
        raise UsageError('%s.py is missing next to journey_map.py' % name)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        raise UsageError('%s.py failed to load: %s' % (name, exc))
    return module


OUT_REL = 'docs/journeys'
DEFAULT_CONFIG_REL = '.claude/journeys.json'
CONFIG_KEYS = ('extractor', 'routes_root', 'scan_roots', 'exclude', 'extensions', 'follow_depth', 'entry_routes',
               'navigation', 'backend', 'catalog', 'area_regex')
EXTRACTOR_API = ('classify', 'analyze', 'match_route', 'display_target', 'resolve_import', 'catalog_names')
NAME_RE = re.compile(r'\A[a-z][a-z0-9_]*\Z')
DOTTED_RE = re.compile(r'\A[A-Za-z_$][\w$]*(\.[A-Za-z_$][\w$]*)*\Z')


class UsageError(Exception):
    pass


def emit(stream, text):
    stream.buffer.write((text + '\n').encode('utf-8'))
    stream.flush()


# ---------------------------------------------------------------- extractor

def load_extractor(name):
    """Loads journey_<name>.py from this script's own directory (not from sys.path)."""
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise UsageError('config: extractor must be a name like "my_stack"; got %r' % (name,))
    filename = 'journey_%s.py' % name
    path = os.path.join(HERE, filename)
    if not os.path.isfile(path):
        raise UsageError('config: unknown extractor "%s": no %s next to journey_map.py' % (name, filename))
    spec = importlib.util.spec_from_file_location('journey_' + name, path)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        raise UsageError('config: extractor "%s" failed to load: %s' % (name, exc))
    for attr in EXTRACTOR_API:
        if not callable(getattr(module, attr, None)):
            raise UsageError('config: %s has no %s function' % (filename, attr))
    return module


# ---------------------------------------------------------------- config

def _clean_path(value, what):
    if not isinstance(value, str):
        raise UsageError('config: %s entries must be strings' % what)
    text = value.replace('\\', '/')
    while text.startswith('./'):
        text = text[2:]
    text = text.strip('/')
    if text == '.':
        text = ''
    if text.startswith('..') or '/../' in '/' + text + '/':
        raise UsageError('config: path "%s" must stay inside the repository' % value)
    return text


def _list(raw, key, default=()):
    value = raw.get(key, list(default))
    if not isinstance(value, list):
        raise UsageError('config: %s must be a list' % key)
    return value


def _names(value, what):
    if not isinstance(value, list) or not all(isinstance(v, str) and DOTTED_RE.match(v) for v in value):
        raise UsageError('config: %s must be a list of dotted names' % what)
    return list(value)


def _regex(pattern, what):
    if not isinstance(pattern, str) or not pattern:
        raise UsageError('config: %s must be a non-empty regex string' % what)
    try:
        return re.compile(pattern)
    except re.error as exc:
        raise UsageError('config: %s is not a valid regex: %s' % (what, exc))


def _object(value, what, keys):
    if not isinstance(value, dict):
        raise UsageError('config: %s entries must be objects' % what)
    for key in value:
        if key not in keys:
            raise UsageError('config: unknown key "%s" in %s (allowed: %s)' % (key, what, ', '.join(keys)))
    return value


def _kind(value):
    if not isinstance(value, str) or not NAME_RE.match(value):
        raise UsageError('config: kind must match [a-z][a-z0-9_]*; got %r' % (value,))
    return value


def _backend(raw):
    out = []
    for entry in _list(raw, 'backend'):
        entry = _object(entry, 'backend', ('kind', 'call', 'member_of'))
        if ('call' in entry) == ('member_of' in entry):
            raise UsageError('config: each backend entry needs exactly one of call or member_of')
        which = 'call' if 'call' in entry else 'member_of'
        out.append({'kind': _kind(entry.get('kind')), which: _names([entry[which]], 'backend.' + which)[0]})
    return out


def _catalog(raw):
    out = []
    for entry in _list(raw, 'catalog'):
        entry = _object(entry, 'catalog', ('kind', 'file', 'start'))
        if 'file' not in entry or 'start' not in entry:
            raise UsageError('config: each catalog entry needs kind, file and start')
        _regex(entry['start'], 'catalog.start')
        out.append({'kind': _kind(entry.get('kind')), 'file': _clean_path(entry['file'], 'catalog.file'),
                    'start': entry['start']})
    return out


def parse_config(raw, root):
    """Validates a decoded config object and returns the effective settings dict."""
    if not isinstance(raw, dict):
        raise UsageError('config: top level must be a JSON object')
    for key in raw:
        if key not in CONFIG_KEYS:
            raise UsageError('config: unknown key "%s" (allowed: %s)' % (key, ', '.join(CONFIG_KEYS)))
    extractor = load_extractor(raw.get('extractor'))
    routes_root = _clean_path(raw.get('routes_root'), 'routes_root')
    if not os.path.isdir(os.path.join(root, routes_root)):
        raise UsageError('config: routes_root "%s" is not a directory in the repository' % routes_root)
    extensions = _list(raw, 'extensions')
    if not extensions or not all(isinstance(e, str) and re.match(r'\A\.[^./\\]+\Z', e) for e in extensions):
        raise UsageError('config: extensions must be a non-empty list like [".ext"]')
    depth = raw.get('follow_depth', 3)
    if isinstance(depth, bool) or not isinstance(depth, int) or not 0 <= depth <= 10:
        raise UsageError('config: follow_depth must be an integer from 0 to 10')
    entry = _list(raw, 'entry_routes')
    if not all(isinstance(e, str) for e in entry):
        raise UsageError('config: entry_routes must be a list of route patterns')
    navigation = _object(raw.get('navigation', {}), 'navigation', ('calls', 'jsx_href'))
    area = _regex(raw.get('area_regex', r'^/([^/\[]+)'), 'area_regex')
    if area.groups < 1:
        raise UsageError('config: area_regex needs a capture group (the area name)')
    return {
        'extractor_name': raw['extractor'],
        'extractor': extractor,
        'routes_root': routes_root,
        'scan_roots': [_clean_path(p, 'scan_roots') for p in _list(raw, 'scan_roots', [routes_root])],
        'exclude': [_clean_path(p, 'exclude') for p in _list(raw, 'exclude')],
        'extensions': list(extensions),
        'follow_depth': depth,
        'entry_routes': list(entry),
        'extractor_cfg': {
            'navigation': {'calls': _names(navigation.get('calls', []), 'navigation.calls'),
                           'jsx_href': _names(navigation.get('jsx_href', []), 'navigation.jsx_href')},
            'backend': _backend(raw),
        },
        'catalog': _catalog(raw),
        'area_re': area,
        'out_rel': OUT_REL,
    }


def load_config(root, explicit):
    path = explicit if explicit is not None else os.path.join(root, *DEFAULT_CONFIG_REL.split('/'))
    if not os.path.isfile(path):
        raise UsageError('config file not found: %s' % path)
    try:
        with open(path, 'rb') as handle:
            raw = json.loads(handle.read().decode('utf-8-sig'))
    except (OSError, ValueError) as exc:
        raise UsageError('%s: not valid JSON (%s)' % (path, exc))
    return parse_config(raw, root)


# ---------------------------------------------------------------- reading

def read_code(path):
    """Returns the text, or None for a binary file (a NUL byte in the first 8 KiB). Drops BOM and CRs."""
    with open(path, 'rb') as handle:
        data = handle.read()
    if b'\0' in data[:8192]:
        return None
    if data.startswith(b'\xef\xbb\xbf'):
        data = data[3:]
    return data.decode('utf-8', 'replace').replace('\r', '')


def git_files(root):
    try:
        probe = subprocess.run(['git', 'rev-parse', '--is-inside-work-tree'], cwd=root,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        listing = subprocess.run(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                                 cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as exc:
        raise UsageError('cannot run git: %s' % exc)
    if probe.returncode != 0 or probe.stdout.strip() != b'true':
        raise UsageError('%s is not a git work tree' % root)
    if listing.returncode != 0:
        raise UsageError('git ls-files failed in %s' % root)
    paths = set(p.decode('utf-8', 'replace') for p in listing.stdout.split(b'\0') if p)
    return sorted(p for p in paths
                  if os.path.isfile(os.path.join(root, p)) and not os.path.islink(os.path.join(root, p)))


def under(path, prefix):
    return prefix == '' or path == prefix or path.startswith(prefix + '/')


def strip_extension(path, extensions):
    for ext in sorted(extensions, key=len, reverse=True):
        if path.endswith(ext) and len(path) > len(ext):
            return path[:-len(ext)]
    return None


# ---------------------------------------------------------------- model

def collect(root, cfg):
    """Returns (texts of every scanned file, {path: (kind, pattern)} for routes and layouts)."""
    ex = cfg['extractor']
    texts = {}
    sources = {}
    taken = {}
    for path in git_files(root):
        stem = strip_extension(path, cfg['extensions'])
        if stem is None or under(path, OUT_REL):
            continue
        in_routes = under(path, cfg['routes_root'])
        in_scan = (any(under(path, r) for r in cfg['scan_roots'])
                   and not any(under(path, r) for r in cfg['exclude']))
        if not (in_routes or in_scan):
            continue
        text = read_code(os.path.join(root, path))
        if text is None:
            continue
        texts[path] = text
        found = ex.classify(stem[len(cfg['routes_root']):].lstrip('/')) if in_routes else None
        if found:
            if found in taken:
                raise UsageError('%s and %s both give %s %s' % (taken[found], path, found[0], found[1]))
            taken[found] = path
            sources[path] = found
    return texts, sources


def closure(start, facts, resolve, depth):
    """(path, unit) pairs a route reaches; a unit holds nav and calls. A file is reached whole (its own facts) from
    the route file, from a namespace, side-effect or dynamic import, or when it cannot isolate a name. A reached
    name gives only the module unit and the same-file units it references (no depth cost); an import hop costs 1."""
    out = []
    whole = set()
    done = set()
    level = [(start, '*')]
    for hop in range(depth + 1):
        nxt = []
        for path, name in sorted(set(level)):
            fact = facts[path]
            syms = fact.get('symbols')
            if name == '*' or syms is None or name not in syms:
                if path in whole:
                    continue
                whole.add(path)
                out.append((path, fact))
                pairs = fact['uses'] if 'uses' in fact else [(spec, '*') for spec in fact['imports']]
            elif path in whole:
                continue
            else:
                pairs = []
                todo = [None, name]
                while todo:
                    key = todo.pop()
                    if (path, key) in done:
                        continue
                    done.add((path, key))
                    unit = fact['module'] if key is None else syms[key]
                    out.append((path, unit))
                    pairs += unit['uses']
                    todo += [ref for ref in unit['refs'] if ref in syms]
            if hop < depth:
                for spec, wanted in pairs:
                    target = resolve(spec, path)
                    if target is not None:
                        nxt.append((target, wanted))
        level = nxt
    return out


def catalog_names(root, cfg):
    names = set()
    ex = cfg['extractor']
    for entry in cfg['catalog']:
        path = os.path.join(root, *entry['file'].split('/')) if entry['file'] else ''
        text = read_code(path) if os.path.isfile(path) else None
        if text is None:
            raise UsageError('config: catalog file "%s" is missing or not text' % entry['file'])
        try:
            found = ex.catalog_names(text, entry['start'])
        except ValueError as exc:
            raise UsageError('config: catalog file "%s": %s' % (entry['file'], exc))
        names.update('%s:%s' % (entry['kind'], n) for n in found)
    return names


def build_model(root, cfg):
    ex = cfg['extractor']
    texts, sources = collect(root, cfg)
    patterns = sorted(p for kind, p in sources.values() if kind == 'route')
    for route in cfg['entry_routes']:
        if route not in patterns:
            raise UsageError('config: entry_routes "%s" is not a screen route (routes: %s)'
                             % (route, ', '.join(patterns) or 'none'))
    facts = dict((p, ex.analyze(t, cfg['extractor_cfg'])) for p, t in texts.items())
    catalog = catalog_names(root, cfg)

    def resolve(spec, importer):
        return ex.resolve_import(spec, importer, cfg['extensions'], texts.__contains__)

    matched = {}
    unmatched = set()
    for path in sorted(facts):
        for verb, expr, target in facts[path]['nav']:
            if target is not None:
                hit = matched[(path, verb, target)] = ex.match_route(target, patterns)
                if hit is None:
                    unmatched.add((path, verb, ex.display_target(target)))
    sections = []
    reached = set()
    for path in sorted(sources):
        kind, pattern = sources[path]
        sec = {'id': '%s:%s' % (kind, pattern), 'kind': kind, 'pattern': pattern, 'file': path,
               'out': set(), 'unres_out': set(), 'calls': set(), 'unres_calls': set()}
        for member, unit in closure(path, facts, resolve, cfg['follow_depth']):
            for verb, expr, target in unit['nav']:
                if target is None:
                    sec['unres_out'].add((member, verb, expr))
                elif matched[(member, verb, target)] is not None:
                    sec['out'].add((matched[(member, verb, target)], verb))
            for kind_, name, expr in unit['calls']:
                if name is None:
                    sec['unres_calls'].add((member, kind_, expr))
                else:
                    sec['calls'].add('%s:%s' % (kind_, name))
        reached |= sec['calls']
        sections.append(sec)
    literal = set('%s:%s' % (k, n) for f in facts.values() for k, n, _ in f['calls'] if n is not None)
    inbound = {}
    for sec in sections:
        for target, verb in sec['out']:
            inbound.setdefault(target, set()).add((sec['id'], verb))
    entry = set(cfg['entry_routes'])
    no_inbound = sorted('route:' + p for p in patterns if p not in entry
                        and not any(src != 'route:' + p for src, _ in inbound.get(p, ())))
    return {
        'sections': sorted(sections, key=lambda s: (s['pattern'], s['kind'])),
        'inbound': inbound,
        'no_inbound': no_inbound,
        'no_route': sorted(unmatched),
        'unreached': sorted((catalog | literal) - reached),
    }


# ---------------------------------------------------------------- write and check

def read_bytes(path):
    with open(path, 'rb') as handle:
        return handle.read()


def existing_generated(out_dir):
    found = []
    if os.path.isfile(os.path.join(out_dir, 'README.md')):
        found.append('README.md')
    folder = os.path.join(out_dir, 'areas')
    if os.path.isdir(folder):
        found += sorted('areas/' + n for n in os.listdir(folder)
                        if n.endswith('.md') and os.path.isfile(os.path.join(folder, n)))
    return found


def check(out_dir, outputs):
    stale = []
    for rel in sorted(set(outputs) | set(existing_generated(out_dir))):
        path = os.path.join(out_dir, rel)
        if rel not in outputs or not os.path.isfile(path):
            stale.append(rel)
        elif read_bytes(path).replace(b'\r', b'') != outputs[rel]:
            stale.append(rel)
    return stale


def write(out_dir, outputs):
    for rel in existing_generated(out_dir):
        if rel not in outputs:
            os.remove(os.path.join(out_dir, rel))
    for rel in sorted(outputs):
        path = os.path.join(out_dir, rel)
        if os.path.isfile(path) and read_bytes(path) == outputs[rel]:
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as handle:
            handle.write(outputs[rel])


# ---------------------------------------------------------------- command line

USAGE = 'usage: journey_map.py [--check] [--root DIR] [--config PATH]'


def parse_args(argv):
    root = os.path.dirname(HERE)
    config = None
    check_mode = False
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == '--check':
            check_mode = True
        elif arg in ('--root', '--config') and i + 1 < len(argv):
            i += 1
            if arg == '--root':
                root = argv[i]
            else:
                config = os.path.abspath(argv[i])
        else:
            raise UsageError('unknown or incomplete option: %s\n%s' % (arg, USAGE))
        i += 1
    return check_mode, os.path.abspath(root), config


def command_line(root, config):
    """The regenerate command shown in the README and the stale message (stable for a given checkout)."""
    rel = os.path.relpath(os.path.abspath(__file__), root).replace(os.sep, '/')
    command = 'python3 ' + (rel if not rel.startswith('..') else 'scripts/journey_map.py')
    if config is not None:
        cfg_rel = os.path.relpath(config, root).replace(os.sep, '/')
        if cfg_rel != DEFAULT_CONFIG_REL:
            command += ' --config ' + (cfg_rel if not cfg_rel.startswith('..') else config)
    return command


def run(argv):
    try:
        check_mode, root, config = parse_args(argv)
        journey_render = _load_sibling('journey_render')
        cfg = load_config(root, config)
        model = build_model(root, cfg)
        command = command_line(root, config)
        outputs, report = journey_render.render(cfg, model, command)
        out_dir = os.path.join(root, *OUT_REL.split('/'))
        if check_mode:
            stale = check(out_dir, outputs)
        else:
            write(out_dir, outputs)
            stale = []
    except UsageError as exc:
        emit(sys.stderr, 'journey_map: %s' % exc)
        return 2
    except OSError as exc:
        emit(sys.stderr, 'journey_map: cannot read or write a file: %s' % exc)
        return 2
    status = 0
    if stale:
        for rel in stale:
            emit(sys.stdout, 'stale: %s/%s' % (OUT_REL, rel))
        emit(sys.stdout, 'journey map is stale. Fix: %s && git add %s' % (command, OUT_REL))
        status = 1
    for line in report:
        emit(sys.stdout, line)
    return status


def main(argv):
    """Runs the command; any unexpected failure exits 2 so that exit 1 only ever means stale."""
    try:
        return run(argv)
    except Exception as exc:
        emit(sys.stderr, 'journey_map: unexpected %s: %s' % (type(exc).__name__, exc))
        return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
