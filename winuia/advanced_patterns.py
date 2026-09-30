# -*- coding: utf-8 -*-

from typing import Optional, List, Any, Union
import time
import comtypes
from .winuia import (
    PatternId, Control, TextRange, S_OK, OPERATION_WAIT_TIME, AnnotationPattern, DragPattern, DropTargetPattern,
    SpreadsheetPattern, StylesPattern, TextEditPattern, ObjectModelPattern, CustomNavigationPattern,
    VirtualizedItemPattern, TextChildPattern
)


# ====================== 补充 / 完善的 Pattern 类 ======================

class SpreadsheetItemPattern:
    """
    电子表格单元格 Pattern。
    用于获取公式、批注等（Excel 等应用）。
    """
    def __init__(self, pattern=None):
        self.pattern = pattern

    @property
    def Formula(self) -> str:
        """单元格公式"""
        return self.pattern.CurrentFormula

    def GetAnnotationObjects(self) -> List[Control]:
        """获取与此单元格关联的批注对象"""
        try:
            arr = self.pattern.GetCurrentAnnotationObjects()
            if not arr:
                return []
            result = []
            for i in range(arr.Length):
                ele = arr.GetElement(i)
                ctrl = Control.CreateControlFromElement(ele)
                if ctrl:
                    result.append(ctrl)
            return result
        except Exception:
            return []

    def GetAnnotationTypes(self) -> List[int]:
        """获取批注类型列表"""
        try:
            return list(self.pattern.GetCurrentAnnotationTypes())
        except Exception:
            return []


class TextPattern2:
    """
    TextPattern 的增强版（Windows 8+）。
    在 TextPattern 基础上增加了更多能力。
    """
    def __init__(self, pattern=None):
        self.pattern = pattern

    # 继承 TextPattern 的常用能力
    @property
    def DocumentRange(self) -> Optional[TextRange]:
        try:
            return TextRange(self.pattern.DocumentRange)
        except Exception:
            return None

    def GetSelection(self) -> List[TextRange]:
        try:
            arr = self.pattern.GetSelection()
            if not arr:
                return []
            return [TextRange(arr.GetElement(i)) for i in range(arr.Length)]
        except Exception:
            return []

    def GetVisibleRanges(self) -> List[TextRange]:
        try:
            arr = self.pattern.GetVisibleRanges()
            if not arr:
                return []
            return [TextRange(arr.GetElement(i)) for i in range(arr.Length)]
        except Exception:
            return []

    def RangeFromChild(self, child: Control) -> Optional[TextRange]:
        try:
            return TextRange(self.pattern.RangeFromChild(child.Element))
        except Exception:
            return None

    def RangeFromPoint(self, x: int, y: int) -> Optional[TextRange]:
        try:
            # 需要 POINT 结构，这里做兼容处理
            from ctypes.wintypes import POINT
            pt = POINT(x, y)
            return TextRange(self.pattern.RangeFromPoint(pt))
        except Exception:
            return None

    # TextPattern2 额外方法
    def GetCaretRange(self, is_active: bool = True) -> Optional[TextRange]:
        """获取光标所在文本范围"""
        try:
            # isActive 是输出参数，comtypes 调用方式可能需要调整
            return TextRange(self.pattern.GetCaretRange(is_active))
        except Exception:
            return None

    def RangeFromAnnotation(self, annotation: Control) -> Optional[TextRange]:
        """从批注获取对应的文本范围"""
        try:
            return TextRange(self.pattern.RangeFromAnnotation(annotation.Element))
        except Exception:
            return None


