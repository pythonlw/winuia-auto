import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from uiautomation import uiautomation as auto


class FakeRapidResult:
    def __init__(self, result_json):
        self._result_json = result_json

    def to_json(self):
        return self._result_json


class FakeRapidOCR:
    def __init__(self, result_json):
        self.result_json = result_json
        self.calls = []

    def __call__(self, image, **kwargs):
        self.calls.append((image, kwargs))
        return FakeRapidResult(self.result_json)


class RapidOCRApiTest(unittest.TestCase):
    def test_create_rapidocr_merges_default_and_custom_params(self):
        received = {}

        class FakeRapidOCRConstructor:
            def __init__(self, config_path=None, params=None):
                received['config_path'] = config_path
                received['params'] = params

        fake_module = types.SimpleNamespace(RapidOCR=FakeRapidOCRConstructor)
        with mock.patch.dict(sys.modules, {'rapidocr': fake_module}):
            engine = auto.CreateRapidOCR({'Global.text_score': 0.8})

        self.assertIsInstance(engine, FakeRapidOCRConstructor)
        self.assertIsNone(received['config_path'])
        self.assertEqual(received['params']['Global.text_score'], 0.8)
        self.assertEqual(received['params']['Global.log_level'], 'warning')
        self.assertNotIn('Det.engine_type', received['params'])
        self.assertNotIn('Cls.engine_type', received['params'])
        self.assertNotIn('Rec.engine_type', received['params'])

    def test_rapidocr_img_creates_engine_with_params_and_returns_result_json(self):
        result_json = [
            {
                'box': [[10, 20], [30, 20], [30, 40], [10, 40]],
                'txt': '确定',
                'score': 0.98,
            },
        ]
        engine = FakeRapidOCR(result_json)

        with mock.patch.object(auto, 'CreateRapidOCR', return_value=engine, create=True) as create:
            result = auto.rapidOCR_img(
                'window.png',
                params={'Global.text_score': 0.8},
                use_cls=False,
                text_score=0.7,
            )

        self.assertEqual(result, result_json)
        create.assert_called_once_with({'Global.text_score': 0.8})
        self.assertEqual(
            engine.calls,
            [('window.png', {'use_cls': False, 'text_score': 0.7})],
        )

    def test_ocr_image_text_positions_normalizes_rapidocr_result_json(self):
        result_json = [
            {
                'box': [[10, 20], [30, 20], [30, 40], [10, 40]],
                'txt': '确定',
                'score': 0.98,
            },
        ]

        with mock.patch.object(auto.os.path, 'isfile', return_value=True), \
                mock.patch.object(auto, 'rapidOCR_img', return_value=result_json, create=True) as ocr:
            matches = auto.OCRImageTextPositions(
                'window.png',
                text='确定',
                minScore=0.8,
                offset=(100, 200),
                ocrArgs={'Global.text_score': 0.8},
                predictArgs={'use_cls': False},
            )

        ocr.assert_called_once_with(
            'window.png',
            params={'Global.text_score': 0.8},
            ocr=None,
            use_cls=False,
        )
        self.assertEqual(
            matches,
            [
                {
                    'text': '确定',
                    'score': 0.98,
                    'box': [10, 20, 30, 40],
                    'poly': [[10, 20], [30, 20], [30, 40], [10, 40]],
                    'center': (20, 30),
                    'screen_box': [110, 220, 130, 240],
                    'screen_center': (120, 230),
                },
            ],
        )

    def test_ocr_image_text_positions_uses_fuzzy_match_after_strict_match_fails(self):
        result_json = [
            {
                'box': [[10, 20], [30, 20], [30, 40], [10, 40]],
                'txt': '二维码已失效',
                'score': 0.98,
            },
        ]

        with mock.patch.object(auto.os.path, 'isfile', return_value=True), \
                mock.patch.object(auto, 'rapidOCR_img', return_value=result_json, create=True):
            matches = auto.OCRImageTextPositions(
                'window.png',
                text='维码巳失效',
                fuzzy=True,
                fuzzyThreshold=0.8,
            )

        self.assertEqual([match['text'] for match in matches], ['二维码已失效'])

    def test_ocr_image_text_positions_prefers_strict_matches_over_fuzzy_matches(self):
        result_json = [
            {
                'box': [[10, 20], [30, 20], [30, 40], [10, 40]],
                'txt': '二维码已失效',
                'score': 0.98,
            },
            {
                'box': [[40, 20], [60, 20], [60, 40], [40, 40]],
                'txt': '维码巳失效',
                'score': 0.97,
            },
        ]

        with mock.patch.object(auto.os.path, 'isfile', return_value=True), \
                mock.patch.object(auto, 'rapidOCR_img', return_value=result_json, create=True):
            matches = auto.OCRImageTextPositions(
                'window.png',
                text='维码巳失效',
                fuzzy=True,
                fuzzyThreshold=0.8,
            )

        self.assertEqual([match['text'] for match in matches], ['维码巳失效'])


    def test_fuzzy_text_score_uses_rapidfuzz_partial_ratio(self):
        with mock.patch('rapidfuzz.fuzz.partial_ratio', return_value=95.0) as partial_ratio:
            score = auto._FuzzyTextScore(
                '二维码已失效',
                '维码巳失效',
                exact=False,
                ignoreCase=False,
                fuzzyConfusions=None,
            )

        partial_ratio.assert_called_once_with('二维码已失效', '维码已失效')
        self.assertEqual(score, 0.95)

    def test_fuzzy_text_score_normalizes_unicode_before_matching(self):
        score = auto._FuzzyTextScore('café', 'cafe\u0301', exact=True,
                                     ignoreCase=False, fuzzyConfusions=None)

        self.assertEqual(score, 1.0)


if __name__ == '__main__':
    unittest.main()
