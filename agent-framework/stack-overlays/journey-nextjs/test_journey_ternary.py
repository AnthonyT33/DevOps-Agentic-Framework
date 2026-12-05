"""Tests for conditional (ternary) navigation arguments: one navigation fact per literal branch.
Run: python3 -I -m unittest discover -s agent-framework/stack-overlays/journey-nextjs -p 'test_journey_*.py'
Stdlib only, Python 3.8+."""
import sys
import unittest

sys.dont_write_bytecode = True

from test_journey_nextjs import APP, CONFIG_N, NO_NAV, Repo, edge_list, extractor, sections, unresolved_list  # noqa: E402

TARGETS = {APP + 'page.tsx': NO_NAV}
for _path in ('vendor', 'vendor/requests/[requestId]', 'dashboard', 'settings/team', 'x', 'y', 'z', 'x2', 'y2'):
    TARGETS[APP + _path + '/page.tsx'] = NO_NAV


def handler(call):
    return 'export async function GET() {\n  %s\n  return null;\n}\n' % call


HANDLERS = {
    't18a': handler('relativeRedirect(id !== null ? `/vendor/requests/${id}` : "/vendor");'),
    't18b': handler('redirectResponse(t === null ? "/dashboard" : `/dashboard?restore=${t}`);'),
    't18c': ('const page = `/vendor/requests/${id}`;\n'
             + handler('redirectResponse(o === "x" ? `${page}?u=1` : page);')),
    't18d': handler('redirect(ok ? "/vendor" : dyn);'),
    't20a': handler('redirect(next ?? "/x");'),
    't20b': handler('redirect(u?.ok ? "/x" : "/y");'),
    't20c': handler('redirectResponse(`/settings/team?invite=${s ? "a" : "b"}`);'),
    't21a': handler('redirect(a ? "/x" : b ? "/y" : "/z");'),
    't21b': handler('redirect(a ? b ? "/x" : "/y" : "/z");'),
    't21c': handler('redirect(a ? (b ? "/x" : "/y") : "/z");'),
}

JSX_PAGE = '\n'.join([
    'export default function Page({ c }) {',
    '  return (',
    '    <div>',
    '      <a href={c ? "/x" : "/y"}>Link</a>',
    '      <form action={c ? "/x2" : "/y2"}><button>Go</button></form>',
    '    </div>',
    '  );',
    '}',
    '',
])

TERNARY_FILES = dict(TARGETS)
for _name, _text in HANDLERS.items():
    TERNARY_FILES[APP + _name + '/route.ts'] = _text
TERNARY_FILES[APP + 't19/page.tsx'] = JSX_PAGE


def handler_path(name):
    return APP + name + '/route.ts'


class TernaryCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = Repo(TERNARY_FILES)
        cls.addClassCleanup(cls.repo.cleanup)
        cls.repo.generate()
        cls.sec = sections(cls.repo.tree())

    def bullets(self, sid):
        if sid not in self.sec:
            raise AssertionError('no section %s; sections: %s' % (sid, sorted(self.sec)))
        return self.sec[sid]['bullets']

    def out(self, name):
        return edge_list(self.bullets('route:/' + name)['Out'])

    def unresolved(self, name):
        return unresolved_list(self.bullets('route:/' + name)['Unresolved out'])


class ConditionalArgumentTests(TernaryCase):
    def test_a_template_branch_and_a_literal_branch_each_become_an_edge(self):
        self.assertEqual(self.out('t18a'), ['route:/vendor (relativeRedirect)',
                                            'route:/vendor/requests/[requestId] (relativeRedirect)'])
        self.assertEqual(self.unresolved('t18a'), [])

    def test_two_branches_naming_the_same_route_give_one_edge(self):
        self.assertEqual(self.out('t18b'), ['route:/dashboard (redirectResponse)'])
        self.assertEqual(self.unresolved('t18b'), [])

    def test_branches_that_use_a_const_bound_once_are_resolved(self):
        self.assertEqual(self.out('t18c'), ['route:/vendor/requests/[requestId] (redirectResponse)'])
        self.assertEqual(self.unresolved('t18c'), [])

    def test_an_unresolvable_branch_is_reported_unresolved_beside_the_resolved_one(self):
        self.assertEqual(self.out('t18d'), ['route:/vendor (redirect)'])
        self.assertEqual(self.unresolved('t18d'), [(handler_path('t18d'), 'redirect', 'dyn')])

    def test_each_branch_becomes_one_navigation_fact_with_its_own_target(self):
        cfg = {'navigation': CONFIG_N['navigation'], 'backend': CONFIG_N['backend']}
        nav = extractor().analyze('redirect(c ? "/a" : "/b");\n', cfg)['nav']
        self.assertEqual(sorted(nav), [('redirect', '"/a"', ('a',)), ('redirect', '"/b"', ('b',))])


class JsxAttributeTests(TernaryCase):
    def test_a_conditional_href_and_action_each_give_an_edge_per_branch(self):
        self.assertEqual(self.out('t19'), ['route:/x (a)', 'route:/x2 (form)', 'route:/y (a)', 'route:/y2 (form)'])
        self.assertEqual(self.unresolved('t19'), [])


class NotAConditionalTests(TernaryCase):
    def test_null_coalescing_is_not_split_and_the_expression_stays_unresolved(self):
        self.assertEqual(self.out('t20a'), [])
        self.assertEqual(self.unresolved('t20a'), [(handler_path('t20a'), 'redirect', 'next ?? "/x"')])

    def test_optional_chaining_in_the_condition_is_not_mistaken_for_the_conditional_operator(self):
        self.assertEqual(self.out('t20b'), ['route:/x (redirect)', 'route:/y (redirect)'])
        self.assertEqual(self.unresolved('t20b'), [])

    def test_a_conditional_inside_a_template_placeholder_is_not_split(self):
        self.assertEqual(self.out('t20c'), ['route:/settings/team (redirectResponse)'])
        self.assertEqual(self.unresolved('t20c'), [])


class NestedConditionalTests(TernaryCase):
    EXPECTED = ['route:/x (redirect)', 'route:/y (redirect)', 'route:/z (redirect)']

    def test_a_conditional_in_the_alternate_branch_is_split_again(self):
        self.assertEqual(self.out('t21a'), self.EXPECTED)
        self.assertEqual(self.unresolved('t21a'), [])

    def test_a_conditional_in_the_consequent_branch_is_split_again_with_the_matching_colon(self):
        self.assertEqual(self.out('t21b'), self.EXPECTED)
        self.assertEqual(self.unresolved('t21b'), [])

    def test_a_parenthesized_branch_is_unwrapped_before_it_is_resolved(self):
        self.assertEqual(self.out('t21c'), self.EXPECTED)
        self.assertEqual(self.unresolved('t21c'), [])


if __name__ == '__main__':
    unittest.main()
