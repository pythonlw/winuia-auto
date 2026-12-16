# -*- coding: utf-8 -*-

"""
功能：
1. 简单 XPath 直接遍历 UIA，性能更高
2. 复杂 XPath 自动使用 lxml
3. 支持 find / find_first / find_all / exists
4. 支持 XML 缓存和 refresh
5. 支持 UIA Tree 导出 XML
6. 支持根据 Control 自动生成 XPath
"""

import re
from typing import Optional, List, Dict, Any
from .winuia import SetDpiAwareness, Control, GetRootControl
from lxml import etree


# 感知 Windows 的 DPI 缩放
SetDpiAwareness()


class UIXPath:
    """uiautomation XPath 查询引擎"""

    def __init__(self, root: Optional[Control] = None, max_depth: Optional[int] = None,
                 cache: bool = True, max_nodes: int = 50000):
        self.root_control = root or GetRootControl()
        self.max_depth = max_depth
        self.max_nodes = max(1, int(max_nodes))
        self.cache_enabled = cache
        self._xml_root = None
        self._element_control_map: Dict[int, Control] = {}
        self._control_element_map: Dict[int, Any] = {}
        self.last_scan_truncated = False
        self._xml_scan_truncated = False

    # ==================== 对外查询 API ====================

    def find(self, xpath: str, refresh: bool = False) -> Optional[Control]:
        """查找第一个控件；简单 XPath 命中后立即停止遍历。"""
        xpath = xpath.strip()
        if not xpath:
            return None
        self.last_scan_truncated = False
        if self._is_simple_xpath(xpath):
            try:
                return next(self._iter_fast_matches(xpath, first_only=True), None)
            except (ValueError, IndexError, re.error):
                pass
        results = self._full_xpath_find_all(xpath, refresh=refresh)
        return results[0] if results else None

    def find_first(self, xpath: str, refresh: bool = False) -> Optional[Control]:
        """find() 别名"""
        return self.find(xpath, refresh=refresh)

    def find_all(self, xpath: str, refresh: bool = False) -> List[Control]:
        """查找所有匹配控件"""
        xpath = xpath.strip()
        if not xpath:
            return []
        self.last_scan_truncated = False
        if self._is_simple_xpath(xpath):
            try:
                return self._fast_find_all(xpath)
            except (ValueError, IndexError, re.error):
                # 快速解析器的任何边界异常都回退到完整 XPath 引擎，避免错误结果。
                return self._full_xpath_find_all(xpath, refresh=refresh)
        return self._full_xpath_find_all(xpath, refresh=refresh)

    def find_all_by_xpath(self, xpath: str, refresh: bool = False) -> List[Control]:
        """find_all() 别名"""
        return self.find_all(xpath, refresh=refresh)

    def exists(self, xpath: str, refresh: bool = False) -> bool:
        """判断控件是否存在"""
        return self.find(xpath, refresh=refresh) is not None

    def refresh(self):
        """清除 XML 缓存，下一次复杂 XPath 查询时重新构建 UI 树"""
        self._xml_root = None
        self._element_control_map.clear()
        self._control_element_map.clear()
        self._xml_scan_truncated = False
        self.last_scan_truncated = False

    # ==================== 判断 XPath 类型 ====================

    def _is_simple_xpath_old(self, xpath: str) -> bool:
        """兼容旧接口；使用与快速解析器一致的严格判定。"""
        return self._is_simple_xpath(xpath)

    def _is_simple_xpath(self, xpath: str) -> bool:
        """
        只有完全落在快速解析器支持的保守语法子集内才走快速路径。
        快速子集：节点名或 *、路径/子代路径、数字位置谓词、
        @属性='字面量'、contains(@属性, '字面量')；多个谓词表示 AND。
        and/or、not()、轴、联合、其他函数及未知谓词均回退到 lxml。
        """
        path = xpath.strip()
        if not path or path in (".", "..") or "::" in path or "|" in path:
            return False
        if path.startswith(".//"):
            path = path[3:]
        elif path.startswith("//"):
            path = path[2:]
        elif path.startswith("/"):
            path = path[1:]
        if "//" in path:
            return False
        try:
            parts = self._split_xpath(path)
            if not parts:
                return False
            for segment in parts:
                match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_.-]*|\*)(.*)", segment.strip())
                if not match:
                    return False
                _, tail = match.groups()
                predicates = self._extract_predicates(tail)
                if self._strip_predicates(tail):
                    return False
                # 位置谓词依赖 XPath 上下文语义，统一交给 lxml。
                if any(pred.strip().isdigit() for pred in predicates):
                    return False
                for pred in predicates:
                    pred = pred.strip()
                    literal = r"(?:'[^']*'|\"[^\"]*\")"
                    attr = r"@[A-Za-z_][A-Za-z0-9_.:-]*"
                    if re.fullmatch(attr + r"\s*=\s*" + literal, pred):
                        continue
                    if re.fullmatch(r"contains\s*\(\s*" + attr + r"\s*,\s*" + literal + r"\s*\)", pred, re.I):
                        continue
                    return False
            return True
        except (ValueError, re.error):
            return False

    @staticmethod
    def _extract_predicates(text: str) -> List[str]:
        """扫描提取 [] 谓词；正确忽略引号内的 ]，拒绝括号不配对。"""
        predicates, depth, quote, start = [], 0, None, None
        for i, char in enumerate(text):
            if quote:
                if char == quote:
                    quote = None
                continue
            if char in ("'", '"'):
                quote = char
            elif char == "[":
                if depth == 0:
                    start = i + 1
                depth += 1
            elif char == "]":
                if depth == 0:
                    raise ValueError("XPath 中存在多余的 ]")
                depth -= 1
                if depth == 0:
                    predicates.append(text[start:i])
                    start = None
        if quote or depth:
            raise ValueError("XPath 谓词或字符串未闭合")
        return predicates

    @classmethod
    def _strip_predicates(cls, text: str) -> str:
        """删除完整谓词后检查是否存在未被解析的尾部内容。"""
        out, depth, quote = [], 0, None
        for char in text:
            if quote:
                if depth == 0:
                    out.append(char)
                if char == quote:
                    quote = None
                continue
            if char in ("'", '"'):
                quote = char
                if depth == 0:
                    out.append(char)
            elif char == "[":
                depth += 1
            elif char == "]":
                depth -= 1
                if depth < 0:
                    raise ValueError("XPath 中存在多余的 ]")
            elif depth == 0:
                out.append(char)
        if quote or depth:
            raise ValueError("XPath 谓词或字符串未闭合")
        return "".join(out).strip()

    # ==================== Fast XPath ====================

    def _fast_find_all(self, xpath: str) -> List[Control]:
        return list(self._iter_fast_matches(xpath, first_only=False))

    def _iter_fast_matches(self, xpath: str, first_only: bool = False):
        """惰性遍历简单 XPath；find 命中后停止，遍历受节点/深度限制。"""
        path = xpath.strip()
        descendant = False
        if path.startswith(".//"):
            descendant, path = True, path[3:]
        elif path.startswith("//"):
            descendant, path = True, path[2:]
        elif path.startswith("/"):
            path = path[1:]
        parts = self._split_xpath(path)
        if not parts:
            return
        nodes = [self._parse_node(part) for part in parts]
        visited = [0]
        stop = [False]

        def children(parent):
            try:
                return list(parent.GetChildren() or [])
            except Exception:
                return []

        def walk_descendants(parent):
            stack = [(item, 1) for item in reversed(children(parent))]
            while stack and not stop[0]:
                current, depth = stack.pop()
                visited[0] += 1
                if visited[0] > self.max_nodes:
                    self.last_scan_truncated = True
                    return
                yield current
                if self.max_depth is not None and depth >= self.max_depth:
                    try:
                        if current.GetChildren():
                            self.last_scan_truncated = True
                    except Exception:
                        pass
                    continue
                for item in reversed(children(current)):
                    stack.append((item, depth + 1))

        def walk(parent, index, use_descendants=False):
            if stop[0]:
                return
            candidates = walk_descendants(parent) if use_descendants else iter(children(parent))
            for candidate in candidates:
                if stop[0]:
                    return
                if not use_descendants:
                    visited[0] += 1
                    if visited[0] > self.max_nodes:
                        self.last_scan_truncated = True
                        return
                if not self._match_control(candidate, nodes[index]):
                    continue
                if index == len(nodes) - 1:
                    yield candidate
                    if first_only:
                        stop[0] = True
                        return
                else:
                    for result in walk(candidate, index + 1, False):
                        yield result
                        if stop[0]:
                            return

        yield from walk(self.root_control, 0, descendant)

    # ==================== XPath 路径解析 ====================

    def _split_xpath(self, xpath: str) -> List[str]:
        """按照 / 分割 XPath，同时避免分割属性条件中的 /"""
        parts, buffer, bracket_depth, quote = [], [], 0, None

        for char in xpath:
            if quote:
                buffer.append(char)
                if char == quote:
                    quote = None
                continue
            if char in ("'", '"'):
                quote = char
                buffer.append(char)
            elif char == "[":
                bracket_depth += 1
                buffer.append(char)
            elif char == "]":
                bracket_depth -= 1
                buffer.append(char)
            elif char == "/" and bracket_depth == 0:
                if buffer:
                    parts.append("".join(buffer))
                    buffer = []
            else:
                buffer.append(char)

        if buffer:
            parts.append("".join(buffer))

        return [x.strip() for x in parts if x.strip()]

    def _parse_node_old(self, segment: str) -> Dict[str, Any]:
        """
        解析单个 XPath 节点，扩展支持 or 条件，例如：
            Text[contains(@Name, 'Sign in') or contains(@Name, '登录')]
        """
        result = {"control_type": None, "or_groups": [], "index": None}
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*|\*)(.*)$", segment.strip())
        if not match:
            return result

        control_type, predicate = match.groups()
        if control_type != "*":
            result["control_type"] = control_type
        if not predicate:
            return result

        for condition in re.findall(r"\[([^\]]*)\]", predicate):
            condition = condition.strip()

            # [3]：XPath 位置索引
            if condition.isdigit():
                result["index"] = int(condition)
                continue

            # 按 ' or ' 分割条件组
            or_branches = re.split(r"\s+or\s+", condition, flags=re.I)
            group_conditions = []

            for branch in or_branches:
                branch_dict = {"conditions": [], "contains": []}
                # @Name='xxx'
                for m in re.finditer(r"@([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*(['\"])(.*?)\2", branch):
                    branch_dict["conditions"].append((m.group(1), m.group(3)))

                # contains(@Name,'xxx')
                for m in re.finditer(r"contains\s*\(\s*@([A-Za-z_][A-Za-z0-9_-]*)\s*,\s*(['\"])(.*?)\2\s*\)", branch, re.I):
                    branch_dict["contains"].append((m.group(1), m.group(3)))

                group_conditions.append(branch_dict)

            result["or_groups"].append(group_conditions)

        return result

    def _parse_node(self, segment: str) -> Dict[str, Any]:
        """解析快速 XPath 子集中的单个节点；不支持的语法由调用方回退到 lxml。"""
        result = {"control_type": None, "or_groups": [], "index": None}
        segment_str = segment.strip()
        match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_.-]*|\*)(.*)", segment_str)
        if not match:
            raise ValueError(f"快速 XPath 无法解析节点：{segment_str!r}")
        control_type, predicate_text = match.groups()
        if control_type != "*":
            result["control_type"] = control_type
        predicates = self._extract_predicates(predicate_text)
        if self._strip_predicates(predicate_text):
            raise ValueError(f"快速 XPath 存在未识别语法：{segment_str!r}")
        for condition in predicates:
            condition = condition.strip()
            if condition.isdigit():
                index = int(condition)
                if index < 1:
                    raise ValueError("XPath 位置索引必须从 1 开始")
                result["index"] = index
                continue
            m = re.fullmatch(r"@([A-Za-z_][A-Za-z0-9_.:-]*)\s*=\s*(['\"])(.*?)\2", condition, re.S)
            if m:
                result["or_groups"].append([{"conditions": [(m.group(1), m.group(3))], "contains": []}])
                continue
            m = re.fullmatch(r"contains\s*\(\s*@([A-Za-z_][A-Za-z0-9_.:-]*)\s*,\s*(['\"])(.*?)\2\s*\)", condition, re.I | re.S)
            if m:
                result["or_groups"].append([{"conditions": [], "contains": [(m.group(1), m.group(3))]}])
                continue
            raise ValueError(f"快速 XPath 不支持该谓词：{condition!r}")
        return result

    # ==================== UIA 控件匹配 ====================

    def _match_control_old(self, control: Control, node: Dict[str, Any]) -> bool:
        """判断 UIA Control 是否满足 XPath 条件"""
        try:
            # 1. 匹配控件类型
            ctype = node["control_type"]
            if ctype:
                actual = (getattr(control, "ControlTypeName", "") or "").replace("Control", "")
                if actual.lower() != ctype.lower():
                    localized = getattr(control, "LocalizedControlType", "") or ""
                    if localized.lower() != ctype.lower():
                        return False

            # 2. 匹配属性组 (处理 or 逻辑)
            for group in node["or_groups"]:
                group_matched = False
                for branch in group:
                    branch_matched = True
                    for attr, expected in branch["conditions"]:
                        if str(self._get_attr(control, attr)) != expected:
                            branch_matched = False
                            break

                    if branch_matched:
                        for attr, expected in branch["contains"]:
                            if expected not in str(self._get_attr(control, attr)):
                                branch_matched = False
                                break

                    if branch_matched:
                        group_matched = True
                        break  # or 逻辑：满足其中之一即可

                if not group_matched:
                    return False

            return True
        except Exception:
            return False

    def _match_control(self, control: Control, node: Dict[str, Any]) -> bool:
        """判断 UIA Control 是否满足 XPath 条件"""
        try:
            # 1. 匹配控件类型
            ctype = node["control_type"]
            if ctype:
                actual = (getattr(control, "ControlTypeName", "") or "").replace("Control", "")
                if actual.lower() != ctype.lower():
                    localized = getattr(control, "LocalizedControlType", "") or ""
                    if localized.lower() != ctype.lower():
                        return False

            # 2. 如果解析出的 or_groups 为空，但 predicate 却存在，说明解析失败，不应该放行
            if not node["or_groups"] and node.get("index") is None and "or" in str(node):
                # 容错处理
                pass

            # 3. 匹配属性条件组
            for group in node["or_groups"]:
                group_matched = False
                for branch in group:
                    branch_matched = True
                    # 检查 @Attr = 'xxx'
                    for attr, expected in branch["conditions"]:
                        if str(self._get_attr(control, attr)) != expected:
                            branch_matched = False
                            break

                    # 检查 contains(@Attr, 'xxx')
                    if branch_matched:
                        for attr, expected in branch["contains"]:
                            val = str(self._get_attr(control, attr))
                            if expected not in val:
                                branch_matched = False
                                break

                    # or 逻辑：只要有一个分支满足即可
                    if branch_matched:
                        group_matched = True
                        break

                # 只要组内没有任何一个分支满足，该控件就不符合条件
                if not group_matched:
                    return False

            return True
        except Exception:
            return False

    def _get_attr(self, control: Control, attr: str):
        """将 XPath 属性名映射到 uiautomation Control 属性"""
        mapping = {
            "name": "Name",
            "automationid": "AutomationId",
            "classname": "ClassName",
            "controltype": "ControlTypeName",
            "localizedcontroltype": "LocalizedControlType",
            "processid": "ProcessId",
            "nativewindowhandle": "NativeWindowHandle",
            "hwnd": "NativeWindowHandle",
            "isenabled": "IsEnabled",
            "isoffscreen": "IsOffscreen",
            "haskeyboardfocus": "HasKeyboardFocus",
        }

        real_name = mapping.get(attr.lower(), attr)
        value = getattr(control, real_name, "")

        if attr.lower() in ("hwnd", "nativewindowhandle"):
            try:
                return hex(int(value or 0))
            except Exception:
                return "0x0"

        if attr.lower() == "controltype":
            return str(value or "").replace("Control", "")

        return value

    # ==================== UIA Tree 遍历 ====================

    def _walk_descendants(self, control: Control) -> List[Control]:
        """兼容旧内部接口；遍历受 max_depth/max_nodes 限制。"""
        result = []
        try:
            stack = [(item, 1) for item in reversed(list(control.GetChildren() or []))]
        except Exception:
            return result
        count = 0
        while stack:
            current, depth = stack.pop()
            count += 1
            if count > self.max_nodes:
                self.last_scan_truncated = True
                break
            result.append(current)
            if self.max_depth is not None and depth >= self.max_depth:
                try:
                    if current.GetChildren():
                        self.last_scan_truncated = True
                except Exception:
                    pass
                continue
            try:
                kids = list(current.GetChildren() or [])
            except Exception:
                kids = []
            for child in reversed(kids):
                stack.append((child, depth + 1))
        return result

    # ==================== Full XPath ====================

    def _full_xpath_find_all(self, xpath: str, refresh: bool = False) -> List[Control]:
        """
        复杂 XPath 使用 XML + lxml。
        支持 XPath 1.0 的复杂条件、轴、函数等。
        """
        if etree is None:
            raise ImportError("复杂 XPath 需要 lxml，请执行：pip install lxml")

        xml_root = self._build_xml_tree(force_rebuild=refresh)

        try:
            results = xml_root.xpath(xpath)
        except etree.XPathError as e:
            raise ValueError(f"XPath 解析失败：{xpath}\n{e}") from e

        controls = []
        for result in results:
            if isinstance(result, etree._Element):
                control = self._element_control_map.get(id(result))
                if control is not None:
                    controls.append(control)

        return controls

    # ==================== UIA → XML ====================

    def _build_xml_tree(self, force_rebuild: bool = False):
        """构建 UIA → XML 树，复杂 XPath 使用"""
        if self.cache_enabled and not force_rebuild and self._xml_root is not None:
            self.last_scan_truncated = self._xml_scan_truncated
            return self._xml_root

        if etree is None:
            raise ImportError("需要安装 lxml：pip install lxml")

        self._element_control_map.clear()
        self._control_element_map.clear()
        self.last_scan_truncated = False
        node_counter = [0]

        def build(control: Control, depth: int = 0):
            node_counter[0] += 1
            if node_counter[0] > self.max_nodes:
                self.last_scan_truncated = True
                return None
            if self.max_depth is not None and depth > self.max_depth:
                self.last_scan_truncated = True
                return None
            control_type = getattr(control, "ControlTypeName", "") or "UnknownControl"
            tag = control_type[:-7] if control_type.endswith("Control") else control_type
            tag = re.sub(r"[^A-Za-z0-9_.-]", "_", tag) or "Unknown"

            element = etree.Element(tag)
            self._element_control_map[id(element)] = control
            self._control_element_map[id(control)] = element

            # 常用 UIA 属性
            self._set_xml_attr(element, "Name", getattr(control, "Name", ""))
            self._set_xml_attr(element, "AutomationId", getattr(control, "AutomationId", ""))
            self._set_xml_attr(element, "ClassName", getattr(control, "ClassName", ""))
            self._set_xml_attr(element, "ControlType", control_type)
            self._set_xml_attr(element, "LocalizedControlType", getattr(control, "LocalizedControlType", ""))
            self._set_xml_attr(element, "IsEnabled", getattr(control, "IsEnabled", ""))
            self._set_xml_attr(element, "IsOffscreen", getattr(control, "IsOffscreen", ""))
            self._set_xml_attr(element, "ProcessId", getattr(control, "ProcessId", ""))
            self._set_xml_attr(element, "NativeWindowHandle", getattr(control, "NativeWindowHandle", ""))

            # BoundingRectangle
            try:
                rect = control.BoundingRectangle
                if rect:
                    self._set_xml_attr(element, "Left", rect.left)
                    self._set_xml_attr(element, "Top", rect.top)
                    self._set_xml_attr(element, "Right", rect.right)
                    self._set_xml_attr(element, "Bottom", rect.bottom)
                    self._set_xml_attr(element, "Width", rect.width())
                    self._set_xml_attr(element, "Height", rect.height())
            except Exception:
                pass

            if self.max_depth is not None and depth >= self.max_depth:
                return element

            try:
                children = control.GetChildren()
            except Exception:
                children = []

            for child in children:
                if node_counter[0] >= self.max_nodes:
                    self.last_scan_truncated = True
                    break
                try:
                    child_element = build(child, depth + 1)
                    if child_element is not None:
                        element.append(child_element)
                except Exception:
                    continue

            return element

        self._xml_root = build(self.root_control)
        self._xml_scan_truncated = self.last_scan_truncated
        return self._xml_root

    @staticmethod
    def _set_xml_attr(element, name: str, value):
        """写入 XML 属性"""
        if value is None:
            return
        try:
            value = str(value).replace("\x00", "")
        except Exception:
            return
        if value:
            element.set(name, value)

    # ==================== XML 调试与生成 ====================

    def dump_xml(self, pretty: bool = True, refresh: bool = True) -> str:
        """导出当前 UIA Tree XML"""
        root = self._build_xml_tree(force_rebuild=refresh)
        return etree.tostring(root, pretty_print=pretty, encoding="unicode")

    def save_xml(self, filepath: str, refresh: bool = True):
        """保存 UIA Tree XML 到文件"""
        xml = self.dump_xml(pretty=True, refresh=refresh)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(xml)

    @staticmethod
    def _xpath_literal(value: str) -> str:
        """生成合法 XPath 1.0 字符串字面量，兼容单双引号。"""
        value = str(value)
        if "'" not in value:
            return "'" + value + "'"
        if '"' not in value:
            return '"' + value + '"'
        args = []
        pieces = value.split("'")
        for i, piece in enumerate(pieces):
            if piece:
                args.append("'" + piece + "'")
            if i < len(pieces) - 1:
                args.append('"\'"')
        return "concat(" + ", ".join(args) + ")"

    def get_xpath(self, control: Control, mode: str = "short", max_depth: int = 10) -> str:
        """根据 Control 自动生成 XPath"""
        if not control:
            return ""

        def _get_single_node_xpath(node: Control) -> str:
            try:
                ctype = getattr(node, "ControlTypeName", "Control") or "Control"
            except Exception:
                ctype = "Control"

            if ctype.endswith("Control"):
                ctype = ctype[:-7]

            try:
                aid = (getattr(node, "AutomationId", "") or "").strip()
            except Exception:
                aid = ""

            try:
                name = (getattr(node, "Name", "") or "").strip()
            except Exception:
                name = ""

            try:
                class_name = (getattr(node, "ClassName", "") or "").strip()
            except Exception:
                class_name = ""

            if aid:
                return f"{ctype}[@AutomationId={self._xpath_literal(aid)}]"
            if name:
                return f"{ctype}[@Name={self._xpath_literal(name)}]"
            if class_name:
                return f"{ctype}[@ClassName={self._xpath_literal(class_name)}]"

            return ctype

        if mode == "short":
            node_expr = _get_single_node_xpath(control)
            if "[" not in node_expr:
                try:
                    parent = control.GetParentControl()
                    if parent:
                        parent_expr = _get_single_node_xpath(parent)
                        return f"//{parent_expr}/{node_expr}"
                except Exception:
                    pass
            return f"//{node_expr}"

        parts = []
        current = control
        depth = 0

        while current is not None and depth < max_depth:
            node_expr = _get_single_node_xpath(current)
            parts.insert(0, node_expr)

            try:
                ctype = getattr(current, "ControlTypeName", "")
                if ctype == "WindowControl" and (getattr(current, "Name", "") or getattr(current, "AutomationId", "")):
                    break
            except Exception:
                pass
            try:
                current = current.GetParentControl()
                depth += 1
            except Exception:
                break

        return "//" + "/".join(parts)


