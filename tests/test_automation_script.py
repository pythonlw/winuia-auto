import importlib.util
import os
import sys
import unittest
from unittest import mock


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT_PATH = os.path.join(ROOT, 'scripts', 'automation.py')
SPEC = importlib.util.spec_from_file_location('automation_script', SCRIPT_PATH)
automation_script = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(automation_script)


class AutomationScriptTest(unittest.TestCase):
    def _run_main(self, args):
        with mock.patch.object(sys, 'argv', ['automation.py'] + args), \
                mock.patch.object(automation_script.auto.Logger, 'Write'), \
                mock.patch.object(automation_script.auto.Logger, 'Log'), \
                mock.patch.object(automation_script.auto.Logger, 'ColorfullyLog'), \
                mock.patch.object(automation_script.auto, 'GetCursorPos', return_value=(0, 0)):
            automation_script.main()

    def test_root_mode_uses_safe_top_level_controls_by_default(self):
        first = object()
        second = object()

        with mock.patch.object(
                automation_script.auto, 'GetTopLevelControls', return_value=[first, second],
                create=True,
        ) as get_top_level_controls, \
                mock.patch.object(automation_script.auto, 'GetRootControl') as get_root_control, \
                mock.patch.object(automation_script.auto, 'EnumAndLogControl') as enum_and_log:
            self._run_main(['-r', '-d', '1', '-t', '0'])

        get_top_level_controls.assert_called_once_with()
        get_root_control.assert_not_called()
        self.assertEqual(
            enum_and_log.call_args_list,
            [
                mock.call(first, 0, False, False, startDepth=1),
                mock.call(second, 0, False, False, startDepth=1),
            ],
        )

    def test_uia_root_flag_preserves_desktop_tree_enumeration(self):
        root = object()

        with mock.patch.object(automation_script.auto, 'GetTopLevelControls', create=True) as get_top_level_controls, \
                mock.patch.object(automation_script.auto, 'GetRootControl', return_value=root) as get_root_control, \
                mock.patch.object(automation_script.auto, 'EnumAndLogControl') as enum_and_log:
            self._run_main(['-r', '--uia-root', '-d', '1', '-t', '0'])

        get_top_level_controls.assert_not_called()
        get_root_control.assert_called_once_with()
        enum_and_log.assert_called_once_with(root, 1, False, False, startDepth=0)


if __name__ == '__main__':
    unittest.main()
