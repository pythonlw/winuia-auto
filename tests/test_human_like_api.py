import unittest
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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

    def _patch_random(self, name, value):
        original = getattr(auto.random, name)
        setattr(auto.random, name, value)
        self.addCleanup(setattr, auto.random, name, original)

    def test_minimum_jerk_easing_clamps_and_has_smooth_midpoint(self):
        self.assertEqual(auto._MinimumJerkEase(-0.25), 0.0)
        self.assertEqual(auto._MinimumJerkEase(1.25), 1.0)
        self.assertEqual(auto._MinimumJerkEase(0.0), 0.0)
        self.assertEqual(auto._MinimumJerkEase(1.0), 1.0)
        self.assertAlmostEqual(auto._MinimumJerkEase(0.5), 0.5)

    def test_default_human_like_move_uses_minimum_jerk_progress(self):
        curve_calls = []

        def curve_func(start_x, start_y, target_x, target_y, t):
            curve_calls.append(t)
            return start_x + (target_x - start_x) * t, start_y + (target_y - start_y) * t

        self._patch('GetCursorPos', lambda: (0, 0))
        self._patch('GetScreenSize', lambda: (1920, 1080))
        self._patch('SetCursorPos', lambda x, y: True)
        auto.time.sleep = lambda seconds: None

        auto.MoveTo(120, 0, waitTime=0, humanLike=True, curveFunc=curve_func, duration=0)

        self.assertAlmostEqual(curve_calls[0], auto._MinimumJerkEase(1 / 20))

    def test_human_mouse_control_points_bend_perpendicular_to_path(self):
        self._patch_random('uniform', lambda left, right: (left + right) / 2)
        self._patch_random('choice', lambda values: 1)

        control1_x, control1_y, control2_x, control2_y, perp_x, perp_y = auto._CreateHumanMouseControlPoints(0, 0, 100, 0)

        self.assertEqual((perp_x, perp_y), (0.0, 1.0))
        self.assertGreater(control1_x, 0)
        self.assertLess(control1_x, 100)
        self.assertGreater(control2_x, 0)
        self.assertLess(control2_x, 100)
        self.assertGreater(control1_y, 0)
        self.assertGreater(control2_y, 0)

    def test_human_mouse_tremor_is_continuous_and_tapered(self):
        middle = abs(auto._GetHumanMouseTremor(0.5, 0))
        edge = abs(auto._GetHumanMouseTremor(0.0, 0))

        self.assertGreater(middle, edge * 4)

    def test_human_like_default_duration_scales_with_distance(self):
        sleeps = []

        self._patch('GetCursorPos', lambda: (0, 0))
        self._patch('GetScreenSize', lambda: (1920, 1080))
        self._patch('SetCursorPos', lambda x, y: True)
        self._patch_random('uniform', lambda left, right: (left + right) / 2)
        self._patch_random('choice', lambda values: 1)
        self._patch_random('gauss', lambda mu, sigma: mu)
        auto.time.sleep = lambda seconds: sleeps.append(seconds)

        auto.MoveTo(120, 0, waitTime=0, humanLike=True)
        near_duration = sum(sleeps)
        sleeps.clear()

        auto.MoveTo(1200, 0, waitTime=0, humanLike=True)
        far_duration = sum(sleeps)

        self.assertGreater(far_duration, near_duration)

    def test_control_human_like_large_target_shortens_default_duration_range(self):
        moves = []

        class FakeRect:
            left = 0
            top = 0
            right = 200
            bottom = 200

            def width(self):
                return self.right - self.left

            def height(self):
                return self.bottom - self.top

        class FakeControl(auto.Control):
            def __init__(self):
                pass

            @property
            def BoundingRectangle(self):
                return FakeRect()

        self._patch('MoveTo', lambda x, y, moveSpeed=1, waitTime=0, humanLike=None, curveFunc=None, duration=None, durationRange=None: moves.append(durationRange))

        FakeControl().MoveCursorToInnerPos(humanLike=True, jitter=0)

        self.assertEqual(moves, [(0.13999999999999999, 0.84)])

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
        self._patch_random('uniform', lambda left, right: (left + right) / 2)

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
        self._patch_random('uniform', lambda left, right: (left + right) / 2)

        auto.SendKeys('ab', waitTime=0, humanLike=True, intervalRange=(0.2, 0.4))

        self.assertEqual(sent_chars, ['a', 'b'])
        self.assertIn(0.30000000000000004, sleeps)

    def test_wheel_down_human_like_uses_random_interval_range(self):
        deltas = []
        sleeps = []

        self._patch('_SendMouseWheel', lambda delta: deltas.append(delta) or 1)
        auto.time.sleep = lambda seconds: sleeps.append(seconds)
        self._patch_random('uniform', lambda left, right: (left + right) / 2)

        auto.WheelDown(wheelTimes=2, waitTime=0, humanLike=True, intervalRange=(0.2, 0.4))

        self.assertEqual(deltas, [-auto.WHEEL_DELTA, -auto.WHEEL_DELTA])
        self.assertIn(0.30000000000000004, sleeps)


if __name__ == '__main__':
    unittest.main()