# ============================================================
# 全局便捷函数
# ============================================================

def find_by_xpath(xpath: str, root: Optional[Control] = None, max_depth: Optional[int] = None,
                  refresh: bool = False, max_nodes: int = 50000) -> Optional[Control]:
    """使用 XPath 查找第一个控件"""
    return UIXPath(root=root, max_depth=max_depth, max_nodes=max_nodes).find(xpath, refresh=refresh)


def find_all_by_xpath(xpath: str, root: Optional[Control] = None, max_depth: Optional[int] = None,
                      refresh: bool = False, max_nodes: int = 50000) -> List[Control]:
    """使用 XPath 查找所有控件"""
    return UIXPath(root=root, max_depth=max_depth, max_nodes=max_nodes).find_all(xpath, refresh=refresh)


def xpath_exists(xpath: str, root: Optional[Control] = None) -> bool:
    """判断 XPath 是否能找到控件"""
    return find_by_xpath(xpath, root=root) is not None

def dump_ui_xml(root: Optional[Control] = None, filepath: Optional[str] = None, max_depth: Optional[int] = None) -> str:
    """导出 UIA Tree XML"""
    engine = UIXPath(root=root, max_depth=max_depth)
    xml = engine.dump_xml()

    if filepath:
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(xml)

    return xml


