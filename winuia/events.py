from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import threading
import time
from typing import Any, Callable, Dict, Optional

from .winuia import _AutomationClient

try:
    from comtypes import COMObject
    from comtypes.gen.UIAutomationClient import (
        IUIAutomationEventHandler,
        IUIAutomationFocusChangedEventHandler,
        IUIAutomationPropertyChangedEventHandler,
        IUIAutomationStructureChangedEventHandler,
    )
except Exception:
    COMObject = object
    IUIAutomationEventHandler = None
    IUIAutomationFocusChangedEventHandler = None
    IUIAutomationPropertyChangedEventHandler = None
    IUIAutomationStructureChangedEventHandler = None


@dataclass
class _EventRegistration:
    kind: str
    handler: Any
    remover: Callable[[Any], None]


class _StructureChangedHandler(COMObject):
    if IUIAutomationStructureChangedEventHandler is not None:
        _com_interfaces_ = [IUIAutomationStructureChangedEventHandler]

    def __init__(self, callback: Callable[[Any, int, Any], None]):
        super().__init__()
        self._callback = callback

    def HandleStructureChangedEvent(self, sender, changeType, runtimeId):
        try:
            self._callback(sender, int(changeType), runtimeId)
        except Exception:
            pass
            

class _FocusChangedHandler(COMObject):
    if IUIAutomationFocusChangedEventHandler is not None:
        _com_interfaces_ = [IUIAutomationFocusChangedEventHandler]

    def __init__(self, callback: Callable[[Any], None]):
        super().__init__()
        self._callback = callback

    def HandleFocusChangedEvent(self, sender):
        try:
            self._callback(sender)
        except Exception:
            pass


class _AutomationEventHandler(COMObject):
    if IUIAutomationEventHandler is not None:
        _com_interfaces_ = [IUIAutomationEventHandler]

    def __init__(self, callback: Callable[[Any, int], None]):
        super().__init__()
        self._callback = callback

    def HandleAutomationEvent(self, sender, eventId):
        try:
            self._callback(sender, int(eventId))
        except Exception:
            pass


class _PropertyChangedHandler(COMObject):
    if IUIAutomationPropertyChangedEventHandler is not None:
        _com_interfaces_ = [IUIAutomationPropertyChangedEventHandler]

    def __init__(self, callback: Callable[[Any, int, Any], None]):
        super().__init__()
        self._callback = callback

    def HandlePropertyChangedEvent(self, sender, propertyId, newValue):
        try:
            self._callback(sender, int(propertyId), newValue)
        except Exception:
            pass


_direct_focus_handlers: Dict[int, '_DirectFocusRegistration'] = {}
_direct_focus_lock = threading.RLock()


@dataclass
class _DirectFocusRegistration:
    automation: Any
    handler: Any
    hub: Optional['EventHub']


def CreateFocusChangedEventHandler(callback: Callable[[Any], None]) -> Any:
    """Create a reusable UI Automation focus-changed event handler."""
    if not callable(callback):
        raise TypeError('callback must be callable.')
    return _FocusChangedHandler(callback)


def AddFocusChangedEventHandler(handler: Any, automation: Any = None,
                                autoPump: bool = True) -> Any:
    """
    Register a focus-changed handler and retain it until explicitly removed.

    ``automation`` may be a custom IUIAutomation instance for testing or
    advanced scenarios. When omitted, the process-wide UI Automation client is
    used.
    """
    if handler is None or not hasattr(handler, 'HandleFocusChangedEvent'):
        raise TypeError('handler must be created by CreateFocusChangedEventHandler.')
    automation = automation or _AutomationClient.instance().IUIAutomation
    hub = EventHub(automation, autoPump=autoPump) if autoPump else None
    if hub is not None:
        hub.start()
    automation.AddFocusChangedEventHandler(None, handler)
    with _direct_focus_lock:
        _direct_focus_handlers[id(handler)] = _DirectFocusRegistration(
            automation=automation,
            handler=handler,
            hub=hub,
        )
    return handler


def RemoveFocusChangedEventHandler(handler: Any) -> bool:
    """Unregister a handler previously added by AddFocusChangedEventHandler."""
    with _direct_focus_lock:
        registration = _direct_focus_handlers.pop(id(handler), None)
    if registration is None:
        return False
    registration.automation.RemoveFocusChangedEventHandler(registration.handler)
    if registration.hub is not None:
        registration.hub.stop()
    return True


