import unittest

from uiautomation import uiautomation as auto


class HumanLikeApiTest(unittest.TestCase):
    def setUp(self):
        self._originals = {}

    def tearDown(self):
        for name, value in self._originals.items():
            setattr(auto, name, value)

    def _patch(self, name, value):
        self._originals[name] = getattr(auto, name)
        setattr(auto, name, value)

    def test_move_to_uses_custom_curve_when_human_like(self):
        positions = []
        curve_calls = []

        def curve_func(start_x, start_y, target_x, target_y, t):
            curve_calls.append((start_x, start_y, target_x, target_y, t))
            return start_x + (target_x - start_x) * t, start_y + (target_y - start_y) * t

        self._patch('GetCursorPos', lambda: (0, 0))
        self._patch('GetScreenSize', lambda: (1920, 1080))
        self._patch('SetCursorPos', lambda x, y: positions.append((x, y)) or True)
        auto.time.sleep = lambda seconds: None

        auto.MoveTo(90, 45, waitTime=0, humanLike=True, curveFunc=curve_func)

        self.assertGreater(len(curve_calls), 1)
        self.assertEqual(curve_calls[-1][:4], (0, 0, 90, 45))
        self.assertEqual(positions[-1], (90, 45))

    def test_click_human_like_moves_before_clicking(self):
        moves = []
        clicks = []

        self._patch('MoveTo', lambda x, y, moveSpeed=1, waitTime=0, humanLike=None, curveFunc=None, duration=None, durationRange=None: moves.append((x, y, humanLike, curveFunc, duration, durationRange)))
        self._patch('_SendMouseButtonClick', lambda down, up, holdTime=None: clicks.append((down, up, holdTime)) or 2)
        auto.time.sleep = lambda seconds: None

        curve_func = object()
        auto.Click(10, 20, waitTime=0, humanLike=True, curveFunc=curve_func)

        self.assertEqual(moves, [(10, 20, True, curve_func, None, None)])
        self.assertEqual(clicks[0][0], auto.MouseEventFlag.LeftDown)
        self.assertEqual(clicks[0][1], auto.MouseEventFlag.LeftUp)
        self.assertIsNotNone(clicks[0][2])

    def test_move_to_human_like_duration_controls_move_sleep_time(self):
        sleeps = []

        self._patch('GetCursorPos', lambda: (0, 0))
        self._patch('SetCursorPos', lambda x, y: True)
        auto.time.sleep = lambda seconds: sleeps.append(seconds)
        auto.random.uniform = lambda left, right: (left + right) / 2

        auto.MoveTo(120, 0, waitTime=0, humanLike=True, duration=0.6)

        self.assertAlmostEqual(sum(sleeps), 0.6)

    def test_click_human_like_accepts_duration_for_mouse_arrival(self):
        moves = []

        self._patch('MoveTo', lambda x, y, moveSpeed=1, waitTime=0, humanLike=None, curveFunc=None, duration=None, durationRange=None: moves.append((x, y, duration)))
        self._patch('_SendMouseButtonClick', lambda down, up, holdTime=None: 2)
        auto.time.sleep = lambda seconds: None

        auto.Click(10, 20, waitTime=0, humanLike=True, duration=0.75)

        self.assertEqual(moves, [(10, 20, 0.75)])

    def test_control_send_keys_passes_duration_to_focus_click(self):
        clicks = []
        sent = []

        class FakeControl(auto.Control):
            def __init__(self):
                pass

            def Click(self, *args, **kwargs):
                clicks.append(kwargs)

            def SetFocus(self):
                raise AssertionError('human-like SendKeys should focus by click')

        self._patch('SendKeys', lambda text, interval=0.01, waitTime=auto.OPERATION_WAIT_TIME, charMode=True, debug=False, humanLike=None, intervalRange=None, errorRate=0.0: sent.append((text, humanLike)))

        FakeControl().SendKeys('abc', humanLike=True, duration=0.75)

        self.assertEqual(clicks[0]['duration'], 0.75)
        self.assertEqual(sent, [('abc', True)])

    def test_send_keys_human_like_uses_random_interval_range(self):
        sent_chars = []
        sleeps = []

        self._patch('SendUnicodeChar', lambda char, charMode=True: sent_chars.append(char) or 2)
        auto.time.sleep = lambda seconds: sleeps.append(seconds)
        auto.random.uniform = lambda left, right: (left + right) / 2

        auto.SendKeys('ab', waitTime=0, humanLike=True, intervalRange=(0.2, 0.4))

        self.assertEqual(sent_chars, ['a', 'b'])
        self.assertIn(0.30000000000000004, sleeps)

    def test_wheel_down_human_like_uses_random_interval_range(self):
        deltas = []
        sleeps = []

        self._patch('_SendMouseWheel', lambda delta: deltas.append(delta) or 1)
        auto.time.sleep = lambda seconds: sleeps.append(seconds)
        auto.random.uniform = lambda left, right: (left + right) / 2

        auto.WheelDown(wheelTimes=2, waitTime=0, humanLike=True, intervalRange=(0.2, 0.4))

        self.assertEqual(deltas, [-auto.WHEEL_DELTA, -auto.WHEEL_DELTA])
        self.assertIn(0.30000000000000004, sleeps)


if __name__ == '__main__':
    unittest.main()
