import ast
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


def _setup_keyword_value(name):
    tree = ast.parse((ROOT / 'setup.py').read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, 'id', None) == 'setup':
            for keyword in node.keywords:
                if keyword.arg == name:
                    return ast.literal_eval(keyword.value)
    raise AssertionError("setup() keyword {!r} was not found".format(name))


class PackagingMetadataTest(unittest.TestCase):
    def test_ocr_extra_installs_rapidocr_rapidfuzz_and_onnxruntime(self):
        extras_require = _setup_keyword_value('extras_require')
        ocr_dependencies = extras_require['ocr']

        self.assertTrue(any(dep.startswith('rapidocr') for dep in ocr_dependencies))
        self.assertTrue(any(dep.startswith('rapidfuzz') for dep in ocr_dependencies))
        self.assertTrue(any(dep.startswith('onnxruntime') for dep in ocr_dependencies))
        self.assertFalse(any(dep.startswith('paddle') for dep in ocr_dependencies))


if __name__ == '__main__':
    unittest.main()
