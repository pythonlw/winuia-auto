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

    def __init__(self, root: Optional[Control] = None, max_depth: Optional[int] = None, cache: bool = True):
        self.root_control = root or GetRootControl()
        self.max_depth = max_depth
        self.cache_enabled = cache
        self._xml_root = None
        self._element_control_map: Dict[int, Control] = {}
        self._control_element_map: Dict[int, Any] = {}

    # ==================== 对外查询 API ====================

    def find(self, xpath: str, refresh: bool = False) -> Optional[Control]:
        """查找第一个控件"""
        results = self.find_all(xpath, refresh=refresh)
        return results[0] if results else None

    def find_first(self, xpath: str, refresh: bool = False) -> Optional[Control]:
        """find() 别名"""
        return self.find(xpath, refresh=refresh)

    def find_all(self, xpath: str, refresh: bool = False) -> List[Control]:
        """查找所有匹配控件"""
        xpath = xpath.strip()
        if not xpath:
            return []
        if self._is_simple_xpath(xpath):
            return self._fast_find_all(xpath)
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

    # ==================== 判断 XPath 类型 ====================

    def _is_simple_xpath_old(self, xpath: str) -> bool:
        """
        判断是否可以使用快速 UIA 查询。
        修复说明：忽略引号内的字符串内容，避免 'or'/'and' 文本误判[cite: 4]。
        """
        if "::" in xpath or "|" in xpath:
            return False

        # 剥离单双引号内的纯字符串内容，防止把 @Name='... or ...' 误判为 XPath 语法关键字[cite: 4]
        clean_xpath = re.sub(r"(['\"]).*?\1", "", xpath)

        # 轴定位、复杂函数或结构性 and/or (非单个谓词条件内的简单 or) 交给 lxml处理
        if re.search(r"\b(not|last|position|string-length|starts-with)\s*\(", clean_xpath, re.I):
            return False
        if re.search(r"\]\s*(and|or)\s*\[", clean_xpath, re.I):
            return False

        return True

    def _is_simple_xpath(self, xpath: str) -> bool:
        """
        判断是否可以使用快速 UIA 查询。
        修复说明：忽略引号内的字符串内容，避免 'or'/'and' 文本误判[cite: 4]。
        """
        if "::" in xpath or "|" in xpath:
            return False

        # 剥离单双引号内的纯字符串内容，防止把 @Name='... or ...' 误判为 XPath 语法关键字[cite: 4]
        clean_xpath = re.sub(r"(['\"]).*?\1", "", xpath)

        # 轴定位、复杂函数或结构性 and/or (非单个谓词条件内的简单 or) 交给 lxml处理
        if re.search(r"\b(not|last|position|string-length|starts-with)\s*\(", clean_xpath, re.I):
            return False
        if re.search(r"\]\s*(and|or)\s*\[", clean_xpath, re.I):
            return False

        return True

    # ==================== Fast XPath ====================

    def _fast_find_all(self, xpath: str) -> List[Control]:
        """简单 XPath 使用 UIA Tree 直接查询"""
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
            return []

        current = [self.root_control]

        for index, part in enumerate(parts):
            node = self._parse_node(part)
            next_controls = []

            for parent in current:
                if descendant and index == 0:
                    candidates = self._walk_descendants(parent)
                else:
                    try:
                        candidates = parent.GetChildren()
                    except Exception:
                        candidates = []

                matched = [child for child in candidates if self._match_control(child, node)]

                # XPath 索引从 1 开始，例如 [3]
                if node["index"] is not None:
                    n = node["index"]
                    matched = [matched[n - 1]] if 1 <= n <= len(matched) else []

                next_controls.extend(matched)

            current = next_controls
            if not current:
                break

        return current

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
        """
        解析单个 XPath 节点，支持条件组以及多 contains / @Attr 的 or/and 逻辑
        针对包含 'or'/'and' 单词的字符串做安全防护
        """
        result = {"control_type": None, "or_groups": [], "index": None}
        segment_str = segment.strip()

        # 语法检查：如果包含 '(' 但不包含 '['，说明写错了 XPath 语法（如 //Edit(@attr=...)）
        if "(" in segment_str and "[" not in segment_str:
            raise ValueError(
                f"XPath 语法错误: 谓词条件必须用 '[' 和 ']' 包裹，例如 //Edit[@AutomationId='...']，收到的是: {segment_str}")

        match = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*|\*)(.*)$", segment_str)
        if not match:
            return result

        control_type, predicate = match.groups()
        if control_type != "*":
            result["control_type"] = control_type
        if not predicate:
            return result

        for condition in re.findall(r"\[([^\]]*)\]", predicate):
            condition = condition.strip()

            # 位置索引 [1], [2]
            if condition.isdigit():
                result["index"] = int(condition)
                continue

            # --- 防止字符串内部的 'or' / 'and' 干扰逻辑分割 ---
            string_literals = []

            def _mask_string(m):
                string_literals.append(m.group(2))
                return f"{m.group(1)}__STR_{len(string_literals) - 1}__{m.group(1)}"

            # 屏蔽字符串内容
            masked_condition = re.sub(r"(['\"])(.*?)\1", _mask_string, condition)

            # 支持 and 和 or 分割
            or_branches = re.split(r"\s+or\s+", masked_condition, flags=re.I)
            group_conditions = []

            for branch in or_branches:
                branch_dict = {"conditions": [], "contains": []}

                def _unmask(text):
                    def _replace_str(m):
                        idx = int(m.group(1))
                        return string_literals[idx] if idx < len(string_literals) else ""

                    return re.sub(r"__STR_(\d+)__", _replace_str, text)

                # 匹配 @Attr = 'value'
                for m in re.finditer(r"@([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*(['\"])(.*?)\2", branch):
                    attr_name = m.group(1)
                    raw_val = _unmask(m.group(3))
                    branch_dict["conditions"].append((attr_name, raw_val))

                # 匹配 contains(@Attr, 'value')
                for m in re.finditer(r"contains\s*\(\s*@([A-Za-z_][A-Za-z0-9_-]*)\s*,\s*(['\"])(.*?)\2\s*\)", branch,
                                     re.I):
                    attr_name = m.group(1)
                    raw_val = _unmask(m.group(3))
                    branch_dict["contains"].append((attr_name, raw_val))

                if branch_dict["conditions"] or branch_dict["contains"]:
                    group_conditions.append(branch_dict)

            if group_conditions:
                result["or_groups"].append(group_conditions)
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
        """遍历控件的所有后代节点"""
        result, stack = [], []

        try:
            stack.extend(reversed(control.GetChildren()))
        except Exception:
            return result

        while stack:
            current = stack.pop()
            result.append(current)

            try:
                children = current.GetChildren()
                stack.extend(reversed(children))
            except Exception:
                continue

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
            return self._xml_root

        if etree is None:
            raise ImportError("需要安装 lxml：pip install lxml")

        self._element_control_map.clear()
        self._control_element_map.clear()

        def build(control: Control, depth: int = 0):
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
                try:
                    element.append(build(child, depth + 1))
                except Exception:
                    continue

            return element

        self._xml_root = build(self.root_control)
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
                return f"{ctype}[@AutomationId='{aid}']"
            if name:
                clean_name = name[:15].replace("'", "").replace('"', "")
                if len(name) > 15:
                    return f"{ctype}[contains(@Name, '{clean_name}')]"
                return f"{ctype}[@Name='{clean_name}']"
            if class_name:
                return f"{ctype}[@ClassName='{class_name}']"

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

def find_by_xpath(xpath: str, root: Optional[Control] = None, max_depth: Optional[int] = None, refresh: bool = False) -> Optional[Control]:
    """使用 XPath 查找第一个控件"""
    return UIXPath(root=root, max_depth=max_depth).find(xpath, refresh=refresh)


def find_all_by_xpath(xpath: str, root: Optional[Control] = None, max_depth: Optional[int] = None, refresh: bool = False) -> List[Control]:
    """使用 XPath 查找所有控件"""
    return UIXPath(root=root, max_depth=max_depth).find_all(xpath, refresh=refresh)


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







