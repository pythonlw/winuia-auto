import ast
from pathlib import Path
import unittest
import warnings
from unittest import mock

import setuptools


ROOT = Path(__file__).resolve().parents[1]


def _setup_kwargs():
    """Execute setup.py with setup() stubbed out and return its keyword arguments."""
    captured = {}
    namespace = {
        '__name__': '__main__',
        '__file__': str(ROOT / 'setup.py'),
    }
    code = compile(
        (ROOT / 'setup.py').read_text(encoding='utf-8'),
        str(ROOT / 'setup.py'),
        'exec',
    )
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        with mock.patch.object(setuptools, 'setup', lambda **kwargs: captured.update(kwargs)):
            exec(code, namespace)
    return captured


def _setup_keyword_value(name):
    tree = ast.parse((ROOT / 'setup.py').read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, 'id', None) == 'setup':
            for keyword in node.keywords:
                if keyword.arg == name:
                    return ast.literal_eval(keyword.value)
    raise AssertionError("setup() keyword {!r} was not found".format(name))


class PackagingMetadataTest(unittest.TestCase):
    def test_distribution_name_and_version_match_the_winuia_package(self):
        kwargs = _setup_kwargs()
        namespace = {}
        exec((ROOT / 'winuia' / 'version.py').read_text(encoding='utf-8'), namespace)

        self.assertEqual(kwargs['name'], 'winuia-auto')
        self.assertEqual(kwargs['version'], namespace['VERSION'])
        self.assertEqual(kwargs['package_data'].keys(), {'winuia'})

    def test_console_script_runs_the_winuia_cli(self):
        entry_points = _setup_kwargs()['entry_points']

        self.assertIn('winuia=winuia.cli:main', entry_points['console_scripts'])

    def test_console_script_deploys_the_bundled_skills(self):
        entry_points = _setup_kwargs()['entry_points']

        self.assertIn('winuia-skills=winuia.mcp.install_codex:main',
                      entry_points['console_scripts'])

    def test_skills_ship_with_the_package_but_need_an_extra(self):
        kwargs = _setup_kwargs()

        self.assertIn('skills/*/SKILL.md', kwargs['package_data']['winuia'])
        self.assertIn('skills', kwargs['extras_require'])
        self.assertEqual(kwargs['extras_require']['skills'], [])

        mcp_extra = kwargs['extras_require']['mcp']
        self.assertTrue(any(dep.startswith('mcp') for dep in mcp_extra))

    def test_ocr_extra_installs_rapidocr_rapidfuzz_and_onnxruntime(self):
        extras_require = _setup_keyword_value('extras_require')
        ocr_dependencies = extras_require['ocr']

        self.assertTrue(any(dep.startswith('rapidocr') for dep in ocr_dependencies))
        self.assertTrue(any(dep.startswith('rapidfuzz') for dep in ocr_dependencies))
        self.assertTrue(any(dep.startswith('onnxruntime') for dep in ocr_dependencies))
        self.assertFalse(any(dep.startswith('paddle') for dep in ocr_dependencies))


if __name__ == '__main__':
    unittest.main()
