"""Tests for journey_map.py, journey_render.py and the Expo Router extractor.
Run: python3 -m unittest discover -s agent-framework/scripts -p 'test_journey_map.py'  (or python3 scripts/test_journey_map.py).
Stdlib only; builds throwaway git repos and a throwaway tool directory (core + render + extractor side by side,
the way a project installs them) in a temp dir."""
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FRAMEWORK = os.path.dirname(HERE)
OVERLAY_DIR = os.path.join(FRAMEWORK, 'stack-overlays', 'journey-expo-router')
TEMPLATE = os.path.join(FRAMEWORK, 'templates', 'journeys.json.template')
SOURCES = [os.path.join(HERE, 'journey_map.py'), os.path.join(HERE, 'journey_render.py'),
           os.path.join(OVERLAY_DIR, 'journey_expo_router.py')]

ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', PYTHONUTF8='1')
ENV.pop('PYTHONHASHSEED', None)
ENV.pop('PYTHONSAFEPATH', None)
FIX_LINE = 'journey map is stale. Fix: python3 scripts/journey_map.py && git add docs/journeys'
OUT = 'docs/journeys'

TOOL_DIR = None


def setUpModule():
    global TOOL_DIR
    TOOL_DIR = make_tool()


def tearDownModule():
    shutil.rmtree(os.path.dirname(TOOL_DIR), ignore_errors=True)


def make_tool(skip=()):
    """A directory holding the installed tool: core, render and the extractor in one place."""
    folder = os.path.join(tempfile.mkdtemp(prefix='journey-tool-'), 'scripts')
    os.makedirs(folder)
    for src in SOURCES:
        if os.path.basename(src) not in skip:
            shutil.copy(src, folder)
    return folder


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ex = load_module(os.path.join(OVERLAY_DIR, 'journey_expo_router.py'), 'journey_expo_router_under_test')

NO_NAV = 'export default function Screen() { return null; }\n'

# Fixture F: a small Expo Router app that exercises every extraction rule once.
FIXTURE_F_FILES = {
    'app/_layout.tsx': "import { Header } from '../src/Header';\nexport default function Layout() { return <Header />; }\n",
    'app/index.tsx': 'export default function Index() { return <Redirect href="/sign-in" />; }\n',
    'app/sign-in.tsx': "export default function SignIn() { router.replace('/home'); return null; }\n",
    'app/home.tsx': "import { Home } from '../src/Home';\nexport default function HomeRoute() { return <Home />; }\n",
    'src/Header.tsx': 'export function Header() { return <Link href="/about">About</Link>; }\n',
    'src/Home.tsx': '\n'.join([
        "import { one } from './depth/one';",
        "import { comments } from './comments';",
        "import { x } from './excluded/x';",
        'export function Home() {',
        "  router.push('/items');",
        '  router.push(`/items/${item.id}`);',
        '  router.push(`/items/${id}/edit?from=home#top`);',
        "  router.navigate('/join/preview');",
        "  router.push('/nope');",
        '  api.reads.home();',
        '  api.rpc(',
        "    'save_item',",
        '    {});',
        '}',
        '',
    ]),
    'src/depth/one.ts': "import { two } from './two';\napi.rpc('one_call');\n",
    'src/depth/two.ts': "router.push('/orphan');\napi.rpc('too_deep');\n",
    'src/comments.ts': '\n'.join([
        "// router.push('/commented')",
        "/* api.rpc('commented_rpc') */",
        'const s = "router.push(\'/in-string\')";',
        "<Text>Don't</Text>",
        "router.push('/after')",
        '',
    ]),
    'src/excluded/x.ts': "api.rpc('excluded_call');\n",
    'src/unused.ts': "api.rpc('dead_call');\nrouter.push('/ghost');\n",
    'src/backend.ts': 'const HANDLERS = { save_item: f, unused_rpc: g, nested: { inner_key: h } };\n',
    'app/items/index.tsx': '\n'.join([
        'const base = `/items`;',
        'export default function Items() {',
        '  router.push(`${base}/new`);',
        '  router.dismissTo(next);',
        '  api.rpc(op, {});',
        '}',
        '',
    ]),
    'app/items/new.tsx': NO_NAV,
    'app/items/[itemId].tsx': NO_NAV,
    'app/items/[itemId]/edit.tsx': NO_NAV,
    'app/join/preview.tsx': NO_NAV,
    'app/join/[token].tsx': NO_NAV,
    'app/about.tsx': NO_NAV,
    'app/orphan.tsx': NO_NAV,
    'app/link/[token].tsx': NO_NAV,
    'app/self.tsx': "export default function Self() { router.push('/self'); return null; }\n",
    'app/+not-found.tsx': NO_NAV,
    'app/_helpers.tsx': 'export const helper = 1;\n',
    'app/readme.md': '# not a route\n',
}

FIXTURE_F_CONFIG = {
    'extractor': 'expo_router',
    'routes_root': 'app',
    'scan_roots': ['app', 'src'],
    'exclude': ['src/excluded'],
    'extensions': ['.tsx', '.ts'],
    'follow_depth': 2,
    'entry_routes': ['/', '/link/[token]'],
    'navigation': {
        'calls': ['router.push', 'router.replace', 'router.dismissTo', 'router.navigate'],
        'jsx_href': ['Link', 'Redirect'],
    },
    'backend': [
        {'kind': 'rpc', 'call': 'api.rpc'},
        {'kind': 'read', 'member_of': 'api.reads'},
    ],
    'catalog': [{'kind': 'rpc', 'file': 'src/backend.ts', 'start': '^const HANDLERS'}],
}

F_ROUTES = ['/', '/about', '/home', '/items', '/items/[itemId]', '/items/[itemId]/edit', '/items/new',
            '/join/[token]', '/join/preview', '/link/[token]', '/orphan', '/self', '/sign-in']
F_AREAS = ['_other', 'about', 'home', 'items', 'join', 'link', 'orphan', 'self', 'sign-in']
AREA_OF = {'/': '_other', '/about': 'about', '/home': 'home', '/items': 'items', '/items/[itemId]': 'items',
           '/items/[itemId]/edit': 'items', '/items/new': 'items', '/join/[token]': 'join',
           '/join/preview': 'join', '/link/[token]': 'link', '/orphan': 'orphan', '/self': 'self',
           '/sign-in': 'sign-in'}
F_FIND_LINES = [
    'FIND no-inbound: route:/join/[token]',
    'FIND no-inbound: route:/orphan',
    'FIND no-inbound: route:/self',
    'FIND no-route: src/Home.tsx push /nope',
    'FIND no-route: src/comments.ts push /after',
    'FIND no-route: src/unused.ts push /ghost',
    'FIND unreached: rpc:dead_call',
    'FIND unreached: rpc:nested',
    'FIND unreached: rpc:too_deep',
    'FIND unreached: rpc:unused_rpc',
]


def merged(base, extra):
    out = dict(base)
    out.update(extra)
    return out