if __name__ == "__main__":
    # 获取当前前台窗口
    import winuia as auto
    # window = auto.GetForegroundControl()
    window = auto.WindowControl(ClassName='Chrome_WidgetWin_1', RegexName='.*Google Chrome')
    xpath = UIXPath(window)

    # 1. 查找所有 Button
    buttons = xpath.find_all(".//Button")
    for i, button in enumerate(buttons):
        print(i, button.Name)

    # 2. 精确 Name
    button = xpath.find(".//Button[@Name='确定']")
    if button:
        print("找到确定按钮：", button.Name)

    # 3. contains
    edit = xpath.find(".//Edit[contains(@Name,'用户名')]")
    if edit:
        print("找到用户名输入框：", edit.Name)

    # 4. AutomationId
    edit = xpath.find(".//Edit[@AutomationId='username']")

    # 5. XPath 索引
    item = xpath.find(".//ListItem[3]")
    if item:
        print("第三个 ListItem：", item.Name)

    # 6. 复杂 XPath
    edit = xpath.find(".//Text[@Name='用户名']/following-sibling::Edit[1]")
    if edit:
        print("找到关联 Edit：", edit)
    # 7. and / or
    button = xpath.find(
        ".//Button[@IsEnabled='True' and (@Name='确定' or @Name='确认')]"
    )
    if button:
        print("找到按钮：", button.Name)
    # 8. 导出 XML
    # xpath.save_xml("ui_tree.xml")
    # 9. 自动生成 XPath
    if button:
        print("生成 XPath：")
        print(xpath.get_xpath(button))

    # buttons = xpath.find(xpath1)
    buttons = xpath.find("//Text[contains(@Name, '组合定位示例')]")
    if buttons:
        print(buttons)
        print("找到确定按钮：", buttons.Name)
        print(xpath.get_xpath(buttons, mode='full'))







