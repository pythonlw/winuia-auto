import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from uiautomation import uiautomation as auto


class BitmapBytesApiTest(unittest.TestCase):
    def test_bytes_property_returns_png_encoded_bytes(self):
        calls = []

        class FakeBitmap(auto.Bitmap):
            def ToBytes(self, format, *, quality=None):
                calls.append((format, quality))
                return bytearray(b'png-data')

        bitmap = FakeBitmap()

        self.assertEqual(bitmap.Bytes, bytearray(b'png-data'))
        self.assertEqual(calls, [('png', None)])


if __name__ == '__main__':
    unittest.main()