class Repo(object):
    """A throwaway git repo (in <tmp>/repo so a sibling directory can exist) run against one tool directory."""

    def __init__(self, files=None, config=FIXTURE_F_CONFIG, git=True, tool=None):
        self.parent = tempfile.mkdtemp(prefix='journey-test-')
        self.root = os.path.join(self.parent, 'repo')
        self.tool = tool or TOOL_DIR
        os.mkdir(self.root)
        if git:
            subprocess.run(['git', 'init', '-q'], cwd=self.root, env=ENV, check=True)
        for rel, content in (files or {}).items():
            self.put(rel, content)
        if config is not None:
            self.put('.claude/journeys.json', config if isinstance(config, str) else json.dumps(config))

    def put(self, rel, content):
        path = os.path.join(self.root, *rel.split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as handle:
            handle.write(content.encode('utf-8'))

    def path(self, rel):
        return os.path.join(self.root, *rel.split('/'))

    def run(self, *args, **kw):
        env = dict(ENV, **kw.get('env', {}))
        argv = [sys.executable] + list(kw.get('python', [])) + [os.path.join(self.tool, 'journey_map.py')]
        proc = subprocess.run(argv + ['--root', self.root] + list(args), cwd=self.root,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        return proc.returncode, proc.stdout.decode('utf-8'), proc.stderr.decode('utf-8')

    def generate(self, *args, **kw):
        code, out, err = self.run(*args, **kw)
        if code != 0:
            raise AssertionError('journey_map.py exited %d\nstdout:\n%s\nstderr:\n%s' % (code, out, err))
        return out

    def tree(self):
        base = self.path(OUT)
        found = {}
        for folder, _, names in os.walk(base):
            for name in names:
                full = os.path.join(folder, name)
                with open(full, 'rb') as handle:
                    found[os.path.relpath(full, base).replace(os.sep, '/')] = handle.read().decode('utf-8')
        return found

    def has_out(self):
        return os.path.exists(self.path(OUT))

    def cleanup(self):
        shutil.rmtree(self.parent, ignore_errors=True)


def sections(tree):
    """Every '## id' block of every area file as {id: {'file', 'bullets', 'order'}}."""
    found = {}
    for rel, text in tree.items():
        if not rel.startswith('areas/'):
            continue
        for part in re.split(r'^## ', text, flags=re.M)[1:]:
            lines = part.split('\n')
            bullets, order = {}, []
            for line in lines[1:]:
                m = re.match(r'^- ([A-Za-z ]+):\s?(.*)$', line)
                if m:
                    bullets[m.group(1)] = m.group(2)
                    order.append(m.group(1))
            found[lines[0].strip()] = {'file': rel, 'bullets': bullets, 'order': order}
    return found


def edge_list(bullet):
    if bullet.strip() == 'none':
        return []
    return ['%s (%s)' % m for m in re.findall(r'`([^`]+)` \(([^)]+)\)', bullet)]


def name_list(bullet):
    if bullet.strip() == 'none':
        return []
    return re.findall(r'`([^`]+)`', bullet)


def find_lines(stdout, kind=None):
    prefix = 'FIND ' + (kind + ': ' if kind else '')
    return [line for line in stdout.split('\n') if line.startswith(prefix)]


def readme_bullets(tree, heading):
    text = tree['README.md']
    at = text.index(heading)
    rest = re.split(r'^#{1,6} ', text[at + len(heading):], flags=re.M)[0]
    return [line[2:].strip() for line in rest.split('\n') if line.startswith('- ') and line[2:].strip() != 'none']


class Base(unittest.TestCase):
    def repo(self, **kw):
        repo = Repo(**kw)
        self.addCleanup(repo.cleanup)
        return repo

    def fixture(self, files=None, config=None):
        return self.repo(files=merged(FIXTURE_F_FILES, files or {}), config=merged(FIXTURE_F_CONFIG, config or {}))


class FixtureBase(Base):
    """Fixture F generated once for the read-only tests of a class."""

    @classmethod
    def setUpClass(cls):
        cls.f = Repo(files=FIXTURE_F_FILES)
        cls.out = cls.f.generate()
        cls.tree = cls.f.tree()
        cls.sec = sections(cls.tree)

    @classmethod
    def tearDownClass(cls):
        cls.f.cleanup()

    def out_of(self, sid):
        return edge_list(self.sec[sid]['bullets']['Out'])

    def in_of(self, sid):
        return edge_list(self.sec[sid]['bullets']['In'])

    def calls_of(self, sid):
        return name_list(self.sec[sid]['bullets']['Calls'])


# ================================================================ CLI contract

class WriteAndCheck(Base):
    def test_write_creates_readme_and_one_area_file_per_area_and_reports_counts(self):
        repo = self.fixture()
        code, out, _ = repo.run()
        self.assertEqual(code, 0)
        self.assertRegex(out.split('\n')[0],
                         r'^journey map: 13 routes, 1 layouts, \d+ edges, \d+ unresolved, 10 findings$')
        self.assertEqual(sorted(repo.tree()), sorted(['README.md'] + ['areas/%s.md' % a for a in F_AREAS]))

    def test_second_run_exits_0_and_leaves_every_byte_the_same(self):
        repo = self.fixture()
        repo.generate()
        before = repo.tree()
        code, _, _ = repo.run()
        self.assertEqual(code, 0)
        self.assertEqual(repo.tree(), before)

    def test_second_write_does_not_touch_files_that_are_already_current(self):
        repo = self.fixture()
        repo.generate()
        target = repo.path(OUT + '/areas/home.md')
        os.utime(target, (1000000000, 1000000000))
        repo.generate()
        self.assertEqual(int(os.stat(target).st_mtime), 1000000000)

    def test_check_before_any_write_exits_1_names_readme_prints_fix_line_and_writes_nothing(self):
        repo = self.fixture()
        code, out, _ = repo.run('--check')
        self.assertEqual(code, 1)
        self.assertIn('stale: docs/journeys/README.md', out)
        self.assertIn(FIX_LINE, out.split('\n'))
        self.assertTrue(out.startswith('stale: '))
        self.assertFalse(repo.has_out())

    def test_check_exits_0_once_written(self):
        repo = self.fixture()
        repo.generate()
        code, out, _ = repo.run('--check')
        self.assertEqual(code, 0)
        self.assertNotIn('stale:', out)

    def test_check_on_a_stale_map_never_repairs_it(self):
        repo = self.fixture()
        repo.generate()
        target = repo.path(OUT + '/areas/home.md')
        with open(target, 'ab') as handle:
            handle.write(b'\nhand edit\n')
        before = repo.tree()
        code, _, _ = repo.run('--check')
        self.assertEqual(code, 1)
        self.assertEqual(repo.tree(), before)

    def test_check_lists_exactly_the_hand_edited_area_file(self):
        repo = self.fixture()
        repo.generate()
        with open(repo.path(OUT + '/areas/home.md'), 'ab') as handle:
            handle.write(b'\nhand edit\n')
        code, out, _ = repo.run('--check')
        self.assertEqual(code, 1)
        self.assertEqual([l for l in out.split('\n') if l.startswith('stale: ')],
                         ['stale: docs/journeys/areas/home.md'])

    def test_check_lists_exactly_the_deleted_area_file(self):
        repo = self.fixture()
        repo.generate()
        os.remove(repo.path(OUT + '/areas/items.md'))
        code, out, _ = repo.run('--check')
        self.assertEqual(code, 1)
        self.assertEqual([l for l in out.split('\n') if l.startswith('stale: ')],
                         ['stale: docs/journeys/areas/items.md'])

    def test_extra_area_file_is_stale_and_the_next_write_deletes_it(self):
        repo = self.fixture()
        repo.generate()
        repo.put(OUT + '/areas/old.md', '## route:/old\n')
        code, out, _ = repo.run('--check')
        self.assertEqual(code, 1)
        self.assertEqual([l for l in out.split('\n') if l.startswith('stale: ')],
                         ['stale: docs/journeys/areas/old.md'])
        repo.generate()
        self.assertFalse(os.path.exists(repo.path(OUT + '/areas/old.md')))
        self.assertEqual(repo.run('--check')[0], 0)

    def test_crlf_line_endings_on_every_generated_file_count_as_current(self):
        repo = self.fixture()
        repo.generate()
        for rel, text in repo.tree().items():
            with open(repo.path(OUT + '/' + rel), 'wb') as handle:
                handle.write(text.replace('\n', '\r\n').encode('utf-8'))
        code, out, _ = repo.run('--check')
        self.assertEqual(code, 0)
        self.assertNotIn('stale:', out)

    def test_files_the_generator_does_not_own_survive_write_and_check_unreported(self):
        repo = self.fixture()
        repo.generate()
        repo.put(OUT + '/NOTES.md', '## route:/home\nhand written\n')
        repo.put(OUT + '/extra/x.md', 'extra\n')
        wrote = repo.run()
        checked = repo.run('--check')
        self.assertEqual((wrote[0], checked[0]), (0, 0))
        with open(repo.path(OUT + '/NOTES.md')) as handle:
            self.assertEqual(handle.read(), '## route:/home\nhand written\n')
        with open(repo.path(OUT + '/extra/x.md')) as handle:
            self.assertEqual(handle.read(), 'extra\n')
        self.assertNotRegex(wrote[1] + checked[1], r'NOTES|extra/x')

    def test_findings_never_change_the_exit_code_and_print_sorted(self):
        repo = self.fixture()
        wrote = repo.run()
        checked = repo.run('--check')
        self.assertEqual((wrote[0], checked[0]), (0, 0))
        self.assertEqual(find_lines(wrote[1]), sorted(F_FIND_LINES))
        self.assertEqual(find_lines(checked[1]), sorted(F_FIND_LINES))

    def test_a_project_with_no_findings_prints_no_findings(self):
        repo = self.repo(files={'app/index.tsx': NO_NAV},
                         config={'extractor': 'expo_router', 'routes_root': 'app', 'extensions': ['.tsx'],
                                 'entry_routes': ['/']})
        out = repo.generate()
        self.assertTrue(out.endswith('no findings\n'))
        self.assertRegex(out, r'^journey map: 1 routes, 0 layouts, 0 edges, 0 unresolved, 0 findings\n')

    def test_the_config_template_validates_against_an_expo_router_tree(self):
        repo = self.fixture()
        code, _, err = repo.run('--config', TEMPLATE)
        self.assertEqual((code, err), (0, ''))
        readme = repo.tree()['README.md']
        self.assertIn('Extractor: `expo_router`', readme)
        self.assertIn('Entry routes (reached by app start or deep link, not by in-app navigation): `/`.', readme)

    def test_a_config_outside_the_repository_is_named_in_the_fix_line(self):
        repo = self.fixture()
        with open(TEMPLATE) as handle:
            repo.put('tools/other.json', handle.read())
        code, out, _ = repo.run('--check', '--config', repo.path('tools/other.json'))
        self.assertEqual(code, 1)
        self.assertIn('python3 scripts/journey_map.py --config tools/other.json && git add docs/journeys', out)


class UsageErrors(Base):
    def case(self, name, stderr_has, config=None, files=None, args=(), prepare=None):
        repo = self.fixture(files=files)
        if config is not None:
            repo.put('.claude/journeys.json', config if isinstance(config, str) else json.dumps(config))
        os.mkdir(os.path.join(repo.parent, 'x'))
        if prepare:
            prepare(repo)
        code, out, err = repo.run(*args)
        with self.subTest(name):
            self.assertEqual(code, 2, 'stdout:\n%s\nstderr:\n%s' % (out, err))
            self.assertTrue(err.startswith('journey_map: '), err)
            self.assertIn(stderr_has, err)
            self.assertFalse(repo.has_out())
            self.assertNotIn('stale', out)

    def patch(self, **kw):
        return merged(FIXTURE_F_CONFIG, kw)

    def test_bad_invocations_and_configs_exit_2_with_their_own_message_and_write_nothing(self):
        p = self.patch
        self.case('unknown flag', 'unknown or incomplete option: --bogus', args=['--bogus'])
        self.case('--root without a value', 'unknown or incomplete option: --root', args=['--check', '--root'])
        self.case('invalid JSON', 'not valid JSON', config='{ not json')
        self.case('top level is a list', 'top level must be a JSON object', config='[]')
        self.case('unknown key', 'unknown key "bogus_key"', config=p(bogus_key=1))
        self.case('extractor with no module', 'journey_nope.py', config=p(extractor='nope'))
        self.case('extractor with an invalid name', 'extractor must be a name', config=p(extractor='Bad-Name'))
        self.case('routes_root missing', 'not a directory', config=p(routes_root='nowhere'))
        self.case('routes_root leaves the repo', 'inside the repository', config=p(routes_root='../x'))
        self.case('follow_depth true', 'follow_depth must be an integer', config=p(follow_depth=True))
        self.case('follow_depth -1', 'follow_depth must be an integer', config=p(follow_depth=-1))
        self.case('follow_depth 11', 'follow_depth must be an integer', config=p(follow_depth=11))
        self.case('empty extensions', 'extensions must be a non-empty list', config=p(extensions=[]))
        self.case('extension without a dot', 'extensions must be a non-empty list', config=p(extensions=['tsx']))
        self.case('area_regex without a group', 'area_regex needs a capture group', config=p(area_regex='^/x'))
        self.case('area_regex that is not a regex', 'area_regex is not a valid regex', config=p(area_regex='('))
        self.case('entry route that is no screen', 'entry_routes "/missing" is not a screen route',
                  config=p(entry_routes=['/missing']))
        self.case('catalog start matching no line', 'no line matches',
                  config=p(catalog=[{'kind': 'rpc', 'file': 'src/backend.ts', 'start': '^const NOTHING'}]))
        self.case('catalog file missing', 'is missing or not text',
                  config=p(catalog=[{'kind': 'rpc', 'file': 'src/no-such-file.ts', 'start': '^const HANDLERS'}]))
        self.case('catalog start that is not a regex', 'catalog.start is not a valid regex',
                  config=p(catalog=[{'kind': 'rpc', 'file': 'src/backend.ts', 'start': '('}]))
        self.case('two files that give the same route', 'both give',
                  files={'app/foo.tsx': NO_NAV, 'app/foo/index.tsx': NO_NAV})

    def test_duplicate_route_rule_names_both_files_and_the_route(self):
        repo = self.fixture(files={'app/foo.tsx': NO_NAV, 'app/foo/index.tsx': NO_NAV})
        code, _, err = repo.run()
        self.assertEqual(code, 2)
        self.assertIn('app/foo.tsx and app/foo/index.tsx both give route /foo', err)

    def test_two_layout_files_for_one_directory_are_also_a_duplicate(self):
        repo = self.fixture(files={'app/items/_layout.tsx': NO_NAV, 'app/items/_layout.ts': NO_NAV})
        code, _, err = repo.run('--check')
        self.assertEqual(code, 2)
        self.assertIn('both give layout /items', err)

    def test_unknown_keys_inside_backend_catalog_and_navigation_are_rejected(self):
        cases = [
            ('backend', [{'kind': 'rpc', 'call': 'api.rpc', 'extra': 1}], 'unknown key "extra" in backend'),
            ('catalog', [{'kind': 'rpc', 'file': 'src/backend.ts', 'start': '^const HANDLERS', 'extra': 1}],
             'unknown key "extra" in catalog'),
            ('navigation', {'calls': ['router.push'], 'extra': []}, 'unknown key "extra" in navigation'),
        ]
        for key, value, message in cases:
            repo = self.fixture(config={key: value})
            code, _, err = repo.run()
            with self.subTest(key):
                self.assertEqual(code, 2)
                self.assertTrue(err.startswith('journey_map: '))
                self.assertIn(message, err)

    def test_backend_entries_need_exactly_one_of_call_or_member_of_and_a_dotted_name(self):
        cases = [
            ([{'kind': 'rpc'}], 'exactly one of call or member_of'),
            ([{'kind': 'rpc', 'call': 'a.b', 'member_of': 'a'}], 'exactly one of call or member_of'),
            ([{'kind': 'rpc', 'call': 'a b'}], 'dotted names'),
            ([{'kind': 'Bad Kind', 'call': 'a.b'}], 'kind must match'),
            ([{'kind': 'rpc', 'file': 'x'}], 'unknown key "file" in backend'),
        ]
        for backend, message in cases:
            repo = self.fixture(config={'backend': backend})
            code, _, err = repo.run()
            with self.subTest(backend):
                self.assertEqual(code, 2)
                self.assertIn(message, err)

    def test_missing_config_files_and_a_root_that_is_not_a_git_work_tree_exit_2(self):
        repo = self.fixture()
        code, _, err = repo.run('--config', repo.path('no-such.json'))
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith('journey_map: config file not found'), err)
        self.assertFalse(repo.has_out())

        none = self.repo(files=FIXTURE_F_FILES, config=None)
        code, _, err = none.run()
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith('journey_map: config file not found'), err)

        no_git = self.repo(files=FIXTURE_F_FILES, git=False)
        code, _, err = no_git.run()
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith('journey_map: '), err)
        self.assertIn('not a git work tree', err)
        self.assertFalse(no_git.has_out())

    def test_write_mode_exits_2_with_the_prefix_when_the_areas_directory_is_a_file(self):
        repo = self.fixture()
        repo.put(OUT + '/areas', 'this is a file, not a directory\n')
        code, out, err = repo.run()
        self.assertEqual(code, 2, out + err)
        self.assertTrue(err.startswith('journey_map: cannot read or write a file: '), err)
        self.assertNotIn('Traceback', err)
        self.assertNotEqual(code, 1)
        with open(repo.path(OUT + '/areas')) as handle:
            self.assertEqual(handle.read(), 'this is a file, not a directory\n')

    def test_check_mode_with_the_areas_directory_as_a_file_is_stale_not_a_crash(self):
        repo = self.fixture()
        repo.put(OUT + '/areas', 'file\n')
        code, out, err = repo.run('--check')
        self.assertEqual((code, err), (1, ''))
        self.assertIn('stale: docs/journeys/areas/home.md', out)


