"""CLI tests for per-function edge attribution in journey_map.py (an import contributes only the imported names'
edges). Throwaway git repos, journey_map.py run with --root.
Run: python3 -I -m unittest discover -s agent-framework/stack-overlays/journey-nextjs -p 'test_journey_*.py'
Stdlib only, Python 3.8+."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

from test_journey_nextjs import (APP, CONFIG_N, ENV, EXTRACTOR, NO_NAV, Repo, SCRIPTS, edge_list,  # noqa: E402
                                 name_list, sections)
from test_journey_ternary import TERNARY_FILES  # noqa: E402

LIB = 'web/src/lib/'

GATE = '\n'.join([
    'import { cache } from "react";',
    'import { redirect } from "next/navigation";',
    'import { recordDay } from "../analytics/day";',
    'import { isFence } from "./fence";',
    '',
    'export interface Binding { id: string }',
    '',
    'export const requireSession = cache(async (next = "/dashboard") => {',
    '  if (!next) redirect(`/sign-in?next=${next}`);',
    '  return 1;',
    '});',
    '',
    'async function deeper() { await supabase.rpc("ensure_binding"); }',
    'async function inner() { if (isFence(1)) return null; await deeper(); return 1; }',
    'export async function resolveBinding() { return await inner(); }',
    'export function noop() { return 1; }',
    'export const requireBinding = cache(async () => {',
    '  const b = await inner();',
    '  if (!b) redirect("/join");',
    '  await recordDay();',
    '  return b;',
    '});',
    '',
])

DAY = 'export async function recordDay() { await supabase.rpc("record_day"); }\n'
FENCE = ('export function isFence(e) { return !!e; }\n'
         'export function fenceOut() { redirect("/fenced"); }\n')


def importer(rel, names, body):
    return {rel: 'import { %s } from "../../lib/auth/gate";\nexport default function Page() { %s return null; }\n'
                 % (names, body)}


def gate_user(path, spec, body):
    return {APP + path: '%s\nexport default async function Page() { %s return null; }\n' % (spec, body)}


FIXTURE_P = {
    LIB + 'auth/gate.ts': GATE,
    LIB + 'analytics/day.ts': DAY,
    LIB + 'auth/fence.ts': FENCE,
    APP + 'page.tsx': NO_NAV,
}
for _path in ('sign-in', 'join', 'dashboard', 'fenced', 't', 'x', 'x2', 'x3', 'y', 'z'):
    FIXTURE_P[APP + _path + '/page.tsx'] = NO_NAV
FIXTURE_P[APP + 'h/route.ts'] = ('import { resolveBinding } from "../../lib/auth/gate";\n'
                                 'export async function GET() { await resolveBinding(); return null; }\n')
FIXTURE_P.update(importer(APP + 'c/page.tsx', 'requireBinding', 'requireBinding();'))
FIXTURE_P.update(importer(APP + 's/page.tsx', 'requireSession', 'requireSession();'))
FIXTURE_P.update(importer(APP + 'n/page.tsx', 'noop', 'noop();'))
FIXTURE_P[APP + 'f/page.tsx'] = ('import { fenceOut } from "../../lib/auth/fence";\n'
                                 'export default function Page() { fenceOut(); return null; }\n')

EXTRAS = {
    LIB + 'p.ts': 'function target(){ redirect("/t"); return "t"; }\nexport function label(){ return `${target()}`; }\n',
    APP + 'pl/page.tsx': ('import { label } from "../../lib/p";\n'
                          'export default function Page() { label(); return null; }\n'),
    'web/src/components/panel.tsx': ('export default function Panel(){ return <a href="/x">X</a>; }\n'
                                     'export function Other(){ redirect("/y"); return null; }\n'),
    'web/src/components/alias.tsx': ('function Inner(){ return <a href="/x2">X</a>; }\n'
                                     'function Unused(){ redirect("/y"); }\nexport default Inner;\n'),
    'web/src/components/anon.tsx': ('export default function (){ return <a href="/x3">X</a>; }\n'
                                    'export function Other(){ redirect("/y"); }\n'),
    LIB + 'index.ts': ('export { resolveBinding as resolve } from "./auth/gate";\n'
                       'export { requireBinding } from "./auth/gate";\n'),
    LIB + 'all.ts': 'export * from "./auth/gate";\n',
    APP + 're/page.tsx': ('import { resolve } from "../../lib";\n'
                          'export default function Page() { resolve(); return null; }\n'),
    APP + 'st/page.tsx': ('import { noop } from "../../lib/all";\n'
                          'export default function Page() { noop(); return null; }\n'),
}
for _page, _file in (('d1', 'panel'), ('d2', 'alias'), ('d3', 'anon')):
    EXTRAS[APP + _page + '/page.tsx'] = ('import Panel from "../../components/%s";\n'
                                         'export default function Page() { return <Panel />; }\n' % _file)
EXTRAS.update(gate_user('ns/page.tsx', 'import * as gate from "../../lib/auth/gate";', 'gate.noop();'))
EXTRAS.update(gate_user('se/page.tsx', 'import "../../lib/auth/gate";', ''))
EXTRAS.update(gate_user('dy/page.tsx', '', 'await import("../../lib/auth/gate");'))
EXTRAS.update(gate_user('t1/page.tsx', 'import type { requireBinding } from "../../lib/auth/gate";',
                        'type X = typeof requireBinding;'))
EXTRAS.update(gate_user('t2/page.tsx', 'import { type requireBinding, noop } from "../../lib/auth/gate";', 'noop();'))
EXTRAS.update(gate_user('t3/page.tsx', 'import { Binding } from "../../lib/auth/gate";',
                        'const b: Binding = { id: "1" };'))
EXTRAS[APP + 'rw/page.tsx'] = ('import { requireSession } from "../../lib/auth/gate";\n'
                               'function unused(){ redirect("/dashboard"); }\n'
                               'export default function Page() { return null; }\n')
ALL = dict(FIXTURE_P)
ALL.update(EXTRAS)

PATHOLOGICAL = {
    LIB + 'pair.ts': 'export const { a } = { a: () => redirect("/z") };\nexport function b(){ return 1; }\n',
    LIB + 'broken.ts': 'export function ok(){ return 1; }\nexport function bad(){ redirect("/z");\n',
    LIB + 'mod.ts': 'export function ok(){ return 1; }\nif (process.env.X) { redirect("/z"); }\n',
    APP + 'page.tsx': NO_NAV,
    APP + 'z/page.tsx': NO_NAV,
}
for _page, _file, _name in (('pa', 'pair', 'a'), ('br', 'broken', 'ok'), ('mo', 'mod', 'ok')):
    PATHOLOGICAL[APP + _page + '/page.tsx'] = ('import { %s } from "../../lib/%s";\n'
                                               'export default function Page() { %s(); return null; }\n'
                                               % (_name, _file, _name))

def lib_page(route, lib, name):
    return {APP + route + '/page.tsx': 'import { %s } from "../../lib/%s";\n'
                                       'export default function Page() { %s(); return null; }\n' % (name, lib, name)}


def target_pages(*routes):
    return dict((APP + route + '/page.tsx', NO_NAV) for route in ('',) + routes)


HIDDEN_BOUNDARY = target_pages('z')
HIDDEN_BOUNDARY.update({
    LIB + 'nosemi.ts': ('export function entry() { return go() }\n'
                        'export const y = () => 1\n'
                        'function go() { redirect("/z") }\n'),
    LIB + 'nosemi_ok.ts': ('export function entry() { return 1; }\n'
                           'export const y = () => 1;\n'
                           'function go() { redirect("/z"); }\n'),
    LIB + 'regex.ts': ('export function entry() { return go(); }\n'
                       'const RE = /it\'s/;\n'
                       'function go() { redirect("/z"); }\n'
                       'export const x = 1;\n'),
    LIB + 'regex_ok.ts': ('export function entry() { return 1; }\n'
                          'const RE = "it\'s";\n'
                          'function go() { redirect("/z"); }\n'
                          'export const x = 1;\n'),
})
for _route, _lib in (('nosemi', 'nosemi'), ('nosemi-ok', 'nosemi_ok'), ('regex', 'regex'), ('regex-ok', 'regex_ok')):
    HIDDEN_BOUNDARY.update(lib_page(_route, _lib, 'entry'))

MODULE_UNIT = target_pages('z', 'y', 'z2', 'y2', 'y3')
MODULE_UNIT.update({
    LIB + 'over.ts': ('export function o(a: string): void;\n'
                      'export function o(a: any){ helper(); }\n'
                      'function helper(){ redirect("/z"); }\n'
                      'export function p(){ return o(1); }\n'
                      'export function unrelated(){ redirect("/y"); }\n'),
    LIB + 'side.ts': ('export function fenceFn(){ redirect("/z2"); }\n'
                      'export function other(){ redirect("/y3"); }\n'),
    LIB + 'modimp.ts': ('import { fenceFn } from "./side";\n'
                        'export function q(){ return 1; }\n'
                        'fenceFn();\n'
                        'export function unrelated2(){ redirect("/y2"); }\n'),
})
MODULE_UNIT.update(lib_page('ov', 'over', 'p'))
MODULE_UNIT.update(lib_page('mi', 'modimp', 'q'))

ALIAS_OF_IMPORT = target_pages('zt', 'yt')
ALIAS_OF_IMPORT.update({
    LIB + 'y.ts': ('export function x(){ redirect("/zt"); }\n'
                   'export function other(){ redirect("/yt"); }\n'),
    LIB + 'alias.ts': 'import { x } from "./y";\nexport { x as zed };\n',
})
ALIAS_OF_IMPORT.update(lib_page('al', 'alias', 'zed'))

LEGACY_STUB = '\n'.join([
    'import importlib.util',
    'spec = importlib.util.spec_from_file_location("journey_nextjs_wrapped", %r)' % EXTRACTOR,
    'wrapped = importlib.util.module_from_spec(spec)',
    'spec.loader.exec_module(wrapped)',
    'classify = wrapped.classify',
    'match_route = wrapped.match_route',
    'display_target = wrapped.display_target',
    'resolve_import = wrapped.resolve_import',
    'catalog_names = wrapped.catalog_names',
    '',
    'def analyze(text, cfg):',
    '    result = dict(wrapped.analyze(text, cfg))',
    '    for key in ("uses", "symbols", "module"):',
    '        result.pop(key, None)',
    '    return result',
    '',
])


def section(sec, sid):
    if sid not in sec:
        raise AssertionError('no section %s; sections: %s' % (sid, sorted(sec)))
    return sec[sid]['bullets']


def out_of(sec, sid):
    return edge_list(section(sec, sid)['Out'])


def calls_of(sec, sid):
    return name_list(section(sec, sid)['Calls'])


class SharedRepoCase(unittest.TestCase):
    FILES = ALL
    CONFIG = CONFIG_N

    @classmethod
    def setUpClass(cls):
        cls.repo = Repo(cls.FILES, cls.CONFIG)
        cls.addClassCleanup(cls.repo.cleanup)
        cls.repo.generate()
        cls.sec = sections(cls.repo.tree())


class NamedImportTests(SharedRepoCase):
    def test_a_handler_importing_one_function_gets_only_that_functions_calls_and_none_of_the_files_redirects(self):
        self.assertEqual(out_of(self.sec, 'route:/h'), [])
        self.assertEqual(calls_of(self.sec, 'route:/h'), ['rpc:ensure_binding'])

    def test_a_page_importing_a_redirecting_function_gets_that_redirect_and_not_the_files_backend_calls(self):
        self.assertEqual(out_of(self.sec, 'route:/s'), ['route:/sign-in (redirect)'])
        self.assertEqual(calls_of(self.sec, 'route:/s'), [])

    def test_a_function_that_reaches_a_redirect_a_call_and_another_file_keeps_all_three(self):
        self.assertEqual(out_of(self.sec, 'route:/c'), ['route:/join (redirect)'])
        self.assertEqual(calls_of(self.sec, 'route:/c'), ['rpc:ensure_binding', 'rpc:record_day'])

    def test_importing_an_edge_free_function_from_a_file_with_redirecting_siblings_yields_no_edges(self):
        self.assertEqual(out_of(self.sec, 'route:/n'), [])
        self.assertEqual(calls_of(self.sec, 'route:/n'), [])
        self.assertEqual(out_of(self.sec, 'route:/f'), ['route:/fenced (redirect)'])

    def test_a_call_two_same_file_hops_away_is_followed(self):
        self.assertEqual(calls_of(self.sec, 'route:/h'), ['rpc:ensure_binding'])
        self.assertEqual(out_of(self.sec, 'route:/h'), [])

    def test_a_redirect_in_a_same_file_helper_called_from_a_template_placeholder_is_followed(self):
        self.assertEqual(out_of(self.sec, 'route:/pl'), ['route:/t (redirect)'])

    def test_a_function_that_never_references_a_helper_import_does_not_pull_in_that_files_calls(self):
        self.assertNotIn('rpc:record_day', calls_of(self.sec, 'route:/h'))
        self.assertIn('rpc:ensure_binding', calls_of(self.sec, 'route:/h'))

    def test_a_function_referencing_only_one_export_of_another_file_does_not_pull_in_its_other_redirects(self):
        self.assertNotIn('route:/fenced (redirect)', out_of(self.sec, 'route:/c'))
        self.assertIn('route:/join (redirect)', out_of(self.sec, 'route:/c'))

    def test_the_sections_own_file_counts_whole_and_every_import_it_binds_is_followed_by_name(self):
        self.assertEqual(out_of(self.sec, 'route:/rw'), ['route:/dashboard (redirect)', 'route:/sign-in (redirect)'])


class FollowDepthTests(unittest.TestCase):
    def test_same_file_hops_are_free_but_the_next_files_hop_costs_depth(self):
        repo = Repo(FIXTURE_P, dict(CONFIG_N, follow_depth=1))
        self.addCleanup(repo.cleanup)
        repo.generate()
        sec = sections(repo.tree())
        self.assertEqual(calls_of(sec, 'route:/c'), ['rpc:ensure_binding'])
        self.assertEqual(out_of(sec, 'route:/c'), ['route:/join (redirect)'])


class DefaultExportTests(SharedRepoCase):
    def test_a_default_import_gets_the_declared_function_whatever_the_importer_calls_it(self):
        self.assertEqual(out_of(self.sec, 'route:/d1'), ['route:/x (a)'])

    def test_a_default_export_alias_resolves_to_the_aliased_function_and_leaves_unused_ones_out(self):
        self.assertEqual(out_of(self.sec, 'route:/d2'), ['route:/x2 (a)'])

    def test_an_anonymous_default_export_contributes_its_own_facts_and_not_its_siblings(self):
        self.assertEqual(out_of(self.sec, 'route:/d3'), ['route:/x3 (a)'])


class WholeFileImportTests(SharedRepoCase):
    WHOLE_OUT = ['route:/join (redirect)', 'route:/sign-in (redirect)']
    WHOLE_CALLS = ['rpc:ensure_binding', 'rpc:record_day']

    def assert_whole_gate(self, sid):
        self.assertEqual(out_of(self.sec, sid), self.WHOLE_OUT)
        self.assertEqual(calls_of(self.sec, sid), self.WHOLE_CALLS)

    def test_a_namespace_import_counts_the_whole_file_but_follows_that_files_own_imports_by_name(self):
        self.assert_whole_gate('route:/ns')

    def test_a_side_effect_import_counts_the_whole_file_but_follows_that_files_own_imports_by_name(self):
        self.assert_whole_gate('route:/se')

    def test_a_dynamic_import_counts_the_whole_file_but_follows_that_files_own_imports_by_name(self):
        self.assert_whole_gate('route:/dy')


class ReExportTests(SharedRepoCase):
    def test_a_renamed_re_export_resolves_to_the_original_function_in_the_target_file(self):
        self.assertEqual(out_of(self.sec, 'route:/re'), [])
        self.assertEqual(calls_of(self.sec, 'route:/re'), ['rpc:ensure_binding'])

    def test_a_name_reached_through_export_star_falls_back_to_the_whole_target_file(self):
        out = out_of(self.sec, 'route:/st')
        self.assertIn('route:/join (redirect)', out)
        self.assertIn('route:/sign-in (redirect)', out)


class TypeOnlyImportTests(SharedRepoCase):
    def test_a_type_only_import_statement_follows_nothing(self):
        self.assertEqual(out_of(self.sec, 'route:/t1'), [])
        self.assertEqual(calls_of(self.sec, 'route:/t1'), [])

    def test_a_type_only_specifier_follows_nothing_while_its_runtime_sibling_is_followed(self):
        self.assertEqual(out_of(self.sec, 'route:/t2'), [])
        self.assertEqual(calls_of(self.sec, 'route:/t2'), [])

    def test_an_interface_used_as_a_type_follows_nothing(self):
        self.assertEqual(out_of(self.sec, 'route:/t3'), [])
        self.assertEqual(calls_of(self.sec, 'route:/t3'), [])


class UnisolatableTargetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = Repo(PATHOLOGICAL)
        cls.addClassCleanup(cls.repo.cleanup)
        cls.repo.generate()
        cls.sec = sections(cls.repo.tree())

    def test_a_destructured_export_cannot_be_isolated_so_the_whole_file_counts(self):
        self.assertIn('route:/z (redirect)', out_of(self.sec, 'route:/pa'))

    def test_a_file_the_lexer_cannot_split_counts_whole(self):
        self.assertIn('route:/z (redirect)', out_of(self.sec, 'route:/br'))

    def test_top_level_code_outside_any_function_is_included_when_the_file_is_reached_by_name(self):
        self.assertIn('route:/z (redirect)', out_of(self.sec, 'route:/mo'))


class HiddenStatementBoundaryTests(SharedRepoCase):
    FILES = HIDDEN_BOUNDARY

    def test_a_function_after_a_semicolon_less_const_is_still_reached_through_its_caller(self):
        self.assertEqual(out_of(self.sec, 'route:/nosemi'), ['route:/z (redirect)'])

    def test_a_function_after_a_const_with_a_quote_inside_a_regex_literal_is_still_reached_through_its_caller(self):
        self.assertEqual(out_of(self.sec, 'route:/regex'), ['route:/z (redirect)'])

    def test_a_well_formed_semicolon_terminated_file_still_excludes_a_function_its_entry_does_not_call(self):
        self.assertEqual(out_of(self.sec, 'route:/nosemi-ok'), [])

    def test_a_quote_inside_a_string_literal_before_a_const_still_excludes_an_uncalled_function(self):
        self.assertEqual(out_of(self.sec, 'route:/regex-ok'), [])


class ModuleUnitFollowingTests(SharedRepoCase):
    FILES = MODULE_UNIT

    def test_a_same_file_call_from_a_non_isolable_overloaded_function_is_followed_from_the_module_unit(self):
        self.assertEqual(out_of(self.sec, 'route:/ov'), ['route:/z (redirect)'])

    def test_an_imported_function_called_from_top_level_code_is_followed_when_the_file_is_reached_by_name(self):
        self.assertEqual(out_of(self.sec, 'route:/mi'), ['route:/z2 (redirect)'])

    def test_an_unrelated_function_in_the_overloaded_file_stays_excluded(self):
        self.assertNotIn('route:/y (redirect)', out_of(self.sec, 'route:/ov'))

    def test_an_unrelated_function_in_the_module_level_importer_and_a_sibling_in_the_imported_file_stay_excluded(self):
        out = out_of(self.sec, 'route:/mi')
        self.assertNotIn('route:/y2 (redirect)', out)
        self.assertNotIn('route:/y3 (redirect)', out)


class AliasOfImportedBindingTests(SharedRepoCase):
    FILES = ALIAS_OF_IMPORT

    def test_a_name_exported_under_an_alias_of_an_imported_binding_resolves_to_the_original_function(self):
        self.assertEqual(out_of(self.sec, 'route:/al'), ['route:/zt (redirect)'])

    def test_another_function_in_the_aliased_files_source_stays_excluded(self):
        self.assertNotIn('route:/yt (redirect)', out_of(self.sec, 'route:/al'))


class LegacyExtractorTests(unittest.TestCase):
    def test_an_extractor_that_emits_no_new_keys_gets_whole_file_closures(self):
        scripts = tempfile.mkdtemp(prefix='journey-legacy-scripts-')
        self.addCleanup(shutil.rmtree, scripts, True)
        for name in ('journey_map.py', 'journey_render.py'):
            shutil.copy(os.path.join(SCRIPTS, name), os.path.join(scripts, name))
        with open(os.path.join(scripts, 'journey_legacy.py'), 'w') as handle:
            handle.write(LEGACY_STUB)
        repo = Repo(FIXTURE_P, dict(CONFIG_N, extractor='legacy'))
        self.addCleanup(repo.cleanup)
        proc = subprocess.run([sys.executable, os.path.join(scripts, 'journey_map.py'), '--root', repo.root],
                              cwd=repo.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ENV)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode('utf-8'))
        sec = sections(repo.tree())
        self.assertEqual(out_of(sec, 'route:/h'),
                         ['route:/fenced (redirect)', 'route:/join (redirect)', 'route:/sign-in (redirect)'])
        self.assertEqual(calls_of(sec, 'route:/h'), ['rpc:ensure_binding', 'rpc:record_day'])


class DeterminismTests(unittest.TestCase):
    def test_output_is_byte_identical_across_reruns_and_hash_seeds_and_check_passes_after_a_write(self):
        files = dict(ALL)
        files.update(TERNARY_FILES)
        first_repo = Repo(files)
        self.addCleanup(first_repo.cleanup)
        first_repo.generate()
        first = first_repo.tree()
        first_repo.generate()
        second = first_repo.tree()
        seeded_repo = Repo(files)
        self.addCleanup(seeded_repo.cleanup)
        seeded_repo.generate(env={'PYTHONHASHSEED': '1'})
        third = seeded_repo.tree()
        self.assertTrue(any('route:/h' in text for text in first.values()))
        self.assertEqual(second, first)
        self.assertEqual(third, first)
        self.assertEqual(first_repo.run('--check')[0], 0)


if __name__ == '__main__':
    unittest.main()
