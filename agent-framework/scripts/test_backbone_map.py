"""Tests for backbone_map.py. Run: python3 -m unittest discover -s agent-framework/scripts -p 'test_backbone_map.py'
(or python3 scripts/test_backbone_map.py). Stdlib only; builds throwaway git repos in a temp dir."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GENERATOR = os.path.join(HERE, 'backbone_map.py')
HOOK = os.path.join(HERE, 'block-test-file-edits.sh')
OVERLAY = os.path.join(os.path.dirname(HERE), 'stack-overlays', 'backbone-csharp', 'backbone_csharp.py')
sys.path.insert(0, HERE)
import backbone_map  # noqa: E402

ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', PYTHONUTF8='1')
STALE_FIX = 'backbone map is stale. Fix: python3 scripts/backbone_map.py && git add docs/backbone'


class Repo(object):
    def __init__(self):
        self.root = tempfile.mkdtemp(prefix='backbone-test-')
        subprocess.run(['git', 'init', '-q'], cwd=self.root, env=ENV, check=True)

    def put(self, rel, content, binary=False):
        path = os.path.join(self.root, *rel.split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as handle:
            handle.write(content if binary else content.encode('utf-8'))

    def config(self, obj):
        self.put('.claude/backbone.json', json.dumps(obj))

    def run(self, *args, **kw):
        script = kw.get('script', GENERATOR)
        proc = subprocess.run([sys.executable, script, '--root', self.root] + list(args),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ENV)
        return proc.returncode, proc.stdout.decode('utf-8'), proc.stderr.decode('utf-8')

    def out(self, rel):
        with open(os.path.join(self.root, 'docs', 'backbone', *rel.split('/')), 'rb') as handle:
            return handle.read().decode('utf-8')

    def has(self, rel):
        return os.path.isfile(os.path.join(self.root, 'docs', 'backbone', *rel.split('/')))

    def snapshot(self):
        found = {}
        base = os.path.join(self.root, 'docs', 'backbone')
        for folder, _, names in os.walk(base):
            for name in names:
                with open(os.path.join(folder, name), 'rb') as handle:
                    found[os.path.relpath(os.path.join(folder, name), base)] = handle.read()
        return found

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)


def rows(text):
    """File-table rows of a group file as {path: [lines, longest, branches, flags, declares]}."""
    result = {}
    for line in text.split('\n'):
        if line.startswith('| `'):
            cells = [c.strip() for c in line.strip().strip('|').split('|')]
            result[cells[0].strip('`')] = cells[1:]
    return result


class Base(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)

    def basic(self):
        self.repo.put('src/app.py', 'def run():\n    if True:\n        return 1\n')
        self.repo.put('src/app.test.py', 'x = 1\n')
        self.repo.put('lib/util.txt', 'a\nb\n')


class Determinism(Base):
    def test_two_runs_are_byte_identical(self):
        self.basic()
        self.assertEqual(self.repo.run()[0], 0)
        first = self.repo.snapshot()
        self.assertEqual(self.repo.run()[0], 0)
        self.assertEqual(first, self.repo.snapshot())
        shutil.rmtree(os.path.join(self.repo.root, 'docs'))
        self.assertEqual(self.repo.run()[0], 0)
        self.assertEqual(first, self.repo.snapshot())

    def test_output_does_not_map_itself(self):
        self.basic()
        self.repo.run()
        first = self.repo.snapshot()
        self.assertEqual(self.repo.run()[0], 0)
        self.assertEqual(first, self.repo.snapshot())
        self.assertNotIn('docs/backbone', self.repo.out('README.md').split('| Group')[1])


class CheckMode(Base):
    def test_check_exit_codes(self):
        self.basic()
        code, out, _ = self.repo.run('--check')
        self.assertEqual(code, 1)  # nothing generated yet
        self.assertIn(STALE_FIX, out.splitlines())
        self.assertEqual(self.repo.run()[0], 0)
        self.assertEqual(self.repo.run('--check')[0], 0)
        self.repo.put('src/app.py', 'def run():\n    return 2\n')
        code, out, _ = self.repo.run('--check')
        self.assertEqual(code, 1)
        self.assertIn('stale: docs/backbone/production/src.md', out)
        self.assertIn(STALE_FIX, out.splitlines())
        self.assertEqual(self.repo.run()[0], 0)
        self.assertEqual(self.repo.run('--check')[0], 0)

    def test_check_flags_hand_edit_and_orphan(self):
        self.basic()
        self.repo.run()
        self.repo.put('docs/backbone/production/ghost.md', 'x\n')
        code, out, _ = self.repo.run('--check')
        self.assertEqual(code, 1)
        self.assertIn('stale: docs/backbone/production/ghost.md', out)
        self.repo.run()
        self.assertFalse(self.repo.has('production/ghost.md'))

    def test_check_tolerates_crlf_checkout_of_map(self):
        self.basic()
        self.repo.run()
        for rel, data in self.repo.snapshot().items():
            self.repo.put('docs/backbone/' + rel, data.replace(b'\n', b'\r\n'), binary=True)
        self.assertEqual(self.repo.run('--check')[0], 0)

    def test_usage_errors_exit_2(self):
        self.basic()
        self.assertEqual(self.repo.run('--bogus')[0], 2)
        self.assertEqual(self.repo.run('--config')[0], 2)
        self.assertEqual(self.repo.run('--config', os.path.join(self.repo.root, 'nope.json'))[0], 2)
        outside = tempfile.mkdtemp(prefix='backbone-nogit-')
        self.addCleanup(shutil.rmtree, outside, True)
        proc = subprocess.run([sys.executable, GENERATOR, '--root', outside], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=dict(ENV, GIT_CEILING_DIRECTORIES=os.path.dirname(outside)))
        self.assertEqual(proc.returncode, 2)


class TestSplit(Base):
    PATHS = ['src/a.py', 'src/a.test.py', 'src/a.spec.ts', 'tests/x.py', 'test/x.py', 'pkg/tests/y.py',
             'pkg/__tests__/z.js', 'src/attest/x.py', 'src/contest/x.py', 'src/my-tests/x.py', 'src/Tests/Upper.py',
             'src/latest.py', 'src/test_foo.py']

    def test_split_follows_the_hook_pattern(self):
        for path in self.PATHS:
            self.repo.put(path, 'x = 1\n')
        self.repo.config({'group_rule': 'custom-regex', 'group_regex': r'\A(.*)\Z'})  # one group per file
        self.assertEqual(self.repo.run()[0], 0)
        got = dict((p, self.repo.has('testing/%s.md' % backbone_map.re.sub(r'[^A-Za-z0-9._-]', '_', p)))
                   for p in self.PATHS)
        expected = dict((p, re.search(backbone_map.DEFAULT_TEST_FILE_PATTERN, p, re.I) is not None)
                        for p in self.PATHS)
        self.assertEqual(got, expected)
        for path in ('src/a.test.py', 'src/a.spec.ts', 'tests/x.py', 'test/x.py', 'pkg/tests/y.py',
                     'pkg/__tests__/z.js', 'src/Tests/Upper.py'):
            self.assertTrue(got[path], path)
        for path in ('src/a.py', 'src/attest/x.py', 'src/contest/x.py', 'src/my-tests/x.py', 'src/latest.py',
                     'src/test_foo.py'):
            self.assertFalse(got[path], path)

    def test_default_pattern_matches_hook_source(self):
        with open(HOOK, encoding='utf-8') as handle:
            hook = re.search(r"^TEST_FILE_PATTERN='(.*)'$", handle.read(), re.M).group(1)
        translated = hook.replace('[^[:alnum:]_-]', '[^A-Za-z0-9_-]').replace('(^|', '(?:^|')
        self.assertEqual(translated, backbone_map.DEFAULT_TEST_FILE_PATTERN)

    @unittest.skipUnless(shutil.which('bash') and shutil.which('jq'), 'bash and jq needed to run the hook')
    def test_split_agrees_with_running_hook(self):
        for path in self.PATHS:
            payload = json.dumps({'agent_type': 'implementer', 'tool_input': {'file_path': path}})
            blocked = subprocess.run(['bash', HOOK], input=payload.encode(), stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE).returncode == 2
            mine = re.search(backbone_map.DEFAULT_TEST_FILE_PATTERN, path, re.I) is not None
            self.assertEqual(blocked, mine, path)

    def test_group_appears_only_on_sides_with_files(self):
        self.repo.put('prodonly/a.py', 'x = 1\n')
        self.repo.put('mixed/a.py', 'x = 1\n')
        self.repo.put('mixed/a.test.py', 'x = 1\n')
        self.repo.put('tests/t.py', 'x = 1\n')
        self.assertEqual(self.repo.run()[0], 0)
        self.assertEqual(sorted(self.repo.snapshot()), sorted([
            'README.md', 'production/prodonly.md', 'production/mixed.md', 'testing/mixed.md', 'testing/tests.md']))
        readme = self.repo.out('README.md')
        self.assertIn('| prodonly | [production](production/prodonly.md) | - |', readme)
        self.assertIn('| tests | - | [testing](testing/tests.md) |', readme)
        self.assertIn('| mixed | [production](production/mixed.md) | [testing](testing/mixed.md) |', readme)


class Thresholds(Base):
    def flags(self, rel, group):
        text = self.repo.out('production/%s.md' % group)
        return rows(text)[rel][3]

    def test_lines_strict(self):
        self.repo.put('a/x.txt', 'l\n' * 500)
        self.repo.put('a/y.txt', 'l\n' * 501)
        self.repo.run()
        self.assertEqual(self.flags('a/x.txt', 'a'), '-')
        self.assertEqual(self.flags('a/y.txt', 'a'), 'lines>500')

    def test_method_and_branches_strict(self):
        self.repo.put('a/m60.py', 'def f():\n' + '    x = 1\n' * 59)
        self.repo.put('a/m61.py', 'def f():\n' + '    x = 1\n' * 60)
        self.repo.put('a/b80.py', 'if x: pass\n' * 80)
        self.repo.put('a/b81.py', 'if x: pass\n' * 81)
        self.repo.run()
        self.assertEqual(self.flags('a/m60.py', 'a'), '-')
        self.assertEqual(self.flags('a/m61.py', 'a'), 'method>60')
        self.assertEqual(self.flags('a/b80.py', 'a'), '-')
        self.assertEqual(self.flags('a/b81.py', 'a'), 'branches>80')

    def test_ratio_strict_and_shown(self):
        for name, test_lines in (('eq', 300), ('over', 301)):
            self.repo.put('%s/p.txt' % name, 'p\n' * 100)
            self.repo.put('%s/p.test.txt' % name, 't\n' * test_lines)
        code, out, _ = self.repo.run()
        self.assertEqual(code, 0)
        self.assertIn('ratio 3.00', self.repo.out('testing/eq.md'))
        self.assertNotIn('(ratio>3.00)', self.repo.out('testing/eq.md'))
        self.assertIn('ratio 3.01 (ratio>3.00)', self.repo.out('testing/over.md'))
        self.assertIn('FLAG group over: ratio 3.01', out)
        self.assertNotIn('FLAG group eq', out)
        readme = self.repo.out('README.md')
        for line in ('`lines>500`', '`method>60`', '`branches>80`', '`ratio>3.00`'):
            self.assertIn(line, readme)

    def test_ratio_na_without_production(self):
        self.repo.put('only/a.test.txt', 't\n' * 10)
        self.repo.run()
        self.assertIn('ratio n/a', self.repo.out('testing/only.md'))


class Tolerance(Base):
    def test_bom_and_crlf_input_match_lf_input(self):
        body = 'def f():\n    if a:\n        return 1\n\n# end\n'
        self.repo.put('a/lf.py', body)
        self.repo.put('b/lf.py', body)
        self.repo.put('a/crlf.py', b'\xef\xbb\xbf' + body.replace('\n', '\r\n').encode(), binary=True)
        self.repo.put('b/crlf.py', body.replace('\n', '\r\n').encode(), binary=True)
        self.assertEqual(self.repo.run()[0], 0)
        lf = rows(self.repo.out('production/a.md'))['a/lf.py']
        self.assertEqual(rows(self.repo.out('production/a.md'))['a/crlf.py'], lf)
        self.assertEqual(rows(self.repo.out('production/b.md'))['b/crlf.py'], lf)
        self.assertEqual(lf[0], '5')
        self.assertEqual(lf[1], '3 f')

    def test_binary_and_deleted_files_skipped(self):
        self.repo.put('a/img.bin', b'\x00\x01\x02' * 10, binary=True)
        self.repo.put('a/ok.txt', 'x\n')
        gone = os.path.join(self.repo.root, 'a', 'gone.txt')
        self.repo.put('a/gone.txt', 'x\n')
        subprocess.run(['git', 'add', 'a/gone.txt'], cwd=self.repo.root, env=ENV, check=True)
        os.remove(gone)
        self.assertEqual(self.repo.run()[0], 0)
        self.assertEqual(list(rows(self.repo.out('production/a.md'))), ['a/ok.txt'])

    def test_gitignored_files_excluded(self):
        self.repo.put('.gitignore', 'build/\n')
        self.repo.put('build/x.txt', 'x\n')
        self.repo.put('a/ok.txt', 'x\n')
        self.repo.run()
        self.assertFalse(self.repo.has('production/build.md'))


class ConfigOverrides(Base):
    def test_zero_config_defaults(self):
        self.repo.put('src/a.py', 'def f():\n    pass\n')
        self.repo.put('src/b.rs', 'fn main() {\n}\n')
        self.repo.put('README.md', 'hi\n')
        self.assertEqual(self.repo.run()[0], 0)
        table = rows(self.repo.out('production/src.md'))
        self.assertEqual(table['src/a.py'][1:3], ['2 f', '0'])
        self.assertEqual(table['src/b.rs'][1:], ['-', '-', '-', '-'])
        self.assertIn('_root', self.repo.out('README.md'))

    def test_thresholds_override(self):
        self.repo.put('a/x.txt', 'l\n' * 10)
        self.repo.put('a/x.test.txt', 'l\n' * 21)
        self.repo.config({'thresholds': {'lines': 9, 'ratio': 2}})
        self.repo.run()
        self.assertEqual(rows(self.repo.out('production/a.md'))['a/x.txt'][3], 'lines>9')
        self.assertIn('(ratio>2.00)', self.repo.out('testing/a.md'))
        self.assertIn('`lines>9`', self.repo.out('README.md'))

    def test_extensions_override(self):
        self.repo.put('a/x.py', 'def f():\n    pass\n')
        self.repo.config({'extensions': {'.py': 'lines'}})
        self.repo.run()
        self.assertEqual(rows(self.repo.out('production/a.md'))['a/x.py'][1:3], ['-', '-'])

    def test_include_roots_and_exclude(self):
        self.repo.put('src/a.txt', 'x\n')
        self.repo.put('src/gen/b.txt', 'x\n')
        self.repo.put('docs/c.txt', 'x\n')
        self.repo.config({'include_roots': ['src'], 'exclude': ['src/gen']})
        self.repo.run()
        self.assertEqual(sorted(self.repo.snapshot()), ['README.md', 'production/src.md'])
        self.assertEqual(list(rows(self.repo.out('production/src.md'))), ['src/a.txt'])

    def test_group_rules(self):
        self.repo.put('svc/api/a.txt', 'x\n')
        self.repo.put('svc/web/b.txt', 'x\n')
        self.repo.put('top.txt', 'x\n')
        self.repo.config({'group_rule': 'second-dir', 'exclude': ['.claude']})
        self.repo.run()
        self.assertEqual(sorted(self.repo.snapshot()),
                         ['README.md', 'production/_root.md', 'production/svc__api.md', 'production/svc__web.md'])
        self.repo.config({'group_rule': 'custom-regex', 'group_regex': r'^svc/([^/]+)/', 'exclude': ['.claude']})
        self.repo.run()
        self.assertEqual(sorted(self.repo.snapshot()),
                         ['README.md', 'production/_other.md', 'production/api.md', 'production/web.md'])

    def test_test_file_pattern_override(self):
        self.repo.put('a/x_check.py', 'x = 1\n')
        self.repo.put('a/x.test.py', 'x = 1\n')
        self.repo.config({'test_file_pattern': r'_check\.'})
        self.repo.run()
        self.assertEqual(list(rows(self.repo.out('testing/a.md'))), ['a/x_check.py'])
        self.assertEqual(list(rows(self.repo.out('production/a.md'))), ['a/x.test.py'])

    def test_explicit_config_path(self):
        self.repo.put('a/x.txt', 'l\n' * 3)
        self.repo.put('elsewhere.json', json.dumps({'thresholds': {'lines': 2}}))
        code, _, _ = self.repo.run('--config', os.path.join(self.repo.root, 'elsewhere.json'))
        self.assertEqual(code, 0)
        self.assertEqual(rows(self.repo.out('production/a.md'))['a/x.txt'][3], 'lines>2')
        self.assertEqual(self.repo.run('--check', '--config', os.path.join(self.repo.root, 'elsewhere.json'))[0], 0)
        self.assertEqual(self.repo.run('--check')[0], 1)  # default config differs, so the map is stale for it

    def test_bad_config_exits_2(self):
        self.basic()
        for bad in ('{not json', '[]', '{"typo_key": 1}', '{"thresholds": {"lines": 0}}',
                    '{"thresholds": {"lines": true}}', '{"extensions": {"py": "python"}}',
                    '{"extensions": {".py": "cobol"}}', '{"group_rule": "weird"}',
                    '{"group_rule": "custom-regex"}', '{"group_rule": "custom-regex", "group_regex": "(("}',
                    '{"include_roots": ["../x"]}', '{"test_file_pattern": "("}'):
            self.repo.put('.claude/backbone.json', bad)
            code, _, err = self.repo.run()
            self.assertEqual(code, 2, bad)
            self.assertIn('backbone_map:', err)

    def test_csharp_needs_overlay_then_works(self):
        self.repo.put('Game/A.cs', 'public class A {\n  public void M() {\n    if (x) { }\n  }\n}\n')
        self.repo.config({'extensions': {'.cs': 'csharp'}})
        code, _, err = self.repo.run()
        self.assertEqual(code, 2)
        self.assertIn('overlay', err)
        scripts = tempfile.mkdtemp(prefix='backbone-scripts-')
        self.addCleanup(shutil.rmtree, scripts, True)
        for name in ('backbone_map.py', 'backbone_python.py', 'backbone_lex.py', 'backbone_sql.py'):
            shutil.copy(os.path.join(HERE, name), scripts)
        shutil.copy(OVERLAY, scripts)
        code, _, _ = self.repo.run(script=os.path.join(scripts, 'backbone_map.py'))
        self.assertEqual(code, 0)
        row = rows(self.repo.out('production/Game.md'))['Game/A.cs']
        self.assertEqual(row[1:3], ['3 M', '1'])
        self.assertIn('public class A: M', row[4])

    def test_unknown_extractor_names_the_missing_module(self):
        self.repo.put('a.zz', 'x\n')
        self.repo.config({'extensions': {'.zz': 'zig'}})
        code, _, err = self.repo.run()
        self.assertEqual(code, 2)
        self.assertIn('backbone_zig.py', err)


class SqlExtractor(Base):
    def test_lists_created_altered_and_dropped_objects(self):
        self.repo.config({'extensions': {'.py': 'python', '.sql': 'sql'}})
        self.repo.put('src/001.sql',
                      "-- create table public.c1 ();\nselect 'create table public.s1';\n"
                      "create or replace function public.f() returns int language sql as 'select 1';\n"
                      "create unique index concurrently if not exists idx_t on public.t (id);\n"
                      "create policy \"p one\" on public.t for select using (true);\n"
                      "create materialized view public.mv as select 1;\n"
                      "create table public.a (x int);\ncreate table public.a (x int);\n"
                      "alter table public.t add column c int;\ndrop function if exists public.old();\n")
        code, _, _ = self.repo.run()
        self.assertEqual(code, 0)
        row = rows(self.repo.out('production/src.md'))['src/001.sql']
        self.assertEqual(row[4], 'function public.f; index idx_t; policy "p one"; materialized view public.mv; '
                                 'table public.a; alter table public.t; drop function public.old')

    def test_dollar_quoted_body_is_not_listed(self):
        self.repo.config({'extensions': {'.py': 'python', '.sql': 'sql'}})
        self.repo.put('src/002.sql', "create function public.f() returns void language plpgsql as $$\n"
                                     "begin\n  create table public.inner_t (id int);\nend\n$$;\n")
        self.repo.run()
        row = rows(self.repo.out('production/src.md'))['src/002.sql']
        self.assertEqual(row[4], 'function public.f')

    def test_long_list_is_capped(self):
        self.repo.config({'extensions': {'.py': 'python', '.sql': 'sql'}})
        self.repo.put('src/003.sql', ''.join('create table public.t%d (x int);\n' % i for i in range(20)))
        self.repo.run()
        row = rows(self.repo.out('production/src.md'))['src/003.sql']
        self.assertTrue(row[4].endswith('table public.t15; +4 more'), row[4])


if __name__ == '__main__':
    unittest.main()
