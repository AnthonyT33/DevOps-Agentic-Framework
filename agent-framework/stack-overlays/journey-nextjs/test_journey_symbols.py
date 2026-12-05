"""Unit tests for the per-symbol keys that journey_nextjs.analyze() adds (uses, symbols, module).
Run: python3 -I -m unittest discover -s agent-framework/stack-overlays/journey-nextjs -p 'test_journey_*.py'
Stdlib only, Python 3.8+."""
import collections
import sys
import unittest

sys.dont_write_bytecode = True

from test_journey_nextjs import CONFIG_N, extractor  # noqa: E402

CFG = {'navigation': CONFIG_N['navigation'], 'backend': CONFIG_N['backend']}


def analyze(text):
    return extractor().analyze(text, CFG)


def symbols_of(result):
    if 'symbols' not in result:
        raise AssertionError('analyze() returned no "symbols" key; keys: %s' % sorted(result))
    return result['symbols']


def pairs(items):
    return [tuple(item) for item in items]


AC1_TEXT = '\n'.join([
    'export async function a() { return 1; }',
    'function b() { return 2; }',
    'export default function Page() { return null; }',
    'export const c = cache(async () => { return 3; });',
    'let d = 1;',
    'export class E {}',
    'export interface F { id: string }',
    'export type G = { id: string };',
    'export enum H { A }',
    'export { b as bAlias };',
    'export { y as yAlias } from "./y";',
    '',
])

AC2_TEXT = '\n'.join([
    'export async function a() { redirect("/fa"); await supabase.rpc("rpc_a"); }',
    'function b() { redirect("/fb"); await supabase.rpc("rpc_b"); }',
    'export default function Page() { redirect("/fp"); await supabase.rpc("rpc_p"); return null; }',
    'export const c = cache(async () => { redirect("/fc"); await supabase.rpc("rpc_c"); return 3; });',
    'export class E { run() { redirect("/fe"); supabase.rpc("rpc_e"); } }',
    'export { b as bAlias };',
    'if (x) { redirect("/m"); supabase.rpc("rpc_m"); }',
    '',
])

AC3_TEXT = '\n'.join([
    'import D, { a, b as c } from "./m1";',
    'import * as ns from "./m2";',
    'import "./m3";',
    'import type { T } from "./m4";',
    'import { type U, v } from "./m5";',
    'import { w } from "next/server";',
    'export { r as s } from "./m6";',
    'export * from "./m7";',
    'const l = () => import("./m8");',
    'require("./m9");',
    '',
])

AC4_TEXT = '\n'.join([
    'import { a } from "./m1";',
    'import Panel from "./m2";',
    'import * as ns from "./m3";',
    'function helper() {}',
    'export function f() { return `${helper()}-${a()}`; }',
    'export function g() { return <Panel />; }',
    'export function h() { return ns.k(); }',
    'export function i() { return import("./m4"); }',
    '',
])


class SymbolTableTests(unittest.TestCase):
    def test_every_declaration_kind_and_alias_becomes_a_symbol_with_default_and_alias_references(self):
        symbols = symbols_of(analyze(AC1_TEXT))
        self.assertEqual(sorted(symbols), sorted(['a', 'b', 'Page', 'default', 'c', 'd', 'E', 'F', 'G', 'H',
                                                  'bAlias', 'yAlias']))
        self.assertEqual(symbols['default']['refs'], ['Page'])
        self.assertEqual(symbols['bAlias']['refs'], ['b'])
        self.assertEqual(pairs(symbols['yAlias']['uses']), [('./y', 'y')])

    def test_an_anonymous_default_function_holds_its_own_facts_and_a_default_expression_references_its_argument(self):
        anon = symbols_of(analyze('export default function () { redirect("/anon"); }\n'))
        self.assertEqual(sorted(anon), ['default'])
        self.assertEqual([(verb, target) for verb, _, target in anon['default']['nav']], [('redirect', ('anon',))])
        wrapped = symbols_of(analyze('function Page() { return null; }\nexport default memo(Page);\n'))
        self.assertEqual(wrapped['default']['refs'], ['Page'])


