import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import winuia as auto


class EventsApiTest(unittest.TestCase):
    def test_common_event_ids_are_exported(self):
        self.assertEqual(auto.EventId.InvokeInvokedEvent, 20009)
        self.assertEqual(auto.EventId.WindowOpenedEvent, 20016)
        self.assertEqual(auto.EventId.WindowClosedEvent, 20017)

    def test_structure_change_type_is_exported(self):
        self.assertEqual(auto.StructureChangeType.ChildAdded, 0)
        self.assertEqual(auto.StructureChangeType.ChildRemoved, 1)

    def test_listen_focus_changed_registers_and_unregisters_with_context_manager(self):
        calls = []

        class FakeAutomation:
            def AddFocusChangedEventHandler(self, cacheRequest, handler):
                calls.append(('add_focus', cacheRequest, handler))

            def RemoveFocusChangedEventHandler(self, handler):
                calls.append(('remove_focus', handler))

        from winuia.events import EventHub

        hub = EventHub(automation=FakeAutomation(), autoPump=False)
        with hub.listen_focus_changed(lambda sender: None):
            self.assertEqual(calls[0][0], 'add_focus')
            self.assertEqual(len(hub._handlers), 1)

        self.assertEqual(calls[-1][0], 'remove_focus')
        self.assertEqual(len(hub._handlers), 0)

    def test_focus_handler_forwards_sender_and_swallows_user_exceptions(self):
        from winuia.events import _FocusChangedHandler

        seen = []
        _FocusChangedHandler(lambda sender: seen.append(sender)).HandleFocusChangedEvent('sender')
        self.assertEqual(seen, ['sender'])

        _FocusChangedHandler(lambda sender: (_ for _ in ()).throw(RuntimeError('boom'))).HandleFocusChangedEvent('sender')

    def test_focus_handler_declares_com_interface_when_available(self):
        from winuia.events import IUIAutomationFocusChangedEventHandler, _FocusChangedHandler

        if IUIAutomationFocusChangedEventHandler is None:
            self.skipTest('UIAutomation focus changed COM interface is unavailable')

        self.assertIn(IUIAutomationFocusChangedEventHandler, _FocusChangedHandler._com_interfaces_)

    def test_listen_automation_event_registers_and_unregisters(self):
        calls = []

        class FakeAutomation:
            def GetRootElement(self):
                return 'root'

            def AddAutomationEventHandler(self, eventId, element, scope, cacheRequest, handler):
                calls.append(('add_event', eventId, element, scope, cacheRequest, handler))

            def RemoveAutomationEventHandler(self, eventId, element, handler):
                calls.append(('remove_event', eventId, element, handler))

        from winuia.events import EventHub

        hub = EventHub(automation=FakeAutomation(), autoPump=False)
        with hub.listen_automation_event(auto.EventId.WindowOpenedEvent, lambda sender, event_id: None):
            self.assertEqual(calls[0][0], 'add_event')
            self.assertEqual(calls[0][1], auto.EventId.WindowOpenedEvent)

        self.assertEqual(calls[-1][0], 'remove_event')

    def test_wait_for_property_returns_when_predicate_matches_current_value(self):
        from winuia.events import WaitForProperty

        class FakeControl:
            def GetPropertyValue(self, propertyId):
                return 'ready'

        value = WaitForProperty(FakeControl(), auto.PropertyId.NameProperty, lambda current: current == 'ready', timeout=0.01)
        self.assertEqual(value, 'ready')

    def test_listen_property_changed_registers_property_ids(self):
        calls = []

        class FakeAutomation:
            def AddPropertyChangedEventHandler(self, element, scope, cacheRequest, handler, propertyArray):
                calls.append(('add_property', element, scope, cacheRequest, handler, list(propertyArray)))

            def RemovePropertyChangedEventHandler(self, element, handler):
                calls.append(('remove_property', element, handler))

        class FakeControl:
            Element = 'element'

        from winuia.events import EventHub

        hub = EventHub(automation=FakeAutomation(), autoPump=False)
        with hub.listen_property_changed(FakeControl(), [auto.PropertyId.NameProperty], lambda sender, pid, value: None):
            self.assertEqual(calls[0][0], 'add_property')
            self.assertEqual(calls[0][-1], [auto.PropertyId.NameProperty])

        self.assertEqual(calls[-1][0], 'remove_property')

    def test_top_level_exports_event_helpers(self):
        self.assertTrue(hasattr(auto, 'EventHub'))
        self.assertTrue(hasattr(auto, 'WaitForProperty'))


    def test_create_add_and_remove_focus_changed_event_handler(self):
        calls = []

        class FakeAutomation:
            def AddFocusChangedEventHandler(self, cacheRequest, handler):
                calls.append(('add_focus', cacheRequest, handler))

            def RemoveFocusChangedEventHandler(self, handler):
                calls.append(('remove_focus', handler))

        handler = auto.CreateFocusChangedEventHandler(lambda sender: None)
        self.assertIs(auto.AddFocusChangedEventHandler(handler, FakeAutomation()), handler)
        self.assertEqual(calls[0][0], 'add_focus')
        self.assertIs(calls[0][2], handler)

        self.assertTrue(auto.RemoveFocusChangedEventHandler(handler))
        self.assertEqual(calls[-1][0], 'remove_focus')
        self.assertIs(calls[-1][1], handler)

    def test_add_focus_changed_event_handler_uses_default_automation_client(self):
        calls = []

        class FakeAutomation:
            def AddFocusChangedEventHandler(self, cacheRequest, handler):
                calls.append((cacheRequest, handler))

            def RemoveFocusChangedEventHandler(self, handler):
                calls.append(('remove', handler))

        fakeClient = type('FakeClient', (), {'IUIAutomation': FakeAutomation()})()
        handler = auto.CreateFocusChangedEventHandler(lambda sender: None)
        with mock.patch('winuia.events._AutomationClient') as automationClient:
            automationClient.instance.return_value = fakeClient
            auto.AddFocusChangedEventHandler(handler)

        self.assertEqual(len(calls), 1)
        self.assertIs(calls[0][1], handler)
        auto.RemoveFocusChangedEventHandler(handler)


if __name__ == '__main__':
    unittest.main()
