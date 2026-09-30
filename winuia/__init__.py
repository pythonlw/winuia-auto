from __future__ import absolute_import

from .version import VERSION
from .winuia import *
from .non_uia_window import NonUIAWindow
from .events import (
    AddFocusChangedEventHandler,
    CreateFocusChangedEventHandler,
    EventHub,
    RemoveFocusChangedEventHandler,
    WaitForProperty,
)
from .browser import (
    Browser,
    BrowserPageState,
    BrowserProfile,
    CHROMIUM_PROFILE,
    FIREFOX_PROFILE,
    Chrome,
    Edge,
)

from .inspector import InspectElement
from .uia_xpath import UIXPath
from .advanced_patterns import *




