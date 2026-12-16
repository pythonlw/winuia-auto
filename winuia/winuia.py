#!python3
# -*- coding: utf-8 -*-
"""
winuia for Python 3.
Author: yinkaisheng
Source: https://github.com/yinkaisheng/Python-UIAutomation-for-Windows

This module is for UIAutomation on Windows(Windows XP with SP3, Windows Vista and Windows 7/8/8.1/10).
It supports UIAutomation for the applications which implmented IUIAutomation, such as MFC, Windows Form, WPF, Modern UI(Metro UI), Qt, Firefox and Chrome.
Run 'winuia -h' for help.

winuia is shared under the Apache Licene 2.0.
This means that the code can be freely copied and distributed, and costs nothing to use.
"""
import os
import sys
import time
import datetime
import json
import math
import random
import re
import shlex
import struct
import atexit
import threading
import tempfile
import ctypes
import ctypes.wintypes
import unicodedata
import comtypes  # need 'pip install comtypes'
import comtypes.client
from io import TextIOWrapper
from typing import (Any, Callable, Dict, Generator, List, Tuple, Optional, Union, Sequence) # need 'pip install typing' for Python3.4
from .enums import *
from .structures import *
from .inputs.core import *
from .inputs.core import _CreateInput, _VKtoSC
from .inputs.keyboard import *
from . import win32_api as _win32
from .client import ThreadSafeSingletonMixin, package_bin_path


METRO_WINDOW_CLASS_NAME = 'Windows.UI.Core.CoreWindow'  # for Windows 8 and 8.1
SEARCH_INTERVAL = 0.5  # search control interval seconds
MAX_MOVE_SECOND = 1  # simulate mouse move or drag max seconds
TIME_OUT_SECOND = 10
OPERATION_WAIT_TIME = 0.5
HUMAN_MOUSE_MOVE_SECONDS = (0.2, 1.2)
HUMAN_MOUSE_CLICK_DELAY_SECONDS = (0.05, 0.3)
HUMAN_MOUSE_HOLD_SECONDS = (0.04, 0.12)
HUMAN_MOUSE_POINT_JITTER = 3
HUMAN_KEY_INTERVAL_SECONDS = (0.05, 0.2)
HUMAN_KEY_PUNCT_INTERVAL_SECONDS = (0.2, 0.5)
HUMAN_SCROLL_INTERVAL_SECONDS = (0.1, 0.3)
MAX_PATH = 260
DEBUG_SEARCH_TIME = False
DEBUG_EXIST_DISAPPEAR = False
S_OK = 0
WHEEL_DELTA = 120
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MK_LBUTTON = 0x0001
SM_CXSCREEN = 0
SM_CYSCREEN = 1
PS_SOLID = 0
NULL_BRUSH = 5

IsPy38OrHigher = sys.version_info[:2] >= (3, 8)
IsNT6orHigher = os.sys.getwindowsversion().major >= 6
CurrentProcessIs64Bit = sys.maxsize > 0xFFFFFFFF
ProcessTime = time.perf_counter  # this returns nearly 0 when first call it if python version <= 3.6
ProcessTime()  # need to call it once if python version <= 3.6
TreeNode = Any


class _AutomationClient(ThreadSafeSingletonMixin):
    _instance = None

    @classmethod
    def instance(cls) -> '_AutomationClient':
        """Singleton instance (this prevents com creation on import)."""
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def __init__(self):
        tryCount = 3
        for retry in range(tryCount):
            try:
                self.UIAutomationCore = comtypes.client.GetModule("UIAutomationCore.dll")
                self.IUIAutomation = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=self.UIAutomationCore.IUIAutomation)
                self.ViewWalker = self.IUIAutomation.RawViewWalker
                #self.ViewWalker = self.IUIAutomation.ControlViewWalker
                break
            except Exception as ex:
                if retry + 1 == tryCount:
                    Logger.WriteLine('''
{}
Can not load UIAutomationCore.dll.
1, You may need to install Windows Update KB971513 if your OS is Windows XP, see https://github.com/yinkaisheng/WindowsUpdateKB971513ForIUIAutomation
2, You need to use an UIAutomationInitializerInThread object if use winuia in a thread, see demos/winuia_in_thread.py'''.format(ex), ConsoleColor.Yellow)
                    raise ex


class _DllClient(ThreadSafeSingletonMixin):
    _instance = None

    @classmethod
    def instance(cls) -> '_DllClient':
        """Singleton instance (this prevents com creation on import)."""
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def __init__(self):
        binPath = package_bin_path(__file__)
        os.environ["PATH"] = str(binPath) + os.pathsep + os.environ["PATH"]
        load = False
        if IsPy38OrHigher and IsNT6orHigher:
            os.add_dll_directory(str(binPath))
        if CurrentProcessIs64Bit:
            try:
                self.dll = ctypes.cdll.UIAutomationClient_VC140_X64
                load = True
            except Exception as ex:
                print(ex)
        else:
            try:
                self.dll = ctypes.cdll.UIAutomationClient_VC140_X86
                load = True
            except Exception as ex:
                print(ex)
        if load:
            self.dll.BitmapCreate.restype = ctypes.c_size_t
            self.dll.BitmapGetWidthAndHeight.restype = ctypes.c_uint64
            self.dll.BitmapFromWindow.restype = ctypes.c_size_t
            self.dll.BitmapFromHBITMAP.restype = ctypes.c_size_t
            self.dll.BitmapToHBITMAP.restype = ctypes.c_size_t
            self.dll.BitmapFromFile.restype = ctypes.c_size_t
            self.dll.BitmapFromBytes.restype = ctypes.c_size_t
            self.dll.BitmapResize.restype = ctypes.c_size_t
            self.dll.BitmapRotate.restype = ctypes.c_size_t
            self.dll.BitmapGetPixel.restype = ctypes.c_uint32
            self.dll.Initialize()
        else:
            self.dll = None
            Logger.WriteLine('Can not load dll.\nFunctionalities related to Bitmap are not available.\nYou may need to install Microsoft Visual C++ 2015 Redistributable Package.', ConsoleColor.Yellow)

    def __del__(self):
        if self.dll:
            self.dll.Uninitialize()


# set Windows dll restype
_user32 = ctypes.windll.user32
_EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.wintypes.BOOL,ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
_GW_OWNER = 4

ctypes.windll.user32.GetAncestor.restype = ctypes.c_void_p
ctypes.windll.user32.GetClipboardData.restype = ctypes.c_void_p
ctypes.windll.user32.GetDC.restype = ctypes.c_void_p
ctypes.windll.user32.GetForegroundWindow.restype = ctypes.c_void_p
ctypes.windll.user32.GetWindowDC.restype = ctypes.c_void_p
ctypes.windll.user32.GetWindowLongW.restype = ctypes.wintypes.LONG
ctypes.windll.user32.OpenDesktopW.restype = ctypes.c_void_p
ctypes.windll.user32.SendMessageW.restype = ctypes.wintypes.LONG
ctypes.windll.user32.WindowFromPoint.restype = ctypes.c_void_p
ctypes.windll.gdi32.CreateBitmap.restype = ctypes.c_void_p
ctypes.windll.gdi32.CreateCompatibleBitmap.restype = ctypes.c_void_p
ctypes.windll.gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
ctypes.windll.gdi32.CreatePen.restype = ctypes.c_void_p
ctypes.windll.gdi32.GetStockObject.restype = ctypes.c_void_p
ctypes.windll.gdi32.SelectObject.restype = ctypes.c_void_p
ctypes.windll.kernel32.GetConsoleWindow.restype = ctypes.c_void_p
ctypes.windll.kernel32.GetStdHandle.restype = ctypes.c_void_p
ctypes.windll.kernel32.GlobalAlloc.restype = ctypes.c_void_p
ctypes.windll.kernel32.GlobalLock.restype = ctypes.c_void_p
ctypes.windll.kernel32.OpenProcess.restype = ctypes.c_void_p
ctypes.windll.ntdll.NtQueryInformationProcess.restype = ctypes.c_uint32




ControlTypeNames = {
    ControlType.AppBarControl: 'AppBarControl',
    ControlType.ButtonControl: 'ButtonControl',
    ControlType.CalendarControl: 'CalendarControl',
    ControlType.CheckBoxControl: 'CheckBoxControl',
    ControlType.ComboBoxControl: 'ComboBoxControl',
    ControlType.CustomControl: 'CustomControl',
    ControlType.DataGridControl: 'DataGridControl',
    ControlType.DataItemControl: 'DataItemControl',
    ControlType.DocumentControl: 'DocumentControl',
    ControlType.EditControl: 'EditControl',
    ControlType.GroupControl: 'GroupControl',
    ControlType.HeaderControl: 'HeaderControl',
    ControlType.HeaderItemControl: 'HeaderItemControl',
    ControlType.HyperlinkControl: 'HyperlinkControl',
    ControlType.ImageControl: 'ImageControl',
    ControlType.ListControl: 'ListControl',
    ControlType.ListItemControl: 'ListItemControl',
    ControlType.MenuBarControl: 'MenuBarControl',
    ControlType.MenuControl: 'MenuControl',
    ControlType.MenuItemControl: 'MenuItemControl',
    ControlType.PaneControl: 'PaneControl',
    ControlType.ProgressBarControl: 'ProgressBarControl',
    ControlType.RadioButtonControl: 'RadioButtonControl',
    ControlType.ScrollBarControl: 'ScrollBarControl',
    ControlType.SemanticZoomControl: 'SemanticZoomControl',
    ControlType.SeparatorControl: 'SeparatorControl',
    ControlType.SliderControl: 'SliderControl',
    ControlType.SpinnerControl: 'SpinnerControl',
    ControlType.SplitButtonControl: 'SplitButtonControl',
    ControlType.StatusBarControl: 'StatusBarControl',
    ControlType.TabControl: 'TabControl',
    ControlType.TabItemControl: 'TabItemControl',
    ControlType.TableControl: 'TableControl',
    ControlType.TextControl: 'TextControl',
    ControlType.ThumbControl: 'ThumbControl',
    ControlType.TitleBarControl: 'TitleBarControl',
    ControlType.ToolBarControl: 'ToolBarControl',
    ControlType.ToolTipControl: 'ToolTipControl',
    ControlType.TreeControl: 'TreeControl',
    ControlType.TreeItemControl: 'TreeItemControl',
    ControlType.WindowControl: 'WindowControl',
}




PatternIdNames = {
    PatternId.AnnotationPattern: 'AnnotationPattern',
    PatternId.CustomNavigationPattern: 'CustomNavigationPattern',
    PatternId.DockPattern: 'DockPattern',
    PatternId.DragPattern: 'DragPattern',
    PatternId.DropTargetPattern: 'DropTargetPattern',
    PatternId.ExpandCollapsePattern: 'ExpandCollapsePattern',
    PatternId.GridItemPattern: 'GridItemPattern',
    PatternId.GridPattern: 'GridPattern',
    PatternId.InvokePattern: 'InvokePattern',
    PatternId.ItemContainerPattern: 'ItemContainerPattern',
    PatternId.LegacyIAccessiblePattern: 'LegacyIAccessiblePattern',
    PatternId.MultipleViewPattern: 'MultipleViewPattern',
    PatternId.ObjectModelPattern: 'ObjectModelPattern',
    PatternId.RangeValuePattern: 'RangeValuePattern',
    PatternId.ScrollItemPattern: 'ScrollItemPattern',
    PatternId.ScrollPattern: 'ScrollPattern',
    PatternId.SelectionItemPattern: 'SelectionItemPattern',
    PatternId.SelectionPattern: 'SelectionPattern',
    PatternId.SpreadsheetItemPattern: 'SpreadsheetItemPattern',
    PatternId.SpreadsheetPattern: 'SpreadsheetPattern',
    PatternId.StylesPattern: 'StylesPattern',
    PatternId.SynchronizedInputPattern: 'SynchronizedInputPattern',
    PatternId.TableItemPattern: 'TableItemPattern',
    PatternId.TablePattern: 'TablePattern',
    PatternId.TextChildPattern: 'TextChildPattern',
    PatternId.TextEditPattern: 'TextEditPattern',
    PatternId.TextPattern: 'TextPattern',
    PatternId.TextPattern2: 'TextPattern2',
    PatternId.TogglePattern: 'TogglePattern',
    PatternId.TransformPattern: 'TransformPattern',
    PatternId.TransformPattern2: 'TransformPattern2',
    PatternId.ValuePattern: 'ValuePattern',
    PatternId.VirtualizedItemPattern: 'VirtualizedItemPattern',
    PatternId.WindowPattern: 'WindowPattern',
}




PropertyIdNames = {
    PropertyId.AcceleratorKeyProperty: 'AcceleratorKeyProperty',
    PropertyId.AccessKeyProperty: 'AccessKeyProperty',
    PropertyId.AnnotationAnnotationTypeIdProperty: 'AnnotationAnnotationTypeIdProperty',
    PropertyId.AnnotationAnnotationTypeNameProperty: 'AnnotationAnnotationTypeNameProperty',
    PropertyId.AnnotationAuthorProperty: 'AnnotationAuthorProperty',
    PropertyId.AnnotationDateTimeProperty: 'AnnotationDateTimeProperty',
    PropertyId.AnnotationObjectsProperty: 'AnnotationObjectsProperty',
    PropertyId.AnnotationTargetProperty: 'AnnotationTargetProperty',
    PropertyId.AnnotationTypesProperty: 'AnnotationTypesProperty',
    PropertyId.AriaPropertiesProperty: 'AriaPropertiesProperty',
    PropertyId.AriaRoleProperty: 'AriaRoleProperty',
    PropertyId.AutomationIdProperty: 'AutomationIdProperty',
    PropertyId.BoundingRectangleProperty: 'BoundingRectangleProperty',
    PropertyId.CenterPointProperty: 'CenterPointProperty',
    PropertyId.ClassNameProperty: 'ClassNameProperty',
    PropertyId.ClickablePointProperty: 'ClickablePointProperty',
    PropertyId.ControlTypeProperty: 'ControlTypeProperty',
    PropertyId.ControllerForProperty: 'ControllerForProperty',
    PropertyId.CultureProperty: 'CultureProperty',
    PropertyId.DescribedByProperty: 'DescribedByProperty',
    PropertyId.DockDockPositionProperty: 'DockDockPositionProperty',
    PropertyId.DragDropEffectProperty: 'DragDropEffectProperty',
    PropertyId.DragDropEffectsProperty: 'DragDropEffectsProperty',
    PropertyId.DragGrabbedItemsProperty: 'DragGrabbedItemsProperty',
    PropertyId.DragIsGrabbedProperty: 'DragIsGrabbedProperty',
    PropertyId.DropTargetDropTargetEffectProperty: 'DropTargetDropTargetEffectProperty',
    PropertyId.DropTargetDropTargetEffectsProperty: 'DropTargetDropTargetEffectsProperty',
    PropertyId.ExpandCollapseExpandCollapseStateProperty: 'ExpandCollapseExpandCollapseStateProperty',
    PropertyId.FillColorProperty: 'FillColorProperty',
    PropertyId.FillTypeProperty: 'FillTypeProperty',
    PropertyId.FlowsFromProperty: 'FlowsFromProperty',
    PropertyId.FlowsToProperty: 'FlowsToProperty',
    PropertyId.FrameworkIdProperty: 'FrameworkIdProperty',
    PropertyId.FullDescriptionProperty: 'FullDescriptionProperty',
    PropertyId.GridColumnCountProperty: 'GridColumnCountProperty',
    PropertyId.GridItemColumnProperty: 'GridItemColumnProperty',
    PropertyId.GridItemColumnSpanProperty: 'GridItemColumnSpanProperty',
    PropertyId.GridItemContainingGridProperty: 'GridItemContainingGridProperty',
    PropertyId.GridItemRowProperty: 'GridItemRowProperty',
    PropertyId.GridItemRowSpanProperty: 'GridItemRowSpanProperty',
    PropertyId.GridRowCountProperty: 'GridRowCountProperty',
    PropertyId.HasKeyboardFocusProperty: 'HasKeyboardFocusProperty',
    PropertyId.HelpTextProperty: 'HelpTextProperty',
    PropertyId.IsAnnotationPatternAvailableProperty: 'IsAnnotationPatternAvailableProperty',
    PropertyId.IsContentElementProperty: 'IsContentElementProperty',
    PropertyId.IsControlElementProperty: 'IsControlElementProperty',
    PropertyId.IsCustomNavigationPatternAvailableProperty: 'IsCustomNavigationPatternAvailableProperty',
    PropertyId.IsDataValidForFormProperty: 'IsDataValidForFormProperty',
    PropertyId.IsDockPatternAvailableProperty: 'IsDockPatternAvailableProperty',
    PropertyId.IsDragPatternAvailableProperty: 'IsDragPatternAvailableProperty',
    PropertyId.IsDropTargetPatternAvailableProperty: 'IsDropTargetPatternAvailableProperty',
    PropertyId.IsEnabledProperty: 'IsEnabledProperty',
    PropertyId.IsExpandCollapsePatternAvailableProperty: 'IsExpandCollapsePatternAvailableProperty',
    PropertyId.IsGridItemPatternAvailableProperty: 'IsGridItemPatternAvailableProperty',
    PropertyId.IsGridPatternAvailableProperty: 'IsGridPatternAvailableProperty',
    PropertyId.IsInvokePatternAvailableProperty: 'IsInvokePatternAvailableProperty',
    PropertyId.IsItemContainerPatternAvailableProperty: 'IsItemContainerPatternAvailableProperty',
    PropertyId.IsKeyboardFocusableProperty: 'IsKeyboardFocusableProperty',
    PropertyId.IsLegacyIAccessiblePatternAvailableProperty: 'IsLegacyIAccessiblePatternAvailableProperty',
    PropertyId.IsMultipleViewPatternAvailableProperty: 'IsMultipleViewPatternAvailableProperty',
    PropertyId.IsObjectModelPatternAvailableProperty: 'IsObjectModelPatternAvailableProperty',
    PropertyId.IsOffscreenProperty: 'IsOffscreenProperty',
    PropertyId.IsPasswordProperty: 'IsPasswordProperty',
    PropertyId.IsPeripheralProperty: 'IsPeripheralProperty',
    PropertyId.IsRangeValuePatternAvailableProperty: 'IsRangeValuePatternAvailableProperty',
    PropertyId.IsRequiredForFormProperty: 'IsRequiredForFormProperty',
    PropertyId.IsScrollItemPatternAvailableProperty: 'IsScrollItemPatternAvailableProperty',
    PropertyId.IsScrollPatternAvailableProperty: 'IsScrollPatternAvailableProperty',
    PropertyId.IsSelectionItemPatternAvailableProperty: 'IsSelectionItemPatternAvailableProperty',
    PropertyId.IsSelectionPattern2AvailableProperty: 'IsSelectionPattern2AvailableProperty',
    PropertyId.IsSelectionPatternAvailableProperty: 'IsSelectionPatternAvailableProperty',
    PropertyId.IsSpreadsheetItemPatternAvailableProperty: 'IsSpreadsheetItemPatternAvailableProperty',
    PropertyId.IsSpreadsheetPatternAvailableProperty: 'IsSpreadsheetPatternAvailableProperty',
    PropertyId.IsStylesPatternAvailableProperty: 'IsStylesPatternAvailableProperty',
    PropertyId.IsSynchronizedInputPatternAvailableProperty: 'IsSynchronizedInputPatternAvailableProperty',
    PropertyId.IsTableItemPatternAvailableProperty: 'IsTableItemPatternAvailableProperty',
    PropertyId.IsTablePatternAvailableProperty: 'IsTablePatternAvailableProperty',
    PropertyId.IsTextChildPatternAvailableProperty: 'IsTextChildPatternAvailableProperty',
    PropertyId.IsTextEditPatternAvailableProperty: 'IsTextEditPatternAvailableProperty',
    PropertyId.IsTextPattern2AvailableProperty: 'IsTextPattern2AvailableProperty',
    PropertyId.IsTextPatternAvailableProperty: 'IsTextPatternAvailableProperty',
    PropertyId.IsTogglePatternAvailableProperty: 'IsTogglePatternAvailableProperty',
    PropertyId.IsTransformPattern2AvailableProperty: 'IsTransformPattern2AvailableProperty',
    PropertyId.IsTransformPatternAvailableProperty: 'IsTransformPatternAvailableProperty',
    PropertyId.IsValuePatternAvailableProperty: 'IsValuePatternAvailableProperty',
    PropertyId.IsVirtualizedItemPatternAvailableProperty: 'IsVirtualizedItemPatternAvailableProperty',
    PropertyId.IsWindowPatternAvailableProperty: 'IsWindowPatternAvailableProperty',
    PropertyId.ItemStatusProperty: 'ItemStatusProperty',
    PropertyId.ItemTypeProperty: 'ItemTypeProperty',
    PropertyId.LabeledByProperty: 'LabeledByProperty',
    PropertyId.LandmarkTypeProperty: 'LandmarkTypeProperty',
    PropertyId.LegacyIAccessibleChildIdProperty: 'LegacyIAccessibleChildIdProperty',
    PropertyId.LegacyIAccessibleDefaultActionProperty: 'LegacyIAccessibleDefaultActionProperty',
    PropertyId.LegacyIAccessibleDescriptionProperty: 'LegacyIAccessibleDescriptionProperty',
    PropertyId.LegacyIAccessibleHelpProperty: 'LegacyIAccessibleHelpProperty',
    PropertyId.LegacyIAccessibleKeyboardShortcutProperty: 'LegacyIAccessibleKeyboardShortcutProperty',
    PropertyId.LegacyIAccessibleNameProperty: 'LegacyIAccessibleNameProperty',
    PropertyId.LegacyIAccessibleRoleProperty: 'LegacyIAccessibleRoleProperty',
    PropertyId.LegacyIAccessibleSelectionProperty: 'LegacyIAccessibleSelectionProperty',
    PropertyId.LegacyIAccessibleStateProperty: 'LegacyIAccessibleStateProperty',
    PropertyId.LegacyIAccessibleValueProperty: 'LegacyIAccessibleValueProperty',
    PropertyId.LevelProperty: 'LevelProperty',
    PropertyId.LiveSettingProperty: 'LiveSettingProperty',
    PropertyId.LocalizedControlTypeProperty: 'LocalizedControlTypeProperty',
    PropertyId.LocalizedLandmarkTypeProperty: 'LocalizedLandmarkTypeProperty',
    PropertyId.MultipleViewCurrentViewProperty: 'MultipleViewCurrentViewProperty',
    PropertyId.MultipleViewSupportedViewsProperty: 'MultipleViewSupportedViewsProperty',
    PropertyId.NameProperty: 'NameProperty',
    PropertyId.NativeWindowHandleProperty: 'NativeWindowHandleProperty',
    PropertyId.OptimizeForVisualContentProperty: 'OptimizeForVisualContentProperty',
    PropertyId.OrientationProperty: 'OrientationProperty',
    PropertyId.OutlineColorProperty: 'OutlineColorProperty',
    PropertyId.OutlineThicknessProperty: 'OutlineThicknessProperty',
    PropertyId.PositionInSetProperty: 'PositionInSetProperty',
    PropertyId.ProcessIdProperty: 'ProcessIdProperty',
    PropertyId.ProviderDescriptionProperty: 'ProviderDescriptionProperty',
    PropertyId.RangeValueIsReadOnlyProperty: 'RangeValueIsReadOnlyProperty',
    PropertyId.RangeValueLargeChangeProperty: 'RangeValueLargeChangeProperty',
    PropertyId.RangeValueMaximumProperty: 'RangeValueMaximumProperty',
    PropertyId.RangeValueMinimumProperty: 'RangeValueMinimumProperty',
    PropertyId.RangeValueSmallChangeProperty: 'RangeValueSmallChangeProperty',
    PropertyId.RangeValueValueProperty: 'RangeValueValueProperty',
    PropertyId.RotationProperty: 'RotationProperty',
    PropertyId.RuntimeIdProperty: 'RuntimeIdProperty',
    PropertyId.ScrollHorizontalScrollPercentProperty: 'ScrollHorizontalScrollPercentProperty',
    PropertyId.ScrollHorizontalViewSizeProperty: 'ScrollHorizontalViewSizeProperty',
    PropertyId.ScrollHorizontallyScrollableProperty: 'ScrollHorizontallyScrollableProperty',
    PropertyId.ScrollVerticalScrollPercentProperty: 'ScrollVerticalScrollPercentProperty',
    PropertyId.ScrollVerticalViewSizeProperty: 'ScrollVerticalViewSizeProperty',
    PropertyId.ScrollVerticallyScrollableProperty: 'ScrollVerticallyScrollableProperty',
    PropertyId.Selection2CurrentSelectedItemProperty: 'Selection2CurrentSelectedItemProperty',
    PropertyId.Selection2FirstSelectedItemProperty: 'Selection2FirstSelectedItemProperty',
    PropertyId.Selection2ItemCountProperty: 'Selection2ItemCountProperty',
    PropertyId.Selection2LastSelectedItemProperty: 'Selection2LastSelectedItemProperty',
    PropertyId.SelectionCanSelectMultipleProperty: 'SelectionCanSelectMultipleProperty',
    PropertyId.SelectionIsSelectionRequiredProperty: 'SelectionIsSelectionRequiredProperty',
    PropertyId.SelectionItemIsSelectedProperty: 'SelectionItemIsSelectedProperty',
    PropertyId.SelectionItemSelectionContainerProperty: 'SelectionItemSelectionContainerProperty',
    PropertyId.SelectionSelectionProperty: 'SelectionSelectionProperty',
    PropertyId.SizeOfSetProperty: 'SizeOfSetProperty',
    PropertyId.SizeProperty: 'SizeProperty',
    PropertyId.SpreadsheetItemAnnotationObjectsProperty: 'SpreadsheetItemAnnotationObjectsProperty',
    PropertyId.SpreadsheetItemAnnotationTypesProperty: 'SpreadsheetItemAnnotationTypesProperty',
    PropertyId.SpreadsheetItemFormulaProperty: 'SpreadsheetItemFormulaProperty',
    PropertyId.StylesExtendedPropertiesProperty: 'StylesExtendedPropertiesProperty',
    PropertyId.StylesFillColorProperty: 'StylesFillColorProperty',
    PropertyId.StylesFillPatternColorProperty: 'StylesFillPatternColorProperty',
    PropertyId.StylesFillPatternStyleProperty: 'StylesFillPatternStyleProperty',
    PropertyId.StylesShapeProperty: 'StylesShapeProperty',
    PropertyId.StylesStyleIdProperty: 'StylesStyleIdProperty',
    PropertyId.StylesStyleNameProperty: 'StylesStyleNameProperty',
    PropertyId.TableColumnHeadersProperty: 'TableColumnHeadersProperty',
    PropertyId.TableItemColumnHeaderItemsProperty: 'TableItemColumnHeaderItemsProperty',
    PropertyId.TableItemRowHeaderItemsProperty: 'TableItemRowHeaderItemsProperty',
    PropertyId.TableRowHeadersProperty: 'TableRowHeadersProperty',
    PropertyId.TableRowOrColumnMajorProperty: 'TableRowOrColumnMajorProperty',
    PropertyId.ToggleToggleStateProperty: 'ToggleToggleStateProperty',
    PropertyId.Transform2CanZoomProperty: 'Transform2CanZoomProperty',
    PropertyId.Transform2ZoomLevelProperty: 'Transform2ZoomLevelProperty',
    PropertyId.Transform2ZoomMaximumProperty: 'Transform2ZoomMaximumProperty',
    PropertyId.Transform2ZoomMinimumProperty: 'Transform2ZoomMinimumProperty',
    PropertyId.TransformCanMoveProperty: 'TransformCanMoveProperty',
    PropertyId.TransformCanResizeProperty: 'TransformCanResizeProperty',
    PropertyId.TransformCanRotateProperty: 'TransformCanRotateProperty',
    PropertyId.ValueIsReadOnlyProperty: 'ValueIsReadOnlyProperty',
    PropertyId.ValueValueProperty: 'ValueValueProperty',
    PropertyId.VisualEffectsProperty: 'VisualEffectsProperty',
    PropertyId.WindowCanMaximizeProperty: 'WindowCanMaximizeProperty',
    PropertyId.WindowCanMinimizeProperty: 'WindowCanMinimizeProperty',
    PropertyId.WindowIsModalProperty: 'WindowIsModalProperty',
    PropertyId.WindowIsTopmostProperty: 'WindowIsTopmostProperty',
    PropertyId.WindowWindowInteractionStateProperty: 'WindowWindowInteractionStateProperty',
    PropertyId.WindowWindowVisualStateProperty: 'WindowWindowVisualStateProperty',
}


class AccessibleRole:
    """
    AccessibleRole from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/dotnet/api/system.windows.forms.accessiblerole?view=netframework-4.8
    """
    TitleBar = 0x1
    MenuBar = 0x2
    ScrollBar = 0x3
    Grip = 0x4
    Sound = 0x5
    Cursor = 0x6
    Caret = 0x7
    Alert = 0x8
    Window = 0x9
    Client = 0xa
    MenuPopup = 0xb
    MenuItem = 0xc
    ToolTip = 0xd
    Application = 0xe
    Document = 0xf
    Pane = 0x10
    Chart = 0x11
    Dialog = 0x12
    Border = 0x13
    Grouping = 0x14
    Separator = 0x15
    Toolbar = 0x16
    StatusBar = 0x17
    Table = 0x18
    ColumnHeader = 0x19
    RowHeader = 0x1a
    Column = 0x1b
    Row = 0x1c
    Cell = 0x1d
    Link = 0x1e
    HelpBalloon = 0x1f
    Character = 0x20
    List = 0x21
    ListItem = 0x22
    Outline = 0x23
    OutlineItem = 0x24
    PageTab = 0x25
    PropertyPage = 0x26
    Indicator = 0x27
    Graphic = 0x28
    StaticText = 0x29
    Text = 0x2a
    PushButton = 0x2b
    CheckButton = 0x2c
    RadioButton = 0x2d
    ComboBox = 0x2e
    DropList = 0x2f
    ProgressBar = 0x30
    Dial = 0x31
    HotkeyField = 0x32
    Slider = 0x33
    SpinButton = 0x34
    Diagram = 0x35
    Animation = 0x36
    Equation = 0x37
    ButtonDropDown = 0x38
    ButtonMenu = 0x39
    ButtonDropDownGrid = 0x3a
    WhiteSpace = 0x3b
    PageTabList = 0x3c
    Clock = 0x3d
    SplitButton = 0x3e
    IpAddress = 0x3f
    OutlineButton = 0x40


class AccessibleState():
    """
    AccessibleState from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/dotnet/api/system.windows.forms.accessiblestates?view=netframework-4.8
    """
    Normal = 0
    Unavailable = 0x1
    Selected = 0x2
    Focused = 0x4
    Pressed = 0x8
    Checked = 0x10
    Mixed = 0x20
    Indeterminate = 0x20
    ReadOnly = 0x40
    HotTracked = 0x80
    Default = 0x100
    Expanded = 0x200
    Collapsed = 0x400
    Busy = 0x800
    Floating = 0x1000
    Marqueed = 0x2000
    Animated = 0x4000
    Invisible = 0x8000
    Offscreen = 0x10000
    Sizeable = 0x20000
    Moveable = 0x40000
    SelfVoicing = 0x80000
    Focusable = 0x100000
    Selectable = 0x200000
    Linked = 0x400000
    Traversed = 0x800000
    MultiSelectable = 0x1000000
    ExtSelectable = 0x2000000
    AlertLow = 0x4000000
    AlertMedium = 0x8000000
    AlertHigh = 0x10000000
    Protected = 0x20000000
    Valid = 0x7fffffff
    HasPopup = 0x40000000


class AccessibleSelection:
    """
    AccessibleSelection from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/dotnet/api/system.windows.forms.accessibleselection?view=netframework-4.8
    """
    None_ = 0
    TakeFocus = 0x1
    TakeSelection = 0x2
    ExtendSelection = 0x4
    AddSelection = 0x8
    RemoveSelection = 0x10


class AnnotationType:
    """
    AnnotationType from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/windows/win32/winauto/uiauto-annotation-type-identifiers
    """
    AdvancedProofingIssue = 60020
    Author = 60019
    CircularReferenceError = 60022
    Comment = 60003
    ConflictingChange = 60018
    DataValidationError = 60021
    DeletionChange = 60012
    EditingLockedChange = 60016
    Endnote = 60009
    ExternalChange = 60017
    Footer = 60007
    Footnote = 60010
    FormatChange = 60014
    FormulaError = 60004
    GrammarError = 60002
    Header = 60006
    Highlighted = 60008
    InsertionChange = 60011
    Mathematics = 60023
    MoveChange = 60013
    SpellingError = 60001
    TrackChanges = 60005
    Unknown = 60000
    UnsyncedChange = 60015


class NavigateDirection:
    """
    NavigateDirection from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationcore/ne-uiautomationcore-navigatedirection
    """
    Parent = 0
    NextSibling = 1
    PreviousSibling = 2
    FirstChild = 3
    LastChild = 4


class DockPosition:
    """
    DockPosition from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationcore/ne-uiautomationcore-dockposition
    """
    Top = 0
    Left = 1
    Bottom = 2
    Right = 3
    Fill = 4
    None_ = 5


class ScrollAmount:
    """
    ScrollAmount from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationcore/ne-uiautomationcore-scrollamount
    """
    LargeDecrement = 0
    SmallDecrement = 1
    NoAmount = 2
    LargeIncrement = 3
    SmallIncrement = 4


class StyleId:
    """
    StyleId from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/windows/win32/winauto/uiauto-style-identifiers
    """
    Custom = 70000
    Heading1 = 70001
    Heading2 = 70002
    Heading3 = 70003
    Heading4 = 70004
    Heading5 = 70005
    Heading6 = 70006
    Heading7 = 70007
    Heading8 = 70008
    Heading9 = 70009
    Title = 70010
    Subtitle = 70011
    Normal = 70012
    Emphasis = 70013
    Quote = 70014
    BulletedList = 70015
    NumberedList = 70016


class RowOrColumnMajor:
    """
    RowOrColumnMajor from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationcore/ne-uiautomationcore-roworcolumnmajor
    """
    RowMajor = 0
    ColumnMajor = 1
    Indeterminate = 2


class ExpandCollapseState:
    """
    ExpandCollapseState from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationcore/ne-uiautomationcore-expandcollapsestate
    """
    Collapsed = 0
    Expanded = 1
    PartiallyExpanded = 2
    LeafNode = 3


class OrientationType:
    """
    OrientationType from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationcore/ne-uiautomationcore-orientationtype
    """
    None_ = 0
    Horizontal = 1
    Vertical = 2


class ToggleState:
    """
    ToggleState from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationcore/ne-uiautomationcore-togglestate
    """
    Off = 0
    On = 1
    Indeterminate = 2


class TextPatternRangeEndpoint:
    """
    TextPatternRangeEndpoint from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationcore/ne-uiautomationcore-textpatternrangeendpoint
    """
    Start = 0
    End = 1


class TextAttributeId:
    """
    TextAttributeId from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/windows/win32/winauto/uiauto-textattribute-ids
    """
    AfterParagraphSpacingAttribute = 40042
    AnimationStyleAttribute = 40000
    AnnotationObjectsAttribute = 40032
    AnnotationTypesAttribute = 40031
    BackgroundColorAttribute = 40001
    BeforeParagraphSpacingAttribute = 40041
    BulletStyleAttribute = 40002
    CapStyleAttribute = 40003
    CaretBidiModeAttribute = 40039
    CaretPositionAttribute = 40038
    CultureAttribute = 40004
    FontNameAttribute = 40005
    FontSizeAttribute = 40006
    FontWeightAttribute = 40007
    ForegroundColorAttribute = 40008
    HorizontalTextAlignmentAttribute = 40009
    IndentationFirstLineAttribute = 40010
    IndentationLeadingAttribute = 40011
    IndentationTrailingAttribute = 40012
    IsActiveAttribute = 40036
    IsHiddenAttribute = 40013
    IsItalicAttribute = 40014
    IsReadOnlyAttribute = 40015
    IsSubscriptAttribute = 40016
    IsSuperscriptAttribute = 40017
    LineSpacingAttribute = 40040
    LinkAttribute = 40035
    MarginBottomAttribute = 40018
    MarginLeadingAttribute = 40019
    MarginTopAttribute = 40020
    MarginTrailingAttribute = 40021
    OutlineStylesAttribute = 40022
    OverlineColorAttribute = 40023
    OverlineStyleAttribute = 40024
    SayAsInterpretAsAttribute = 40043
    SelectionActiveEndAttribute = 40037
    StrikethroughColorAttribute = 40025
    StrikethroughStyleAttribute = 40026
    StyleIdAttribute = 40034
    StyleNameAttribute = 40033
    TabsAttribute = 40027
    TextFlowDirectionsAttribute = 40028
    UnderlineColorAttribute = 40029
    UnderlineStyleAttribute = 40030


class TextUnit:
    """
    TextUnit from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationcore/ne-uiautomationcore-textunit
    """
    Character = 0
    Format = 1
    Word = 2
    Line = 3
    Paragraph = 4
    Page = 5
    Document = 6


class ZoomUnit:
    """
    ZoomUnit from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationcore/ne-uiautomationcore-zoomunit
    """
    NoAmount = 0
    LargeDecrement = 1
    SmallDecrement = 2
    LargeIncrement = 3
    SmallIncrement = 4


class WindowInteractionState:
    """
    WindowInteractionState from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationcore/ne-uiautomationcore-windowinteractionstate
    """
    Running = 0
    Closing = 1
    ReadyForUserInteraction = 2
    BlockedByModalWindow = 3
    NotResponding = 4


class WindowVisualState:
    """
    WindowVisualState from IUIAutomation.
    Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationcore/ne-uiautomationcore-windowvisualstate
    """
    Normal = 0
    Maximized = 1
    Minimized = 2


SpecialKeyNames = {
    'LBUTTON': Keys.VK_LBUTTON,                        #Left mouse button
    'RBUTTON': Keys.VK_RBUTTON,                        #Right mouse button
    'CANCEL': Keys.VK_CANCEL,                          #Control-break processing
    'MBUTTON': Keys.VK_MBUTTON,                        #Middle mouse button (three-button mouse)
    'XBUTTON1': Keys.VK_XBUTTON1,                      #X1 mouse button
    'XBUTTON2': Keys.VK_XBUTTON2,                      #X2 mouse button
    'BACK': Keys.VK_BACK,                              #BACKSPACE key
    'TAB': Keys.VK_TAB,                                #TAB key
    'CLEAR': Keys.VK_CLEAR,                            #CLEAR key
    'RETURN': Keys.VK_RETURN,                          #ENTER key
    'ENTER': Keys.VK_RETURN,                           #ENTER key
    'SHIFT': Keys.VK_SHIFT,                            #SHIFT key
    'CTRL': Keys.VK_CONTROL,                           #CTRL key
    'CONTROL': Keys.VK_CONTROL,                        #CTRL key
    'ALT': Keys.VK_MENU,                               #ALT key
    'PAUSE': Keys.VK_PAUSE,                            #PAUSE key
    'CAPITAL': Keys.VK_CAPITAL,                        #CAPS LOCK key
    'KANA': Keys.VK_KANA,                              #IME Kana mode
    'HANGUEL': Keys.VK_HANGUEL,                        #IME Hanguel mode (maintained for compatibility; use VK_HANGUL)
    'HANGUL': Keys.VK_HANGUL,                          #IME Hangul mode
    'JUNJA': Keys.VK_JUNJA,                            #IME Junja mode
    'FINAL': Keys.VK_FINAL,                            #IME final mode
    'HANJA': Keys.VK_HANJA,                            #IME Hanja mode
    'KANJI': Keys.VK_KANJI,                            #IME Kanji mode
    'ESC': Keys.VK_ESCAPE,                             #ESC key
    'ESCAPE': Keys.VK_ESCAPE,                          #ESC key
    'CONVERT': Keys.VK_CONVERT,                        #IME convert
    'NONCONVERT': Keys.VK_NONCONVERT,                  #IME nonconvert
    'ACCEPT': Keys.VK_ACCEPT,                          #IME accept
    'MODECHANGE': Keys.VK_MODECHANGE,                  #IME mode change request
    'SPACE': Keys.VK_SPACE,                            #SPACEBAR
    'PRIOR': Keys.VK_PRIOR,                            #PAGE UP key
    'PAGEUP': Keys.VK_PRIOR,                           #PAGE UP key
    'NEXT': Keys.VK_NEXT,                              #PAGE DOWN key
    'PAGEDOWN': Keys.VK_NEXT,                           #PAGE DOWN key
    'END': Keys.VK_END,                                #END key
    'HOME': Keys.VK_HOME,                              #HOME key
    'LEFT': Keys.VK_LEFT,                              #LEFT ARROW key
    'UP': Keys.VK_UP,                                  #UP ARROW key
    'RIGHT': Keys.VK_RIGHT,                            #RIGHT ARROW key
    'DOWN': Keys.VK_DOWN,                              #DOWN ARROW key
    'SELECT': Keys.VK_SELECT,                          #SELECT key
    'PRINT': Keys.VK_PRINT,                            #PRINT key
    'EXECUTE': Keys.VK_EXECUTE,                        #EXECUTE key
    'SNAPSHOT': Keys.VK_SNAPSHOT,                      #PRINT SCREEN key
    'PRINTSCREEN': Keys.VK_SNAPSHOT,                    #PRINT SCREEN key
    'INSERT': Keys.VK_INSERT,                          #INS key
    'INS': Keys.VK_INSERT,                             #INS key
    'DELETE': Keys.VK_DELETE,                          #DEL key
    'DEL': Keys.VK_DELETE,                             #DEL key
    'HELP': Keys.VK_HELP,                              #HELP key
    'WIN': Keys.VK_LWIN,                               #Left Windows key (Natural keyboard)
    'LWIN': Keys.VK_LWIN,                              #Left Windows key (Natural keyboard)
    'RWIN': Keys.VK_RWIN,                              #Right Windows key (Natural keyboard)
    'APPS': Keys.VK_APPS,                              #Applications key (Natural keyboard)
    'SLEEP': Keys.VK_SLEEP,                            #Computer Sleep key
    'NUMPAD0': Keys.VK_NUMPAD0,                        #Numeric keypad 0 key
    'NUMPAD1': Keys.VK_NUMPAD1,                        #Numeric keypad 1 key
    'NUMPAD2': Keys.VK_NUMPAD2,                        #Numeric keypad 2 key
    'NUMPAD3': Keys.VK_NUMPAD3,                        #Numeric keypad 3 key
    'NUMPAD4': Keys.VK_NUMPAD4,                        #Numeric keypad 4 key
    'NUMPAD5': Keys.VK_NUMPAD5,                        #Numeric keypad 5 key
    'NUMPAD6': Keys.VK_NUMPAD6,                        #Numeric keypad 6 key
    'NUMPAD7': Keys.VK_NUMPAD7,                        #Numeric keypad 7 key
    'NUMPAD8': Keys.VK_NUMPAD8,                        #Numeric keypad 8 key
    'NUMPAD9': Keys.VK_NUMPAD9,                        #Numeric keypad 9 key
    'MULTIPLY': Keys.VK_MULTIPLY,                      #Multiply key
    'ADD': Keys.VK_ADD,                                #Add key
    'SEPARATOR': Keys.VK_SEPARATOR,                    #Separator key
    'SUBTRACT': Keys.VK_SUBTRACT,                      #Subtract key
    'DECIMAL': Keys.VK_DECIMAL,                        #Decimal key
    'DIVIDE': Keys.VK_DIVIDE,                          #Divide key
    'F1': Keys.VK_F1,                                  #F1 key
    'F2': Keys.VK_F2,                                  #F2 key
    'F3': Keys.VK_F3,                                  #F3 key
    'F4': Keys.VK_F4,                                  #F4 key
    'F5': Keys.VK_F5,                                  #F5 key
    'F6': Keys.VK_F6,                                  #F6 key
    'F7': Keys.VK_F7,                                  #F7 key
    'F8': Keys.VK_F8,                                  #F8 key
    'F9': Keys.VK_F9,                                  #F9 key
    'F10': Keys.VK_F10,                                #F10 key
    'F11': Keys.VK_F11,                                #F11 key
    'F12': Keys.VK_F12,                                #F12 key
    'F13': Keys.VK_F13,                                #F13 key
    'F14': Keys.VK_F14,                                #F14 key
    'F15': Keys.VK_F15,                                #F15 key
    'F16': Keys.VK_F16,                                #F16 key
    'F17': Keys.VK_F17,                                #F17 key
    'F18': Keys.VK_F18,                                #F18 key
    'F19': Keys.VK_F19,                                #F19 key
    'F20': Keys.VK_F20,                                #F20 key
    'F21': Keys.VK_F21,                                #F21 key
    'F22': Keys.VK_F22,                                #F22 key
    'F23': Keys.VK_F23,                                #F23 key
    'F24': Keys.VK_F24,                                #F24 key
    'NUMLOCK': Keys.VK_NUMLOCK,                        #NUM LOCK key
    'SCROLL': Keys.VK_SCROLL,                          #SCROLL LOCK key
    'LSHIFT': Keys.VK_LSHIFT,                          #Left SHIFT key
    'RSHIFT': Keys.VK_RSHIFT,                          #Right SHIFT key
    'LCONTROL': Keys.VK_LCONTROL,                      #Left CONTROL key
    'LCTRL': Keys.VK_LCONTROL,                         #Left CONTROL key
    'RCONTROL': Keys.VK_RCONTROL,                      #Right CONTROL key
    'RCTRL': Keys.VK_RCONTROL,                         #Right CONTROL key
    'LALT': Keys.VK_LMENU,                             #Left MENU key
    'RALT': Keys.VK_RMENU,                             #Right MENU key
    'BROWSER_BACK': Keys.VK_BROWSER_BACK,              #Browser Back key
    'BROWSER_FORWARD': Keys.VK_BROWSER_FORWARD,        #Browser Forward key
    'BROWSER_REFRESH': Keys.VK_BROWSER_REFRESH,        #Browser Refresh key
    'BROWSER_STOP': Keys.VK_BROWSER_STOP,              #Browser Stop key
    'BROWSER_SEARCH': Keys.VK_BROWSER_SEARCH,          #Browser Search key
    'BROWSER_FAVORITES': Keys.VK_BROWSER_FAVORITES,    #Browser Favorites key
    'BROWSER_HOME': Keys.VK_BROWSER_HOME,              #Browser Start and Home key
    'VOLUME_MUTE': Keys.VK_VOLUME_MUTE,                #Volume Mute key
    'VOLUME_DOWN': Keys.VK_VOLUME_DOWN,                #Volume Down key
    'VOLUME_UP': Keys.VK_VOLUME_UP,                    #Volume Up key
    'MEDIA_NEXT_TRACK': Keys.VK_MEDIA_NEXT_TRACK,      #Next Track key
    'MEDIA_PREV_TRACK': Keys.VK_MEDIA_PREV_TRACK,      #Previous Track key
    'MEDIA_STOP': Keys.VK_MEDIA_STOP,                  #Stop Media key
    'MEDIA_PLAY_PAUSE': Keys.VK_MEDIA_PLAY_PAUSE,      #Play/Pause Media key
    'LAUNCH_MAIL': Keys.VK_LAUNCH_MAIL,                #Start Mail key
    'LAUNCH_MEDIA_SELECT': Keys.VK_LAUNCH_MEDIA_SELECT,#Select Media key
    'LAUNCH_APP1': Keys.VK_LAUNCH_APP1,                #Start Application 1 key
    'LAUNCH_APP2': Keys.VK_LAUNCH_APP2,                #Start Application 2 key
    'OEM_1': Keys.VK_OEM_1,                            #Used for miscellaneous characters; it can vary by keyboard.For the US standard keyboard, the ';:' key
    'OEM_PLUS': Keys.VK_OEM_PLUS,                      #For any country/region, the '+' key
    'OEM_COMMA': Keys.VK_OEM_COMMA,                    #For any country/region, the ',' key
    'OEM_MINUS': Keys.VK_OEM_MINUS,                    #For any country/region, the '-' key
    'OEM_PERIOD': Keys.VK_OEM_PERIOD,                  #For any country/region, the '.' key
    'OEM_2': Keys.VK_OEM_2,                            #Used for miscellaneous characters; it can vary by keyboard.For the US standard keyboard, the '/?' key
    'OEM_3': Keys.VK_OEM_3,                            #Used for miscellaneous characters; it can vary by keyboard.For the US standard keyboard, the '`~' key
    'OEM_4': Keys.VK_OEM_4,                            #Used for miscellaneous characters; it can vary by keyboard.For the US standard keyboard, the '[{' key
    'OEM_5': Keys.VK_OEM_5,                            #Used for miscellaneous characters; it can vary by keyboard.For the US standard keyboard, the '\|' key
    'OEM_6': Keys.VK_OEM_6,                            #Used for miscellaneous characters; it can vary by keyboard.For the US standard keyboard, the ']}' key
    'OEM_7': Keys.VK_OEM_7,                            #Used for miscellaneous characters; it can vary by keyboard.For the US standard keyboard, the 'single-quote/double-quote' key
    'OEM_8': Keys.VK_OEM_8,                            #Used for miscellaneous characters; it can vary by keyboard.
    'OEM_102': Keys.VK_OEM_102,                        #Either the angle bracket key or the backslash key on the RT 102-key keyboard
    'PROCESSKEY': Keys.VK_PROCESSKEY,                  #IME PROCESS key
    'PACKET': Keys.VK_PACKET,                          #Used to pass Unicode characters as if they were keystrokes. The VK_PACKET key is the low word of a 32-bit Virtual Key value used for non-keyboard input methods. For more information, see Remark in KEYBDINPUT, SendInput, WM_KEYDOWN, and WM_KeyUp
    'ATTN': Keys.VK_ATTN,                              #Attn key
    'CRSEL': Keys.VK_CRSEL,                            #CrSel key
    'EXSEL': Keys.VK_EXSEL,                            #ExSel key
    'EREOF': Keys.VK_EREOF,                            #Erase EOF key
    'PLAY': Keys.VK_PLAY,                              #Play key
    'ZOOM': Keys.VK_ZOOM,                              #Zoom key
    'NONAME': Keys.VK_NONAME,                          #Reserved
    'PA1': Keys.VK_PA1,                                #PA1 key
    'OEM_CLEAR': Keys.VK_OEM_CLEAR,                    #Clear key
}


CharacterCodes = {
    '0': Keys.VK_0,                             #0 key
    '1': Keys.VK_1,                             #1 key
    '2': Keys.VK_2,                             #2 key
    '3': Keys.VK_3,                             #3 key
    '4': Keys.VK_4,                             #4 key
    '5': Keys.VK_5,                             #5 key
    '6': Keys.VK_6,                             #6 key
    '7': Keys.VK_7,                             #7 key
    '8': Keys.VK_8,                             #8 key
    '9': Keys.VK_9,                             #9 key
    'a': Keys.VK_A,                             #A key
    'A': Keys.VK_A,                             #A key
    'b': Keys.VK_B,                             #B key
    'B': Keys.VK_B,                             #B key
    'c': Keys.VK_C,                             #C key
    'C': Keys.VK_C,                             #C key
    'd': Keys.VK_D,                             #D key
    'D': Keys.VK_D,                             #D key
    'e': Keys.VK_E,                             #E key
    'E': Keys.VK_E,                             #E key
    'f': Keys.VK_F,                             #F key
    'F': Keys.VK_F,                             #F key
    'g': Keys.VK_G,                             #G key
    'G': Keys.VK_G,                             #G key
    'h': Keys.VK_H,                             #H key
    'H': Keys.VK_H,                             #H key
    'i': Keys.VK_I,                             #I key
    'I': Keys.VK_I,                             #I key
    'j': Keys.VK_J,                             #J key
    'J': Keys.VK_J,                             #J key
    'k': Keys.VK_K,                             #K key
    'K': Keys.VK_K,                             #K key
    'l': Keys.VK_L,                             #L key
    'L': Keys.VK_L,                             #L key
    'm': Keys.VK_M,                             #M key
    'M': Keys.VK_M,                             #M key
    'n': Keys.VK_N,                             #N key
    'N': Keys.VK_N,                             #N key
    'o': Keys.VK_O,                             #O key
    'O': Keys.VK_O,                             #O key
    'p': Keys.VK_P,                             #P key
    'P': Keys.VK_P,                             #P key
    'q': Keys.VK_Q,                             #Q key
    'Q': Keys.VK_Q,                             #Q key
    'r': Keys.VK_R,                             #R key
    'R': Keys.VK_R,                             #R key
    's': Keys.VK_S,                             #S key
    'S': Keys.VK_S,                             #S key
    't': Keys.VK_T,                             #T key
    'T': Keys.VK_T,                             #T key
    'u': Keys.VK_U,                             #U key
    'U': Keys.VK_U,                             #U key
    'v': Keys.VK_V,                             #V key
    'V': Keys.VK_V,                             #V key
    'w': Keys.VK_W,                             #W key
    'W': Keys.VK_W,                             #W key
    'x': Keys.VK_X,                             #X key
    'X': Keys.VK_X,                             #X key
    'y': Keys.VK_Y,                             #Y key
    'Y': Keys.VK_Y,                             #Y key
    'z': Keys.VK_Z,                             #Z key
    'Z': Keys.VK_Z,                             #Z key
    ' ': Keys.VK_SPACE,                         #Space key
    '`': Keys.VK_OEM_3,                         #` key
    #'~' : Keys.VK_OEM_3,                         #~ key
    '-': Keys.VK_OEM_MINUS,                     #- key
    #'_' : Keys.VK_OEM_MINUS,                     #_ key
    '=': Keys.VK_OEM_PLUS,                      #= key
    #'+' : Keys.VK_OEM_PLUS,                      #+ key
    '[': Keys.VK_OEM_4,                         #[ key
    #'{' : Keys.VK_OEM_4,                         #{ key
    ']': Keys.VK_OEM_6,                         #] key
    #'}' : Keys.VK_OEM_6,                         #} key
    '\\': Keys.VK_OEM_5,                        #\ key
    #'|' : Keys.VK_OEM_5,                         #| key
    ';': Keys.VK_OEM_1,                         #; key
    #':' : Keys.VK_OEM_1,                         #: key
    '\'': Keys.VK_OEM_7,                        #' key
    #'"' : Keys.VK_OEM_7,                         #" key
    ',': Keys.VK_OEM_COMMA,                     #, key
    #'<' : Keys.VK_OEM_COMMA,                     #< key
    '.': Keys.VK_OEM_PERIOD,                    #. key
    #'>' : Keys.VK_OEM_PERIOD,                    #> key
    '/': Keys.VK_OEM_2,                         #/ key
    #'?' : Keys.VK_OEM_2,                         #? key
}


class ClipboardFormat:
    CF_TEXT = 1
    CF_BITMAP = 2
    CF_METAFILEPICT = 3
    CF_SYLK = 4
    CF_DIF = 5
    CF_TIFF = 6
    CF_OEMTEXT = 7
    CF_DIB = 8
    CF_PALETTE = 9
    CF_PENDATA = 10
    CF_RIFF = 11
    CF_WAVE = 12
    CF_UNICODETEXT = 13
    CF_ENHMETAFILE = 14
    CF_HDROP = 15
    CF_LOCALE = 16
    CF_DIBV5 = 17
    CF_MAX = 18
    CF_HTML = ctypes.windll.user32.RegisterClipboardFormatW("HTML Format")


def _GetDictKeyName(theDict: Dict[str, Any], theValue: Any, keyCondition: Optional[Callable[[str], bool]] = None) -> str:
    for key, value in theDict.items():
        if keyCondition:
            if keyCondition(key) and theValue == value:
                return key
        else:
            if theValue == value:
                return key
    return ''


_StdOutputHandle = -11
_ConsoleOutputHandle = ctypes.c_void_p(0)
_DefaultConsoleColor = None


def SetConsoleColor(color: int) -> bool:
    """
    Change the text color on console window.
    color: int, a value in class `ConsoleColor`.
    Return bool, True if succeed otherwise False.
    """
    global _ConsoleOutputHandle
    global _DefaultConsoleColor
    if not _DefaultConsoleColor:
        if not _ConsoleOutputHandle:
            _ConsoleOutputHandle = ctypes.c_void_p(ctypes.windll.kernel32.GetStdHandle(_StdOutputHandle))
        bufferInfo = ConsoleScreenBufferInfo()
        ctypes.windll.kernel32.GetConsoleScreenBufferInfo(_ConsoleOutputHandle, ctypes.byref(bufferInfo))
        _DefaultConsoleColor = int(bufferInfo.wAttributes & 0xFF)
    if sys.stdout:
        sys.stdout.flush()
    return bool(ctypes.windll.kernel32.SetConsoleTextAttribute(_ConsoleOutputHandle, ctypes.c_ushort(color)))


def ResetConsoleColor() -> bool:
    """
    Reset to the default text color on console window.
    Return bool, True if succeed otherwise False.
    """
    if sys.stdout:
        sys.stdout.flush()
    assert _DefaultConsoleColor is not None, 'SetConsoleColor not previously called.'
    return bool(ctypes.windll.kernel32.SetConsoleTextAttribute(_ConsoleOutputHandle, ctypes.c_ushort(_DefaultConsoleColor)))


def WindowFromPoint(x: int, y: int) -> int:
    """
    WindowFromPoint from Win32.
    Return int, a native window handle.
    """
    return ctypes.windll.user32.WindowFromPoint(ctypes.wintypes.POINT(x, y))  # or ctypes.windll.user32.WindowFromPoint(x, y)

def GetCursorPos() -> Tuple[int, int]:
    """
    GetCursorPos from Win32.
    Get current mouse cursor positon.
    Return Tuple[int, int], two ints tuple (x, y).
    """
    return _win32.get_cursor_pos()

def GetPhysicalCursorPos() -> Tuple[int, int]:
    """
    GetPhysicalCursorPos from Win32.
    Get current mouse cursor positon.
    Return Tuple[int, int], two ints tuple (x, y).
    """
    point = ctypes.wintypes.POINT(0, 0)
    ctypes.windll.user32.GetPhysicalCursorPos(ctypes.byref(point))
    return point.x, point.y

def SetCursorPos(x: int, y: int) -> bool:
    """
    SetCursorPos from Win32.
    Set mouse cursor to point x, y.
    x: int.
    y: int.
    Return bool, True if succeed otherwise False.
    """
    return _win32.set_cursor_pos(x, y)

def GetDoubleClickTime() -> int:
    """
    GetDoubleClickTime from Win32.
    Return int, in milliseconds.
    """
    return ctypes.windll.user32.GetDoubleClickTime()

def _UseHumanLike(humanLike: Optional[bool]) -> bool:
    return bool(humanLike)

def _Clamp(value: Union[int, float], minValue: Union[int, float], maxValue: Union[int, float]) -> Union[int, float]:
    return max(minValue, min(value, maxValue))

def _RandomInRange(valueRange: Optional[Tuple[float, float]], defaultRange: Tuple[float, float]) -> float:
    left, right = valueRange or defaultRange
    if right < left:
        left, right = right, left
    return random.uniform(left, right)

def _ResolveHumanDuration(duration: Optional[float],
                          durationRange: Optional[Tuple[float, float]],
                          defaultRange: Tuple[float, float]) -> Tuple[float, bool]:
    """
    Resolve a human-like movement duration.
    duration: float, optional exact movement seconds.
    durationRange: Tuple[float, float], optional random movement seconds.
    defaultRange: Tuple[float, float], fallback random movement seconds.
    Return Tuple[float, bool], resolved duration and whether it is exact.
    """
    if duration is not None:
        return max(0.0, float(duration)), True
    return _RandomInRange(durationRange, defaultRange), False

def _AdjustHumanDurationForDistance(moveDuration: float, distance: float) -> float:
    distanceFactor = 0.75 + min(distance, 1200) / 1200 * 0.5
    return moveDuration * distanceFactor

def _GetHumanTargetDurationRange(width: int, height: int) -> Tuple[float, float]:
    area = max(0, width) * max(0, height)
    sizeFactor = 0.7 + 0.3 * (1 - min(1, area / (120 * 120)))
    return HUMAN_MOUSE_MOVE_SECONDS[0] * sizeFactor, HUMAN_MOUSE_MOVE_SECONDS[1] * sizeFactor


def _MinimumJerkEase(t: float) -> float:
    t = _Clamp(t, 0.0, 1.0)
    return t ** 3 * (t * (t * 6 - 15) + 10)

def _CubicBezierPoint(startX: float, startY: float, control1X: float, control1Y: float,
                      control2X: float, control2Y: float, targetX: float, targetY: float,
                      t: float) -> Tuple[float, float]:
    """
    三次贝塞尔曲线采样函数
    """
    oneMinusT = 1 - t
    x = (oneMinusT ** 3 * startX +
         3 * oneMinusT ** 2 * t * control1X +
         3 * oneMinusT * t ** 2 * control2X +
         t ** 3 * targetX)
    y = (oneMinusT ** 3 * startY +
         3 * oneMinusT ** 2 * t * control1Y +
         3 * oneMinusT * t ** 2 * control2Y +
         t ** 3 * targetY)
    return x, y


def send_mouse_move(x, y, no_coalesce=True, fallback=True) -> bool:
    """
    L0 原语：带失败回退的绝对移动。拟人轨迹默认 no_coalesce=True。
    """
    sent = _SendMouseMoveAbsolute(x, y, no_coalesce=no_coalesce)
    if sent != 1 and fallback:
        SetCursorPos(int(x), int(y))
    return sent == 1


def _HumanPause(humanLike: Optional[bool] = None,
                secondsRange: Tuple[float, float] = (0.04, 0.14)) -> None:
    """在拟人模式下执行短暂随机停顿（模拟人类反应/切换动作间隙）。"""
    if _UseHumanLike(humanLike):
        low, high = secondsRange
        if high > 0:
            time.sleep(random.uniform(max(0.0, low), max(low, high)))


def _ApplyHumanJitter(x: int, y: int, humanLike: Optional[bool] = None,
                      jitter: Optional[int] = None,
                      rect: Optional['Rect'] = None) -> Tuple[int, int]:
    """
    为目标坐标叠加轻微像素抖动；若提供 rect，则自动限制在控件边界内（留 2px 安全边距）。
    """
    if not _UseHumanLike(humanLike):
        return int(x), int(y)
    radius = HUMAN_MOUSE_POINT_JITTER if jitter is None else max(0, int(jitter))
    if radius <= 0:
        return int(x), int(y)
    dx = random.randint(-radius, radius)
    dy = random.randint(-radius, radius)
    nx, ny = int(x) + dx, int(y) + dy
    if rect is not None and rect.width() > 4 and rect.height() > 4:
        nx = max(rect.left + 2, min(rect.right - 2, nx))
        ny = max(rect.top + 2, min(rect.bottom - 2, ny))
    return nx, ny


def _HumanMoveTo(x, y, window=None, max_offset=445, duration=None, steps=None, interval_range=(0.007, 0.020),
                 visualize=False, no_coalesce=True, fallback=True,
                 curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None):
    """
    根据真实鼠标轨迹优化的人类移动模拟。
    移动执行使用 SendInput（绝对坐标 + NOCOALESCE），失败可回退 SetCursorPos。

    :param x: int，目标点的屏幕横坐标（像素）。
    :param y: int，目标点的屏幕纵坐标（像素）。
    :param window: 可选控件/窗口对象（需具备 BoundingRectangle 属性）；传入时会校验目标点是否在窗口安全边界内，并在生成路径时做边界裁剪。
    :param max_offset: int | float | None，最大偏离基线轨迹的参考像素幅度；默认 445，传入 None 时按移动距离自动估算。
    :param duration: float | None，本次移动的总耗时（秒）；传入 None 时按距离自动生成随机时长。
    :param steps: int | None，路径采样步数；传入 None 时按移动距离自动生成随机步数。
    :param interval_range: tuple[float, float]，单步基础时间间隔的随机范围（秒），默认 (0.007, 0.020)，最终会按时长与速度曲线归一化。
    :param visualize: bool，是否先弹出 matplotlib 窗口预览生成的轨迹（仅画图，不移动鼠标），默认 False。
    :param no_coalesce: bool，是否在 SendInput 中附带 MOUSEEVENTF_MOVE_NOCOALESCE 标志以保留细粒度移动事件，默认 True。
    :param fallback: bool，当 SendInput 发送失败（返回值 != 1）时是否回退调用 SetCursorPos，默认 True。
    :param curveFunc: 可选自定义轨迹函数，签名为 curveFunc(start_x, start_y, end_x, end_y, t) -> (x, y)，t 为 [0.0, 1.0] 的进度。
    :return: None
    """
    start_x, start_y = GetCursorPos()
    target_x, target_y = int(x), int(y)
    distance = math.hypot(target_x - start_x, target_y - start_y)

    if distance < 4:
        send_mouse_move(target_x, target_y, no_coalesce=no_coalesce, fallback=fallback)
        return

    # 窗口边界校验
    bounds = None
    if window is not None:
        rect = window.BoundingRectangle
        left, top, right, bottom = rect.left + 5, rect.top + 5, rect.right - 5, rect.bottom - 5
        if left < right and top < bottom:
            bounds = (left, top, right, bottom)
            if not (bounds[0] <= target_x <= bounds[2] and bounds[1] <= target_y <= bounds[3]):
                raise ValueError("目标点超出窗口范围")

    # ---------- 根据距离自动调整参数 ----------
    if max_offset is None:
        max_offset = min(120, max(35, distance * 0.28))
    if duration is None:
        duration = random.uniform(0.9, 1.4) * (0.6 + distance / 900)
        duration = max(0.45, min(duration, 3.2))
    if steps is None:
        base_steps = random.randint(45, 75) if distance > 600 else random.randint(32, 58)
        steps = max(4, base_steps + random.randint(-4, 5))
    else:
        steps = max(4, int(steps))

    # 单位切向量 (dx, dy) 与单位法向量 (px, py)
    dx = (target_x - start_x) / distance
    dy = (target_y - start_y) / distance
    px, py = -dy, dx

    # ---------- 生成路径 ----------
    waves = [
        (random.uniform(0.55, 1.05) * max_offset, random.uniform(0.35, 0.9), random.uniform(0, math.tau)),
        (random.uniform(0.30, 0.65) * max_offset, random.uniform(1.0, 2.1), random.uniform(0, math.tau)),
        (random.uniform(0.12, 0.35) * max_offset, random.uniform(2.2, 4.0), random.uniform(0, math.tau)),
        (random.uniform(0.05, 0.18) * max_offset, random.uniform(4.0, 7.5), random.uniform(0, math.tau)),
    ]

    c1_t = random.uniform(0.22, 0.42)
    c2_t = random.uniform(0.58, 0.80)
    c1_off = random.uniform(-max_offset * 1.1, max_offset * 1.1)
    c2_off = random.uniform(-max_offset * 1.1, max_offset * 1.1)

    drift_prob = 0.55 if distance > 400 else 0.25
    use_drift = random.random() < drift_prob
    drift_start = random.uniform(0.28, 0.42)
    drift_end = random.uniform(0.58, 0.75)
    drift_amp = random.uniform(max_offset * 0.6, max_offset * 1.15)
    drift_phase = random.uniform(0, math.tau)
    drift_dir = random.choice([-1, 1])

    positions = []
    for i in range(1, steps + 1):
        t = i / steps
        progress = t * t * (3 - 2 * t)

        c1x = start_x + (target_x - start_x) * c1_t + px * c1_off
        c1y = start_y + (target_y - start_y) * c1_t + py * c1_off
        c2x = start_x + (target_x - start_x) * c2_t + px * c2_off
        c2y = start_y + (target_y - start_y) * c2_t + py * c2_off

        u = 1 - progress
        default_bx = (
            u**3 * start_x
            + 3 * u**2 * progress * c1x
            + 3 * u * progress**2 * c2x
            + progress**3 * target_x
        )
        default_by = (
            u**3 * start_y
            + 3 * u**2 * progress * c1y
            + 3 * u * progress**2 * c2y
            + progress**3 * target_y
        )

        bx, by = default_bx, default_by
        if callable(curveFunc):
            try:
                custom_pt = curveFunc(start_x, start_y, target_x, target_y, t)
                if custom_pt is not None and len(custom_pt) >= 2:
                    bx, by = float(custom_pt[0]), float(custom_pt[1])
            except Exception:
                bx, by = default_bx, default_by

        # 临近终点（t > 0.85）逐步收敛偏移，实现自然减速收尾
        tail_fade = 1.0 if t <= 0.85 else max(0.0, (1.0 - t) / 0.15)
        envelope = (math.sin(math.pi * t) ** 0.6) * tail_fade
        offset = sum(amp * math.sin(math.tau * freq * t + phase) for amp, freq, phase in waves)
        offset *= envelope

        drift_tang = 0.0
        drift_norm = 0.0
        if use_drift and drift_start <= t <= drift_end:
            uu = (t - drift_start) / (drift_end - drift_start)
            angle = drift_phase + drift_dir * math.pi * 1.3 * uu
            jitter_t = random.uniform(-0.15, 0.15) * drift_amp * math.sin(math.pi * uu)
            jitter_n = random.uniform(-0.15, 0.15) * drift_amp * math.sin(math.pi * uu)
            drift_tang = drift_amp * (math.cos(angle) - math.cos(drift_phase)) * 0.85 + jitter_t
            drift_norm = drift_amp * (math.sin(angle) - math.sin(drift_phase)) * 0.85 + jitter_n

        # 切向分量乘 (dx, dy)，法向分量乘 (px, py)
        ox = dx * drift_tang + px * (offset + drift_norm)
        oy = dy * drift_tang + py * (offset + drift_norm)

        ol = math.hypot(ox, oy)
        max_allowed = max_offset * 1.25 * (0.35 + 0.65 * tail_fade)
        if ol > max_allowed and ol > 0:
            scale = max_allowed / ol
            ox *= scale
            oy *= scale

        mx = round(bx + ox)
        my = round(by + oy)

        if bounds:
            mx = max(bounds[0], min(bounds[2], mx))
            my = max(bounds[1], min(bounds[3], my))

        positions.append((mx, my))

    # ---------- 时间分配（中段稍快，尾段明显减速） ----------
    delays = []
    for i in range(steps):
        t = i / steps
        base = random.uniform(*interval_range)
        speed_factor = 0.72 + 0.55 * math.sin(math.pi * t)
        if t > 0.85:
            speed_factor *= 1.0 + ((t - 0.85) / 0.15) * 0.85
        if random.random() < 0.08:
            speed_factor *= random.uniform(1.5, 2.2)
        delays.append(base * speed_factor)

    total = sum(delays)
    delays = [d * duration / total for d in delays]

    # ---------- 可视化（只画，不动鼠标） ----------
    if visualize:
        try:
            import matplotlib.pyplot as plt
        except ImportError:
            Logger.WriteLine("visualize=True 需要安装 matplotlib", ConsoleColor.Yellow)
        else:
            xs = [start_x] + [p[0] for p in positions] + [target_x]
            ys = [start_y] + [p[1] for p in positions] + [target_y]

            fig, ax = plt.subplots(figsize=(10, 7))
            ax.set_aspect("equal")
            ax.invert_yaxis()
            ax.set_title(f"Simulated Human Path  (offset≈{max_offset:.0f}, {duration:.2f}s)")
            ax.plot(start_x, start_y, "go", ms=9, label="Start")
            ax.plot(target_x, target_y, "ro", ms=9, label="Target")
            ax.plot(xs, ys, "b-", alpha=0.7, lw=1.5)
            ax.scatter(xs, ys, c=range(len(xs)), cmap="viridis", s=10, alpha=0.8)
            ax.legend()
            ax.grid(True, alpha=0.3)
            plt.tight_layout()
            plt.show()

    # ---------- 真正移动 ----------
    for pos, delay in zip(positions, delays):
        send_mouse_move(pos[0], pos[1], no_coalesce=no_coalesce, fallback=fallback)
        time.sleep(delay)

    send_mouse_move(target_x, target_y, no_coalesce=no_coalesce, fallback=fallback)


def _DirectMoveTo(x: int, y: int, moveSpeed: float = 1.0,
                  waitTime: float = OPERATION_WAIT_TIME, *,
                  instant: bool = False) -> Tuple[int, int]:
    """
    L1 非拟人引擎：匀速分步移动，或一步瞬移。
    moveSpeed: 1 正常，<1 更慢，>1 更快，<=0 视为瞬移。
    instant=True 直接一步到位（Click 等非拟人点击用）。
    返回实际目标坐标。
    """
    targetX, targetY = int(x), int(y)
    startX, startY = GetCursorPos()

    if instant or moveSpeed <= 0:
        send_mouse_move(targetX, targetY, no_coalesce=False)
        if waitTime > 0:
            time.sleep(waitTime)
        return targetX, targetY

    # ---- 时长与步数估算（沿用原 MoveTo 的手感） ----
    moveTime = MAX_MOVE_SECOND / moveSpeed
    dxTotal, dyTotal = targetX - startX, targetY - startY
    maxPoint = max(abs(dxTotal), abs(dyTotal))
    screenWidth, screenHeight = GetScreenSize()
    maxSide = max(screenWidth, screenHeight)
    minSide = min(screenWidth, screenHeight)
    if maxPoint > minSide:
        maxPoint = minSide
    if maxPoint < maxSide and maxSide > 0:
        maxPoint = 100 + int((maxSide - 100) / maxSide * maxPoint)
        moveTime = moveTime * maxPoint / maxSide

    stepCount = maxPoint // 20
    if stepCount > 1 and moveTime > 0:
        interval = moveTime / stepCount
        for i in range(1, stepCount):
            cx = startX + int(dxTotal * i / stepCount)
            cy = startY + int(dyTotal * i / stepCount)
            send_mouse_move(cx, cy, no_coalesce=False)
            time.sleep(interval)

    send_mouse_move(targetX, targetY, no_coalesce=False)
    if waitTime > 0:
        time.sleep(waitTime)
    return targetX, targetY


def _MoveCursor(
    x: int,
    y: int,
    *,
    humanLike: Optional[bool] = None,
    waitTime: float = 0.0,
    moveSpeed: float = 1.0,
    curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
    duration: Optional[float] = None,
    durationRange: Optional[Tuple[float, float]] = None,
    jitter: Optional[int] = None,
    rect: Optional['Rect'] = None,
    instant: bool = False,
    window=None,
    no_coalesce: bool = True,
    fallback: bool = True,
) -> Tuple[int, int]:
    """
    L2 移动唯一入口。所有公开 API 必须经过这里，不得直接调 L1/L0。

    humanLike=True  → _HumanMoveTo（波形轨迹 + 抖动 + 自定义曲线）
    humanLike=False → _DirectMoveTo（匀速分步；instant=True 则瞬移）
    duration 精确指定时不做距离调整、不受 moveSpeed 缩放。
    返回实际落点（拟人模式下含 jitter）。
    """
    tx, ty = _ApplyHumanJitter(x, y, humanLike=humanLike, jitter=jitter, rect=rect)

    if _UseHumanLike(humanLike):
        moveDur = duration
        if moveDur is None:
            sx, sy = GetCursorPos()
            distance = math.hypot(tx - sx, ty - sy)
            moveDur = _RandomInRange(durationRange, HUMAN_MOUSE_MOVE_SECONDS)
            moveDur = _AdjustHumanDurationForDistance(moveDur, distance)
            if moveSpeed > 0:
                moveDur = moveDur / moveSpeed
        _HumanMoveTo(tx, ty, window=window, duration=moveDur, curveFunc=curveFunc,
                     no_coalesce=no_coalesce, fallback=fallback)
    else:
        _DirectMoveTo(tx, ty, moveSpeed=moveSpeed, waitTime=0.0, instant=instant)

    if waitTime > 0:
        time.sleep(waitTime)
    return tx, ty


def _ClickPoint(downFlag: int, upFlag: int, waitTime: float,
                humanLike: Optional[bool] = None) -> None:
    """
    L2 点击时序唯一实现。光标必须已经到位。
    拟人：反应停顿 + 随机按住时长；非拟人：默认 38~75ms 按住。
    """
    if _UseHumanLike(humanLike):
        time.sleep(_RandomInRange(None, HUMAN_MOUSE_CLICK_DELAY_SECONDS))
        _SendMouseButtonClick(downFlag, upFlag,
                              _RandomInRange(None, HUMAN_MOUSE_HOLD_SECONDS))
    else:
        _SendMouseButtonClick(downFlag, upFlag)
    if waitTime > 0:
        time.sleep(waitTime)


def _CreateHumanMouseControlPoints(startX: float, startY: float,
                                   targetX: float, targetY: float) -> Tuple[float, float, float, float, float, float]:
    dx = targetX - startX
    dy = targetY - startY
    distance = math.hypot(dx, dy)
    if distance <= 0:
        return startX, startY, targetX, targetY, 0.0, 0.0

    perpX = -dy / distance
    perpY = dx / distance
    amp = min(max(distance * 0.22, 15), 160)
    handBias = random.choice([-1, 1]) * random.uniform(0.15, 0.45)
    bend1 = random.uniform(0.2, 0.5) * amp + handBias * amp * 0.2
    bend2 = random.uniform(0.1, 0.4) * amp + handBias * amp * 0.3

    control1X = startX + dx * random.uniform(0.25, 0.40) + perpX * bend1
    control1Y = startY + dy * random.uniform(0.25, 0.40) + perpY * bend1
    control2X = startX + dx * random.uniform(0.60, 0.75) + perpX * bend2
    control2Y = startY + dy * random.uniform(0.60, 0.75) + perpY * bend2
    return control1X, control1Y, control2X, control2Y, perpX, perpY


def _GetHumanMouseTremor(t: float, seed: float) -> float:
    high = math.sin((seed + t * 40.0) * math.pi) * 0.4
    mid = math.sin((seed + t * 12.0) * math.pi + 1.5) * 1.0
    low = math.sin((seed + t * 3.0) * math.pi + 3.0) * 0.6
    envelope = max(0.15, 1.0 - abs(t - 0.5) * 2)
    return (high + mid + low) * envelope


def _GetHumanKeyInterval(keyName: str, interval: float, intervalRange: Optional[Tuple[float, float]]) -> float:
    if intervalRange:
        return _RandomInRange(intervalRange, HUMAN_KEY_INTERVAL_SECONDS)
    if keyName.upper() in ('ENTER', 'TAB'):
        return _RandomInRange(HUMAN_KEY_PUNCT_INTERVAL_SECONDS, HUMAN_KEY_PUNCT_INTERVAL_SECONDS)
    if len(keyName) == 1 and keyName in (' ', ',', '.', ';', ':', '!', '?'):
        return _RandomInRange(HUMAN_KEY_PUNCT_INTERVAL_SECONDS, HUMAN_KEY_PUNCT_INTERVAL_SECONDS)
    return _RandomInRange(HUMAN_KEY_INTERVAL_SECONDS, HUMAN_KEY_INTERVAL_SECONDS)


def _TypoForChar(char: str) -> str:
    if not char.isalpha():
        return char
    base = ord('a') if char.islower() else ord('A')
    return chr(base + ((ord(char) - base + 1) % 26))

def mouse_event(dwFlags: int, dx: int, dy: int, dwData: int, dwExtraInfo: int) -> None:
    """Compatibility wrapper for the deprecated Win32 mouse_event API."""
    SendInput(MouseInput(dx, dy, dwData, dwFlags))

def keybd_event(bVk: int, bScan: int, dwFlags: int, dwExtraInfo: int) -> None:
    """Compatibility wrapper for the deprecated Win32 keybd_event API."""
    SendInput(KeyboardInput(bVk, bScan, dwFlags))

def _SendMouseButtonDown(flag: int) -> int:
    return SendInput(MouseInput(0, 0, 0, flag))

def _SendMouseButtonUp(flag: int) -> int:
    return SendInput(MouseInput(0, 0, 0, flag))

def _SendMouseButtonClick(downFlag: int, upFlag: int, holdTime: Optional[float] = None) -> int:
    ret = _SendMouseButtonDown(downFlag)
    if holdTime is None:
        # 避免每次固定 0.05s，加入轻微自然波动
        holdTime = random.uniform(0.038, 0.075)
    time.sleep(max(0.0, holdTime))
    return ret + _SendMouseButtonUp(upFlag)

def _SendMouseWheel(delta: int) -> int:
    return SendInput(MouseInput(0, 0, delta, MouseEventFlag.Wheel))


def PostMessage(handle: int, msg: int, wParam: int, lParam: int) -> bool:
    """
    PostMessage from Win32.
    Return bool, True if succeed otherwise False.
    """
    return bool(ctypes.windll.user32.PostMessageW(ctypes.c_void_p(handle), ctypes.c_uint(msg), ctypes.wintypes.WPARAM(wParam), ctypes.wintypes.LPARAM(lParam)))


def SendMessage(handle: int, msg: int, wParam: int, lParam: int) -> int:
    """
    SendMessage from Win32.
    Return int, the return value specifies the result of the message processing;
                it depends on the message sent.
    """
    return ctypes.windll.user32.SendMessageW(ctypes.c_void_p(handle), ctypes.c_uint(msg), ctypes.wintypes.WPARAM(wParam), ctypes.wintypes.LPARAM(lParam))


def ScreenToClient(handle: int, x: int, y: int) -> Optional[Tuple[int, int]]:
    """
    Convert screen coordinates to client-area coordinates for a native window.
    Return Tuple[int, int] or None.
    """
    point = ctypes.wintypes.POINT(x, y)
    if ctypes.windll.user32.ScreenToClient(ctypes.c_void_p(handle), ctypes.byref(point)):
        return point.x, point.y
    return None


def _MakeLong(low: int, high: int) -> int:
    return (high & 0xFFFF) << 16 | (low & 0xFFFF)


def _PostMouseClick(handle: int, x: int, y: int, waitTime: float = OPERATION_WAIT_TIME) -> bool:
    """
    Post a left mouse click to a native window without moving the real cursor.
    x and y are screen coordinates.
    """
    if not handle:
        return False
    clientPoint = ScreenToClient(handle, x, y)
    if not clientPoint:
        return False
    lParam = _MakeLong(clientPoint[0], clientPoint[1])
    moved = PostMessage(handle, WM_MOUSEMOVE, 0, lParam)
    down = PostMessage(handle, WM_LBUTTONDOWN, MK_LBUTTON, lParam)
    up = PostMessage(handle, WM_LBUTTONUP, 0, lParam)
    time.sleep(waitTime)
    return moved and down and up


def Click(x: int, y: int, waitTime: float = OPERATION_WAIT_TIME,
          humanLike: Optional[bool] = None, curveFunc=None,
          duration: Optional[float] = None,
          durationRange: Optional[Tuple[float, float]] = None) -> None:
    """点击屏幕坐标 (x, y)。"""
    useHuman = _UseHumanLike(humanLike)
    _MoveCursor(x, y, humanLike=useHuman, instant=not useHuman,
                curveFunc=curveFunc, duration=duration, durationRange=durationRange)
    _ClickPoint(MouseEventFlag.LeftDown, MouseEventFlag.LeftUp, waitTime, useHuman)


def SafeClick(x: Union['Control', int], y: Optional[int] = None,
              waitTime: float = OPERATION_WAIT_TIME, fallbackToClick: bool = True,
              useInvoke: bool = True, useLegacy: bool = True,
              usePostMessage: bool = True, ancestorDepth: int = 3,
              raiseException: bool = False,
              humanLike: Optional[bool] = None,
              curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
              duration: Optional[float] = None,
              durationRange: Optional[Tuple[float, float]] = None,
              **controlClickArgs) -> bool:
    """
    Safely click a screen point without moving the mouse when possible.

    SafeClick(x, y) gets the control at the screen point, tries UIA InvokePattern
    and LegacyIAccessible.DoDefaultAction silently on the hit control and a few
    ancestors. If UIA patterns are unavailable, it tries a Win32 PostMessage
    left-click to the native window at the point, then falls back to Click(x, y).

    SafeClick(control, ...) is also accepted as a compatibility wrapper for
    control.SafeClick(...).

    Return bool, True if a silent action succeeds or is posted. Return False if
    physical Click fallback is used or no action succeeds.

    x: Control or int, a control to click safely or the screen x coordinate.
    y: int, screen y coordinate when x is a coordinate.
    waitTime: float.
    fallbackToClick: bool, if True, use physical Click when silent attempts fail.
    useInvoke: bool, if True, try UIA InvokePattern on the hit control and ancestors.
    useLegacy: bool, if True, try LegacyIAccessible DoDefaultAction.
    usePostMessage: bool, if True, try a Win32 PostMessage click before physical fallback.
    ancestorDepth: int, number of parent controls to try after the hit control.
    raiseException: bool, raise exceptions instead of returning False for invalid input or failed fallback.
    humanLike: bool, if True, skip silent paths and use a human-like physical click.
    curveFunc: callable, optional custom curve for human-like movement.
    duration: float, optional exact seconds for the mouse to reach x, y.
    durationRange: Tuple[float, float], optional random movement seconds.
    controlClickArgs: keyword arguments passed to Control.SafeClick when x is a Control.
    """
    if isinstance(x, Control):
        x.SafeClick(humanLike=humanLike, curveFunc=curveFunc, waitTime=waitTime,
                    duration=duration, durationRange=durationRange, **controlClickArgs)
        return True
    if y is None:
        if raiseException:
            raise ValueError('SafeClick(x, y) requires both x and y coordinates.')
        return False
    x = int(x)
    y = int(y)
    if not IsPointInVirtualScreen(x, y):
        if raiseException:
            raise ValueError('SafeClick point ({}, {}) is outside the virtual screen.'.format(x, y))
        return False

    if _UseHumanLike(humanLike):
        if fallbackToClick:
            Click(x, y, waitTime, humanLike=True, curveFunc=curveFunc,
                  duration=duration, durationRange=durationRange)
            return False
        if raiseException:
            raise RuntimeError('SafeClick human-like physical click disabled at ({}, {}).'.format(x, y))
        return False

    hitControl = None
    try:
        hitControl = ControlFromPoint(x, y)
    except Exception as ex:
        if raiseException:
            Logger.WriteLine('ControlFromPoint failed before SafeClick fallback: {}'.format(ex), ConsoleColor.Yellow)

    currentControl = hitControl
    for _ in range(max(1, ancestorDepth + 1)):
        if not currentControl:
            break
        if useInvoke:
            try:
                # pattern = currentControl.GetInvokePattern()
                pattern = currentControl.GetPattern(PatternId.InvokePattern)
                if pattern and pattern.Invoke(waitTime=waitTime):
                    return True
            except Exception as ex:
                if raiseException:
                    Logger.WriteLine('InvokePattern failed before SafeClick fallback: {}'.format(ex), ConsoleColor.Yellow)
        if useLegacy:
            try:
                pattern = currentControl.GetLegacyIAccessiblePattern()
                if pattern and pattern.DoDefaultAction(waitTime=waitTime):
                    return True
            except Exception as ex:
                if raiseException:
                    Logger.WriteLine('LegacyIAccessible DoDefaultAction failed before SafeClick fallback: {}'.format(ex), ConsoleColor.Yellow)
        try:
            currentControl = currentControl.GetParentControl()
        except Exception:
            break

    if usePostMessage:
        handle = 0
        try:
            handle = WindowFromPoint(int(x), int(y))
            if not handle and hitControl:
                handle = hitControl.NativeWindowHandle
            if handle and _PostMouseClick(handle, x, y, waitTime):
                return True
        except Exception as ex:
            if raiseException:
                Logger.WriteLine('PostMessage click failed before SafeClick fallback: {}'.format(ex), ConsoleColor.Yellow)

    if fallbackToClick:
        Click(x, y, waitTime, humanLike=humanLike, curveFunc=curveFunc,
              duration=duration, durationRange=durationRange)
    elif raiseException:
        raise RuntimeError('SafeClick failed at ({}, {}).'.format(x, y))
    return False


def MiddleClick(x: int, y: int, waitTime: float = OPERATION_WAIT_TIME,
                humanLike: Optional[bool] = None, curveFunc=None,
                duration: Optional[float] = None,
                durationRange: Optional[Tuple[float, float]] = None) -> None:
    """中键点击屏幕坐标 (x, y)。"""
    useHuman = _UseHumanLike(humanLike)
    _MoveCursor(x, y, humanLike=useHuman, instant=not useHuman,
                curveFunc=curveFunc, duration=duration, durationRange=durationRange)
    _ClickPoint(MouseEventFlag.MiddleDown, MouseEventFlag.MiddleUp, waitTime, useHuman)


def RightClick(x: int, y: int, waitTime: float = OPERATION_WAIT_TIME,
               humanLike: Optional[bool] = None, curveFunc=None,
               duration: Optional[float] = None,
               durationRange: Optional[Tuple[float, float]] = None) -> None:
    """右键点击屏幕坐标 (x, y)。"""
    useHuman = _UseHumanLike(humanLike)
    _MoveCursor(x, y, humanLike=useHuman, instant=not useHuman,
                curveFunc=curveFunc, duration=duration, durationRange=durationRange)
    _ClickPoint(MouseEventFlag.RightDown, MouseEventFlag.RightUp, waitTime, useHuman)


def DoubleClick(x: int, y: int, waitTime: float = OPERATION_WAIT_TIME,
                humanLike: Optional[bool] = None, curveFunc=None,
                duration: Optional[float] = None,
                durationRange: Optional[Tuple[float, float]] = None) -> None:
    """双击屏幕坐标 (x, y)。两次点击之间允许 0~1px 微动。"""
    useHuman = _UseHumanLike(humanLike)
    maxSysInterval = max(0.09, GetDoubleClickTime() / 1000.0 - 0.02)
    if useHuman:
        gap = _RandomInRange((0.08, min(0.24, maxSysInterval)), (0.08, 0.22))
    else:
        gap = max(0.03, min(maxSysInterval, GetDoubleClickTime() / 2200.0)
                  * random.uniform(0.85, 1.15))
    px, py = _MoveCursor(x, y, humanLike=useHuman, instant=not useHuman,
                         curveFunc=curveFunc, duration=duration, durationRange=durationRange)
    _ClickPoint(MouseEventFlag.LeftDown, MouseEventFlag.LeftUp, 0.0, useHuman)
    time.sleep(gap)
    if useHuman:
        px += random.choice([0, 0, 0, -1, 1])
        py += random.choice([0, 0, 0, -1, 1])
        send_mouse_move(px, py, no_coalesce=True, fallback=True)
    _ClickPoint(MouseEventFlag.LeftDown, MouseEventFlag.LeftUp, waitTime, useHuman)


def PressMouse(x: int, y: int, waitTime: float = OPERATION_WAIT_TIME,
               humanLike: Optional[bool] = None, curveFunc=None,
               duration: Optional[float] = None,
               durationRange: Optional[Tuple[float, float]] = None,
               jitter: Optional[int] = None) -> None:
    """按下左键（不抬起），与 ReleaseMouse 配对。"""
    tx, ty = _MoveCursor(x, y, humanLike=humanLike, curveFunc=curveFunc,
                duration=duration, durationRange=durationRange, jitter=jitter)
    _HumanPause(humanLike, (0.03, 0.09))
    _SendMouseButtonDown(MouseEventFlag.LeftDown)
    time.sleep(waitTime)


def ReleaseMouse(waitTime: float = OPERATION_WAIT_TIME) -> None:
    """抬起左键。"""
    _SendMouseButtonUp(MouseEventFlag.LeftUp)
    time.sleep(waitTime)


def RightPressMouse(x: int, y: int, waitTime: float = OPERATION_WAIT_TIME, humanLike: Optional[bool] = None,
    curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
    duration: Optional[float] = None, durationRange: Optional[Tuple[float, float]] = None,
    jitter: Optional[int] = None) -> None:
    """
        Press right mouse.
        x: int.
        y: int.
        waitTime: float.
        humanLike: bool, if True, move and press with human-like timing.
        curveFunc: callable, optional custom curve for human-like movement.
        duration: float, optional exact seconds for the mouse to reach x, y.
        durationRange: Tuple[float, float], optional random movement seconds.
    """
    tx, ty = _MoveCursor(x, y, waitTime=0, humanLike=humanLike,
        curveFunc=curveFunc, duration=duration, durationRange=durationRange, jitter=jitter
    )
    _HumanPause(humanLike, (0.03, 0.09))
    # MouseInput(tx, ty, MouseEventFlag.RightDown)
    _SendMouseButtonDown(MouseEventFlag.RightDown)
    time.sleep(waitTime)

def RightReleaseMouse(waitTime: float = OPERATION_WAIT_TIME) -> None:
    """
    Release right mouse.
    waitTime: float.
    """
    _SendMouseButtonUp(MouseEventFlag.RightUp)
    time.sleep(waitTime)

def _DragDropInternal(x1: int, y1: int, x2: int, y2: int,
                      downFlag: int, upFlag: int, moveSpeed: float = 1,
                      waitTime: float = OPERATION_WAIT_TIME,
                      humanLike: Optional[bool] = None, curveFunc=None,
                      duration: Optional[float] = None,
                      durationRange: Optional[Tuple[float, float]] = None,
                      jitter: Optional[int] = None) -> None:
    useHuman = _UseHumanLike(humanLike)
    # 第一段：移动到起点
    sx, sy = _MoveCursor(x1, y1, humanLike=useHuman, instant=not useHuman,
                curveFunc=curveFunc, duration=duration,
                durationRange=durationRange, jitter=jitter)
    _HumanPause(useHuman, (0.05, 0.14))
    _SendMouseButtonDown(downFlag)
    _HumanPause(useHuman, (0.06, 0.16))

    # 第二段：按住拖到终点（拟人时略慢更稳）
    dragRange = durationRange
    if useHuman and dragRange is None:
        dragRange = (max(0.25, HUMAN_MOUSE_MOVE_SECONDS[0] * 1.15),
                     max(0.45, HUMAN_MOUSE_MOVE_SECONDS[1] * 1.25))
    _MoveCursor(x2, y2, humanLike=useHuman, moveSpeed=moveSpeed, curveFunc=curveFunc, duration=duration,
                durationRange=dragRange, jitter=jitter)
    _HumanPause(useHuman, (0.05, 0.14))
    _SendMouseButtonUp(upFlag)
    time.sleep(waitTime)


def MiddlePressMouse(x: int, y: int, waitTime: float = OPERATION_WAIT_TIME, humanLike: Optional[bool] = None,
    curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
    duration: Optional[float] = None, durationRange: Optional[Tuple[float, float]] = None,
    jitter: Optional[int] = None) -> None:
    """
        Press middle mouse.
        x: int.
        y: int.
        waitTime: float.
        humanLike: bool, if True, move and press with human-like timing.
        curveFunc: callable, optional custom curve for human-like movement.
        duration: float, optional exact seconds for the mouse to reach x, y.
        durationRange: Tuple[float, float], optional random movement seconds.
    """
    tx, ty = _MoveCursor(x, y, waitTime=0, humanLike=humanLike,
        curveFunc=curveFunc, duration=duration, durationRange=durationRange, jitter=jitter
    )
    _HumanPause(humanLike, (0.03, 0.09))
    # MouseInput(tx, ty, MouseEventFlag.MiddleDown)
    _SendMouseButtonDown(MouseEventFlag.MiddleDown)
    time.sleep(waitTime)


def MiddleReleaseMouse(waitTime: float = OPERATION_WAIT_TIME) -> None:
    """
    Release middle mouse.
    waitTime: float.
    """
    _SendMouseButtonUp(MouseEventFlag.MiddleUp)
    time.sleep(waitTime)



def _ToVirtualDesktopNormalized(x: int, y: int) -> Tuple[int, int]:
    """
    将屏幕/虚拟桌面像素坐标 (x, y) 映射到 SendInput 绝对坐标所需的 [0, 65535] 空间。
    兼容多显示器（left/top 可能为负数）。
    """
    vrect = GetVirtualScreenRect()
    vw = max(1, vrect.width())
    vh = max(1, vrect.height())

    # Windows 文档对 MOUSEEVENTF_ABSOLUTE 的归一化约定
    if vw > 1:
        nx = int(round((x - vrect.left) * 65535.0 / (vw - 1)))
    else:
        nx = 0
    if vh > 1:
        ny = int(round((y - vrect.top) * 65535.0 / (vh - 1)))
    else:
        ny = 0

    nx = int(_Clamp(nx, 0, 65535))
    ny = int(_Clamp(ny, 0, 65535))
    return nx, ny


def _SendMouseMoveAbsolute(x: int, y: int, no_coalesce: bool = False) -> int:
    """
    L0 原语：发送单次绝对坐标鼠标移动。
    no_coalesce=True 时附带 MoveNoCoalesce，保留细粒度轨迹（拟人用）。
    """
    nx, ny = _ToVirtualDesktopNormalized(x, y)
    flags = MouseEventFlag.Move | MouseEventFlag.Absolute | MouseEventFlag.VirtualDesk
    if no_coalesce:
        flags |= MouseEventFlag.MoveNoCoalesce
    return SendInput(MouseInput(nx, ny, 0, flags))


def _SendMouseMoveRelative(dx: int, dy: int) -> int:
    """通过 SendInput 发送单次相对位移鼠标移动。"""
    if dx == 0 and dy == 0:
        return 0
    return SendInput(MouseInput(int(dx), int(dy), 0, MouseEventFlag.Move))


def MoveToBySendInput(x: int, y: int, moveSpeed: float = 1.0,
                      waitTime: float = OPERATION_WAIT_TIME,
                      humanLike: Optional[bool] = None,
                      curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
                      duration: Optional[float] = None,
                      durationRange: Optional[Tuple[float, float]] = None,
                      relative: bool = False) -> None:
    """与 MoveTo 等价，额外支持 relative=True（从当前光标相对位移）。"""
    if relative:
        sx, sy = GetCursorPos()
        x, y = sx + x, sy + y
    _MoveCursor(x, y, humanLike=humanLike, waitTime=waitTime, moveSpeed=moveSpeed,
                curveFunc=curveFunc, duration=duration, durationRange=durationRange)


def MoveTo(x: int, y: int, moveSpeed: float = 1, waitTime: float = OPERATION_WAIT_TIME,
           humanLike: Optional[bool] = None,
           curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
           duration: Optional[float] = None,
           durationRange: Optional[Tuple[float, float]] = None) -> None:
    """移动鼠标到 (x, y)。签名与原版完全兼容，内部统一走 _MoveCursor。"""
    _MoveCursor(x, y, humanLike=humanLike, waitTime=waitTime, moveSpeed=moveSpeed,
                curveFunc=curveFunc, duration=duration, durationRange=durationRange)


def DragDrop(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    moveSpeed: float = 1,
    waitTime: float = OPERATION_WAIT_TIME,
    humanLike: Optional[bool] = None,
    curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
    duration: Optional[float] = None,
    durationRange: Optional[Tuple[float, float]] = None,
    jitter: Optional[int] = None,
) -> None:
    """
        Simulate mouse left button drag from point x1, y1 drop to point x2, y2.
        x1: int.
        y1: int.
        x2: int.
        y2: int.
        moveSpeed: float, 1 normal speed, < 1 move slower, > 1 move faster.
        waitTime: float.
        humanLike: bool, if True, use human-like movement.
        curveFunc: callable, optional custom curve for human-like movement.
        duration: float, optional exact seconds for each mouse movement segment.
        durationRange: Tuple[float, float], optional random movement seconds.
    """
    _DragDropInternal(
        x1, y1, x2, y2,
        MouseEventFlag.LeftDown, MouseEventFlag.LeftUp,
        moveSpeed=moveSpeed, waitTime=waitTime, humanLike=humanLike,
        curveFunc=curveFunc, duration=duration, durationRange=durationRange, jitter=jitter
    )


def RightDragDrop(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    moveSpeed: float = 1,
    waitTime: float = OPERATION_WAIT_TIME,
    humanLike: Optional[bool] = None,
    curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
    duration: Optional[float] = None,
    durationRange: Optional[Tuple[float, float]] = None,
    jitter: Optional[int] = None,
) -> None:
    """
        Simulate mouse right button drag from point x1, y1 drop to point x2, y2.
        x1: int.
        y1: int.
        x2: int.
        y2: int.
        moveSpeed: float, 1 normal speed, < 1 move slower, > 1 move faster.
        waitTime: float.
        humanLike: bool, if True, use human-like movement.
        curveFunc: callable, optional custom curve for human-like movement.
        duration: float, optional exact seconds for each mouse movement segment.
        durationRange: Tuple[float, float], optional random movement seconds.
    """
    _DragDropInternal(
        x1, y1, x2, y2,
        MouseEventFlag.RightDown, MouseEventFlag.RightUp,
        moveSpeed=moveSpeed, waitTime=waitTime, humanLike=humanLike,
        curveFunc=curveFunc, duration=duration, durationRange=durationRange, jitter=jitter
    )


def MiddleDragDrop(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    moveSpeed: float = 1,
    waitTime: float = OPERATION_WAIT_TIME,
    humanLike: Optional[bool] = None,
    curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
    duration: Optional[float] = None,
    durationRange: Optional[Tuple[float, float]] = None,
    jitter: Optional[int] = None,
) -> None:
    """
        Simulate mouse middle button drag from point x1, y1 drop to point x2, y2.
        x1: int.
        y1: int.
        x2: int.
        y2: int.
        moveSpeed: float, 1 normal speed, < 1 move slower, > 1 move faster.
        waitTime: float.
        humanLike: bool, if True, use human-like movement.
        curveFunc: callable, optional custom curve for human-like movement.
        duration: float, optional exact seconds for each mouse movement segment.
        durationRange: Tuple[float, float], optional random movement seconds.
    """
    _DragDropInternal(
        x1, y1, x2, y2,
        MouseEventFlag.MiddleDown, MouseEventFlag.MiddleUp,
        moveSpeed=moveSpeed, waitTime=waitTime, humanLike=humanLike,
        curveFunc=curveFunc, duration=duration, durationRange=durationRange, jitter=jitter
    )


def WheelDown(wheelTimes: int = 1, interval: float = 0.05, waitTime: float = OPERATION_WAIT_TIME,
              humanLike: Optional[bool] = None,
              intervalRange: Optional[Tuple[float, float]] = None) -> None:
    """
    Simulate mouse wheel down.
    wheelTimes: int.
    interval: float.
    waitTime: float.
    """
    useHumanLike = _UseHumanLike(humanLike)
    for idx in range(wheelTimes):
        _SendMouseWheel(-WHEEL_DELTA)
        if idx < wheelTimes - 1:
            if useHumanLike:
                sleepSec = _RandomInRange(intervalRange, HUMAN_SCROLL_INTERVAL_SECONDS)
                if random.random() < 0.12:
                    sleepSec *= random.uniform(1.4, 2.0)
            else:
                sleepSec = max(0.01, interval * random.uniform(0.75, 1.3))
            time.sleep(sleepSec)
    time.sleep(waitTime)

def WheelUp(wheelTimes: int = 1, interval: float = 0.05, waitTime: float = OPERATION_WAIT_TIME,
            humanLike: Optional[bool] = None,
            intervalRange: Optional[Tuple[float, float]] = None) -> None:
    """
    Simulate mouse wheel up.
    wheelTimes: int.
    interval: float.
    waitTime: float.
    """
    useHumanLike = _UseHumanLike(humanLike)
    for idx in range(wheelTimes):
        _SendMouseWheel(WHEEL_DELTA)
        if idx < wheelTimes - 1:
            if useHumanLike:
                sleepSec = _RandomInRange(intervalRange, HUMAN_SCROLL_INTERVAL_SECONDS)
                if random.random() < 0.12:
                    sleepSec *= random.uniform(1.4, 2.0)
            else:
                sleepSec = max(0.01, interval * random.uniform(0.75, 1.3))
            time.sleep(sleepSec)
    time.sleep(waitTime)

def GetScreenSize() -> Tuple[int, int]:
    """
    Return Tuple[int, int], two ints tuple (width, height).
    """
    return _win32.get_screen_size()


def SetScreenSize(width: int, height: int) -> bool:
    """
    Return bool.
    """
    # the size of DEVMODEW structure is too big for wrapping in ctypes,
    # so I use bytearray to simulate the structure.
    devModeSize = 220
    dmSizeOffset = 68
    dmFieldsOffset = 72
    dmPelsWidthOffset = 172
    DM_PELSWIDTH = 0x00080000
    DM_PELSHEIGHT = 0x00100000
    DISP_CHANGE_SUCCESSFUL = 0
    devMode = bytearray(devModeSize)
    devMode[dmSizeOffset:dmSizeOffset+2] = struct.pack("<H", devModeSize)
    cDevMode = (ctypes.c_byte*devModeSize).from_buffer(devMode)
    if ctypes.windll.user32.EnumDisplaySettingsW(None, ctypes.wintypes.DWORD(-1), cDevMode):
        curWidth, curHeight = struct.unpack("<II", devMode[dmPelsWidthOffset:dmPelsWidthOffset+8])
        if curWidth == width and curHeight == height:
            return True
        devMode[dmFieldsOffset:dmFieldsOffset+4] = struct.pack("<I", DM_PELSWIDTH | DM_PELSHEIGHT)
        devMode[dmPelsWidthOffset:dmPelsWidthOffset+8] = struct.pack("<II", width, height)
        if ctypes.windll.user32.ChangeDisplaySettingsW(cDevMode, 0) == DISP_CHANGE_SUCCESSFUL:
            return True
    return False


def GetVirtualScreenSize() -> Tuple[int, int]:
    """
    Return Tuple[int, int], two ints tuple (width, height).
    """
    return _win32.get_virtual_screen_size()


def GetVirtualScreenRect() -> Rect:
    """
    获取整个虚拟桌面的矩形（包含所有显示器）
    Return the virtual desktop rectangle across all monitors.
    The left or top can be negative when a secondary monitor is placed there.
    """
    return _win32.get_virtual_screen_rect()


def IsPointInVirtualScreen(x: int, y: int) -> bool:
    """Return bool, True if the point is inside the virtual desktop."""
    return _win32.is_point_in_virtual_screen(x, y)


def GetMonitorsRect() -> List[Rect]:
    """
    获取多显示器的坐标
    Get monitors' rect.
    Return List[Rect].
    """
    MonitorEnumProc = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_size_t, ctypes.c_size_t, ctypes.POINTER(ctypes.wintypes.RECT), ctypes.c_size_t)
    rects = []

    def MonitorCallback(hMonitor: int, hdcMonitor: int, lprcMonitor: ctypes.POINTER(ctypes.wintypes.RECT), dwData: int):
        rect = Rect(lprcMonitor.contents.left, lprcMonitor.contents.top, lprcMonitor.contents.right, lprcMonitor.contents.bottom)
        rects.append(rect)
        return 1
    ret = ctypes.windll.user32.EnumDisplayMonitors(ctypes.c_void_p(0), ctypes.c_void_p(0), MonitorEnumProc(MonitorCallback), 0)
    return rects


def GetPixelColor(x: int, y: int, handle: int = 0) -> int:
    """
    Get pixel color of a native window.
    x: int.
    y: int.
    handle: int, the handle of a native window.
    Return int, the bgr value of point (x,y).
    r = bgr & 0x0000FF
    g = (bgr & 0x00FF00) >> 8
    b = (bgr & 0xFF0000) >> 16
    If handle is 0, get pixel from Desktop window(root control).
    Note:
    Not all devices support GetPixel.
    An application should call GetDeviceCaps to determine whether a specified device supports this function.
    For example, console window doesn't support.
    """
    hdc = ctypes.windll.user32.GetWindowDC(ctypes.c_void_p(handle))
    bgr = ctypes.windll.gdi32.GetPixel(hdc, x, y)
    ctypes.windll.user32.ReleaseDC(ctypes.c_void_p(handle), ctypes.c_void_p(hdc))
    return bgr


def HighlightRect(rect: Rect, duration: float = 1.0, color: int = 0x000000FF, thickness: int = 3) -> bool:
    """
    Draw a temporary rectangle on the desktop for visual debugging.
    rect: Rect, screen coordinates.
    duration: float, seconds to keep the rectangle visible.
    color: int, COLORREF value, default red.
    thickness: int, pen width in pixels.
    Return bool, True if drawing succeeds.
    """
    if rect.isempty():
        return False
    hdc = ctypes.windll.user32.GetDC(ctypes.c_void_p(0))
    if not hdc:
        return False
    pen = ctypes.windll.gdi32.CreatePen(PS_SOLID, thickness, color)
    brush = ctypes.windll.gdi32.GetStockObject(NULL_BRUSH)
    oldPen = ctypes.windll.gdi32.SelectObject(ctypes.c_void_p(hdc), ctypes.c_void_p(pen))
    oldBrush = ctypes.windll.gdi32.SelectObject(ctypes.c_void_p(hdc), ctypes.c_void_p(brush))
    ctypes.windll.gdi32.Rectangle(ctypes.c_void_p(hdc), rect.left, rect.top, rect.right, rect.bottom)
    if duration > 0:
        time.sleep(duration)
        ctypes.windll.user32.InvalidateRect(ctypes.c_void_p(0), None, True)
    if oldBrush:
        ctypes.windll.gdi32.SelectObject(ctypes.c_void_p(hdc), ctypes.c_void_p(oldBrush))
    if oldPen:
        ctypes.windll.gdi32.SelectObject(ctypes.c_void_p(hdc), ctypes.c_void_p(oldPen))
    if pen:
        ctypes.windll.gdi32.DeleteObject(ctypes.c_void_p(pen))
    ctypes.windll.user32.ReleaseDC(ctypes.c_void_p(0), ctypes.c_void_p(hdc))
    return True


def MessageBox(content: str, title: str, flags: int = MB.Ok) -> int:
    """
    MessageBox from Win32.
    content: str.
    title: str.
    flags: int, a value or some combined values in class `MB`.
    Return int, a value in MB whose name starts with Id, such as MB.IdOk
    """
    return ctypes.windll.user32.MessageBoxW(ctypes.c_void_p(0), ctypes.c_wchar_p(content), ctypes.c_wchar_p(title), ctypes.c_uint(flags))


def SetForegroundWindow(handle: int) -> bool:
    """
    SetForegroundWindow from Win32.
    handle: int, the handle of a native window.
    Return bool, True if succeed otherwise False.
    """
    return _win32.set_foreground_window(handle)


def BringWindowToTop(handle: int) -> bool:
    """
    BringWindowToTop from Win32.
    handle: int, the handle of a native window.
    Return bool, True if succeed otherwise False.
    """
    return _win32.bring_window_to_top(handle)


def SwitchToThisWindow(handle: int) -> None:
    """
    SwitchToThisWindow from Win32.
    handle: int, the handle of a native window.
    """
    ctypes.windll.user32.SwitchToThisWindow(ctypes.c_void_p(handle), ctypes.c_int(1))  # void function, no return


def GetAncestor(handle: int, flag: int) -> int:
    """
    GetAncestor from Win32.
    handle: int, the handle of a native window.
    index: int, a value in class `GAFlag`.
    Return int, a native window handle.
    """
    return ctypes.windll.user32.GetAncestor(ctypes.c_void_p(handle), ctypes.c_int(flag))


def IsTopLevelWindow(handle: int) -> bool:
    """
    IsTopLevelWindow from Win32.
    handle: int, the handle of a native window.
    Return bool.
    Only available on Windows 7 or Higher.
    """
    return bool(ctypes.windll.user32.IsTopLevelWindow(ctypes.c_void_p(handle)))


def IsWindow(handle: int) -> bool:
    """
    IsWindow from Win32.
    handle: int, a native window handle.
    Return bool.
    """
    return bool(_user32.IsWindow(handle))


def GetWindowLong(handle: int, index: int) -> int:
    """
    GetWindowLong from Win32.
    handle: int, the handle of a native window.
    index: int.
    """
    return ctypes.windll.user32.GetWindowLongW(ctypes.c_void_p(handle), ctypes.c_int(index))


def SetWindowLong(handle: int, index: int, value: int) -> int:
    """
    SetWindowLong from Win32.
    handle: int, the handle of a native window.
    index: int.
    value: int.
    Return int, the previous value before set.
    """
    return ctypes.windll.user32.SetWindowLongW(ctypes.c_void_p(handle), index, value)


def IsIconic(handle: int) -> bool:
    """
    IsIconic from Win32.
    Determine whether a native window is minimized.
    handle: int, the handle of a native window.
    Return bool.
    """
    return bool(ctypes.windll.user32.IsIconic(ctypes.c_void_p(handle)))


def IsZoomed(handle: int) -> bool:
    """
    IsZoomed from Win32.
    Determine whether a native window is maximized.
    handle: int, the handle of a native window.
    Return bool.
    """
    return bool(ctypes.windll.user32.IsZoomed(ctypes.c_void_p(handle)))


def IsWindowVisible(handle: int) -> bool:
    """
    IsWindowVisible from Win32.
    handle: int, the handle of a native window.
    Return bool.
    """
    return bool(ctypes.windll.user32.IsWindowVisible(ctypes.c_void_p(handle)))


def ShowWindow(handle: int, cmdShow: int) -> bool:
    """
    ShowWindow from Win32.
    handle: int, the handle of a native window.
    cmdShow: int, a value in clas `SW`.
    Return bool, True if the window was visible before the call, otherwise False.
    This return value does not indicate whether the requested state change succeeded.
    """
    return bool(ctypes.windll.user32.ShowWindow(ctypes.c_void_p(handle), ctypes.c_int(cmdShow)))


def ActivateNativeWindow(handle: int, waitTime: float = OPERATION_WAIT_TIME) -> bool:
    """
    Restore and foreground a native window handle.
    """
    if not handle:
        return False
    restored = ShowWindow(handle, SW.Restore)
    foreground = SetForegroundWindow(handle)
    time.sleep(waitTime)
    return bool(restored or foreground)


def MoveWindow(handle: int, x: int, y: int, width: int, height: int, repaint: int = 1) -> bool:
    """
    MoveWindow from Win32.
    handle: int, the handle of a native window.
    x: int.
    y: int.
    width: int.
    height: int.
    repaint: int, use 1 or 0.
    Return bool, True if succeed otherwise False.
    """
    return bool(ctypes.windll.user32.MoveWindow(ctypes.c_void_p(handle), ctypes.c_int(x), ctypes.c_int(y), ctypes.c_int(width), ctypes.c_int(height), ctypes.c_int(repaint)))


def SetWindowPos(handle: int, hWndInsertAfter: int, x: int, y: int, width: int, height: int, flags: int) -> bool:
    """
    SetWindowPos from Win32.
    handle: int, the handle of a native window.
    hWndInsertAfter: int, a value whose name starts with 'HWND' in class SWP.
    x: int.
    y: int.
    width: int.
    height: int.
    flags: int, values whose name starts with 'SWP' in class `SWP`.
    Return bool, True if succeed otherwise False.
    """
    return bool(ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(handle), ctypes.c_void_p(hWndInsertAfter), ctypes.c_int(x), ctypes.c_int(y), ctypes.c_int(width), ctypes.c_int(height), ctypes.c_uint(flags)))


def SetWindowTopmost(handle: int, isTopmost: bool) -> bool:
    """
    handle: int, the handle of a native window.
    isTopmost: bool
    Return bool, True if succeed otherwise False.
    """
    topValue = SWP.HWND_Topmost if isTopmost else SWP.HWND_NoTopmost
    return SetWindowPos(handle, topValue, 0, 0, 0, 0, SWP.SWP_NoSize | SWP.SWP_NoMove)


def GetWindowText(handle: int) -> str:
    """
    GetWindowText from Win32.
    handle: int, the handle of a native window.
    Return str.
    """
    arrayType = ctypes.c_wchar * MAX_PATH
    values = arrayType()
    ctypes.windll.user32.GetWindowTextW(ctypes.c_void_p(handle), values, ctypes.c_int(MAX_PATH))
    return values.value


def GetWindowClassName(handle: int) -> str:
    """
    GetClassName from Win32.
    handle: int, a native window handle.
    Return str.
    """
    values = ctypes.create_unicode_buffer(MAX_PATH)
    length = _user32.GetClassNameW(ctypes.c_void_p(handle), values, len(values))
    return values.value if length else ''


def GetWindowProcessId(handle: int) -> int:
    """
    GetWindowThreadProcessId from Win32.
    handle: int, a native window handle.
    Return the owning process id, or 0 when it cannot be queried.
    """
    processId = ctypes.wintypes.DWORD()
    _user32.GetWindowThreadProcessId(ctypes.c_void_p(handle), ctypes.byref(processId))
    return int(processId.value)


_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_TOKEN_QUERY = 0x0008
_TOKEN_INTEGRITY_LEVEL = 25


class _SidAndAttributes(ctypes.Structure):
    _fields_ = [
        ('Sid', ctypes.c_void_p),
        ('Attributes', ctypes.wintypes.DWORD),
    ]


class _TokenMandatoryLabel(ctypes.Structure):
    _fields_ = [
        ('Label', _SidAndAttributes),
    ]


def GetProcessIntegrityLevel(processId: Optional[int] = None) -> Optional[int]:
    """
    获取进程完整性级别 RID。

    processId 为 None 时获取当前 Python 进程。无法读取令牌信息时返回 None。
    常见值：0x1000（低）、0x2000（中）、0x3000（高）、0x4000（系统）。
    """
    kernel32 = ctypes.windll.kernel32
    advapi32 = ctypes.windll.advapi32
    closeProcess = False
    if processId is None:
        processHandle = kernel32.GetCurrentProcess()
    else:
        processHandle = kernel32.OpenProcess(
            _PROCESS_QUERY_LIMITED_INFORMATION,
            False,
            ctypes.wintypes.DWORD(processId),
        )
        closeProcess = bool(processHandle)
    if not processHandle:
        return None

    tokenHandle = ctypes.c_void_p()
    try:
        if not advapi32.OpenProcessToken(
                ctypes.c_void_p(processHandle),
                _TOKEN_QUERY,
                ctypes.byref(tokenHandle)):
            return None
        try:
            requiredSize = ctypes.wintypes.DWORD()
            advapi32.GetTokenInformation(
                tokenHandle,
                _TOKEN_INTEGRITY_LEVEL,
                None,
                0,
                ctypes.byref(requiredSize),
            )
            if requiredSize.value == 0:
                return None
            buffer = ctypes.create_string_buffer(requiredSize.value)
            if not advapi32.GetTokenInformation(
                    tokenHandle,
                    _TOKEN_INTEGRITY_LEVEL,
                    buffer,
                    requiredSize,
                    ctypes.byref(requiredSize)):
                return None
            label = ctypes.cast(
                buffer,
                ctypes.POINTER(_TokenMandatoryLabel),
            ).contents
            sid = label.Label.Sid
            if not sid:
                return None
            advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
            subAuthorityCount = advapi32.GetSidSubAuthorityCount(ctypes.c_void_p(sid))
            if not subAuthorityCount or subAuthorityCount.contents.value == 0:
                return None
            advapi32.GetSidSubAuthority.restype = ctypes.POINTER(ctypes.wintypes.DWORD)
            integrityLevel = advapi32.GetSidSubAuthority(
                ctypes.c_void_p(sid),
                subAuthorityCount.contents.value - 1,
            )
            return int(integrityLevel.contents.value) if integrityLevel else None
        finally:
            kernel32.CloseHandle(tokenHandle)
    finally:
        if closeProcess:
            kernel32.CloseHandle(ctypes.c_void_p(processHandle))


def CanManageNativeWindow(handle: int) -> Optional[bool]:
    """
    判断当前进程是否具备管理目标 HWND 的完整性级别。

    返回 False 表示目标进程完整性更高，Windows UIPI 会拒绝部分窗口管理操作；
    返回 None 表示无法读取完整性级别，此时由实际 Win32 API 决定是否可操作。
    """
    processId = GetWindowProcessId(handle)
    if not processId:
        return None
    currentIntegrity = GetProcessIntegrityLevel()
    targetIntegrity = GetProcessIntegrityLevel(processId)
    if currentIntegrity is None or targetIntegrity is None:
        return None
    return currentIntegrity >= targetIntegrity


def SetWindowText(handle: int, text: str) -> bool:
    """
    SetWindowText from Win32.
    handle: int, the handle of a native window.
    text: str.
    Return bool, True if succeed otherwise False.
    """
    return bool(ctypes.windll.user32.SetWindowTextW(ctypes.c_void_p(handle), ctypes.c_wchar_p(text)))


def GetEditText(handle: int) -> str:
    """
    Get text of a native Win32 Edit.
    handle: int, the handle of a native window.
    Return str.
    """
    textLen = SendMessage(handle, WM_GETTEXTLENGTH, 0, 0) + 1
    arrayType = ctypes.c_wchar * textLen
    values = arrayType()
    SendMessage(handle, WM_GETTEXT, textLen, ctypes.addressof(values))
    return values.value


def GetConsoleOriginalTitle() -> str:
    """
    GetConsoleOriginalTitle from Win32.
    Return str.
    Only available on Windows Vista or higher.
    """
    if IsNT6orHigher:
        arrayType = ctypes.c_wchar * MAX_PATH
        values = arrayType()
        ctypes.windll.kernel32.GetConsoleOriginalTitleW(values, ctypes.c_uint(MAX_PATH))
        return values.value
    else:
        raise RuntimeError('GetConsoleOriginalTitle is not supported on Windows XP or lower.')


def GetConsoleTitle() -> str:
    """
    GetConsoleTitle from Win32.
    Return str.
    """
    arrayType = ctypes.c_wchar * MAX_PATH
    values = arrayType()
    ctypes.windll.kernel32.GetConsoleTitleW(values, ctypes.c_uint(MAX_PATH))
    return values.value


def SetConsoleTitle(text: str) -> bool:
    """
    SetConsoleTitle from Win32.
    text: str.
    Return bool, True if succeed otherwise False.
    """
    return bool(ctypes.windll.kernel32.SetConsoleTitleW(ctypes.c_wchar_p(text)))


def GetForegroundWindow() -> int:
    """
    GetForegroundWindow from Win32.
    Return int, the native handle of the foreground window.
    """
    return _win32.get_foreground_window()


_DWMWA_EXTENDED_FRAME_BOUNDS = 9
_dwmapi = None

def _get_dwmapi():
    """懒加载 dwmapi 单例：整个进程只创建一次 WinDLL 并配置 restype。"""
    global _dwmapi
    if _dwmapi is None:
        dll = ctypes.WinDLL('dwmapi')
        dll.DwmIsCompositionEnabled.restype = ctypes.HRESULT
        dll.DwmGetWindowAttribute.restype = ctypes.HRESULT
        _dwmapi = dll          # 配置完成后再发布
    return _dwmapi


def DwmIsCompositionEnabled() -> bool:
    """
    DwmIsCompositionEnabled from dwmapi.
    Return bool.
    """
    try:
        isEnabled = ctypes.wintypes.BOOL()
        hr = _get_dwmapi().DwmIsCompositionEnabled(ctypes.byref(isEnabled))
        return bool(isEnabled.value) if hr == S_OK else False
    except Exception:
        return False


def DwmGetWindowExtendFrameBounds(handle: int) -> Optional[Rect]:
    """
    Get Native Window Rect without invisible resize borders.
    Return Rect or None. If handle is not top level, return None.
    """
    try:
        rect = ctypes.wintypes.RECT()
        hr = _get_dwmapi().DwmGetWindowAttribute(
            ctypes.c_void_p(handle),
            _DWMWA_EXTENDED_FRAME_BOUNDS,
            ctypes.byref(rect),
            ctypes.sizeof(ctypes.wintypes.RECT),
        )
        if hr == S_OK:
            return Rect(rect.left, rect.top, rect.right, rect.bottom)
        return None
    except Exception:
        return None


def GetWindowRect(handle: int) -> Optional[Rect]:
    """
    GetWindowRect from user32.
    Return RECT.
    """
    rect = ctypes.wintypes.RECT()
    success = _user32.GetWindowRect(ctypes.c_void_p(handle), ctypes.byref(rect))
    if success:
        return Rect(rect.left, rect.top, rect.right, rect.bottom)
    return None


def _CaptureScreenRegionToBitmap(left: int, top: int, width: int, height: int) -> Optional['Bitmap']:
    """Capture a screen region with GDI without requiring a UI Automation control."""
    if width <= 0 or height <= 0:
        return None
    screenDc = _user32.GetDC(ctypes.c_void_p(0))
    if not screenDc:
        return None
    memoryDc = ctypes.windll.gdi32.CreateCompatibleDC(ctypes.c_void_p(screenDc))
    bitmapHandle = ctypes.windll.gdi32.CreateCompatibleBitmap(
        ctypes.c_void_p(screenDc), width, height)
    if not memoryDc or not bitmapHandle:
        if bitmapHandle:
            ctypes.windll.gdi32.DeleteObject(ctypes.c_void_p(bitmapHandle))
        if memoryDc:
            ctypes.windll.gdi32.DeleteDC(ctypes.c_void_p(memoryDc))
        _user32.ReleaseDC(ctypes.c_void_p(0), ctypes.c_void_p(screenDc))
        return None

    oldBitmap = ctypes.windll.gdi32.SelectObject(
        ctypes.c_void_p(memoryDc), ctypes.c_void_p(bitmapHandle))
    try:
        copied = ctypes.windll.gdi32.BitBlt(
            ctypes.c_void_p(memoryDc),
            0,
            0,
            width,
            height,
            ctypes.c_void_p(screenDc),
            left,
            top,
            0x00CC0020,  # SRCCOPY
        )
        if not copied:
            return None
        cbmp = _DllClient.instance().dll.BitmapFromHBITMAP(
            ctypes.c_size_t(bitmapHandle), 0, 0, 0, 0)
        return Bitmap._FromGdiplusBitmap(cbmp)
    finally:
        ctypes.windll.gdi32.SelectObject(
            ctypes.c_void_p(memoryDc), ctypes.c_void_p(oldBitmap))
        ctypes.windll.gdi32.DeleteObject(ctypes.c_void_p(bitmapHandle))
        ctypes.windll.gdi32.DeleteDC(ctypes.c_void_p(memoryDc))
        _user32.ReleaseDC(ctypes.c_void_p(0), ctypes.c_void_p(screenDc))


def CaptureWindowToBitmap(handle: int, offscreen: bool = True,
                          fallbackToScreen: bool = True,
                          fullContent: bool = True) -> Optional['Bitmap']:
    """
    Capture a native window by HWND without requiring UI Automation.

    ``offscreen=True`` tries ``PrintWindow`` first. When that fails and
    ``fallbackToScreen=True``, the current visible screen region is captured
    with GDI instead.
    """
    if not IsWindow(handle):
        return None
    if offscreen:
        bitmap = Bitmap.FromWindowOffscreen(handle, fullContent=fullContent)
        if bitmap or not fallbackToScreen:
            return bitmap

    rect = GetWindowRect(handle)
    if rect is None:
        return None
    return _CaptureScreenRegionToBitmap(
        rect.left, rect.top, rect.width(), rect.height())


def IsDesktopLocked() -> bool:
    """
    Check if desktop is locked.
    Return bool.
    Desktop is locked if press Win+L, Ctrl+Alt+Del or in remote desktop mode.
    """
    isLocked = False
    desk = ctypes.windll.user32.OpenDesktopW(ctypes.c_wchar_p('Default'), ctypes.c_uint(0), ctypes.c_int(0), ctypes.c_uint(0x0100))  # DESKTOP_SWITCHDESKTOP = 0x0100
    if desk:
        isLocked = not ctypes.windll.user32.SwitchDesktop(ctypes.c_void_p(desk))
        ctypes.windll.user32.CloseDesktop(ctypes.c_void_p(desk))
    return isLocked


def PlayWaveFile(filePath: str = r'C:\Windows\Media\notify.wav', isAsync: bool = False, isLoop: bool = False) -> bool:
    """
    Call PlaySound from Win32.
    filePath: str, if emtpy, stop playing the current sound.
    isAsync: bool, if True, the sound is played asynchronously and returns immediately.
    isLoop: bool, if True, the sound plays repeatedly until PlayWaveFile(None) is called again, must also set isAsync to True.
    Return bool, True if succeed otherwise False.
    """
    if filePath:
        SND_ASYNC = 0x0001
        SND_NODEFAULT = 0x0002
        SND_LOOP = 0x0008
        SND_FILENAME = 0x20000
        flags = SND_NODEFAULT | SND_FILENAME
        if isAsync:
            flags |= SND_ASYNC
        if isLoop:
            flags |= SND_LOOP
            flags |= SND_ASYNC
        return bool(ctypes.windll.winmm.PlaySoundW(ctypes.c_wchar_p(filePath), ctypes.c_void_p(0), ctypes.c_uint(flags)))
    else:
        return bool(ctypes.windll.winmm.PlaySoundW(ctypes.c_wchar_p(0), ctypes.c_void_p(0), ctypes.c_uint(0)))


def IsProcess64Bit(processId: int) -> Optional[bool]:
    """
    Return True if process is 64 bit.
    Return False if process is 32 bit.
    Return None if unknown, maybe caused by having no access right to the process.
    """
    try:
        IsWow64Process = ctypes.windll.kernel32.IsWow64Process
    except Exception as ex:
        return False
    hProcess = ctypes.windll.kernel32.OpenProcess(0x1000, 0, processId)  # PROCESS_QUERY_INFORMATION=0x0400,PROCESS_QUERY_LIMITED_INFORMATION=0x1000
    if hProcess:
        hProcess = ctypes.c_void_p(hProcess)
        isWow64 = ctypes.wintypes.BOOL()
        if IsWow64Process(hProcess, ctypes.byref(isWow64)):
            ctypes.windll.kernel32.CloseHandle(hProcess)
            return not isWow64
        else:
            ctypes.windll.kernel32.CloseHandle(hProcess)
    return None


def IsUserAnAdmin() -> bool:
    """
    IsUserAnAdmin from Win32.
    Return bool.
    Minimum supported OS: Windows XP, Windows Server 2003
    """
    return bool(ctypes.windll.shell32.IsUserAnAdmin()) if IsNT6orHigher else True


def RunScriptAsAdmin(argv: List[str], workingDirectory: str = None, showFlag: int = SW.ShowNormal) -> bool:
    """
    Run a python script as administrator.
    System will show a popup dialog askes you whether to elevate as administrator if UAC is enabled.
    argv: List[str], a str list like sys.argv, argv[0] is the script file, argv[1:] are other arguments.
    workingDirectory: str, the working directory for the script file.
    showFlag: int, a value in class `SW`.
    Return bool, True if succeed.
    """
    args = shlex.join(argv)
    return ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, args, workingDirectory, showFlag) > 32


_EXTENDED_KEYS = {
    Keys.VK_RCONTROL, Keys.VK_RMENU, Keys.VK_LWIN, Keys.VK_RWIN, Keys.VK_APPS,
    Keys.VK_INSERT, Keys.VK_DELETE, Keys.VK_HOME, Keys.VK_END,
    Keys.VK_PRIOR, Keys.VK_NEXT, Keys.VK_LEFT, Keys.VK_RIGHT, Keys.VK_UP, Keys.VK_DOWN,
    Keys.VK_NUMLOCK, Keys.VK_CANCEL, Keys.VK_SNAPSHOT, Keys.VK_DIVIDE,
}

def SendKeyEvent(key: int, keyUp: bool = False, *,
                 scan: Optional[int] = None,
                 extended: Optional[bool] = None,
                 useScanCode: bool = False) -> bool:
    """
    低层按键事件：只发一次 down 或 up，返回是否成功注入。
    useScanCode=True 走纯扫描码（wVk=0 + KeyScanCode），兼容只认扫描码的程序。
    """
    sc = _VKtoSC(key) if scan is None else int(scan)
    isExt = (key in _EXTENDED_KEYS) if extended is None else bool(extended)
    flags = KeyboardEventFlag.KeyUp if keyUp else KeyboardEventFlag.KeyDown
    if isExt:
        flags |= KeyboardEventFlag.ExtendedKey
    if useScanCode and sc:
        flags |= KeyboardEventFlag.KeyScanCode
        # 扫描码模式下 wVk 必须为 0，扩展性由 ExtendedKey 标志表达，去掉 0x100 前缀
        return SendInput(KeyboardInput(0, sc & 0xFF, flags)) == 1
    return SendInput(KeyboardInput(key, sc, flags)) == 1

def PressKey(key: int, waitTime: float = OPERATION_WAIT_TIME,
             humanLike: Optional[bool] = None) -> bool:
    """按下（不抬起），与 ReleaseKey 配对。签名与原版完全兼容。"""
    _HumanPause(humanLike, (0.015, 0.05))
    ok = SendKeyEvent(key, keyUp=False)
    time.sleep(waitTime)
    return ok

def ReleaseKey(key: int, waitTime: float = OPERATION_WAIT_TIME,
               humanLike: Optional[bool] = None) -> bool:
    """抬起按键。"""
    _HumanPause(humanLike, (0.015, 0.045))
    ok = SendKeyEvent(key, keyUp=True)
    time.sleep(waitTime)
    return ok

def ClickKey(key: int, holdTime: float = 0.02,
             waitTime: float = OPERATION_WAIT_TIME,
             humanLike: Optional[bool] = None) -> bool:
    """完整单击一次按键（按下+抬起）——你原本想让 PressKey 做的事放这里。"""
    down = PressKey(key, waitTime=0, humanLike=humanLike)
    time.sleep(max(0.0, holdTime))
    up = ReleaseKey(key, waitTime=waitTime, humanLike=humanLike)
    return bool(down and up)

def IsKeyPressed(key: int) -> bool:
    """
    key: int, a value in class `Keys`.
    Return bool.
    """
    state = ctypes.windll.user32.GetAsyncKeyState(key)
    return bool(state & 0x8000)

def SendUnicodeChar(char: str, charMode: bool = True) -> int:
    """
    Type a single unicode char.
    char: str, len(char) must equal to 1.
    charMode: bool, if False, the char typied is depend on the input method if a input method is on.
    Return int, the number of events that it successfully inserted into the keyboard or mouse input stream.
                If the function returns zero, the input was already blocked by another thread.
    """
    if charMode:
        vk = 0
        scan = ord(char)
        flag = KeyboardEventFlag.KeyUnicode
    else:
        res = ctypes.windll.user32.VkKeyScanW(ctypes.wintypes.WCHAR(char))
        if (res >> 8) & 0xFF == 0:
            vk = res & 0xFF
            scan = 0
            flag = 0
        else:
            vk = 0
            scan = ord(char)
            flag = KeyboardEventFlag.KeyUnicode
    return SendInput(KeyboardInput(vk, scan, flag | KeyboardEventFlag.KeyDown),
                     KeyboardInput(vk, scan, flag | KeyboardEventFlag.KeyUp))


def SendKey(text: str, interval: float = 0.01, waitTime: float = OPERATION_WAIT_TIME,
             charMode: bool = True, debug: bool = False,
             humanLike: Optional[bool] = None,
             intervalRange: Optional[Tuple[float, float]] = None,
             errorRate: float = 0.0) -> None:
    """
    Simulate typing keys on keyboard.
    text: str, keys to type.
    interval: float, seconds between keys.
    waitTime: float.
    charMode: bool, if False, the text typed is depend on the input method if a input method is on.
    debug: bool, if True, print the keys.
    humanLike: bool, if True, use random key intervals.
    intervalRange: Tuple[float, float], optional random interval range for humanLike.
    errorRate: float, low probability typo simulation for plain alphabetic characters.
    Examples:
    {Ctrl}, {Delete} ... are special keys' name in SpecialKeyNames.
    SendKey('{Ctrl}a{Delete}{Ctrl}v{Ctrl}s{Ctrl}{Shift}s{Win}e{PageDown}') #press Ctrl+a, Delete, Ctrl+v, Ctrl+s, Ctrl+Shift+s, Win+e, PageDown
    SendKey('{Ctrl}(AB)({Shift}(123))') #press Ctrl+A+B, type '(', press Shift+1+2+3, type ')', if '()' follows a hold key, hold key won't release until ')'
    SendKey('{Ctrl}{a 3}') #press Ctrl+a at the same time, release Ctrl+a, then type 'a' 2 times
    SendKey('{a 3}{B 5}') #type 'a' 3 times, type 'B' 5 times
    SendKey('{{}Hello{}}abc {a}{b}{c} test{} 3}{!}{a} (){(}{)}') #type: '{Hello}abc abc test}}}!a ()()'
    SendKey('0123456789{Enter}')
    SendKey('ABCDEFGHIJKLMNOPQRSTUVWXYZ{Enter}')
    SendKey('abcdefghijklmnopqrstuvwxyz{Enter}')
    SendKey('`~!@#$%^&*()-_=+{Enter}')
    SendKey('[]{{}{}}\\|;:\'\",<.>/?{Enter}')
    """
    holdKeys = ('WIN', 'LWIN', 'RWIN', 'SHIFT', 'LSHIFT', 'RSHIFT', 'CTRL', 'CONTROL', 'LCTRL', 'RCTRL', 'LCONTROL', 'LCONTROL', 'ALT', 'LALT', 'RALT')
    keys = []
    printKeys = []
    i = 0
    insertIndex = 0
    length = len(text)
    hold = False
    include = False
    lastKeyValue = None
    while True:
        if text[i] == '{':
            rindex = text.find('}', i)
            if rindex == i + 1:  # {}}
                rindex = text.find('}', i + 2)
            if rindex == -1:
                raise ValueError('"{" or "{}" is not valid, use "{{}" for "{", use "{}}" for "}"')
            keyStr = text[i + 1:rindex]
            key = [it for it in keyStr.split(' ') if it]
            if not key:
                raise ValueError('"{}" is not valid, use "{{Space}}" or " " for " "'.format(text[i:rindex + 1]))
            if (len(key) == 2 and not key[1].isdigit()) or len(key) > 2:
                raise ValueError('"{}" is not valid'.format(text[i:rindex + 1]))
            upperKey = key[0].upper()
            count = 1
            if len(key) > 1:
                count = int(key[1])
            for _j in range(count):
                if hold:
                    if upperKey in SpecialKeyNames:
                        keyValue = SpecialKeyNames[upperKey]
                        if type(lastKeyValue) == type(keyValue) and lastKeyValue == keyValue:
                            insertIndex += 1
                        printKeys.insert(insertIndex, (key[0], 'KeyDown | ExtendedKey'))
                        printKeys.insert(insertIndex + 1, (key[0], 'KeyUp | ExtendedKey'))
                        keys.insert(insertIndex, (keyValue, KeyboardEventFlag.KeyDown | KeyboardEventFlag.ExtendedKey))
                        keys.insert(insertIndex + 1, (keyValue, KeyboardEventFlag.KeyUp | KeyboardEventFlag.ExtendedKey))
                        lastKeyValue = keyValue
                    elif key[0] in CharacterCodes:
                        keyValue = CharacterCodes[key[0]]
                        if type(lastKeyValue) == type(keyValue) and lastKeyValue == keyValue:
                            insertIndex += 1
                        printKeys.insert(insertIndex, (key[0], 'KeyDown | ExtendedKey'))
                        printKeys.insert(insertIndex + 1, (key[0], 'KeyUp | ExtendedKey'))
                        keys.insert(insertIndex, (keyValue, KeyboardEventFlag.KeyDown | KeyboardEventFlag.ExtendedKey))
                        keys.insert(insertIndex + 1, (keyValue, KeyboardEventFlag.KeyUp | KeyboardEventFlag.ExtendedKey))
                        lastKeyValue = keyValue
                    else:
                        printKeys.insert(insertIndex, (key[0], 'UnicodeChar'))
                        keys.insert(insertIndex, (key[0], 'UnicodeChar'))
                        lastKeyValue = key[0]
                    if include:
                        insertIndex += 1
                    else:
                        if upperKey in holdKeys:
                            insertIndex += 1
                        else:
                            hold = False
                else:
                    if upperKey in SpecialKeyNames:
                        keyValue = SpecialKeyNames[upperKey]
                        printKeys.append((key[0], 'KeyDown | ExtendedKey'))
                        printKeys.append((key[0], 'KeyUp | ExtendedKey'))
                        keys.append((keyValue, KeyboardEventFlag.KeyDown | KeyboardEventFlag.ExtendedKey))
                        keys.append((keyValue, KeyboardEventFlag.KeyUp | KeyboardEventFlag.ExtendedKey))
                        lastKeyValue = keyValue
                        if upperKey in holdKeys:
                            hold = True
                            insertIndex = len(keys) - 1
                        else:
                            hold = False
                    else:
                        printKeys.append((key[0], 'UnicodeChar'))
                        keys.append((key[0], 'UnicodeChar'))
                        lastKeyValue = key[0]
            i = rindex + 1
        elif text[i] == '(':
            if hold:
                include = True
            else:
                printKeys.append((text[i], 'UnicodeChar'))
                keys.append((text[i], 'UnicodeChar'))
                lastKeyValue = text[i]
            i += 1
        elif text[i] == ')':
            if hold:
                include = False
                hold = False
            else:
                printKeys.append((text[i], 'UnicodeChar'))
                keys.append((text[i], 'UnicodeChar'))
                lastKeyValue = text[i]
            i += 1
        else:
            if hold:
                if text[i] in CharacterCodes:
                    keyValue = CharacterCodes[text[i]]
                    if include and type(lastKeyValue) == type(keyValue) and lastKeyValue == keyValue:
                        insertIndex += 1
                    printKeys.insert(insertIndex, (text[i], 'KeyDown | ExtendedKey'))
                    printKeys.insert(insertIndex + 1, (text[i], 'KeyUp | ExtendedKey'))
                    keys.insert(insertIndex, (keyValue, KeyboardEventFlag.KeyDown | KeyboardEventFlag.ExtendedKey))
                    keys.insert(insertIndex + 1, (keyValue, KeyboardEventFlag.KeyUp | KeyboardEventFlag.ExtendedKey))
                    lastKeyValue = keyValue
                else:
                    printKeys.append((text[i], 'UnicodeChar'))
                    keys.append((text[i], 'UnicodeChar'))
                    lastKeyValue = text[i]
                if include:
                    insertIndex += 1
                else:
                    hold = False
            else:
                printKeys.append((text[i], 'UnicodeChar'))
                keys.append((text[i], 'UnicodeChar'))
                lastKeyValue = text[i]
            i += 1
        if i >= length:
            break
    hotkeyInterval = 0.01
    useHumanLike = _UseHumanLike(humanLike)
    for i, key in enumerate(keys):
        if key[1] == 'UnicodeChar':
            if useHumanLike and errorRate > 0 and len(key[0]) == 1 and key[0].isalpha() and random.random() < errorRate:
                SendUnicodeChar(_TypoForChar(key[0]), charMode)
                time.sleep(_RandomInRange(intervalRange, HUMAN_KEY_INTERVAL_SECONDS))
                SendKey('{BackSpace}', interval, 0, charMode, debug, humanLike=False)
                time.sleep(_RandomInRange(intervalRange, HUMAN_KEY_INTERVAL_SECONDS))
            SendUnicodeChar(key[0], charMode)
            sleepInterval = _GetHumanKeyInterval(key[0], interval, intervalRange) if useHumanLike else interval
            time.sleep(sleepInterval)
            if debug:
                Logger.ColorfullyWrite('<Color=DarkGreen>{}</Color>, sleep({})\n'.format(printKeys[i], sleepInterval), writeToFile=False)
        else:
            scanCode = _VKtoSC(key[0])
            SendInput(KeyboardInput(key[0], scanCode, key[1]))
            if debug:
                Logger.Write(printKeys[i], ConsoleColor.DarkGreen, writeToFile=False)
            if i + 1 == len(keys):
                sleepInterval = _GetHumanKeyInterval(str(printKeys[i][0]), interval, intervalRange) if useHumanLike else interval
                time.sleep(sleepInterval)
                if debug:
                    Logger.Write(', sleep({})\n'.format(sleepInterval), writeToFile=False)
            else:
                if key[1] & KeyboardEventFlag.KeyUp:
                    if keys[i + 1][1] == 'UnicodeChar' or keys[i + 1][1] & KeyboardEventFlag.KeyUp == 0:
                        sleepInterval = _GetHumanKeyInterval(str(printKeys[i][0]), interval, intervalRange) if useHumanLike else interval
                        time.sleep(sleepInterval)
                        if debug:
                            Logger.Write(', sleep({})\n'.format(sleepInterval), writeToFile=False)
                    else:
                        time.sleep(hotkeyInterval)  # must sleep for a while, otherwise combined keys may not be caught
                        if debug:
                            Logger.Write(', sleep({})\n'.format(hotkeyInterval), writeToFile=False)
                else:  # KeyboardEventFlag.KeyDown
                    time.sleep(hotkeyInterval)
                    if debug:
                        Logger.Write(', sleep({})\n'.format(hotkeyInterval), writeToFile=False)
    # make sure hold keys are not pressed
    #win = ctypes.windll.user32.GetAsyncKeyState(Keys.VK_LWIN)
    #ctrl = ctypes.windll.user32.GetAsyncKeyState(Keys.VK_CONTROL)
    #alt = ctypes.windll.user32.GetAsyncKeyState(Keys.VK_MENU)
    #shift = ctypes.windll.user32.GetAsyncKeyState(Keys.VK_SHIFT)
    # if win & 0x8000:
        #Logger.WriteLine('ERROR: WIN is pressed, it should not be pressed!', ConsoleColor.Red)
        #keybd_event(Keys.VK_LWIN, 0, KeyboardEventFlag.KeyUp | KeyboardEventFlag.ExtendedKey, 0)
    # if ctrl & 0x8000:
        #Logger.WriteLine('ERROR: CTRL is pressed, it should not be pressed!', ConsoleColor.Red)
        #keybd_event(Keys.VK_CONTROL, 0, KeyboardEventFlag.KeyUp | KeyboardEventFlag.ExtendedKey, 0)
    # if alt & 0x8000:
        #Logger.WriteLine('ERROR: ALT is pressed, it should not be pressed!', ConsoleColor.Red)
        #keybd_event(Keys.VK_MENU, 0, KeyboardEventFlag.KeyUp | KeyboardEventFlag.ExtendedKey, 0)
    # if shift & 0x8000:
        #Logger.WriteLine('ERROR: SHIFT is pressed, it should not be pressed!', ConsoleColor.Red)
        #keybd_event(Keys.VK_SHIFT, 0, KeyboardEventFlag.KeyUp | KeyboardEventFlag.ExtendedKey, 0)
    time.sleep(waitTime)


def SetThreadDpiAwarenessContext(dpiAwarenessContext: int):
    """
    SetThreadDpiAwarenessContext from Win32.
    dpiAwarenessContext: int, a value in class `DpiAwarenessContext`
    """
    try:
        # https://docs.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setthreaddpiawarenesscontext
        # Windows 10 1607+
        ctypes.windll.user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        oldContext = ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(dpiAwarenessContext))
        return oldContext
    except Exception as ex:
        pass


def SetProcessDpiAwareness(dpiAwareness: int):
    """
    ProcessDpiAwareness from Win32.
    dpiAwareness: int, a value in class `ProcessDpiAwareness`
    """
    try:
        # https://docs.microsoft.com/en-us/windows/win32/api/shellscalingapi/nf-shellscalingapi-setprocessdpiawareness
        # Once SetProcessDpiAwareness is set for an app, any future calls to SetProcessDpiAwareness will fail.
        # Windows 8.1+
        return ctypes.windll.shcore.SetProcessDpiAwareness(dpiAwareness)
    except Exception as ex:
        pass


def SetDpiAwareness() -> bool:
    """
    Set process DPI awareness with the best API available on the current Windows version.
    Prefer PerMonitorV2 on Windows 10 1607+, fall back to PerMonitor and process DPI aware.
    Return bool, True if one of the APIs reports success.
    """
    try:
        # Windows 10 1607+. Must be called before windows are created.
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(DpiAwarenessContext.PerMonitorAwareV2)):
            return True
    except Exception:
        pass
    try:
        return SetProcessDpiAwareness(ProcessDpiAwareness.PerMonitorDpiAware) == S_OK
    except Exception:
        pass
    try:
        return bool(ctypes.windll.user32.SetProcessDPIAware())
    except Exception:
        return False


SetDpiAwareness()


class tagPROCESSENTRY32(ctypes.Structure):
    _fields_ = [
        ('dwSize', ctypes.wintypes.DWORD),
        ('cntUsage', ctypes.wintypes.DWORD),
        ('th32ProcessID', ctypes.wintypes.DWORD),
        ('th32DefaultHeapID', ctypes.POINTER(ctypes.wintypes.ULONG)),
        ('th32ModuleID', ctypes.wintypes.DWORD),
        ('cntThreads', ctypes.wintypes.DWORD),
        ('th32ParentProcessID', ctypes.wintypes.DWORD),
        ('pcPriClassBase', ctypes.wintypes.LONG),
        ('dwFlags', ctypes.wintypes.DWORD),
        ('szExeFile', ctypes.c_wchar * MAX_PATH)
    ]


class ProcessInfo:
    def __init__(self, exeName: str, pid: int, ppid: int = -1, exePath: str = '', cmdLine: str = ''):
        self.pid = pid
        self.ppid = ppid        # ppid is -1 if failed
        self.exeName = exeName  # such as explorer.exe
        self.is64Bit = None     # True if is 64 bit, False if 32 bit, None if failed
        self.exePath = exePath  # such as C:\Windows\explorer.exe, empty if failed
        self.cmdLine = cmdLine  # empty if failed

    def __str__(self):
        return "ProcessInfo(pid={}, ppid={}, exeName='{}', is64Bit={}, exePath='{}', cmdLine='{}'".format(
            self.pid, self.ppid, self.exeName, self.is64Bit, self.exePath, self.cmdLine)

    def __repr__(self):
        return '<{} object at 0x{:08X} {}>'.format(self.__class__.__name__, id(self),
                                                   ', '.join('{}={}'.format(k, v) for k, v in self.__dict__.items()))


def GetProcesses(detailedInfo: bool = True) -> List[ProcessInfo]:
    '''
    Enum process by Win32 API.
    detailedInfo: bool, only get pid and exeName if False.
    You should run python as administrator to call this function.
    Can not get some system processes' info.
    '''
    if detailedInfo:
        try:
            IsWow64Process = ctypes.windll.kernel32.IsWow64Process
        except Exception as ex:
            IsWow64Process = None
    hSnapshot = ctypes.windll.kernel32.CreateToolhelp32Snapshot(15, 0)  # TH32CS_SNAPALL = 15
    processEntry32 = tagPROCESSENTRY32()
    processEntry32.dwSize = ctypes.sizeof(processEntry32)
    processList = []
    processNext = ctypes.windll.kernel32.Process32FirstW(ctypes.c_void_p(hSnapshot), ctypes.byref(processEntry32))
    cPointerSize = ctypes.sizeof(ctypes.c_void_p)
    while processNext:
        pinfo = ProcessInfo(
            processEntry32.szExeFile,
            processEntry32.th32ProcessID,
            processEntry32.th32ParentProcessID,
        )
        if detailedInfo:
            #PROCESS_QUERY_INFORMATION=0x0400, PROCESS_QUERY_LIMITED_INFORMATION=0x1000, PROCESS_VM_READ=0x0010
            queryType = (0x1000 if IsNT6orHigher else 0x0400) | 0x0010
            hProcess = ctypes.windll.kernel32.OpenProcess(queryType, 0, pinfo.pid)
            if hProcess:
                hProcess = ctypes.c_void_p(hProcess)
                processBasicInformationAddr = 0
                processBasicInformation = (ctypes.c_size_t * 6)()#sizeof PROCESS_BASIC_INFORMATION
                outLen = ctypes.c_ulong(0)
                ctypes.windll.ntdll.NtQueryInformationProcess.restype = ctypes.c_uint32
                if IsWow64Process:
                    isWow64 = ctypes.wintypes.BOOL()
                    if IsWow64Process(hProcess, ctypes.byref(isWow64)):
                        pinfo.is64Bit = not isWow64
                else:
                    pinfo.is64Bit = False
                ntStatus = ctypes.windll.ntdll.NtQueryInformationProcess(
                    hProcess, processBasicInformationAddr, processBasicInformation, ctypes.sizeof(processBasicInformation), ctypes.byref(outLen))
                if ntStatus == 0: #STATUS_SUCCESS=0
                    pinfo.ppid = processBasicInformation[5]
                    pebBaseAddress = processBasicInformation[1]
                    if pebBaseAddress:
                        pebSize = 712 if CurrentProcessIs64Bit else 472 #sizeof PEB
                        peb = (ctypes.c_size_t * (pebSize // cPointerSize))()
                        outLen.value = 0
                        isok = ctypes.windll.kernel32.ReadProcessMemory(hProcess, ctypes.c_void_p(pebBaseAddress), peb, pebSize, ctypes.byref(outLen))
                        if isok:
                            processParametersAddr = ctypes.c_void_p(peb[4])
                            uppSize = 128 if CurrentProcessIs64Bit else 72 #sizeof RTL_USER_PROCESS_PARAMETERS
                            upp = (ctypes.c_ubyte * uppSize)()
                            outLen.value = 0
                            isok = ctypes.windll.kernel32.ReadProcessMemory(hProcess, processParametersAddr, upp, uppSize, ctypes.byref(outLen))
                            if isok:
                                offset = 16 + 10 * cPointerSize
                                imgPathSize, imgPathSizeMax, imgPathAddr, cmdLineSize, cmdLineSizeMax, cmdLineAddr = struct.unpack('@HHNHHN', bytes(upp[offset:]))
                                exePath = (ctypes.c_wchar * imgPathSizeMax)()
                                outLen.value = 0
                                isok = ctypes.windll.kernel32.ReadProcessMemory(hProcess, ctypes.c_void_p(imgPathAddr), exePath, ctypes.sizeof(exePath), ctypes.byref(outLen))
                                if isok:
                                    pinfo.exePath = exePath.value
                                cmdLine = (ctypes.c_wchar * cmdLineSizeMax)()
                                outLen.value = 0
                                isok = ctypes.windll.kernel32.ReadProcessMemory(hProcess, ctypes.c_void_p(cmdLineAddr), cmdLine, ctypes.sizeof(cmdLine), ctypes.byref(outLen))
                                if isok:
                                    pinfo.cmdLine = cmdLine.value
                if not pinfo.exePath:
                    exePath = (ctypes.c_wchar * MAX_PATH)()
                    if IsNT6orHigher:
                        win32PathFormat = 0 #nativeSystemPathFormat = 1
                        outLen.value = len(exePath)
                        isok = ctypes.windll.kernel32.QueryFullProcessImageNameW(hProcess, win32PathFormat, exePath, ctypes.byref(outLen))
                    else:
                        hModule = None
                        try:
                            #strlen =
                            ctypes.windll.psapi.GetModuleFileNameExW(hProcess, hModule, exePath, len(exePath))
                        except:
                            #strlen =
                            ctypes.windll.kernel32.GetModuleFileNameExW(hProcess, hModule, exePath, len(exePath))
                        #exePath is nativeSystemPathFormat
                        #strlen = ctypes.windll.psapi.GetProcessImageFileNameW(hProcess, exePath, len(exePath))
                        #if exePath.value:
                            #strlen = ctypes.windll.kernel32.QueryDosDeviceW(ctypes.c_wchar_p(exePath.value), exePath, len(exePath))
                    pinfo.exePath = exePath.value
                ctypes.windll.kernel32.CloseHandle(hProcess)
        processList.append(pinfo)
        processNext = ctypes.windll.kernel32.Process32NextW(ctypes.c_void_p(hSnapshot), ctypes.byref(processEntry32))
    ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(hSnapshot))
    return processList


def EnumProcessByWMI() -> Generator[ProcessInfo, None, None]:
    '''Maybe slower, but can get system processes' info'''
    import wmi # pip install wmi
    wobj = wmi.WMI()
    fields = ['Name', 'ProcessId', 'ParentProcessId', 'ExecutablePath', 'CommandLine']
    for it in wobj.Win32_Process(fields):   # only query the specified fields, speed up the process
        pinfo = ProcessInfo(it.Name, it.ProcessId, it.ParentProcessId, it.ExecutablePath, it.CommandLine)
        yield pinfo


def TerminateProcess(pid: int) -> bool:
    hProcess = ctypes.windll.kernel32.OpenProcess(0x0001, 0, pid)  # PROCESS_TERMINATE=0x0001
    if hProcess:
        hProcess = ctypes.c_void_p(hProcess)
        ret = ctypes.windll.kernel32.TerminateProcess(hProcess, -1)
        ctypes.windll.kernel32.CloseHandle(hProcess)
        return bool(ret)
    return False


def TerminateProcessTree(pid: int) -> int:
    """
    强制结束指定进程及其全部子进程，返回实际成功结束的进程数量。

    先结束最深层的子进程，再结束根进程。该操作不会自动结束父进程；
    需要退出整个应用时，应传入该应用的根进程 PID。
    """
    if not isinstance(pid, int) or pid <= 0:
        raise ValueError('pid must be a positive integer.')
    childrenByParent = {}
    for process in GetProcesses(detailedInfo=False):
        childrenByParent.setdefault(process.ppid, []).append(process.pid)

    orderedPids = []
    visited = set()

    def appendChildrenFirst(currentPid: int) -> None:
        if currentPid in visited:
            return
        visited.add(currentPid)
        for childPid in childrenByParent.get(currentPid, []):
            appendChildrenFirst(childPid)
        orderedPids.append(currentPid)

    appendChildrenFirst(pid)
    return sum(1 for processId in orderedPids if TerminateProcess(processId))


def TerminateProcessByName(exeName: str, killAll: bool = True) -> int:
    '''
    exeName: str, such as notepad.exe
    return int, process count that was terminated
    '''
    count = 0
    for pinfo in GetProcesses(detailedInfo=False):
        if pinfo.exeName == exeName:
            if TerminateProcess(pinfo.pid):
                count += 1
                if not killAll:
                    break
    return count


class Logger:
    """
    Logger for print and log. Support for printing log with different colors on console.
    """
    FilePath = '@AutomationLog.txt'
    FileObj = None
    FlushTime = ProcessTime()
    _SelfFileName = os.path.split(__file__)[1]
    ColorNames = {
        "Black": ConsoleColor.Black,
        "DarkBlue": ConsoleColor.DarkBlue,
        "DarkGreen": ConsoleColor.DarkGreen,
        "DarkCyan": ConsoleColor.DarkCyan,
        "DarkRed": ConsoleColor.DarkRed,
        "DarkMagenta": ConsoleColor.DarkMagenta,
        "DarkYellow": ConsoleColor.DarkYellow,
        "Gray": ConsoleColor.Gray,
        "DarkGray": ConsoleColor.DarkGray,
        "Blue": ConsoleColor.Blue,
        "Green": ConsoleColor.Green,
        "Cyan": ConsoleColor.Cyan,
        "Red": ConsoleColor.Red,
        "Magenta": ConsoleColor.Magenta,
        "Yellow": ConsoleColor.Yellow,
        "White": ConsoleColor.White,
    }

    @staticmethod
    def SetLogFile(logFile: Union[TextIOWrapper, str]) -> None:
        """
        logFile: file object or str.
        If logFile is '', no log file will be written.
        The previous log file will be closed immediately.
        """
        if Logger.FileObj:
            Logger.FileObj.close()
            Logger.FileObj = None
        if isinstance(logFile, str):
            Logger.FilePath = logFile
            if logFile:
                Logger.FileObj = open(logFile, 'a+', encoding='utf-8', newline='\n')
        else:
            Logger.FileObj = logFile

    @staticmethod
    def Write(log: Any, consoleColor: int = ConsoleColor.Default, writeToFile: bool = True, printToStdout: bool = True, logFile: Optional[str] = None, printTruncateLen: int = 0) -> None:
        """
        log: any type.
        consoleColor: int, a value in class `ConsoleColor`, such as `ConsoleColor.DarkGreen`.
        writeToFile: bool.
        printToStdout: bool.
        logFile: str, log file path.
        printTruncateLen: int, if <= 0, log is not truncated when print.
        """
        if not isinstance(log, str):
            log = str(log)
        if printToStdout and sys.stdout:
            isValidColor = (consoleColor >= ConsoleColor.Black and consoleColor <= ConsoleColor.White)
            if isValidColor:
                SetConsoleColor(consoleColor)
            try:
                if printTruncateLen > 0 and len(log) > printTruncateLen:
                    sys.stdout.write(log[:printTruncateLen] + '...')
                else:
                    sys.stdout.write(log)
            except Exception as ex:
                SetConsoleColor(ConsoleColor.Red)
                isValidColor = True
                sys.stdout.write(ex.__class__.__name__ + ': can\'t print the log!')
                if log.endswith('\n'):
                    sys.stdout.write('\n')
            if isValidColor:
                ResetConsoleColor()
            if sys.stdout:
                sys.stdout.flush()
        if not writeToFile:
            return
        fout = None
        close = False
        try:
            if logFile:
                fout = open(logFile, 'a+', encoding='utf-8', newline='\n')
                close = True
            else:
                if Logger.FileObj:
                    fout = Logger.FileObj
                elif Logger.FilePath:
                    fout = open(Logger.FilePath, 'a+', encoding='utf-8', newline='\n')
                    Logger.FileObj = fout
            if fout:
                fout.write(log)
                now = ProcessTime()
                if now >= Logger.FlushTime + 2:
                    fout.flush()
                    Logger.FlushTime = now
        except Exception as ex:
            if sys.stdout:
                sys.stdout.write(ex.__class__.__name__ + ': can\'t write the log!')
        finally:
            if close and fout:
                fout.close()

    @staticmethod
    def WriteLine(log: Any, consoleColor: int = ConsoleColor.Default, writeToFile: bool = True, printToStdout: bool = True, logFile: Optional[str] = None) -> None:
        """
        log: any type.
        consoleColor: int, a value in class `ConsoleColor`, such as `ConsoleColor.DarkGreen`.
        writeToFile: bool.
        printToStdout: bool.
        logFile: str, log file path.
        """
        Logger.Write('{}\n'.format(log), consoleColor, writeToFile, printToStdout, logFile)

    @staticmethod
    def ColorfullyWrite(log: str, consoleColor: int = ConsoleColor.Default, writeToFile: bool = True, printToStdout: bool = True, logFile: Optional[str] = None) -> None:
        """
        log: str.
        consoleColor: int, a value in class `ConsoleColor`, such as `ConsoleColor.DarkGreen`.
        writeToFile: bool.
        printToStdout: bool.
        logFile: str, log file path.
        ColorfullyWrite('Hello <Color=Green>Green Text</Color> !!!'), Color name must be in `Logger.ColorNames` and can't be nested.
        """
        text = []
        start = 0
        while True:
            index1 = log.find('<Color=', start)
            if index1 < 0:
                text.append((log[start:], consoleColor))
                break
            if index1 > start:
                text.append((log[start:index1], consoleColor))
                start = index1
            index2 = log.find('>', index1 + 7)
            if index2 < 0:
                text.append((log[start:], consoleColor))
                break
            colorName = log[index1 + 7:index2]
            if colorName not in Logger.ColorNames:
                text.append((log[start:index1 + 7], consoleColor))
                start = index1 + 7
                continue
            index3 = log.find('</Color>', index2 + 1)
            if index3 < 0:
                text.append((log[start:], consoleColor))
                break
            text.append((log[index2 + 1:index3], Logger.ColorNames[colorName]))
            start = index3 + 8
        for t, c in text:
            Logger.Write(t, c, writeToFile, printToStdout, logFile)

    @staticmethod
    def ColorfullyWriteLine(log: str, consoleColor: int = ConsoleColor.Default, writeToFile: bool = True, printToStdout: bool = True, logFile: Optional[str] = None) -> None:
        """
        log: str.
        consoleColor: int, a value in class `ConsoleColor`, such as `ConsoleColor.DarkGreen`.
        writeToFile: bool.
        printToStdout: bool.
        logFile: str, log file path.

        ColorfullyWriteLine('Hello <Color=Green>Green Text</Color> !!!'), Color name must be in `Logger.ColorNames` and can't be nested.
        """
        Logger.ColorfullyWrite(log + '\n', consoleColor, writeToFile, printToStdout, logFile)

    @staticmethod
    def Log(log: Any = '', consoleColor: int = ConsoleColor.Default, writeToFile: bool = True, printToStdout: bool = True, logFile: Optional[str] = None) -> None:
        """
        log: any type.
        consoleColor: int, a value in class `ConsoleColor`, such as `ConsoleColor.DarkGreen`.
        writeToFile: bool.
        printToStdout: bool.
        logFile: str, log file path.
        """
        frameCount = 1
        while True:
            frame = sys._getframe(frameCount)
            _, scriptFileName = os.path.split(frame.f_code.co_filename)
            if scriptFileName != Logger._SelfFileName:
                break
            frameCount += 1

        t = datetime.datetime.now()
        log = '{}-{:02}-{:02} {:02}:{:02}:{:02}.{:03} {}[{}] {} -> {}\n'.format(t.year, t.month, t.day,
                                                                                t.hour, t.minute, t.second, t.microsecond // 1000, scriptFileName, frame.f_lineno, frame.f_code.co_name, log)
        Logger.Write(log, consoleColor, writeToFile, printToStdout, logFile)

    @staticmethod
    def ColorfullyLog(log: str = '', consoleColor: int = ConsoleColor.Default, writeToFile: bool = True, printToStdout: bool = True, logFile: Optional[str] = None) -> None:
        """
        log: any type.
        consoleColor: int, a value in class `ConsoleColor`, such as `ConsoleColor.DarkGreen`.
        writeToFile: bool.
        printToStdout: bool.
        logFile: str, log file path.

        ColorfullyLog('Hello <Color=Green>Green Text</Color> !!!'), Color name must be in `Logger.ColorNames` and can't be nested.
        """
        frameCount = 1
        while True:
            frame = sys._getframe(frameCount)
            _, scriptFileName = os.path.split(frame.f_code.co_filename)
            if scriptFileName != Logger._SelfFileName:
                break
            frameCount += 1

        t = datetime.datetime.now()
        log = '{}-{:02}-{:02} {:02}:{:02}:{:02}.{:03} {}[{}] {} -> {}\n'.format(t.year, t.month, t.day,
                                                                                t.hour, t.minute, t.second, t.microsecond // 1000, scriptFileName, frame.f_lineno, frame.f_code.co_name, log)
        Logger.ColorfullyWrite(log, consoleColor, writeToFile, printToStdout, logFile)

    @staticmethod
    def DeleteLog() -> None:
        """Delete log file."""
        if os.path.exists(Logger.FilePath):
            os.remove(Logger.FilePath)

    LogColorfully = ColorfullyLog
    WriteColorfully = ColorfullyWrite
    WriteLineColorfully = ColorfullyWriteLine


def _ExitHandler():
    if Logger.FileObj:
        Logger.FileObj.close()


atexit.register(_ExitHandler)


class RotateFlipType:
    RotateNoneFlipNone = 0
    Rotate90FlipNone = 1
    Rotate180FlipNone = 2
    Rotate270FlipNone = 3
    RotateNoneFlipX = 4
    Rotate90FlipX = 5
    Rotate180FlipX = 6
    Rotate270FlipX = 7
    RotateNoneFlipY = Rotate180FlipX
    Rotate90FlipY = Rotate270FlipX
    Rotate180FlipY = RotateNoneFlipX
    Rotate270FlipY = Rotate90FlipX
    RotateNoneFlipXY = Rotate180FlipNone
    Rotate90FlipXY = Rotate270FlipNone
    Rotate180FlipXY = RotateNoneFlipNone
    Rotate270FlipXY = Rotate90FlipNone


class RawFormat:
    Undefined = 0
    MemoryBMP = 1
    BMP = 2
    EMF = 3
    WMF = 4
    JPEG = 5
    PNG = 6
    GIF = 7     # MultiFrameBitmap
    TIFF = 8    # MultiFrameBitmap
    EXIF = 9
    Icon = 10


class Bitmap:
    """
    A simple Bitmap class wraps Windows GDI+ Gdiplus::Bitmap, but may not have high efficiency.
    The color format is Gdiplus::PixelFormat32bppARGB 0xAARRGGBB, byte order is B G R A.
    """

    def __init__(self, width: int = 0, height: int = 0):
        """
        Create a black transparent(ARGB=0x00000000) bimap of size(width, height).
        """
        self._width = width
        self._height = height
        self._bitmap = 0
        self._format = RawFormat.Undefined
        self._formatStr = ''
        if width > 0 and height > 0:
            self._bitmap = _DllClient.instance().dll.BitmapCreate(width, height)

    def __del__(self):
        self.Close()

    def __enter__(self):
        return self

    def __exit__(self, exceptionType, exceptionValue, exceptionTraceback):
        self.Close()

    def __bool__(self):
        return self._bitmap > 0

    def _GetSize(self) -> None:
        size = _DllClient.instance().dll.BitmapGetWidthAndHeight(ctypes.c_size_t(self._bitmap))
        self._width = size & 0xFFFFFFFF
        self._height = size >> 32

    def Close(self) -> None:
        """Close the underlying Gdiplus::Bitmap object."""
        bitmap = getattr(self, "_bitmap", 0)
        # 已经关闭，直接返回，保证 Close() 可以重复调用
        if not bitmap:
            return

        # 先获取 DLL 客户端，避免解释器退出时全局对象已被销毁
        dll_client_class = globals().get("_DllClient")
        if dll_client_class is None:
            # Python 解释器正在退出，DLL 客户端可能已经释放
            self._bitmap = 0
            self._width = 0
            self._height = 0
            return

        dll_client = dll_client_class.instance()
        if dll_client is None or getattr(dll_client, "dll", None) is None:
            self._bitmap = 0
            self._width = 0
            self._height = 0
            return

        # 正常释放 Bitmap
        dll_client.dll.BitmapRelease(ctypes.c_size_t(bitmap))
        self._bitmap = 0
        self._width = 0
        self._height = 0

    Release = Close

    @property
    def Width(self) -> int:
        """
        Property Width.
        Return int.
        """
        return self._width

    @property
    def Height(self) -> int:
        """
        Property Height.
        Return int.
        """
        return self._height

    @staticmethod
    def FromHandle(handle: int, left: int, top: int, right: int, bottom: int,
                   captureCursor: bool = False) -> Optional['MemoryBMP']:
        """
        Create a `Bitmap` from a native window handle.
        handle: int, the handle of a native window.
        left: int.
        top: int.
        right: int.
        bottom: int.
        left, top, right and bottom are control's internal postion(from 0,0).
        Return `Bitmap` or None.
        """
        rect = None
        toplevelHandle = GetAncestor(handle, GAFlag.Root)
        if toplevelHandle and toplevelHandle == handle:
            if DwmIsCompositionEnabled():
                rect = DwmGetWindowExtendFrameBounds(handle)
        if rect is None:
            rect = GetWindowRect(handle)
        if rect is None:
            return None
        root = GetRootControl()
        left, top, right, bottom = left + rect.left, top + rect.top, right + rect.left, bottom + rect.top
        cbmp = _DllClient.instance().dll.BitmapFromWindow(ctypes.c_size_t(root.NativeWindowHandle),
                                                          left, top, right, bottom,
                                                          0, 0, int(captureCursor))
        return Bitmap._FromGdiplusBitmap(cbmp)

    @staticmethod
    def FromWindowOffscreen(handle: int, left: int = 0, top: int = 0, width: int = 0, height: int = 0,
                            fullContent: bool = True) -> Optional['MemoryBMP']:
        """
        Create a `Bitmap` from a native window using PrintWindow.
        This can capture a window even when it is covered by other top-level windows.
        It depends on the target application's PrintWindow support and may return
        black/blank content for hardware-accelerated surfaces.

        left, top, width and height are relative to the captured native window.
        """
        if not handle:
            return None
        rect = GetWindowRect(handle)
        if rect is None or rect.width() <= 0 or rect.height() <= 0:
            return None

        windowWidth = rect.width()
        windowHeight = rect.height()
        if width <= 0:
            width = windowWidth - left + width
        if height <= 0:
            height = windowHeight - top + height
        cropLeft = max(0, left)
        cropTop = max(0, top)
        cropRight = min(windowWidth, left + width)
        cropBottom = min(windowHeight, top + height)
        cropWidth = cropRight - cropLeft
        cropHeight = cropBottom - cropTop
        if cropWidth <= 0 or cropHeight <= 0:
            return None

        hdc = ctypes.windll.user32.GetWindowDC(ctypes.c_void_p(handle))
        if not hdc:
            return None
        memDc = ctypes.windll.gdi32.CreateCompatibleDC(ctypes.c_void_p(hdc))
        hBitmap = ctypes.windll.gdi32.CreateCompatibleBitmap(ctypes.c_void_p(hdc), windowWidth, windowHeight)
        if not memDc or not hBitmap:
            if hBitmap:
                ctypes.windll.gdi32.DeleteObject(ctypes.c_void_p(hBitmap))
            if memDc:
                ctypes.windll.gdi32.DeleteDC(ctypes.c_void_p(memDc))
            ctypes.windll.user32.ReleaseDC(ctypes.c_void_p(handle), ctypes.c_void_p(hdc))
            return None

        oldBitmap = ctypes.windll.gdi32.SelectObject(ctypes.c_void_p(memDc), ctypes.c_void_p(hBitmap))
        try:
            flags = 0x00000002 if fullContent else 0  # PW_RENDERFULLCONTENT
            if not ctypes.windll.user32.PrintWindow(ctypes.c_void_p(handle), ctypes.c_void_p(memDc), ctypes.c_uint(flags)):
                return None
            cbmp = _DllClient.instance().dll.BitmapFromHBITMAP(ctypes.c_size_t(hBitmap), 0, 0, 0, 0)
            bitmap = Bitmap._FromGdiplusBitmap(cbmp)
            if not bitmap:
                return None
            if cropLeft == 0 and cropTop == 0 and cropWidth == windowWidth and cropHeight == windowHeight:
                return bitmap
            with bitmap:
                return bitmap.Copy(cropLeft, cropTop, cropWidth, cropHeight)
        finally:
            ctypes.windll.gdi32.SelectObject(ctypes.c_void_p(memDc), ctypes.c_void_p(oldBitmap))
            ctypes.windll.gdi32.DeleteObject(ctypes.c_void_p(hBitmap))
            ctypes.windll.gdi32.DeleteDC(ctypes.c_void_p(memDc))
            ctypes.windll.user32.ReleaseDC(ctypes.c_void_p(handle), ctypes.c_void_p(hdc))

    @staticmethod
    def FromControlOffscreen(control: 'Control', x: int = 0, y: int = 0, width: int = 0,
                             height: int = 0, fullContent: bool = True) -> Optional['MemoryBMP']:
        """
        Create a `Bitmap` from a `Control` using PrintWindow and crop by UIA bounds.
        This avoids occlusion by other top-level windows when the target native window
        supports PrintWindow.
        """
        rect = control.BoundingRectangle
        while rect.width() == 0 or rect.height() == 0:
            control = control.GetParentControl()
            if not control:
                return None
            rect = control.BoundingRectangle
        if width <= 0:
            width = rect.width() + width
        if height <= 0:
            height = rect.height() + height
        if width <= 0 or height <= 0:
            return None

        current = control
        while current:
            handle = current.NativeWindowHandle
            if handle:
                windowRect = GetWindowRect(handle)
                if windowRect:
                    left = rect.left - windowRect.left + x
                    top = rect.top - windowRect.top + y
                    bitmap = Bitmap.FromWindowOffscreen(handle, left, top, width, height, fullContent)
                    if bitmap:
                        return bitmap
                rootHandle = GetAncestor(handle, GAFlag.Root)
                if rootHandle and rootHandle != handle:
                    windowRect = GetWindowRect(rootHandle)
                    if windowRect:
                        left = rect.left - windowRect.left + x
                        top = rect.top - windowRect.top + y
                        bitmap = Bitmap.FromWindowOffscreen(rootHandle, left, top, width, height, fullContent)
                        if bitmap:
                            return bitmap
            current = current.GetParentControl()
        return None

    @staticmethod
    def FromControl(control: 'Control', x: int = 0, y: int = 0, width: int = 0, height: int = 0,
                    captureCursor: bool = False) -> Optional['MemoryBMP']:
        """
        Create a `Bitmap` from a `Control`.
        control: `Control` or its subclass.
        x: int.
        y: int.
        width: int.
        height: int.
        x, y: the point in control's internal position(from 0,0)
        width, height: image's width and height from x, y, use 0 for entire area,
        If width(or height) < 0, image size will be control's width(or height) - width(or height).
        Return `Bitmap` or None.
        """
        rect = control.BoundingRectangle
        while rect.width() == 0 or rect.height() == 0:
            # some controls maybe visible but their BoundingRectangle are all 0, capture its parent until valid
            control = control.GetParentControl()
            if not control:
                return None
            rect = control.BoundingRectangle
        handle = control.NativeWindowHandle
        if handle:
            toplevelHandle = GetAncestor(handle, GAFlag.Root)
            if toplevelHandle and toplevelHandle == handle:
                if DwmIsCompositionEnabled():
                    rect = DwmGetWindowExtendFrameBounds(handle) or rect
            if width <= 0:
                width = rect.width() + width
            if height <= 0:
                height = rect.height() + height
            root = GetRootControl()
            left, top = rect.left + x, rect.top + y
            right, bottom = left + width, top + height
            cbmp = _DllClient.instance().dll.BitmapFromWindow(ctypes.c_size_t(root.NativeWindowHandle),
                                                              left, top, right, bottom,
                                                              0, 0, int(captureCursor))
            return Bitmap._FromGdiplusBitmap(cbmp)
        if width <= 0:
            width = rect.width() + width
        if height <= 0:
            height = rect.height() + height
        while True:
            control = control.GetParentControl()
            handle = control.NativeWindowHandle
            if handle:
                pRect = control.BoundingRectangle
                toplevelHandle = GetAncestor(handle, GAFlag.Root)
                if toplevelHandle and toplevelHandle == handle:
                    if DwmIsCompositionEnabled():
                        pRect = DwmGetWindowExtendFrameBounds(handle) or pRect
                left = rect.left - pRect.left + x
                top = rect.top - pRect.top + y
                right = left + width
                bottom = top + height
                break
        return Bitmap.FromHandle(handle, left, top, right, bottom, captureCursor)

    @staticmethod
    def _FromGdiplusBitmap(cbmp: int) -> 'Bitmap':
        """
        Return `Bitmap`'s subclass instance or None.
        """
        if not cbmp:
            return None
        formatType = ctypes.c_uint()
        _DllClient.instance().dll.BitmapGetRawFormat(ctypes.c_size_t(cbmp), ctypes.byref(formatType))
        if formatType.value == RawFormat.JPEG:
            bitmap = JPEG()
        elif formatType.value == RawFormat.PNG:
            bitmap = PNG()
        elif formatType.value == RawFormat.GIF:
            bitmap = GIF()
            bitmap._bitmap = cbmp
            bitmap._frameCount = _DllClient.instance().dll.MultiBitmapGetFrameCount(ctypes.c_size_t(cbmp))
            bitmap._GetGifDealy()
        elif formatType.value == RawFormat.TIFF:
            bitmap = TIFF()
            bitmap._frameCount = _DllClient.instance().dll.MultiBitmapGetFrameCount(ctypes.c_size_t(cbmp))
        elif formatType.value == RawFormat.BMP:
            bitmap = BMP()
        elif formatType.value == RawFormat.MemoryBMP:
            bitmap = MemoryBMP()
        elif formatType.value == RawFormat.Icon:
            bitmap = ICON()
        elif formatType.value == RawFormat.EMF:
            bitmap = EMF()
        elif formatType.value == RawFormat.WMF:
            bitmap = WMF()
        elif formatType.value == RawFormat.EXIF:
            bitmap = EXIF()
        else:
            bitmap = Bitmap()
        bitmap._bitmap = cbmp
        bitmap._format = formatType.value
        bitmap._GetSize()
        return bitmap

    @staticmethod
    def FromBytes(data: Union[bytes, bytearray], format: str = None, width: int = None, height: int = None) -> Optional['Bitmap']:
        """
        Create a `Bitmap` instance from raw BGRA pixel data or image file byte content.
        data: bytes or bytearray.
        format (str, optional): Specifies the format of the input data.
                - Use 'BGRA' for raw pixel data, byte order is B G R A.
                - Use None for standard image file data (e.g., PNG, JPEG).
        width (int, optional): The width of the image. Required only when `format` is 'BGRA'.
        height (int, optional): The height of the image. Required only when `format` is 'BGRA'.
        Return `Bitmap`'s subclass instance or None.
        """
        if format is not None:
            assert format == 'bgra' or format == 'BGRA'
            assert len(data) == width * height * 4
            if isinstance(data, bytearray):
                pixelBytes = data
            else:
                pixelBytes = bytearray(data)
            pixelArrayType = (ctypes.c_uint32 * (len(pixelBytes) // 4))
            pixelArray = pixelArrayType.from_buffer(pixelBytes)
            bitmap = Bitmap(width, height)
            bitmap.SetAllPixelColors(pixelArray)
            return bitmap
        cbmp = _DllClient.instance().dll.BitmapFromBytes(ctypes.c_char_p(data), len(data), 0)
        return Bitmap._FromGdiplusBitmap(cbmp)

    @staticmethod
    def FromFile(filePath: str) -> Optional['Bitmap']:
        """
        Create a `Bitmap` from a file path.
        filePath: str.
        Return `Bitmap`'s subclass instance or None.
        """
        cbmp = _DllClient.instance().dll.BitmapFromFile(ctypes.c_wchar_p(filePath))
        return Bitmap._FromGdiplusBitmap(cbmp)

    @staticmethod
    def FromNDArray(image: 'numpy.ndarray') -> 'MemoryBMP':
        """
        Create a `MemoryBMP` from a numpy.ndarray(BGR or BGRA).
        """
        import numpy as np
        assert len(image.shape) == 3 and (image.shape[2] == 3 or image.shape[2] == 4)
        height, width = image.shape[:2]
        if image.shape[2] == 3:
            bgraArray = np.zeros((height, width, 4), dtype=np.uint8)
            bgraArray[:, :, :3] = image[:, :, :]
            bgraArray[:, :, 3] = 0xFF
        else: # 4
            bgraArray = image
        pixelBytes = bytearray(bgraArray.tobytes())
        pixelArrayType = (ctypes.c_uint32 * (len(pixelBytes) // 4))
        pixelArray = pixelArrayType.from_buffer(pixelBytes)
        bitmap = MemoryBMP(width, height)
        bitmap.SetAllPixelColors(pixelArray)
        return bitmap

    @staticmethod
    def FromPILImage(image: 'PIL.Image.Image') -> 'MemoryBMP':
        """
        Create a `MemoryBMP` from a PIL Image.
        """
        assert image.mode == 'RGB' or image.mode == 'RGBA'
        try:
            import numpy as np
            imgArray = np.array(image)
            if image.mode == 'RGB':
                imgArray = imgArray[:, :, ::-1]
            else: # 'RGBA'
                imgArray = imgArray[:, :, [2, 1, 0, 3]]
            return Bitmap.FromNDArray(imgArray)
        except:
            if image.mode == 'RGB':
                rgbaImg = image.convert('RGBA')
                rgbaBytes = rgbaImg.tobytes()
            else: # 'RGBA'
                rgbaBytes = image.tobytes()
            pixelBytes = bytearray(rgbaBytes)
            for i in range(0, len(pixelBytes), 4):
                pixel = pixelBytes[i:i+4]
                pixelBytes[i:i+4] = pixel[2], pixel[1], pixel[0], pixel[3]
            pixelArrayType = (ctypes.c_uint32 * (len(pixelBytes) // 4))
            pixelArray = pixelArrayType.from_buffer(pixelBytes)
            bitmap = MemoryBMP(image.width, image.height)
            bitmap.SetAllPixelColors(pixelArray)
            return bitmap

    def ToFile(self, savePath: str, *, quality: int = None) -> bool:
        """
        Save to a file.
        savePath: str, should end with .bmp, .jpg, .jpeg, .png, .gif, .tif, .tiff.
        quality: int, 1-100, only used when save to jpeg.
        Return bool, True if succeed otherwise False.
        Note: If file extension is .gif or .tiff, it is only saved as a single frame.
              If you want to save a gif or a tiff file with multiple frames, use `GIF.ToGifFile` or `TIFF.ToTiffFile`.
        """
        name, ext = os.path.splitext(savePath)
        extMap = {'.bmp': 'image/bmp',
                  '.jpg': 'image/jpeg',
                  '.jpeg': 'image/jpeg',
                  '.gif': 'image/gif',
                  '.tif': 'image/tiff',
                  '.tiff': 'image/tiff',
                  '.png': 'image/png',
                  }
        gdiplusImageFormat = extMap.get(ext.lower(), 'image/png')
        gdiStatus = _DllClient.instance().dll.BitmapToFile(ctypes.c_size_t(self._bitmap), ctypes.c_wchar_p(savePath), ctypes.c_wchar_p(gdiplusImageFormat), quality or 80)
        return gdiStatus == 0

    def ToBytes(self, format: str, *, quality: int = None) -> bytearray:
        """
        Convert to a bytearray in the specified format.
        format: str, The desired output format. Supported formats include:
            - 'BGRA': Raw pixel data without any file header, byte order is B G R A.
            - 'bmp', 'jpg', 'jpeg', 'gif', 'tif', 'tiff', 'png':
              Standard image file formats with corresponding file headers.
        quality: int, 1-100, only used when format is jpg and jpeg.
        Note: If format is gif or tiff, only the active single frame is saved to a bytearray.
              Currently multiple frames are not supported.
        """
        format = format.lower()
        if format == 'bgra':
            return bytearray(memoryview(self.GetAllPixelColors()))

        if format[0] != '.':
            format = '.' + format
        extMap = {'.bmp': 'image/bmp',
                  '.jpg': 'image/jpeg',
                  '.jpeg': 'image/jpeg',
                  '.gif': 'image/gif',
                  '.tif': 'image/tiff',
                  '.tiff': 'image/tiff',
                  '.png': 'image/png',
                  }
        gdiplusImageFormat = extMap.get(format.lower(), 'image/png')
        stream = ctypes.c_size_t()
        gdiStatus = _DllClient.instance().dll.BitmapToStream(
            ctypes.c_size_t(self._bitmap), ctypes.byref(stream), ctypes.c_wchar_p(gdiplusImageFormat), quality or 80)
        if stream.value == 0:
            return None
        streamSize = _DllClient.instance().dll.GetStreamSize(stream)
        if streamSize == 0:
            return None
        data = bytearray(streamSize)
        cdata = (ctypes.c_ubyte * streamSize).from_buffer(data)
        streamSize = _DllClient.instance().dll.CopyStreamData(stream, cdata, streamSize)
        _DllClient.instance().dll.ReleaseStream(stream)
        return data

    @property
    def Bytes(self) -> bytearray:
        """
        Convert to PNG encoded image bytes.
        Use `ToBytes(format)` when you need jpg, bmp, bgra, or another supported format.
        """
        return self.ToBytes('png')

    def ToPILImage(self) -> 'PIL.Image.Image':
        """
        Convert to a PIL image.
        usage:
        image = bitmap.ToPILImage()
        image.save("pil.png")
        image.save("pil.png")
        image.convert('RGB').save('pil.jpg', quality=80, optimize=True)
        """
        from PIL import Image
        return Image.frombytes('RGBA', (self.Width, self.Height), self.ToBytes('BGRA'), 'raw', 'BGRA')

    def ToNDArray(self) -> 'numpy.ndarray':
        """
        Convert to a numpy.ndarray(shape=(height,width,4), compatible with OpenCV).
        usage:
        bgraImage = bitmap.ToNDArray()
        bgrImage = cv2.cvtColor(bgraImage, cv2.COLOR_BGRA2BGR)
        """
        import numpy as np
        npArray = np.frombuffer(self.ToBytes('BGRA'), dtype=np.uint8)
        return npArray.reshape((self.Height, self.Width, 4))

    def GetRawFormat(self) -> int:
        """
        return a int value in class `RawFormat`
        """
        if self._format == RawFormat.Undefined:
            formatType = ctypes.c_uint()
            _DllClient.instance().dll.BitmapGetRawFormat(ctypes.c_size_t(self._bitmap), ctypes.byref(formatType))
            self._format = formatType.value
        return self._format

    def GetRawFormatStr(self) -> str:
        """
        return the string description of `RawFormat` value
        """
        if not self._formatStr:
            self._formatStr = _GetDictKeyName(RawFormat.__dict__, self.GetRawFormat())
        return self._formatStr

    def GetPixelColor(self, x: int, y: int) -> int:
        """
        Get color value of a pixel.
        x: int.
        y: int.
        Return int, ARGB(0xAARRGGBB) color format.
        b = argb & 0x0000_00FF
        g = (argb & 0x0000_FF00) >> 8
        r = (argb & 0x00FF_0000) >> 16
        a = (argb & 0xFF00_0000) >> 24
        """
        return _DllClient.instance().dll.BitmapGetPixel(ctypes.c_size_t(self._bitmap), x, y)

    def SetPixelColor(self, x: int, y: int, argb: int) -> bool:
        """
        Set color value of a pixel.
        x: int.
        y: int.
        argb: int, ARGB(0xAARRGGBB) color format.
        Return bool, True if succeed otherwise False.
        """
        gdiStatus = _DllClient.instance().dll.BitmapSetPixel(ctypes.c_size_t(self._bitmap), x, y, argb)
        return gdiStatus == 0

    def GetPixelColorsHorizontally(self, x: int, y: int, count: int) -> ctypes.Array:
        """
        x: int.
        y: int.
        count: int.
        Return `ctypes.Array`, an iterable array of int values in ARGB(0xAARRGGBB) color format form point x,y horizontally.
        """
        #assert count <= self.Width * (self.Height - y) - x, 'count > max available from x,y'
        arrayType = ctypes.c_uint32 * count
        values = arrayType()
        gdiStatus = _DllClient.instance().dll.BitmapGetPixelsHorizontally(ctypes.c_size_t(self._bitmap), x, y, values, count)
        return values

    def SetPixelColorsHorizontally(self, x: int, y: int, colors: Sequence[int]) -> bool:
        """
        Set pixel colors form x,y horizontally.
        x: int.
        y: int.
        colors: Sequence[int], an iterable list of int color values in ARGB(0xAARRGGBB) color format,
            use ctypes.Array for better performance, such as `ctypes.c_uint32 * length`.
        Return bool, True if succeed otherwise False.
        """
        count = len(colors)
        #assert count <= self.Width * (self.Height - y) - x, 'len(colors) > max available from x,y'
        if not isinstance(colors, ctypes.Array):
            arrayType = ctypes.c_uint32 * count
            colors = arrayType(*colors)
        gdiStatus = _DllClient.instance().dll.BitmapSetPixelsHorizontally(ctypes.c_size_t(self._bitmap), x, y, colors, count)
        return gdiStatus == 0

    def GetPixelColorsVertically(self, x: int, y: int, count: int) -> ctypes.Array:
        """
        x: int.
        y: int.
        count: int.
        Return `ctypes.Array`, an iterable array of int values in ARGB(0xAARRGGBB) color format form point x,y vertically.
        """
        #assert count <= self.Height * (self.Width - x) - y, 'count > max available from x,y'
        arrayType = ctypes.c_uint32 * count
        values = arrayType()
        gdiStatus = _DllClient.instance().dll.BitmapGetPixelsVertically(ctypes.c_size_t(self._bitmap), x, y, values, count)
        return values

    def SetPixelColorsVertically(self, x: int, y: int, colors: Sequence[int]) -> bool:
        """
        Set pixel colors form x,y vertically.
        x: int.
        y: int.
        colors: Sequence[int], an iterable list of int color values in ARGB(0xAARRGGBB) color format,
            use ctypes.Array for better performance, such as `ctypes.c_uint32 * length`.
        Return bool, True if succeed otherwise False.
        """
        count = len(colors)
        #assert count <= self.Height * (self.Width - x) - y, 'len(colors) > max available from x,y'
        if not isinstance(colors, ctypes.Array):
            arrayType = ctypes.c_uint32 * count
            colors = arrayType(*colors)
        gdiStatus = _DllClient.instance().dll.BitmapSetPixelsVertically(ctypes.c_size_t(self._bitmap), x, y, colors, count)
        return gdiStatus == 0

    def GetPixelColorsOfRow(self, y: int) -> ctypes.Array:
        """
        y: int, row index.
        Return `ctypes.Array`, an iterable array of int values in ARGB(0xAARRGGBB) color format of y row.
        """
        return self.GetPixelColorsOfRect(0, y, self.Width, 1)

    def GetPixelColorsOfColumn(self, x: int) -> ctypes.Array:
        """
        x: int, column index.
        Return `ctypes.Array`, an iterable array of int values in ARGB(0xAARRGGBB) color format of x column.
        """
        return self.GetPixelColorsOfRect(x, 0, 1, self.Height)

    def GetPixelColorsOfRect(self, x: int, y: int, width: int, height: int) -> ctypes.Array:
        """
        x: int.
        y: int.
        width: int.
        height: int.
        Return `ctypes.Array`, an iterable array of int values in ARGB(0xAARRGGBB) color format of the input rect.
        """
        arrayType = ctypes.c_uint32 * (width * height)
        values = arrayType()
        gdiStatus = _DllClient.instance().dll.BitmapGetPixelsOfRect(ctypes.c_size_t(self._bitmap), x, y, width, height, values)
        return values

    def SetPixelColorsOfRect(self, x: int, y: int, width: int, height: int, colors: Sequence[int]) -> bool:
        """
        x: int.
        y: int.
        width: int.
        height: int.
        colors: Sequence[int], a sequence of int values in ARGB(0xAARRGGBB) color format, it's length must equal to width*height,
            use ctypes.Array for better performance, such as `ctypes.c_uint32 * (width*height)`.
        Return bool.
        """
        #assert len(colors) == width * height, 'len(colors) != width * height'
        if not isinstance(colors, ctypes.Array):
            arrayType = ctypes.c_uint32 * (width * height)
            colors = arrayType(*colors)
        gdiStatus = _DllClient.instance().dll.BitmapSetPixelsOfRect(ctypes.c_size_t(self._bitmap), x, y, width, height, colors)
        return gdiStatus == 0

    def GetPixelColorsOfRects(self, rects: List[Tuple[int, int, int, int]]) -> List[ctypes.Array]:
        """
        rects: List[Tuple[int, int, int, int]], such as [(0,0,10,10), (10,10,20,20), (x,y,width,height)].
        Return List[ctypes.Array], a list whose elements are ctypes.Array which is an iterable array of
               int values in ARGB(0xAARRGGBB) color format.
        """
        return [self.GetPixelColorsOfRect(x, y, width, height) for x, y, width, height in rects]

    def GetAllPixelColors(self) -> ctypes.Array:
        """
        Return `ctypes.Array`, an iterable array of int values in ARGB(0xAARRGGBB) color format.
        """
        return self.GetPixelColorsOfRect(0, 0, self.Width, self.Height)

    def SetAllPixelColors(self, colors: Sequence[int]) -> bool:
        """
        colors: Sequence[int], a sequence of int values in ARGB(0xAARRGGBB) color format, it's length must equal to width*height,
            use ctypes.Array for better performance, such as `ctypes.c_uint32 * (width*height)`.
        Return bool.
        """
        return self.SetPixelColorsOfRect(0, 0, self.Width, self.Height, colors)

    def Clear(self, color: int = 0xFFFFFFFF, x: int = 0, y: int = 0, width: int = 0, height: int = 0) -> bool:
        """
        Set the color of rect(x,y,width,height).
        color: int, ARGB(0xAARRGGBB) color format.
        x: int.
        y: int.
        width: int, if == 0, the width will be self.Width-x
        height: int, if == 0, the height will be self.Height-y
        Return bool.
        """
        if width == 0:
            width = self.Width - x
        if height == 0:
            height = self.Height - y
        arrayType = ctypes.c_uint * (width * height)
        nativeArray = arrayType(*[color]*(width * height))
        return self.SetPixelColorsOfRect(x, y, width, height, nativeArray)

    def Clone(self) -> 'MemoryBMP':
        """
        Return `Bitmap`'s subclass instance.
        The cloned Bitmap's RawFormat is same as original Bitmap.
        If Bitmap is multiple frames, the cloned Bitmap is also multiple frames.
        """
        cbmp = _DllClient.instance().dll.BitmapClone(ctypes.c_size_t(self._bitmap), 0, 0, self._width, self._height)
        return Bitmap._FromGdiplusBitmap(cbmp)

    def Copy(self, x: int = 0, y: int = 0, width: int = 0, height: int = 0) -> 'MemoryBMP':
        """
        x: int, must >= 0.
        y: int, must >= 0.
        width: int, must <= self.Width-x.
        height: int, must <= self.Height-y.
        Return `MemoryBMP`, a new Bitmap copied from (x,y,width,height).
        If Bitmap is multiple frames, the cloned Bitmap is only single frame of the active frame.
        """
        if width == 0:
            width = self.Width - x
        if height == 0:
            height = self.Height - y
        nativeArray = self.GetPixelColorsOfRect(x, y, width, height)
        bitmap = MemoryBMP(width, height)
        bitmap.SetPixelColorsOfRect(0, 0, width, height, nativeArray)
        return bitmap
        # cbmp = _DllClient.instance().dll.BitmapClone(ctypes.c_size_t(self._bitmap), x, y, width, height)
        # return Bitmap._FromGdiplusBitmap(cbmp)

    def Paste(self, x: int, y: int, bitmap: 'Bitmap') -> bool:
        """
        Paste bitmap to (x,y) of self, modify the original Bitmap,
            if x < 0 or x+bitmap.Width > self.Width, only the intersection part of bitmap is pasted,
            if y < 0 or y+bitmap.Height > self.Height, only the intersection part of bitmap is pasted.
        x: int, can < 0.
        y: int, can < 0.
        bitmap: `Bitmap`.
        Return bool, True if bitmap or a part of bitmap is pasted.
        """
        left, top, right, bottom = max(0, x), max(0, y), min(self.Width, x + bitmap.Width), min(self.Height, y + bitmap.Height)
        width, height = right - left, bottom - top
        if width <= 0 or height <= 0:
            return False
        srcX = 0 if x >= 0 else -x
        srcY = 0 if y >= 0 else -y
        nativeArray = bitmap.GetPixelColorsOfRect(srcX, srcY, width, height)
        return self.SetPixelColorsOfRect(left, top, width, height, nativeArray)

    def PastePart(self, dstX: int, dstY: int, srcBitmap: 'Bitmap', srcX: int = 0, srcY: int = 0, srcWidth: int = 0, srcHeight: int = 0) -> bool:
        """
        Paste (srcX, srcY, srcWidth, srcHeight) of bitmap to (dstX, dstY) of self, modify the original Bitmap,
            only the intersection part of the bitmap is pasted.
        dstX: int, must >= 0.
        dstY: int, must >= 0.
        srcBitmap: `Bitmap`.
        srcX: int, must >= 0.
        srcY: int, must >= 0.
        srcWidth: int, must >= 0 and <= srcBitmap.Width - srcX.
        srcHeight: int, must >= 0 and <= srcBitmap.Height - srcY.
        Return bool, True if a part of srcBitmap is pasted.
        """
        if srcWidth == 0:
            srcWidth = srcBitmap.Width - srcX
        if srcHeight == 0:
            srcHeight = srcBitmap.Height - srcY
        left, top, right, bottom = max(0, dstX), max(0, dstY), min(self.Width, dstX + srcWidth), min(self.Height, dstY + srcHeight)
        width, height = right - left, bottom - top
        if width <= 0 or height <= 0:
            return False
        nativeArray = srcBitmap.GetPixelColorsOfRect(srcX, srcY, width, height)
        return self.SetPixelColorsOfRect(dstX, dstY, width, height, nativeArray)

    def Resize(self, width: int, height: int) -> 'MemoryBMP':
        """
        Resize a copy of the original to size (width, height), the original Bitmap is not modified.
        width: int.
        height: int.
        Return a new `MemoryBMP`, the original is not modified.
        """
        cbmp = _DllClient.instance().dll.BitmapResize(ctypes.c_size_t(self._bitmap), width, height)
        return Bitmap._FromGdiplusBitmap(cbmp)

    def Rotate(self, angle: float, backgroundColor: int = 0xFFFFFFFF) -> 'MemoryBMP':
        """
        Rotate angle degrees clockwise around the center point.
        Return a copy of the original with angle, the original Bitmap is not modified.
        angle: float, closewise.
        backgroundColor: int, ARGB(0xAARRGGBB) color format.
        Return a new `MemoryBMP`, the new Bitmap size may not be the same as the original.
        """
        cbmp = _DllClient.instance().dll.BitmapRotate(ctypes.c_size_t(self._bitmap), ctypes.c_float(angle), backgroundColor)
        return Bitmap._FromGdiplusBitmap(cbmp)

    def RotateFlip(self, rotateFlip: int) -> 'MemoryBMP':
        """
        Rotate 90*n or Filp a copy of the original, the original Bitmap is not modified.
        rotateFlip: int, a value in class `RotateFlipType`.
        Return a new `MemoryBMP`, the original is not modified.
        """
        bitmap = self.Copy()
        gdiStatus = _DllClient.instance().dll.BitmapRotateFlip(ctypes.c_size_t(bitmap._bitmap), rotateFlip)
        bitmap._GetSize()
        return bitmap

    def RotateWithSameSize(self, dx: float, dy: float, angle: float, backgroundColor: int = 0xFFFFFFFF) -> 'MemoryBMP':
        """
        Rotate angle degrees clockwise around the point (dx, dy) from a copy, the original Bitmap is not modified.
        angle: float, closewise.
        backgroundColor: int, ARGB(0xAARRGGBB) color format.
        Return a new `MemoryBMP`, the original is not modified.
        """
        cbmp = _DllClient.instance().dll.BitmapRotateWithSameSize(ctypes.c_size_t(self._bitmap),
            ctypes.c_float(dx), ctypes.c_float(dy), ctypes.c_float(angle), backgroundColor)
        return Bitmap._FromGdiplusBitmap(cbmp)

    def __str__(self) -> str:
        return '{}(Width={}, Height={})'.format(self.__class__.__name__, self._width, self._height)

    def __repr__(self) -> str:
        return '<{}(Width={}, Height={}) at 0x{:X}>'.format(self.__class__.__name__, self._width, self._height, id(self))


class MultiFrameBitmap(Bitmap):
    def __init__(self, width: int = 0, height: int = 0):
        super().__init__(width, height)
        self._frameCount = 0
        self._index = 0

    def SelectActiveFrame(self, index: int) -> bool:
        gdiStatus = _DllClient.instance().dll.MultiBitmapSelectActiveFrame(ctypes.c_size_t(self._bitmap), index)
        return gdiStatus == 0

    def GetFrameCount(self) -> int:
        return self._frameCount

    def __iter__(self):
        self._index = 0
        return self

    def __next__(self) -> Bitmap:
        if self._index < self._frameCount:
            self.SelectActiveFrame(self._index)
            self._GetSize()
            self._index += 1
            return self.Copy()
        else:
            raise StopIteration

    def __str__(self) -> str:
        return '{}(Width={}, Height={}, FrameCount={})'.format(self.__class__.__name__, self._width, self._height, self._frameCount)

    def __repr__(self) -> str:
        return '<{}(Width={}, Height={}, FrameCount={}) at 0x{:X}>'.format(self.__class__.__name__, self._width, self._height, self._frameCount, id(self))


class MemoryBMP(Bitmap):
    pass


class BMP(Bitmap):
    pass


class JPEG(Bitmap):
    pass


class PNG(Bitmap):
    pass


class EMF(Bitmap):
    pass


class WMF(Bitmap):
    pass


class ICON(Bitmap):
    pass


class EXIF(Bitmap):
    pass


class TIFF(MultiFrameBitmap):
    @staticmethod
    def ToTiffFile(path: str, bitmaps: List['Bitmap']) -> bool:
        '''
        Save a list of bitmaps to a multi frame tiff file.
        path: str, file path.
        bitmaps: List[Bitmap].
        '''
        cbitmaps = (ctypes.c_size_t * len(bitmaps))()
        for i, bmp in enumerate(bitmaps):
            cbitmaps[i] = bmp._bitmap
        gdiStatus = _DllClient.instance().dll.MultiBitmapToFile(cbitmaps, None, len(bitmaps),
                                                                ctypes.c_wchar_p(path), "image/tiff")
        return gdiStatus == 0


class GIF(MultiFrameBitmap):
    def __init__(self, width: int = 0, height: int = 0):
        super().__init__(width, height)
        self._frameDelay = ()

    def _GetGifDealy(self):
        if self._bitmap:
            delayDataSize = _DllClient.instance().dll.MultiBitmapGetFrameDelaySize(ctypes.c_size_t(self._bitmap))
            delayData = (ctypes.c_byte * delayDataSize)()
            valueOffset = ctypes.c_int()
            gdiStatus = _DllClient.instance().dll.MultiBitmapGetFrameDelay(ctypes.c_size_t(self._bitmap), delayData, delayDataSize, ctypes.byref(valueOffset))
            if gdiStatus == 0:
                valueOffset = valueOffset.value
                # the uint of frame delay is 1/100 second
                self._frameDelay = tuple(10*int.from_bytes(delayData[i:i+4], byteorder='little') for i in range(valueOffset, valueOffset+4*self._frameCount, 4))

    def GetFrameDelay(self, index: int) -> int:
        '''
        return frame delay in milliseconds
        '''
        return self._frameDelay[index]

    def GetFrameDelays(self) -> List[int]:
        '''
        return a list of frame delays in milliseconds
        '''
        return list(self._frameDelay)

    @staticmethod
    def ToGifFile(path: str, bitmaps: List[Bitmap], delays: List[int] = None) -> bool:
        '''
        Save a list of bitmaps to a multi frame gif file.
        path: str, file path.
        bitmaps: List[Bitmap].
        delays: List[int], frame delay time in milliseconds.
        Note: every frame delay must be > 10 ms.
        '''
        assert len(bitmaps) == len(delays)
        blen = len(bitmaps)
        cbitmaps = (ctypes.c_size_t * blen)()
        cdelays = (ctypes.c_uint32 * blen)()
        for i, bmp in enumerate(bitmaps):
            cbitmaps[i] = bmp._bitmap
            cdelays[i] = delays[i] // 10
        gdiStatus = _DllClient.instance().dll.SaveGif(cbitmaps, cdelays, blen, ctypes.c_wchar_p(path))
        return gdiStatus == 0


_ClipboardLock = threading.Lock()


def _OpenClipboard(value):
    end = ProcessTime() + 0.2
    while ProcessTime() < end:
        ret = ctypes.windll.user32.OpenClipboard(value)
        if ret:
            return ret
        time.sleep(0.005)


def GetClipboardFormats() -> Dict[int, str]:
    '''
    获取当前剪贴板支持的所有格式
    Get clipboard formats that system clipboard has currently.
    Return Dict[int, str].
    The key is a int value in class `ClipboardFormat` or othes values that apps registered by ctypes.windll.user32.RegisterClipboardFormatW
    '''
    formats = {}
    with _ClipboardLock:
        if _OpenClipboard(0):
            formatType = 0
            arrayType = ctypes.c_wchar * 64
            while True:
                formatType = ctypes.windll.user32.EnumClipboardFormats(formatType)
                if formatType == 0:
                    break
                values = arrayType()
                ctypes.windll.user32.GetClipboardFormatNameW(formatType, values, len(values))
                formatName = values.value
                if not formatName:
                    formatName = _GetDictKeyName(ClipboardFormat.__dict__, formatType, lambda key: key.startswith('CF_'))
                formats[formatType] = formatName
            ctypes.windll.user32.CloseClipboard()
    return formats


def GetClipboardText() -> str:
    """
    获取剪贴板纯文本
    :return:
    """
    with _ClipboardLock:
        if _OpenClipboard(0):
            if ctypes.windll.user32.IsClipboardFormatAvailable(ClipboardFormat.CF_UNICODETEXT):
                hClipboardData = ctypes.windll.user32.GetClipboardData(ClipboardFormat.CF_UNICODETEXT)
                hText = ctypes.windll.kernel32.GlobalLock(ctypes.c_void_p(hClipboardData))
                text = ctypes.c_wchar_p(hText).value
                ctypes.windll.kernel32.GlobalUnlock(ctypes.c_void_p(hClipboardData))
                ctypes.windll.user32.CloseClipboard()
                if text is None:
                    return ''
                return text
    return ''


def SetClipboardText(text: str) -> bool:
    """
    设置剪贴板纯文本
    """
    ret = False
    with _ClipboardLock:
        if _OpenClipboard(0):
            ctypes.windll.user32.EmptyClipboard()
            textByteLen = (len(text) + 1) * 2
            hClipboardData = ctypes.windll.kernel32.GlobalAlloc(0x2, textByteLen)  # GMEM_MOVEABLE
            hDestText = ctypes.windll.kernel32.GlobalLock(ctypes.c_void_p(hClipboardData))
            ctypes.cdll.msvcrt.wcsncpy(ctypes.c_wchar_p(hDestText), ctypes.c_wchar_p(text), ctypes.c_size_t(textByteLen // 2))
            ctypes.windll.kernel32.GlobalUnlock(ctypes.c_void_p(hClipboardData))
            # system owns hClipboardData after calling SetClipboardData,
            # application can not write to or free the data once ownership has been transferred to the system
            if ctypes.windll.user32.SetClipboardData(ctypes.c_uint(ClipboardFormat.CF_UNICODETEXT), ctypes.c_void_p(hClipboardData)):
                ret = True
            else:
                ctypes.windll.kernel32.GlobalFree(ctypes.c_void_p(hClipboardData))
            ctypes.windll.user32.CloseClipboard()
    return ret


def GetClipboardHtml() -> str:
    """
    获取剪贴板 HTML 格式内容
    Note: the positions(StartHTML, EndHTML ...) are valid for utf-8 encoding html text,
        when the utf-8 encoding html text is decoded to Python unicode str,
        the positions may not correspond to the actual positions in the returned str.
    """
    with _ClipboardLock:
        if _OpenClipboard(0):
            if ctypes.windll.user32.IsClipboardFormatAvailable(ClipboardFormat.CF_HTML):
                hClipboardData = ctypes.windll.user32.GetClipboardData(ClipboardFormat.CF_HTML)
                hText = ctypes.windll.kernel32.GlobalLock(ctypes.c_void_p(hClipboardData))
                v = ctypes.c_char_p(hText).value
                ctypes.windll.kernel32.GlobalUnlock(ctypes.c_void_p(hClipboardData))
                ctypes.windll.user32.CloseClipboard()
                if v is None:
                    return ''
                return v.decode('utf-8')
    return ''


def SetClipboardHtml(htmlText: str) -> bool:
    """
    设置剪贴板 HTML 格式
    htmlText: str, such as '<h1>Title</h1><h3>Hello</h3><p>hello world</p>'
    Return bool, True if succeed otherwise False.
    Refer: https://docs.microsoft.com/en-us/troubleshoot/cpp/add-html-code-clipboard
    """
    u8Html = htmlText.encode('utf-8')
    formatBytes = b'Version:0.9\r\nStartHTML:00000000\r\nEndHTML:00000000\r\nStartFragment:00000000\r\nEndFragment:00000000\r\n<html>\r\n<body>\r\n<!--StartFragment-->{}<!--EndFragment-->\r\n</body>\r\n</html>'
    startHtml = formatBytes.find(b'<html>')
    endHtml = len(formatBytes) + len(u8Html) - 2
    startFragment = formatBytes.find(b'{}')
    endFragment = formatBytes.find(b'<!--EndFragment-->') + len(u8Html) - 2
    formatBytes = formatBytes.replace(b'StartHTML:00000000', 'StartHTML:{:08}'.format(startHtml).encode('utf-8'))
    formatBytes = formatBytes.replace(b'EndHTML:00000000', 'EndHTML:{:08}'.format(endHtml).encode('utf-8'))
    formatBytes = formatBytes.replace(b'StartFragment:00000000', 'StartFragment:{:08}'.format(startFragment).encode('utf-8'))
    formatBytes = formatBytes.replace(b'EndFragment:00000000', 'EndFragment:{:08}'.format(endFragment).encode('utf-8'))
    u8Result = formatBytes.replace(b'{}', u8Html)
    ret = False
    with _ClipboardLock:
        if _OpenClipboard(0):
            ctypes.windll.user32.EmptyClipboard()
            hClipboardData = ctypes.windll.kernel32.GlobalAlloc(0x2002, len(u8Result) + 4)  # GMEM_MOVEABLE |GMEM_DDESHARE
            hDestText = ctypes.windll.kernel32.GlobalLock(ctypes.c_void_p(hClipboardData))
            ctypes.cdll.msvcrt.strncpy(ctypes.c_char_p(hDestText), ctypes.c_char_p(u8Result), len(u8Result))
            ctypes.windll.kernel32.GlobalUnlock(ctypes.c_void_p(hClipboardData))
            # system owns hClipboardData after calling SetClipboardData,
            # application can not write to or free the data once ownership has been transferred to the system
            if ctypes.windll.user32.SetClipboardData(ctypes.c_uint(ClipboardFormat.CF_HTML), ctypes.c_void_p(hClipboardData)):
                ret = True
            else:
                ctypes.windll.kernel32.GlobalFree(ctypes.c_void_p(hClipboardData))
            ctypes.windll.user32.CloseClipboard()
    return ret


def GetClipboardBitmap() -> Optional[Bitmap]:
    """
    获取剪贴板位图
    :return:
    """
    with _ClipboardLock:
        if _OpenClipboard(0):
            if ctypes.windll.user32.IsClipboardFormatAvailable(ClipboardFormat.CF_BITMAP):
                hClipboardData = ctypes.windll.user32.GetClipboardData(ClipboardFormat.CF_BITMAP)
                cbmp = _DllClient.instance().dll.BitmapFromHBITMAP(ctypes.c_size_t(hClipboardData), 0, 0, 0, 0)
                bitmap = Bitmap._FromGdiplusBitmap(cbmp)
                ctypes.windll.user32.CloseClipboard()
                return bitmap
    return None


def SetClipboardBitmap(bitmap: Bitmap) -> bool:
    """
    设置剪贴板位图
    """
    ret = False
    with _ClipboardLock:
        if bitmap._bitmap and _OpenClipboard(0):
            ctypes.windll.user32.EmptyClipboard()
            hBitmap = _DllClient.instance().dll.BitmapToHBITMAP(ctypes.c_size_t(bitmap._bitmap), 0xFFFFFFFF)
            hBitmap2 = ctypes.windll.gdi32.CreateBitmap(bitmap.Width, bitmap.Height, 1, 32, 0)
            hdc = ctypes.windll.user32.GetDC(0)
            hdc1 = ctypes.windll.gdi32.CreateCompatibleDC(ctypes.c_void_p(hdc))
            hdc2 = ctypes.windll.gdi32.CreateCompatibleDC(ctypes.c_void_p(hdc))
            ctypes.windll.user32.ReleaseDC(0, ctypes.c_void_p(hdc))
            hOldBmp1 = ctypes.windll.gdi32.SelectObject(ctypes.c_void_p(hdc1), ctypes.c_void_p(hBitmap))
            hOldBmp2 = ctypes.windll.gdi32.SelectObject(ctypes.c_void_p(hdc2), ctypes.c_void_p(hBitmap2))
            ctypes.windll.gdi32.BitBlt(ctypes.c_void_p(hdc2), 0, 0, bitmap.Width, bitmap.Height, ctypes.c_void_p(hdc1), 0, 0, 0x00CC0020)  # SRCCOPY
            ctypes.windll.gdi32.SelectObject(ctypes.c_void_p(hdc1), ctypes.c_void_p(hOldBmp1))
            ctypes.windll.gdi32.SelectObject(ctypes.c_void_p(hdc2), ctypes.c_void_p(hOldBmp2))
            ctypes.windll.gdi32.DeleteDC(ctypes.c_void_p(hdc1))
            ctypes.windll.gdi32.DeleteDC(ctypes.c_void_p(hdc2))
            ctypes.windll.gdi32.DeleteObject(ctypes.c_void_p(hBitmap))
            # system owns hClipboardData after calling SetClipboardData,
            # application can not write to or free the data once ownership has been transferred to the system
            if ctypes.windll.user32.SetClipboardData(ctypes.c_uint(ClipboardFormat.CF_BITMAP), ctypes.c_void_p(hBitmap2)):
                ret = True
            else:
                ctypes.windll.gdi32.DeleteObject(ctypes.c_void_p(hBitmap2))
            ctypes.windll.user32.CloseClipboard()
    return ret


def Input(prompt: str, consoleColor: int = ConsoleColor.Default) -> str:
    Logger.Write(prompt, consoleColor, writeToFile=False)
    return input()


def InputColorfully(prompt: str, consoleColor: int = ConsoleColor.Default) -> str:
    Logger.ColorfullyWrite(prompt, consoleColor, writeToFile=False)
    return input()


_PatternIdInterfaces = None


def GetPatternIdInterface(patternId: int):
    """
    Get pattern COM interface by pattern id.
    patternId: int, a value in class `PatternId`.
    Return comtypes._cominterface_meta.
    """
    global _PatternIdInterfaces
    if not _PatternIdInterfaces:
        _PatternIdInterfaces = {
            # PatternId.AnnotationPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationAnnotationPattern,
            # PatternId.CustomNavigationPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationCustomNavigationPattern,
            PatternId.DockPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationDockPattern,
            # PatternId.DragPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationDragPattern,
            # PatternId.DropTargetPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationDropTargetPattern,
            PatternId.ExpandCollapsePattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationExpandCollapsePattern,
            PatternId.GridItemPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationGridItemPattern,
            PatternId.GridPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationGridPattern,
            PatternId.InvokePattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationInvokePattern,
            PatternId.ItemContainerPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationItemContainerPattern,
            PatternId.LegacyIAccessiblePattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationLegacyIAccessiblePattern,
            PatternId.MultipleViewPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationMultipleViewPattern,
            # PatternId.ObjectModelPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationObjectModelPattern,
            PatternId.RangeValuePattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationRangeValuePattern,
            PatternId.ScrollItemPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationScrollItemPattern,
            PatternId.ScrollPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationScrollPattern,
            PatternId.SelectionItemPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationSelectionItemPattern,
            PatternId.SelectionPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationSelectionPattern,
            # PatternId.SpreadsheetItemPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationSpreadsheetItemPattern,
            # PatternId.SpreadsheetPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationSpreadsheetPattern,
            # PatternId.StylesPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationStylesPattern,
            PatternId.SynchronizedInputPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationSynchronizedInputPattern,
            PatternId.TableItemPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationTableItemPattern,
            PatternId.TablePattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationTablePattern,
            # PatternId.TextChildPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationTextChildPattern,
            # PatternId.TextEditPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationTextEditPattern,
            PatternId.TextPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationTextPattern,
            # PatternId.TextPattern2: _AutomationClient.instance().UIAutomationCore.IUIAutomationTextPattern2,
            PatternId.TogglePattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationTogglePattern,
            PatternId.TransformPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationTransformPattern,
            # PatternId.TransformPattern2: _AutomationClient.instance().UIAutomationCore.IUIAutomationTransformPattern2,
            PatternId.ValuePattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationValuePattern,
            PatternId.VirtualizedItemPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationVirtualizedItemPattern,
            PatternId.WindowPattern: _AutomationClient.instance().UIAutomationCore.IUIAutomationWindowPattern,
        }
        debug = False
        # the following patterns doesn't exist on Windows 7 or lower
        try:
            _PatternIdInterfaces[PatternId.AnnotationPattern] = _AutomationClient.instance().UIAutomationCore.IUIAutomationAnnotationPattern
        except:
            if debug:
                Logger.WriteLine('UIAutomationCore does not have AnnotationPattern.', ConsoleColor.Yellow)
        try:
            _PatternIdInterfaces[PatternId.CustomNavigationPattern] = _AutomationClient.instance().UIAutomationCore.IUIAutomationCustomNavigationPattern
        except:
            if debug:
                Logger.WriteLine('UIAutomationCore does not have CustomNavigationPattern.', ConsoleColor.Yellow)
        try:
            _PatternIdInterfaces[PatternId.DragPattern] = _AutomationClient.instance().UIAutomationCore.IUIAutomationDragPattern
        except:
            if debug:
                Logger.WriteLine('UIAutomationCore does not have DragPattern.', ConsoleColor.Yellow)
        try:
            _PatternIdInterfaces[PatternId.DropTargetPattern] = _AutomationClient.instance().UIAutomationCore.IUIAutomationDropTargetPattern
        except:
            if debug:
                Logger.WriteLine('UIAutomationCore does not have DropTargetPattern.', ConsoleColor.Yellow)
        try:
            _PatternIdInterfaces[PatternId.ObjectModelPattern] = _AutomationClient.instance().UIAutomationCore.IUIAutomationObjectModelPattern
        except:
            if debug:
                Logger.WriteLine('UIAutomationCore does not have ObjectModelPattern.', ConsoleColor.Yellow)
        try:
            _PatternIdInterfaces[PatternId.SpreadsheetItemPattern] = _AutomationClient.instance().UIAutomationCore.IUIAutomationSpreadsheetItemPattern
        except:
            if debug:
                Logger.WriteLine('UIAutomationCore does not have SpreadsheetItemPattern.', ConsoleColor.Yellow)
        try:
            _PatternIdInterfaces[PatternId.SpreadsheetPattern] = _AutomationClient.instance().UIAutomationCore.IUIAutomationSpreadsheetPattern
        except:
            if debug:
                Logger.WriteLine('UIAutomationCore does not have SpreadsheetPattern.', ConsoleColor.Yellow)
        try:
            _PatternIdInterfaces[PatternId.StylesPattern] = _AutomationClient.instance().UIAutomationCore.IUIAutomationStylesPattern
        except:
            if debug:
                Logger.WriteLine('UIAutomationCore does not have StylesPattern.', ConsoleColor.Yellow)
        try:
            _PatternIdInterfaces[PatternId.TextChildPattern] = _AutomationClient.instance().UIAutomationCore.IUIAutomationTextChildPattern
        except:
            if debug:
                Logger.WriteLine('UIAutomationCore does not have TextChildPattern.', ConsoleColor.Yellow)
        try:
            _PatternIdInterfaces[PatternId.TextEditPattern] = _AutomationClient.instance().UIAutomationCore.IUIAutomationTextEditPattern
        except:
            if debug:
                Logger.WriteLine('UIAutomationCore does not have TextEditPattern.', ConsoleColor.Yellow)
        try:
            _PatternIdInterfaces[PatternId.TextPattern2] = _AutomationClient.instance().UIAutomationCore.IUIAutomationTextPattern2
        except:
            if debug:
                Logger.WriteLine('UIAutomationCore does not have TextPattern2.', ConsoleColor.Yellow)
        try:
            _PatternIdInterfaces[PatternId.TransformPattern2] = _AutomationClient.instance().UIAutomationCore.IUIAutomationTransformPattern2
        except:
            if debug:
                Logger.WriteLine('UIAutomationCore does not have TransformPattern2.', ConsoleColor.Yellow)
    return _PatternIdInterfaces[patternId]


"""
Control Pattern Mapping for UI Automation Clients.
Refer https://docs.microsoft.com/en-us/previous-versions//dd319586(v=vs.85)
"""


class AnnotationPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationannotationpattern"""
        self.pattern = pattern

    @property
    def AnnotationTypeId(self) -> int:
        """
        Property AnnotationTypeId.
        Call IUIAutomationAnnotationPattern::get_CurrentAnnotationTypeId.
        Return int, a value in class `AnnotationType`.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationannotationpattern-get_currentannotationtypeid
        """
        return self.pattern.CurrentAnnotationTypeId

    @property
    def AnnotationTypeName(self) -> str:
        """
        Property AnnotationTypeName.
        Call IUIAutomationAnnotationPattern::get_CurrentAnnotationTypeName.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationannotationpattern-get_currentannotationtypename
        """
        return self.pattern.CurrentAnnotationTypeName

    @property
    def Author(self) -> str:
        """
        Property Author.
        Call IUIAutomationAnnotationPattern::get_CurrentAuthor.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationannotationpattern-get_currentauthor
        """
        return self.pattern.CurrentAuthor

    @property
    def DateTime(self) -> str:
        """
        Property DateTime.
        Call IUIAutomationAnnotationPattern::get_CurrentDateTime.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationannotationpattern-get_currentdatetime
        """
        return self.pattern.CurrentDateTime

    @property
    def Target(self) -> 'Control':
        """
        Property Target.
        Call IUIAutomationAnnotationPattern::get_CurrentTarget.
        Return `Control` subclass, the element that is being annotated.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationannotationpattern-get_currenttarget
        """
        ele = self.pattern.CurrentTarget
        return Control.CreateControlFromElement(ele)


class CustomNavigationPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationcustomnavigationpattern"""
        self.pattern = pattern

    def Navigate(self, direction: int) -> 'Control':
        """
        Call IUIAutomationCustomNavigationPattern::Navigate.
        Get the next control in the specified direction within the logical UI tree.
        direction: int, a value in class `NavigateDirection`.
        Return `Control` subclass or None.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationcustomnavigationpattern-navigate
        """
        ele = self.pattern.Navigate(direction)
        return Control.CreateControlFromElement(ele)


class DockPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationdockpattern"""
        self.pattern = pattern

    @property
    def DockPosition(self) -> int:
        """
        Property DockPosition.
        Call IUIAutomationDockPattern::get_CurrentDockPosition.
        Return int, a value in class `DockPosition`.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationdockpattern-get_currentdockposition
        """
        return self.pattern.CurrentDockPosition

    def SetDockPosition(self, dockPosition: int, waitTime: float = OPERATION_WAIT_TIME) -> int:
        """
        Call IUIAutomationDockPattern::SetDockPosition.
        dockPosition: int, a value in class `DockPosition`.
        waitTime: float.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationdockpattern-setdockposition
        """
        ret = self.pattern.SetDockPosition(dockPosition)
        time.sleep(waitTime)
        return ret


class DragPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationdragpattern"""
        self.pattern = pattern

    @property
    def DropEffect(self) -> str:
        """
        Property DropEffect.
        Call IUIAutomationDragPattern::get_CurrentDropEffect.
        Return str, a localized string that indicates what happens
                    when the user drops this element as part of a drag-drop operation.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationdragpattern-get_currentdropeffect
        """
        return self.pattern.CurrentDropEffect

    @property
    def DropEffects(self) -> List[str]:
        """
        Property DropEffects.
        Call IUIAutomationDragPattern::get_CurrentDropEffects, todo SAFEARRAY.
        Return List[str], a list of localized strings that enumerate the full set of effects
                     that can happen when this element as part of a drag-and-drop operation.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationdragpattern-get_currentdropeffects
        """
        return self.pattern.CurrentDropEffects

    @property
    def IsGrabbed(self) -> bool:
        """
        Property IsGrabbed.
        Call IUIAutomationDragPattern::get_CurrentIsGrabbed.
        Return bool, indicates whether the user has grabbed this element as part of a drag-and-drop operation.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationdragpattern-get_currentisgrabbed
        """
        return bool(self.pattern.CurrentIsGrabbed)

    def GetGrabbedItems(self) -> List['Control']:
        """
        Call IUIAutomationDragPattern::GetCurrentGrabbedItems.
        Return List[Control], a list of `Control` subclasses that represent the full set of items
                     that the user is dragging as part of a drag operation.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationdragpattern-getcurrentgrabbeditems
        """
        eleArray = self.pattern.GetCurrentGrabbedItems()
        if eleArray:
            controls = []
            for i in range(eleArray.Length):
                ele = eleArray.GetElement(i)
                con = Control.CreateControlFromElement(element=ele)
                if con:
                    controls.append(con)
            return controls
        return []


class DropTargetPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationdroptargetpattern"""
        self.pattern = pattern

    @property
    def DropTargetEffect(self) -> str:
        """
        Property DropTargetEffect.
        Call IUIAutomationDropTargetPattern::get_CurrentDropTargetEffect.
        Return str, a localized string that describes what happens
                    when the user drops the grabbed element on this drop target.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationdragpattern-get_currentdroptargeteffect
        """
        return self.pattern.CurrentDropTargetEffect

    @property
    def DropTargetEffects(self) -> List[str]:
        """
        Property DropTargetEffects.
        Call IUIAutomationDropTargetPattern::get_CurrentDropTargetEffects, todo SAFEARRAY.
        Return List[str], a list of localized strings that enumerate the full set of effects
                     that can happen when the user drops a grabbed element on this drop target
                     as part of a drag-and-drop operation.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationdragpattern-get_currentdroptargeteffects
        """
        return self.pattern.CurrentDropTargetEffects


class ExpandCollapsePattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationexpandcollapsepattern"""
        self.pattern = pattern

    @property
    def ExpandCollapseState(self) -> int:
        """
        Property ExpandCollapseState.
        Call IUIAutomationExpandCollapsePattern::get_CurrentExpandCollapseState.
        Return int, a value in class ExpandCollapseState.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationexpandcollapsepattern-get_currentexpandcollapsestate
        """
        return self.pattern.CurrentExpandCollapseState

    def Collapse(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationExpandCollapsePattern::Collapse.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationexpandcollapsepattern-collapse
        """
        try:
            ret = self.pattern.Collapse() == S_OK
            time.sleep(waitTime)
            return ret
        except:
            pass
        return False

    def Expand(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationExpandCollapsePattern::Expand.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationexpandcollapsepattern-expand
        """
        try:
            ret = self.pattern.Expand() == S_OK
            time.sleep(waitTime)
            return ret
        except:
            pass
        return False


class GridItemPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationgriditempattern"""
        self.pattern = pattern

    @property
    def Column(self) -> int:
        """
        Property Column.
        Call IUIAutomationGridItemPattern::get_CurrentColumn.
        Return int, the zero-based index of the column that contains the item.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationgriditempattern-get_currentcolumn
        """
        return self.pattern.CurrentColumn

    @property
    def ColumnSpan(self) -> int:
        """
        Property ColumnSpan.
        Call IUIAutomationGridItemPattern::get_CurrentColumnSpan.
        Return int, the number of columns spanned by the grid item.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationgriditempattern-get_currentcolumnspan
        """
        return self.pattern.CurrentColumnSpan

    @property
    def ContainingGrid(self) -> 'Control':
        """
        Property ContainingGrid.
        Call IUIAutomationGridItemPattern::get_CurrentContainingGrid.
        Return `Control` subclass, the element that contains the grid item.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationgriditempattern-get_currentcontaininggrid
        """
        return Control.CreateControlFromElement(self.pattern.CurrentContainingGrid)

    @property
    def Row(self) -> int:
        """
        Property Row.
        Call IUIAutomationGridItemPattern::get_CurrentRow.
        Return int, the zero-based index of the row that contains the grid item.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationgriditempattern-get_currentrow
        """
        return self.pattern.CurrentRow

    @property
    def RowSpan(self) -> int:
        """
        Property RowSpan.
        Call IUIAutomationGridItemPattern::get_CurrentRowSpan.
        Return int, the number of rows spanned by the grid item.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationgriditempattern-get_currentrowspan
        """
        return self.pattern.CurrentRowSpan


class GridPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationgridpattern"""
        self.pattern = pattern

    @property
    def ColumnCount(self) -> int:
        """
        Property ColumnCount.
        Call IUIAutomationGridPattern::get_CurrentColumnCount.
        Return int, the number of columns in the grid.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationgridpattern-get_currentcolumncount
        """
        return self.pattern.CurrentColumnCount

    @property
    def RowCount(self) -> int:
        """
        Property RowCount.
        Call IUIAutomationGridPattern::get_CurrentRowCount.
        Return int, the number of rows in the grid.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationgridpattern-get_currentrowcount
        """
        return self.pattern.CurrentRowCount

    def GetItem(self, row: int, column: int) -> 'Control':
        """
        Call IUIAutomationGridPattern::GetItem.
        Return `Control` subclass, a control representing an item in the grid.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationgridpattern-getitem
        """
        return Control.CreateControlFromElement(self.pattern.GetItem(row, column))


class InvokePattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationinvokepattern"""
        self.pattern = pattern

    def Invoke(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationInvokePattern::Invoke.
        Invoke the action of a control, such as a button click.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationinvokepattern-invoke
        """
        ret = self.pattern.Invoke() == S_OK
        time.sleep(waitTime)
        return ret


class ItemContainerPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationitemcontainerpattern"""
        self.pattern = pattern

    def FindItemByProperty(self, control: 'Control', propertyId: int, propertyValue) -> 'Control':
        """
        Call IUIAutomationItemContainerPattern::FindItemByProperty.
        control: `Control` or its subclass.
        propertyValue: COM VARIANT according to propertyId? todo.
        propertyId: int, a value in class `PropertyId`.
        Return `Control` subclass, a control within a containing element, based on a specified property value.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationitemcontainerpattern-finditembyproperty
        """
        ele = self.pattern.FindItemByProperty(control.Element, propertyId, propertyValue)
        return Control.CreateControlFromElement(ele)


class LegacyIAccessiblePattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationlegacyiaccessiblepattern"""
        self.pattern = pattern

    @property
    def ChildId(self) -> int:
        """
        Property ChildId.
        Call IUIAutomationLegacyIAccessiblePattern::get_CurrentChildId.
        Return int, the Microsoft Active Accessibility child identifier for the element.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationlegacyiaccessiblepattern-get_currentchildid
        """
        return self.pattern.CurrentChildId

    @property
    def DefaultAction(self) -> str:
        """
        Property DefaultAction.
        Call IUIAutomationLegacyIAccessiblePattern::get_CurrentDefaultAction.
        Return str, the Microsoft Active Accessibility current default action for the element.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationlegacyiaccessiblepattern-get_currentdefaultaction
        """
        return self.pattern.CurrentDefaultAction

    @property
    def Description(self) -> str:
        """
        Property Description.
        Call IUIAutomationLegacyIAccessiblePattern::get_CurrentDescription.
        Return str, the Microsoft Active Accessibility description of the element.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationlegacyiaccessiblepattern-get_currentdescription
        """
        return self.pattern.CurrentDescription

    @property
    def Help(self) -> str:
        """
        Property Help.
        Call IUIAutomationLegacyIAccessiblePattern::get_CurrentHelp.
        Return str, the Microsoft Active Accessibility help string for the element.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationlegacyiaccessiblepattern-get_currenthelp
        """
        return self.pattern.CurrentHelp

    @property
    def KeyboardShortcut(self) -> str:
        """
        Property KeyboardShortcut.
        Call IUIAutomationLegacyIAccessiblePattern::get_CurrentKeyboardShortcut.
        Return str, the Microsoft Active Accessibility keyboard shortcut property for the element.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationlegacyiaccessiblepattern-get_currentkeyboardshortcut
        """
        return self.pattern.CurrentKeyboardShortcut

    @property
    def Name(self) -> str:
        """
        Property Name.
        Call IUIAutomationLegacyIAccessiblePattern::get_CurrentName.
        Return str, the Microsoft Active Accessibility name property of the element.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationlegacyiaccessiblepattern-get_currentname
        """
        return self.pattern.CurrentName or ''    # CurrentName may be None

    @property
    def Role(self) -> int:
        """
        Property Role.
        Call IUIAutomationLegacyIAccessiblePattern::get_CurrentRole.
        Return int, a value in calss `AccessibleRole`, the Microsoft Active Accessibility role identifier.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationlegacyiaccessiblepattern-get_currentrole
        """
        return self.pattern.CurrentRole

    @property
    def State(self) -> int:
        """
        Property State.
        Call IUIAutomationLegacyIAccessiblePattern::get_CurrentState.
        Return int, a value in calss `AccessibleState`, the Microsoft Active Accessibility state identifier.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationlegacyiaccessiblepattern-get_currentstate
        """
        return self.pattern.CurrentState

    @property
    def Value(self) -> str:
        """
        Property Value.
        Call IUIAutomationLegacyIAccessiblePattern::get_CurrentValue.
        Return str, the Microsoft Active Accessibility value property.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationlegacyiaccessiblepattern-get_currentvalue
        """
        return self.pattern.CurrentValue

    def DoDefaultAction(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationLegacyIAccessiblePattern::DoDefaultAction.
        Perform the Microsoft Active Accessibility default action for the element.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationlegacyiaccessiblepattern-dodefaultaction
        """
        ret = self.pattern.DoDefaultAction() == S_OK
        time.sleep(waitTime)
        return ret

    def GetSelection(self) -> List['Control']:
        """
        Call IUIAutomationLegacyIAccessiblePattern::GetCurrentSelection.
        Return List[Control], a list of `Control` subclasses,
                     the Microsoft Active Accessibility property that identifies the selected children of this element.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationlegacyiaccessiblepattern-getcurrentselection
        """
        eleArray = self.pattern.GetCurrentSelection()
        if eleArray:
            controls = []
            for i in range(eleArray.Length):
                ele = eleArray.GetElement(i)
                con = Control.CreateControlFromElement(element=ele)
                if con:
                    controls.append(con)
            return controls
        return []

    def GetIAccessible(self):
        """
        Call IUIAutomationLegacyIAccessiblePattern::GetIAccessible, todo.
        Return an IAccessible object that corresponds to the Microsoft UI Automation element.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationlegacyiaccessiblepattern-getiaccessible
        Refer https://docs.microsoft.com/en-us/windows/win32/api/oleacc/nn-oleacc-iaccessible
        """
        return self.pattern.GetIAccessible()

    def Select(self, flagsSelect: int, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationLegacyIAccessiblePattern::Select.
        Perform a Microsoft Active Accessibility selection.
        flagsSelect: int, a value in `AccessibleSelection`.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationlegacyiaccessiblepattern-select
        """
        ret = self.pattern.Select(flagsSelect) == S_OK
        time.sleep(waitTime)
        return ret

    def SetValue(self, value: str, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationLegacyIAccessiblePattern::SetValue.
        Set the Microsoft Active Accessibility value property for the element.
        value: str.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationlegacyiaccessiblepattern-setvalue
        """
        ret = self.pattern.SetValue(value) == S_OK
        time.sleep(waitTime)
        return ret


class MultipleViewPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationmultipleviewpattern"""
        self.pattern = pattern

    @property
    def CurrentView(self) -> int:
        """
        Property CurrentView.
        Call IUIAutomationMultipleViewPattern::get_CurrentCurrentView.
        Return int, the control-specific identifier of the current view of the control.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationmultipleviewpattern-get_currentcurrentview
        """
        return self.pattern.CurrentCurrentView

    def GetSupportedViews(self) -> List[int]:
        """
        Call IUIAutomationMultipleViewPattern::GetCurrentSupportedViews, todo.
        Return List[int], a list of int, control-specific view identifiers.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationmultipleviewpattern-getcurrentsupportedviews
        """
        return self.pattern.GetCurrentSupportedViews()

    def GetViewName(self, view: int) -> str:
        """
        Call IUIAutomationMultipleViewPattern::GetViewName.
        view: int, the control-specific view identifier.
        Return str, the name of a control-specific view.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationmultipleviewpattern-getviewname
        """
        return self.pattern.GetViewName(view)

    def SetView(self, view: int) -> bool:
        """
        Call IUIAutomationMultipleViewPattern::SetCurrentView.
        Set the view of the control.
        view: int, the control-specific view identifier.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationmultipleviewpattern-setcurrentview
        """
        return self.pattern.SetCurrentView(view) == S_OK


class ObjectModelPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationobjectmodelpattern"""
        self.pattern = pattern

    def GetUnderlyingObjectModel(self) -> ctypes.POINTER(comtypes.IUnknown):
        """
        Call IUIAutomationObjectModelPattern::GetUnderlyingObjectModel, todo.
        Return `ctypes.POINTER(comtypes.IUnknown)`, an interface used to access the underlying object model of the provider.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationobjectmodelpattern-getunderlyingobjectmodel
        """
        return self.pattern.GetUnderlyingObjectModel()


class RangeValuePattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationrangevaluepattern"""
        self.pattern = pattern

    @property
    def IsReadOnly(self) -> bool:
        """
        Property IsReadOnly.
        Call IUIAutomationRangeValuePattern::get_CurrentIsReadOnly.
        Return bool, indicates whether the value of the element can be changed.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationrangevaluepattern-get_currentisreadonly
        """
        return bool(self.pattern.CurrentIsReadOnly)

    @property
    def LargeChange(self) -> float:
        """
        Property LargeChange.
        Call IUIAutomationRangeValuePattern::get_CurrentLargeChange.
        Return float, the value that is added to or subtracted from the value of the control
                      when a large change is made, such as when the PAGE DOWN key is pressed.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationrangevaluepattern-get_currentlargechange
        """
        return self.pattern.CurrentLargeChange

    @property
    def Maximum(self) -> float:
        """
        Property Maximum.
        Call IUIAutomationRangeValuePattern::get_CurrentMaximum.
        Return float, the maximum value of the control.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationrangevaluepattern-get_currentmaximum
        """
        return self.pattern.CurrentMaximum

    @property
    def Minimum(self) -> float:
        """
        Property Minimum.
        Call IUIAutomationRangeValuePattern::get_CurrentMinimum.
        Return float, the minimum value of the control.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationrangevaluepattern-get_currentminimum
        """
        return self.pattern.CurrentMinimum

    @property
    def SmallChange(self) -> float:
        """
        Property SmallChange.
        Call IUIAutomationRangeValuePattern::get_CurrentSmallChange.
        Return float, the value that is added to or subtracted from the value of the control
                      when a small change is made, such as when an arrow key is pressed.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationrangevaluepattern-get_currentsmallchange
        """
        return self.pattern.CurrentSmallChange

    @property
    def Value(self) -> float:
        """
        Property Value.
        Call IUIAutomationRangeValuePattern::get_CurrentValue.
        Return float, the value of the control.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationrangevaluepattern-get_currentvalue
        """
        return self.pattern.CurrentValue

    def SetValue(self, value: float, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationRangeValuePattern::SetValue.
        Set the value of the control.
        value: int.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationrangevaluepattern-setvalue
        """
        ret = self.pattern.SetValue(value) == S_OK
        time.sleep(waitTime)
        return ret


class ScrollItemPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationscrollitempattern"""
        self.pattern = pattern

    def ScrollIntoView(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationScrollItemPattern::ScrollIntoView.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationscrollitempattern-scrollintoview
        """
        ret = self.pattern.ScrollIntoView() == S_OK
        time.sleep(waitTime)
        return ret


class ScrollPattern():
    NoScrollValue = -1

    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationscrollpattern"""
        self.pattern = pattern

    @property
    def HorizontallyScrollable(self) -> bool:
        """
        Property HorizontallyScrollable.
        Call IUIAutomationScrollPattern::get_CurrentHorizontallyScrollable.
        Return bool, indicates whether the element can scroll horizontally.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationscrollpattern-get_currenthorizontallyscrollable
        """
        return bool(self.pattern.CurrentHorizontallyScrollable)

    @property
    def HorizontalScrollPercent(self) -> float:
        """
        Property HorizontalScrollPercent.
        Call IUIAutomationScrollPattern::get_CurrentHorizontalScrollPercent.
        Return float, the horizontal scroll position.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationscrollpattern-get_currenthorizontalscrollpercent
        """
        return self.pattern.CurrentHorizontalScrollPercent

    @property
    def HorizontalViewSize(self) -> float:
        """
        Property HorizontalViewSize.
        Call IUIAutomationScrollPattern::get_CurrentHorizontalViewSize.
        Return float, the horizontal size of the viewable region of a scrollable element.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationscrollpattern-get_currenthorizontalviewsize
        """
        return self.pattern.CurrentHorizontalViewSize

    @property
    def VerticallyScrollable(self) -> bool:
        """
        Property VerticallyScrollable.
        Call IUIAutomationScrollPattern::get_CurrentVerticallyScrollable.
        Return bool, indicates whether the element can scroll vertically.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationscrollpattern-get_currentverticallyscrollable
        """
        return bool(self.pattern.CurrentVerticallyScrollable)

    @property
    def VerticalScrollPercent(self) -> float:
        """
        Property VerticalScrollPercent.
        Call IUIAutomationScrollPattern::get_CurrentVerticalScrollPercent.
        Return float, the vertical scroll position.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationscrollpattern-get_currentverticalscrollpercent
        """
        return self.pattern.CurrentVerticalScrollPercent

    @property
    def VerticalViewSize(self) -> float:
        """
        Property VerticalViewSize.
        Call IUIAutomationScrollPattern::get_CurrentVerticalViewSize.
        Return float, the vertical size of the viewable region of a scrollable element.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationscrollpattern-get_currentverticalviewsize
        """
        return self.pattern.CurrentVerticalViewSize

    def Scroll(self, horizontalAmount: int, verticalAmount: int, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationScrollPattern::Scroll.
        Scroll the visible region of the content area horizontally and vertically.
        horizontalAmount: int, a value in ScrollAmount.
        verticalAmount: int, a value in ScrollAmount.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationscrollpattern-scroll
        """
        ret = self.pattern.Scroll(horizontalAmount, verticalAmount) == S_OK
        time.sleep(waitTime)
        return ret

    def SetScrollPercent(self, horizontalPercent: float, verticalPercent: float, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationScrollPattern::SetScrollPercent.
        Set the horizontal and vertical scroll positions as a percentage of the total content area within the UI Automation element.
        horizontalPercent: float or int, a value in [0, 100] or ScrollPattern.NoScrollValue(-1) if no scroll.
        verticalPercent: float or int, a value  in [0, 100] or ScrollPattern.NoScrollValue(-1) if no scroll.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationscrollpattern-setscrollpercent
        """
        ret = self.pattern.SetScrollPercent(horizontalPercent, verticalPercent) == S_OK
        time.sleep(waitTime)
        return ret


class SelectionItemPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationselectionitempattern"""
        self.pattern = pattern

    def AddToSelection(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationSelectionItemPattern::AddToSelection.
        Add the current element to the collection of selected items.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationselectionitempattern-addtoselection
        """
        ret = self.pattern.AddToSelection() == S_OK
        time.sleep(waitTime)
        return ret

    @property
    def IsSelected(self) -> bool:
        """
        Property IsSelected.
        Call IUIAutomationScrollPattern::get_CurrentIsSelected.
        Return bool, indicates whether this item is selected.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationscrollpattern-get_currentisselected
        """
        return bool(self.pattern.CurrentIsSelected)

    @property
    def SelectionContainer(self) -> 'Control':
        """
        Property SelectionContainer.
        Call IUIAutomationScrollPattern::get_CurrentSelectionContainer.
        Return `Control` subclass, the element that supports IUIAutomationSelectionPattern and acts as the container for this item.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationscrollpattern-get_currentselectioncontainer
        """
        ele = self.pattern.CurrentSelectionContainer
        return Control.CreateControlFromElement(ele)

    def RemoveFromSelection(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationSelectionItemPattern::RemoveFromSelection.
        Remove this element from the selection.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationselectionitempattern-removefromselection
        """
        ret = self.pattern.RemoveFromSelection() == S_OK
        time.sleep(waitTime)
        return ret

    def Select(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationSelectionItemPattern::Select.
        Clear any selected items and then select the current element.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationselectionitempattern-select
        """
        ret = self.pattern.Select() == S_OK
        time.sleep(waitTime)
        return ret


class SelectionPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationselectionpattern"""
        self.pattern = pattern

    @property
    def CanSelectMultiple(self) -> bool:
        """
        Property CanSelectMultiple.
        Call IUIAutomationSelectionPattern::get_CurrentCanSelectMultiple.
        Return bool, indicates whether more than one item in the container can be selected at one time.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationselectionpattern-get_currentcanselectmultiple
        """
        return bool(self.pattern.CurrentCanSelectMultiple)

    @property
    def IsSelectionRequired(self) -> bool:
        """
        Property IsSelectionRequired.
        Call IUIAutomationSelectionPattern::get_CurrentIsSelectionRequired.
        Return bool, indicates whether at least one item must be selected at all times.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationselectionpattern-get_currentisselectionrequired
        """
        return bool(self.pattern.CurrentIsSelectionRequired)

    def GetSelection(self) -> List['Control']:
        """
        Call IUIAutomationSelectionPattern::GetCurrentSelection.
        Return List[Control], a list of `Control` subclasses, the selected elements in the container..
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationselectionpattern-getcurrentselection
        """
        eleArray = self.pattern.GetCurrentSelection()
        if eleArray:
            controls = []
            for i in range(eleArray.Length):
                ele = eleArray.GetElement(i)
                con = Control.CreateControlFromElement(element=ele)
                if con:
                    controls.append(con)
            return controls
        return []


class SpreadsheetItemPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationspreadsheetitempattern"""
        self.pattern = pattern

    @property
    def Formula(self) -> str:
        """
        Property Formula.
        Call IUIAutomationSpreadsheetItemPattern::get_CurrentFormula.
        Return str, the formula for this cell.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationspreadsheetitempattern-get_currentformula
        """
        return self.pattern.CurrentFormula

    def GetAnnotationObjects(self) -> List['Control']:
        """
        Call IUIAutomationSelectionPattern::GetCurrentAnnotationObjects.
        Return List[Control], a list of `Control` subclasses representing the annotations associated with this spreadsheet cell.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationspreadsheetitempattern-getcurrentannotationobjects
        """
        eleArray = self.pattern.GetCurrentAnnotationObjects()
        if eleArray:
            controls = []
            for i in range(eleArray.Length):
                ele = eleArray.GetElement(i)
                con = Control.CreateControlFromElement(element=ele)
                if con:
                    controls.append(con)
            return controls
        return []

    def GetAnnotationTypes(self) -> List[int]:
        """
        Call IUIAutomationSelectionPattern::GetCurrentAnnotationTypes.
        Return List[int], a list of int values in class `AnnotationType`,
                     indicating the types of annotations that are associated with this spreadsheet cell.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationselectionpattern-getcurrentannotationtypes
        """
        return self.pattern.GetCurrentAnnotationTypes()


class SpreadsheetPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationspreadsheetpattern"""
        self.pattern = pattern

    def GetItemByName(self, name: str) -> 'Control':
        """
        Call IUIAutomationSpreadsheetPattern::GetItemByName.
        name: str.
        Return `Control` subclass or None, represents the spreadsheet cell that has the specified name..
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationspreadsheetpattern-getitembyname
        """
        ele = self.pattern.GetItemByName(name)
        return Control.CreateControlFromElement(element=ele)


class StylesPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationstylespattern"""
        self.pattern = pattern

    @property
    def ExtendedProperties(self) -> str:
        """
        Property ExtendedProperties.
        Call IUIAutomationStylesPattern::get_CurrentExtendedProperties.
        Return str, a localized string that contains the list of extended properties for an element in a document.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationstylespattern-get_currentextendedproperties
        """
        return self.pattern.CurrentExtendedProperties

    @property
    def FillColor(self) -> int:
        """
        Property FillColor.
        Call IUIAutomationStylesPattern::get_CurrentFillColor.
        Return int, the fill color of an element in a document.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationstylespattern-get_currentfillcolor
        """
        return self.pattern.CurrentFillColor

    @property
    def FillPatternColor(self) -> int:
        """
        Property FillPatternColor.
        Call IUIAutomationStylesPattern::get_CurrentFillPatternColor.
        Return int, the color of the pattern used to fill an element in a document.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationstylespattern-get_currentfillpatterncolor
        """
        return self.pattern.CurrentFillPatternColor

    @property
    def Shape(self) -> str:
        """
        Property Shape.
        Call IUIAutomationStylesPattern::get_CurrentShape.
        Return str, the shape of an element in a document.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationstylespattern-get_currentshape
        """
        return self.pattern.CurrentShape

    @property
    def StyleId(self) -> int:
        """
        Property StyleId.
        Call IUIAutomationStylesPattern::get_CurrentStyleId.
        Return int, a value in class `StyleId`, the visual style associated with an element in a document.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationstylespattern-get_currentstyleid
        """
        return self.pattern.CurrentStyleId

    @property
    def StyleName(self) -> str:
        """
        Property StyleName.
        Call IUIAutomationStylesPattern::get_CurrentStyleName.
        Return str, the name of the visual style associated with an element in a document.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationstylespattern-get_currentstylename
        """
        return self.pattern.CurrentStyleName


class SynchronizedInputPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationsynchronizedinputpattern"""
        self.pattern = pattern

    def Cancel(self) -> bool:
        """
        Call IUIAutomationSynchronizedInputPattern::Cancel.
        Cause the Microsoft UI Automation provider to stop listening for mouse or keyboard input.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationsynchronizedinputpattern-cancel
        """
        return self.pattern.Cancel() == S_OK

    def StartListening(self) -> bool:
        """
        Call IUIAutomationSynchronizedInputPattern::StartListening.
        Cause the Microsoft UI Automation provider to start listening for mouse or keyboard input.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationsynchronizedinputpattern-startlistening
        """
        return self.pattern.StartListening() == S_OK


class TableItemPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationtableitempattern"""
        self.pattern = pattern

    def GetColumnHeaderItems(self) -> List['Control']:
        """
        Call IUIAutomationTableItemPattern::GetCurrentColumnHeaderItems.
        Return List[Control], a list of `Control` subclasses, the column headers associated with a table item or cell.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtableitempattern-getcurrentcolumnheaderitems
        """
        eleArray = self.pattern.GetCurrentColumnHeaderItems()
        if eleArray:
            controls = []
            for i in range(eleArray.Length):
                ele = eleArray.GetElement(i)
                con = Control.CreateControlFromElement(element=ele)
                if con:
                    controls.append(con)
            return controls
        return []

    def GetRowHeaderItems(self) -> List['Control']:
        """
        Call IUIAutomationTableItemPattern::GetCurrentRowHeaderItems.
        Return List[Control], a list of `Control` subclasses, the row headers associated with a table item or cell.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtableitempattern-getcurrentrowheaderitems
        """
        eleArray = self.pattern.GetCurrentRowHeaderItems()
        if eleArray:
            controls = []
            for i in range(eleArray.Length):
                ele = eleArray.GetElement(i)
                con = Control.CreateControlFromElement(element=ele)
                if con:
                    controls.append(con)
            return controls
        return []


class TablePattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationtablepattern"""
        self.pattern = pattern

    @property
    def RowOrColumnMajor(self) -> int:
        """
        Property RowOrColumnMajor.
        Call IUIAutomationTablePattern::get_CurrentRowOrColumnMajor.
        Return int, a value in class `RowOrColumnMajor`, the primary direction of traversal for the table.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtablepattern-get_currentroworcolumnmajor
        """
        return self.pattern.CurrentRowOrColumnMajor

    def GetColumnHeaders(self) -> List['Control']:
        """
        Call IUIAutomationTablePattern::GetCurrentColumnHeaders.
        Return List[Control], a list of `Control` subclasses, representing all the column headers in a table..
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtablepattern-getcurrentcolumnheaders
        """
        eleArray = self.pattern.GetCurrentColumnHeaders()
        if eleArray:
            controls = []
            for i in range(eleArray.Length):
                ele = eleArray.GetElement(i)
                con = Control.CreateControlFromElement(element=ele)
                if con:
                    controls.append(con)
            return controls
        return []

    def GetRowHeaders(self) -> List['Control']:
        """
        Call IUIAutomationTablePattern::GetCurrentRowHeaders.
        Return List[Control], a list of `Control` subclasses, representing all the row headers in a table.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtablepattern-getcurrentrowheaders
        """
        eleArray = self.pattern.GetCurrentRowHeaders()
        if eleArray:
            controls = []
            for i in range(eleArray.Length):
                ele = eleArray.GetElement(i)
                con = Control.CreateControlFromElement(element=ele)
                if con:
                    controls.append(con)
            return controls
        return []


class TextRange():
    def __init__(self, textRange=None):
        """
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationtextrange
        """
        self.textRange = textRange

    def AddToSelection(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationTextRange::AddToSelection.
        Add the text range to the collection of selected text ranges in a control that supports multiple, disjoint spans of selected text.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-addtoselection
        """
        ret = self.textRange.AddToSelection() == S_OK
        time.sleep(waitTime)
        return ret

    def Clone(self) -> 'TextRange':
        """
        Call IUIAutomationTextRange::Clone.
        return `TextRange`, identical to the original and inheriting all properties of the original.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-clone
        """
        return TextRange(textRange=self.textRange.Clone())

    def Compare(self, textRange: 'TextRange') -> bool:
        """
        Call IUIAutomationTextRange::Compare.
        textRange: `TextRange`.
        Return bool, specifies whether this text range has the same endpoints as another text range.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-compare
        """
        return bool(self.textRange.Compare(textRange.textRange))

    def CompareEndpoints(self, srcEndPoint: int, textRange: 'TextRange', targetEndPoint: int) -> int:
        """
        Call IUIAutomationTextRange::CompareEndpoints.
        srcEndPoint: int, a value in class `TextPatternRangeEndpoint`.
        textRange: `TextRange`.
        targetEndPoint: int, a value in class `TextPatternRangeEndpoint`.
        Return int, a negative value if the caller's endpoint occurs earlier in the text than the target endpoint;
                    0 if the caller's endpoint is at the same location as the target endpoint;
                    or a positive value if the caller's endpoint occurs later in the text than the target endpoint.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-compareendpoints
        """
        return self.textRange.CompareEndpoints(srcEndPoint, textRange, targetEndPoint)

    def ExpandToEnclosingUnit(self, unit: int, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationTextRange::ExpandToEnclosingUnit.
        Normalize the text range by the specified text unit.
            The range is expanded if it is smaller than the specified unit,
            or shortened if it is longer than the specified unit.
        unit: int, a value in class `TextUnit`.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-expandtoenclosingunit
        """
        ret = self.textRange.ExpandToEnclosingUnit(unit) == S_OK
        time.sleep(waitTime)
        return ret

    def FindAttribute(self, textAttributeId: int, val, backward: bool) -> Optional['TextRange']:
        """
        Call IUIAutomationTextRange::FindAttribute.
        textAttributeID: int, a value in class `TextAttributeId`.
        val: COM VARIANT according to textAttributeId? todo.
        backward: bool, True if the last occurring text range should be returned instead of the first; otherwise False.
        return `TextRange` or None, a text range subset that has the specified text attribute value.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-findattribute
        """
        textRange = self.textRange.FindAttribute(textAttributeId, val, int(backward))
        if textRange:
            return TextRange(textRange=textRange)
        return None

    def FindText(self, text: str, backward: bool, ignoreCase: bool) -> Optional['TextRange']:
        """
        Call IUIAutomationTextRange::FindText.
        text: str,
        backward: bool, True if the last occurring text range should be returned instead of the first; otherwise False.
        ignoreCase: bool, True if case should be ignored; otherwise False.
        return `TextRange` or None, a text range subset that contains the specified text.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-findtext
        """
        textRange = self.textRange.FindText(text, int(backward), int(ignoreCase))
        if textRange:
            return TextRange(textRange=textRange)
        return None

    def GetAttributeValue(self, textAttributeId: int) -> ctypes.POINTER(comtypes.IUnknown):
        """
        Call IUIAutomationTextRange::GetAttributeValue.
        textAttributeId: int, a value in class `TextAttributeId`.
        Return `ctypes.POINTER(comtypes.IUnknown)` or None, the value of the specified text attribute across the entire text range, todo.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-getattributevalue
        """
        return self.textRange.GetAttributeValue(textAttributeId)

    def GetBoundingRectangles(self) -> List[Rect]:
        """
        Call IUIAutomationTextRange::GetBoundingRectangles.
        textAttributeId: int, a value in class `TextAttributeId`.
        Return List[Rect], a list of `Rect`.
            bounding rectangles for each fully or partially visible line of text in a text range..
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-getboundingrectangles

        for rect in textRange.GetBoundingRectangles():
            print(rect.left, rect.top, rect.right, rect.bottom, rect.width(), rect.height(), rect.xcenter(), rect.ycenter())
        """
        floats = self.textRange.GetBoundingRectangles()
        rects = []
        for i in range(len(floats) // 4):
            rect = Rect(int(floats[i * 4]), int(floats[i * 4 + 1]),
                        int(floats[i * 4]) + int(floats[i * 4 + 2]), int(floats[i * 4 + 1]) + int(floats[i * 4 + 3]))
            rects.append(rect)
        return rects

    def GetChildren(self) -> List['Control']:
        """
        Call IUIAutomationTextRange::GetChildren.
        textAttributeId: int, a value in class `TextAttributeId`.
        Return List[Control], a list of `Control` subclasses, embedded objects that fall within the text range..
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-getchildren
        """
        eleArray = self.textRange.GetChildren()
        if eleArray:
            controls = []
            for i in range(eleArray.Length):
                ele = eleArray.GetElement(i)
                con = Control.CreateControlFromElement(element=ele)
                if con:
                    controls.append(con)
            return controls
        return []

    def GetEnclosingControl(self) -> 'Control':
        """
        Call IUIAutomationTextRange::GetEnclosingElement.
        Return `Control` subclass, the innermost UI Automation element that encloses the text range.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-getenclosingelement
        """
        return Control.CreateControlFromElement(self.textRange.GetEnclosingElement())

    def GetText(self, maxLength: int = -1) -> str:
        """
        Call IUIAutomationTextRange::GetText.
        maxLength: int, the maximum length of the string to return, or -1 if no limit is required.
        Return str, the plain text of the text range.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-gettext
        """
        return self.textRange.GetText(maxLength)

    def Move(self, unit: int, count: int, waitTime: float = OPERATION_WAIT_TIME) -> int:
        """
        Call IUIAutomationTextRange::Move.
        Move the text range forward or backward by the specified number of text units.
        unit: int, a value in class `TextUnit`.
        count: int, the number of text units to move.
               A positive value moves the text range forward.
               A negative value moves the text range backward. Zero has no effect.
        waitTime: float.
        Return: int, the number of text units actually moved.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-move
        """
        ret = self.textRange.Move(unit, count)
        time.sleep(waitTime)
        return ret

    def MoveEndpointByRange(self, srcEndPoint: int, textRange: 'TextRange', targetEndPoint: int, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationTextRange::MoveEndpointByRange.
        Move one endpoint of the current text range to the specified endpoint of a second text range.
        srcEndPoint: int, a value in class `TextPatternRangeEndpoint`.
        textRange: `TextRange`.
        targetEndPoint: int, a value in class `TextPatternRangeEndpoint`.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-moveendpointbyrange
        """
        ret = self.textRange.MoveEndpointByRange(srcEndPoint, textRange.textRange, targetEndPoint) == S_OK
        time.sleep(waitTime)
        return ret

    def MoveEndpointByUnit(self, endPoint: int, unit: int, count: int, waitTime: float = OPERATION_WAIT_TIME) -> int:
        """
        Call IUIAutomationTextRange::MoveEndpointByUnit.
        Move one endpoint of the text range the specified number of text units within the document range.
        endPoint: int, a value in class `TextPatternRangeEndpoint`.
        unit: int, a value in class `TextUnit`.
        count: int, the number of units to move.
                    A positive count moves the endpoint forward.
                    A negative count moves backward.
                    A count of 0 has no effect.
        waitTime: float.
        Return int, the count of units actually moved.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-moveendpointbyunit
        """
        ret = self.textRange.MoveEndpointByUnit(endPoint, unit, count)
        time.sleep(waitTime)
        return ret

    def RemoveFromSelection(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationTextRange::RemoveFromSelection.
        Remove the text range from an existing collection of selected text in a text container that supports multiple, disjoint selections.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-removefromselection
        """
        ret = self.textRange.RemoveFromSelection() == S_OK
        time.sleep(waitTime)
        return ret

    def ScrollIntoView(self, alignTop: bool = True, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationTextRange::ScrollIntoView.
        Cause the text control to scroll until the text range is visible in the viewport.
        alignTop: bool, True if the text control should be scrolled so that the text range is flush with the top of the viewport;
                        False if it should be flush with the bottom of the viewport.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-scrollintoview
        """
        ret = self.textRange.ScrollIntoView(int(alignTop)) == S_OK
        time.sleep(waitTime)
        return ret

    def Select(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationTextRange::Select.
        Select the span of text that corresponds to this text range, and remove any previous selection.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextrange-select
        """
        ret = self.textRange.Select() == S_OK
        time.sleep(waitTime)
        return ret


class TextChildPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationtextchildpattern"""
        self.pattern = pattern

    @property
    def TextContainer(self) -> 'Control':
        """
        Property TextContainer.
        Call IUIAutomationSelectionContainer::get_TextContainer.
        Return `Control` subclass, the nearest ancestor element that supports the Text control pattern.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextchildpattern-get_textcontainer
        """
        return Control.CreateControlFromElement(self.pattern.TextContainer)

    @property
    def TextRange(self) -> TextRange:
        """
        Property TextRange.
        Call IUIAutomationSelectionContainer::get_TextRange.
        Return `TextRange`, a text range that encloses this child element.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextchildpattern-get_textrange
        """
        return TextRange(self.pattern.TextRange)


class TextEditPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationtexteditpattern"""
        self.pattern = pattern

    def GetActiveComposition(self) -> Optional[TextRange]:
        """
        Call IUIAutomationTextEditPattern::GetActiveComposition.
        Return `TextRange` or None, the active composition.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtexteditpattern-getactivecomposition
        """
        textRange = self.pattern.GetActiveComposition()
        if textRange:
            return TextRange(textRange=textRange)
        return None

    def GetConversionTarget(self) -> Optional[TextRange]:
        """
        Call IUIAutomationTextEditPattern::GetConversionTarget.
        Return `TextRange` or None, the current conversion target range..
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtexteditpattern-getconversiontarget
        """
        textRange = self.pattern.GetConversionTarget()
        if textRange:
            return TextRange(textRange=textRange)
        return None


class TextPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationtextpattern"""
        self.pattern = pattern

    @property
    def DocumentRange(self) -> TextRange:
        """
        Property DocumentRange.
        Call IUIAutomationTextPattern::get_DocumentRange.
        Return `TextRange`, a text range that encloses the main text of a document.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextpattern-get_documentrange
        """
        return TextRange(self.pattern.DocumentRange)

    @property
    def SupportedTextSelection(self) -> bool:
        """
        Property SupportedTextSelection.
        Call IUIAutomationTextPattern::get_SupportedTextSelection.
        Return bool, specifies the type of text selection that is supported by the control.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextpattern-get_supportedtextselection
        """
        return bool(self.pattern.SupportedTextSelection)

    def GetSelection(self) -> List[TextRange]:
        """
        Call IUIAutomationTextPattern::GetSelection.
        Return List[TextRange], a list of `TextRange`, represents the currently selected text in a text-based control.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextpattern-getselection
        """
        eleArray = self.pattern.GetSelection()
        if eleArray:
            textRanges = []
            for i in range(eleArray.Length):
                ele = eleArray.GetElement(i)
                textRanges.append(TextRange(textRange=ele))
            return textRanges
        return []

    def GetVisibleRanges(self) -> List[TextRange]:
        """
        Call IUIAutomationTextPattern::GetVisibleRanges.
        Return List[TextRange], a list of `TextRange`, disjoint text ranges from a text-based control
                     where each text range represents a contiguous span of visible text.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextpattern-getvisibleranges
        """
        eleArray = self.pattern.GetVisibleRanges()
        if eleArray:
            textRanges = []
            for i in range(eleArray.Length):
                ele = eleArray.GetElement(i)
                textRanges.append(TextRange(textRange=ele))
            return textRanges
        return []

    def RangeFromChild(self, child) -> Optional[TextRange]:
        """
        Call IUIAutomationTextPattern::RangeFromChild.
        child: `Control` or its subclass.
        Return `TextRange` or None, a text range enclosing a child element such as an image,
            hyperlink, Microsoft Excel spreadsheet, or other embedded object.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextpattern-rangefromchild
        """
        if child is None:
            return None
        childElement = child.Element if hasattr(child, 'Element') else child
        if not childElement:
            return None
        try:
            textRange = self.pattern.RangeFromChild(childElement)
        except comtypes.COMError:
            return None
        if textRange:
            return TextRange(textRange=textRange)
        return None

    def RangeFromPoint(self, x: int, y: int) -> Optional[TextRange]:
        """
        Call IUIAutomationTextPattern::RangeFromPoint.
        child: `Control` or its subclass.
        Return `TextRange` or None, the degenerate (empty) text range nearest to the specified screen coordinates.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextpattern-rangefrompoint
        """
        textRange = self.pattern.RangeFromPoint(ctypes.wintypes.POINT(x, y))
        if textRange:
            return TextRange(textRange=textRange)
        return None


class TextPattern2():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationtextpattern2"""
        self.pattern = pattern


class TogglePattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationtogglepattern"""
        self.pattern = pattern

    @property
    def ToggleState(self) -> int:
        """
        Property ToggleState.
        Call IUIAutomationTogglePattern::get_CurrentToggleState.
        Return int, a value in class `ToggleState`, the state of the control.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtogglepattern-get_currenttogglestate
        """
        return self.pattern.CurrentToggleState

    def Toggle(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationTogglePattern::Toggle.
        Cycle through the toggle states of the control.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtogglepattern-toggle
        """
        ret = self.pattern.Toggle() == S_OK
        time.sleep(waitTime)
        return ret

    def SetToggleState(self, toggleState: int, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        for i in range(6):
            if self.ToggleState == toggleState:
                return True
            self.Toggle(waitTime)
        return False


class TransformPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationtransformpattern"""
        self.pattern = pattern

    @property
    def CanMove(self) -> bool:
        """
        Property CanMove.
        Call IUIAutomationTransformPattern::get_CurrentCanMove.
        Return bool, indicates whether the element can be moved.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtransformpattern-get_currentcanmove
        """
        return bool(self.pattern.CurrentCanMove)

    @property
    def CanResize(self) -> bool:
        """
        Property CanResize.
        Call IUIAutomationTransformPattern::get_CurrentCanResize.
        Return bool, indicates whether the element can be resized.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtransformpattern-get_currentcanresize
        """
        return bool(self.pattern.CurrentCanResize)

    @property
    def CanRotate(self) -> bool:
        """
        Property CanRotate.
        Call IUIAutomationTransformPattern::get_CurrentCanRotate.
        Return bool, indicates whether the element can be rotated.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtransformpattern-get_currentcanrotate
        """
        return bool(self.pattern.CurrentCanRotate)

    def Move(self, x: int, y: int, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationTransformPattern::Move.
        Move the UI Automation element.
        x: int.
        y: int.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtransformpattern-move
        """
        ret = self.pattern.Move(x, y) == S_OK
        time.sleep(waitTime)
        return ret

    def Resize(self, width: int, height: int, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationTransformPattern::Resize.
        Resize the UI Automation element.
        width: int.
        height: int.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtransformpattern-resize
        """
        ret = self.pattern.Resize(width, height) == S_OK
        time.sleep(waitTime)
        return ret

    def Rotate(self, degrees: int, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationTransformPattern::Rotate.
        Rotates the UI Automation element.
        degrees: int.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtransformpattern-rotate
        """
        ret = self.pattern.Rotate(degrees) == S_OK
        time.sleep(waitTime)
        return ret


class TransformPattern2():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationtransformpattern2"""
        self.pattern = pattern

    @property
    def CanZoom(self) -> bool:
        """
        Property CanZoom.
        Call IUIAutomationTransformPattern2::get_CurrentCanZoom.
        Return bool, indicates whether the control supports zooming of its viewport.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtransformpattern2-get_CurrentCanZoom
        """
        return bool(self.pattern.CurrentCanZoom)

    @property
    def ZoomLevel(self) -> float:
        """
        Property ZoomLevel.
        Call IUIAutomationTransformPattern2::get_CurrentZoomLevel.
        Return float, the zoom level of the control's viewport.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtransformpattern2-get_currentzoomlevel
        """
        return self.pattern.CurrentZoomLevel

    @property
    def ZoomMaximum(self) -> float:
        """
        Property ZoomMaximum.
        Call IUIAutomationTransformPattern2::get_CurrentZoomMaximum.
        Return float, the maximum zoom level of the control's viewport.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtransformpattern2-get_currentzoommaximum
        """
        return self.pattern.CurrentZoomMaximum

    @property
    def ZoomMinimum(self) -> float:
        """
        Property ZoomMinimum.
        Call IUIAutomationTransformPattern2::get_CurrentZoomMinimum.
        Return float, the minimum zoom level of the control's viewport.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtransformpattern2-get_currentzoomminimum
        """
        return self.pattern.CurrentZoomMinimum

    def Zoom(self, zoomLevel: float, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationTransformPattern2::Zoom.
        Zoom the viewport of the control.
        zoomLevel: float for int.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtransformpattern2-zoom
        """
        ret = self.pattern.Zoom(zoomLevel) == S_OK
        time.sleep(waitTime)
        return ret

    def ZoomByUnit(self, zoomUnit: int, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationTransformPattern2::ZoomByUnit.
        Zoom the viewport of the control by the specified unit.
        zoomUnit: int, a value in class `ZoomUnit`.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtransformpattern2-zoombyunit
        """
        ret = self.pattern.ZoomByUnit(zoomUnit) == S_OK
        time.sleep(waitTime)
        return ret


class ValuePattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationvaluepattern"""
        self.pattern = pattern

    @property
    def IsReadOnly(self) -> bool:
        """
        Property IsReadOnly.
        Call IUIAutomationTransformPattern2::IUIAutomationValuePattern::get_CurrentIsReadOnly.
        Return bool, indicates whether the value of the element is read-only.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationvaluepattern-get_currentisreadonly
        """
        return bool(self.pattern.CurrentIsReadOnly)

    @property
    def Value(self) -> str:
        """
        Property Value.
        Call IUIAutomationTransformPattern2::IUIAutomationValuePattern::get_CurrentValue.
        Return str, the value of the element.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationvaluepattern-get_currentvalue
        """
        return self.pattern.CurrentValue

    def SetValue(self, value: str, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationTransformPattern2::IUIAutomationValuePattern::SetValue.
        Set the value of the element.
        value: str.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationvaluepattern-setvalue
        """
        ret = self.pattern.SetValue(value) == S_OK
        time.sleep(waitTime)
        return ret


class VirtualizedItemPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationvirtualizeditempattern"""
        self.pattern = pattern

    def Realize(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationVirtualizedItemPattern::Realize.
        Create a full UI Automation element for a virtualized item.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationvirtualizeditempattern-realize
        """
        ret = self.pattern.Realize() == S_OK
        time.sleep(waitTime)
        return ret


class WindowPattern():
    def __init__(self, pattern=None):
        """Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationwindowpattern"""
        self.pattern = pattern

    def Close(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationWindowPattern::Close.
        Close the window.
        waitTime: float.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationwindowpattern-close
        """
        ret = self.pattern.Close() == S_OK
        time.sleep(waitTime)
        return ret

    @property
    def CanMaximize(self) -> bool:
        """
        Property CanMaximize.
        Call IUIAutomationWindowPattern::get_CurrentCanMaximize.
        Return bool, indicates whether the window can be maximized.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationwindowpattern-get_currentcanmaximize
        """
        return bool(self.pattern.CurrentCanMaximize)

    @property
    def CanMinimize(self) -> bool:
        """
        Property CanMinimize.
        Call IUIAutomationWindowPattern::get_CurrentCanMinimize.
        Return bool, indicates whether the window can be minimized.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationwindowpattern-get_currentcanminimize
        """
        return bool(self.pattern.CurrentCanMinimize)

    @property
    def IsModal(self) -> bool:
        """
        Property IsModal.
        Call IUIAutomationWindowPattern::get_CurrentIsModal.
        Return bool, indicates whether the window is modal.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationwindowpattern-get_currentismodal
        """
        return bool(self.pattern.CurrentIsModal)

    @property
    def IsTopmost(self) -> bool:
        """
        Property IsTopmost.
        Call IUIAutomationWindowPattern::get_CurrentIsTopmost.
        Return bool, indicates whether the window is the topmost element in the z-order.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationwindowpattern-get_currentistopmost
        """
        return bool(self.pattern.CurrentIsTopmost)

    @property
    def WindowInteractionState(self) -> int:
        """
        Property WindowInteractionState.
        Call IUIAutomationWindowPattern::get_CurrentWindowInteractionState.
        Return int, a value in class `WindowInteractionState`,
                    the current state of the window for the purposes of user interaction.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationwindowpattern-get_currentwindowinteractionstate
        """
        return self.pattern.CurrentWindowInteractionState

    @property
    def WindowVisualState(self) -> int:
        """
        Property WindowVisualState.
        Call IUIAutomationWindowPattern::get_CurrentWindowVisualState.
        Return int, a value in class `WindowVisualState`,
                    the visual state of the window; that is, whether it is in the normal, maximized, or minimized state.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationwindowpattern-get_currentwindowvisualstate
        """
        return self.pattern.CurrentWindowVisualState

    def SetWindowVisualState(self, state: int, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Call IUIAutomationWindowPattern::SetWindowVisualState.
        Minimize, maximize, or restore the window.
        state: int, a value in class `WindowVisualState`.
        waitTime: float.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationwindowpattern-setwindowvisualstate
        """
        ret = self.pattern.SetWindowVisualState(state) == S_OK
        time.sleep(waitTime)
        return ret

    def WaitForInputIdle(self, milliseconds: int) -> bool:
        '''
        Call IUIAutomationWindowPattern::WaitForInputIdle.
        Cause the calling code to block for the specified time or
            until the associated process enters an idle state, whichever completes first.
        milliseconds: int.
        Return bool, True if succeed otherwise False.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationwindowpattern-waitforinputidle
        '''
        return self.pattern.WaitForInputIdle(milliseconds) == S_OK


PatternConstructors = {
    PatternId.AnnotationPattern: AnnotationPattern,
    PatternId.CustomNavigationPattern: CustomNavigationPattern,
    PatternId.DockPattern: DockPattern,
    PatternId.DragPattern: DragPattern,
    PatternId.DropTargetPattern: DropTargetPattern,
    PatternId.ExpandCollapsePattern: ExpandCollapsePattern,
    PatternId.GridItemPattern: GridItemPattern,
    PatternId.GridPattern: GridPattern,
    PatternId.InvokePattern: InvokePattern,
    PatternId.ItemContainerPattern: ItemContainerPattern,
    PatternId.LegacyIAccessiblePattern: LegacyIAccessiblePattern,
    PatternId.MultipleViewPattern: MultipleViewPattern,
    PatternId.ObjectModelPattern: ObjectModelPattern,
    PatternId.RangeValuePattern: RangeValuePattern,
    PatternId.ScrollItemPattern: ScrollItemPattern,
    PatternId.ScrollPattern: ScrollPattern,
    PatternId.SelectionItemPattern: SelectionItemPattern,
    PatternId.SelectionPattern: SelectionPattern,
    PatternId.SpreadsheetItemPattern: SpreadsheetItemPattern,
    PatternId.SpreadsheetPattern: SpreadsheetPattern,
    PatternId.StylesPattern: StylesPattern,
    PatternId.SynchronizedInputPattern: SynchronizedInputPattern,
    PatternId.TableItemPattern: TableItemPattern,
    PatternId.TablePattern: TablePattern,
    PatternId.TextChildPattern: TextChildPattern,
    PatternId.TextEditPattern: TextEditPattern,
    PatternId.TextPattern: TextPattern,
    PatternId.TextPattern2: TextPattern2,
    PatternId.TogglePattern: TogglePattern,
    PatternId.TransformPattern: TransformPattern,
    PatternId.TransformPattern2: TransformPattern2,
    PatternId.ValuePattern: ValuePattern,
    PatternId.VirtualizedItemPattern: VirtualizedItemPattern,
    PatternId.WindowPattern: WindowPattern,
}


def CreatePattern(patternId: int, pattern: ctypes.POINTER(comtypes.IUnknown)):
    """Create a concreate pattern by pattern id and pattern(POINTER(IUnknown))."""
    subPattern = pattern.QueryInterface(GetPatternIdInterface(patternId))
    if subPattern:
        return PatternConstructors[patternId](pattern=subPattern)


def _RectIntersects(rect1, rect2, margin: int = 0) -> bool:
    if rect1.width() <= 0 or rect1.height() <= 0:
        return False
    if rect2.width() <= 0 or rect2.height() <= 0:
        return False
    return not (
        rect1.right < rect2.left - margin or
        rect1.left > rect2.right + margin or
        rect1.bottom < rect2.top - margin or
        rect1.top > rect2.bottom + margin
    )


def _ControlIntersectsRect(control, rect, margin: int = 0) -> bool:
    try:
        if getattr(control, 'IsOffscreen', False):
            return False
        return _RectIntersects(control.BoundingRectangle, rect, margin)
    except Exception:
        return False


def _FindTopLevelNativeWindow(control, maxDepth: int = 20):
    current = control
    depth = 0
    candidate = None
    while current and depth < maxDepth:
        try:
            if getattr(current, 'NativeWindowHandle', 0):
                candidate = current
        except Exception:
            pass
        try:
            current = current.GetParentControl()
        except Exception:
            break
        depth += 1
    return candidate


def _IsControlOnScreen(control, margin: int = 2) -> bool:
    return _ControlIntersectsRect(control, GetVirtualScreenRect(), margin)


def _GetScrollItemPattern(control):
    try:
        return control.GetScrollItemPattern()
    except AttributeError:
        pass
    try:
        return control.GetPattern(PatternId.ScrollItemPattern)
    except Exception:
        return None


def _GetScrollPattern(control):
    try:
        return control.GetScrollPattern()
    except AttributeError:
        pass
    try:
        return control.GetPattern(PatternId.ScrollPattern)
    except Exception:
        return None


def _ControlCenterInsideRect(control, rect) -> bool:
    try:
        cr = control.BoundingRectangle
        if cr.width() <= 0 or cr.height() <= 0:
            return False
        cx = (cr.left + cr.right) // 2
        cy = (cr.top + cr.bottom) // 2
        return rect.left <= cx <= rect.right and rect.top <= cy <= rect.bottom
    except Exception:
        return False


def _IsControlInsideAncestorViewport(control, maxDepth: int = 15) -> bool:
    current = control
    depth = 0
    try:
        cr = control.BoundingRectangle
        if cr.width() <= 0 or cr.height() <= 0:
            return False
        cx = (cr.left + cr.right) // 2
        cy = (cr.top + cr.bottom) // 2
    except Exception:
        return False
    while depth < maxDepth:
        try:
            current = current.GetParentControl()
        except Exception:
            break
        if not current:
            break
        try:
            pr = current.BoundingRectangle
            if pr.width() > 0 and pr.height() > 0:
                if not _RectIntersects(cr, pr):
                    return False
                if not (pr.left <= cx <= pr.right and pr.top <= cy <= pr.bottom):
                    return False
        except Exception:
            pass
        depth += 1
    return _IsControlOnScreen(control)
    
    
def _HasScrollPattern(ctrl) -> bool:
    """安全判断控件是否具备滚动 Pattern（兼容不同封装控件类）。"""
    if ctrl is None:
        return False
    getter = getattr(ctrl, "GetScrollPattern", None)
    if callable(getter):
        try:
            return bool(getter())
        except Exception:
            return False
    pattern = getattr(ctrl, "ScrollPattern", None)
    return pattern is not None


def _IsControlOffscreen(ctrl) -> bool:
    """安全读取控件的 IsOffscreen 状态。"""
    if ctrl is None:
        return True
    val = getattr(ctrl, "IsOffscreen", None)
    if callable(val):
        try:
            return bool(val())
        except Exception:
            return False
    return bool(val) if val is not None else False


def EnsureControlVisible(
    control: 'Control',
    activateWindow: bool = True,
    waitTime: float = 0.2,
    maxSteps: int = 20,
    wheelStep: int = 3,
    maxAncestorDepth: int = 15,
    maxScrolls: Optional[int] = None,
    wheelTimes: Optional[int] = None,
    humanLike: Optional[bool] = None,
    intervalRange: Optional[Tuple[float, float]] = None,
    curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
    duration: Optional[float] = None,
    durationRange: Optional[Tuple[float, float]] = None,
    jitter: Optional[int] = None,
) -> bool:
    """
    可选激活所属顶层窗口，并在限定祖先层级内查找可滚动父容器，滚动使目标控件可见。
    """
    if control is None:
        return False

    exists_fn = getattr(control, "Exists", None)
    if callable(exists_fn):
        try:
            if not exists_fn(0, 0):
                return False
        except Exception:
            pass

    if activateWindow:
        activate_fn = getattr(control, "ActivateTopLevelWindow", None)
        if callable(activate_fn):
            try:
                activate_fn(waitTime=0.05)
            except Exception:
                pass

    scroll_limit = maxScrolls if maxScrolls is not None else maxSteps
    wheel_count = wheelTimes if wheelTimes is not None else wheelStep

    get_parent = getattr(control, "GetParentControl", None)
    if not callable(get_parent):
        return not _IsControlOffscreen(control)

    parent = None
    try:
        curr = get_parent()
    except Exception:
        curr = None

    depth = 0
    while curr is not None and (maxAncestorDepth <= 0 or depth < maxAncestorDepth):
        if _HasScrollPattern(curr):
            parent = curr
            break
        try:
            curr = curr.GetParentControl() if callable(getattr(curr, "GetParentControl", None)) else None
        except Exception:
            curr = None
        depth += 1

    if parent is None:
        return not _IsControlOffscreen(control)

    useHuman = _UseHumanLike(humanLike)
    for _ in range(max(1, scroll_limit)):
        try:
            rect = control.BoundingRectangle
            pr = parent.BoundingRectangle
        except Exception:
            break

        if rect is None or pr is None:
            break

        w = rect.width() if callable(getattr(rect, "width", None)) else (rect.right - rect.left)
        h = rect.height() if callable(getattr(rect, "height", None)) else (rect.bottom - rect.top)

        if (not _IsControlOffscreen(control)
                and rect.top >= pr.top
                and rect.bottom <= pr.bottom
                and w > 0
                and h > 0):
            return True

        cx = (pr.left + pr.right) // 2
        cy = (pr.top + pr.bottom) // 2
        _MoveCursor(cx, cy, waitTime=0, humanLike=useHuman, curveFunc=curveFunc, duration=duration,
                    durationRange=durationRange, jitter=jitter, rect=pr
        )
        if rect.top < pr.top:
            WheelUp(wheel_count, waitTime=waitTime, humanLike=useHuman, intervalRange=intervalRange)
        else:
            WheelDown(wheel_count, waitTime=waitTime, humanLike=useHuman, intervalRange=intervalRange)

    return not _IsControlOffscreen(control)
    

class Control():
    ValidKeys = set(['ControlType', 'ClassName', 'AutomationId', 'Name', 'SubName', 'RegexName', 'Depth', 'Compare'])

    def __init__(self, searchFromControl: Optional['Control'] = None, searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL, foundIndex: int = 1, element=None,
                 ControlType: Optional[int] = None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        """
        searchFromControl: `Control` or its subclass, if it is None, search from root control(Desktop).
        searchDepth: int, max search depth from searchFromControl.
        foundIndex: int, starts with 1, >= 1.
        searchInterval: float, wait searchInterval after every search in self.Refind and self.Exists, the global timeout is TIME_OUT_SECOND.
        element: `ctypes.POINTER(IUIAutomationElement)`, internal use only.

        ControlType: int, a value in class `ControlType`.
        Name: str.
        SubName: str, a part str in Name.
        RegexName: str, supports regex using re.match.
            You can only use one of Name, SubName, RegexName.
        ClassName: str.
        AutomationId: str.
        Depth: int, only search controls in relative depth from searchFromControl, ignore controls in depth(0~Depth-1),
            if set, searchDepth will be set to Depth too.
        Compare: Callable[[Control, int], bool], custom compare function(control: Control, depth: int) -> bool.

        searchProperties, other properties specified for the control, only for debug log.

        `Control` wraps IUIAutomationElement.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationelement
        """
        self._element = element
        self._elementDirectAssign = True if element else False
        self.searchFromControl = searchFromControl
        self.searchDepth = Depth or searchDepth
        self.searchInterval = searchInterval
        self.foundIndex = foundIndex
        self.searchProperties = searchProperties
        if Name is not None:
            searchProperties['Name'] = Name
        if SubName is not None:
            searchProperties['SubName'] = SubName
        if RegexName is not None:
            searchProperties['RegexName'] = RegexName
            self.regexName = re.compile(RegexName)
        else:
            self.regexName = None
        if ClassName is not None:
            searchProperties['ClassName'] = ClassName
        if AutomationId is not None:
            searchProperties['AutomationId'] = AutomationId
        if ControlType is not None:
            searchProperties['ControlType'] = ControlType
        if Depth is not None:
            searchProperties['Depth'] = Depth
        if Compare is not None:
            searchProperties['Compare'] = Compare
        self._supportedPatterns = {}

    def __str__(self) -> str:
        return 'ControlType: {0}    ClassName: {1}    AutomationId: {2}    Rect: {3}    Name: {4}    Handle: 0x{5:X}({5})'.format(
            self.ControlTypeName, self.ClassName, self.AutomationId, self.BoundingRectangle, self.Name, self.NativeWindowHandle)

    def __repr__(self) -> str:
        return '<{0} ClassName={1!r} AutomationId={2} Rect={3} Name={4!r} Handle=0x{5:X}({5})>'.format(
            self.__class__.__name__, self.ClassName, self.AutomationId, self.BoundingRectangle, self.Name, self.NativeWindowHandle)

    def __getitem__(self, pos: int) -> Optional['Control']:
        if pos == 1:
            return self.GetFirstChildControl()
        elif pos == -1:
            return self.GetLastChildControl()
        elif pos > 1:
            child = self.GetFirstChildControl()
            for _ in range(pos - 1):
                if child is None:
                    return None
                child = child.GetNextSiblingControl()
            return child
        elif pos < -1:
            child = self.GetLastChildControl()
            for _ in range(-pos - 1):
                if child is None:
                    return None
                child = child.GetPreviousSiblingControl()
            return child
        else:
            raise ValueError
    
    @staticmethod
    def CreateControlFromElement(element) -> Optional['Control']:
        """
        Create a concrete `Control` from a com type `IUIAutomationElement`.
        element: `ctypes.POINTER(IUIAutomationElement)`.
        Return a subclass of `Control`, an instance of the control's real type.
        """
        if element:
            try:
                controlType = element.CurrentControlType
            except comtypes.COMError:          # 或更宽一点 except Exception
                # element 已失效 / 被释放
                return None
            if controlType in ControlConstructors:
                return ControlConstructors[controlType](element=element)
            else:
                Logger.WriteLine(
                    "element.CurrentControlType returns {}, invalid ControlType!".format(controlType),
                    ConsoleColor.Red
                )
        return None

    @staticmethod
    def CreateControlFromControl(control: 'Control') -> Optional['Control']:
        """
        Create a concreate `Control` from a control instance, copy it.
        control: `Control` or its subclass.
        Return a subclass of `Control`, an instance of the control's real type.
        For example: if control's ControlType is EditControl, return an EditControl.
        """
        newControl = Control.CreateControlFromElement(control.Element)
        return newControl

    def SetSearchFromControl(self, searchFromControl: 'Control') -> None:
        """searchFromControl: `Control` or its subclass"""
        self.searchFromControl = searchFromControl

    def SetSearchDepth(self, searchDepth: int) -> None:
        self.searchDepth = searchDepth

    def AddSearchProperties(self, **searchProperties) -> None:
        """
        Add search properties using `dict.update`.
        searchProperties: dict, same as searchProperties in `Control.__init__`.
        """
        self.searchProperties.update(searchProperties)
        if 'Depth' in searchProperties:
            self.searchDepth = searchProperties['Depth']
        if 'RegexName' in searchProperties:
            regName = searchProperties['RegexName']
            self.regexName = re.compile(regName) if regName else None

    def RemoveSearchProperties(self, **searchProperties) -> None:
        """
        searchProperties: dict, same as searchProperties in `Control.__init__`.
        """
        for key in searchProperties:
            del self.searchProperties[key]
            if key == 'RegexName':
                self.regexName = None

    def AddCompare(self, compare: Callable[['Control', int], bool]) -> 'Control':
        """
        Add a custom compare predicate and keep any existing Compare predicate.
        compare: Callable[[Control, int], bool], function(control: Control, depth: int) -> bool.
        Return self for fluent searching.
        """
        oldCompare = self.searchProperties.get('Compare', None)
        if oldCompare:
            def newCompare(control: 'Control', depth: int) -> bool:
                return oldCompare(control, depth) and compare(control, depth)
            self.searchProperties['Compare'] = newCompare
        else:
            self.searchProperties['Compare'] = compare
        return self

    def _RelativeTo(self, baseControl: 'Control', relation: str, margin: int = 0, requireOverlap: bool = True) -> 'Control':
        """
        Add a relative-position predicate for fluent searching.
        relation: one of 'left', 'right', 'above', 'below'.
        margin: int, required distance in pixels.
        requireOverlap: bool, require axis overlap perpendicular to the relation.
        Return self.
        """
        def compare(control: 'Control', depth: int) -> bool:
            rect = control.BoundingRectangle
            baseRect = baseControl.BoundingRectangle
            if rect.isempty() or baseRect.isempty():
                return False
            if relation in ('left', 'right') and requireOverlap:
                if max(rect.top, baseRect.top) >= min(rect.bottom, baseRect.bottom):
                    return False
            if relation in ('above', 'below') and requireOverlap:
                if max(rect.left, baseRect.left) >= min(rect.right, baseRect.right):
                    return False
            if relation == 'left':
                return rect.right <= baseRect.left - margin
            if relation == 'right':
                return rect.left >= baseRect.right + margin
            if relation == 'above':
                return rect.bottom <= baseRect.top - margin
            if relation == 'below':
                return rect.top >= baseRect.bottom + margin
            raise ValueError("relation must be one of 'left', 'right', 'above', 'below'")
        return self.AddCompare(compare)

    def LeftOf(self, baseControl: 'Control', margin: int = 0, requireOverlap: bool = True) -> 'Control':
        """Find controls to the left of baseControl. Return self."""
        return self._RelativeTo(baseControl, 'left', margin, requireOverlap)

    def RightOf(self, baseControl: 'Control', margin: int = 0, requireOverlap: bool = True) -> 'Control':
        """Find controls to the right of baseControl. Return self."""
        return self._RelativeTo(baseControl, 'right', margin, requireOverlap)

    def Above(self, baseControl: 'Control', margin: int = 0, requireOverlap: bool = True) -> 'Control':
        """Find controls above baseControl. Return self."""
        return self._RelativeTo(baseControl, 'above', margin, requireOverlap)

    def Below(self, baseControl: 'Control', margin: int = 0, requireOverlap: bool = True) -> 'Control':
        """Find controls below baseControl. Return self."""
        return self._RelativeTo(baseControl, 'below', margin, requireOverlap)

    left_of = LeftOf
    right_of = RightOf
    above = Above
    below = Below

    def GetSearchPropertiesStr(self) -> str:
        strs = ['{}: {}'.format(k, ControlTypeNames[v] if k == 'ControlType' else repr(v)) for k, v in self.searchProperties.items()]
        return '{' + ', '.join(strs) + '}'

    def GetColorfulSearchPropertiesStr(self, keyColor='DarkGreen', valueColor='DarkCyan') -> str:
        """keyColor, valueColor: str, color name in class ConsoleColor"""
        strs = ['<Color={}>{}</Color>: <Color={}>{}</Color>'.format(keyColor if k in Control.ValidKeys else 'DarkYellow', k, valueColor,
                                                                    ControlTypeNames[v] if k == 'ControlType' else repr(v)) for k, v in self.searchProperties.items()]
        return '{' + ', '.join(strs) + '}'

    # BuildUpdatedCache
    # CachedAcceleratorKey
    # CachedAccessKey
    # CachedAriaProperties
    # CachedAriaRole
    # CachedAutomationId
    # CachedBoundingRectangle
    # CachedClassName
    # CachedControlType
    # CachedControllerFor
    # CachedCulture
    # CachedDescribedBy
    # CachedFlowsTo
    # CachedFrameworkId
    # CachedHasKeyboardFocus
    # CachedHelpText
    # CachedIsContentElement
    # CachedIsControlElement
    # CachedIsDataValidForForm
    # CachedIsEnabled
    # CachedIsKeyboardFocusable
    # CachedIsOffscreen
    # CachedIsPassword
    # CachedIsRequiredForForm
    # CachedItemStatus
    # CachedItemType
    # CachedLabeledBy
    # CachedLocalizedControlType
    # CachedName
    # CachedNativeWindowHandle
    # CachedOrientation
    # CachedProcessId
    # CachedProviderDescription

    @property
    def AcceleratorKey(self) -> str:
        """
        Property AcceleratorKey.
        Call IUIAutomationElement::get_CurrentAcceleratorKey.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentacceleratorkey
        """
        return self.Element.CurrentAcceleratorKey

    @property
    def AccessKey(self) -> str:
        """
        Property AccessKey.
        Call IUIAutomationElement::get_CurrentAccessKey.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentaccesskey
        """
        return self.Element.CurrentAccessKey

    @property
    def AriaProperties(self) -> str:
        """
        Property AriaProperties.
        Call IUIAutomationElement::get_CurrentAriaProperties.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentariaproperties
        """
        return self.Element.CurrentAriaProperties

    @property
    def AriaRole(self) -> str:
        """
        Property AriaRole.
        Call IUIAutomationElement::get_CurrentAriaRole.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentariarole
        """
        return self.Element.CurrentAriaRole

    @property
    def AutomationId(self) -> str:
        """
        Property AutomationId.
        Call IUIAutomationElement::get_CurrentAutomationId.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentautomationid
        """
        return self.Element.CurrentAutomationId

    @property
    def BoundingRectangle(self) -> Rect:
        """
        Property BoundingRectangle.
        Call IUIAutomationElement::get_CurrentBoundingRectangle.
        Return `Rect`.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentboundingrectangle

        rect = control.BoundingRectangle
        print(rect.left, rect.top, rect.right, rect.bottom, rect.width(), rect.height(), rect.xcenter(), rect.ycenter())
        """
        rect = self.Element.CurrentBoundingRectangle
        return Rect(rect.left, rect.top, rect.right, rect.bottom)

    @property
    def ClassName(self) -> str:
        """
        Property ClassName.
        Call IUIAutomationElement::get_CurrentClassName.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentclassname
        """
        return self.Element.CurrentClassName

    @property
    def ControlType(self) -> int:
        """
        Property ControlType.
        Return int, a value in class `ControlType`.
        Call IUIAutomationElement::get_CurrentControlType.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentcontroltype
        """
        return self.Element.CurrentControlType

    # @property
    # def ControllerFor(self):
        # return self.Element.CurrentControllerFor

    @property
    def Culture(self) -> int:
        """
        Property Culture.
        Call IUIAutomationElement::get_CurrentCulture.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentculture
        """
        return self.Element.CurrentCulture

    # @property
    # def DescribedBy(self):
        # return self.Element.CurrentDescribedBy

    # @property
    # def FlowsTo(self):
        # return self.Element.CurrentFlowsTo

    @property
    def FrameworkId(self) -> str:
        """
        Property FrameworkId.
        Call IUIAutomationElement::get_CurrentFrameworkId.
        Return str, such as Win32, WPF...
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentframeworkid
        """
        return self.Element.CurrentFrameworkId

    @property
    def HasKeyboardFocus(self) -> bool:
        """
        Property HasKeyboardFocus.
        Call IUIAutomationElement::get_CurrentHasKeyboardFocus.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currenthaskeyboardfocus
        """
        return bool(self.Element.CurrentHasKeyboardFocus)

    @property
    def HelpText(self) -> str:
        """
        Property HelpText.
        Call IUIAutomationElement::get_CurrentHelpText.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currenthelptext
        """
        return self.Element.CurrentHelpText

    @property
    def IsContentElement(self) -> bool:
        """
        Property IsContentElement.
        Call IUIAutomationElement::get_CurrentIsContentElement.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentiscontentelement
        """
        return bool(self.Element.CurrentIsContentElement)

    @property
    def IsControlElement(self) -> bool:
        """
        Property IsControlElement.
        Call IUIAutomationElement::get_CurrentIsControlElement.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentiscontrolelement
        """
        return bool(self.Element.CurrentIsControlElement)

    @property
    def IsDataValidForForm(self) -> bool:
        """
        Property IsDataValidForForm.
        Call IUIAutomationElement::get_CurrentIsDataValidForForm.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentisdatavalidforform
        """
        return bool(self.Element.CurrentIsDataValidForForm)

    @property
    def IsEnabled(self) -> bool:
        """
        Property IsEnabled.
        Call IUIAutomationElement::get_CurrentIsEnabled.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentisenabled
        """
        return bool(self.Element.CurrentIsEnabled)

    @property
    def IsKeyboardFocusable(self) -> bool:
        """
        Property IsKeyboardFocusable.
        Call IUIAutomationElement::get_CurrentIsKeyboardFocusable.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentiskeyboardfocusable
        """
        return bool(self.Element.CurrentIsKeyboardFocusable)

    @property
    def IsOffscreen(self) -> bool:
        """
        Property IsOffscreen.
        Call IUIAutomationElement::get_CurrentIsOffscreen.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentisoffscreen
        """
        return bool(self.Element.CurrentIsOffscreen)

    @property
    def IsPassword(self) -> bool:
        """
        Property IsPassword.
        Call IUIAutomationElement::get_CurrentIsPassword.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentispassword
        """
        return bool(self.Element.CurrentIsPassword)

    @property
    def IsRequiredForForm(self) -> bool:
        """
        Property IsRequiredForForm.
        Call IUIAutomationElement::get_CurrentIsRequiredForForm.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentisrequiredforform
        """
        return bool(self.Element.CurrentIsRequiredForForm)

    @property
    def ItemStatus(self) -> str:
        """
        Property ItemStatus.
        Call IUIAutomationElement::get_CurrentItemStatus.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentitemstatus
        """
        return self.Element.CurrentItemStatus

    @property
    def ItemType(self) -> str:
        """
        Property ItemType.
        Call IUIAutomationElement::get_CurrentItemType.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentitemtype
        """
        return self.Element.CurrentItemType

    # @property
    # def LabeledBy(self):
        # return self.Element.CurrentLabeledBy

    @property
    def LocalizedControlType(self) -> str:
        """
        Property LocalizedControlType.
        Call IUIAutomationElement::get_CurrentLocalizedControlType.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentlocalizedcontroltype
        """
        return self.Element.CurrentLocalizedControlType

    @property
    def Name(self) -> str:
        """
        Property Name.
        Call IUIAutomationElement::get_CurrentName.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentname
        """
        return self.Element.CurrentName or ''   # CurrentName may be None

    @property
    def NativeWindowHandle(self) -> int:
        """
        Property NativeWindowHandle.
        Call IUIAutomationElement::get_CurrentNativeWindowHandle.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentnativewindowhandle
        """
        try:
            handle = self.Element.CurrentNativeWindowHandle
        except comtypes.COMError as ex:
            return 0
        return 0 if handle is None else handle

    @property
    def Orientation(self) -> int:
        """
        Property Orientation.
        Return int, a value in class `OrientationType`.
        Call IUIAutomationElement::get_CurrentOrientation.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentorientation
        """
        return self.Element.CurrentOrientation

    @property
    def ProcessId(self) -> int:
        """
        Property ProcessId.
        Call IUIAutomationElement::get_CurrentProcessId.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentprocessid
        """
        return self.Element.CurrentProcessId

    @property
    def ProviderDescription(self) -> str:
        """
        Property ProviderDescription.
        Call IUIAutomationElement::get_CurrentProviderDescription.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-get_currentproviderdescription
        """
        return self.Element.CurrentProviderDescription

    # FindAll
    # FindAllBuildCache
    # FindFirst
    # FindFirstBuildCache
    # GetCachedChildren
    # GetCachedParent
    # GetCachedPattern
    # GetCachedPatternAs
    # GetCachedPropertyValue
    # GetCachedPropertyValueEx

    def GetClickablePoint(self) -> Tuple[int, int, bool]:
        """
        Call IUIAutomationElement::GetClickablePoint.
        Return Tuple[int, int, bool], three items tuple (x, y, gotClickable), such as (20, 10, True)
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-getclickablepoint
        """
        point, gotClickable = self.Element.GetClickablePoint()
        return (point.x, point.y, bool(gotClickable))

    def GetPattern(self, patternId: int):
        """
        Call IUIAutomationElement::GetCurrentPattern.
        Get a new pattern by pattern id if it supports the pattern.
        patternId: int, a value in class `PatternId`.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-getcurrentpattern
        """
        try:
            pattern = self.Element.GetCurrentPattern(patternId)
            if pattern:
                subPattern = CreatePattern(patternId, pattern)
                self._supportedPatterns[patternId] = subPattern
                return subPattern
        except comtypes.COMError as ex:
            pass

    def GetPatternAs(self, patternId: int, riid):
        """
        Call IUIAutomationElement::GetCurrentPatternAs.
        Get a new pattern by pattern id if it supports the pattern, todo.
        patternId: int, a value in class `PatternId`.
        riid: GUID.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-getcurrentpatternas
        """
        return self.Element.GetCurrentPatternAs(patternId, riid)

    def GetPropertyValue(self, propertyId: int) -> Any:
        """
        Call IUIAutomationElement::GetCurrentPropertyValue.
        propertyId: int, a value in class `PropertyId`.
        Return Any, corresponding type according to propertyId.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-getcurrentpropertyvalue
        """
        return self.Element.GetCurrentPropertyValue(propertyId)

    def GetPropertyValueEx(self, propertyId: int, ignoreDefaultValue: int) -> Any:
        """
        Call IUIAutomationElement::GetCurrentPropertyValueEx.
        propertyId: int, a value in class `PropertyId`.
        ignoreDefaultValue: int, 0 or 1.
        Return Any, corresponding type according to propertyId.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-getcurrentpropertyvalueex
        """
        return self.Element.GetCurrentPropertyValueEx(propertyId, ignoreDefaultValue)

    def GetRuntimeId(self) -> List[int]:
        """
        Call IUIAutomationElement::GetRuntimeId.
        Return List[int], a list of int.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-getruntimeid
        """
        return self.Element.GetRuntimeId()

    # QueryInterface
    # Release

    def SetFocus(self) -> bool:
        """
        Call IUIAutomationElement::SetFocus.
        Refer https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationelement-setfocus
        """
        try:
            return self.Element.SetFocus() == S_OK
        except comtypes.COMError as ex:
            return False

    @property
    def Element(self):
        """
        Property Element.
        Return `ctypes.POINTER(IUIAutomationElement)`.
        """
        if not self._element:
            self.Refind(maxSearchSeconds=TIME_OUT_SECOND, searchIntervalSeconds=self.searchInterval)
        return self._element

    @property
    def ControlTypeName(self) -> str:
        """
        Property ControlTypeName.
        """
        return ControlTypeNames[self.ControlType]

    def GetCachedPattern(self, patternId: int, cache: bool):
        """
        Get a pattern by patternId.
        patternId: int, a value in class `PatternId`.
        Return a pattern if it supports the pattern else None.
        cache: bool, if True, store the pattern for later use, if False, get a new pattern by `self.GetPattern`.
        """
        if cache:
            pattern = self._supportedPatterns.get(patternId, None)
            if pattern:
                return pattern
            else:
                pattern = self.GetPattern(patternId)
                if pattern:
                    self._supportedPatterns[patternId] = pattern
                    return pattern
        else:
            pattern = self.GetPattern(patternId)
            if pattern:
                self._supportedPatterns[patternId] = pattern
                return pattern

    def GetLegacyIAccessiblePattern(self) -> LegacyIAccessiblePattern:
        """
        Return `LegacyIAccessiblePattern` if it supports the pattern else None.
        """
        return self.GetPattern(PatternId.LegacyIAccessiblePattern)

    def GetAncestorControl(self, condition: Callable[['Control', int], bool]) -> Optional['Control']:
        """
        Get an ancestor control that matches the condition.
        condition: Callable[[Control, int], bool], function(control: Control, depth: int) -> bool,
                   depth starts with -1 and decreses when search goes up.
        Return `Control` subclass or None.
        """
        ancestor = self
        depth = 0
        while ancestor is not None:
            ancestor = ancestor.GetParentControl()
            depth -= 1
            if ancestor:
                if condition(ancestor, depth):
                    return ancestor
        return None

    def GetParentControl(self) -> Optional['Control']:
        """
        Return `Control` subclass or None.
        """
        ele = _AutomationClient.instance().ViewWalker.GetParentElement(self.Element)
        return Control.CreateControlFromElement(ele)

    def GetFirstChildControl(self) -> Optional['Control']:
        """
        Return `Control` subclass or None.
        """
        ele = _AutomationClient.instance().ViewWalker.GetFirstChildElement(self.Element)
        return Control.CreateControlFromElement(ele)

    def GetLastChildControl(self) -> Optional['Control']:
        """
        Return `Control` subclass or None.
        """
        ele = _AutomationClient.instance().ViewWalker.GetLastChildElement(self.Element)
        return Control.CreateControlFromElement(ele)

    def GetNextSiblingControl(self) -> Optional['Control']:
        """
        Return `Control` subclass or None.
        """
        ele = _AutomationClient.instance().ViewWalker.GetNextSiblingElement(self.Element)
        return Control.CreateControlFromElement(ele)

    def GetPreviousSiblingControl(self) -> Optional['Control']:
        """
        Return `Control` subclass or None.
        """
        ele = _AutomationClient.instance().ViewWalker.GetPreviousSiblingElement(self.Element)
        return Control.CreateControlFromElement(ele)

    def GetSiblingControl(self, condition: Callable[['Control'], bool], forward: bool = True) -> Optional['Control']:
        """
        Get a sibling control that matches the condition.
        forward: bool, if True, only search next siblings, if False, search pervious siblings first, then search next siblings.
        condition: Callable[[Control], bool], function(control: Control) -> bool.
        Return `Control` subclass or None.
        """
        if not forward:
            prev = self
            while True:
                prev = prev.GetPreviousSiblingControl()
                if prev:
                    if condition(prev):
                        return prev
                else:
                    break
        next_ = self
        while True:
            next_ = next_.GetNextSiblingControl()
            if next_:
                if condition(next_):
                    return next_
            else:
                break

    def GetChildren(self) -> List['Control']:
        """
        Return List[Control], a list of `Control` subclasses.
        """
        children = []
        child = self.GetFirstChildControl()
        while child:
            children.append(child)
            child = child.GetNextSiblingControl()
        return children

    def FindAll(self, controlType: Optional[int] = None, maxDepth: int = 10,
                includeSelf: bool = True, ignoreExceptions: bool = True,
                compare: Optional[Callable[['Control'], bool]] = None) -> List['Control']:
        """
        Find all descendant controls that match controlType and optional compare predicate.
        controlType: int, a value in ControlType. If None, return all controls in depth range.
        maxDepth: int, max search depth to avoid walking very large trees forever.
        includeSelf: bool, include current control in result if it matches.
        ignoreExceptions: bool, skip controls that cannot be accessed.
        compare: Optional Callable[[Control], bool], custom filter.
        Return List[Control].
        """
        results = []

        def matched(control: 'Control') -> bool:
            if controlType is not None and control.ControlType != controlType:
                return False
            if compare and not compare(control):
                return False
            return True

        def recursiveSearch(control: 'Control', depth: int = 0) -> None:
            if depth > maxDepth:
                return
            try:
                if (includeSelf or depth > 0) and matched(control):
                    results.append(control)
                if depth >= maxDepth:
                    return
                children = control.GetChildren()
            except Exception:
                if ignoreExceptions:
                    return
                raise
            for child in children:
                recursiveSearch(child, depth + 1)

        recursiveSearch(self)
        return results

    def FindControlNum(self, controlType: int, maxDepth: int = 10) -> List['Control']:
        """
        Print count and names of controls matching controlType.
        Return matched controls.
        """
        controls = self.FindAll(controlType, maxDepth=maxDepth)
        controlTypeName = ControlTypeNames.get(controlType, str(controlType))
        print('{} 数量: {}'.format(controlTypeName, len(controls)))
        for index, control in enumerate(controls):
            print('{} {}: {}'.format(controlTypeName, index + 1, control.Name))
        return controls

    def GetCurrentTab(self, maxDepth: int = 10) -> Optional['TabItemControl']:
        """
        Get the currently selected TabItemControl.
        This uses SelectionItemPattern first and falls back to keyboard focus properties.
        Return TabItemControl or None.
        """
        tabs = self.FindAll(ControlType.TabItemControl, maxDepth=maxDepth)
        for tab in tabs:
            try:
                pattern = tab.GetPattern(PatternId.SelectionItemPattern)
                if pattern and pattern.IsSelected:
                    return tab
                if (tab.GetPropertyValue(PropertyId.IsKeyboardFocusableProperty) and
                        tab.GetPropertyValue(PropertyId.HasKeyboardFocusProperty)):
                    return tab
            except Exception:
                continue
        return None

    def get_current_tab(self, max_depth: int = 10) -> Optional['TabItemControl']:
        """Snake-case alias for GetCurrentTab."""
        return self.GetCurrentTab(max_depth)

    def SwitchToTabByName(self, tabName: str, maxDepth: int = 10,
                          exact: bool = False, click: bool = True,
                          waitTime: float = 0.3) -> bool:
        """
        Switch to a tab by name.
        tabName: str, target tab name.
        maxDepth: int, max search depth.
        exact: bool, require exact name match if True, otherwise allow substring match.
        click: bool, select the matched tab if True.
        waitTime: float, seconds to wait after selecting or clicking a tab.
        Return bool, True if a matching tab is found.
        """
        tabs = self.FindAll(ControlType.TabItemControl, maxDepth=maxDepth)
        for tab in tabs:
            try:
                name = tab.Name
            except Exception:
                continue
            if name == tabName or (not exact and tabName in name):
                if click:
                    return self._SelectTabItem(tab, waitTime=waitTime)
                return True
        print('未找到 Tab: {}'.format(tabName))
        return False

    def _SelectTabItem(self, tab: 'Control', waitTime: float = 0.3) -> bool:
        try:
            pattern = tab.GetPattern(PatternId.SelectionItemPattern)
            if pattern and pattern.Select(waitTime=waitTime):
                return True
        except Exception:
            pass
        try:
            tab.Click(waitTime=waitTime)
            return True
        except Exception:
            return False

    def GetCurrentUrl(self, name: str = '地址和搜索栏', maxDepth: int = 10,
                      useRegex: bool = True) -> Optional[str]:
        """
        Get current URL from an address/search EditControl.
        name: str, address bar name or regex pattern.
        maxDepth: int, max search depth.
        useRegex: bool, use RegexName if True; otherwise try Name first and then SubName.
        Return str or None.
        """
        try:
            if useRegex:
                addressBar = self.EditControl(searchDepth=maxDepth, RegexName=name)
            else:
                addressBar = self.EditControl(searchDepth=maxDepth, Name=name)
                if not addressBar.Exists(0, 0):
                    addressBar = self.EditControl(searchDepth=maxDepth, SubName=name)
            if not addressBar.Exists(0, 0):
                return None
            valuePattern = addressBar.GetValuePattern()
            if valuePattern:
                return valuePattern.Value
            print('控件不支持 ValuePattern')
        except Exception as ex:
            Logger.WriteLine('GetCurrentUrl failed: {}'.format(ex), ConsoleColor.Yellow)
        return None


    def GetTabUrl(self, window: Optional['Control'] = None, name: str = '地址和搜索栏',
                  urlMaxDepth: int = 10, tabMaxDepth: int = 10,
                  useRegex: bool = True, switchInterval: float = 0.3,
                  restore: bool = True) -> Optional[str]:
        """
        Get this TabItemControl's URL by selecting it and reading the window address bar.
        window: Control, browser window. If None, use this tab's top-level control.
        Return str or None.
        """
        return GetTabUrl(self, window, name, urlMaxDepth, tabMaxDepth, useRegex, switchInterval, restore)

    def SwitchToTabByUrl(self, url: str, tabMaxDepth: int = 10, urlMaxDepth: int = 10,
                         name: str = '地址和搜索栏', exact: bool = False,
                         useRegex: bool = True, switchInterval: float = 0.3,
                         restoreOnFail: bool = True) -> bool:
        """
        Switch to a tab by matching its URL.
        url: str, target URL or substring.
        exact: bool, require exact URL match if True, otherwise allow substring match.
        restoreOnFail: bool, restore the originally selected tab when no match is found.
        Return bool, True if a matching tab is found and selected.
        """
        tabs = self.FindAll(ControlType.TabItemControl, maxDepth=tabMaxDepth)
        originalTab = self.GetCurrentTab(tabMaxDepth) if restoreOnFail else None
        for tab in tabs:
            currentUrl = GetTabUrl(tab, self, name, urlMaxDepth, tabMaxDepth, useRegex, switchInterval, restore=False)
            if currentUrl and (currentUrl == url or (not exact and url in currentUrl)):
                return True
        if restoreOnFail and originalTab:
            self._SelectTabItem(originalTab, waitTime=switchInterval)
        return False

    def GetAllTabUrls(self, name: str = '地址和搜索栏', tabMaxDepth: int = 10,
                      urlMaxDepth: int = 10, useRegex: bool = True,
                      switchInterval: float = 0.3, restore: bool = True) -> List[Dict[str, Any]]:
        """
        Get URLs for all browser-like TabItemControl tabs by switching each tab.
        Browsers usually expose only the active tab's address bar through UIA, so
        inactive tab URLs are read by selecting each tab and then reading the window
        address/search EditControl.

        Return List[Dict[str, Any]], each dict contains: index, name, url, selected.
        """
        tabs = self.FindAll(ControlType.TabItemControl, maxDepth=tabMaxDepth)
        results = []
        originalIndex = -1

        for index, tab in enumerate(tabs):
            selected = False
            try:
                pattern = tab.GetPattern(PatternId.SelectionItemPattern)
                selected = bool(pattern and pattern.IsSelected)
            except Exception:
                selected = False
            if selected and originalIndex < 0:
                originalIndex = index

        for index, tab in enumerate(tabs):
            try:
                tabName = tab.Name
            except Exception:
                tabName = ''

            selected = index == originalIndex
            url = GetTabUrl(tab, self, name, urlMaxDepth, tabMaxDepth, useRegex, switchInterval, restore=False)
            results.append({'index': index, 'name': tabName, 'url': url, 'selected': selected})

        if restore and 0 <= originalIndex < len(tabs):
            self._SelectTabItem(tabs[originalIndex], waitTime=switchInterval)
        return results

    def _CompareFunction(self, control: 'Control', depth: int) -> bool:
        """
        Define how to search.
        control: `Control` or its subclass.
        depth: int, tree depth from searchFromControl.
        Return bool.
        """
        compareFunc = None
        for key, value in self.searchProperties.items():
            if 'ControlType' == key:
                if value != control.ControlType:
                    return False
            elif 'ClassName' == key:
                if value != control.ClassName:
                    return False
            elif 'AutomationId' == key:
                if value != control.AutomationId:
                    return False
            elif 'Depth' == key:
                if value != depth:
                    return False
            elif 'Name' == key:
                if value != control.Name:
                    return False
            elif 'SubName' == key:
                if value not in control.Name:
                    return False
            elif 'RegexName' == key:
                if not self.regexName.match(control.Name):
                    return False
            elif 'Compare' == key:
                compareFunc = value
        # use Compare at last
        if compareFunc and not compareFunc(control, depth):
            return False
        return True

    def Exists(self, maxSearchSeconds: float = 5, searchIntervalSeconds: float = SEARCH_INTERVAL, printIfNotExist: bool = False) -> bool:
        """
        maxSearchSeconds: float
        searchIntervalSeconds: float
        Find control every searchIntervalSeconds seconds in maxSearchSeconds seconds.
        Return bool, True if find
        """
        if self._element and self._elementDirectAssign:
            # if element is directly assigned, not by searching, just check whether self._element is valid
            # but I can't find an API in UIAutomation that can directly check
            rootElement = _AutomationClient.instance().IUIAutomation.GetRootElement()
            if _AutomationClient.instance().IUIAutomation.CompareElements(self._element, rootElement):
                return True
            else:
                parentElement = _AutomationClient.instance().ViewWalker.GetParentElement(self._element)
                if parentElement:
                    return True
                else:
                    return False
        # find the element
        if not self.searchProperties:
            raise LookupError("control's searchProperties must not be empty!")
        self._element = None
        startTime = ProcessTime()
        # Use same timeout(s) parameters for resolve all parents
        prev = self.searchFromControl
        if prev and not prev._element and not prev.Exists(maxSearchSeconds, searchIntervalSeconds):
            if printIfNotExist or DEBUG_EXIST_DISAPPEAR:
                Logger.ColorfullyLog(self.GetColorfulSearchPropertiesStr() + '<Color=Red> does not exist.</Color>')
            return False
        startTime2 = ProcessTime()
        if DEBUG_SEARCH_TIME:
            startDateTime = datetime.datetime.now()
        while True:
            control = FindControl(self.searchFromControl, self._CompareFunction, self.searchDepth, False, self.foundIndex)
            if control:
                self._element = control.Element
                control._element = 0  # control will be destroyed, but the element needs to be stored in self._element
                if DEBUG_SEARCH_TIME:
                    Logger.ColorfullyLog('{} TraverseControls: <Color=Cyan>{}</Color>, SearchTime: <Color=Cyan>{:.3f}</Color>s[{} - {}]'.format(
                        self.GetColorfulSearchPropertiesStr(), control.traverseCount, ProcessTime() - startTime2,
                        startDateTime.time(), datetime.datetime.now().time()))
                return True
            else:
                remain = startTime + maxSearchSeconds - ProcessTime()
                if remain > 0:
                    time.sleep(min(remain, searchIntervalSeconds))
                else:
                    if printIfNotExist or DEBUG_EXIST_DISAPPEAR:
                        Logger.ColorfullyLog(self.GetColorfulSearchPropertiesStr() + '<Color=Red> does not exist.</Color>')
                    return False

    def Disappears(self, maxSearchSeconds: float = 5, searchIntervalSeconds: float = SEARCH_INTERVAL, printIfNotDisappear: bool = False) -> bool:
        """
        maxSearchSeconds: float
        searchIntervalSeconds: float
        Check if control disappears every searchIntervalSeconds seconds in maxSearchSeconds seconds.
        Return bool, True if control disappears.
        """
        global DEBUG_EXIST_DISAPPEAR
        start = ProcessTime()
        while True:
            temp = DEBUG_EXIST_DISAPPEAR
            DEBUG_EXIST_DISAPPEAR = False  # do not print for Exists
            if not self.Exists(0, 0, False):
                DEBUG_EXIST_DISAPPEAR = temp
                return True
            DEBUG_EXIST_DISAPPEAR = temp
            remain = start + maxSearchSeconds - ProcessTime()
            if remain > 0:
                time.sleep(min(remain, searchIntervalSeconds))
            else:
                if printIfNotDisappear or DEBUG_EXIST_DISAPPEAR:
                    Logger.ColorfullyLog(self.GetColorfulSearchPropertiesStr() + '<Color=Red> does not disappear.</Color>')
                return False

    def WaitUntilExists(self, timeout: float = TIME_OUT_SECOND, interval: float = SEARCH_INTERVAL, printIfNotExist: bool = False) -> bool:
        """
        Wait until the control exists.
        timeout: float, seconds.
        interval: float, seconds between searches.
        Return bool, True if the control exists before timeout.
        """
        return self.Exists(timeout, interval, printIfNotExist)

    def WaitUntilDisappear(self, timeout: float = TIME_OUT_SECOND, interval: float = SEARCH_INTERVAL, printIfNotDisappear: bool = False) -> bool:
        """
        Wait until the control disappears.
        timeout: float, seconds.
        interval: float, seconds between searches.
        Return bool, True if the control disappears before timeout.
        """
        return self.Disappears(timeout, interval, printIfNotDisappear)

    WaitExist = WaitUntilExists
    WaitDisappear = WaitUntilDisappear

    def Refind(self, maxSearchSeconds: float = TIME_OUT_SECOND, searchIntervalSeconds: float = SEARCH_INTERVAL, raiseException: bool = True) -> bool:
        """
        Refind the control every searchIntervalSeconds seconds in maxSearchSeconds seconds.
        maxSearchSeconds: float.
        searchIntervalSeconds: float.
        raiseException: bool, if True, raise a LookupError if timeout.
        Return bool, True if find.
        """
        if not self.Exists(maxSearchSeconds, searchIntervalSeconds, False if raiseException else DEBUG_EXIST_DISAPPEAR):
            if raiseException:
                Logger.ColorfullyLog('<Color=Red>Find Control Timeout({}s): </Color>{}'.format(maxSearchSeconds, self.GetColorfulSearchPropertiesStr()))
                raise LookupError('Find Control Timeout({}s): {}'.format(maxSearchSeconds, self.GetSearchPropertiesStr()))
            else:
                return False
        return True

    def GetPosition(self, ratioX: float = 0.5, ratioY: float = 0.5) -> Optional[Tuple[int, int]]:
        """
        Gets the position of the center of the control.
        ratioX: float.
        ratioY: float.
        Return Tuple[int, int], two ints tuple (x, y), the cursor positon relative to screen(0, 0)
        """
        rect = self.BoundingRectangle
        if rect.width() == 0 or rect.height() == 0:
            Logger.ColorfullyLog("<Color=Yellow>Can not move cursor</Color>. {}\'s BoundingRectangle is {}. SearchProperties: {}".format(
                self.ControlTypeName, rect, self.GetColorfulSearchPropertiesStr()))
            return None
        x = rect.left + int(rect.width() * ratioX)
        y = rect.top + int(rect.height() * ratioY)
        return x, y

    def IsVisibleOnScreen(self) -> bool:
        """
        Return bool, True if the control has a non-empty rectangle that intersects the virtual desktop.
        """
        try:
            if self.IsOffscreen:
                return False
        except comtypes.COMError:
            return False
        rect = self.BoundingRectangle
        if rect.isempty():
            return False
        return not rect.intersect(GetVirtualScreenRect()).isempty()

    def ScrollIntoView(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Scroll the control into view if it supports ScrollItemPattern.
        Return bool, True if ScrollIntoView is supported and succeeds.
        """
        pattern = self.GetPattern(PatternId.ScrollItemPattern)
        if pattern:
            return pattern.ScrollIntoView(waitTime)
        return False

    def EnsureVisible(self, activateWindow: bool = True,
                      waitTime: float = OPERATION_WAIT_TIME,
                      maxSteps: int = 12, wheelStep: int = 3,
                      maxAncestorDepth: int = 15) -> bool:
        """
        Ensure this control is visible on screen with layered fallback strategies.
        """
        return EnsureControlVisible(self, activateWindow=activateWindow, waitTime=waitTime,
                                    maxSteps=maxSteps, wheelStep=wheelStep,
                                    maxAncestorDepth=maxAncestorDepth)

    def IsClickable(self, x: Optional[int] = None, y: Optional[int] = None,
                    ratioX: float = 0.5, ratioY: float = 0.5,
                    ensureVisible: bool = False) -> bool:
        """
        Check whether a point in the control is enabled, visible on screen and not covered by another control.
        x, y: screen coordinates. If either is None, use UIA GetClickablePoint or ratioX/ratioY.
        ensureVisible: bool, try enhanced visible-on-screen handling before checking.
        Return bool.
        """
        if ensureVisible and not self.IsVisibleOnScreen():
            self.EnsureVisible(waitTime=0.1)
        if not self.IsEnabled or not self.IsVisibleOnScreen():
            return False
        if x is None or y is None:
            try:
                clickableX, clickableY, gotClickable = self.GetClickablePoint()
                if gotClickable:
                    x, y = clickableX, clickableY
            except comtypes.COMError:
                pass
        if x is None or y is None:
            point = self.GetPosition(ratioX, ratioY)
            if not point:
                return False
            x, y = point
        if not IsPointInVirtualScreen(x, y):
            return False
        hitControl = ControlFromPoint(x, y)
        while hitControl:
            if ControlsAreSame(self, hitControl):
                return True
            hitControl = hitControl.GetParentControl()
        return False

    def _InnerPoint(self, x: Optional[int] = None, y: Optional[int] = None,
                    ratioX: float = 0.5, ratioY: float = 0.5) -> Optional[Tuple[int, int]]:
        """只计算控件内部点的屏幕坐标，不移动鼠标。宽高为 0 时返回 None。"""
        rect = self.BoundingRectangle
        if rect.width() == 0 or rect.height() == 0:
            Logger.ColorfullyLog('<Color=Yellow>Can not move cursor</Color>. {}\'s BoundingRectangle is {}. SearchProperties: {}'.format(
                self.ControlTypeName, rect, self.GetColorfulSearchPropertiesStr()))
            return None
        px = rect.left + int(rect.width() * ratioX) if x is None else (rect.left if x >= 0 else rect.right) + x
        py = rect.top + int(rect.height() * ratioY) if y is None else (rect.top if y >= 0 else rect.bottom) + y
        return int(px), int(py)

    def MoveCursorToInnerPos(self, x: Optional[int] = None, y: Optional[int] = None,
                             ratioX: float = 0.5, ratioY: float = 0.5,
                             simulateMove: bool = True,
                             humanLike: Optional[bool] = None, curveFunc=None,
                             duration: Optional[float] = None,
                             durationRange: Optional[Tuple[float, float]] = None,
                             jitter: Optional[int] = None) -> Optional[Tuple[int, int]]:
        """移动光标到控件内部位置，默认中心。返回实际落点或 None。"""
        point = self._InnerPoint(x, y, ratioX, ratioY)
        if point is None:
            return None
        rect = self.BoundingRectangle
        useHuman = _UseHumanLike(humanLike)
        moveRange = durationRange
        if useHuman and duration is None and durationRange is None:
            moveRange = _GetHumanTargetDurationRange(rect.width(), rect.height())
        return _MoveCursor(point[0], point[1],  humanLike=useHuman and simulateMove, instant=not simulateMove,
            moveSpeed=1.0, curveFunc=curveFunc, duration=duration, durationRange=moveRange, jitter=jitter, rect=rect)

    def MoveCursorToMyCenter(self, simulateMove: bool = True) -> Optional[Tuple[int, int]]:
        """
        Move cursor to control's center.
        Return Tuple[int, int], two ints tuple (x, y), the cursor positon relative to screen(0, 0) after moving.
        """
        return self.MoveCursorToInnerPos(simulateMove=simulateMove)

    def Click(self, x: Optional[int] = None, y: Optional[int] = None,
              ratioX: float = 0.5, ratioY: float = 0.5,
              simulateMove: bool = True, waitTime: float = OPERATION_WAIT_TIME,
              ensureVisible: bool = False, checkClickable: bool = False,
              raiseException: bool = False, humanLike: Optional[bool] = None,
              curveFunc=None, duration: Optional[float] = None,
              durationRange: Optional[Tuple[float, float]] = None,
              jitter: Optional[int] = None) -> None:
        """
        点击控件。x/y 为 None 时按 ratio 计算内部点；给定 x/y 时视为屏幕绝对坐标。
        simulateMove=False 则瞬移到位；点击时序仍由 humanLike 决定。
        """
        if ensureVisible:
            self.EnsureVisible(waitTime=0.1)
        useHuman = _UseHumanLike(humanLike)
        rect = self.BoundingRectangle

        if x is not None and y is not None:
            target, boundRect = (int(x), int(y)), None
        else:
            target, boundRect = self._InnerPoint(x, y, ratioX, ratioY), rect
            if target is None:
                return

        point = _MoveCursor(target[0], target[1], humanLike=useHuman and simulateMove,
                            instant=not simulateMove, curveFunc=curveFunc, duration=duration,
                            durationRange=durationRange, jitter=jitter, rect=boundRect)

        if checkClickable and not self.IsClickable(point[0], point[1], ratioX, ratioY, ensureVisible=False):
            message = "Control is not clickable at ({}, {}). SearchProperties: {}".format(
                point[0], point[1], self.GetSearchPropertiesStr())
            Logger.WriteLine(message, ConsoleColor.Yellow)
            if raiseException:
                raise RuntimeError(message)
            return
        _ClickPoint(MouseEventFlag.LeftDown, MouseEventFlag.LeftUp, waitTime, useHuman)

    def SafeClick(self, x: Optional[int] = None, y: Optional[int] = None, ratioX: float = 0.5, ratioY: float = 0.5,
                  simulateMove: bool = True, waitTime: float = OPERATION_WAIT_TIME,
                  raiseException: bool = True, preferInvoke: bool = True,
                  humanLike: Optional[bool] = None,
                  curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
                  duration: Optional[float] = None,
                  durationRange: Optional[Tuple[float, float]] = None,
                  jitter: Optional[int] = None,
                  checkClickable: bool = False
                  ) -> None:
        """
        安全点击控件。

        未显式传入坐标时，优先尝试使用 UIA InvokePattern 模式发起点击；
        如果 InvokePattern 不可用或失败，则降级为物理鼠标点击。

        x: int, 屏幕绝对坐标 X。如果传入，将绕过 Invoke 模式直接物理点击。
        y: int, 屏幕绝对坐标 Y。如果传入，将绕过 Invoke 模式直接物理点击。
        preferInvoke: bool, 未传入显式坐标时，是否优先尝试 InvokePattern。
        humanLike: bool, 如果为 True，跳过后台 Invoke，强制使用物理鼠标拟人点击。
        """
        useHumanLike = _UseHumanLike(humanLike)
        if preferInvoke and not useHumanLike and x is None and y is None and ratioX == 0.5 and ratioY == 0.5:
            try:
                # pattern = self.GetInvokePattern()
                pattern = self.GetPattern(PatternId.InvokePattern)
                if pattern and pattern.Invoke(waitTime=waitTime):
                    return
            except Exception as ex:
                if raiseException:
                    Logger.WriteLine("InvokePattern failed before SafeClick fallback: {}".format(ex),
                                     ConsoleColor.Yellow)

        self.Click(x, y, ratioX, ratioY, simulateMove, waitTime, ensureVisible=True,
                   checkClickable=checkClickable, raiseException=raiseException,
                   humanLike=humanLike, curveFunc=curveFunc,
                   duration=duration, durationRange=durationRange, jitter=jitter)

    def Hover(self, x: Optional[int] = None, y: Optional[int] = None, ratioX: float = 0.5, ratioY: float = 0.5,
        waitTime: float = OPERATION_WAIT_TIME, humanLike: Optional[bool] = None,
        curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
        duration: Optional[float] = None, durationRange: Optional[Tuple[float, float]] = None,
        jitter: Optional[int] = None) -> Tuple[int, int]:
        """移动鼠标悬停到控件指定位置（默认支持 humanLike 曲线移动与微抖动）。"""
        pos = self.MoveCursorToInnerPos(x=x, y=y, ratioX=ratioX, ratioY=ratioY, simulateMove=True,
            humanLike=humanLike, curveFunc=curveFunc, duration=duration, durationRange=durationRange, jitter=jitter)
        time.sleep(waitTime)
        return pos

    def MiddleClick(self, x: Optional[int] = None, y: Optional[int] = None,
                    ratioX: float = 0.5, ratioY: float = 0.5,
                    simulateMove: bool = True, waitTime: float = OPERATION_WAIT_TIME,
                    humanLike: Optional[bool] = None, curveFunc=None,
                    duration: Optional[float] = None,
                    durationRange: Optional[Tuple[float, float]] = None,
                    jitter: Optional[int] = None) -> None:
        """中键点击控件。x/y 为控件相对偏移（负值从右/下边算），None 则按 ratio。"""
        useHuman = _UseHumanLike(humanLike)
        rect = self.BoundingRectangle
        target = self._InnerPoint(x, y, ratioX, ratioY)
        if target is None:
            return
        _MoveCursor(target[0], target[1],
                    humanLike=useHuman and simulateMove, instant=not simulateMove,
                    curveFunc=curveFunc, duration=duration,
                    durationRange=durationRange, jitter=jitter, rect=rect)
        _ClickPoint(MouseEventFlag.MiddleDown, MouseEventFlag.MiddleUp, waitTime, useHuman)

    def RightClick(self, x: Optional[int] = None, y: Optional[int] = None, ratioX: float = 0.5, ratioY: float = 0.5,
        simulateMove: bool = True, waitTime: float = OPERATION_WAIT_TIME, humanLike: Optional[bool] = None,
        curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
        duration: Optional[float] = None, durationRange: Optional[Tuple[float, float]] = None,
        jitter: Optional[int] = None) -> None:
        """
            x: int, 屏幕绝对坐标 X。如果为 None，则根据 ratioX 自动计算控件内部点击位置。
            y: int, 屏幕绝对坐标 Y。如果为 None，则根据 ratioY 自动计算控件内部点击位置。
            ratioX: float, 控件宽度的比例 (0.0~1.0)，默认 0.5。
            ratioY: float, 控件高度的比例 (0.0~1.0)，默认 0.5。
            simulateMove: bool, 是否平滑移动鼠标到目标位置。
            waitTime: float, 点击后的等待时间（秒）。

            RightClick(): 右键点击控件中心。
            RightClick(x=100, y=200): 右键点击屏幕绝对坐标 (100, 200)。
        """
        useHuman = _UseHumanLike(humanLike)
        rect = self.BoundingRectangle
        target = self._InnerPoint(x, y, ratioX, ratioY)
        if target is None:
            return
        _MoveCursor(target[0], target[1],
                    humanLike=useHuman and simulateMove, instant=not simulateMove,
                    curveFunc=curveFunc, duration=duration,
                    durationRange=durationRange, jitter=jitter, rect=rect)
        _ClickPoint(MouseEventFlag.RightDown, MouseEventFlag.RightUp, waitTime, useHuman)

    def DoubleClick(self, x: Optional[int] = None, y: Optional[int] = None,
                    ratioX: float = 0.5, ratioY: float = 0.5,
                    simulateMove: bool = True, waitTime: float = OPERATION_WAIT_TIME,
                    humanLike: Optional[bool] = None, curveFunc=None,
                    duration: Optional[float] = None,
                    durationRange: Optional[Tuple[float, float]] = None,
                    jitter: Optional[int] = None) -> None:
        """双击控件。"""
        useHuman = _UseHumanLike(humanLike)
        rect = self.BoundingRectangle
        if x is not None and y is not None:
            target, boundRect = (int(x), int(y)), None
        else:
            target, boundRect = self._InnerPoint(x, y, ratioX, ratioY), rect
            if target is None:
                return

        maxSysInterval = max(0.09, GetDoubleClickTime() / 1000.0 - 0.02)
        if useHuman:
            gap = _RandomInRange((0.08, min(0.24, maxSysInterval)), (0.08, 0.22))
        else:
            gap = max(0.03, min(maxSysInterval, GetDoubleClickTime() / 2200.0) * random.uniform(0.85, 1.15))

        px, py = _MoveCursor(target[0], target[1], humanLike=useHuman and simulateMove, instant=not simulateMove,
                             curveFunc=curveFunc, duration=duration,
                             durationRange=durationRange, jitter=jitter, rect=boundRect)
        _ClickPoint(MouseEventFlag.LeftDown, MouseEventFlag.LeftUp, 0.0, useHuman)
        time.sleep(gap)
        if useHuman:
            send_mouse_move(px + random.choice([0, 0, 0, -1, 1]), py + random.choice([0, 0, 0, -1, 1]))
        _ClickPoint(MouseEventFlag.LeftDown, MouseEventFlag.LeftUp, waitTime, useHuman)

    def DragDrop(self, x1: int, y1: int, x2: int, y2: int, moveSpeed: float = 1,
                 waitTime: float = OPERATION_WAIT_TIME,
                 humanLike: Optional[bool] = None,
                 curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
                 duration: Optional[float] = None,
                 durationRange: Optional[Tuple[float, float]] = None, jitter: Optional[int] = None) -> None:
        rect = self.BoundingRectangle
        if rect.width() == 0 or rect.height() == 0:
            Logger.ColorfullyLog("<Color=Yellow>Can not move cursor</Color>. {}\'s BoundingRectangle is {}. SearchProperties: {}".format(
                self.ControlTypeName, rect, self.GetColorfulSearchPropertiesStr()))
            return
        x1 = (rect.left if x1 >= 0 else rect.right) + x1
        y1 = (rect.top if y1 >= 0 else rect.bottom) + y1
        x2 = (rect.left if x2 >= 0 else rect.right) + x2
        y2 = (rect.top if y2 >= 0 else rect.bottom) + y2
        DragDrop(x1, y1, x2, y2, moveSpeed, waitTime, humanLike=humanLike,
                 curveFunc=curveFunc, duration=duration, durationRange=durationRange, jitter=jitter)

    def MiddleDragDrop(self, x1: int, y1: int, x2: int, y2: int, moveSpeed: float = 1,
        waitTime: float = OPERATION_WAIT_TIME, humanLike: Optional[bool] = None,
        curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
        duration: Optional[float] = None, durationRange: Optional[Tuple[float, float]] = None,
        jitter: Optional[int] = None) -> None:
        rect = self.BoundingRectangle
        if rect.width() == 0 or rect.height() == 0:
            Logger.ColorfullyLog(
                '<Color=Yellow>Can not move cursor</Color>. {} BoundingRectangle is {}. SearchProperties: {}'.format(
                    self.ControlTypeName, rect, self.GetColorfulSearchPropertiesStr()
                )
            )
            return
        x1 = (rect.left if x1 >= 0 else rect.right) + x1
        y1 = (rect.top if y1 >= 0 else rect.bottom) + y1
        x2 = (rect.left if x2 >= 0 else rect.right) + x2
        y2 = (rect.top if y2 >= 0 else rect.bottom) + y2
        MiddleDragDrop(x1, y1, x2, y2, moveSpeed, waitTime, humanLike=humanLike,
            curveFunc=curveFunc, duration=duration, durationRange=durationRange, jitter=jitter)

    def RightDragDrop(self, x1: int, y1: int, x2: int, y2: int, moveSpeed: float = 1,
                      waitTime: float = OPERATION_WAIT_TIME,
                      humanLike: Optional[bool] = None,
                      curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
                      duration: Optional[float] = None,
                      durationRange: Optional[Tuple[float, float]] = None, jitter: Optional[int] = None) -> None:
        rect = self.BoundingRectangle
        if rect.width() == 0 or rect.height() == 0:
            Logger.ColorfullyLog("<Color=Yellow>Can not move cursor</Color>. {}\'s BoundingRectangle is {}. SearchProperties: {}".format(
                self.ControlTypeName, rect, self.GetColorfulSearchPropertiesStr()))
            return
        x1 = (rect.left if x1 >= 0 else rect.right) + x1
        y1 = (rect.top if y1 >= 0 else rect.bottom) + y1
        x2 = (rect.left if x2 >= 0 else rect.right) + x2
        y2 = (rect.top if y2 >= 0 else rect.bottom) + y2
        RightDragDrop(x1, y1, x2, y2, moveSpeed, waitTime, humanLike=humanLike,
                      curveFunc=curveFunc, duration=duration, durationRange=durationRange, jitter=jitter)

    def WheelDown(self, x: Optional[int] = None, y: Optional[int] = None,
                  ratioX: float = 0.5, ratioY: float = 0.5,
                  wheelTimes: int = 1, interval: float = 0.05,
                  waitTime: float = OPERATION_WAIT_TIME,
                  humanLike: Optional[bool] = None,
                  intervalRange: Optional[Tuple[float, float]] = None,
                  curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
                  duration: Optional[float] = None,
                  durationRange: Optional[Tuple[float, float]] = None,
                  jitter: Optional[int] = None,
                  restoreCursor: Optional[bool] = None) -> None:
        """
        Make control have focus first, move cursor to the specified position and mouse wheel down.
        x: int, if < 0, move x cursor to self.BoundingRectangle.right + x, if not None, ignore ratioX.
        y: int, if < 0, move y cursor to self.BoundingRectangle.bottom + y, if not None, ignore ratioY.
        ratioX: float.
        ratioY: float.
        wheelTimes: int.
        interval: float.
        waitTime: float.
        humanLike: bool, if True, use human-like movement and random wheel intervals.
        intervalRange: Tuple[float, float], optional random wheel interval range for humanLike.
        curveFunc: callable, optional custom curve for human-like movement.
        duration: float, optional exact seconds for the mouse to reach this control.
        durationRange: Tuple[float, float], optional random movement seconds.
        jitter: int, optional random offset in pixels for human-like target points.
        """
        cursorX, cursorY = GetCursorPos()
        useHuman = _UseHumanLike(humanLike)
        if not useHuman:
            self.SetFocus()

        rect = self.BoundingRectangle
        if x is not None and y is not None:
            targetX = rect.right + x if x < 0 else x
            targetY = rect.bottom + y if y < 0 else y
            _MoveCursor(targetX, targetY, humanLike=useHuman, instant=not useHuman,
                        curveFunc=curveFunc, duration=duration, durationRange=durationRange)
        else:
            self.MoveCursorToInnerPos(x, y, ratioX, ratioY, simulateMove=True,
                                      humanLike=humanLike, curveFunc=curveFunc,
                                      duration=duration, durationRange=durationRange,
                                      jitter=jitter)

        WheelDown(wheelTimes, interval, waitTime, humanLike=humanLike, intervalRange=intervalRange)

        shouldRestore = (not useHuman) if restoreCursor is None else restoreCursor
        if shouldRestore:
            _MoveCursor(cursorX, cursorY, humanLike=useHuman, instant=not useHuman,
                        duration=random.uniform(0.25, 0.45) if useHuman else None,
                        curveFunc=curveFunc)

    def WheelUp(self, x: Optional[int] = None, y: Optional[int] = None,
                ratioX: float = 0.5, ratioY: float = 0.5,
                wheelTimes: int = 1, interval: float = 0.05,
                waitTime: float = OPERATION_WAIT_TIME,
                humanLike: Optional[bool] = None,
                intervalRange: Optional[Tuple[float, float]] = None,
                curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
                duration: Optional[float] = None,
                durationRange: Optional[Tuple[float, float]] = None,
                jitter: Optional[int] = None,
                restoreCursor: Optional[bool] = None) -> None:
        """
        Make control have focus first, move cursor to the specified position and mouse wheel up.
        x: int, if < 0, move x cursor to self.BoundingRectangle.right + x, if not None, ignore ratioX.
        y: int, if < 0, move y cursor to self.BoundingRectangle.bottom + y, if not None, ignore ratioY.
        ratioX: float.
        ratioY: float.
        wheelTimes: int.
        interval: float.
        waitTime: float.
        humanLike: bool, if True, use human-like movement and random wheel intervals.
        intervalRange: Tuple[float, float], optional random wheel interval range for humanLike.
        curveFunc: callable, optional custom curve for human-like movement.
        duration: float, optional exact seconds for the mouse to reach this control.
        durationRange: Tuple[float, float], optional random movement seconds.
        jitter: int, optional random offset in pixels for human-like target points.
        """
        cursorX, cursorY = GetCursorPos()
        useHuman = _UseHumanLike(humanLike)
        if not useHuman:
            self.SetFocus()

        rect = self.BoundingRectangle
        if x is not None and y is not None:
            targetX = rect.right + x if x < 0 else x
            targetY = rect.bottom + y if y < 0 else y
            _MoveCursor(targetX, targetY, humanLike=useHuman, instant=not useHuman,
                        curveFunc=curveFunc, duration=duration, durationRange=durationRange)
        else:
            self.MoveCursorToInnerPos(x, y, ratioX, ratioY, simulateMove=True,
                                      humanLike=humanLike, curveFunc=curveFunc,
                                      duration=duration, durationRange=durationRange,
                                      jitter=jitter)

        WheelUp(wheelTimes, interval, waitTime, humanLike=humanLike, intervalRange=intervalRange)

        shouldRestore = (not useHuman) if restoreCursor is None else restoreCursor
        if shouldRestore:
            _MoveCursor(cursorX, cursorY, humanLike=useHuman, instant=not useHuman,
                        duration=random.uniform(0.25, 0.45) if useHuman else None,
                        curveFunc=curveFunc)

    def ShowWindow(self, cmdShow: int, waitTime: float = OPERATION_WAIT_TIME) -> Optional[bool]:
        """
        Get a native handle from self or ancestors until valid and call native `ShowWindow` with cmdShow.
        cmdShow: int, a value in in class `SW`.
        waitTime: float.
        Return bool, True if succeed otherwise False and None if the handle could not be gotten.
        """
        handle = self.NativeWindowHandle
        if not handle:
            control = self
            while not handle and control:
                control = control.GetParentControl()
                if control:
                    handle = control.NativeWindowHandle
                else:
                    handle = 0
                    break
        if handle:
            ret = ShowWindow(handle, cmdShow)
            time.sleep(waitTime)
            return ret
        return None

    def Show(self, waitTime: float = OPERATION_WAIT_TIME) -> Optional[bool]:
        """
        Call native `ShowWindow(SW.Show)`.
        Return bool, True if succeed otherwise False and None if the handle could not be gotten.
        """
        return self.ShowWindow(SW.Show, waitTime)

    def Hide(self, waitTime: float = OPERATION_WAIT_TIME) -> Optional[bool]:
        """
        Call native `ShowWindow(SW.Hide)`.
        waitTime: float
        Return bool, True if succeed otherwise False and None if the handle could not be gotten.
        """
        return self.ShowWindow(SW.Hide, waitTime)

    
    def Close(self, terminateProcess: bool = False,
              killProcessTree: bool = False,
              waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        优先走原生 WM_CLOSE（与 NonUIAWindow 一致）；
        无有效 HWND 时回退到 WindowPattern.Close。
        """
        handle = self.NativeWindowHandle
        if handle and IsWindow(handle):
            canManage = CanManageNativeWindow(handle)
            if canManage is False:
                raise PermissionError(
                    'Target window runs with higher integrity. '
                    'Run this Python process as administrator.'
                )

            processId = 0
            if terminateProcess:
                try:
                    processId = self.ProcessId
                except Exception:
                    processId = GetWindowProcessId(handle) if 'GetWindowProcessId' in globals() else 0

            closeRequested = bool(PostMessage(handle, 0x0010, 0, 0))
            time.sleep(waitTime)

            if not terminateProcess:
                return closeRequested
            if not processId:
                return False
            if killProcessTree:
                return TerminateProcessTree(processId) > 0
            return bool(TerminateProcess(processId))

        # 回退：UIA WindowPattern
        # Control.Close 末尾，修复：
        pattern = self.GetPattern(PatternId.WindowPattern)
        if pattern:
            return pattern.Close(waitTime)
        return False

    def MoveWindow(self, x: int, y: int, width: int, height: int, repaint: bool = True) -> bool:
        """
        Call native MoveWindow if control has a valid native handle.
        x: int.
        y: int.
        width: int.
        height: int.
        repaint: bool.
        Return bool, True if succeed otherwise False.
        """
        handle = self.NativeWindowHandle
        if handle:
            return MoveWindow(handle, x, y, width, height, int(repaint))
        return False

    def GetWindowText(self) -> Optional[str]:
        """
        Call native GetWindowText if control has a valid native handle.
        """
        handle = self.NativeWindowHandle
        if handle:
            return GetWindowText(handle)
        return None

    def SetWindowText(self, text: str) -> bool:
        """
        Call native SetWindowText if control has a valid native handle.
        """
        handle = self.NativeWindowHandle
        if handle:
            return SetWindowText(handle, text)
        return False

    def SendKey(self, text: str, interval: float = 0.01,
                 waitTime: float = OPERATION_WAIT_TIME, charMode: bool = True,
                 humanLike: Optional[bool] = None,
                 intervalRange: Optional[Tuple[float, float]] = None,
                 errorRate: float = 0.0,
                 focusByClick: bool = False,
                 curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
                 duration: Optional[float] = None,
                 durationRange: Optional[Tuple[float, float]] = None,
                 jitter: Optional[int] = None) -> None:
        # 拟人模式下默认通过点击聚焦，而不是直接瞬移焦点
        if focusByClick or _UseHumanLike(humanLike):
            self.Click(
                waitTime=random.uniform(0.04, 0.12),
                humanLike=humanLike,
                curveFunc=curveFunc,
                duration=duration,
                durationRange=durationRange,
                jitter=jitter,
            )
        else:
            self.SetFocus()
        SendKey(text, interval, waitTime, charMode, humanLike=humanLike, intervalRange=intervalRange, errorRate=errorRate,)

    def Press_Hotkey(self, *keys: Any, humanLike: Optional[bool] = None, focusByClick: bool = False,
        curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
        duration: Optional[float] = None, durationRange: Optional[Tuple[float, float]] = None,
         jitter: Optional[int] = None) -> None:
        """
            Make control have focus first and press a pynput hotkey sequence.
            Examples: Press_Hotkey('ctrl', 'a'), Press_Hotkey('backspace'), Press_Hotkey('ctrl', 'shift', 'a').
        """
        useHuman = _UseHumanLike(humanLike)
        if focusByClick or useHuman:
            self.Click(
                waitTime=random.uniform(0.04, 0.12),
                humanLike=useHuman,
                curveFunc=curveFunc,
                duration=duration,
                durationRange=durationRange,
                jitter=jitter,
            )
        else:
            self.SetFocus()
        _HumanPause(useHuman, (0.04, 0.12))
        Press_Hotkey(*keys)

    def GetPixelColor(self, x: int, y: int) -> Optional[int]:
        """
        Call native `GetPixelColor` if control has a valid native handle.
        Use `self.ToBitmap` if control doesn't have a valid native handle or you get many pixels.
        x: int, internal x position.
        y: int, internal y position.
        Return int, a color value in bgr.
        r = bgr & 0x0000FF
        g = (bgr & 0x00FF00) >> 8
        b = (bgr & 0xFF0000) >> 16
        """
        handle = self.NativeWindowHandle
        if handle:
            return GetPixelColor(x, y, handle)
        return None

    def ToBitmap(self, x: int = 0, y: int = 0, width: int = 0, height: int = 0,
                 captureCursor: bool = False, offscreen: bool = False,
                 fullContent: bool = True) -> Optional[Bitmap]:
        """
        Capture control to a `Bitmap` object.
        x, y: int, the point in control's internal position(from 0,0).
        width, height: int, image's width and height from x, y, use 0 for entire area.
                       If width(or height) < 0, image size will be control's width(or height) - width(or height).
        captureCursor: bool, capture mouse cursor in the normal screen capture mode.
        offscreen: bool, use PrintWindow to capture covered native windows when possible.
        fullContent: bool, use PW_RENDERFULLCONTENT in offscreen mode.
        """
        if offscreen:
            return Bitmap.FromControlOffscreen(self, x, y, width, height, fullContent)
        return Bitmap.FromControl(self, x, y, width, height, captureCursor)

    def CaptureToImage(self, savePath: str, x: int = 0, y: int = 0, width: int = 0, height: int = 0,
                       captureCursor: bool = False, offscreen: bool = False,
                       fullContent: bool = True) -> bool:
        """
        Capture control to a image file.
        savePath: str, should end with .bmp, .jpg, .jpeg, .png, .gif, .tif, .tiff.
        x, y: int, the point in control's internal position(from 0,0).
        width, height: int, image's width and height from x, y, use 0 for entire area.
                       If width(or height) < 0, image size will be control's width(or height) - width(or height).
        captureCursor: bool, capture mouse cursor in the normal screen capture mode.
        offscreen: bool, use PrintWindow to capture covered native windows when possible.
        fullContent: bool, use PW_RENDERFULLCONTENT in offscreen mode.
        Return bool, True if succeed otherwise False.
        """
        bitmap = self.ToBitmap(x, y, width, height, captureCursor, offscreen, fullContent)
        if bitmap:
            with bitmap:
                return bitmap.ToFile(savePath)
        return False

    Screenshot = CaptureToImage

    def _GetScreenshotScreenOffset(self, x: int = 0, y: int = 0,
                                   offscreen: bool = False) -> Optional[Tuple[int, int]]:
        """
        Return the screen-coordinate origin used by Screenshot/ToBitmap.
        """
        control = self
        rect = control.BoundingRectangle
        while rect.width() == 0 or rect.height() == 0:
            control = control.GetParentControl()
            if not control:
                return None
            rect = control.BoundingRectangle

        if not offscreen:
            handle = control.NativeWindowHandle
            if handle:
                topLevelHandle = GetAncestor(handle, GAFlag.Root)
                if topLevelHandle and topLevelHandle == handle and DwmIsCompositionEnabled():
                    rect = DwmGetWindowExtendFrameBounds(handle) or rect

        return rect.left + x, rect.top + y

    def OCRTextPositions(self, text: Optional[str] = None, exact: bool = False,
                         regex: bool = False, ignoreCase: bool = False,
                         minScore: float = 0.0, x: int = 0, y: int = 0,
                         width: int = 0, height: int = 0,
                         captureCursor: bool = False, offscreen: bool = False,
                         fullContent: bool = True, imagePath: Optional[str] = None,
                         keepImage: bool = False, ocr: Any = None,
                         ocrArgs: Optional[Dict[str, Any]] = None,
                         predictArgs: Optional[Dict[str, Any]] = None,
                         fuzzy: bool = False, fuzzyThreshold: float = 0.8,
                         fuzzyConfusions: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
        """
        Screenshot this control and locate OCR text positions with RapidOCR.

        When fuzzy is True, fuzzy matching is used only when no strict text
        match is found. regex matching always remains strict.
        Return a list of dicts containing text, score, box, center, screen_box and screen_center.
        """
        offset = self._GetScreenshotScreenOffset(x, y, offscreen)
        if offset is None:
            return []
        tempPath = None
        savePath = imagePath
        if not savePath:
            fd, tempPath = tempfile.mkstemp(suffix='.png')
            os.close(fd)
            savePath = tempPath
        try:
            if not self.Screenshot(savePath, x, y, width, height, captureCursor, offscreen, fullContent):
                return []
            ocrOptions = {
                'text': text,
                'exact': exact,
                'regex': regex,
                'ignoreCase': ignoreCase,
                'minScore': minScore,
                'offset': offset,
                'ocr': ocr,
                'ocrArgs': ocrArgs,
                'predictArgs': predictArgs,
            }
            if fuzzy or fuzzyThreshold != 0.8 or fuzzyConfusions is not None:
                ocrOptions.update(
                    fuzzy=fuzzy,
                    fuzzyThreshold=fuzzyThreshold,
                    fuzzyConfusions=fuzzyConfusions,
                )
            return OCRImageTextPositions(savePath, **ocrOptions)
        finally:
            if tempPath and not keepImage:
                try:
                    os.remove(tempPath)
                except OSError:
                    pass

    def FindTextByOCR(self, text: str, exact: bool = False, regex: bool = False,
                      ignoreCase: bool = False, minScore: float = 0.0,
                      **kwargs) -> Optional[Dict[str, Any]]:
        """
        Return the first OCR match for text in this control, or None.
        """
        matches = self.OCRTextPositions(text=text, exact=exact, regex=regex,
                                        ignoreCase=ignoreCase, minScore=minScore,
                                        **kwargs)
        return matches[0] if matches else None

    def ClickTextByOCR(self, text: str, exact: bool = False, regex: bool = False, ignoreCase: bool = False,
        minScore: float = 0.0, index: int = 1, waitTime: float = OPERATION_WAIT_TIME, safeClick: bool = False,
        humanLike: Optional[bool] = None,
        curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
        duration: Optional[float] = None, durationRange: Optional[Tuple[float, float]] = None,
        jitter: Optional[int] = None, **kwargs) -> bool:
        """
            Click the center of OCR-recognized text in this control.
            index: int, 1-based match index.
            safeClick: bool, use module SafeClick before physical Click when True.
            Return bool, True if a match is found and click action is issued.
        """
        matches = self.OCRTextPositions(
            text=text, exact=exact, regex=regex,
            ignoreCase=ignoreCase, minScore=minScore,
            **kwargs
        )
        if index <= 0 or index > len(matches):
            return False
        item = matches[index - 1]
        centerX, centerY = item['screen_center']
        if _UseHumanLike(humanLike) and 'screen_box' in item:
            l, t, r, b = item['screen_box']
            maxJx = max(0, min(HUMAN_MOUSE_POINT_JITTER if jitter is None else jitter, (r - l) // 4))
            maxJy = max(0, min(HUMAN_MOUSE_POINT_JITTER if jitter is None else jitter, (b - t) // 4))
            centerX += random.randint(-maxJx, maxJx)
            centerY += random.randint(-maxJy, maxJy)
        if safeClick:
            SafeClick(centerX, centerY, waitTime=waitTime)
        else:
            Click(centerX, centerY, waitTime=waitTime, humanLike=humanLike,
                curveFunc=curveFunc, duration=duration, durationRange=durationRange
            )
        return True

    def OCRClickText(self, text: str, exact: bool = False, regex: bool = False,
                     ignoreCase: bool = False, minScore: float = 0.0,
                     index: int = 1, waitTime: float = OPERATION_WAIT_TIME,
                     safeClick: bool = False, **kwargs) -> Optional[Dict[str, Any]]:
        """
        One-step OCR text click for this control.
        Return the matched OCR item with click information, or None.
        """
        return OCRClickText(text, self, exact=exact, regex=regex,
                            ignoreCase=ignoreCase, minScore=minScore,
                            index=index, waitTime=waitTime,
                            safeClick=safeClick, **kwargs)

    def Highlight(self, duration: float = 1.0, color: int = 0x000000FF, thickness: int = 3) -> bool:
        """
        Draw a temporary rectangle around this control for visual debugging.
        duration: float, seconds.
        color: int, COLORREF value, default red.
        thickness: int, pen width in pixels.
        Return bool, True if drawing succeeds.
        """
        return HighlightRect(self.BoundingRectangle, duration, color, thickness)

    def ToDict(self, includePatterns: bool = False) -> Dict[str, Any]:
        """
        Return a JSON-serializable dict with common control properties.
        includePatterns: bool, include supported pattern names. This is slower.
        """
        return ControlToDict(self, includePatterns)

    def ExportTreeToJson(self, savePath: str, maxDepth: int = 0xFFFFFFFF,
                         includePatterns: bool = False, indent: int = 2) -> bool:
        """
        Export this control and descendants to a JSON file.
        Return bool, True if succeed.
        """
        return ExportControlTreeToJson(self, savePath, maxDepth, includePatterns, indent)

    def ExportTreeToMarkdown(self, savePath: str, maxDepth: int = 0xFFFFFFFF) -> bool:
        """
        Export this control and descendants to a Markdown tree file.
        Return bool, True if succeed.
        """
        return ExportControlTreeToMarkdown(self, savePath, maxDepth)

    def IsTopLevel(self) -> bool:
        """Determine whether current control is top level."""
        handle = self.NativeWindowHandle
        if handle:
            return GetAncestor(handle, GAFlag.Root) == handle
        return False

    def GetTopLevelWindow(self):
        """
        Return the top-most ancestor that has a native window handle.
        """
        return _FindTopLevelNativeWindow(self)

    def ActivateTopLevelWindow(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Restore and foreground the top-most native window ancestor.
        """
        window = self.GetTopLevelWindow()
        if not window:
            return False
        return ActivateNativeWindow(window.NativeWindowHandle, waitTime)

    def GetTopLevelControl(self) -> Optional['Control']:
        """
        Get the top level control which current control lays.
        If current control is top level, return self.
        If current control is root control, return None.
        Return `PaneControl` or `WindowControl` or None.
        """
        handle = self.NativeWindowHandle
        if handle:
            topHandle = GetAncestor(handle, GAFlag.Root)
            if topHandle:
                if topHandle == handle:
                    return self
                else:
                    return ControlFromHandle(topHandle)
            else:
                # self is root control
                pass
        else:
            control = self
            while True:
                control = control.GetParentControl()
                if not control:
                    break
                handle = control.NativeWindowHandle
                if handle:
                    topHandle = GetAncestor(handle, GAFlag.Root)
                    return ControlFromHandle(topHandle)
        return None

    def Control(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                Name: Optional[str] = None,
                SubName: Optional[str] = None,
                RegexName: Optional[str] = None,
                ClassName: Optional[str] = None,
                AutomationId: Optional[str] = None,
                Depth: Optional[int] = None,
                Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                **searchProperties) -> 'Control':
        return Control(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                       foundIndex=foundIndex, element=element,
                       Name=Name,
                       SubName=SubName,
                       RegexName=RegexName,
                       ClassName=ClassName,
                       AutomationId=AutomationId,
                       Depth=Depth,
                       Compare=Compare,
                       **searchProperties)

    def ButtonControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                      Name: Optional[str] = None,
                      SubName: Optional[str] = None,
                      RegexName: Optional[str] = None,
                      ClassName: Optional[str] = None,
                      AutomationId: Optional[str] = None,
                      Depth: Optional[int] = None,
                      Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                      **searchProperties) -> 'ButtonControl':
        return ButtonControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                             foundIndex=foundIndex, element=element,
                             Name=Name,
                             SubName=SubName,
                             RegexName=RegexName,
                             ClassName=ClassName,
                             AutomationId=AutomationId,
                             Depth=Depth,
                             Compare=Compare,
                             **searchProperties)

    def CalendarControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                        Name: Optional[str] = None,
                        SubName: Optional[str] = None,
                        RegexName: Optional[str] = None,
                        ClassName: Optional[str] = None,
                        AutomationId: Optional[str] = None,
                        Depth: Optional[int] = None,
                        Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                        **searchProperties) -> 'CalendarControl':
        return CalendarControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                               foundIndex=foundIndex, element=element,
                               Name=Name,
                               SubName=SubName,
                               RegexName=RegexName,
                               ClassName=ClassName,
                               AutomationId=AutomationId,
                               Depth=Depth,
                               Compare=Compare,
                               **searchProperties)

    def CheckBoxControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                        Name: Optional[str] = None,
                        SubName: Optional[str] = None,
                        RegexName: Optional[str] = None,
                        ClassName: Optional[str] = None,
                        AutomationId: Optional[str] = None,
                        Depth: Optional[int] = None,
                        Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                        **searchProperties) -> 'CheckBoxControl':
        return CheckBoxControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                               foundIndex=foundIndex, element=element,
                               Name=Name,
                               SubName=SubName,
                               RegexName=RegexName,
                               ClassName=ClassName,
                               AutomationId=AutomationId,
                               Depth=Depth,
                               Compare=Compare,
                               **searchProperties)

    def ComboBoxControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                        Name: Optional[str] = None,
                        SubName: Optional[str] = None,
                        RegexName: Optional[str] = None,
                        ClassName: Optional[str] = None,
                        AutomationId: Optional[str] = None,
                        Depth: Optional[int] = None,
                        Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                        **searchProperties) -> 'ComboBoxControl':
        return ComboBoxControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                               foundIndex=foundIndex, element=element,
                               Name=Name,
                               SubName=SubName,
                               RegexName=RegexName,
                               ClassName=ClassName,
                               AutomationId=AutomationId,
                               Depth=Depth,
                               Compare=Compare,
                               **searchProperties)

    def CustomControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                      Name: Optional[str] = None,
                      SubName: Optional[str] = None,
                      RegexName: Optional[str] = None,
                      ClassName: Optional[str] = None,
                      AutomationId: Optional[str] = None,
                      Depth: Optional[int] = None,
                      Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                      **searchProperties) -> 'CustomControl':
        return CustomControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                             foundIndex=foundIndex, element=element,
                             Name=Name,
                             SubName=SubName,
                             RegexName=RegexName,
                             ClassName=ClassName,
                             AutomationId=AutomationId,
                             Depth=Depth,
                             Compare=Compare,
                             **searchProperties)

    def DataGridControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                        Name: Optional[str] = None,
                        SubName: Optional[str] = None,
                        RegexName: Optional[str] = None,
                        ClassName: Optional[str] = None,
                        AutomationId: Optional[str] = None,
                        Depth: Optional[int] = None,
                        Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                        **searchProperties) -> 'DataGridControl':
        return DataGridControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                               foundIndex=foundIndex, element=element,
                               Name=Name,
                               SubName=SubName,
                               RegexName=RegexName,
                               ClassName=ClassName,
                               AutomationId=AutomationId,
                               Depth=Depth,
                               Compare=Compare,
                               **searchProperties)

    def DataItemControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                        Name: Optional[str] = None,
                        SubName: Optional[str] = None,
                        RegexName: Optional[str] = None,
                        ClassName: Optional[str] = None,
                        AutomationId: Optional[str] = None,
                        Depth: Optional[int] = None,
                        Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                        **searchProperties) -> 'DataItemControl':
        return DataItemControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                               foundIndex=foundIndex, element=element,
                               Name=Name,
                               SubName=SubName,
                               RegexName=RegexName,
                               ClassName=ClassName,
                               AutomationId=AutomationId,
                               Depth=Depth,
                               Compare=Compare,
                               **searchProperties)

    def DocumentControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                        Name: Optional[str] = None,
                        SubName: Optional[str] = None,
                        RegexName: Optional[str] = None,
                        ClassName: Optional[str] = None,
                        AutomationId: Optional[str] = None,
                        Depth: Optional[int] = None,
                        Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                        **searchProperties) -> 'DocumentControl':
        return DocumentControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                               foundIndex=foundIndex, element=element,
                               Name=Name,
                               SubName=SubName,
                               RegexName=RegexName,
                               ClassName=ClassName,
                               AutomationId=AutomationId,
                               Depth=Depth,
                               Compare=Compare,
                               **searchProperties)

    def EditControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                    Name: Optional[str] = None,
                    SubName: Optional[str] = None,
                    RegexName: Optional[str] = None,
                    ClassName: Optional[str] = None,
                    AutomationId: Optional[str] = None,
                    Depth: Optional[int] = None,
                    Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                    **searchProperties) -> 'EditControl':
        return EditControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                           foundIndex=foundIndex, element=element,
                           Name=Name,
                           SubName=SubName,
                           RegexName=RegexName,
                           ClassName=ClassName,
                           AutomationId=AutomationId,
                           Depth=Depth,
                           Compare=Compare,
                           **searchProperties)

    def GroupControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                     Name: Optional[str] = None,
                     SubName: Optional[str] = None,
                     RegexName: Optional[str] = None,
                     ClassName: Optional[str] = None,
                     AutomationId: Optional[str] = None,
                     Depth: Optional[int] = None,
                     Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                     **searchProperties) -> 'GroupControl':
        return GroupControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                            foundIndex=foundIndex, element=element,
                            Name=Name,
                            SubName=SubName,
                            RegexName=RegexName,
                            ClassName=ClassName,
                            AutomationId=AutomationId,
                            Depth=Depth,
                            Compare=Compare,
                            **searchProperties)

    def HeaderControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                      Name: Optional[str] = None,
                      SubName: Optional[str] = None,
                      RegexName: Optional[str] = None,
                      ClassName: Optional[str] = None,
                      AutomationId: Optional[str] = None,
                      Depth: Optional[int] = None,
                      Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                      **searchProperties) -> 'HeaderControl':
        return HeaderControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                             foundIndex=foundIndex, element=element,
                             Name=Name,
                             SubName=SubName,
                             RegexName=RegexName,
                             ClassName=ClassName,
                             AutomationId=AutomationId,
                             Depth=Depth,
                             Compare=Compare,
                             **searchProperties)

    def HeaderItemControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                          Name: Optional[str] = None,
                          SubName: Optional[str] = None,
                          RegexName: Optional[str] = None,
                          ClassName: Optional[str] = None,
                          AutomationId: Optional[str] = None,
                          Depth: Optional[int] = None,
                          Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                          **searchProperties) -> 'HeaderItemControl':
        return HeaderItemControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                                 foundIndex=foundIndex, element=element,
                                 Name=Name,
                                 SubName=SubName,
                                 RegexName=RegexName,
                                 ClassName=ClassName,
                                 AutomationId=AutomationId,
                                 Depth=Depth,
                                 Compare=Compare,
                                 **searchProperties)

    def HyperlinkControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                         Name: Optional[str] = None,
                         SubName: Optional[str] = None,
                         RegexName: Optional[str] = None,
                         ClassName: Optional[str] = None,
                         AutomationId: Optional[str] = None,
                         Depth: Optional[int] = None,
                         Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                         **searchProperties) -> 'HyperlinkControl':
        return HyperlinkControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                                foundIndex=foundIndex, element=element,
                                Name=Name,
                                SubName=SubName,
                                RegexName=RegexName,
                                ClassName=ClassName,
                                AutomationId=AutomationId,
                                Depth=Depth,
                                Compare=Compare,
                                **searchProperties)

    def ImageControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                     Name: Optional[str] = None,
                     SubName: Optional[str] = None,
                     RegexName: Optional[str] = None,
                     ClassName: Optional[str] = None,
                     AutomationId: Optional[str] = None,
                     Depth: Optional[int] = None,
                     Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                     **searchProperties) -> 'ImageControl':
        return ImageControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                            foundIndex=foundIndex, element=element,
                            Name=Name,
                            SubName=SubName,
                            RegexName=RegexName,
                            ClassName=ClassName,
                            AutomationId=AutomationId,
                            Depth=Depth,
                            Compare=Compare,
                            **searchProperties)

    def ListControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                    Name: Optional[str] = None,
                    SubName: Optional[str] = None,
                    RegexName: Optional[str] = None,
                    ClassName: Optional[str] = None,
                    AutomationId: Optional[str] = None,
                    Depth: Optional[int] = None,
                    Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                    **searchProperties) -> 'ListControl':
        return ListControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                           foundIndex=foundIndex, element=element,
                           Name=Name,
                           SubName=SubName,
                           RegexName=RegexName,
                           ClassName=ClassName,
                           AutomationId=AutomationId,
                           Depth=Depth,
                           Compare=Compare,
                           **searchProperties)

    def ListItemControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                        Name: Optional[str] = None,
                        SubName: Optional[str] = None,
                        RegexName: Optional[str] = None,
                        ClassName: Optional[str] = None,
                        AutomationId: Optional[str] = None,
                        Depth: Optional[int] = None,
                        Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                        **searchProperties) -> 'ListItemControl':
        return ListItemControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                               foundIndex=foundIndex, element=element,
                               Name=Name,
                               SubName=SubName,
                               RegexName=RegexName,
                               ClassName=ClassName,
                               AutomationId=AutomationId,
                               Depth=Depth,
                               Compare=Compare,
                               **searchProperties)

    def MenuControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                    Name: Optional[str] = None,
                    SubName: Optional[str] = None,
                    RegexName: Optional[str] = None,
                    ClassName: Optional[str] = None,
                    AutomationId: Optional[str] = None,
                    Depth: Optional[int] = None,
                    Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                    **searchProperties) -> 'MenuControl':
        return MenuControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                           foundIndex=foundIndex, element=element,
                           Name=Name,
                           SubName=SubName,
                           RegexName=RegexName,
                           ClassName=ClassName,
                           AutomationId=AutomationId,
                           Depth=Depth,
                           Compare=Compare,
                           **searchProperties)

    def MenuBarControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                       Name: Optional[str] = None,
                       SubName: Optional[str] = None,
                       RegexName: Optional[str] = None,
                       ClassName: Optional[str] = None,
                       AutomationId: Optional[str] = None,
                       Depth: Optional[int] = None,
                       Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                       **searchProperties) -> 'MenuBarControl':
        return MenuBarControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                              foundIndex=foundIndex, element=element,
                              Name=Name,
                              SubName=SubName,
                              RegexName=RegexName,
                              ClassName=ClassName,
                              AutomationId=AutomationId,
                              Depth=Depth,
                              Compare=Compare,
                              **searchProperties)

    def MenuItemControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                        Name: Optional[str] = None,
                        SubName: Optional[str] = None,
                        RegexName: Optional[str] = None,
                        ClassName: Optional[str] = None,
                        AutomationId: Optional[str] = None,
                        Depth: Optional[int] = None,
                        Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                        **searchProperties) -> 'MenuItemControl':
        return MenuItemControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                              foundIndex=foundIndex, element=element,
                              Name=Name,
                              SubName=SubName,
                              RegexName=RegexName,
                              ClassName=ClassName,
                              AutomationId=AutomationId,
                              Depth=Depth,
                              Compare=Compare,
                              **searchProperties)

    def PaneControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                    Name: Optional[str] = None,
                    SubName: Optional[str] = None,
                    RegexName: Optional[str] = None,
                    ClassName: Optional[str] = None,
                    AutomationId: Optional[str] = None,
                    Depth: Optional[int] = None,
                    Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                    **searchProperties) -> 'PaneControl':
        return PaneControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                           foundIndex=foundIndex, element=element,
                           Name=Name,
                           SubName=SubName,
                           RegexName=RegexName,
                           ClassName=ClassName,
                           AutomationId=AutomationId,
                           Depth=Depth,
                           Compare=Compare,
                           **searchProperties)

    def ProgressBarControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                           Name: Optional[str] = None,
                           SubName: Optional[str] = None,
                           RegexName: Optional[str] = None,
                           ClassName: Optional[str] = None,
                           AutomationId: Optional[str] = None,
                           Depth: Optional[int] = None,
                           Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                           **searchProperties) -> 'ProgressBarControl':
        return ProgressBarControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                                  foundIndex=foundIndex, element=element,
                                  Name=Name,
                                  SubName=SubName,
                                  RegexName=RegexName,
                                  ClassName=ClassName,
                                  AutomationId=AutomationId,
                                  Depth=Depth,
                                  Compare=Compare,
                                  **searchProperties)

    def RadioButtonControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                           Name: Optional[str] = None,
                           SubName: Optional[str] = None,
                           RegexName: Optional[str] = None,
                           ClassName: Optional[str] = None,
                           AutomationId: Optional[str] = None,
                           Depth: Optional[int] = None,
                           Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                           **searchProperties) -> 'RadioButtonControl':
        return RadioButtonControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                                  foundIndex=foundIndex, element=element,
                                  Name=Name,
                                  SubName=SubName,
                                  RegexName=RegexName,
                                  ClassName=ClassName,
                                  AutomationId=AutomationId,
                                  Depth=Depth,
                                  Compare=Compare,
                                  **searchProperties)

    def ScrollBarControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                        Name: Optional[str] = None,
                        SubName: Optional[str] = None,
                        RegexName: Optional[str] = None,
                        ClassName: Optional[str] = None,
                        AutomationId: Optional[str] = None,
                        Depth: Optional[int] = None,
                        Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                        **searchProperties) -> 'ScrollBarControl':
        return ScrollBarControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                                foundIndex=foundIndex, element=element,
                                Name=Name,
                                SubName=SubName,
                                RegexName=RegexName,
                                ClassName=ClassName,
                                AutomationId=AutomationId,
                                Depth=Depth,
                                Compare=Compare,
                                **searchProperties)

    def SemanticZoomControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                            Name: Optional[str] = None,
                            SubName: Optional[str] = None,
                            RegexName: Optional[str] = None,
                            ClassName: Optional[str] = None,
                            AutomationId: Optional[str] = None,
                            Depth: Optional[int] = None,
                            Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                            **searchProperties) -> 'SemanticZoomControl':
        return SemanticZoomControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                                   foundIndex=foundIndex, element=element,
                                   Name=Name,
                                   SubName=SubName,
                                   RegexName=RegexName,
                                   ClassName=ClassName,
                                   AutomationId=AutomationId,
                                   Depth=Depth,
                                   Compare=Compare,
                                   **searchProperties)

    def SeparatorControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                        Name: Optional[str] = None,
                        SubName: Optional[str] = None,
                        RegexName: Optional[str] = None,
                        ClassName: Optional[str] = None,
                        AutomationId: Optional[str] = None,
                        Depth: Optional[int] = None,
                        Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                        **searchProperties) -> 'SeparatorControl':
        return SeparatorControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                                foundIndex=foundIndex, element=element,
                                Name=Name,
                                SubName=SubName,
                                RegexName=RegexName,
                                ClassName=ClassName,
                                AutomationId=AutomationId,
                                Depth=Depth,
                                Compare=Compare,
                                **searchProperties)

    def SliderControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                      Name: Optional[str] = None,
                      SubName: Optional[str] = None,
                      RegexName: Optional[str] = None,
                      ClassName: Optional[str] = None,
                      AutomationId: Optional[str] = None,
                      Depth: Optional[int] = None,
                      Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                      **searchProperties) -> 'SliderControl':
        return SliderControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                             foundIndex=foundIndex, element=element,
                             Name=Name,
                             SubName=SubName,
                             RegexName=RegexName,
                             ClassName=ClassName,
                             AutomationId=AutomationId,
                             Depth=Depth,
                             Compare=Compare,
                             **searchProperties)

    def SpinnerControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                       Name: Optional[str] = None,
                       SubName: Optional[str] = None,
                       RegexName: Optional[str] = None,
                       ClassName: Optional[str] = None,
                       AutomationId: Optional[str] = None,
                       Depth: Optional[int] = None,
                       Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                       **searchProperties) -> 'SpinnerControl':
        return SpinnerControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                              foundIndex=foundIndex, element=element,
                              Name=Name,
                              SubName=SubName,
                              RegexName=RegexName,
                              ClassName=ClassName,
                              AutomationId=AutomationId,
                              Depth=Depth,
                              Compare=Compare,
                              **searchProperties)

    def SplitButtonControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                           Name: Optional[str] = None,
                           SubName: Optional[str] = None,
                           RegexName: Optional[str] = None,
                           ClassName: Optional[str] = None,
                           AutomationId: Optional[str] = None,
                           Depth: Optional[int] = None,
                           Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                           **searchProperties) -> 'SplitButtonControl':
        return SplitButtonControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                                  foundIndex=foundIndex, element=element,
                                  Name=Name,
                                  SubName=SubName,
                                  RegexName=RegexName,
                                  ClassName=ClassName,
                                  AutomationId=AutomationId,
                                  Depth=Depth,
                                  Compare=Compare,
                                  **searchProperties)

    def StatusBarControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                         Name: Optional[str] = None,
                         SubName: Optional[str] = None,
                         RegexName: Optional[str] = None,
                         ClassName: Optional[str] = None,
                         AutomationId: Optional[str] = None,
                         Depth: Optional[int] = None,
                         Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                         **searchProperties) -> 'StatusBarControl':
        return StatusBarControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                                foundIndex=foundIndex, element=element,
                                Name=Name,
                                SubName=SubName,
                                RegexName=RegexName,
                                ClassName=ClassName,
                                AutomationId=AutomationId,
                                Depth=Depth,
                                Compare=Compare,
                                **searchProperties)

    def TabControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                   Name: Optional[str] = None,
                   SubName: Optional[str] = None,
                   RegexName: Optional[str] = None,
                   ClassName: Optional[str] = None,
                   AutomationId: Optional[str] = None,
                   Depth: Optional[int] = None,
                   Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                   **searchProperties) -> 'TabControl':
        return TabControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                          foundIndex=foundIndex, element=element,
                          Name=Name,
                          SubName=SubName,
                          RegexName=RegexName,
                          ClassName=ClassName,
                          AutomationId=AutomationId,
                          Depth=Depth,
                          Compare=Compare,
                          **searchProperties)

    def TabItemControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                       Name: Optional[str] = None,
                       SubName: Optional[str] = None,
                       RegexName: Optional[str] = None,
                       ClassName: Optional[str] = None,
                       AutomationId: Optional[str] = None,
                       Depth: Optional[int] = None,
                       Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                       **searchProperties) -> 'TabItemControl':
        return TabItemControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                              foundIndex=foundIndex, element=element,
                              Name=Name,
                              SubName=SubName,
                              RegexName=RegexName,
                              ClassName=ClassName,
                              AutomationId=AutomationId,
                              Depth=Depth,
                              Compare=Compare,
                              **searchProperties)

    def TableControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                     Name: Optional[str] = None,
                     SubName: Optional[str] = None,
                     RegexName: Optional[str] = None,
                     ClassName: Optional[str] = None,
                     AutomationId: Optional[str] = None,
                     Depth: Optional[int] = None,
                     Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                     **searchProperties) -> 'TableControl':
        return TableControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                            foundIndex=foundIndex, element=element,
                            Name=Name,
                            SubName=SubName,
                            RegexName=RegexName,
                            ClassName=ClassName,
                            AutomationId=AutomationId,
                            Depth=Depth,
                            Compare=Compare,
                            **searchProperties)

    def TextControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                    Name: Optional[str] = None,
                    SubName: Optional[str] = None,
                    RegexName: Optional[str] = None,
                    ClassName: Optional[str] = None,
                    AutomationId: Optional[str] = None,
                    Depth: Optional[int] = None,
                    Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                    **searchProperties) -> 'TextControl':
        return TextControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                           foundIndex=foundIndex, element=element,
                           Name=Name,
                           SubName=SubName,
                           RegexName=RegexName,
                           ClassName=ClassName,
                           AutomationId=AutomationId,
                           Depth=Depth,
                           Compare=Compare,
                           **searchProperties)

    def ThumbControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                     Name: Optional[str] = None,
                     SubName: Optional[str] = None,
                     RegexName: Optional[str] = None,
                     ClassName: Optional[str] = None,
                     AutomationId: Optional[str] = None,
                     Depth: Optional[int] = None,
                     Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                     **searchProperties) -> 'ThumbControl':
        return ThumbControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                            foundIndex=foundIndex, element=element,
                            Name=Name,
                            SubName=SubName,
                            RegexName=RegexName,
                            ClassName=ClassName,
                            AutomationId=AutomationId,
                            Depth=Depth,
                            Compare=Compare,
                            **searchProperties)

    def TitleBarControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                        Name: Optional[str] = None,
                        SubName: Optional[str] = None,
                        RegexName: Optional[str] = None,
                        ClassName: Optional[str] = None,
                        AutomationId: Optional[str] = None,
                        Depth: Optional[int] = None,
                        Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                        **searchProperties) -> 'TitleBarControl':
        return TitleBarControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                               foundIndex=foundIndex, element=element,
                               Name=Name,
                               SubName=SubName,
                               RegexName=RegexName,
                               ClassName=ClassName,
                               AutomationId=AutomationId,
                               Depth=Depth,
                               Compare=Compare,
                               **searchProperties)

    def ToolBarControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                       Name: Optional[str] = None,
                       SubName: Optional[str] = None,
                       RegexName: Optional[str] = None,
                       ClassName: Optional[str] = None,
                       AutomationId: Optional[str] = None,
                       Depth: Optional[int] = None,
                       Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                       **searchProperties) -> 'ToolBarControl':
        return ToolBarControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                              foundIndex=foundIndex, element=element,
                              Name=Name,
                              SubName=SubName,
                              RegexName=RegexName,
                              ClassName=ClassName,
                              AutomationId=AutomationId,
                              Depth=Depth,
                              Compare=Compare,
                              **searchProperties)

    def ToolTipControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                       Name: Optional[str] = None,
                       SubName: Optional[str] = None,
                       RegexName: Optional[str] = None,
                       ClassName: Optional[str] = None,
                       AutomationId: Optional[str] = None,
                       Depth: Optional[int] = None,
                       Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                       **searchProperties) -> 'ToolTipControl':
        return ToolTipControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                              foundIndex=foundIndex, element=element,
                              Name=Name,
                              SubName=SubName,
                              RegexName=RegexName,
                              ClassName=ClassName,
                              AutomationId=AutomationId,
                              Depth=Depth,
                              Compare=Compare,
                              **searchProperties)

    def TreeControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                    Name: Optional[str] = None,
                    SubName: Optional[str] = None,
                    RegexName: Optional[str] = None,
                    ClassName: Optional[str] = None,
                    AutomationId: Optional[str] = None,
                    Depth: Optional[int] = None,
                    Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                    **searchProperties) -> 'TreeControl':
        return TreeControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                           foundIndex=foundIndex, element=element,
                           Name=Name,
                           SubName=SubName,
                           RegexName=RegexName,
                           ClassName=ClassName,
                           AutomationId=AutomationId,
                           Depth=Depth,
                           Compare=Compare,
                           **searchProperties)

    def TreeItemControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                        Name: Optional[str] = None,
                        SubName: Optional[str] = None,
                        RegexName: Optional[str] = None,
                        ClassName: Optional[str] = None,
                        AutomationId: Optional[str] = None,
                        Depth: Optional[int] = None,
                        Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                        **searchProperties) -> 'TreeItemControl':
        return TreeItemControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                               foundIndex=foundIndex, element=element,
                               Name=Name,
                               SubName=SubName,
                               RegexName=RegexName,
                               ClassName=ClassName,
                               AutomationId=AutomationId,
                               Depth=Depth,
                               Compare=Compare,
                               **searchProperties)

    def WindowControl(self, searchDepth=0xFFFFFFFF, searchInterval=SEARCH_INTERVAL, foundIndex=1, element=0,
                      Name: Optional[str] = None,
                      SubName: Optional[str] = None,
                      RegexName: Optional[str] = None,
                      ClassName: Optional[str] = None,
                      AutomationId: Optional[str] = None,
                      Depth: Optional[int] = None,
                      Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                      **searchProperties) -> 'WindowControl':
        return WindowControl(searchFromControl=self, searchDepth=searchDepth, searchInterval=searchInterval,
                             foundIndex=foundIndex, element=element,
                             Name=Name,
                             SubName=SubName,
                             RegexName=RegexName,
                             ClassName=ClassName,
                             AutomationId=AutomationId,
                             Depth=Depth,
                             Compare=Compare,
                             **searchProperties)


class AppBarControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.AppBarControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)


class ButtonControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.ButtonControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetExpandCollapsePattern(self) -> ExpandCollapsePattern:
        """
        Return `ExpandCollapsePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ExpandCollapsePattern)

    def GetInvokePattern(self) -> InvokePattern:
        """
        Return `InvokePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.InvokePattern)

    def GetTogglePattern(self) -> TogglePattern:
        """
        Return `TogglePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TogglePattern)


class CalendarControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.CalendarControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetGridPattern(self) -> GridPattern:
        """
        Return `GridPattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.GridPattern)

    def GetTablePattern(self) -> TablePattern:
        """
        Return `TablePattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.TablePattern)

    def GetScrollPattern(self) -> ScrollPattern:
        """
        Return `ScrollPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ScrollPattern)

    def GetSelectionPattern(self) -> SelectionPattern:
        """
        Return `SelectionPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.SelectionPattern)


class CheckBoxControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.CheckBoxControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetTogglePattern(self) -> TogglePattern:
        """
        Return `TogglePattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.TogglePattern)

    def SetChecked(self, checked: bool, humanLike: Optional[bool] = None, waitTime: float = OPERATION_WAIT_TIME,
        curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
        duration: Optional[float] = None, durationRange: Optional[Tuple[float, float]] = None,
        jitter: Optional[int] = None) -> bool:
        """
        设置复选框选中状态：
        - 非拟人模式：保持原样直接调用 TogglePattern.SetToggleState；
        - 拟人模式：先检查当前 ToggleState，若未达到目标状态则通过真实鼠标点击切换。
        """
        tp = self.GetTogglePattern()
        if not tp:
            return False
        if not _UseHumanLike(humanLike):
            return tp.SetToggleState(ToggleState.On if checked else ToggleState.Off)

        targetState = ToggleState.On if checked else ToggleState.Off
        if tp.ToggleState == targetState:
            return True
        self.Click(
            waitTime=waitTime, humanLike=True,
            curveFunc=curveFunc, duration=duration, durationRange=durationRange, jitter=jitter
        )
        return tp.ToggleState == targetState


class ComboBoxControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.ComboBoxControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetExpandCollapsePattern(self) -> ExpandCollapsePattern:
        """
        Return `ExpandCollapsePattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.ExpandCollapsePattern)

    def GetSelectionPattern(self) -> SelectionPattern:
        """
        Return `SelectionPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.SelectionPattern)

    def GetValuePattern(self) -> ValuePattern:
        """
        Return `ValuePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ValuePattern)

    def Select(self, itemName: str = '', condition: Optional[Callable[[str], bool]] = None,
        simulateMove: bool = True, waitTime: float = OPERATION_WAIT_TIME, humanLike: Optional[bool] = None,
        curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
        duration: Optional[float] = None, durationRange: Optional[Tuple[float, float]] = None,
        jitter: Optional[int] = None) -> bool:
        """
            Show combobox's popup menu and select a item by name.
            itemName: str.
            condition: Callable[[str], bool], function(comboBoxItemName: str) -> bool, if condition is valid, ignore itemName.
            waitTime: float.
            Some comboboxs doesn't support SelectionPattern, here is a workaround.
            This method tries to add selection support.
            It may not work for some comboboxes, such as comboboxes in older Qt version.
            If it doesn't work, you should write your own version Select, or it doesn't support selection at all.
        """
        useHuman = _UseHumanLike(humanLike)
        expandCollapsePattern = self.GetExpandCollapsePattern()
        if expandCollapsePattern and not useHuman:
            expandCollapsePattern.Expand()
        else:
            self.Click(
                x=-10, ratioY=0.5, simulateMove=simulateMove,
                waitTime=random.uniform(0.08, 0.18) if useHuman else OPERATION_WAIT_TIME,
                humanLike=useHuman, curveFunc=curveFunc,
                duration=duration, durationRange=durationRange, jitter=jitter
            )

        find = False
        if condition:
            listItemControl = self.ListItemControl(Compare=lambda c, d: condition(c.Name))
        else:
            listItemControl = self.ListItemControl(Name=itemName)

        if listItemControl.Exists(1):
            scrollItemPattern = listItemControl.GetScrollItemPattern()
            if scrollItemPattern:
                scrollItemPattern.ScrollIntoView(waitTime=0.1)
            _HumanPause(useHuman, (0.06, 0.16))
            listItemControl.Click(
                simulateMove=simulateMove, waitTime=waitTime,
                humanLike=useHuman, curveFunc=curveFunc,
                duration=duration, durationRange=durationRange, jitter=jitter
            )
            find = True
        else:
            listControl = ListControl(searchDepth=1)
            if listControl.Exists(1):
                if condition:
                    listItemControl = listControl.ListItemControl(Compare=lambda c, d: condition(c.Name))
                else:
                    listItemControl = listControl.ListItemControl(Name=itemName)
                if listItemControl.Exists(0, 0):
                    scrollItemPattern = listItemControl.GetScrollItemPattern()
                    if scrollItemPattern:
                        scrollItemPattern.ScrollIntoView(waitTime=0.1)
                    _HumanPause(useHuman, (0.06, 0.16))
                    listItemControl.Click(
                        simulateMove=simulateMove, waitTime=waitTime,
                        humanLike=useHuman, curveFunc=curveFunc,
                        duration=duration, durationRange=durationRange, jitter=jitter
                    )
                    find = True

        if not find:
            Logger.ColorfullyLog(
                "Can't find <Color=Cyan>{}</Color> in ComboBoxControl or it does not support selection.".format(itemName),
                ConsoleColor.Yellow
            )
            if expandCollapsePattern and not useHuman:
                expandCollapsePattern.Collapse(waitTime)
            else:
                self.Click(
                    x=-10, ratioY=0.5, simulateMove=simulateMove, waitTime=waitTime,
                    humanLike=useHuman, curveFunc=curveFunc,
                    duration=duration, durationRange=durationRange, jitter=jitter
                )
        return find


class CustomControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.CustomControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)


class DataGridControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.DataGridControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetGridPattern(self) -> GridPattern:
        """
        Return `GridPattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.GridPattern)

    def GetScrollPattern(self) -> ScrollPattern:
        """
        Return `ScrollPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ScrollPattern)

    def GetSelectionPattern(self) -> SelectionPattern:
        """
        Return `SelectionPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.SelectionPattern)

    def GetTablePattern(self) -> TablePattern:
        """
        Return `TablePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TablePattern)


class DataItemControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.DataItemControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetSelectionItemPattern(self) -> SelectionItemPattern:
        """
        Return `SelectionItemPattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.SelectionItemPattern)

    def GetExpandCollapsePattern(self) -> ExpandCollapsePattern:
        """
        Return `ExpandCollapsePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ExpandCollapsePattern)

    def GetGridItemPattern(self) -> GridItemPattern:
        """
        Return `GridItemPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.GridItemPattern)

    def GetScrollItemPattern(self) -> ScrollItemPattern:
        """
        Return `ScrollItemPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ScrollItemPattern)

    def GetTableItemPattern(self) -> TableItemPattern:
        """
        Return `TableItemPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TableItemPattern)

    def GetTogglePattern(self) -> TogglePattern:
        """
        Return `TogglePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TogglePattern)

    def GetValuePattern(self) -> ValuePattern:
        """
        Return `ValuePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ValuePattern)


class DocumentControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.DocumentControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetTextPattern(self) -> TextPattern:
        """
        Return `TextPattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.TextPattern)

    def GetScrollPattern(self) -> ScrollPattern:
        """
        Return `ScrollPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ScrollPattern)

    def GetValuePattern(self) -> ValuePattern:
        """
        Return `ValuePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ValuePattern)


class EditControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.EditControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetRangeValuePattern(self) -> RangeValuePattern:
        """
        Return `RangeValuePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.RangeValuePattern)

    def GetTextPattern(self) -> TextPattern:
        """
        Return `TextPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TextPattern)

    def GetValuePattern(self) -> ValuePattern:
        """
        Return `ValuePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ValuePattern)


class GroupControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.GroupControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetExpandCollapsePattern(self) -> ExpandCollapsePattern:
        """
        Return `ExpandCollapsePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ExpandCollapsePattern)


class HeaderControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.HeaderControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetTransformPattern(self) -> TransformPattern:
        """
        Return `TransformPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TransformPattern)


class HeaderItemControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.HeaderItemControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetInvokePattern(self) -> InvokePattern:
        """
        Return `InvokePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.InvokePattern)

    def GetTransformPattern(self) -> TransformPattern:
        """
        Return `TransformPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TransformPattern)


class HyperlinkControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.HyperlinkControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetInvokePattern(self) -> InvokePattern:
        """
        Return `InvokePattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.InvokePattern)

    def GetValuePattern(self) -> ValuePattern:
        """
        Return `ValuePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ValuePattern)


class ImageControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.ImageControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetGridItemPattern(self) -> GridItemPattern:
        """
        Return `GridItemPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.GridItemPattern)

    def GetTableItemPattern(self) -> TableItemPattern:
        """
        Return `TableItemPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TableItemPattern)


class ListControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.ListControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetGridPattern(self) -> GridPattern:
        """
        Return `GridPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.GridPattern)

    def GetMultipleViewPattern(self) -> MultipleViewPattern:
        """
        Return `MultipleViewPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.MultipleViewPattern)

    def GetScrollPattern(self) -> ScrollPattern:
        """
        Return `ScrollPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ScrollPattern)

    def GetSelectionPattern(self) -> SelectionPattern:
        """
        Return `SelectionPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.SelectionPattern)


class ListItemControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.ListItemControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetSelectionItemPattern(self) -> SelectionItemPattern:
        """
        Return `SelectionItemPattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.SelectionItemPattern)

    def GetExpandCollapsePattern(self) -> ExpandCollapsePattern:
        """
        Return `ExpandCollapsePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ExpandCollapsePattern)

    def GetGridItemPattern(self) -> GridItemPattern:
        """
        Return `GridItemPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.GridItemPattern)

    def GetInvokePattern(self) -> InvokePattern:
        """
        Return `InvokePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.InvokePattern)

    def GetScrollItemPattern(self) -> ScrollItemPattern:
        """
        Return `ScrollItemPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ScrollItemPattern)

    def GetTogglePattern(self) -> TogglePattern:
        """
        Return `TogglePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TogglePattern)

    def GetValuePattern(self) -> ValuePattern:
        """
        Return `ValuePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ValuePattern)


class MenuControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.MenuControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)


class MenuBarControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.MenuBarControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetDockPattern(self) -> DockPattern:
        """
        Return `DockPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.DockPattern)

    def GetExpandCollapsePattern(self) -> ExpandCollapsePattern:
        """
        Return `ExpandCollapsePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ExpandCollapsePattern)

    def GetTransformPattern(self) -> TransformPattern:
        """
        Return `TransformPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TransformPattern)


class MenuItemControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.MenuItemControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetExpandCollapsePattern(self) -> ExpandCollapsePattern:
        """
        Return `ExpandCollapsePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ExpandCollapsePattern)

    def GetInvokePattern(self) -> InvokePattern:
        """
        Return `InvokePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.InvokePattern)

    def GetSelectionItemPattern(self) -> SelectionItemPattern:
        """
        Return `SelectionItemPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.SelectionItemPattern)

    def GetTogglePattern(self) -> TogglePattern:
        """
        Return `TogglePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TogglePattern)


class TopLevel():
    """Class TopLevel"""

    def SetTopmost(self, isTopmost: bool = True, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Set top level window topmost.
        isTopmost: bool.
        waitTime: float.
        """
        if self.IsTopLevel():
            ret = SetWindowTopmost(self.NativeWindowHandle, isTopmost)
            time.sleep(waitTime)
            return ret
        return False

    def IsTopmost(self) -> bool:
        if self.IsTopLevel():
            WS_EX_TOPMOST = 0x00000008
            return bool(GetWindowLong(self.NativeWindowHandle, GWL.ExStyle) & WS_EX_TOPMOST)
        return False

    def SwitchToThisWindow(self, waitTime: float = OPERATION_WAIT_TIME) -> None:
        if self.IsTopLevel():
            SwitchToThisWindow(self.NativeWindowHandle)
            time.sleep(waitTime)

    def Maximize(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Set top level window maximize.
        """
        if self.IsTopLevel():
            return self.ShowWindow(SW.ShowMaximized, waitTime)
        return False

    def IsMaximize(self) -> bool:
        if self.IsTopLevel():
            return bool(IsZoomed(self.NativeWindowHandle))
        return False

    def Minimize(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        if self.IsTopLevel():
            return self.ShowWindow(SW.Minimize, waitTime)
        return False

    def IsMinimize(self) -> bool:
        if self.IsTopLevel():
            return bool(IsIconic(self.NativeWindowHandle))
        return False

    def Restore(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """
        Restore window to normal state.
        Similar to SwitchToThisWindow.
        """
        if self.IsTopLevel():
            return self.ShowWindow(SW.Restore, waitTime)
        return False

    def MoveToCenter(self) -> bool:
        """
        Move window to screen center.
        """
        if self.IsTopLevel():
            rect = self.BoundingRectangle
            screenWidth, screenHeight = GetScreenSize()
            x, y = (screenWidth - rect.width()) // 2, (screenHeight - rect.height()) // 2
            if x < 0:
                x = 0
            if y < 0:
                y = 0
            return SetWindowPos(self.NativeWindowHandle, SWP.HWND_Top, x, y, 0, 0, SWP.SWP_NoSize)
        return False

    def SetActive(self, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """Set top level window active."""
        if self.IsTopLevel():
            handle = self.NativeWindowHandle
            if IsIconic(handle):
                ret = ShowWindow(handle, SW.Restore)
            elif not IsWindowVisible(handle):
                ret = ShowWindow(handle, SW.Show)
            ret = SetForegroundWindow(handle)  # may fail if foreground windows's process is not python
            time.sleep(waitTime)
            return ret
        return False


class PaneControl(Control, TopLevel):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.PaneControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetDockPattern(self) -> DockPattern:
        """
        Return `DockPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.DockPattern)

    def GetScrollPattern(self) -> ScrollPattern:
        """
        Return `ScrollPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ScrollPattern)

    def GetTransformPattern(self) -> TransformPattern:
        """
        Return `TransformPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TransformPattern)


class ProgressBarControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.ProgressBarControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetRangeValuePattern(self) -> RangeValuePattern:
        """
        Return `RangeValuePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.RangeValuePattern)

    def GetValuePattern(self) -> ValuePattern:
        """
        Return `ValuePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ValuePattern)


class RadioButtonControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.RadioButtonControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetSelectionItemPattern(self) -> SelectionItemPattern:
        """
        Return `SelectionItemPattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.SelectionItemPattern)


class ScrollBarControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.ScrollBarControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetRangeValuePattern(self) -> RangeValuePattern:
        """
        Return `RangeValuePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.RangeValuePattern)


class SemanticZoomControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.SemanticZoomControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)


class SeparatorControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.SeparatorControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)


class SliderControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.SliderControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetRangeValuePattern(self) -> RangeValuePattern:
        """
        Return `RangeValuePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.RangeValuePattern)

    def GetSelectionPattern(self) -> SelectionPattern:
        """
        Return `SelectionPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.SelectionPattern)

    def GetValuePattern(self) -> ValuePattern:
        """
        Return `ValuePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ValuePattern)


class SpinnerControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.SpinnerControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetRangeValuePattern(self) -> RangeValuePattern:
        """
        Return `RangeValuePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.RangeValuePattern)

    def GetSelectionPattern(self) -> SelectionPattern:
        """
        Return `SelectionPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.SelectionPattern)

    def GetValuePattern(self) -> ValuePattern:
        """
        Return `ValuePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ValuePattern)


class SplitButtonControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.SplitButtonControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetExpandCollapsePattern(self) -> ExpandCollapsePattern:
        """
        Return `ExpandCollapsePattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.ExpandCollapsePattern)

    def GetInvokePattern(self) -> InvokePattern:
        """
        Return `InvokePattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.InvokePattern)


class StatusBarControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.StatusBarControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetGridPattern(self) -> GridPattern:
        """
        Return `GridPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.GridPattern)


class TabControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.TabControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetSelectionPattern(self) -> SelectionPattern:
        """
        Return `SelectionPattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.SelectionPattern)

    def GetScrollPattern(self) -> ScrollPattern:
        """
        Return `ScrollPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ScrollPattern)


class TabItemControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.TabItemControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetSelectionItemPattern(self) -> SelectionItemPattern:
        """
        Return `SelectionItemPattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.SelectionItemPattern)


class TableControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.TableControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetGridPattern(self) -> GridPattern:
        """
        Return `GridPattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.GridPattern)

    def GetGridItemPattern(self) -> GridItemPattern:
        """
        Return `GridItemPattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.GridItemPattern)

    def GetTablePattern(self) -> TablePattern:
        """
        Return `TablePattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.TablePattern)

    def GetTableItemPattern(self) -> TableItemPattern:
        """
        Return `TableItemPattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.TableItemPattern)

    def GetTableItemsValue(self, row: int = -1, column: int = -1):
        """
        Get the value of a table
        row: int. Position of the row in the table
        column: int. Position of the column in the table
        Return a list with values in the table.
        If a row and column is specified, return a cell value.
        If only a row is specified, return a list with row values
        """
        table = []
        for item in self.GetChildren():
            table.append([cell.GetLegacyIAccessiblePattern().Value for cell in item.GetChildren()])
        if row > 0 and column > 0:
            return table[row][column]
        if row > 0:
            return table[row]
        return table


class TextControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.TextControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetGridItemPattern(self) -> GridItemPattern:
        """
        Return `GridItemPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.GridItemPattern)

    def GetTableItemPattern(self) -> TableItemPattern:
        """
        Return `TableItemPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TableItemPattern)

    def GetTextPattern(self) -> TextPattern:
        """
        Return `TextPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TextPattern)


class ThumbControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.ThumbControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetTransformPattern(self) -> TransformPattern:
        """
        Return `TransformPattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.TransformPattern)


class TitleBarControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.TitleBarControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)


class ToolBarControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.ToolBarControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetDockPattern(self) -> DockPattern:
        """
        Return `DockPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.DockPattern)

    def GetExpandCollapsePattern(self) -> ExpandCollapsePattern:
        """
        Return `ExpandCollapsePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ExpandCollapsePattern)

    def GetTransformPattern(self) -> TransformPattern:
        """
        Return `TransformPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TransformPattern)


class ToolTipControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.ToolTipControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetTextPattern(self) -> TextPattern:
        """
        Return `TextPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TextPattern)

    def GetWindowPattern(self) -> WindowPattern:
        """
        Return `WindowPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.WindowPattern)


class TreeControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.TreeControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetScrollPattern(self) -> ScrollPattern:
        """
        Return `ScrollPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ScrollPattern)

    def GetSelectionPattern(self) -> SelectionPattern:
        """
        Return `SelectionPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.SelectionPattern)


class TreeItemControl(Control):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.TreeItemControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)

    def GetExpandCollapsePattern(self) -> ExpandCollapsePattern:
        """
        Return `ExpandCollapsePattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.ExpandCollapsePattern)

    def GetInvokePattern(self) -> InvokePattern:
        """
        Return `InvokePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.InvokePattern)

    def GetScrollItemPattern(self) -> ScrollItemPattern:
        """
        Return `ScrollItemPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.ScrollItemPattern)

    def GetSelectionItemPattern(self) -> SelectionItemPattern:
        """
        Return `SelectionItemPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.SelectionItemPattern)

    def GetTogglePattern(self) -> TogglePattern:
        """
        Return `TogglePattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.TogglePattern)


class WindowControl(Control, TopLevel):
    def __init__(self, searchFromControl: Optional[Control] = None,
                 searchDepth: int = 0xFFFFFFFF,
                 searchInterval: float = SEARCH_INTERVAL,
                 foundIndex: int = 1,
                 element=None,
                 Name: Optional[str] = None,
                 SubName: Optional[str] = None,
                 RegexName: Optional[str] = None,
                 ClassName: Optional[str] = None,
                 AutomationId: Optional[str] = None,
                 Depth: Optional[int] = None,
                 Compare: Optional[Callable[[TreeNode, int], bool]] = None,
                 **searchProperties):
        Control.__init__(self, searchFromControl, searchDepth, searchInterval, foundIndex, element,
                         ControlType=ControlType.WindowControl,
                         Name=Name,
                         SubName=SubName,
                         RegexName=RegexName,
                         ClassName=ClassName,
                         AutomationId=AutomationId,
                         Depth=Depth,
                         Compare=Compare,
                         **searchProperties)
        self._DockPattern = None
        self._TransformPattern = None

    def GetTransformPattern(self) -> TransformPattern:
        """
        Return `TransformPattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.TransformPattern)

    def GetWindowPattern(self) -> WindowPattern:
        """
        Return `WindowPattern` if it supports the pattern else None(Must support according to MSDN).
        """
        return self.GetPattern(PatternId.WindowPattern)

    def GetDockPattern(self) -> DockPattern:
        """
        Return `DockPattern` if it supports the pattern else None(Conditional support according to MSDN).
        """
        return self.GetPattern(PatternId.DockPattern)

    def MetroClose(self, waitTime: float = OPERATION_WAIT_TIME) -> None:
        """
        Only work on Windows 8/8.1, if current window is Metro UI.
        waitTime: float.
        """
        if self.ClassName == METRO_WINDOW_CLASS_NAME:
            screenWidth, screenHeight = GetScreenSize()
            # MoveTo(screenWidth // 2, 0, waitTime=0)
            MoveToBySendInput(screenWidth // 2, 0, waitTime=0)
            DragDrop(screenWidth // 2, 0, screenWidth // 2, screenHeight, waitTime=waitTime)
        else:
            Logger.WriteLine('Window is not Metro!', ConsoleColor.Yellow)


ControlConstructors = {
    ControlType.AppBarControl: AppBarControl,
    ControlType.ButtonControl: ButtonControl,
    ControlType.CalendarControl: CalendarControl,
    ControlType.CheckBoxControl: CheckBoxControl,
    ControlType.ComboBoxControl: ComboBoxControl,
    ControlType.CustomControl: CustomControl,
    ControlType.DataGridControl: DataGridControl,
    ControlType.DataItemControl: DataItemControl,
    ControlType.DocumentControl: DocumentControl,
    ControlType.EditControl: EditControl,
    ControlType.GroupControl: GroupControl,
    ControlType.HeaderControl: HeaderControl,
    ControlType.HeaderItemControl: HeaderItemControl,
    ControlType.HyperlinkControl: HyperlinkControl,
    ControlType.ImageControl: ImageControl,
    ControlType.ListControl: ListControl,
    ControlType.ListItemControl: ListItemControl,
    ControlType.MenuBarControl: MenuBarControl,
    ControlType.MenuControl: MenuControl,
    ControlType.MenuItemControl: MenuItemControl,
    ControlType.PaneControl: PaneControl,
    ControlType.ProgressBarControl: ProgressBarControl,
    ControlType.RadioButtonControl: RadioButtonControl,
    ControlType.ScrollBarControl: ScrollBarControl,
    ControlType.SemanticZoomControl: SemanticZoomControl,
    ControlType.SeparatorControl: SeparatorControl,
    ControlType.SliderControl: SliderControl,
    ControlType.SpinnerControl: SpinnerControl,
    ControlType.SplitButtonControl: SplitButtonControl,
    ControlType.StatusBarControl: StatusBarControl,
    ControlType.TabControl: TabControl,
    ControlType.TabItemControl: TabItemControl,
    ControlType.TableControl: TableControl,
    ControlType.TextControl: TextControl,
    ControlType.ThumbControl: ThumbControl,
    ControlType.TitleBarControl: TitleBarControl,
    ControlType.ToolBarControl: ToolBarControl,
    ControlType.ToolTipControl: ToolTipControl,
    ControlType.TreeControl: TreeControl,
    ControlType.TreeItemControl: TreeItemControl,
    ControlType.WindowControl: WindowControl,
}


class UIAutomationInitializerInThread:
    def __init__(self, debug: bool = False):
        self.debug = debug
        InitializeUIAutomationInCurrentThread()
        self.inited = True
        if self.debug:
            th = threading.currentThread()
            print('\ncall InitializeUIAutomationInCurrentThread in {}, inited {}'.format(th, self.inited))

    def __del__(self):
        self.Uninitialize()

    def __enter__(self):
        return self

    def __exit__(self, exceptionType, exceptionValue, exceptionTraceback):
        self.Uninitialize()

    def Uninitialize(self):
        if self.inited:
            UninitializeUIAutomationInCurrentThread()
            self.inited = False
            if self.debug:
                th = threading.currentThread()
                print('\ncall UninitializeUIAutomationInCurrentThread in {}'.format(th))


def InitializeUIAutomationInCurrentThread() -> None:
    """
    Initialize UIAutomation in a new thread.
    If you want to use functionalities related to Controls and Patterns in a new thread.
    You must call this function first in the new thread.
    But you can't use use a Control or a Pattern created in a different thread.
    So you can't create a Control or a Pattern in main thread and then pass it to a new thread and use it.
    """
    comtypes.CoInitializeEx()


def UninitializeUIAutomationInCurrentThread() -> None:
    """
    Uninitialize UIAutomation in a new thread after calling InitializeUIAutomationInCurrentThread.
    You must call this function when the new thread exits if you have called InitializeUIAutomationInCurrentThread in the same thread.
    """
    comtypes.CoUninitialize()


def SetGlobalSearchTimeout(seconds: float) -> None:
    """
    seconds: float.
    To make this available, you need explicitly import winuia:
        from winuia import winuia as auto
        auto.SetGlobalSearchTimeout(10)
    """
    global TIME_OUT_SECOND
    TIME_OUT_SECOND = seconds


def WaitForExist(control: Control, timeout: float) -> bool:
    """
    Check if control exists in timeout seconds.
    control: `Control` or its subclass.
    timeout: float.
    Return bool.
    """
    return control.Exists(timeout, 1)


def WaitUntilExists(control: Control, timeout: float = TIME_OUT_SECOND, interval: float = SEARCH_INTERVAL) -> bool:
    """
    Check if control exists in timeout seconds.
    control: `Control` or its subclass.
    timeout: float.
    interval: float.
    Return bool.
    """
    return control.WaitUntilExists(timeout, interval)


def WaitForDisappear(control: Control, timeout: float) -> bool:
    """
    Check if control disappears in timeout seconds.
    control: `Control` or its subclass.
    timeout: float.
    Return bool.
    """
    return control.Disappears(timeout, 1)


def WaitUntilDisappear(control: Control, timeout: float = TIME_OUT_SECOND, interval: float = SEARCH_INTERVAL) -> bool:
    """
    Check if control disappears in timeout seconds.
    control: `Control` or its subclass.
    timeout: float.
    interval: float.
    Return bool.
    """
    return control.WaitUntilDisappear(timeout, interval)


def WalkTree(top, getChildren: Optional[Callable[[TreeNode], List[TreeNode]]] = None,
             getFirstChild: Optional[Callable[[TreeNode], TreeNode]] = None, getNextSibling: Optional[Callable[[TreeNode], TreeNode]] = None,
             yieldCondition: Optional[Callable[[TreeNode, int], bool]] = None, includeTop: bool = False, maxDepth: int = 0xFFFFFFFF):
    """
    Walk a tree not using recursive algorithm.
    top: a tree node.
    getChildren: Callable[[TreeNode], List[TreeNode]], function(treeNode: TreeNode) -> List[TreeNode].
    getNextSibling: Callable[[TreeNode], TreeNode], function(treeNode: TreeNode) -> TreeNode.
    getNextSibling: Callable[[TreeNode], TreeNode], function(treeNode: TreeNode) -> TreeNode.
    yieldCondition: Callable[[TreeNode, int], bool], function(treeNode: TreeNode, depth: int) -> bool.
    includeTop: bool, if True yield top first.
    maxDepth: int, enum depth.

    If getChildren is valid, ignore getFirstChild and getNextSibling,
        yield 3 items tuple: (treeNode, depth, remain children count in current depth).
    If getChildren is not valid, using getFirstChild and getNextSibling,
        yield 2 items tuple: (treeNode, depth).
    If yieldCondition is not None, only yield tree nodes that yieldCondition(treeNode: TreeNode, depth: int)->bool returns True.

    For example:
    def GetDirChildren(dir_):
        if os.path.isdir(dir_):
            return [os.path.join(dir_, it) for it in os.listdir(dir_)]
    for it, depth, leftCount in WalkTree('D:\\', getChildren= GetDirChildren):
        print(it, depth, leftCount)
    """
    if maxDepth <= 0:
        return
    depth = 0
    if getChildren:
        if includeTop:
            if not yieldCondition or yieldCondition(top, 0):
                yield top, 0, 0
        children = getChildren(top)
        childList = [children]
        while depth >= 0:  # or while childList:
            lastItems = childList[-1]
            if lastItems:
                if not yieldCondition or yieldCondition(lastItems[0], depth + 1):
                    yield lastItems[0], depth + 1, len(lastItems) - 1
                if depth + 1 < maxDepth:
                    children = getChildren(lastItems[0])
                    if children:
                        depth += 1
                        childList.append(children)
                del lastItems[0]
            else:
                del childList[depth]
                depth -= 1
    elif getFirstChild and getNextSibling:
        if includeTop:
            if not yieldCondition or yieldCondition(top, 0):
                yield top, 0
        child = getFirstChild(top)
        childList = [child]
        while depth >= 0:  # or while childList:
            lastItem = childList[-1]
            if lastItem:
                if not yieldCondition or yieldCondition(lastItem, depth + 1):
                    yield lastItem, depth + 1
                child = getNextSibling(lastItem)
                childList[depth] = child
                if depth + 1 < maxDepth:
                    child = getFirstChild(lastItem)
                    if child:
                        depth += 1
                        childList.append(child)
            else:
                del childList[depth]
                depth -= 1


def GetRootControl() -> PaneControl:
    """
    Get root control, the Desktop window.
    Return `PaneControl`.
    """
    control = Control.CreateControlFromElement(_AutomationClient.instance().IUIAutomation.GetRootElement())
    if isinstance(control, PaneControl):
        return control

    if control is None:
        raise AssertionError('Expected valid root element')
    raise AssertionError('Expected root element to be a PaneControl. Found: %s (%s)' % (type(control), control))


def GetTopLevelWindowHandles(visibleOnly: bool = True,
                             includeOwned: bool = True) -> List[int]:
    """
    Enumerate desktop top-level native window handles through Win32 EnumWindows.

    This avoids walking the UI Automation Desktop tree. Set includeOwned=False
    to omit owned top-level windows such as popup windows and modal dialogs.
    """
    handles = []

    def enumWindowCallback(hwnd, lparam):
        handle = int(hwnd)
        if not _user32.IsWindow(handle):
            return True
        if visibleOnly and not _user32.IsWindowVisible(handle):
            return True
        if not includeOwned and _user32.GetWindow(handle, _GW_OWNER):
            return True
        handles.append(handle)
        return True

    callback = _EnumWindowsProc(enumWindowCallback)
    _user32.EnumWindows(callback, 0)
    return handles


def GetAllTopLevelWindowInfos(visibleOnly: bool = True,
                           includeOwned: bool = True) -> List[Dict[str, Any]]:
    """
    Return native metadata for desktop top-level windows enumerated with Win32.

    Each item contains ``hwnd``, ``title``, ``className``, ``processId``, and
    ``visible``. This function does not require a UI Automation provider.
    """
    infos = []
    for handle in GetTopLevelWindowHandles(visibleOnly, includeOwned):
        infos.append({
            'hwnd': handle,
            'title': GetWindowText(handle),
            'className': GetWindowClassName(handle),
            'processId': GetWindowProcessId(handle),
            'visible': IsWindowVisible(handle),
        })
    return infos


def GetTopLevelControls(visibleOnly: bool = True, includeOwned: bool = True,
                        ignoreExceptions: bool = True) -> List[Control]:
    """
    Return UI Automation controls for top-level Win32 windows.

    The handles are enumerated with EnumWindows before each one is converted
    with ControlFromHandle, avoiding UIA sibling traversal from the Desktop.
    """
    controls = []
    for handle in GetTopLevelWindowHandles(visibleOnly, includeOwned):
        try:
            control = ControlFromHandle(handle)
        except Exception:
            if not ignoreExceptions:
                raise
            continue
        if control is not None:
            controls.append(control)
    return controls


def GetHiddenTopLevelWindowControls(search_title="", process_id=None):
    """
    极速获取所有隐藏的顶层窗口 Control 对象 (封装给 winuia-auto 使用)

    :param search_title: 按照窗口标题模糊匹配 (可选)
    :param process_id: 仅获取指定 PID 的隐藏窗口 (可选)
    :return: 包含 winuia.WindowControl 对象的列表
    """
    hidden_hwnds = []

    def enum_windows_proc(hwnd, lparam):
        # 1. 过滤：只保留“不可见”的窗口
        if not _user32.IsWindowVisible(hwnd):
            # 如果指定了 PID，进行 PID 校验
            if process_id is not None:
                pid = ctypes.wintypes.DWORD()
                _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value != process_id:
                    return True

            # 校验窗口是否有标题（排除掉系统无意义的纯后台 0 字节 HWND）
            length = _user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                title_buffer = ctypes.create_unicode_buffer(length + 1)
                _user32.GetWindowTextW(hwnd, title_buffer, length + 1)
                title = title_buffer.value
                if title in ['Default IME', 'MSCTFIME UI']:
                    return True
                # 如果传入了 title 参数，做模糊匹配
                if not search_title or search_title.lower() in title.lower():
                    hidden_hwnds.append((hwnd, title))

        return True  # 继续枚举下一个窗口

    # 执行底层 EnumWindows 枚举
    _user32.EnumWindows(_EnumWindowsProc(enum_windows_proc), 0)

    # 2. 将拿到隐藏 HWND 批量封装成 winuia 的 WindowControl 对象
    hidden_controls = []
    for hwnd, title in hidden_hwnds:
        try:
            # 利用 ControlFromHandle 实现从 HWND 到 winuia 对象的零开销无缝转换
            ctrl = ControlFromHandle(hwnd)
            if ctrl:
                hidden_controls.append(ctrl)
        except Exception:
            continue
    return hidden_controls


def GetTopLevelWindowControlByClassAndTitle(search_title="", class_name=None, process_id=None):
    """
    根据 ClassName 和 Title 快速匹配并连接窗口对象 (基于 Win32 API 原生枚举，性能高于全树搜索)

    :param search_title: 窗口标题关键字 (模糊匹配，不区分大小写)
    :param class_name: 窗口类名 (精确匹配，不传则不限制)
    :param process_id: 指定进程 PID (可选)
    :return: 匹配到的第一个 WindowControl 对象，未找到则返回 None
    """
    matched_hwnd = None

    def enum_window_callback(hwnd, _):
        nonlocal matched_hwnd

        # 如果指定了 PID，进行 PID 校验
        if process_id is not None:
            pid = ctypes.wintypes.DWORD()
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value != process_id:
                return True

        # 校验 ClassName
        if class_name:
            class_buffer = ctypes.create_unicode_buffer(256)
            _user32.GetClassNameW(hwnd, class_buffer, 256)
            if class_buffer.value != class_name:
                return True

        # 校验 Title
        if search_title:
            length = _user32.GetWindowTextLengthW(hwnd)
            if length == 0:
                return True
            title_buffer = ctypes.create_unicode_buffer(length + 1)
            _user32.GetWindowTextW(hwnd, title_buffer, length + 1)
            if search_title.lower() not in title_buffer.value.lower():
                return True

        matched_hwnd = hwnd
        return False  # 找到第一个匹配项，直接终止枚举

    cb_enum = _EnumWindowsProc(enum_window_callback)
    _user32.EnumWindows(cb_enum, 0)

    if matched_hwnd:
        try:
            return ControlFromHandle(matched_hwnd)
        except Exception:
            return None
    return None


def GetTopLevelWindowControls():
    # 1. 获取桌面根控件（即所有顶级窗口的父控件）
    root = GetRootControl()
    # 2. 获取所有顶级窗口（直接子控件）
    top_windows = root.GetChildren()
    print(f"共找到 {len(top_windows)} 个顶级窗口：")
    # 3. 遍历并打印每个窗口的信息
    for i, window in enumerate(top_windows):
        try:
            print(f"【窗口 {i + 1}】")
            print(f'  window: {window}')
            print(f"  窗口标题: {window.Name}")
            print(f"  类名: {window.ClassName}")
            print(f"  句柄: {window.NativeWindowHandle}")
            print(f"  控件类型: {window.ControlType}")
            print(f"  是否可见: {window.Exists()}")
            print("-" * 50)
        except Exception as e:
            print(f"读取窗口失败: {e}")
    return top_windows


def GetFocusedControl() -> Optional[Control]:
    """Return `Control` subclass."""
    return Control.CreateControlFromElement(_AutomationClient.instance().IUIAutomation.GetFocusedElement())


def GetForegroundControl() -> Control:
    """Return `Control` subclass."""
    return ControlFromHandle(GetForegroundWindow())
    # another implement
    #focusedControl = GetFocusedControl()
    #parentControl = focusedControl
    #controlList = []
    # while parentControl:
        #controlList.insert(0, parentControl)
        #parentControl = parentControl.GetParentControl()
    # if len(controlList) == 1:
        #parentControl = controlList[0]
    # else:
        #parentControl = controlList[1]
    # return parentControl


def GetConsoleWindow() -> Optional[WindowControl]:
    """Return `WindowControl` or None, a console window that runs python."""
    consoleWindow = ControlFromHandle(ctypes.windll.kernel32.GetConsoleWindow())
    if consoleWindow and consoleWindow.ClassName == 'PseudoConsoleWindow':
        # Windows Terminal
        consoleWindow = consoleWindow.GetParentControl()
    return consoleWindow


def ControlFromPointDeep(x, y, root, max_depth=30):
    """
    从指定 UIA 根节点递归查找鼠标坐标对应的最深层控件。
    """
    matches = []
    def contains(rect, x, y):
        try:
            return rect.left <= x < rect.right and rect.top <= y < rect.bottom
        except AttributeError:
            try:
                left, top, right, bottom = rect
                return left <= x < right and top <= y < bottom
            except Exception:
                return False

    def walk(control, depth=0):
        if control is None or depth > max_depth:
            return
        try:
            rect = control.BoundingRectangle
            if not contains(rect, x, y):
                return

            matches.append((depth, control))
        except Exception:
            return

        try:
            children = control.GetChildren()
        except Exception:
            return

        for child in children:
            walk(child, depth + 1)

    walk(root)
    if not matches:
        return None
    # 优先选择树层级最深的控件
    return max(matches, key=lambda item: item[0])[1]


def ControlFromPoint(x: int, y: int) -> Optional[Control]:
    point = ctypes.wintypes.POINT(int(x), int(y))
    try:
        automation = _AutomationClient.instance().IUIAutomation
        element = automation.ElementFromPoint(point)
        if element is None:
            return None
        return Control.CreateControlFromElement(element)
    except Exception as exc:
        error_code = getattr(exc, "hresult", None)
        if error_code == -2147024891:
            import logging
            logging.warning("UIA access denied at (%s, %s). Target window may restrict UIA access.", x, y)
            return None
        logging.exception("ControlFromPoint failed at (%s, %s)", x, y)
        return None


def ControlFromCursor() -> Optional[Control]:
    """
    Call ControlFromPoint with current cursor point.
    Return `Control` subclass.
    """
    x, y = GetCursorPos()
    return ControlFromPoint(x, y)


def ControlFromHandle(handle: int) -> Optional[Control]:
    """
    Call IUIAutomation.ElementFromHandle with a native handle.
    handle: int, a native window handle.
    Return `Control` subclass or None.
    """
    if handle:
        return Control.CreateControlFromElement(_AutomationClient.instance().IUIAutomation.ElementFromHandle(handle))
    return None


def GetSystemDpiScale() -> float:
    """Return the system DPI scale relative to 96 DPI."""
    try:
        getDpiForSystem = ctypes.windll.user32.GetDpiForSystem
        getDpiForSystem.restype = ctypes.wintypes.UINT
        dpi = getDpiForSystem()
        return dpi / 96.0 if dpi else 1.0
    except Exception:
        return 1.0


def _BuildTemplateScales(scaleFactor: float, maxScaleDiff: float,
                         scaleStep: float) -> List[float]:
    if scaleFactor <= 0:
        raise ValueError("scaleFactor must be greater than 0.")
    if maxScaleDiff < 0:
        raise ValueError("maxScaleDiff must be greater than or equal to 0.")
    if scaleStep <= 0:
        raise ValueError("scaleStep must be greater than 0.")

    minimum = max(scaleStep, scaleFactor - maxScaleDiff)
    maximum = scaleFactor + maxScaleDiff
    count = int((maximum - minimum) / scaleStep)
    scales = [minimum + index * scaleStep for index in range(count + 1)]
    if not scales or scales[-1] < maximum - 1e-9:
        scales.append(maximum)
    scales.append(1.0)  # A template captured on this machine normally needs no scaling.
    return sorted({round(scale, 6) for scale in scales if scale > 0})


def _FindTemplateInImages(screenImage: Any, templateImage: Any, confidence: float,
                          grayscale: bool, scales: Sequence[float]) -> Optional[Tuple[int, int, int, int, float, float]]:
    """Match an OpenCV image at multiple scales and return the best location."""
    try:
        import cv2
    except ImportError as ex:
        raise ImportError("Image matching requires dependency 'opencv-python'. Reinstall winuia-auto.") from ex

    if not 0 <= confidence <= 1:
        raise ValueError("confidence must be between 0 and 1.")
    if screenImage is None or templateImage is None or not scales:
        return None
    if grayscale:
        if len(screenImage.shape) == 3:
            conversion = cv2.COLOR_BGRA2GRAY if screenImage.shape[2] == 4 else cv2.COLOR_BGR2GRAY
            screenImage = cv2.cvtColor(screenImage, conversion)
        if len(templateImage.shape) == 3:
            conversion = cv2.COLOR_BGRA2GRAY if templateImage.shape[2] == 4 else cv2.COLOR_BGR2GRAY
            templateImage = cv2.cvtColor(templateImage, conversion)
    elif len(screenImage.shape) == 3 and len(templateImage.shape) == 3:
        # matchTemplate requires both images to have the same number of channels.
        if screenImage.shape[2] != templateImage.shape[2]:
            if screenImage.shape[2] == 4:
                screenImage = cv2.cvtColor(screenImage, cv2.COLOR_BGRA2BGR)
            if templateImage.shape[2] == 4:
                templateImage = cv2.cvtColor(templateImage, cv2.COLOR_BGRA2BGR)

    screenHeight, screenWidth = screenImage.shape[:2]
    originalHeight, originalWidth = templateImage.shape[:2]
    bestMatch = None
    bestValue = -1.0
    for scale in scales:
        width = max(1, int(round(originalWidth * scale)))
        height = max(1, int(round(originalHeight * scale)))
        if width > screenWidth or height > screenHeight:
            continue
        if width == originalWidth and height == originalHeight:
            resizedTemplate = templateImage
        else:
            interpolation = cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
            resizedTemplate = cv2.resize(templateImage, (width, height), interpolation=interpolation)
        try:
            result = cv2.matchTemplate(screenImage, resizedTemplate, cv2.TM_CCOEFF_NORMED)
            _, maxValue, _, maxLocation = cv2.minMaxLoc(result)
        except cv2.error:
            continue
        if maxValue > bestValue:
            bestValue = float(maxValue)
            bestMatch = (maxLocation[0], maxLocation[1], width, height, bestValue, float(scale))
    if bestMatch and bestValue >= confidence:
        return bestMatch
    return None


ImageSource = Union[str, bytes, bytearray]


def _BitmapFromImageSource(imageSource: ImageSource) -> Optional[Bitmap]:
    if isinstance(imageSource, str):
        if not os.path.isfile(imageSource):
            return None
        return Bitmap.FromFile(imageSource)
    if isinstance(imageSource, (bytes, bytearray)):
        return Bitmap.FromBytes(imageSource)
    raise TypeError('imageSource must be a file path, bytes, or bytearray.')


def FindImageOnScreen(imagePath: ImageSource, confidence: float = 0.9,
                      region: Optional[Tuple[int, int, int, int]] = None,
                      grayscale: bool = True, multiScale: bool = False,
                      maxScaleDiff: float = 0.3, scaleStep: float = 0.05,
                      scaleFactor: Optional[float] = None) -> Optional[Tuple[int, int, int, int, float]]:
    """
    Locate an image template on screen using OpenCV if it is installed.
    imagePath: str | bytes | bytearray, template image path or encoded image bytes.
    confidence: float, minimum normalized match score.
    region: Optional tuple(left, top, width, height) in screen coordinates.
    grayscale: bool, match in grayscale for speed and tolerance.
    multiScale: bool, search templates at multiple sizes for DPI/resolution tolerance.
    maxScaleDiff: float, absolute scale range around scaleFactor.
    scaleStep: float, scale increment used by multi-scale matching.
    scaleFactor: Optional float, scale range center. Defaults to the system DPI scale.
    Return Optional tuple(left, top, width, height, score) in screen coordinates.
    """
    try:
        import cv2
    except ImportError as ex:
        raise ImportError("FindImageOnScreen requires dependency 'opencv-python'. Reinstall winuia-auto.") from ex
    if region and (region[2] <= 0 or region[3] <= 0):
        raise ValueError("region width and height must be greater than 0.")
    root = GetRootControl()
    rootRect = root.BoundingRectangle
    if region:
        left, top, width, height = region
        screenBitmap = root.ToBitmap(left - rootRect.left, top - rootRect.top, width, height)
        offsetX, offsetY = left, top
    else:
        screenBitmap = root.ToBitmap()
        offsetX, offsetY = rootRect.left, rootRect.top
    templateBitmap = _BitmapFromImageSource(imagePath)
    if not screenBitmap or not templateBitmap:
        return None
    with screenBitmap, templateBitmap:
        screenImage = screenBitmap.ToNDArray()
        templateImage = templateBitmap.ToNDArray()
        if multiScale:
            scaleCenter = GetSystemDpiScale() if scaleFactor is None else scaleFactor
            scales = _BuildTemplateScales(scaleCenter, maxScaleDiff, scaleStep)
        else:
            scales = (1.0,)
        match = _FindTemplateInImages(screenImage, templateImage, confidence, grayscale, scales)
        if not match:
            return None
        left, top, width, height, score, _scale = match
        return offsetX + left, offsetY + top, width, height, score


def WaitImageAppear(imagePath: ImageSource, timeout: float = TIME_OUT_SECOND, interval: float = SEARCH_INTERVAL,
                    confidence: float = 0.9, region: Optional[Tuple[int, int, int, int]] = None,
                    grayscale: bool = True, multiScale: bool = False,
                    maxScaleDiff: float = 0.3, scaleStep: float = 0.05,
                    scaleFactor: Optional[float] = None) -> Optional[Tuple[int, int, int, int, float]]:
    """
    Wait until an image template appears on screen.
    imagePath: str | bytes | bytearray, template image path or encoded image bytes.
    Return Optional tuple(left, top, width, height, score).
    """
    startTime = ProcessTime()
    while True:
        match = FindImageOnScreen(imagePath, confidence, region, grayscale, multiScale,
                                  maxScaleDiff, scaleStep, scaleFactor)
        if match:
            return match
        remain = startTime + timeout - ProcessTime()
        if remain <= 0:
            return None
        time.sleep(min(remain, interval))


def ClickImage(imagePath: ImageSource, timeout: float = TIME_OUT_SECOND, confidence: float = 0.9,
    region: Optional[Tuple[int, int, int, int]] = None, grayscale: bool = True, waitTime: float = OPERATION_WAIT_TIME,
    multiScale: bool = False,  maxScaleDiff: float = 0.3, scaleStep: float = 0.05, scaleFactor: Optional[float] = None,
    humanLike: Optional[bool] = None,
     curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
    duration: Optional[float] = None, durationRange: Optional[Tuple[float, float]] = None,
     jitter: Optional[int] = None) -> bool:
    """
    等待模板图像出现并点击中心（支持 humanLike 曲线移动与目标区域内随机落点偏移）。
    """
    match = WaitImageAppear(
        imagePath, timeout, SEARCH_INTERVAL, confidence, region, grayscale,
        multiScale, maxScaleDiff, scaleStep, scaleFactor
    )
    if not match:
        return False
    left, top, width, height, _score = match
    cx = left + width // 2
    cy = top + height // 2
    if _UseHumanLike(humanLike):
        maxJx = max(0, min(HUMAN_MOUSE_POINT_JITTER if jitter is None else jitter, width // 4))
        maxJy = max(0, min(HUMAN_MOUSE_POINT_JITTER if jitter is None else jitter, height // 4))
        cx += random.randint(-maxJx, maxJx)
        cy += random.randint(-maxJy, maxJy)
    Click(
        cx, cy, waitTime=waitTime, humanLike=humanLike,
        curveFunc=curveFunc, duration=duration, durationRange=durationRange
    )
    return True


RAPID_OCR_DEFAULT_PARAMS = {
        # 1. 保持 736 分辨率，防粘连
        "Det.limit_side_len": 736,
        "Det.limit_type": "max",

        # 2. 关键！控制检测框膨胀与阈值，防止高分辨率下字符边缘虚影干扰 Rec 识别
        "Det.unclip_ratio": 1.3,  # 降至 1.1，裁剪出的文字区域更紧凑，不带边缘虚影
        "Det.thresh": 0.3,  # 适当降低二值化阈值
        "Det.box_thresh": 0.5,  # 提高框置信度
        "Det.score_mode": "slow",  # 使用多边形切分，防止矩形框截到旁边像素

        # 3. 关键！开启识别前的边缘填充与平滑预处理（解决“已”变“日”、“下”变“卜”）
        "Global.use_vertical_padding": True,  # 给裁切出来的文字块加上边缘 padding，防止文字贴边导致的识别错误
        "Global.min_height": 20,
        "Global.text_score": 0.5,
        "Global.use_cls": False,
        'Global.log_level': 'warning' # 日志等级
    }


def CreateRapidOCR(params: Optional[Dict[str, Any]] = None):
    """
    创建使用 ONNXRuntime 默认配置的 RapidOCR 实例。

    params 会与 RAPID_OCR_DEFAULT_PARAMS 合并后传给 RapidOCR(params=...)。
    不传 engine_type 时使用 RapidOCR 配置文件中默认的 ONNXRuntime 枚举值。
    """
    try:
        from rapidocr import RapidOCR
    except ImportError as ex:
        raise ImportError(
            "OCR helpers require 'rapidocr' and 'onnxruntime'. "
            "Install them with: pip install \"winuia-auto[ocr]\""
        ) from ex
    mergedParams = dict(RAPID_OCR_DEFAULT_PARAMS)
    mergedParams.update(params or {})
    return RapidOCR(params=mergedParams)


def RapidOCR_img(imagePath: Any, params: Optional[Dict[str, Any]] = None, ocr: Any = None,  **callArgs: Any
) -> List[Dict[str, Any]]:
    """
    使用 RapidOCR 识别图片，返回 result_json。

    :param imagePath: 图片路径、图片 bytes 或 numpy.ndarray。
    :param params: 传给 RapidOCR(params=...) 的初始化参数，会覆盖默认参数。
        常用参数：
        - Global.text_score：文字置信度阈值，默认 0.5。
        - Global.use_det / Global.use_cls / Global.use_rec：是否启用检测、方向分类、识别。
        - Global.return_word_box / Global.return_single_char_box：是否返回词级或单字符坐标。
        - Global.log_level：日志级别，例如 warning、error。
        - Global.model_root_dir：模型下载和缓存目录。
        - EngineConfig.onnxruntime.*：ONNXRuntime 线程、CUDA、DirectML 等运行参数。
        - Det.* / Cls.* / Rec.*：检测、方向分类、识别模型及其 engine_type、lang_type、
          model_type、ocr_version、model_path、model_dir 等参数。
    :param ocr: 已创建的 RapidOCR 实例；提供后忽略 params，可用于复用模型。
    :param callArgs: 传给 ocr(imagePath, **callArgs) 的识别参数。
        支持 use_det、use_cls、use_rec、return_word_box、return_single_char_box、
        text_score、box_thresh、unclip_ratio。
    :return: RapidOCR 的 JSON 结果列表；没有识别结果时返回 []。

    result_json 示例：
    [
        {
            "box": [[10, 20], [120, 20], [120, 50], [10, 50]],
            "txt": "确定",
            "score": 0.998,
        },
    ]
    """
    # 自定义 OCR 实例继续走原来的执行方式
    if ocr:
        result = ocr(imagePath, **callArgs)
        if not hasattr(result, 'to_json'):
            raise TypeError('RapidOCR result does not provide to_json().')
        return result.to_json() or []

    # 图片路径在配置了 Worker 时走独立进程
    if (isinstance(imagePath, (str, os.PathLike)) and os.environ.get("WINUIA_OCR_BACKEND", "").lower() == "subprocess"):
        print("[OCR] 准备调用 Worker", flush=True)
        print(f"[OCR] 图片路径: {imagePath}", flush=True)
        from .ocr_worker import get_ocr_worker
        print("[OCR] 获取 Worker 实例", flush=True)
        worker = get_ocr_worker()
        print("[OCR] 开始发送识别请求", flush=True)
        result = worker.recognize(image_path=imagePath, params=params, call_args=callArgs)
        print(f"[OCR] Worker 返回，结果数量: {len(result)}", flush=True)
        return result

    # 未启用 Worker 时，保留原有进程内执行方式
    ocr = CreateRapidOCR(params)
    result = ocr(imagePath, **callArgs)
    if not hasattr(result, 'to_json'):
        raise TypeError('RapidOCR result does not provide to_json().')
    return result.to_json() or []


def _OCRResultItems(result: Any) -> List[Dict[str, Any]]:
    if result is None:
        return []
    if isinstance(result, dict):
        return [result.get('res', result)]
    if isinstance(result, (list, tuple)):
        items = []
        for item in result:
            items.extend(_OCRResultItems(item))
        return items
    if hasattr(result, 'json'):
        try:
            data = result.json() if callable(result.json) else result.json
            return _OCRResultItems(data)
        except Exception:
            pass
    if hasattr(result, 'res'):
        try:
            return _OCRResultItems({'res': result.res})
        except Exception:
            pass
    return []


def _OCRSequence(item: Dict[str, Any], *names: str) -> Any:
    for name in names:
        if name in item:
            value = item.get(name)
            if value is not None:
                return value
    return []


def _OCRLen(value: Any) -> int:
    try:
        return len(value)
    except Exception:
        return 0


def _OCRToList(value: Any) -> Any:
    if hasattr(value, 'tolist'):
        try:
            return value.tolist()
        except Exception:
            pass
    return value


def _OCRBoxFromPoly(poly: Any) -> Optional[List[int]]:
    if poly is None or _OCRLen(poly) == 0:
        return None
    try:
        poly = _OCRToList(poly)
        xs = [int(point[0]) for point in poly]
        ys = [int(point[1]) for point in poly]
        return [min(xs), min(ys), max(xs), max(ys)]
    except Exception:
        return None


def _TextMatches(text: str, target: Optional[str], exact: bool = False,
                 regex: bool = False, ignoreCase: bool = False) -> bool:
    if target is None:
        return True
    source = text or ''
    pattern = target or ''
    if ignoreCase:
        source = source.lower()
        pattern = pattern.lower()
    if regex:
        flags = re.IGNORECASE if ignoreCase else 0
        return re.search(target, text or '', flags) is not None
    return source == pattern if exact else pattern in source


_DEFAULT_OCR_FUZZY_CONFUSIONS = {
    '巳': '已',
    '己': '已',
}


def _NormalizeOCRFuzzyText(text: str, ignoreCase: bool,
                           fuzzyConfusions: Optional[Dict[str, str]]) -> str:
    source = unicodedata.normalize('NFKC', text or '')
    if ignoreCase:
        source = source.casefold()
    confusions = dict(_DEFAULT_OCR_FUZZY_CONFUSIONS)
    if fuzzyConfusions:
        confusions.update(fuzzyConfusions)
    return ''.join(confusions.get(char, char) for char in source)


def _FuzzyTextScore(text: str, target: Optional[str], exact: bool,
                    ignoreCase: bool,
                    fuzzyConfusions: Optional[Dict[str, str]]) -> float:
    if target is None:
        return 1.0
    try:
        from rapidfuzz import fuzz
    except ImportError as error:
        raise ImportError(
            "Fuzzy OCR matching requires 'rapidfuzz'. "
            "Install it with 'pip install winuia-auto[ocr]'."
        ) from error
    source = _NormalizeOCRFuzzyText(text, ignoreCase, fuzzyConfusions)
    pattern = _NormalizeOCRFuzzyText(target, ignoreCase, fuzzyConfusions)
    scorer = fuzz.ratio if exact else fuzz.partial_ratio
    return scorer(source, pattern) / 100.0


def _OCRTextMatch(recText: str, score: float, box: List[int], poly: Any,
                  offset: Tuple[int, int]) -> Dict[str, Any]:
    left, top, right, bottom = box
    centerX = (left + right) // 2
    centerY = (top + bottom) // 2
    offsetX, offsetY = offset
    return {
        'text': recText,
        'score': score,
        # 截图内部坐标
        'box': [left, top, right, bottom],
        'poly': poly,
        'center': (centerX, centerY),
        # Windows 桌面绝对坐标
        'screen_box': [left + offsetX, top + offsetY, right + offsetX, bottom + offsetY],
        'screen_center': (centerX + offsetX, centerY + offsetY),
    }


def _NormalizeOCRResult(result: Any, text: Optional[str] = None, exact: bool = False,
                        regex: bool = False, ignoreCase: bool = False,
                        minScore: float = 0.0,
                        fuzzy: bool = False, fuzzyThreshold: float = 0.8,
                        fuzzyConfusions: Optional[Dict[str, str]] = None,
                        offset: Tuple[int, int] = (0, 0)) -> List[Dict[str, Any]]:
    if fuzzy and not 0.0 <= fuzzyThreshold <= 1.0:
        raise ValueError('fuzzyThreshold must be between 0 and 1.')
    matches = []
    fuzzyMatches = []
    for item in _OCRResultItems(result):
        if isinstance(item, dict) and 'box' in item and 'txt' in item:
            recText = str(item.get('txt') or '')
            try:
                score = float(item.get('score', 0.0))
            except (TypeError, ValueError):
                score = 0.0
            if score < minScore:
                continue
            poly = _OCRToList(item.get('box'))
            box = _OCRBoxFromPoly(poly)
            if box is None:
                continue
            match = _OCRTextMatch(recText, score, box, poly, offset)
            if _TextMatches(recText, text, exact, regex, ignoreCase):
                matches.append(match)
            elif fuzzy and not regex:
                fuzzyScore = _FuzzyTextScore(recText, text, exact, ignoreCase, fuzzyConfusions)
                if fuzzyScore >= fuzzyThreshold:
                    match['fuzzy_score'] = fuzzyScore
                    fuzzyMatches.append(match)
            continue
        recTexts = _OCRSequence(item, 'rec_texts')
        recScores = _OCRSequence(item, 'rec_scores')
        recBoxes = _OCRSequence(item, 'rec_boxes')
        recPolys = _OCRSequence(item, 'rec_polys', 'dt_polys')
        for index, recText in enumerate(recTexts):
            score = float(recScores[index]) if index < _OCRLen(recScores) else 0.0
            if score < minScore:
                continue
            box = _OCRToList(recBoxes[index]) if index < _OCRLen(recBoxes) else None
            poly = _OCRToList(recPolys[index]) if index < _OCRLen(recPolys) else None
            if box is None:
                box = _OCRBoxFromPoly(poly)
            if box is None or _OCRLen(box) == 0:
                continue
            left, top, right, bottom = [int(v) for v in box]
            match = _OCRTextMatch(recText, score, [left, top, right, bottom], poly, offset)
            if _TextMatches(recText, text, exact, regex, ignoreCase):
                matches.append(match)
            elif fuzzy and not regex:
                fuzzyScore = _FuzzyTextScore(recText, text, exact, ignoreCase, fuzzyConfusions)
                if fuzzyScore >= fuzzyThreshold:
                    match['fuzzy_score'] = fuzzyScore
                    fuzzyMatches.append(match)
    return matches or sorted(fuzzyMatches, key=lambda match: match['fuzzy_score'], reverse=True)


def OCRImageTextPositions(imagePath: str, text: Optional[str] = None, exact: bool = False,
                          regex: bool = False, ignoreCase: bool = False,
                          minScore: float = 0.0, offset: Tuple[int, int] = (0, 0),
                          ocr: Any = None, ocrArgs: Optional[Dict[str, Any]] = None,
                          predictArgs: Optional[Dict[str, Any]] = None,
                          fuzzy: bool = False, fuzzyThreshold: float = 0.8,
                          fuzzyConfusions: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """
    Locate OCR text positions in an image file with RapidOCR.
    ocrArgs are passed as RapidOCR(params=...), predictArgs are passed to
    RapidOCR_img() as runtime recognition parameters.

    When fuzzy is True, fuzzy matching is used only when no strict text
    match is found. fuzzyThreshold must be between 0 and 1. fuzzyConfusions
    extends the built-in OCR confusion map; fuzzy matching is not applied to
    regular expressions.
    Return a list of dicts containing text, score, box, center, screen_box and screen_center.
    """
    if not os.path.isfile(imagePath):
        return []
    resultJson = RapidOCR_img(
        imagePath,
        params=ocrArgs,
        ocr=ocr,
        **(predictArgs or {})
    )
    return _NormalizeOCRResult(resultJson, text, exact, regex, ignoreCase, minScore,
                               fuzzy, fuzzyThreshold, fuzzyConfusions, offset)


def OCRBitmapTextPositions(bitmap: Bitmap, text: Optional[str] = None, exact: bool = False,
                           regex: bool = False, ignoreCase: bool = False,
                           minScore: float = 0.0, offset: Tuple[int, int] = (0, 0),
                           ocr: Any = None, ocrArgs: Optional[Dict[str, Any]] = None,
                           predictArgs: Optional[Dict[str, Any]] = None,
                           fuzzy: bool = False, fuzzyThreshold: float = 0.8,
                           fuzzyConfusions: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """
    Locate OCR text positions in a ``Bitmap`` with RapidOCR.

    The bitmap is written to a temporary PNG so this helper follows the same
    RapidOCR image-path behavior as ``OCRImageTextPositions``, including its
    strict-first fuzzy matching behavior.
    """
    if not bitmap:
        return []
    imagePath = None
    try:
        with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as imageFile:
            imagePath = imageFile.name
        if not bitmap.ToFile(imagePath):
            return []
        ocrOptions = {
            'text': text,
            'exact': exact,
            'regex': regex,
            'ignoreCase': ignoreCase,
            'minScore': minScore,
            'offset': offset,
            'ocr': ocr,
            'ocrArgs': ocrArgs,
            'predictArgs': predictArgs,
        }
        if fuzzy or fuzzyThreshold != 0.8 or fuzzyConfusions is not None:
            ocrOptions.update(
                fuzzy=fuzzy,
                fuzzyThreshold=fuzzyThreshold,
                fuzzyConfusions=fuzzyConfusions,
            )
        return OCRImageTextPositions(imagePath, **ocrOptions)
    finally:
        if imagePath:
            try:
                os.remove(imagePath)
            except OSError:
                pass


def FindTextByOCR(target: Union[Control, str], text: str, exact: bool = False,
                  regex: bool = False, ignoreCase: bool = False,
                  minScore: float = 0.0, fuzzy: bool = False,
                  fuzzyThreshold: float = 0.8,
                  fuzzyConfusions: Optional[Dict[str, str]] = None,
                  **kwargs) -> Optional[Dict[str, Any]]:
    """
    Return the first OCR text match from a control screenshot or image path.
    See ``OCRImageTextPositions`` for fuzzy matching behavior.
    """
    if isinstance(target, Control):
        return target.FindTextByOCR(text, exact, regex, ignoreCase, minScore,
                                    fuzzy=fuzzy, fuzzyThreshold=fuzzyThreshold,
                                    fuzzyConfusions=fuzzyConfusions, **kwargs)
    matches = OCRImageTextPositions(target, text=text, exact=exact, regex=regex,
                                    ignoreCase=ignoreCase, minScore=minScore,
                                    fuzzy=fuzzy, fuzzyThreshold=fuzzyThreshold,
                                    fuzzyConfusions=fuzzyConfusions, **kwargs)
    return matches[0] if matches else None


def ClickTextByOCR(
    target: Union['Control', str],
    text: str,
    exact: bool = False,
    regex: bool = False,
    ignoreCase: bool = False,
    minScore: float = 0.0,
    index: int = 1,
    waitTime: float = OPERATION_WAIT_TIME,
    safeClick: bool = False,
    fuzzy: bool = False,
    fuzzyThreshold: float = 0.8,
    fuzzyConfusions: Optional[Dict[str, str]] = None,
    humanLike: Optional[bool] = None,
    curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
    duration: Optional[float] = None,
    durationRange: Optional[Tuple[float, float]] = None,
    jitter: Optional[int] = None,
    **kwargs,
) -> bool:
    """
    Click the center of OCR-recognized text from a control screenshot or image path.
    For image paths, pass offset=(screen_left, screen_top) when image coordinates
    need to map back to the screen.
    See ``OCRImageTextPositions`` for fuzzy matching behavior.
    """
    if isinstance(target, Control):
        return target.ClickTextByOCR(
            text, exact, regex, ignoreCase, minScore,
            index, waitTime, safeClick,
            fuzzy=fuzzy, fuzzyThreshold=fuzzyThreshold,
            fuzzyConfusions=fuzzyConfusions,
            humanLike=humanLike, curveFunc=curveFunc,
            duration=duration, durationRange=durationRange, jitter=jitter,
            **kwargs
        )
    matches = OCRImageTextPositions(
        target, text=text, exact=exact, regex=regex,
        ignoreCase=ignoreCase, minScore=minScore,
        fuzzy=fuzzy, fuzzyThreshold=fuzzyThreshold,
        fuzzyConfusions=fuzzyConfusions, **kwargs
    )
    if index <= 0 or index > len(matches):
        return False
    item = matches[index - 1]
    centerX, centerY = item['screen_center']
    if _UseHumanLike(humanLike) and 'screen_box' in item:
        l, t, r, b = item['screen_box']
        maxJx = max(0, min(HUMAN_MOUSE_POINT_JITTER if jitter is None else jitter, (r - l) // 4))
        maxJy = max(0, min(HUMAN_MOUSE_POINT_JITTER if jitter is None else jitter, (b - t) // 4))
        centerX += random.randint(-maxJx, maxJx)
        centerY += random.randint(-maxJy, maxJy)
    if safeClick:
        SafeClick(centerX, centerY, waitTime=waitTime)
    else:
        Click(centerX, centerY, waitTime=waitTime, humanLike=humanLike,
            curveFunc=curveFunc, duration=duration, durationRange=durationRange
        )
    return True


def OCRClickText(
    text: str,
    control: 'Control',
    exact: bool = False,
    regex: bool = False,
    ignoreCase: bool = False,
    minScore: float = 0.0,
    index: int = 1,
    waitTime: float = OPERATION_WAIT_TIME,
    safeClick: bool = False,
    x: int = 0,
    y: int = 0,
    width: int = 0,
    height: int = 0,
    captureCursor: bool = False,
    offscreen: bool = False,
    fullContent: bool = True,
    imagePath: Optional[str] = None,
    keepImage: bool = False,
    ocr: Any = None,
    ocrArgs: Optional[Dict[str, Any]] = None,
    predictArgs: Optional[Dict[str, Any]] = None,
    safeClickArgs: Optional[Dict[str, Any]] = None,
    fuzzy: bool = False,
    fuzzyThreshold: float = 0.8,
    fuzzyConfusions: Optional[Dict[str, str]] = None,
    humanLike: Optional[bool] = None,
    curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
    duration: Optional[float] = None,
    durationRange: Optional[Tuple[float, float]] = None,
    jitter: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """
    One-step OCR text click.

    OCRClickText(text, control) screenshots the control, runs RapidOCR, matches
    text, converts OCR image coordinates to screen coordinates, then clicks the
    matched text center.

    ocrArgs are passed as RapidOCR(params=...), predictArgs are passed to
    RapidOCR_img() as runtime recognition parameters.
    safeClickArgs are passed to SafeClick(...).
    fuzzy matching is used only when no strict non-regex text match is found.

    Return the matched OCR item with click information, or None if no match is found.
    """
    if not isinstance(control, Control):
        raise TypeError('control must be a winuia Control object.')
    matches = control.OCRTextPositions(
        text=text, exact=exact, regex=regex,
        ignoreCase=ignoreCase, minScore=minScore,
        fuzzy=fuzzy, fuzzyThreshold=fuzzyThreshold,
        fuzzyConfusions=fuzzyConfusions,
        x=x, y=y, width=width, height=height,
        captureCursor=captureCursor,
        offscreen=offscreen, fullContent=fullContent,
        imagePath=imagePath, keepImage=keepImage,
        ocr=ocr, ocrArgs=ocrArgs,
        predictArgs=predictArgs
    )
    if index <= 0 or index > len(matches):
        return None
    match = dict(matches[index - 1])
    centerX, centerY = match['screen_center']
    if _UseHumanLike(humanLike) and 'screen_box' in match:
        l, t, r, b = match['screen_box']
        maxJx = max(0, min(HUMAN_MOUSE_POINT_JITTER if jitter is None else jitter, (r - l) // 4))
        maxJy = max(0, min(HUMAN_MOUSE_POINT_JITTER if jitter is None else jitter, (b - t) // 4))
        centerX += random.randint(-maxJx, maxJx)
        centerY += random.randint(-maxJy, maxJy)
    if safeClick:
        clickResult = SafeClick(centerX, centerY, waitTime=waitTime, **(safeClickArgs or {}))
    else:
        Click(
            centerX, centerY, waitTime=waitTime, humanLike=humanLike,
            curveFunc=curveFunc, duration=duration, durationRange=durationRange
        )
        clickResult = False
    match['clicked'] = True
    match['click_result'] = clickResult
    return match


class RobustTemplateMatch:
    """Reusable multi-scale image matcher for DPI and resolution tolerant clicks."""

    def __init__(self, threshold: float = 0.7, maxScaleDiff: float = 0.3,
                 scaleStep: float = 0.05, grayscale: bool = True,
                 scaleFactor: Optional[float] = None):
        if not 0 <= threshold <= 1:
            raise ValueError("threshold must be between 0 and 1.")
        self.threshold = threshold
        self.max_scale_diff = maxScaleDiff
        self.scale_step = scaleStep
        self.grayscale = grayscale
        self.scale_factor = GetSystemDpiScale() if scaleFactor is None else scaleFactor
        _BuildTemplateScales(self.scale_factor, self.max_scale_diff, self.scale_step)
        self.last_match = None

    def find_by_template(self, template_path: ImageSource, threshold: Optional[float] = None,
                         region: Optional[Tuple[int, int, int, int]] = None,
                         max_scale_diff: Optional[float] = None) -> Optional[Tuple[int, int, int, int, float]]:
        """Find a template with multi-scale matching and store the latest result."""
        self.last_match = FindImageOnScreen(
            template_path,
            confidence=self.threshold if threshold is None else threshold,
            region=region,
            grayscale=self.grayscale,
            multiScale=True,
            maxScaleDiff=self.max_scale_diff if max_scale_diff is None else max_scale_diff,
            scaleStep=self.scale_step,
            scaleFactor=self.scale_factor,
        )
        return self.last_match

    FindByTemplate = find_by_template

    def click_by_template(
        self,
        template_path: ImageSource,
        threshold: Optional[float] = None,
        region: Optional[Tuple[int, int, int, int]] = None,
        max_scale_diff: Optional[float] = None,
        timeout: float = 0,
        interval: float = SEARCH_INTERVAL,
        wait_time: float = OPERATION_WAIT_TIME,
        humanLike: Optional[bool] = None,
        curveFunc: Optional[Callable[[int, int, int, int, float], Tuple[float, float]]] = None,
        duration: Optional[float] = None,
        durationRange: Optional[Tuple[float, float]] = None,
        jitter: Optional[int] = None,
    ) -> bool:
        """Find and click the center of a template（支持 humanLike）."""
        confidence = self.threshold if threshold is None else threshold
        scaleDiff = self.max_scale_diff if max_scale_diff is None else max_scale_diff
        if timeout > 0:
            self.last_match = WaitImageAppear(
                template_path, timeout, interval, confidence, region, self.grayscale,
                True, scaleDiff, self.scale_step, self.scale_factor
            )
        else:
            self.last_match = self.find_by_template(template_path, confidence, region, scaleDiff)
        if not self.last_match:
            return False
        left, top, width, height, _score = self.last_match
        cx = left + width // 2
        cy = top + height // 2
        if _UseHumanLike(humanLike):
            maxJx = max(0, min(HUMAN_MOUSE_POINT_JITTER if jitter is None else jitter, width // 4))
            maxJy = max(0, min(HUMAN_MOUSE_POINT_JITTER if jitter is None else jitter, height // 4))
            cx += random.randint(-maxJx, maxJx)
            cy += random.randint(-maxJy, maxJy)
        Click(
            cx, cy, waitTime=wait_time, humanLike=humanLike,
            curveFunc=curveFunc, duration=duration, durationRange=durationRange
        )
        return True

    ClickByTemplate = click_by_template


def ControlsAreSame(control1: Control, control2: Control) -> bool:
    """
    control1: `Control` or its subclass.
    control2: `Control` or its subclass.
    Return bool, True if control1 and control2 represent the same control otherwise False.
    """
    return bool(_AutomationClient.instance().IUIAutomation.CompareElements(control1.Element, control2.Element))


def WalkControl(control: Control, includeTop: bool = False, maxDepth: int = 0xFFFFFFFF) -> Generator[Tuple[Control, int], None, None]:
    """
    control: `Control` or its subclass.
    includeTop: bool, if True, yield (control, 0) first.
    maxDepth: int, enum depth.
    Yield 2 items tuple (control: Control, depth: int).
    """
    if includeTop:
        yield control, 0
    if maxDepth <= 0:
        return
    depth = 0
    child = control.GetFirstChildControl()
    controlList = [child]
    while depth >= 0:
        lastControl = controlList[-1]
        if lastControl:
            yield lastControl, depth + 1
            child = lastControl.GetNextSiblingControl()
            controlList[depth] = child
            if depth + 1 < maxDepth:
                child = lastControl.GetFirstChildControl()
                if child:
                    depth += 1
                    controlList.append(child)
        else:
            del controlList[depth]
            depth -= 1


def _GetControlProperty(control: Control, propertyName: str, default: Any = None) -> Any:
    try:
        return getattr(control, propertyName)
    except Exception:
        return default


def ControlToDict(control: Control, includePatterns: bool = False) -> Dict[str, Any]:
    """
    Convert a control's common properties to a JSON-serializable dict.
    includePatterns: bool, include supported pattern names. This is slower because it probes each pattern.
    """
    rect = _GetControlProperty(control, 'BoundingRectangle', Rect())
    data = {
        'ControlTypeName': _GetControlProperty(control, 'ControlTypeName', ''),
        'ControlType': _GetControlProperty(control, 'ControlType', 0),
        'ClassName': _GetControlProperty(control, 'ClassName', ''),
        'AutomationId': _GetControlProperty(control, 'AutomationId', ''),
        'Name': _GetControlProperty(control, 'Name', ''),
        'BoundingRectangle': {
            'left': rect.left,
            'top': rect.top,
            'right': rect.right,
            'bottom': rect.bottom,
            'width': rect.width(),
            'height': rect.height(),
        },
        'NativeWindowHandle': _GetControlProperty(control, 'NativeWindowHandle', 0),
        'ProcessId': _GetControlProperty(control, 'ProcessId', 0),
        'IsEnabled': _GetControlProperty(control, 'IsEnabled', False),
        'IsOffscreen': _GetControlProperty(control, 'IsOffscreen', False),
        'FrameworkId': _GetControlProperty(control, 'FrameworkId', ''),
    }
    if includePatterns:
        patterns = []
        for patternId, name in PatternIdNames.items():
            try:
                if control.GetPattern(patternId):
                    patterns.append(name)
            except Exception:
                pass
        data['SupportedPatterns'] = patterns
    return data


def ControlTreeToDict(control: Control, maxDepth: int = 0xFFFFFFFF, includePatterns: bool = False) -> Dict[str, Any]:
    """
    Convert a control tree to a JSON-serializable dict.
    maxDepth: int, descendants depth to export. 0 means only the current control.
    """
    data = ControlToDict(control, includePatterns)
    data['Children'] = []
    if maxDepth <= 0:
        return data
    try:
        children = control.GetChildren()
    except Exception:
        children = []
    for child in children:
        data['Children'].append(ControlTreeToDict(child, maxDepth - 1, includePatterns))
    return data


def ExportControlTreeToJson(control: Control, savePath: str, maxDepth: int = 0xFFFFFFFF,
                            includePatterns: bool = False, indent: int = 2) -> bool:
    """
    Export a control tree to a JSON file.
    Return bool, True if succeed.
    """
    with open(savePath, 'w', encoding='utf-8', newline='\n') as fout:
        json.dump(ControlTreeToDict(control, maxDepth, includePatterns), fout, ensure_ascii=False, indent=indent)
    return True


def ControlTreeToMarkdown(control: Control, maxDepth: int = 0xFFFFFFFF) -> str:
    """
    Convert a control tree to a Markdown bullet tree.
    """
    lines = []

    def append(control_: Control, depth: int) -> None:
        data = ControlToDict(control_)
        rect = data['BoundingRectangle']
        lines.append('{}- {} Name={!r} AutomationId={!r} ClassName={!r} Rect=({},{},{},{}) Handle=0x{:X}'.format(
            '  ' * depth,
            data['ControlTypeName'],
            data['Name'],
            data['AutomationId'],
            data['ClassName'],
            rect['left'], rect['top'], rect['right'], rect['bottom'],
            data['NativeWindowHandle']))
        if depth >= maxDepth:
            return
        try:
            children = control_.GetChildren()
        except Exception:
            children = []
        for child in children:
            append(child, depth + 1)

    append(control, 0)
    return '\n'.join(lines) + '\n'


def ExportControlTreeToMarkdown(control: Control, savePath: str, maxDepth: int = 0xFFFFFFFF) -> bool:
    """
    Export a control tree to a Markdown file.
    Return bool, True if succeed.
    """
    with open(savePath, 'w', encoding='utf-8', newline='\n') as fout:
        fout.write(ControlTreeToMarkdown(control, maxDepth))
    return True


def LogControl(control: Control, depth: int = 0, showAllName: bool = True, showPid: bool = False) -> None:
    """
    Print and log control's properties.
    control: `Control` or its subclass.
    depth: int, current depth.
    showAllName: bool, if False, print the first 30 characters of control.Name.
    """
    indent = ' ' * depth * 4
    Logger.Write('{0}ControlType: '.format(indent))
    Logger.Write(control.ControlTypeName, ConsoleColor.DarkGreen)
    Logger.Write('    ClassName: ')
    Logger.Write(control.ClassName, ConsoleColor.DarkGreen)
    Logger.Write('    AutomationId: ')
    Logger.Write(control.AutomationId, ConsoleColor.DarkGreen)
    Logger.Write('    Rect: ')
    Logger.Write(control.BoundingRectangle, ConsoleColor.DarkGreen)
    Logger.Write('    Name: ')
    Logger.Write(control.Name, ConsoleColor.DarkGreen, printTruncateLen=0 if showAllName else 30)
    Logger.Write('    Handle: ')
    Logger.Write('0x{0:X}({0})'.format(control.NativeWindowHandle), ConsoleColor.DarkGreen)
    Logger.Write('    Depth: ')
    Logger.Write(depth, ConsoleColor.DarkGreen)
    if showPid:
        Logger.Write('    ProcessId: ')
        Logger.Write(control.ProcessId, ConsoleColor.DarkGreen)
    supportedPatterns = list(filter(lambda t: t[0], ((control.GetPattern(id_), name) for id_, name in PatternIdNames.items())))
    for pt, name in supportedPatterns:
        if isinstance(pt, ValuePattern):
            Logger.Write('    ValuePattern.Value: ')
            Logger.Write(repr(pt.Value), ConsoleColor.DarkGreen, printTruncateLen=0 if showAllName else 30)
        elif isinstance(pt, RangeValuePattern):
            Logger.Write('    RangeValuePattern.Value: ')
            Logger.Write(pt.Value, ConsoleColor.DarkGreen)
        elif isinstance(pt, TogglePattern):
            Logger.Write('    TogglePattern.ToggleState: ')
            Logger.Write('ToggleState.' + _GetDictKeyName(ToggleState.__dict__, pt.ToggleState), ConsoleColor.DarkGreen)
        elif isinstance(pt, SelectionItemPattern):
            Logger.Write('    SelectionItemPattern.IsSelected: ')
            Logger.Write(pt.IsSelected, ConsoleColor.DarkGreen)
        elif isinstance(pt, ExpandCollapsePattern):
            Logger.Write('    ExpandCollapsePattern.ExpandCollapseState: ')
            Logger.Write('ExpandCollapseState.' + _GetDictKeyName(ExpandCollapseState.__dict__, pt.ExpandCollapseState), ConsoleColor.DarkGreen)
        elif isinstance(pt, ScrollPattern):
            Logger.Write('    ScrollPattern.HorizontalScrollPercent: ')
            Logger.Write(pt.HorizontalScrollPercent, ConsoleColor.DarkGreen)
            Logger.Write('    ScrollPattern.VerticalScrollPercent: ')
            Logger.Write(pt.VerticalScrollPercent, ConsoleColor.DarkGreen)
        elif isinstance(pt, GridPattern):
            Logger.Write('    GridPattern.RowCount: ')
            Logger.Write(pt.RowCount, ConsoleColor.DarkGreen)
            Logger.Write('    GridPattern.ColumnCount: ')
            Logger.Write(pt.ColumnCount, ConsoleColor.DarkGreen)
        elif isinstance(pt, GridItemPattern):
            Logger.Write('    GridItemPattern.Row: ')
            Logger.Write(pt.Row, ConsoleColor.DarkGreen)
            Logger.Write('    GridItemPattern.Column: ')
            Logger.Write(pt.Column, ConsoleColor.DarkGreen)
        elif isinstance(pt, TextPattern):
            # issue 49: CEF Control as DocumentControl have no "TextPattern.Text" property, skip log this part.
            # https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nf-uiautomationclient-iuiautomationtextpattern-get_documentrange
            try:
                Logger.Write('    TextPattern.Text: ')
                Logger.Write(repr(pt.DocumentRange.GetText(30)), ConsoleColor.DarkGreen)
            except comtypes.COMError as ex:
                pass
    Logger.Write('    SupportedPattern:')
    for pt, name in supportedPatterns:
        Logger.Write(' ' + name, ConsoleColor.DarkGreen)
    Logger.Write('\n')


def EnumAndLogControl(control: Control, maxDepth: int = 0xFFFFFFFF, showAllName: bool = True, showPid: bool = False, startDepth: int = 0) -> None:
    """
    Print and log control and its descendants' propertyies.
    control: `Control` or its subclass.
    maxDepth: int, enum depth.
    showAllName: bool, if False, print the first 30 characters of control.Name.
    startDepth: int, control's current depth.
    """
    for c, d in WalkControl(control, True, maxDepth):
        LogControl(c, d + startDepth, showAllName, showPid)


def EnumAndLogControlAncestors(control: Control, showAllName: bool = True, showPid: bool = False) -> None:
    """
    Print and log control and its ancestors' propertyies.
    control: `Control` or its subclass.
    showAllName: bool, if False, print the first 30 characters of control.Name.
    """
    curr = control
    lists = []
    while curr:
        lists.insert(0, curr)
        curr = curr.GetParentControl()
    for i, curr in enumerate(lists):
        LogControl(curr, i, showAllName, showPid)


def FindControl(control: Optional[Control], compare: Callable[[Control, int], bool], maxDepth: int = 0xFFFFFFFF, findFromSelf: bool = False, foundIndex: int = 1) -> Optional[Control]:
    """
    control: `Control` or its subclass.
    compare: Callable[[Control, int], bool], function(control: Control, depth: int) -> bool.
    maxDepth: int, enum depth.
    findFromSelf: bool, if False, do not compare self.
    foundIndex: int, starts with 1, >= 1.
    Return `Control` subclass or None if not find.
    """
    foundCount = 0
    if not control:
        control = GetRootControl()
    traverseCount = 0
    for child, depth in WalkControl(control, findFromSelf, maxDepth):
        traverseCount += 1
        if compare(child, depth):
            foundCount += 1
            if foundCount == foundIndex:
                child.traverseCount = traverseCount
                return child
    return None


def FindAll(controlType: Optional[int] = None, control: Control = None, maxDepth: int = 10,
            includeSelf: bool = True, ignoreExceptions: bool = True,
            compare: Optional[Callable[[Control], bool]] = None) -> List[Control]:
    """
    Find all controls under control that match controlType and optional compare predicate.
    Return List[Control].
    """
    if not control:
        control = GetRootControl()
    return control.FindAll(controlType, maxDepth, includeSelf, ignoreExceptions, compare)


def FindControlNum(controlType: Optional[int] = None, control: Control = None, maxDepth: int = 10) -> List[Control]:
    """
    Print count and names of controls matching controlType under window.
    Return matched controls.
    """
    if not control:
        control = GetRootControl()
    return control.FindControlNum(controlType, maxDepth)


def GetCurrentTab(window: Control, maxDepth: int = 10) -> Optional[TabItemControl]:
    """
    Get the currently selected TabItemControl under window.
    Return TabItemControl or None.
    """
    return window.GetCurrentTab(maxDepth)


def get_current_tab(window: Control, max_depth: int = 10) -> Optional[TabItemControl]:
    """
    Snake-case helper to get current selected tab.
    """
    return GetCurrentTab(window, max_depth)


def SwitchToTabByName(window: Control, tabName: str, maxDepth: int = 10,
                      exact: bool = False, click: bool = True,
                      waitTime: float = 0.3) -> bool:
    """
    Switch to a tab by name under window.
    Return bool.
    """
    return window.SwitchToTabByName(tabName, maxDepth, exact, click, waitTime)


def GetCurrentUrl(window: Control, name: str = '地址和搜索栏', maxDepth: int = 10,
                  useRegex: bool = True) -> Optional[str]:
    """
    Get current URL from an address/search EditControl under window.
    Return str or None.
    """
    return window.GetCurrentUrl(name, maxDepth, useRegex)


def GetTabUrl(tab: Control, window: Optional[Control] = None, name: str = '地址和搜索栏',
              urlMaxDepth: int = 10, tabMaxDepth: int = 10,
              useRegex: bool = True, switchInterval: float = 0.3,
              restore: bool = True) -> Optional[str]:
    """
    Get one TabItemControl's URL by selecting the tab and reading the browser window address bar.
    window: Control, browser window. If None, use tab.GetTopLevelControl().
    Return str or None.
    """
    if window is None:
        window = tab.GetTopLevelControl()
    if not window:
        return None

    originalTab = window.GetCurrentTab(tabMaxDepth) if restore else None
    try:
        if not window._SelectTabItem(tab, waitTime=switchInterval):
            return None
        return window.GetCurrentUrl(name=name, maxDepth=urlMaxDepth, useRegex=useRegex)
    finally:
        if restore and originalTab:
            window._SelectTabItem(originalTab, waitTime=switchInterval)


def SwitchToTabByUrl(window: Control, url: str, tabMaxDepth: int = 10, urlMaxDepth: int = 10,
                     name: str = '地址和搜索栏', exact: bool = False,
                     useRegex: bool = True, switchInterval: float = 0.3,
                     restoreOnFail: bool = True) -> bool:
    """
    Switch to a tab by matching its URL under window.
    Return bool.
    """
    return window.SwitchToTabByUrl(url, tabMaxDepth, urlMaxDepth, name, exact, useRegex, switchInterval, restoreOnFail)


def GetAllTabUrls(window: Control, name: str = '地址和搜索栏', tabMaxDepth: int = 10,
                  urlMaxDepth: int = 10, useRegex: bool = True,
                  switchInterval: float = 0.3, restore: bool = True) -> List[Dict[str, Any]]:
    """
    Get URLs for all browser-like TabItemControl tabs by switching each tab.
    Return List[Dict[str, Any]].
    """
    return window.GetAllTabUrls(name, tabMaxDepth, urlMaxDepth, useRegex, switchInterval, restore)


def ShowDesktop(waitTime: float = 1, humanLike: Optional[bool] = None) -> None:
    """Show Desktop by pressing win + d（支持 humanLike）。"""
    SendKey('{Win}d', waitTime=waitTime, humanLike=humanLike)


def WaitHotKeyReleased(hotkey: Tuple[int, int]) -> None:
    """hotkey: Tuple[int, int], two ints tuple (modifierKey, key)"""
    mod = {ModifierKey.Alt: Keys.VK_MENU,
           ModifierKey.Control: Keys.VK_CONTROL,
           ModifierKey.Shift: Keys.VK_SHIFT,
           ModifierKey.Win: Keys.VK_LWIN
           }
    while True:
        time.sleep(0.05)
        if IsKeyPressed(hotkey[1]):
            continue
        for k, v in mod.items():
            if k & hotkey[0]:
                if IsKeyPressed(v):
                    break
        else:
            break


def RunByHotKey(keyFunctions: Dict[Tuple[int, int], Callable], stopHotKey: Optional[Tuple[int, int]] = None, exitHotKey: Tuple[int, int] = (ModifierKey.Control, Keys.VK_D), waitHotKeyReleased: bool = True) -> None:
    """
    Bind functions with hotkeys, the function will be run or stopped in another thread when the hotkey is pressed.
    keyFunctions: Dict[Tuple[int, int], Callable], such as {(winuia.ModifierKey.Control, winuia.Keys.VK_1) : function}
    stopHotKey: hotkey tuple
    exitHotKey: hotkey tuple
    waitHotKeyReleased: bool, if True, hotkey function will be triggered after the hotkey is released

    def main(stopEvent):
        while True:
            if stopEvent.is_set(): # must check stopEvent.is_set() if you want to stop when stop hotkey is pressed
                break
            print(n)
            n += 1
            stopEvent.wait(1)
        print('main exit')

    winuia.RunByHotKey({(winuia.ModifierKey.Control, winuia.Keys.VK_1) : main}
                        , (winuia.ModifierKey.Control | winuia.ModifierKey.Shift, winuia.Keys.VK_2))
    """
    import traceback

    def getModName(theDict, theValue):
        name = ''
        for key in theDict:
            if isinstance(theDict[key], int) and theValue & theDict[key]:
                if name:
                    name += '|'
                name += key
        return name

    def releaseAllKeys():
        for key, value in Keys.__dict__.items():
            if isinstance(value, int) and key.startswith('VK'):
                if IsKeyPressed(value):
                    ReleaseKey(value)

    def threadFunc(function, stopEvent, hotkey, hotkeyName):
        if waitHotKeyReleased:
            WaitHotKeyReleased(hotkey)
        try:
            function(stopEvent)
        except Exception as ex:
            Logger.ColorfullyWrite('Catch an exception <Color=Red>{}</Color> in thread for hotkey <Color=DarkCyan>{}</Color>\n'.format(
                ex.__class__.__name__, hotkeyName), writeToFile=False)
            print(traceback.format_exc())
        finally:
            releaseAllKeys()  # need to release keys if some keys were pressed
            Logger.ColorfullyWrite('{} for function <Color=DarkCyan>{}</Color> exits, hotkey <Color=DarkCyan>{}</Color>\n'.format(
                threading.currentThread(), function.__name__, hotkeyName), ConsoleColor.DarkYellow, writeToFile=False)

    stopHotKeyId = 1
    exitHotKeyId = 2
    hotKeyId = 3
    registed = True
    id2HotKey = {}
    id2Function = {}
    id2Thread = {}
    id2Name = {}
    for hotkey in keyFunctions:
        id2HotKey[hotKeyId] = hotkey
        id2Function[hotKeyId] = keyFunctions[hotkey]
        id2Thread[hotKeyId] = None
        modName = getModName(ModifierKey.__dict__, hotkey[0])
        keyName = _GetDictKeyName(Keys.__dict__, hotkey[1])
        id2Name[hotKeyId] = str((modName, keyName))
        if ctypes.windll.user32.RegisterHotKey(0, hotKeyId, hotkey[0], hotkey[1]):
            Logger.ColorfullyWrite('Register hotkey <Color=Cyan>{}</Color> successfully\n'.format((modName, keyName)), writeToFile=False)
        else:
            registed = False
            Logger.ColorfullyWrite('Register hotkey <Color=Cyan>{}</Color> unsuccessfully, maybe it was allready registered by another program\n'.format((modName, keyName)), writeToFile=False)
        hotKeyId += 1
    if stopHotKey and len(stopHotKey) == 2:
        modName = getModName(ModifierKey.__dict__, stopHotKey[0])
        keyName = _GetDictKeyName(Keys.__dict__, stopHotKey[1])
        if ctypes.windll.user32.RegisterHotKey(0, stopHotKeyId, stopHotKey[0], stopHotKey[1]):
            Logger.ColorfullyWrite('Register stop hotkey <Color=DarkYellow>{}</Color> successfully\n'.format((modName, keyName)), writeToFile=False)
        else:
            registed = False
            Logger.ColorfullyWrite('Register stop hotkey <Color=DarkYellow>{}</Color> unsuccessfully, maybe it was allready registered by another program\n'.format((modName, keyName)), writeToFile=False)
    if not registed:
        return
    if exitHotKey and len(exitHotKey) == 2:
        modName = getModName(ModifierKey.__dict__, exitHotKey[0])
        keyName = _GetDictKeyName(Keys.__dict__, exitHotKey[1])
        if ctypes.windll.user32.RegisterHotKey(0, exitHotKeyId, exitHotKey[0], exitHotKey[1]):
            Logger.ColorfullyWrite('Register exit hotkey <Color=DarkYellow>{}</Color> successfully\n'.format((modName, keyName)), writeToFile=False)
        else:
            Logger.ColorfullyWrite('Register exit hotkey <Color=DarkYellow>{}</Color> unsuccessfully\n'.format((modName, keyName)), writeToFile=False)
    funcThread = None
    livingThreads = []
    stopEvent = threading.Event()
    msg = ctypes.wintypes.MSG()
    while ctypes.windll.user32.GetMessageW(ctypes.byref(msg), ctypes.c_void_p(0), ctypes.c_uint(0), ctypes.c_uint(0)) != 0:
        if msg.message == 0x0312:  # WM_HOTKEY=0x0312
            if msg.wParam in id2HotKey:
                if msg.lParam & 0x0000FFFF == id2HotKey[msg.wParam][0] and msg.lParam >> 16 & 0x0000FFFF == id2HotKey[msg.wParam][1]:
                    Logger.ColorfullyWrite('----------hotkey <Color=Cyan>{}</Color> pressed----------\n'.format(id2Name[msg.wParam]), writeToFile=False)
                    if not id2Thread[msg.wParam]:
                        stopEvent.clear()
                        funcThread = threading.Thread(None, threadFunc, args=(id2Function[msg.wParam], stopEvent, id2HotKey[msg.wParam], id2Name[msg.wParam]))
                        funcThread.start()
                        id2Thread[msg.wParam] = funcThread
                    else:
                        if id2Thread[msg.wParam].is_alive():
                            Logger.WriteLine('There is a {} that is already running for hotkey {}'.format(id2Thread[msg.wParam], id2Name[msg.wParam]), ConsoleColor.Yellow, writeToFile=False)
                        else:
                            stopEvent.clear()
                            funcThread = threading.Thread(None, threadFunc, args=(id2Function[msg.wParam], stopEvent, id2HotKey[msg.wParam], id2Name[msg.wParam]))
                            funcThread.start()
                            id2Thread[msg.wParam] = funcThread
            elif stopHotKeyId == msg.wParam:
                if msg.lParam & 0x0000FFFF == stopHotKey[0] and msg.lParam >> 16 & 0x0000FFFF == stopHotKey[1]:
                    Logger.Write('----------stop hotkey pressed----------\n', ConsoleColor.DarkYellow, writeToFile=False)
                    stopEvent.set()
                    for id_ in id2Thread:
                        if id2Thread[id_]:
                            if id2Thread[id_].is_alive():
                                livingThreads.append((id2Thread[id_], id2Name[id_]))
                            id2Thread[id_] = None
            elif exitHotKeyId == msg.wParam:
                if msg.lParam & 0x0000FFFF == exitHotKey[0] and msg.lParam >> 16 & 0x0000FFFF == exitHotKey[1]:
                    Logger.Write('Exit hotkey pressed. Exit\n', ConsoleColor.DarkYellow, writeToFile=False)
                    stopEvent.set()
                    for id_ in id2Thread:
                        if id2Thread[id_]:
                            if id2Thread[id_].is_alive():
                                livingThreads.append((id2Thread[id_], id2Name[id_]))
                            id2Thread[id_] = None
                    break
    for thread, hotkeyName in livingThreads:
        if thread.is_alive():
            Logger.Write('join {} triggered by hotkey {}\n'.format(thread, hotkeyName), ConsoleColor.DarkYellow, writeToFile=False)
            thread.join(2)
    os._exit(0)


if __name__ == '__main__':

    print('\nUIAutomationCore:----')
    for i in sorted([it for it in dir(_AutomationClient.instance().UIAutomationCore) if not it.startswith('_')]):
        print(i)

    print('\nIUIAutomation:----')
    for i in sorted([it for it in dir(_AutomationClient.instance().IUIAutomation) if not it.startswith('_')]):
        print(i)

    print('\nViewWalker:----')
    for i in sorted([it for it in dir(_AutomationClient.instance().ViewWalker) if not it.startswith('_')]):
        print(i)

    print()
    for ct, ctor in ControlConstructors.items():
        c = ctor()
        print(type(c))

    notepad = WindowControl(searchDepth=1, ClassName='Notepad')
    if not notepad.Exists(0, 0):
        import subprocess
        subprocess.Popen('notepad.exe')
        notepad.Refind()

    print('\n', notepad)
    print('Control:----')
    for i in sorted([it for it in dir(notepad) if not it.startswith('_')]):
        print(i)

    print('\n', notepad.Element)
    print('Control.Element:----')
    for i in sorted([it for it in dir(notepad.Element) if not it.startswith('_')]):
        print(i)

    lp = notepad.GetLegacyIAccessiblePattern()
    print('\n', lp)
    print('Control.LegacyIAccessiblePattern:----')
    for i in sorted([it for it in dir(lp.pattern) if not it.startswith('_')]):
        print(i)

    print('\nControl.Properties:----')
    for k, v in PropertyIdNames.items():
        try:
            value = notepad.GetPropertyValue(k)
            print('GetPropertyValue, {} = {}, type: {}'.format(v, value, type(value)))
        except (KeyError, comtypes.COMError) as ex:
            print('GetPropertyValue, {}, error'.format(v))

    children = notepad.GetChildren()
    print('\n notepad children:----', len(children))
    for c in notepad.GetChildren():
        print(c)

    del lp
    del notepad

    hello = '{Ctrl}{End}{Enter}Hello World!'
    SendKey(hello)