class LazySiblingAndExtractorLoading(Base):
    def test_a_missing_journey_render_is_exit_2_with_the_prefix_never_exit_1(self):
        tool = make_tool(skip=('journey_render.py',))
        self.addCleanup(shutil.rmtree, os.path.dirname(tool), True)
        repo = self.repo(files=FIXTURE_F_FILES, tool=tool)
        for args in ([], ['--check']):
            code, out, err = repo.run(*args)
            with self.subTest(args):
                self.assertEqual(code, 2)
                self.assertTrue(err.startswith('journey_map: '), err)
                self.assertIn('journey_render.py is missing', err)
                self.assertEqual(out, '')
        self.assertFalse(repo.has_out())

    def test_importing_the_core_without_its_sibling_does_not_fail(self):
        tool = make_tool(skip=('journey_render.py',))
        self.addCleanup(shutil.rmtree, os.path.dirname(tool), True)
        module = load_module(os.path.join(tool, 'journey_map.py'), 'journey_map_without_render')
        self.assertTrue(callable(module.run))

    def test_a_missing_extractor_module_is_exit_2_and_names_the_file(self):
        tool = make_tool(skip=('journey_expo_router.py',))
        self.addCleanup(shutil.rmtree, os.path.dirname(tool), True)
        repo = self.repo(files=FIXTURE_F_FILES, tool=tool)
        code, _, err = repo.run()
        self.assertEqual(code, 2)
        self.assertIn('no journey_expo_router.py next to journey_map.py', err)

    def test_an_extractor_loads_by_name_from_the_tool_directory_and_wins_over_nothing_on_sys_path(self):
        tool = make_tool()
        self.addCleanup(shutil.rmtree, os.path.dirname(tool), True)
        shutil.copy(os.path.join(tool, 'journey_expo_router.py'), os.path.join(tool, 'journey_other_stack.py'))
        repo = self.repo(files=FIXTURE_F_FILES, config=merged(FIXTURE_F_CONFIG, {'extractor': 'other_stack'}),
                         tool=tool)
        repo.generate()
        self.assertIn('Extractor: `other_stack`', repo.tree()['README.md'])

    def test_an_extractor_that_fails_to_import_or_lacks_a_function_is_exit_2(self):
        tool = make_tool()
        self.addCleanup(shutil.rmtree, os.path.dirname(tool), True)
        with open(os.path.join(tool, 'journey_broken.py'), 'w') as handle:
            handle.write('raise RuntimeError("boom at import")\n')
        with open(os.path.join(tool, 'journey_partial.py'), 'w') as handle:
            handle.write('def classify(stem):\n    return None\n')
        for name, expected in (('broken', 'failed to load: boom at import'),
                               ('partial', 'journey_partial.py has no analyze function')):
            repo = self.repo(files=FIXTURE_F_FILES, config=merged(FIXTURE_F_CONFIG, {'extractor': name}),
                             tool=tool)
            code, _, err = repo.run()
            with self.subTest(name):
                self.assertEqual(code, 2)
                self.assertTrue(err.startswith('journey_map: '), err)
                self.assertIn(expected, err)

    def test_an_unexpected_failure_inside_an_extractor_exits_2_never_1(self):
        tool = make_tool()
        self.addCleanup(shutil.rmtree, os.path.dirname(tool), True)
        with open(os.path.join(tool, 'journey_expo_router.py')) as handle:
            source = handle.read()
        with open(os.path.join(tool, 'journey_boom.py'), 'w') as handle:
            handle.write(source + '\n\ndef analyze(text, cfg):\n    raise RuntimeError("kaboom")\n')
        repo = self.repo(files=FIXTURE_F_FILES, config=merged(FIXTURE_F_CONFIG, {'extractor': 'boom'}), tool=tool)
        for args in ([], ['--check']):
            code, out, err = repo.run(*args)
            with self.subTest(args):
                self.assertEqual(code, 2)
                self.assertTrue(err.startswith('journey_map: unexpected RuntimeError: kaboom'), err)
                self.assertNotIn('stale', out)

    def test_main_turns_any_unexpected_exception_into_exit_2_with_the_prefix(self):
        module = load_module(os.path.join(TOOL_DIR, 'journey_map.py'), 'journey_map_main_probe')
        stderr = io.TextIOWrapper(io.BytesIO(), encoding='utf-8')
        with mock.patch.object(module, 'run', side_effect=ValueError('surprise')), \
                mock.patch.object(sys, 'stderr', stderr):
            code = module.main(['--check'])
            stderr.flush()
            text = stderr.buffer.getvalue().decode('utf-8')
        self.assertEqual(code, 2)
        self.assertEqual(text, 'journey_map: unexpected ValueError: surprise\n')

    def test_main_passes_the_exit_status_of_run_through(self):
        module = load_module(os.path.join(TOOL_DIR, 'journey_map.py'), 'journey_map_main_probe2')
        for status in (0, 1, 2):
            with mock.patch.object(module, 'run', return_value=status):
                self.assertEqual(module.main([]), status)