class FactBucketingTests(unittest.TestCase):
    def test_module_plus_every_symbol_equals_the_whole_file_nav_and_calls_and_top_level_code_lands_in_module(self):
        result = analyze(AC2_TEXT)
        symbols = symbols_of(result)
        self.assertIn('module', result, 'analyze() returned no "module" key')
        units = [result['module']] + list(symbols.values())
        for key in ('nav', 'calls'):
            union = collections.Counter()
            for unit in units:
                union.update(unit[key])
            self.assertEqual(union, collections.Counter(result[key]), key)
        self.assertIn('m', [target[0] for _, _, target in result['module']['nav'] if target])
        self.assertIn(('rpc', 'rpc_m', '"rpc_m"'), result['module']['calls'])
        self.assertEqual([t for _, _, t in symbols['a']['nav']], [('fa',)])
        self.assertEqual([t for _, _, t in symbols['c']['nav']], [('fc',)])
        self.assertEqual([t for _, _, t in symbols['E']['nav']], [('fe',)])
        self.assertEqual([t for _, _, t in symbols['default']['nav']], [])
        self.assertEqual([t for _, _, t in symbols['Page']['nav']], [('fp',)])


class UsesTests(unittest.TestCase):
    def test_file_level_uses_lists_every_relative_runtime_binding_and_leaves_imports_unchanged(self):
        result = analyze(AC3_TEXT)
        self.assertIn('uses', result, 'analyze() returned no "uses" key')
        self.assertEqual(pairs(result['uses']),
                         [('./m1', 'a'), ('./m1', 'b'), ('./m1', 'default'), ('./m2', '*'), ('./m3', '*'),
                          ('./m5', 'v'), ('./m6', 'r'), ('./m7', '*'), ('./m8', '*'), ('./m9', '*')])
        self.assertEqual(result['imports'], ['./m%d' % n for n in range(1, 10)])

    def test_a_unit_references_same_file_names_and_import_bindings_through_placeholders_jsx_namespaces_and_dynamic_imports(self):
        result = analyze(AC4_TEXT)
        symbols = symbols_of(result)
        self.assertEqual(symbols['f']['refs'], ['helper'])
        self.assertEqual(pairs(symbols['f']['uses']), [('./m1', 'a')])
        self.assertEqual(pairs(symbols['g']['uses']), [('./m2', 'default')])
        self.assertEqual(pairs(symbols['h']['uses']), [('./m3', '*')])
        self.assertEqual(pairs(symbols['i']['uses']), [('./m4', '*')])
        self.assertIn('module', result, 'analyze() returned no "module" key')
        self.assertEqual(pairs(result['module']['uses']), [])


class UnisolatableFileTests(unittest.TestCase):
    def test_an_unclosed_brace_at_end_of_file_drops_symbols_and_module_but_keeps_uses_and_whole_file_nav(self):
        head = 'import { q } from "./q";\nexport function ok() { return 1; }\nexport function bad() { redirect("/z");'
        self.assertIn('ok', symbols_of(analyze(head + ' }\n')))
        result = analyze(head + '\n')
        self.assertIn('uses', result, 'analyze() returned no "uses" key')
        self.assertNotIn('symbols', result)
        self.assertNotIn('module', result)
        self.assertEqual(pairs(result['uses']), [('./q', 'q')])
        self.assertIn(('z',), [target for _, _, target in result['nav']])

    def test_a_stray_closing_brace_between_functions_drops_symbols_and_module_but_keeps_whole_file_nav(self):
        body = 'import { q } from "./q";\nexport function a() { return 1; }\n%sexport function b() { redirect("/z"); }\n'
        self.assertEqual(sorted(symbols_of(analyze(body % ''))), ['a', 'b'])
        result = analyze(body % '}\n')
        self.assertIn('uses', result, 'analyze() returned no "uses" key')
        self.assertNotIn('symbols', result)
        self.assertNotIn('module', result)
        self.assertIn(('z',), [target for _, _, target in result['nav']])

    def test_an_overloaded_name_is_not_a_symbol_and_its_facts_go_to_module_while_other_names_stay_symbols(self):
        text = ('export function o(a: string): void;\nexport function o(a: any) { redirect("/z"); }\n'
                'export function p() {}\n')
        result = analyze(text)
        symbols = symbols_of(result)
        self.assertIn('p', symbols)
        self.assertNotIn('o', symbols)
        self.assertIn('module', result, 'analyze() returned no "module" key')
        self.assertIn(('z',), [target for _, _, target in result['module']['nav']])


if __name__ == '__main__':
    unittest.main()
