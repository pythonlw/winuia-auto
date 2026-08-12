import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from uiautomation import uiautomation as auto


class FakeBitmap:
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def ToNDArray(self):
        return self.name


class FakeRoot:
    class Rect:
        left = 0
        top = 0

    BoundingRectangle = Rect()

    def ToBitmap(self):
        return FakeBitmap('screen')


class ImageSourceApiTest(unittest.TestCase):
    def setUp(self):
        self._originals = {}
        self._original_cv2 = sys.modules.get('cv2')
        sys.modules['cv2'] = types.SimpleNamespace()

    def tearDown(self):
        for obj, name, value in self._originals.values():
            setattr(obj, name, value)
        if self._original_cv2 is None:
            sys.modules.pop('cv2', None)
        else:
            sys.modules['cv2'] = self._original_cv2

    def _patch(self, obj, name, value):
        self._originals[(id(obj), name)] = (obj, name, getattr(obj, name))
        setattr(obj, name, value)

    def test_find_image_on_screen_accepts_template_bytes(self):
        calls = []

        self._patch(auto, 'GetRootControl', lambda: FakeRoot())
        self._patch(auto.Bitmap, 'FromBytes', lambda data: calls.append(data) or FakeBitmap('template'))
        self._patch(auto, '_FindTemplateInImages', lambda screen, template, confidence, grayscale, scales: (1, 2, 3, 4, 0.95, 1.0))

        result = auto.FindImageOnScreen(b'png-bytes', confidence=0.9)

        self.assertEqual(calls, [b'png-bytes'])
        self.assertEqual(result, (1, 2, 3, 4, 0.95))


if __name__ == '__main__':
    unittest.main()
