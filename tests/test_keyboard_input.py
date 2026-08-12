import importlib
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pynput.keyboard import Key

keyboard_module = importlib.import_module('uiautomation.inputs.keyboard')


class RecordingKeyboard:
    def __init__(self):
        self.pressed = []
        self.released = []

    def press(self, key):
        self.pressed.append(key)

    def release(self, key):
        self.released.append(key)


class KeyboardInputTest(unittest.TestCase):
    def test_press_hotkey_accepts_function_key_names(self):
        recording_keyboard = RecordingKeyboard()
        original_keyboard = keyboard_module.keyboard
        keyboard_module.keyboard = recording_keyboard
        self.addCleanup(setattr, keyboard_module, 'keyboard', original_keyboard)

        keyboard_module.Press_Hotkey('shift', 'f10')

        self.assertEqual(recording_keyboard.pressed, [Key.shift, Key.f10])
        self.assertEqual(recording_keyboard.released, [Key.f10, Key.shift])


if __name__ == '__main__':
    unittest.main()