class Determinism(Base):
    def test_identical_bytes_across_hash_seeds_deleted_output_and_checkout_paths(self):
        repo = self.fixture()
        snapshots, stdouts = [], []
        for seed in ('1', '2', 'random'):
            shutil.rmtree(repo.path(OUT), ignore_errors=True)
            stdouts.append(repo.generate(env={'PYTHONHASHSEED': seed}))
            snapshots.append(repo.tree())
        shutil.rmtree(repo.path(OUT), ignore_errors=True)
        stdouts.append(repo.generate())
        snapshots.append(repo.tree())
        elsewhere = self.fixture()
        stdouts.append(elsewhere.generate())
        snapshots.append(elsewhere.tree())
        self.assertGreater(len(snapshots[0]), 5)
        for snap in snapshots[1:]:
            self.assertEqual(snap, snapshots[0])
        for out in stdouts[1:]:
            self.assertEqual(out, stdouts[0])

    def test_no_dates_or_times_in_any_output_file(self):
        repo = self.fixture()
        repo.generate()
        text = '\n'.join(repo.tree().values())
        self.assertGreater(len(text), 500)
        self.assertNotRegex(text, r'\d{4}-\d{2}-\d{2}')
        self.assertNotRegex(text, r'\d{2}:\d{2}:\d{2}')

    def test_python_dash_S_and_PYTHONSAFEPATH_give_the_same_bytes_as_a_plain_run(self):
        plain = self.fixture()
        plain.generate()
        bare = self.fixture()
        self.assertEqual(bare.run(python=['-S'])[0], 0)
        safe = self.fixture()
        code, _, err = safe.run(env={'PYTHONSAFEPATH': '1'})
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(bare.tree(), plain.tree())
        self.assertEqual(safe.tree(), plain.tree())

    def test_output_is_utf8_with_lf_line_endings_and_a_trailing_newline(self):
        repo = self.fixture(files={'app/caf\u00e9.tsx': NO_NAV})
        repo.generate()
        for rel, text in repo.tree().items():
            with self.subTest(rel):
                self.assertNotIn('\r', text)
                self.assertTrue(text.endswith('\n'))
        # the area file name is sanitised to [A-Za-z0-9._-]; the route id keeps the real characters
        self.assertIn('## route:/caf\u00e9\n', repo.tree()['areas/caf_.md'])