class EventHub:
    def __init__(self, automation: Any, autoPump: bool = True):
        self._automation = automation
        self._autoPump = autoPump
        self._lock = threading.RLock()
        self._handlers: Dict[str, _EventRegistration] = {}
        self._pumpThread = None
        self._stopEvent = threading.Event()

    def start(self) -> None:
        if not self._autoPump:
            return
        if self._pumpThread:
            return
        self._stopEvent.clear()
        self._pumpThread = threading.Thread(target=self._pump_loop, name='UIAEventPump', daemon=True)
        self._pumpThread.start()

    def stop(self) -> None:
        self._stopEvent.set()

    def _pump_loop(self) -> None:
        try:
            import pythoncom
        except Exception:
            return
        pythoncom.CoInitialize()
        try:
            while not self._stopEvent.is_set():
                pythoncom.PumpWaitingMessages()
                time.sleep(0.01)
        finally:
            pythoncom.CoUninitialize()

    def _remember(self, kind: str, handler: Any, remover: Callable[[Any], None]) -> str:
        token = '{}-{}'.format(kind, id(handler))
        with self._lock:
            self._handlers[token] = _EventRegistration(kind, handler, remover)
        return token

    def remove(self, token: str) -> bool:
        with self._lock:
            registration = self._handlers.pop(token, None)
        if not registration:
            return False
        registration.remover(registration.handler)
        return True

    def _element_from_control(self, control: Any = None):
        if control is None:
            return self._automation.GetRootElement()
        return getattr(control, 'Element', control)

    @contextmanager
    def listen_focus_changed(self, callback: Callable[[Any], None]):
        self.start()
        handler = _FocusChangedHandler(callback)
        self._automation.AddFocusChangedEventHandler(None, handler)
        token = self._remember('focus', handler, self._automation.RemoveFocusChangedEventHandler)
        try:
            yield token
        finally:
            self.remove(token)

    @contextmanager
    def listen_automation_event(self, eventId: int, callback: Callable[[Any, int], None],
                                control: Any = None, scope: int = 7):
        self.start()
        element = self._element_from_control(control)
        handler = _AutomationEventHandler(callback)
        self._automation.AddAutomationEventHandler(eventId, element, scope, None, handler)
        token = self._remember(
            'automation',
            handler,
            lambda currentHandler: self._automation.RemoveAutomationEventHandler(eventId, element, currentHandler),
        )
        try:
            yield token
        finally:
            self.remove(token)

    @contextmanager
    def listen_property_changed(self, control: Any, propertyIds, callback: Callable[[Any, int, Any], None],
                                scope: int = 1):
        self.start()
        element = self._element_from_control(control)
        props = list(propertyIds)
        handler = _PropertyChangedHandler(callback)
        self._automation.AddPropertyChangedEventHandler(element, scope, None, handler, props)
        token = self._remember(
            'property',
            handler,
            lambda currentHandler: self._automation.RemovePropertyChangedEventHandler(element, currentHandler),
        )
        try:
            yield token
        finally:
            self.remove(token)
    
    @contextmanager
    def listen_structure_changed(self, callback: Callable[[Any, int, Any], None],
                                 control: Any = None, scope: int = 7):
        """
        监听 UI 结构变化事件（节点新增 / 删除 / 重建）。
        changeType 常见值：
            0 = ChildAdded
            1 = ChildRemoved
            2 = ChildrenInvalidated
            3 = ChildrenBulkAdded
            4 = ChildrenBulkRemoved
            5 = ChildrenReordered
        """
        self.start()
        element = self._element_from_control(control)
        handler = _StructureChangedHandler(callback)
        self._automation.AddStructureChangedEventHandler(element, scope, None, handler)
        token = self._remember(
            'structure',
            handler,
            lambda currentHandler: self._automation.RemoveStructureChangedEventHandler(element, currentHandler),
        )
        try:
            yield token
        finally:
            self.remove(token)


def WaitForProperty(control: Any, propertyId: int, predicate: Callable[[Any], bool],
                    timeout: float = 10.0, hub: Optional[EventHub] = None) -> Any:
    try:
        current = control.GetPropertyValue(propertyId)
        if predicate(current):
            return current
    except Exception:
        pass

    if hub is None:
        raise RuntimeError('WaitForProperty requires an EventHub when the current value does not match.')

    done = threading.Event()
    result = {'value': None}

    def on_change(sender, changedPropertyId, newValue):
        if int(changedPropertyId) == int(propertyId) and predicate(newValue):
            result['value'] = newValue
            done.set()

    with hub.listen_property_changed(control, [propertyId], on_change):
        if not done.wait(timeout):
            raise TimeoutError('WaitForProperty timeout after {} seconds'.format(timeout))
    return result['value']