class TransformPattern2:
    """
    TransformPattern 增强版，支持缩放（Zoom）。
    """
    def __init__(self, pattern=None):
        self.pattern = pattern

    @property
    def CanMove(self) -> bool:
        return bool(self.pattern.CurrentCanMove)

    @property
    def CanResize(self) -> bool:
        return bool(self.pattern.CurrentCanResize)

    @property
    def CanRotate(self) -> bool:
        return bool(self.pattern.CurrentCanRotate)

    @property
    def CanZoom(self) -> bool:
        return bool(self.pattern.CurrentCanZoom)

    @property
    def ZoomLevel(self) -> float:
        return float(self.pattern.CurrentZoomLevel)

    @property
    def ZoomMinimum(self) -> float:
        return float(self.pattern.CurrentZoomMinimum)

    @property
    def ZoomMaximum(self) -> float:
        return float(self.pattern.CurrentZoomMaximum)

    def Move(self, x: float, y: float, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        ret = self.pattern.Move(x, y) == S_OK
        time.sleep(waitTime)
        return ret

    def Resize(self, width: float, height: float, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        ret = self.pattern.Resize(width, height) == S_OK
        time.sleep(waitTime)
        return ret

    def Rotate(self, degrees: float, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        ret = self.pattern.Rotate(degrees) == S_OK
        time.sleep(waitTime)
        return ret

    def Zoom(self, zoom_level: float, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """设置缩放级别"""
        ret = self.pattern.Zoom(zoom_level) == S_OK
        time.sleep(waitTime)
        return ret

    def ZoomByUnit(self, zoom_unit: int, waitTime: float = OPERATION_WAIT_TIME) -> bool:
        """按单位缩放（ZoomUnit 枚举）"""
        ret = self.pattern.ZoomByUnit(zoom_unit) == S_OK
        time.sleep(waitTime)
        return ret


# ====================== 统一便捷获取函数 ======================

def _get_pattern(control: Control, pattern_id: int, pattern_cls):
    """内部通用获取"""
    try:
        pattern = control.GetPattern(pattern_id)
        if pattern:
            return pattern_cls(pattern.pattern if hasattr(pattern, 'pattern') else pattern)
    except Exception:
        pass
    # 兼容直接返回 COM 对象的情况
    try:
        raw = control.Element.GetCurrentPattern(pattern_id)
        if raw:
            return pattern_cls(raw)
    except Exception:
        pass
    return None


def GetAnnotationPattern(control: Control) -> Optional[AnnotationPattern]:
    return _get_pattern(control, PatternId.AnnotationPattern, AnnotationPattern)


def GetDragPattern(control: Control) -> Optional[DragPattern]:
    return _get_pattern(control, PatternId.DragPattern, DragPattern)


def GetDropTargetPattern(control: Control) -> Optional[DropTargetPattern]:
    return _get_pattern(control, PatternId.DropTargetPattern, DropTargetPattern)


def GetSpreadsheetPattern(control: Control) -> Optional[SpreadsheetPattern]:
    return _get_pattern(control, PatternId.SpreadsheetPattern, SpreadsheetPattern)


def GetSpreadsheetItemPattern(control: Control) -> Optional[SpreadsheetItemPattern]:
    return _get_pattern(control, PatternId.SpreadsheetItemPattern, SpreadsheetItemPattern)


def GetStylesPattern(control: Control) -> Optional[StylesPattern]:
    return _get_pattern(control, PatternId.StylesPattern, StylesPattern)


def GetTextPattern2(control: Control) -> Optional[TextPattern2]:
    return _get_pattern(control, PatternId.TextPattern2, TextPattern2)


def GetTextEditPattern(control: Control) -> Optional[TextEditPattern]:
    return _get_pattern(control, PatternId.TextEditPattern, TextEditPattern)


def GetObjectModelPattern(control: Control) -> Optional[ObjectModelPattern]:
    return _get_pattern(control, PatternId.ObjectModelPattern, ObjectModelPattern)


def GetCustomNavigationPattern(control: Control) -> Optional[CustomNavigationPattern]:
    return _get_pattern(control, PatternId.CustomNavigationPattern, CustomNavigationPattern)


def GetTransformPattern2(control: Control) -> Optional[TransformPattern2]:
    return _get_pattern(control, PatternId.TransformPattern2, TransformPattern2)


def GetTextChildPattern(control: Control) -> Optional[TextChildPattern]:
    return _get_pattern(control, PatternId.TextChildPattern, TextChildPattern)


def GetVirtualizedItemPattern(control: Control) -> Optional[VirtualizedItemPattern]:
    return _get_pattern(control, PatternId.VirtualizedItemPattern, VirtualizedItemPattern)


# ====================== 给 Control 动态添加便捷方法（可选） ======================

def patch_control_pattern_methods():
    """
    给 Control 类动态添加 GetXxxPattern 方法，使用更方便。
    调用一次即可。
    """
    methods = {
        'GetAnnotationPattern': GetAnnotationPattern,
        'GetDragPattern': GetDragPattern,
        'GetDropTargetPattern': GetDropTargetPattern,
        'GetSpreadsheetPattern': GetSpreadsheetPattern,
        'GetSpreadsheetItemPattern': GetSpreadsheetItemPattern,
        'GetStylesPattern': GetStylesPattern,
        'GetTextPattern2': GetTextPattern2,
        'GetTextEditPattern': GetTextEditPattern,
        'GetObjectModelPattern': GetObjectModelPattern,
        'GetCustomNavigationPattern': GetCustomNavigationPattern,
        'GetTransformPattern2': GetTransformPattern2,
        'GetTextChildPattern': GetTextChildPattern,
        'GetVirtualizedItemPattern': GetVirtualizedItemPattern,
    }
    for name, func in methods.items():
        if not hasattr(Control, name):
            setattr(Control, name, lambda self, f=func: f(self))