# ================================================================ routes and navigation

class RoutesAndNavigation(FixtureBase):
    def test_lists_exactly_the_13_screen_routes_each_in_its_area_file_sorted_within_a_file(self):
        routes = [sid for sid in self.sec if sid.startswith('route:')]
        self.assertEqual(sorted(routes), sorted('route:' + r for r in F_ROUTES))
        for sid in routes:
            self.assertEqual(self.sec[sid]['file'], 'areas/%s.md' % AREA_OF[sid[len('route:'):]])
        in_items = [sid for sid, s in self.sec.items() if s['file'] == 'areas/items.md']
        self.assertEqual(in_items, ['route:/items', 'route:/items/[itemId]', 'route:/items/[itemId]/edit',
                                    'route:/items/new'])

    def test_non_route_files_get_no_heading_and_the_layout_has_no_in_or_findings(self):
        for bad in ('_layout', '+not-found', '_helpers', 'readme'):
            self.assertEqual([h for h in self.sec if bad in h], [])
        self.assertEqual([h for h in self.sec if h.startswith('layout:')], ['layout:/'])
        layout = self.sec['layout:/']
        self.assertEqual(layout['file'], 'areas/_other.md')
        for label in ('File', 'Out', 'Calls'):
            self.assertIn(label, layout['order'])
        for label in ('In', 'Findings'):
            self.assertNotIn(label, layout['order'])

    def test_every_configured_verb_yields_an_edge_in_out_and_in(self):
        cases = [('route:/home', 'route:/items', 'push'), ('route:/sign-in', 'route:/home', 'replace'),
                 ('route:/home', 'route:/join/preview', 'navigate'), ('layout:/', 'route:/about', 'Link'),
                 ('route:/', 'route:/sign-in', 'Redirect')]
        for source, target, verb in cases:
            with self.subTest(verb):
                self.assertIn('%s (%s)' % (target, verb), self.out_of(source))
                self.assertIn('%s (%s)' % (source, verb), self.in_of(target))

    def test_dismissTo_with_a_template_target_resolves_to_the_dynamic_route(self):
        repo = self.fixture(files={
            'app/self.tsx': 'export default function Self() { router.dismissTo(`/items/${x}`); return null; }\n'})
        repo.generate()
        sec = sections(repo.tree())
        self.assertEqual(edge_list(sec['route:/self']['bullets']['Out']), ['route:/items/[itemId] (dismissTo)'])
        self.assertIn('route:/self (dismissTo)', edge_list(sec['route:/items/[itemId]']['bullets']['In']))

    def test_a_dynamic_target_takes_the_dynamic_route_not_the_static_sibling(self):
        self.assertEqual(self.in_of('route:/items/[itemId]'), ['route:/home (push)'])
        self.assertEqual(self.in_of('route:/items/new'), ['route:/items (push)'])
        self.assertNotIn('FIND no-inbound: route:/items/[itemId]', find_lines(self.out))

    def test_query_and_fragment_are_stripped_from_a_target(self):
        self.assertEqual(self.in_of('route:/items/[itemId]/edit'), ['route:/home (push)'])
        self.assertNotIn('FIND no-inbound: route:/items/[itemId]/edit', find_lines(self.out))

    def test_static_beats_dynamic_so_join_token_has_no_inbound_edge(self):
        self.assertEqual(self.in_of('route:/join/preview'), ['route:/home (navigate)'])
        self.assertEqual(self.in_of('route:/join/[token]'), [])
        self.assertEqual(self.sec['route:/join/[token]']['bullets']['In'], 'none')
        self.assertIn('FIND no-inbound: route:/join/[token]', find_lines(self.out))

    def test_layout_edges_count_as_inbound_for_the_screen_they_name(self):
        self.assertEqual(self.in_of('route:/about'), ['layout:/ (Link)'])
        self.assertNotIn('FIND no-inbound: route:/about', find_lines(self.out))

    def test_a_const_bound_once_substitutes_one_level_into_a_template(self):
        self.assertEqual(self.in_of('route:/items/new'), ['route:/items (push)'])
        self.assertIn('`app/items/index.tsx` dismissTo `next`', self.sec['route:/items']['bullets']['Unresolved out'])

    def test_comments_and_string_contents_are_not_code(self):
        text = '\n'.join(self.tree.values())
        for ghost in ('/commented', '/in-string', 'commented_rpc'):
            self.assertNotIn(ghost, text)
            self.assertNotIn(ghost, self.out)

    def test_an_apostrophe_in_jsx_text_does_not_hide_the_next_line(self):
        self.assertIn('FIND no-route: src/comments.ts push /after', find_lines(self.out))

    def test_import_depth_two_stops_at_the_second_level_and_skips_excluded_files(self):
        self.assertEqual(self.calls_of('route:/home'), ['read:home', 'rpc:one_call', 'rpc:save_item'])
        self.assertEqual(self.in_of('route:/orphan'), [])
        self.assertIn('Imports followed from each route file: 2 levels', self.tree['README.md'])

    def test_import_depth_three_reaches_orphan_and_too_deep_and_a_cycle_changes_nothing(self):
        deep = self.fixture(config={'follow_depth': 3})
        deep.generate()
        sec = sections(deep.tree())
        self.assertEqual(edge_list(sec['route:/orphan']['bullets']['In']), ['route:/home (push)'])
        self.assertEqual(name_list(sec['route:/home']['bullets']['Calls']),
                         ['read:home', 'rpc:one_call', 'rpc:save_item', 'rpc:too_deep'])
        plain = self.fixture(config={'follow_depth': 10})
        out_plain = plain.generate()
        cyclic = self.fixture(files={'src/depth/two.ts': FIXTURE_F_FILES['src/depth/two.ts']
                                     + "import { one } from './one';\n"}, config={'follow_depth': 10})
        out_cyclic = cyclic.generate()
        self.assertEqual(cyclic.tree(), plain.tree())
        self.assertEqual(out_cyclic, out_plain)
        # the cycle really is in the graph: depth 10 still lists each name once
        self.assertEqual(name_list(sections(cyclic.tree())['route:/home']['bullets']['Calls']),
                         ['read:home', 'rpc:one_call', 'rpc:save_item', 'rpc:too_deep'])

    def test_a_depth_of_zero_follows_no_imports_at_all(self):
        repo = self.fixture(config={'follow_depth': 0})
        repo.generate()
        sec = sections(repo.tree())
        self.assertEqual(name_list(sec['route:/home']['bullets']['Calls']), [])
        self.assertEqual(edge_list(sec['route:/home']['bullets']['Out']), [])


