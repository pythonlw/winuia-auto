#!python3
# -*- coding: utf-8 -*-
import os
import sys
import time

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import uiautomation as auto
from uiautomation import uiautomation as auto_core


def main():
    hub = auto.EventHub(auto_core._AutomationClient.instance().IUIAutomation, autoPump=True)
    root = auto.GetRootControl()

    def on_focus(sender):
        control = auto.Control.CreateControlFromElement(sender)
        print('focus:', control.ControlTypeName, control.Name)

    def on_window_opened(sender, event_id):
        control = auto.Control.CreateControlFromElement(sender)
        print('window opened:', control.ControlTypeName, control.Name)

    with hub.listen_focus_changed(on_focus), \
            hub.listen_automation_event(auto.EventId.WindowOpenedEvent, on_window_opened, root):
        print('Listening focus changes and opened windows for 10 seconds...')
        print('Try opening Notepad, a file dialog, or switching between text boxes.')
        time.sleep(10)

    # In a real workflow, property events are useful after an async action:
    # auto.WaitForProperty(button, auto.PropertyId.IsEnabledProperty, bool, timeout=10, hub=hub)


if __name__ == '__main__':
    main()
