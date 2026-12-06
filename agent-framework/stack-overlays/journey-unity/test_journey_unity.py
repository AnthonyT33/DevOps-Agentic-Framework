"""Tests for the Unity journey overlay: loading, screens, navigation, backend calls, and an end-to-end map run.
Run from this folder: PYTHONPATH=. python3 -m unittest test_journey_unity
Stdlib only, Python 3.8+."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, os.pardir, os.pardir, 'scripts')
CORE = os.path.join(SCRIPTS, 'journey_map.py')
RENDER = os.path.join(SCRIPTS, 'journey_render.py')
LEXER = os.path.join(HERE, os.pardir, 'backbone-csharp', 'backbone_csharp.py')
ENV = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.com', GIT_COMMITTER_NAME='t',
           GIT_COMMITTER_EMAIL='t@example.com', PYTHONDONTWRITEBYTECODE='1')

CFG = {'navigation': {'calls': [], 'jsx_href': []}, 'backend': [{'kind': 'session', 'member_of': 'GameSession'}]}

_EX = []


def extractor():
    if not _EX:
        spec = importlib.util.spec_from_file_location('journey_unity_under_test', os.path.join(HERE, 'journey_unity.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _EX.append(module)
    return _EX[0]


MAIN = '''using UnityEngine;
// new HiddenPanel(
public class MainView {
    string s = "new StringPanel(";
    public void OnPlay() { new LobbyPanel(); }
    public void OnShop() { var p = new Ui.ShopPanel(); GameSession.Buy("x"); }
}
'''


class LoaderTest(unittest.TestCase):
    def test_the_extractor_loads_the_csharp_lexer_not_the_generic_one(self):
        self.assertTrue(callable(extractor()._blank_csharp))

    def test_it_loads_when_the_lexer_is_copied_beside_it_and_the_sibling_folder_is_absent(self):
        folder = tempfile.mkdtemp(prefix='journey-unity-copy-')
        try:
            shutil.copy(os.path.join(HERE, 'journey_unity.py'), folder)
            shutil.copy(LEXER, folder)
            code = ('import importlib.util,sys;'
                    's=importlib.util.spec_from_file_location("m",sys.argv[1]);m=importlib.util.module_from_spec(s);'
                    's.loader.exec_module(m);print(callable(m._blank_csharp))')
            out = subprocess.run([sys.executable, '-c', code, os.path.join(folder, 'journey_unity.py')],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ENV)
            self.assertEqual(out.stdout.decode().strip(), 'True', out.stderr.decode())
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class AnalyzeTest(unittest.TestCase):
    def test_constructions_become_edges_labelled_by_the_enclosing_member(self):
        nav = extractor().analyze(MAIN, CFG)['nav']
        self.assertEqual(nav, [('OnPlay', 'LobbyPanel', 'LobbyPanel'), ('OnShop', 'Ui.ShopPanel', 'ShopPanel')])

    def test_comments_and_strings_are_blanked(self):
        names = [fact[2] for fact in extractor().analyze(MAIN, CFG)['nav']]
        self.assertNotIn('HiddenPanel', names)
        self.assertNotIn('StringPanel', names)

    def test_member_of_backend_calls_are_found(self):
        self.assertEqual(extractor().analyze(MAIN, CFG)['calls'], [('session', 'Buy', 'Buy')])

    def test_a_configured_navigation_call_with_a_literal_argument_is_read(self):
        cfg = dict(CFG, navigation={'calls': ['Router.Go'], 'jsx_href': []})
        nav = extractor().analyze('class A { void F() { Router.Go("MainView"); } }', cfg)['nav']
        self.assertEqual(nav, [('Go', '"MainView"', 'MainView')])

    def test_jsx_href_is_refused(self):
        with self.assertRaises(ValueError):
            extractor().analyze('', dict(CFG, navigation={'calls': [], 'jsx_href': ['x']}))

    def test_a_capitalised_identifier_is_an_import(self):
        self.assertIn('LobbyPanel', extractor().analyze(MAIN, CFG)['imports'])


class ClassifyTest(unittest.TestCase):
    def test_panel_and_view_files_are_screens_and_others_are_not(self):
        ex = extractor()
        self.assertEqual(ex.classify('Scripts/View/MainView'), ('route', '/MainView'))
        self.assertEqual(ex.classify('Scripts/LobbyPanel'), ('route', '/LobbyPanel'))
        self.assertIsNone(ex.classify('Scripts/Panel'))
        self.assertIsNone(ex.classify('Scripts/GameSession'))

    def test_resolve_import_walks_up_the_folders(self):
        files = {'a/Util.cs'}
        self.assertEqual(extractor().resolve_import('Util', 'a/b/MainView.cs', ['.cs'], files.__contains__), 'a/Util.cs')
        self.assertIsNone(extractor().resolve_import('Nope', 'a/b/MainView.cs', ['.cs'], files.__contains__))


class EndToEndTest(unittest.TestCase):
    def test_the_map_generates_and_is_current_with_the_unity_extractor(self):
        parent = tempfile.mkdtemp(prefix='journey-unity-e2e-')
        try:
            root = os.path.join(parent, 'repo')
            tools = os.path.join(root, 'tools')
            os.makedirs(tools)
            subprocess.run(['git', 'init', '-q'], cwd=root, env=ENV, check=True)
            for src in (CORE, RENDER, os.path.join(HERE, 'journey_unity.py'), LEXER):
                shutil.copy(src, tools)
            view = os.path.join(root, 'Assets', 'Scripts', 'View')
            os.makedirs(view)
            for name, text in (('MainView.cs', MAIN), ('LobbyPanel.cs', 'class LobbyPanel {}\n'),
                               ('ShopPanel.cs', 'class ShopPanel {}\n')):
                with open(os.path.join(view, name), 'w') as handle:
                    handle.write(text)
            os.makedirs(os.path.join(root, '.claude'))
            with open(os.path.join(root, '.claude', 'journeys.json'), 'w') as handle:
                json.dump({'extractor': 'unity', 'routes_root': 'Assets/Scripts/View', 'scan_roots': ['Assets/Scripts'],
                           'exclude': [], 'extensions': ['.cs'], 'follow_depth': 3, 'entry_routes': ['/MainView'],
                           'navigation': CFG['navigation'], 'backend': CFG['backend'], 'catalog': []}, handle)
            subprocess.run(['git', 'add', '-A'], cwd=root, env=ENV, check=True)
            run = [sys.executable, os.path.join(tools, 'journey_map.py'), '--root', root]
            gen = subprocess.run(run, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ENV)
            self.assertEqual(gen.returncode, 0, gen.stderr.decode())
            chk = subprocess.run(run + ['--check'], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ENV)
            self.assertEqual(chk.returncode, 0, chk.stdout.decode() + chk.stderr.decode())
            text = ''
            for folder, _, names in os.walk(os.path.join(root, 'docs', 'journeys')):
                for name in names:
                    with open(os.path.join(folder, name)) as handle:
                        text += handle.read()
            self.assertIn('LobbyPanel', text)
            self.assertIn('ShopPanel', text)
        finally:
            shutil.rmtree(parent, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