class UnresolvedTargets(Base):
    FORMS = '\n'.join([
        "const target = '/about';",
        'const t2 = `/items/${x}`;',
        "export function A() { const dup = '/join'; router.push(`${dup}/x`); }",
        "export function B() { const dup = '/link'; return dup; }",
        'export default function Forms() {',
        '  router.push(target);',
        '  router.push(t2);',
        '  router.push(pathFor(id));',
        "  router.push(a ? '/x' : '/y');",
        "  router.push('relative');",
        '  router.push(`/items/item-${id}`);',
        "  return <Link href={{ pathname: '/about' }} />;",
        '}',
        '',
    ])

    def test_const_substitution_resolves_and_every_other_form_is_listed_with_its_expression(self):
        repo = self.fixture(files={'app/forms.tsx': self.FORMS})
        repo.generate()
        sec = sections(repo.tree())['route:/forms']['bullets']
        self.assertEqual(edge_list(sec['Out']), ['route:/about (push)', 'route:/items/[itemId] (push)'])
        self.assertNotIn('route:/forms (Link)', edge_list(sections(repo.tree())['route:/about']['bullets']['In']))
        unresolved = sec['Unresolved out']
        expectations = [('push', '`${dup}/x`', '``'), ('push', 'pathFor(id)', '`'),
                        ('push', "a ? '/x' : '/y'", '`'), ('push', "'relative'", '`'),
                        ('push', '`/items/item-${id}`', '``'), ('Link', "{ pathname: '/about' }", '`')]
        for verb, expr, fence in expectations:
            with self.subTest(expr):
                pattern = '`app/forms\\.tsx` %s %s\\s?%s\\s?%s' % (verb, fence, re.escape(expr), fence)
                self.assertRegex(unresolved, pattern)

    def test_a_const_bound_twice_in_one_file_is_never_substituted(self):
        repo = self.fixture(files={'app/forms.tsx': "export function A() { const dup = '/about'; router.push(dup); }\n"
                                                    "export function B() { const dup = '/home'; return dup; }\n"})
        repo.generate()
        sec = sections(repo.tree())['route:/forms']['bullets']
        self.assertEqual(edge_list(sec['Out']), [])
        self.assertIn('`app/forms.tsx` push `dup`', sec['Unresolved out'])

    def test_unresolved_expressions_never_become_no_route_findings(self):
        repo = self.fixture(files={'app/forms.tsx': self.FORMS})
        out = repo.generate()
        self.assertEqual(find_lines(out, 'no-route'),
                         ['FIND no-route: src/Home.tsx push /nope', 'FIND no-route: src/comments.ts push /after',
                          'FIND no-route: src/unused.ts push /ghost'])

    def test_backticks_inside_an_expression_get_a_longer_code_fence(self):
        repo = self.fixture(files={'app/forms.tsx': 'router.push(`${dup}/x`);\n'})
        repo.generate()
        self.assertIn('push `` `${dup}/x` ``', repo.tree()['areas/forms.md'])


class CallSpellingsComeFromConfig(Base):
    def test_only_the_configured_spellings_are_found(self):
        repo = self.repo(
            files={'app/index.tsx': "nav.go('/a');\nrouter.push('/b');\nclient.call('x1');\napi.rpc('x2');\n",
                   'app/a.tsx': NO_NAV},
            config={'extractor': 'expo_router', 'routes_root': 'app', 'extensions': ['.tsx'],
                    'entry_routes': ['/'], 'navigation': {'calls': ['nav.go'], 'jsx_href': []},
                    'backend': [{'kind': 'rpc', 'call': 'client.call'}]})
        out = repo.generate()
        sec = sections(repo.tree())['route:/']['bullets']
        self.assertEqual(edge_list(sec['Out']), ['route:/a (go)'])
        self.assertEqual(name_list(sec['Calls']), ['rpc:x1'])
        self.assertNotIn('x2', '\n'.join(repo.tree().values()))
        self.assertRegex(out, r'(?m)^journey map: 2 routes, 0 layouts, 1 edges, 0 unresolved, 0 findings$')
        self.assertIn('no findings', out)

    def test_extra_whitespace_inside_a_dotted_call_name_is_tolerated(self):
        repo = self.fixture(files={'app/self.tsx': "router\n  .push('/about');\n"})
        repo.generate()
        self.assertEqual(edge_list(sections(repo.tree())['route:/self']['bullets']['Out']), ['route:/about (push)'])

    def test_a_longer_identifier_ending_in_the_call_name_is_not_a_match(self):
        repo = self.fixture(files={'app/self.tsx': "myrouter.push('/about');\nxrouter.push('/home');\n"})
        repo.generate()
        self.assertEqual(edge_list(sections(repo.tree())['route:/self']['bullets']['Out']), [])


# ================================================================ calls and findings

class BackendCalls(FixtureBase):
    def test_a_name_on_a_following_line_is_found_and_so_is_a_double_quoted_one(self):
        self.assertIn('rpc:save_item', self.calls_of('route:/home'))
        self.assertNotIn('FIND unreached: rpc:save_item', find_lines(self.out))
        dq = self.fixture(files={'src/Home.tsx': FIXTURE_F_FILES['src/Home.tsx'].replace("'save_item'", '"save_item"')})
        self.assertIn("'save_item'", FIXTURE_F_FILES['src/Home.tsx'])
        out = dq.generate()
        self.assertIn('rpc:save_item', name_list(sections(dq.tree())['route:/home']['bullets']['Calls']))
        self.assertNotIn('FIND unreached: rpc:save_item', find_lines(out))

    def test_a_call_with_a_variable_name_is_listed_unresolved_with_file_and_expression(self):
        self.assertIn('`app/items/index.tsx` rpc `op`', self.sec['route:/items']['bullets']['Unresolved calls'])
        self.assertEqual(self.calls_of('route:/items'), [])

    def test_a_template_literal_with_a_placeholder_is_not_a_literal_call_name(self):
        repo = self.fixture(files={'src/Home.tsx': FIXTURE_F_FILES['src/Home.tsx'] + 'api.rpc(`save_${kind}`);\n'})
        repo.generate()
        bullets = sections(repo.tree())['route:/home']['bullets']
        self.assertIn('save_${kind}', bullets['Unresolved calls'])
        self.assertNotIn('save_$', bullets['Calls'])

    def test_one_name_called_from_two_files_in_the_closure_is_listed_once(self):
        repo = self.fixture(files={'src/comments.ts': FIXTURE_F_FILES['src/comments.ts'] + 'api.reads.home();\n'})
        repo.generate()
        self.assertEqual(name_list(sections(repo.tree())['route:/home']['bullets']['Calls']),
                         ['read:home', 'rpc:one_call', 'rpc:save_item'])

    def test_catalog_takes_only_the_depth_one_keys_of_the_block(self):
        no_save = FIXTURE_F_FILES['src/Home.tsx'].replace("  api.rpc(\n    'save_item',\n    {});\n", '')
        self.assertNotIn('save_item', no_save)
        repo = self.fixture(files={'src/Home.tsx': no_save})
        out = repo.generate()
        self.assertEqual(find_lines(out, 'unreached'),
                         ['FIND unreached: rpc:dead_call', 'FIND unreached: rpc:nested',
                          'FIND unreached: rpc:save_item', 'FIND unreached: rpc:too_deep',
                          'FIND unreached: rpc:unused_rpc'])
        self.assertNotIn('inner_key', '\n'.join(repo.tree().values()))
        self.assertNotIn('inner_key', out)

    def test_a_catalog_name_never_called_is_reported_even_without_a_literal_call_site(self):
        # nested/unused_rpc exist only in the catalog; dead_call/too_deep only at call sites no route reaches
        self.assertIn('FIND unreached: rpc:unused_rpc', find_lines(self.out))
        self.assertIn('FIND unreached: rpc:dead_call', find_lines(self.out))


