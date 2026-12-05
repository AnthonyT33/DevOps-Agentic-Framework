"""Tests for journey_nextjs.py (the Next.js App Router extractor for journey_map.py).
Run from this repo: python3 -I -m unittest agent-framework/stack-overlays/journey-nextjs/test_journey_nextjs.py
(or `python3 -I agent-framework/stack-overlays/journey-nextjs/test_journey_nextjs.py`). In a project, copy it next to
the core scripts, and it runs unchanged.
Stdlib only, Python 3.8+. Unit tests load the extractor directly; CLI tests build throwaway git repos and run
journey_map.py against them with --root."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
EXTRACTOR = os.path.join(HERE, 'journey_nextjs.py')


def _find_core_dir():
    # In this repo the core lives in agent-framework/scripts; in a project it sits next to this file.
    for d in (HERE, os.path.join(HERE, '..', '..', 'scripts')):
        if os.path.isfile(os.path.join(d, 'journey_map.py')):
            return os.path.abspath(d)
    raise AssertionError('journey_map.py not found next to this test or in agent-framework/scripts')


_CORE_DIR = _find_core_dir()
# The core loads journey_<name>.py from its own directory, so run it from a private copy that holds all three.
_TOOL = tempfile.mkdtemp(prefix='journey-nextjs-tool-')
for _name in ('journey_map.py', 'journey_render.py'):
    shutil.copy(os.path.join(_CORE_DIR, _name), _TOOL)
shutil.copy(EXTRACTOR, _TOOL)
shutil.copy(os.path.join(HERE, 'journey_ts_scopes.py'), _TOOL)
CORE = os.path.join(_TOOL, 'journey_map.py')
SCRIPTS = _TOOL  # the private copy that holds the core, render, extractor and sibling (other test files copy from it)

import atexit  # noqa: E402  (the other test files share this directory, so clean up at exit, not per module)
atexit.register(shutil.rmtree, _TOOL, True)

ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', PYTHONUTF8='1',
           PYTHONDONTWRITEBYTECODE='1')
ENV.pop('PYTHONHASHSEED', None)
ENV.pop('PYTHONSAFEPATH', None)
OUT = 'docs/journeys'

_EX = []


def extractor():
    if not _EX:
        if not os.path.isfile(EXTRACTOR):
            raise AssertionError('journey_nextjs.py does not exist')
        spec = importlib.util.spec_from_file_location('journey_nextjs_under_test', EXTRACTOR)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _EX.append(module)
    return _EX[0]


APP = 'web/src/app/'
NO_NAV = 'export default function Page() { return null; }\n'

CONFIG_N = {
    'extractor': 'nextjs',
    'routes_root': 'web/src/app',
    'scan_roots': ['web/src/app', 'web/src/components', 'web/src/lib'],
    'exclude': [],
    'extensions': ['.tsx', '.ts'],
    'follow_depth': 3,
    'entry_routes': ['/'],
    'navigation': {'calls': ['redirect', 'redirectResponse', 'relativeRedirect'], 'jsx_href': ['a', 'form']},
    'backend': [{'kind': 'rpc', 'call': 'supabase.rpc'}, {'kind': 'rpc', 'call': 'client.rpc'}],
    'catalog': [],
    'area_regex': r'^/([^/\[(]+)',
}

FIXTURE_N = {
    APP + 'layout.tsx': 'export default function Root({ children }) { return children; }\n',
    APP + '(app)/layout.tsx': ('import { Nav } from "../../components/nav";\n'
                               'export default function AppLayout({ children }) { return <Nav>{children}</Nav>; }\n'),
    APP + '(vendor)/layout.tsx': 'export default function VendorLayout({ children }) { return children; }\n',
    APP + 'page.tsx': NO_NAV,
    APP + '(app)/settings/team/page.tsx': NO_NAV,
    APP + '(app)/documents/[documentId]/page.tsx': NO_NAV,
    APP + '(app)/documents/upload/page.tsx': NO_NAV,
    APP + '(app)/orphan/page.tsx': NO_NAV,
    APP + '(app)/settings/team/invite/route.ts': 'export async function POST() { return null; }\n',
    APP + '(app)/settings/team/page.test.tsx': NO_NAV,
    APP + '(app)/billing/page-banners.test.tsx': NO_NAV,
    APP + '(app)/help/[slug]/not-found.tsx': NO_NAV,
    'web/src/components/nav.tsx': 'export function Nav() { return null; }\n',
    'web/src/lib/x.ts': 'export const x = 1;\n',
}

TEAM = APP + '(app)/settings/team/page.tsx'
TEAM_TEST = APP + '(app)/settings/team/page.test.tsx'
INVITE = APP + '(app)/settings/team/invite/route.ts'
NAV = 'web/src/components/nav.tsx'
LIB_X = 'web/src/lib/x.ts'

NAV_LINKS = '\n'.join([
    'export function Nav({ id, e }) {',
    '  return (',
    '    <nav>',
    '      <a href="/settings/team">Team</a>',
    '      <a href={`/documents/${id}`}>Document</a>',
    '      <a href="/documents/upload">Upload</a>',
    '      <a href={"mailto:" + e}>Mail</a>',
    '    </nav>',
    '  );',
    '}',
    '',
])

TEAM_FORMS = '\n'.join([
    'export default function Team({ url }) {',
    '  return (',
    '    <div>',
    '      <form',
    '        data-action="/nope"',
    '        action="/settings/team/invite"',
    '        method="post">',
    '        <button>Invite</button>',
    '      </form>',
    '      <form action={url}>',
    '        <button>Other</button>',
    '      </form>',
    '    </div>',
    '  );',
    '}',
    '',
])

REDIRECT_RESPONSE_HANDLER = '\n'.join([
    'import { NextResponse } from "next/server";',
    '',
    'function redirectResponse(location: string): NextResponse {',
    '  return new NextResponse(null, { status: 303, headers: { Location: location } });',
    '}',
    '',
    'export async function POST(request: Request) {',
    '  const k = "sent";',
    '  if (!request) return redirectResponse("/settings/team?invite=failed");',
    '  return redirectResponse(`/settings/team?invite=${k}`);',
    '}',
    '',
])

RELATIVE_REDIRECT_HANDLER = '\n'.join([
    'function relativeRedirect(path: string) {',
    '  return new Response(null, { status: 303, headers: { Location: path } });',
    '}',
    '',
    'export async function POST() {',
    '  return relativeRedirect("/settings/team?resend=ok");',
    '}',
    '',
])

LIB_X_RPCS = '\n'.join([
    'export async function list(client, fnName) {',
    '  await client.rpc(',
    '    "list_members",',
    '    {},',
    '  );',
    '  await supabase.rpc(fnName);',
    '}',
    '',
])

INVITE_WITH_RPC = '\n'.join([
    'import { list } from "../../../../../lib/x";',
    'export async function POST() {',
    '  await supabase.rpc("invite_organization_member", { a: 1 });',
    '  await list();',
    '}',
    '',
])

RICH_INVITE = ('import { list } from "../../../../../lib/x";\n' + REDIRECT_RESPONSE_HANDLER
               + 'export async function GET() { await supabase.rpc("invite_organization_member"); await list(); }\n')
RICH = dict(FIXTURE_N)
RICH.update({TEAM: TEAM_FORMS, NAV: NAV_LINKS, INVITE: RICH_INVITE, LIB_X: LIB_X_RPCS})


class Repo(object):
    def __init__(self, files, config=CONFIG_N):
        self.parent = tempfile.mkdtemp(prefix='journey-nextjs-test-')
        self.root = os.path.join(self.parent, 'repo')
        os.mkdir(self.root)
        subprocess.run(['git', 'init', '-q'], cwd=self.root, env=ENV, check=True)
        for rel, content in files.items():
            self.put(rel, content)
        self.put('.claude/journeys.json', json.dumps(config))

    def put(self, rel, content):
        path = os.path.join(self.root, *rel.split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as handle:
            handle.write(content.encode('utf-8'))

    def path(self, rel):
        return os.path.join(self.root, *rel.split('/'))

    def run(self, *args, **kw):
        env = dict(ENV, **kw.get('env', {}))
        proc = subprocess.run([sys.executable, CORE, '--root', self.root] + list(args), cwd=self.root,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        return proc.returncode, proc.stdout.decode('utf-8'), proc.stderr.decode('utf-8')

    def generate(self, **kw):
        code, out, err = self.run(**kw)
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

    def cleanup(self):
        shutil.rmtree(self.parent, ignore_errors=True)


def merged(base, extra):
    out = dict(base)
    out.update(extra)
    return out


def sections(tree):
    found = {}
    for rel, text in tree.items():
        if not rel.startswith('areas/'):
            continue
        for part in re.split(r'^## ', text, flags=re.M)[1:]:
            lines = part.split('\n')
            bullets = {}
            for line in lines[1:]:
                m = re.match(r'^- ([A-Za-z ]+):\s?(.*)$', line)
                if m:
                    bullets[m.group(1)] = m.group(2)
            found[lines[0].strip()] = {'file': rel, 'bullets': bullets}
    return found


def edge_list(bullet):
    if bullet.strip() == 'none':
        return []
    return sorted('%s (%s)' % m for m in re.findall(r'`([^`]+)` \(([^)]+)\)', bullet))


def name_list(bullet):
    if bullet.strip() == 'none':
        return []
    return sorted(re.findall(r'`([^`]+)`', bullet))


def unresolved_list(bullet):
    if bullet.strip() == 'none':
        return []
    found = re.findall(r'`([^`]+)` (\S+) (`+)(.*?)\3(?=, `|$)', bullet)
    return sorted((file, verb, expr.strip()) for file, verb, _, expr in found)


def find_lines(stdout, kind):
    prefix = 'FIND %s: ' % kind
    return [line for line in stdout.split('\n') if line.startswith(prefix)]


class CliCase(unittest.TestCase):
    def generated(self, files, config=CONFIG_N):
        repo = Repo(files, config)
        self.addCleanup(repo.cleanup)
        out = repo.generate()
        return repo, out, sections(repo.tree())


class ClassifyTests(unittest.TestCase):
    def test_pages_become_routes_with_route_groups_removed_and_dynamic_segments_kept(self):
        classify = extractor().classify
        self.assertEqual(classify('page'), ('route', '/'))
        self.assertEqual(classify('(app)/settings/team/page'), ('route', '/settings/team'))
        self.assertEqual(classify('(app)/vendors/[vendorRelationshipId]/page'),
                         ('route', '/vendors/[vendorRelationshipId]'))
        self.assertEqual(classify('(vendor)/vendor/page'), ('route', '/vendor'))

    def test_route_handlers_become_routes(self):
        classify = extractor().classify
        self.assertEqual(classify('(app)/settings/team/invite/route'), ('route', '/settings/team/invite'))
        self.assertEqual(classify('r/[code]/route'), ('route', '/r/[code]'))

    def test_layouts_keep_their_route_groups_in_the_pattern(self):
        classify = extractor().classify
        self.assertEqual(classify('layout'), ('layout', '/'))
        self.assertEqual(classify('(app)/layout'), ('layout', '/(app)'))
        self.assertEqual(classify('(vendor)/layout'), ('layout', '/(vendor)'))

    def test_test_files_special_files_and_private_folders_are_not_routes(self):
        classify = extractor().classify
        for stem in ('(app)/settings/team/page.test', '(app)/billing/page-banners.test',
                     '(app)/billing/checkout/route-gating.test', '(app)/help/[slug]/not-found', 'global-error',
                     '(app)/app-nav', '_private/page', '(app)/_parts/x/route'):
            self.assertIsNone(classify(stem), stem)


class ResolveMatchCatalogTests(unittest.TestCase):
    def test_resolve_import_follows_relative_specifiers_only_and_falls_back_to_index_files(self):
        resolve = extractor().resolve_import
        exts = ['.tsx', '.ts']
        importer = 'web/src/app/(app)/a/page.tsx'
        self.assertEqual(resolve('../../../lib/x', importer, exts, {'web/src/lib/x.ts'}.__contains__),
                         'web/src/lib/x.ts')
        self.assertEqual(resolve('./members-section', importer, exts,
                                 {'web/src/app/(app)/a/members-section.tsx'}.__contains__),
                         'web/src/app/(app)/a/members-section.tsx')
        self.assertEqual(resolve('../ui', importer, exts, {'web/src/app/(app)/ui/index.ts'}.__contains__),
                         'web/src/app/(app)/ui/index.ts')
        self.assertIsNone(resolve('next/server', importer, exts, lambda path: True))

    def test_match_route_prefers_a_static_segment_over_a_dynamic_one_in_either_pattern_order(self):
        ex = extractor()
        for patterns in (['/documents/[documentId]', '/documents/upload'],
                         ['/documents/upload', '/documents/[documentId]']):
            self.assertEqual(ex.match_route(('documents', 'upload'), patterns), '/documents/upload')
            self.assertEqual(ex.match_route(('documents', None), patterns), '/documents/[documentId]')
        self.assertEqual(ex.display_target(('documents', None)), '/documents/${}')

    def test_catalog_names_returns_the_keys_one_level_in_and_raises_when_the_start_matches_nothing(self):
        ex = extractor()
        self.assertEqual(ex.catalog_names('const RPCS = { a: 1, b: { c: 2 } };', '^const RPCS'), ['a', 'b'])
        with self.assertRaises(ValueError):
            ex.catalog_names('const RPCS = { a: 1 };', '^const OTHER')


class LayoutAndDuplicateRouteTests(CliCase):
    def test_three_layouts_each_get_a_section_in_the_other_area_file(self):
        repo, _, sec = self.generated(FIXTURE_N)
        headings = sorted(h for text in repo.tree().values() for h in re.findall(r'^## (layout:.*)$', text, re.M))
        self.assertEqual(headings, ['layout:/', 'layout:/(app)', 'layout:/(vendor)'])
        for sid in headings:
            self.assertEqual(sec[sid]['file'], 'areas/_other.md', sid)

    def test_a_page_and_a_route_handler_for_one_url_exit_2_and_write_nothing(self):
        repo = Repo(merged(FIXTURE_N, {APP + '(app)/settings/team/invite/page.tsx': NO_NAV}))
        self.addCleanup(repo.cleanup)
        code, _, err = repo.run()
        self.assertEqual(code, 2)
        self.assertIn('both give route /settings/team/invite', err)
        self.assertFalse(os.path.exists(repo.path(OUT)))


class NavigationTargetTests(CliCase):
    def test_redirect_calls_read_literal_and_template_targets_with_the_query_stripped(self):
        root = '\n'.join([
            'import { redirect } from "next/navigation";',
            'export default function Home() {',
            '  redirect("/dashboard");',
            '  redirect(`/sign-in?next=${encodeURIComponent("/x")}`);',
            '}',
            '',
        ])
        _, _, sec = self.generated(merged(FIXTURE_N, {
            APP + 'page.tsx': root,
            APP + '(app)/dashboard/page.tsx': NO_NAV,
            APP + 'sign-in/page.tsx': NO_NAV,
        }))
        self.assertEqual(edge_list(sec['route:/']['bullets']['Out']),
                         ['route:/dashboard (redirect)', 'route:/sign-in (redirect)'])

    def test_layout_links_found_in_an_imported_component_resolve_with_static_beating_dynamic(self):
        _, _, sec = self.generated(merged(FIXTURE_N, {NAV: NAV_LINKS}))
        self.assertEqual(edge_list(sec['layout:/(app)']['bullets']['Out']),
                         ['route:/documents/[documentId] (a)', 'route:/documents/upload (a)',
                          'route:/settings/team (a)'])
        self.assertIn('layout:/(app) (a)', edge_list(sec['route:/documents/upload']['bullets']['In']))
        self.assertIn((NAV, 'a', '"mailto:" + e'),
                      unresolved_list(sec['layout:/(app)']['bullets']['Unresolved out']))

    def test_a_screen_linked_only_from_a_layout_has_no_no_inbound_finding(self):
        _, out, _ = self.generated(merged(FIXTURE_N, {NAV: NAV_LINKS}))
        self.assertNotIn('FIND no-inbound: route:/settings/team', find_lines(out, 'no-inbound'))

    def test_form_action_is_a_navigation_edge_and_data_action_is_not_read(self):
        _, out, sec = self.generated(merged(FIXTURE_N, {TEAM: TEAM_FORMS}))
        team_out = edge_list(sec['route:/settings/team']['bullets']['Out'])
        self.assertIn('route:/settings/team/invite (form)', team_out)
        self.assertEqual([e for e in team_out if 'nope' in e], [])
        self.assertIn('route:/settings/team (form)', edge_list(sec['route:/settings/team/invite']['bullets']['In']))
        self.assertEqual(find_lines(out, 'no-route'), [])

    def test_a_form_with_a_non_literal_action_is_unresolved_and_a_data_action_never_becomes_a_finding(self):
        repo, out, sec = self.generated(merged(FIXTURE_N, {TEAM: TEAM_FORMS}))
        self.assertIn((TEAM, 'form', 'url'), unresolved_list(sec['route:/settings/team']['bullets']['Unresolved out']))
        self.assertEqual([line for line in find_lines(out, 'no-route') if '/nope' in line], [])
        self.assertTrue(all('/nope' not in text for text in repo.tree().values()))


class RedirectHelperTests(CliCase):
    def test_redirect_response_calls_are_edges_and_its_declaration_is_not_a_call(self):
        _, _, sec = self.generated(merged(FIXTURE_N, {INVITE: REDIRECT_RESPONSE_HANDLER}))
        bullets = sec['route:/settings/team/invite']['bullets']
        self.assertEqual(edge_list(bullets['Out']), ['route:/settings/team (redirectResponse)'])
        self.assertEqual(unresolved_list(bullets['Unresolved out']), [])

    def test_relative_redirect_calls_are_edges_and_its_declaration_is_not_a_call(self):
        _, _, sec = self.generated(merged(FIXTURE_N, {APP + '(app)/settings/team/resend/route.ts':
                                                       RELATIVE_REDIRECT_HANDLER}))
        bullets = sec['route:/settings/team/resend']['bullets']
        self.assertEqual(edge_list(bullets['Out']), ['route:/settings/team (relativeRedirect)'])
        self.assertEqual(unresolved_list(bullets['Unresolved out']), [])

    def test_calls_on_another_object_are_not_read_but_plain_calls_in_the_same_file_are(self):
        handler = '\n'.join([
            'export async function POST(ctx) {',
            '  NextResponse.redirect("/elsewhere");',
            '  ctx.supabase.rpc("ghost_rpc");',
            '  redirect("/settings/team");',
            '  supabase.rpc("real_rpc");',
            '}',
            '',
        ])
        repo, out, sec = self.generated(merged(FIXTURE_N, {INVITE: handler}))
        bullets = sec['route:/settings/team/invite']['bullets']
        self.assertEqual(edge_list(bullets['Out']), ['route:/settings/team (redirect)'])
        self.assertEqual(name_list(bullets['Calls']), ['rpc:real_rpc'])
        everything = out + ''.join(repo.tree().values())
        self.assertNotIn('elsewhere', everything)
        self.assertNotIn('ghost_rpc', everything)


class BackendCallTests(CliCase):
    def test_rpc_names_come_from_the_handler_and_its_imports_and_a_non_literal_name_is_unresolved(self):
        _, _, sec = self.generated(merged(FIXTURE_N, {INVITE: INVITE_WITH_RPC, LIB_X: LIB_X_RPCS}))
        bullets = sec['route:/settings/team/invite']['bullets']
        self.assertEqual(name_list(bullets['Calls']), ['rpc:invite_organization_member', 'rpc:list_members'])
        self.assertEqual(unresolved_list(bullets['Unresolved calls']), [(LIB_X, 'rpc', 'fnName')])


class FindingTests(CliCase):
    def test_no_inbound_findings_name_orphans_but_not_entry_routes_or_form_targets(self):
        _, out, _ = self.generated(merged(FIXTURE_N, {TEAM: TEAM_FORMS}))
        lines = find_lines(out, 'no-inbound')
        self.assertIn('FIND no-inbound: route:/orphan', lines)
        self.assertNotIn('FIND no-inbound: route:/', lines)
        self.assertNotIn('FIND no-inbound: route:/settings/team/invite', lines)

    def test_a_colocated_test_file_is_scanned_so_its_unmatched_target_is_still_reported(self):
        _, out, _ = self.generated(merged(FIXTURE_N, {TEAM_TEST: 'redirect("/ghost");\n'}))
        self.assertIn('FIND no-route: %s redirect /ghost' % TEAM_TEST, find_lines(out, 'no-route'))


class DeterminismTests(CliCase):
    def test_output_is_byte_identical_across_reruns_and_hash_seeds_and_check_passes_after_a_write(self):
        first_repo = Repo(RICH)
        self.addCleanup(first_repo.cleanup)
        first_repo.generate()
        first = first_repo.tree()
        first_repo.generate()
        second = first_repo.tree()
        seeded_repo = Repo(RICH)
        self.addCleanup(seeded_repo.cleanup)
        seeded_repo.generate(env={'PYTHONHASHSEED': '1'})
        third = seeded_repo.tree()
        self.assertIn('areas/settings.md', first)
        self.assertEqual(second, first)
        self.assertEqual(third, first)
        self.assertEqual(first_repo.run('--check')[0], 0)


if __name__ == '__main__':
    unittest.main()