class Findings(FixtureBase):
    def test_no_inbound_is_exactly_join_token_orphan_and_self_and_omits_entry_routes(self):
        self.assertEqual(find_lines(self.out, 'no-inbound'),
                         ['FIND no-inbound: route:/join/[token]', 'FIND no-inbound: route:/orphan',
                          'FIND no-inbound: route:/self'])
        self.assertIn('route:/self', self.sec['route:/self']['bullets']['In'])
        readme = readme_bullets(self.tree, '### No inbound navigation')
        self.assertEqual(len(readme), 3)
        for pattern in ('/join/[token]', '/orphan', '/self'):
            self.assertEqual(len([b for b in readme if pattern in b]), 1)
        for entry in ('route:/`', 'route:/link/[token]'):
            self.assertFalse([b for b in readme if entry in b], entry)

    def test_readme_stdout_and_each_findings_line_agree(self):
        flagged = set(l[len('FIND no-inbound: '):] for l in find_lines(self.out, 'no-inbound'))
        screens = [(sid, s) for sid, s in self.sec.items() if sid.startswith('route:')]
        self.assertEqual(len(screens), 13)
        disagreements = [sid for sid, s in screens if (s['bullets']['Findings'].strip() != 'none') != (sid in flagged)]
        self.assertEqual(disagreements, [])
        self.assertEqual(len(readme_bullets(self.tree, '### No inbound navigation')), len(flagged))

    def test_no_route_is_exactly_the_three_resolved_targets_that_match_nothing(self):
        self.assertEqual(find_lines(self.out, 'no-route'),
                         ['FIND no-route: src/Home.tsx push /nope', 'FIND no-route: src/comments.ts push /after',
                          'FIND no-route: src/unused.ts push /ghost'])
        readme = readme_bullets(self.tree, '### Target matches no route')
        self.assertEqual(len(readme), 3)
        for bullet in readme:
            self.assertNotRegex(bullet, r'\bnext\b|\bop\b')

    def test_a_dynamic_target_that_matches_no_route_shows_its_placeholder_form(self):
        repo = self.fixture(files={'src/unused.ts': "router.push(`/ghost/${id}`);\n"})
        out = repo.generate()
        self.assertIn('FIND no-route: src/unused.ts push /ghost/${}', find_lines(out))

    def test_unreached_is_dead_call_nested_too_deep_and_unused_rpc_never_a_reached_name(self):
        self.assertEqual(find_lines(self.out, 'unreached'),
                         ['FIND unreached: rpc:dead_call', 'FIND unreached: rpc:nested',
                          'FIND unreached: rpc:too_deep', 'FIND unreached: rpc:unused_rpc'])
        readme = readme_bullets(self.tree, '### Backend call no route reaches')
        self.assertEqual(len(readme), 4)
        for reached in ('rpc:save_item', 'rpc:one_call', 'read:home'):
            self.assertEqual([b for b in readme if reached in b], [])

    def test_a_route_reached_only_through_a_layout_is_not_flagged_but_a_layout_is_never_a_target(self):
        repo = self.fixture(files={'src/Header.tsx': 'export function Header() { return <Link href="/">x</Link>; }\n'})
        out = repo.generate()
        self.assertNotIn('FIND no-inbound: route:/', find_lines(out))
        self.assertIn('FIND no-inbound: route:/about', find_lines(out))


# ================================================================ extractor contract

class ExtractorImports(unittest.TestCase):
    def resolve(self, spec, importer, files, extensions=('.tsx', '.ts')):
        return ex.resolve_import(spec, importer, list(extensions), set(files).__contains__)

    def test_spec_plus_extension_is_tried_in_the_configured_extension_order(self):
        both = ['src/a.ts', 'src/a.tsx']
        self.assertEqual(self.resolve('./a', 'src/x.ts', both), 'src/a.tsx')
        self.assertEqual(self.resolve('./a', 'src/x.ts', both, ('.ts', '.tsx')), 'src/a.ts')

    def test_spec_slash_index_plus_extension_resolves_in_extension_order(self):
        self.assertEqual(self.resolve('./a', 'src/x.ts', ['src/a/index.ts']), 'src/a/index.ts')
        both = ['src/a/index.ts', 'src/a/index.tsx']
        self.assertEqual(self.resolve('./a', 'src/x.ts', both), 'src/a/index.tsx')
        self.assertEqual(self.resolve('./a', 'src/x.ts', both, ('.ts', '.tsx')), 'src/a/index.ts')

    def test_a_file_beats_a_directory_index_of_the_same_name_whatever_the_extension(self):
        files = ['src/a.ts', 'src/a/index.tsx']
        self.assertEqual(self.resolve('./a', 'src/x.ts', files), 'src/a.ts')

    def test_parent_relative_specs_resolve_and_specs_leaving_the_repository_do_not(self):
        self.assertEqual(self.resolve('../lib/util', 'src/deep/x.ts', ['src/lib/util.ts']), 'src/lib/util.ts')
        self.assertIsNone(self.resolve('../../../etc/x', 'src/x.ts', ['etc/x.ts']))
        self.assertIsNone(self.resolve('./missing', 'src/x.ts', ['src/a.ts']))

    def test_an_extension_already_in_the_spec_is_not_stripped(self):
        self.assertEqual(self.resolve('./data.json', 'src/x.ts', ['src/data.json.ts']), 'src/data.json.ts')
        self.assertIsNone(self.resolve('./data.json', 'src/x.ts', ['src/data.ts']))

    def test_only_relative_specs_are_collected_as_imports(self):
        text = ("import a from './a';\nimport b from 'react';\nexport { c } from \"../c\";\n"
                "const d = require('./d');\nconst e = import('./e');\nimport './side';\n")
        cfg = {'navigation': {'calls': [], 'jsx_href': []}, 'backend': []}
        self.assertEqual(ex.analyze(text, cfg)['imports'], ['../c', './a', './d', './e', './side'])

    def test_an_import_inside_a_comment_or_string_is_ignored(self):
        text = "// import x from './nope';\nconst s = \"from './nope2'\";\n/* require('./nope3') */\n"
        cfg = {'navigation': {'calls': [], 'jsx_href': []}, 'backend': []}
        self.assertEqual(ex.analyze(text, cfg)['imports'], [])


class ExtractorTargets(unittest.TestCase):
    CFG = {'navigation': {'calls': ['router.push'], 'jsx_href': ['Link']}, 'backend': []}

    def nav(self, text):
        return ex.analyze(text, self.CFG)['nav']

    def test_nested_placeholders_in_a_template_do_not_end_the_template_early(self):
        text = "router.push(`/a/${list[`k${i}`]}/edit`);\nrouter.push('/after');\n"
        nav = self.nav(text)
        self.assertEqual([n[2] for n in nav], [('a', None, 'edit'), ('after',)])

    def test_balanced_braces_inside_a_placeholder_still_resolve(self):
        text = "router.push(`/a/${fn({ k: 1 })}/b`);\nrouter.push('/after');\n"
        self.assertEqual([n[2] for n in self.nav(text)], [('a', None, 'b'), ('after',)])

    def test_a_brace_inside_a_string_or_comment_in_a_placeholder_is_unresolved_but_keeps_the_lexer_in_sync(self):
        # Conservative by design: the target reads as unresolved (never guessed), and the next call is still found.
        for inner in ("fn({ k: '}' })", 'x /* } */'):
            text = "router.push(`/a/${%s}/b`);\nrouter.push('/after');\n" % inner
            with self.subTest(inner):
                self.assertEqual([n[2] for n in self.nav(text)], [None, ('after',)])

    def test_an_escaped_quote_does_not_end_a_string(self):
        text = "router.push('/it\\'s');\nrouter.push('/next');\n"
        nav = self.nav(text)
        self.assertEqual([n[2] for n in nav], [("it\\'s",), ('next',)])

    def test_an_escaped_backslash_before_the_closing_quote_does_end_the_string(self):
        text = "const p = '\\\\'; router.push('/z');\n"
        self.assertEqual([n[2] for n in self.nav(text)], [('z',)])

    def test_an_escaped_backtick_does_not_end_a_template(self):
        text = "router.push(`/a\\`b`);\nrouter.push('/after');\n"
        self.assertEqual([n[2] for n in self.nav(text)], [("a\\`b",), ('after',)])

    def test_a_string_that_never_closes_ends_at_the_newline(self):
        text = "const s = 'oops;\nrouter.push('/after');\n"
        self.assertEqual([n[2] for n in self.nav(text)], [('after',)])

    def test_a_leading_member_expression_placeholder_stays_unresolved(self):
        for text in ("router.push(`${obj.base}/x`);\n", "const obj = '/items';\nrouter.push(`${obj.base}/x`);\n",
                     "router.push(`${base()}/x`);\n"):
            with self.subTest(text):
                (verb, expr, target), = self.nav(text)
                self.assertIsNone(target)
                self.assertEqual(expr, text.split('push(')[1].split(');')[0])

    def test_a_leading_identifier_placeholder_resolves_only_through_a_single_const(self):
        resolved = self.nav("const base = '/items';\nrouter.push(`${base}/x`);\n")
        self.assertEqual(resolved[0][2], ('items', 'x'))
        unbound = self.nav("router.push(`${base}/x`);\n")
        self.assertIsNone(unbound[0][2])
        rebound = self.nav("const base = '/a';\nfunction f() { const base = '/b'; }\nrouter.push(`${base}/x`);\n")
        self.assertIsNone(rebound[0][2])

    def test_a_const_template_with_its_own_placeholder_keeps_that_placeholder(self):
        nav = self.nav("const base = `/items/${id}`;\nrouter.push(`${base}/edit`);\n")
        self.assertEqual(nav[0][2], ('items', None, 'edit'))

    def test_a_placeholder_in_the_middle_of_a_segment_is_unresolved(self):
        self.assertIsNone(self.nav("router.push(`/items/x-${id}`);\n")[0][2])
        self.assertIsNone(self.nav("router.push(`/items/${a}${b}`);\n")[0][2])

    def test_query_fragment_trailing_slash_and_the_root_target(self):
        self.assertEqual(self.nav("router.push('/a/b?x=1');\n")[0][2], ('a', 'b'))
        self.assertEqual(self.nav("router.push('/a/b#frag');\n")[0][2], ('a', 'b'))
        self.assertEqual(self.nav("router.push('/a/b/');\n")[0][2], ('a', 'b'))
        self.assertEqual(self.nav("router.push('/');\n")[0][2], ())
        self.assertEqual(self.nav("router.push('/?x=1');\n")[0][2], ())
        self.assertEqual(self.nav("router.push(`/a/${id}?x=${y}`);\n")[0][2], ('a', None))

    def test_relative_and_empty_targets_are_unresolved(self):
        self.assertIsNone(self.nav("router.push('a/b');\n")[0][2])
        self.assertIsNone(self.nav("router.push('');\n")[0][2])
        self.assertIsNone(self.nav("router.push('//a');\n")[0][2])

    def test_jsx_href_forms(self):
        text = ('<Link href="/a">x</Link>\n<Link href={"/b"}>x</Link>\n<Link style={{ a: 1 }} href="/c" />\n'
                '<Link href={{ pathname: "/d" }} />\n<LinkButton href="/e" />\n<Link.Foo href="/f" />\n'
                '<Link onPress={() => x(1)} href={`/g/${id}`} />\n')
        nav = self.nav(text)
        self.assertEqual([(n[0], n[2]) for n in nav],
                         [('Link', ('a',)), ('Link', ('b',)), ('Link', ('c',)), ('Link', None),
                          ('Link', ('g', None))])

    def test_a_call_with_no_argument_is_not_a_navigation_edge(self):
        self.assertEqual(self.nav('router.push();\n'), [])

    def test_only_the_first_argument_is_the_target(self):
        nav = self.nav("router.push('/a', { scroll: false });\n")
        self.assertEqual(nav[0][2], ('a',))
        self.assertEqual(nav[0][1], "'/a'")

    def test_display_target_and_match_route_agree_on_placeholders(self):
        self.assertEqual(ex.display_target(('a', None, 'b')), '/a/${}/b')
        self.assertEqual(ex.display_target(()), '/')
        patterns = ['/', '/a/[id]', '/a/new', '/a/[id]/b']
        self.assertEqual(ex.match_route(('a', 'new'), patterns), '/a/new')
        self.assertEqual(ex.match_route(('a', 'other'), patterns), '/a/[id]')
        self.assertEqual(ex.match_route(('a', None), patterns), '/a/[id]')
        self.assertEqual(ex.match_route(('a', None, 'b'), patterns), '/a/[id]/b')
        self.assertEqual(ex.match_route((), patterns), '/')
        self.assertIsNone(ex.match_route(('zzz',), patterns))


class ExtractorClassify(unittest.TestCase):
    def test_route_and_layout_rules(self):
        cases = {'index': ('route', '/'), 'home': ('route', '/home'), 'items/index': ('route', '/items'),
                 'items/[id]': ('route', '/items/[id]'), '_layout': ('layout', '/'),
                 'items/_layout': ('layout', '/items'), '(tabs)/home': ('route', '/(tabs)/home'),
                 '_helpers': None, '+not-found': None, 'items/_helpers': None}
        for stem, expected in cases.items():
            with self.subTest(stem):
                self.assertEqual(ex.classify(stem), expected)


class ExtractorCatalog(unittest.TestCase):
    def test_keys_one_level_inside_the_block_quoted_or_bare(self):
        text = "const H = {\n  a: 1,\n  'b-c': fn(),\n  \"d\": { inner: 1 },\n  e,\n  [f]: 2,\n};\n"
        self.assertEqual(ex.catalog_names(text, '^const H'), ['a', 'b-c', 'd'])

    def test_comments_and_strings_do_not_count_as_keys_or_braces(self):
        text = "const H = {\n  // hidden: 1,\n  a: '}, fake: 2',\n  /* x: 1 */ b: 2,\n};\nconst Z = { z: 1 };\n"
        self.assertEqual(ex.catalog_names(text, '^const H'), ['a', 'b'])

    def test_a_start_that_matches_nothing_or_has_no_brace_raises(self):
        with self.assertRaises(ValueError):
            ex.catalog_names('const H = {};\n', '^const X')
        with self.assertRaises(ValueError):
            ex.catalog_names('const H = 5;\n', '^const H')

    def test_the_start_pattern_matches_a_line_not_the_whole_text(self):
        text = "x\n  reads: {\n    one: 1,\n    two: 2,\n  },\n"
        self.assertEqual(ex.catalog_names(text, r'^\s*reads: \{'), ['one', 'two'])


class ExtractorBackendCalls(unittest.TestCase):
    CFG = {'navigation': {'calls': [], 'jsx_href': []},
           'backend': [{'kind': 'rpc', 'call': 'api.rpc'}, {'kind': 'read', 'member_of': 'api.reads'}]}

    def test_literal_names_variable_names_and_member_reads(self):
        text = "api.rpc('a');\napi.rpc(op, {});\napi.rpc(`b_${k}`);\napi.reads.list();\napi.reads . get (1);\n"
        calls = ex.analyze(text, self.CFG)['calls']
        self.assertEqual(calls, [('rpc', 'a', "'a'"), ('rpc', None, 'op'), ('rpc', None, '`b_${k}`'),
                                 ('read', 'list', 'list'), ('read', 'get', 'get')])

    def test_a_longer_prefix_is_not_a_call_and_a_comment_is_not_a_call(self):
        text = "myapi.rpc('a');\n// api.rpc('b');\nxapi.reads.c();\n"
        self.assertEqual(ex.analyze(text, self.CFG)['calls'], [])


if __name__ == '__main__':
    unittest.main()
