# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import ttk
from concurrent.futures import ThreadPoolExecutor
import pythoncom
from pynput import mouse, keyboard
from .winuia import SetDpiAwareness,ControlFromPoint, ControlFromPointDeep, GetRootControl
from .uia_xpath import UIXPath
import time


# ============================================================
# UI Automation Inspector (完整UI树 + 实时搜索 + 横向滚动条 + XPath)
# 鼠标定位 + 祖先链局部显示 + 点击展开 + 后台采集 + 主线程更新界面
# ============================================================

def InspectElement():
    try:
        SetDpiAwareness()
    except Exception:
        pass
    root = tk.Tk()
    root.title("UI Automation Inspector - High Performance")
    root.geometry("1150x720")
    root.minsize(900, 600)

    # ---------------- 美化样式 ----------------
    style = ttk.Style()
    try:
        style.theme_use("clam")
    except Exception:
        pass

    style.configure(
        "Prop.Treeview",
        background="#FFFFFF",
        fieldbackground="#FFFFFF",
        rowheight=24,
        borderwidth=1,
        relief="solid"
    )
    style.configure(
        "Prop.Treeview.Heading",
        background="#E8E8E8",
        foreground="#000000",
        font=("Segoe UI", 9, "bold"),
        relief="groove"
    )

    # 后台线程池
    def init_worker():
        pythoncom.CoInitialize()

    executor = ThreadPoolExecutor(max_workers=2, initializer=init_worker)

    # 状态变量
    inspect_root = None
    xpath_engine = None
    xpath_results = []
    xpath_index = -1
    node_to_element = {}
    highlight_window = None
    ctrl_pressed = False
    is_capturing = False
    search_cache_root = None  # root RuntimeId, not a COM proxy
    search_index = []         # progressively collected {element, name, type, runtime_id}
    search_scan_stack = []
    search_scan_complete = False
    search_scan_truncated = False
    search_scanned_count = 0
    search_request_id = 0
    search_running_request_id = None
    node_runtime_ids = {}
    node_loaded = set()
    node_loading = set()

    # ---------------- 界面主布局 ----------------
    main_paned = ttk.PanedWindow(root, orient=tk.HORIZONTAL)
    main_paned.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

    left_frame = ttk.LabelFrame(main_paned, text="Live Inspect (UI 树)", padding=5)
    right_frame = ttk.LabelFrame(main_paned, text="Inspector & DETAILS", padding=5)

    main_paned.add(left_frame, weight=1)
    main_paned.add(right_frame, weight=1)

    # ---------------- 左侧：UI 树与搜索框 ----------------
    search_frame = ttk.Frame(left_frame)
    search_frame.pack(fill=tk.X, side=tk.TOP, pady=(0, 5))

    search_var = tk.StringVar()
    search_entry = ttk.Entry(search_frame, textvariable=search_var)
    search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)

    search_entry.insert(0, "Search by name and control type")
    search_entry.config(foreground="gray")

    def on_entry_focus_in(event):
        if search_entry.get() == "Search by name and control type":
            search_entry.delete(0, tk.END)
            search_entry.config(foreground="black")

    def on_entry_focus_out(event):
        if not search_entry.get():
            search_entry.insert(0, "Search by name and control type")
            search_entry.config(foreground="gray")

    search_entry.bind("<FocusIn>", on_entry_focus_in)
    search_entry.bind("<FocusOut>", on_entry_focus_out)

    refresh_btn = ttk.Button(search_frame, text="重置缓存", width=8)
    refresh_btn.pack(side=tk.RIGHT, padx=(5, 0))
    search_btn = ttk.Button(search_frame, text="搜索", width=8)
    search_btn.pack(side=tk.RIGHT, padx=(5, 0))

    # UI 树与滚动条容器 (参照 control_window.py 强制触发横向滚动条)
    tree_container = ttk.Frame(left_frame)
    tree_container.pack(fill=tk.BOTH, expand=True)

    tree_scroll_y = ttk.Scrollbar(tree_container, orient=tk.VERTICAL)
    tree_scroll_x = ttk.Scrollbar(tree_container, orient=tk.HORIZONTAL)

    tree = ttk.Treeview(
        tree_container,
        yscrollcommand=tree_scroll_y.set,
        xscrollcommand=tree_scroll_x.set,
        selectmode="browse",
    )
    tree_scroll_y.config(command=tree.yview)
    tree_scroll_x.config(command=tree.xview)

    tree_scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
    tree_scroll_x.pack(side=tk.BOTTOM, fill=tk.X)
    tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    # 设置足够的固定宽度和 stretch=False 保证超长节点触发底部的横向滚动条
    tree.heading("#0", text="控件类型 '名称'", anchor=tk.W)
    tree.column("#0", width=1400, minwidth=700, stretch=False)

    # ---------------- 右侧：XPath 栏与属性列表 ----------------
    xpath_frame = ttk.LabelFrame(right_frame, text="XPath 表达式", padding=5)
    xpath_frame.pack(fill=tk.X, pady=(0, 5))

    xpath_entry = ttk.Entry(xpath_frame)
    xpath_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)

    xpath_find_btn = ttk.Button(xpath_frame, text="查找", width=5)
    xpath_find_btn.pack(side=tk.LEFT, padx=(3, 0))

    xpath_all_btn = ttk.Button(xpath_frame, text="全部", width=5)
    xpath_all_btn.pack(side=tk.LEFT, padx=(3, 0))

    xpath_copy_btn = ttk.Button(xpath_frame, text="复制", width=5)
    xpath_copy_btn.pack(side=tk.LEFT, padx=(3, 0))

    xpath_nav = ttk.Frame(right_frame)
    xpath_nav.pack(fill=tk.X, pady=(0, 5))

    xpath_prev_btn = ttk.Button(xpath_nav, text="◀", width=4)
    xpath_prev_btn.pack(side=tk.LEFT)

    xpath_result_var = tk.StringVar(value="XPath: 0 个结果")
    ttk.Label(xpath_nav, textvariable=xpath_result_var).pack(side=tk.LEFT, padx=8)

    xpath_next_btn = ttk.Button(xpath_nav, text="▶", width=4)
    xpath_next_btn.pack(side=tk.LEFT)

    # 属性列表容器
    prop_container = ttk.Frame(right_frame)
    prop_container.pack(fill=tk.BOTH, expand=True)

    prop_scroll_y = ttk.Scrollbar(prop_container, orient=tk.VERTICAL)
    prop_table = ttk.Treeview(
        prop_container,
        columns=("Property", "Value"),
        show="headings",
        style="Prop.Treeview",
        yscrollcommand=prop_scroll_y.set,
    )
    prop_scroll_y.config(command=prop_table.yview)

    prop_table.heading("Property", text="Property")
    prop_table.heading("Value", text="Value")
    prop_table.column("Property", width=160, anchor=tk.W)
    prop_table.column("Value", width=350, anchor=tk.W)

    prop_table.tag_configure("even", background="#F3F3F3")
    prop_table.tag_configure("odd", background="#FFFFFF")

    prop_scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
    prop_table.pack(fill=tk.BOTH, expand=True)

    # 底部状态栏
    # status_var = tk.StringVar(value="提示：Ctrl + 鼠标左键 点击抓取任意控件")
    status_var = tk.StringVar(value="提示：Ctrl + 鼠标悬停抓取 点击抓取任意控件")
    ttk.Label(root, textvariable=status_var, anchor="w").pack(fill=tk.X, padx=8, pady=(0, 3))

    def set_initial_sash():
        main_paned.update_idletasks()

        # 获取 PanedWindow 实际可用宽度
        total_width = main_paned.winfo_width()

        if total_width <= 1:
            root.after(100, set_initial_sash)
            return

        # 保持原来的初始分隔位置 500
        # 同时确保右侧面板有足够的显示空间
        sash_width = 5
        initial_pos = min(500, total_width - sash_width - 400)
        initial_pos = max(350, initial_pos)

        main_paned.sashpos(0, initial_pos)
    
    root.after(100, set_initial_sash)

    # ---------------- 辅助方法与 XPath 逻辑 ----------------
    def safe_get(element, name, default=""):
        try:
            val = getattr(element, name, default)
            return default if val is None else val
        except Exception:
            return default

    def generate_xpath_light(element, mode='full', max_depth=10):
        return UIXPath().get_xpath(element, mode=mode, max_depth=max_depth)

    property_request_id = 0

    def display_properties(element):
        """属性和 XPath 在后台读取，主线程只渲染结果。"""
        nonlocal property_request_id
        if not element:
            return
        property_request_id += 1
        request_id = property_request_id
        status_var.set("正在后台读取控件属性…")

        def worker():
            try:
                rect = safe_get(element, "BoundingRectangle", None)
                rect_str = f"[l={rect.left},t={rect.top},r={rect.right},b={rect.bottom}]" if rect else "<None>"
                hwnd = safe_get(element, "NativeWindowHandle", 0)
                props = [
                    ("XPath", generate_xpath_light(element)),
                    ("Name", safe_get(element, "Name", "")),
                    ("ControlType", f"{safe_get(element, 'ControlTypeName', '')}({safe_get(element, 'ControlType', '')})"),
                    ("LocalizedControlType", safe_get(element, "LocalizedControlType", "")),
                    ("AutomationId", safe_get(element, "AutomationId", "")),
                    ("ClassName", safe_get(element, "ClassName", "")),
                    ("BoundingRectangle", rect_str),
                    ("IsEnabled", safe_get(element, "IsEnabled", "")),
                    ("IsKeyboardFocusable", safe_get(element, "IsKeyboardFocusable", "")),
                    ("ProcessId", safe_get(element, "ProcessId", "")),
                    ("Handle (HWND)", hex(hwnd or 0)),
                ]
                xpath = str(props[0][1] or "")
                root.after(0, lambda: apply_properties(request_id, props, xpath, (rect.left, rect.top, rect.right, rect.bottom) if rect else None))
            except Exception as exc:
                root.after(0, lambda err=str(exc): status_var.set(f"读取属性失败：{err}"))

        executor.submit(worker)

    def apply_properties(request_id, props, xpath, rect=None):
        if request_id != property_request_id:
            return
        prop_table.delete(*prop_table.get_children())
        for idx, (prop, val) in enumerate(props):
            prop_table.insert("", tk.END, values=(prop, str(val)), tags=("even" if idx % 2 == 0 else "odd",))
        xpath_entry.delete(0, tk.END)
        xpath_entry.insert(0, xpath)
        if rect:
            show_highlight(rect)
        if status_var.get().startswith("正在后台读取控件属性"):
            status_var.set("控件属性已更新")

    def show_highlight(rect):
        nonlocal highlight_window
        try:
            if highlight_window:
                highlight_window.destroy()
        except Exception:
            pass

        if not rect:
            return

        try:
            left, top, right, bottom = rect
            w, h = right - left, bottom - top
            if w <= 2 or h <= 2:
                return

            win = tk.Toplevel(root)
            highlight_window = win
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.geometry(f"{w}x{h}+{left}+{top}")

            try:
                win.configure(bg="magenta")
                win.attributes("-transparentcolor", "magenta")
            except Exception:
                pass

            canvas = tk.Canvas(win, bg="magenta", highlightthickness=0, bd=0)
            canvas.pack(fill=tk.BOTH, expand=True)
            canvas.create_rectangle(2, 2, w - 2, h - 2, outline="red", width=3)
            win.lift()

            root.after(1000, lambda: win.destroy() if win.winfo_exists() else None)
        except Exception:
            pass

    # ---------------- UI 树：后台采集、主线程渲染、按需展开 ----------------
    LOADING_TEXT = "<loading>"

    def runtime_id(element):
        """返回可比较的 UIA RuntimeId；失败时返回 None。只能在工作线程调用。"""
        try:
            value = element.GetRuntimeId()
            return tuple(value) if value is not None else None
        except Exception:
            return None

    def collect_node_info(element, include_rect=False, include_runtime_id=True):
        """在工作线程读取节点显示所需属性，避免 Tk 主线程触碰 UIA。"""
        c_type = str(safe_get(element, "LocalizedControlType", "") or
                     safe_get(element, "ControlTypeName", "") or "")
        c_name = str(safe_get(element, "Name", "") or "")
        label = f"{c_type} '{c_name}'" if c_name else (c_type or "<未命名控件>")
        rect_value = None
        if include_rect:
            rect = safe_get(element, "BoundingRectangle", None)
            try:
                if rect:
                    rect_value = (rect.left, rect.top, rect.right, rect.bottom)
            except Exception:
                pass
        return {
            "element": element,
            "label": label,
            "name": c_name,
            "control_type": c_type,
            "runtime_id": runtime_id(element) if include_runtime_id else None,
            "rect": rect_value,
        }

    def collect_ancestor_path(target):
        """只沿 GetParentControl() 取祖先链，不枚举任何兄弟节点。工作线程调用。"""
        path = []
        curr = target
        for _ in range(128):
            if curr is None:
                break
            path.append(collect_node_info(curr, include_rect=True))
            try:
                curr = curr.GetParentControl()
            except Exception:
                break
        path.reverse()
        if not path:
            return [], None

        root_info = None
        for info in path:
            elem = info["element"]
            if (safe_get(elem, "ControlTypeName", "") == "Window" and
                    safe_get(elem, "ClassName", "") != "#32769"):
                root_info = info
                break
        if root_info is None:
            root_info = path[0]
        # 只保留根窗口到目标的路径，避免把桌面/其他无关祖先放进树。
        root_id = root_info.get("runtime_id")
        root_pos = next((i for i, info in enumerate(path)
                         if root_id is not None and info.get("runtime_id") == root_id), 0)
        return path[root_pos:], root_info

    def _rect_tuple(element):
        """读取 UIA 元素矩形；仅在后台线程调用。"""
        rect = safe_get(element, "BoundingRectangle", None)
        try:
            if rect is None:
                return None
            values = (float(rect.left), float(rect.top), float(rect.right), float(rect.bottom))
            if values[2] <= values[0] or values[3] <= values[1]:
                return None
            return values
        except Exception:
            return None

    def _point_in_rect(rect, x, y):
        if not rect:
            return False
        left, top, right, bottom = rect
        return left - 1 <= x <= right + 1 and top - 1 <= y <= bottom + 1

    def descend_to_point(target, x, y, max_depth=32, max_children_per_level=1200):
        """沿着包含鼠标坐标的直接子节点向下细化，避免递归扫描整棵 UIA 树。"""
        current = target
        descended = 0
        seen_ids = set()
        diagnostics = []
        for _ in range(max_depth):
            try:
                current_id = runtime_id(current)
                if current_id is not None:
                    if current_id in seen_ids:
                        diagnostics.append("检测到重复 RuntimeId，停止向下查找")
                        break
                    seen_ids.add(current_id)
            except Exception:
                pass
            try:
                children = current.GetChildren()
            except Exception as exc:
                diagnostics.append(f"读取子控件失败：{exc}")
                break
            if not children:
                break
            best_child = None
            best_area = None
            checked = 0
            for child in children:
                checked += 1
                if checked > max_children_per_level:
                    diagnostics.append(f"某层子控件超过 {max_children_per_level} 个，已停止该层扫描")
                    break
                rect = _rect_tuple(child)
                if not _point_in_rect(rect, x, y):
                    continue
                left, top, right, bottom = rect
                area = (right-left) * (bottom-top)
                # 更小矩形通常更具体；面积相同时偏向后出现的候选。
                if best_child is None or best_area is None or area <= best_area:
                    best_child, best_area = child, area
            if best_child is None:
                break
            try:
                child_id = runtime_id(best_child)
                current_id = runtime_id(current)
                if child_id is not None and child_id == current_id:
                    diagnostics.append("子控件与当前控件 RuntimeId 相同，停止向下查找")
                    break
            except Exception:
                pass
            current = best_child
            descended += 1
        return current, descended, diagnostics

    def add_loading_placeholder(node_id):
        if not tree.get_children(node_id):
            tree.insert(node_id, tk.END, text=LOADING_TEXT)
            return
        if not any(tree.item(child_id, "text") == LOADING_TEXT
                   for child_id in tree.get_children(node_id)):
            tree.insert(node_id, tk.END, text=LOADING_TEXT)

    def render_path(path, root_info, status_text):
        """只渲染后台采集好的路径数据；本函数不读取 UIA 属性。必须在 Tk 主线程调用。"""
        nonlocal inspect_root, xpath_engine, search_cache_root
        nonlocal search_index, search_scan_stack, search_scan_complete
        nonlocal search_scan_truncated, search_scanned_count
        tree.delete(*tree.get_children())
        node_to_element.clear()
        node_runtime_ids.clear()
        node_loaded.clear()
        node_loading.clear()
        xpath_engine = None
        if not path:
            status_var.set(status_text)
            return

        inspect_root = root_info["element"] if root_info else path[0]["element"]
        root_id = root_info.get("runtime_id") if root_info else path[0].get("runtime_id")
        if search_cache_root != root_id:
            # 换窗口后丢弃旧窗口的索引；新搜索会渐进式重建。
            search_cache_root = None
            search_index.clear()
            search_scan_stack.clear()
            search_scan_complete = False
            search_scan_truncated = False
            search_scanned_count = 0

        parent_id = ""
        target_id = None
        path_node_ids = []
        for idx, info in enumerate(path):
            node_id = tree.insert(parent_id, tk.END, text=info["label"])
            path_node_ids.append(node_id)
            node_to_element[node_id] = info["element"]
            node_runtime_ids[node_id] = info.get("runtime_id")
            if idx < len(path) - 1:
                tree.item(node_id, open=True)
            else:
                target_id = node_id
            parent_id = node_id
        # 路径节点先插入，再补占位符，保证真实祖先路径显示在兄弟占位符之前。
        for node_id in path_node_ids:
            add_loading_placeholder(node_id)

        if target_id:
            tree.selection_set(target_id)
            tree.focus(target_id)
            tree.see(target_id)
            display_properties(path[-1]["element"])
            if path[-1].get("rect"):
                show_highlight(path[-1]["rect"])
            status_var.set(status_text or f"成功定位控件：{path[-1]['label']}")

    def update_ui_tree(path, root_info):
        """兼容旧命名：接收后台整理好的祖先路径，不再同步遍历 UIA。"""
        render_path(path, root_info, f"成功定位控件：{path[-1]['label']}" if path else "未能定位控件")

    def find_window_by_pid(pid):
        desktop = GetRootControl()
        results = []

        def walk(control, depth=0):
            if control is None or depth > 8:
                return
            try:
                if control.ControlTypeName == 'WindowControl':
                    if control.ProcessId == pid:
                        results.append(control)
            except Exception:
                pass

            try:
                for child in control.GetChildren():
                    walk(child, depth + 1)
            except Exception:
                pass

        walk(desktop)
        return results

    def find_window_control_by_pid(pid, x=None, y=None):
        windows = find_window_by_pid(pid)
        if not windows:
            return None

        # 如果提供了鼠标坐标，优先选择矩形包含鼠标位置的窗口
        if x is not None and y is not None:
            candidates = []
            for win in windows:
                try:
                    rect = win.BoundingRectangle
                    if rect.left <= x < rect.right and rect.top <= y < rect.bottom:
                        candidates.append(win)
                except Exception:
                    continue

            if candidates:
                # 多个窗口都包含坐标时，优先选择面积较小的窗口
                return min(candidates,
                    key=lambda win: (win.BoundingRectangle.right - win.BoundingRectangle.left
                                    ) * (win.BoundingRectangle.bottom - win.BoundingRectangle.top))

        # 没有坐标匹配时，优先选择有名称且矩形有效的窗口
        valid = []
        for win in windows:
            try:
                rect = win.BoundingRectangle
                width = rect.right - rect.left
                height = rect.bottom - rect.top

                if width > 0 and height > 0 and win.Name:
                    valid.append(win)
            except Exception:
                continue
        return valid[0] if len(valid) == 1 else None

    def process_capture(x, y):
        nonlocal is_capturing
        try:
            # 先按坐标获取初始控件，再沿命中坐标逐层细化到更具体的子控件。
            hit_target = ControlFromPoint(int(x), int(y))
            if not hit_target:
                root.after(0, lambda: status_var.set("未能定位鼠标下的控件"))
                return
            if not hit_target.GetChildren() and not hit_target.Name:
                # 获取原始控件所属进程
                pid = hit_target.ProcessId
                # 查找该进程对应的 WindowControl
                window = find_window_control_by_pid(pid, x, y)
                if window:
                    # root.after(0, lambda: status_var.set("无法找到对应的窗口根节点"))
                    # return
                    # 从窗口根节点进行深度定位
                    target = ControlFromPointDeep(x, y, window)
                    if not target:
                        # root.after(0, lambda: status_var.set("未能定位鼠标下的控件"))
                        # return
                        target = hit_target
                else:
                    target = hit_target
            else:
                target = hit_target

            refined_target, descended, diagnostics = descend_to_point(target, int(x), int(y))
            path, root_info = collect_ancestor_path(refined_target)
            if not path:
                root.after(0, lambda: status_var.set("已取得 UIA 控件，但无法构建祖先路径"))
                return
            target_name = path[-1].get("label", "<未命名控件>")
            if descended:
                message = f"定位成功：向下细化 {descended} 层，目标为 {target_name}"
            else:
                message = f"已定位初始控件：{target_name}（未找到矩形包含鼠标的更深层子控件）"
            if diagnostics:
                message += "；" + "；".join(diagnostics[:2])
            root.after(0, render_path, path, root_info, message)
        except Exception as exc:
            root.after(0, lambda err=str(exc): status_var.set(f"抓取出错：{err}"))
        finally:
            is_capturing = False

    def populate_node(tree_item_id, element):
        """点击展开后才在后台读取该节点的直接子节点；不探测每个子节点的孩子。"""
        if tree_item_id in node_loaded or tree_item_id in node_loading:
            return
        if not tree.exists(tree_item_id):
            return
        node_loading.add(tree_item_id)
        # 移除旧占位符，显示采集中状态。保留祖先路径中已存在的真实子节点。
        for child_id in tree.get_children(tree_item_id):
            if tree.item(child_id, "text") == LOADING_TEXT:
                tree.delete(child_id)
        loading_id = tree.insert(tree_item_id, tk.END, text="正在加载…")

        def worker():
            try:
                children = element.GetChildren()
                child_infos = [collect_node_info(child) for child in (children or [])]
                root.after(0, apply_children, tree_item_id, loading_id, child_infos, None)
            except Exception as exc:
                root.after(0, apply_children, tree_item_id, loading_id, [], str(exc))

        executor.submit(worker)

    def apply_children(parent_id, loading_id, child_infos, error):
        if not tree.exists(parent_id):
            node_loading.discard(parent_id)
            return
        if tree.exists(loading_id):
            tree.delete(loading_id)
        node_loading.discard(parent_id)
        node_loaded.add(parent_id)
        if error:
            status_var.set(f"展开控件失败：{error}")
            return

        existing_ids = {
            node_runtime_ids.get(child_id)
            for child_id in tree.get_children(parent_id)
            if child_id in node_to_element and node_runtime_ids.get(child_id) is not None
        }
        for info in child_infos:
            rid = info.get("runtime_id")
            if rid is not None and rid in existing_ids:
                continue
            child_id = tree.insert(parent_id, tk.END, text=info["label"])
            node_to_element[child_id] = info["element"]
            node_runtime_ids[child_id] = rid
            existing_ids.add(rid)
            # 不调用 child.GetChildren() 探测叶子，避免每个子节点额外一次 UIA 往返。
            add_loading_placeholder(child_id)
        if not child_infos:
            status_var.set("该控件没有可展开的子控件")

    # ---------------- 后台搜索：分批扫描，命中即停，索引逐步复用 ----------------
    def build_search_path(match_element, root_element):
        """在后台线程获取匹配控件的祖先链，并裁剪到当前搜索根。"""
        path = []
        curr = match_element
        root_id = runtime_id(root_element)
        for _ in range(128):
            if curr is None:
                break
            path.append(collect_node_info(curr, include_rect=True))
            curr_id = path[-1].get("runtime_id")
            if root_id is not None and curr_id == root_id:
                break
            if curr is root_element:
                break
            try:
                curr = curr.GetParentControl()
            except Exception:
                break
        path.reverse()
        if root_id is not None:
            root_pos = next((i for i, info in enumerate(path)
                             if info.get("runtime_id") == root_id), None)
            if root_pos is not None:
                path = path[root_pos:]
        return path

    def search_worker(query, root_element, request_id):
        """每轮最多扫描 600 个节点/约 0.25 秒；找到即返回，未命中则继续下一批。"""
        nonlocal search_cache_root, search_index, search_scan_stack
        nonlocal search_scan_complete, search_scan_truncated, search_scanned_count
        try:
            root_id = runtime_id(root_element)
            if request_id != search_request_id:
                return
            if search_cache_root != root_id:
                search_cache_root = root_id
                search_index = []
                search_scan_stack = [(root_element, 0)]
                search_scan_complete = False
                search_scan_truncated = False
                search_scanned_count = 0

            q = query.casefold()
            match_info = next((item for item in search_index
                               if q in item["name"].casefold() or
                                  q in item["control_type"].casefold()), None)
            if match_info is None and not search_scan_complete:
                started = time.monotonic()
                batch_count = 0
                max_batch_nodes = 600
                max_nodes = 15000
                max_depth = 64
                while search_scan_stack and batch_count < max_batch_nodes and (time.monotonic() - started) < 0.25:
                    if request_id != search_request_id:
                        return
                    element, depth = search_scan_stack.pop()
                    info = collect_node_info(element, include_rect=False, include_runtime_id=False)
                    # 搜索索引只读取 Name/类型，不额外读取矩形和 RuntimeId，减少 UIA 往返。
                    record = {
                        "element": element,
                        "name": info["name"],
                        "control_type": info["control_type"],
                        "runtime_id": info["runtime_id"],
                    }
                    search_index.append(record)
                    search_scanned_count += 1
                    batch_count += 1
                    if q in record["name"].casefold() or q in record["control_type"].casefold():
                        match_info = record
                        break
                    if depth >= max_depth:
                        search_scan_truncated = True
                        continue
                    try:
                        children = element.GetChildren()
                    except Exception:
                        children = []
                    for child in reversed(list(children or [])):
                        search_scan_stack.append((child, depth + 1))
                    if search_scanned_count >= max_nodes:
                        if search_scan_stack:
                            search_scan_truncated = True
                        search_scan_stack.clear()
                        break
                if not search_scan_stack:
                    search_scan_complete = True

            if match_info is not None:
                path = build_search_path(match_info["element"], root_element)
                root_info = next((info for info in path
                                  if info.get("runtime_id") == root_id), path[0] if path else None)
                def apply_match():
                    if request_id != search_request_id:
                        return
                    render_path(path, root_info, f"已找到并定位：{path[-1]['label']}" if path else f"未查到：{query}")
                    if search_scan_truncated:
                        status_var.set(f"已找到并定位；索引已扫描 {search_scanned_count} 个节点，达到扫描限制，部分控件可能未覆盖")
                    finish_search_request(request_id)
                root.after(0, apply_match)
                return

            if search_scan_complete:
                suffix = "（已达到扫描上限，部分控件可能未覆盖）" if search_scan_truncated else ""
                def finish_not_found():
                    if request_id != search_request_id:
                        return
                    status_var.set(f"未查到：{query}{suffix}")
                    finish_search_request(request_id)
                root.after(0, finish_not_found)
            else:
                def continue_search():
                    if request_id != search_request_id:
                        return
                    status_var.set(f"正在搜索：{query}（已扫描 {search_scanned_count} 个控件…）")
                    root.after(10, submit_search_batch, query, root_element, request_id)
                root.after(0, continue_search)
        except Exception as exc:
            def fail_search(err=str(exc)):
                if request_id == search_request_id:
                    status_var.set(f"搜索失败：{err}")
                    finish_search_request(request_id)
            root.after(0, fail_search)

    def finish_search_request(request_id):
        """在 Tk 主线程结束一次搜索，并确保搜索按钮恢复可用。"""
        nonlocal search_running_request_id
        if search_running_request_id == request_id:
            search_running_request_id = None
            search_btn.config(state=tk.NORMAL)

    def recover_search_timeout(request_id, query):
        """UIA/COM 调用长时间不返回时，解除按钮锁定并使旧请求失效。"""
        nonlocal search_request_id, search_running_request_id
        if request_id != search_request_id or search_running_request_id != request_id:
            return
        # 使迟到的工作线程结果失效。不能强制终止底层 COM 调用，但不会再锁住 UI。
        search_request_id += 1
        search_running_request_id = None
        search_btn.config(state=tk.NORMAL)
        status_var.set(
            f"搜索超时：{query}（UIA 调用超过 15 秒未返回，已恢复搜索按钮；"
            "可重试或重置缓存）"
        )

    def submit_search_batch(query, root_element, request_id):
        """提交下一批扫描；提交失败时也必须恢复按钮。"""
        try:
            executor.submit(search_worker, query, root_element, request_id)
        except Exception as exc:
            error_text = str(exc)
            def report_submit_error():
                if request_id == search_request_id:
                    status_var.set(f"搜索启动失败：{error_text}")
                    finish_search_request(request_id)
            root.after(0, report_submit_error)

    def search_tree(event=None):
        nonlocal search_request_id, search_running_request_id
        query = search_var.get().strip()
        if not query or query.casefold() == "search by name and control type":
            status_var.set("请输入要搜索的 Name 或控件类型")
            search_entry.focus_set()
            return
        if inspect_root is None:
            status_var.set("请先按住 Ctrl 悬停在目标窗口控件上，建立待搜索的窗口")
            return
        search_request_id += 1
        request_id = search_request_id
        search_running_request_id = request_id
        status_var.set(f"正在搜索：{query} …")
        search_btn.config(state=tk.DISABLED)
        # 即使某个 UIA Provider 的 COM 调用卡住，也能在主线程恢复按钮。
        root.after(15000, recover_search_timeout, request_id, query)
        submit_search_batch(query, inspect_root, request_id)

    search_btn.config(command=search_tree)
    search_entry.bind("<Return>", search_tree)

    # ---------------- UI 树与属性栏交互绑定 ----------------
    def on_tree_select(event):
        selected_items = tree.selection()
        if selected_items:
            item_id = selected_items[0]
            element = node_to_element.get(item_id)
            if element:
                display_properties(element)

    tree.bind("<<TreeviewSelect>>", on_tree_select)

    def on_tree_open(event):
        item_id = tree.focus()
        element = node_to_element.get(item_id)
        if element:
            populate_node(item_id, element)

    tree.bind("<<TreeviewOpen>>", on_tree_open)

    # ---------------- 右键复制 XPath 菜单 ----------------
    tree_menu = tk.Menu(tree, tearoff=0)

    def copy_tree_xpath():
        selected = tree.selection()
        if not selected:
            return
        elem = node_to_element.get(selected[0])
        if not elem:
            return
        status_var.set("正在后台生成 XPath…")
        def worker():
            try:
                xpath = str(generate_xpath_light(elem) or "")
                def apply_copy():
                    if xpath:
                        root.clipboard_clear()
                        root.clipboard_append(xpath)
                        status_var.set("已复制当前控件 XPath 到剪贴板！")
                    else:
                        status_var.set("未能生成当前控件 XPath")
                root.after(0, apply_copy)
            except Exception as exc:
                root.after(0, lambda err=str(exc): status_var.set(f"复制 XPath 失败：{err}"))
        executor.submit(worker)

    tree_menu.add_command(label="📋 复制该控件 XPath", command=copy_tree_xpath)

    def on_tree_right_click(event):
        item = tree.identify_row(event.y)
        if item:
            tree.selection_set(item)
            tree_menu.post(event.x_root, event.y_root)

    tree.bind("<Button-3>", on_tree_right_click)

    prop_menu = tk.Menu(prop_table, tearoff=0)

    def copy_prop_val():
        selected = prop_table.selection()
        if selected:
            item_values = prop_table.item(selected[0], "values")
            name = item_values[0]  # 属性名
            val = item_values[1]  # 属性值

            # 拼接格式：属性名: 属性值 (也可以根据需要改成 name = val 或 name: val)
            result = f"{name}='{val}'"

            root.clipboard_clear()
            root.clipboard_append(result)
            status_var.set(f"已复制: {result}")

    # 右键菜单文案同步更新
    prop_menu.add_command(label="📋 复制属性名和值", command=copy_prop_val)
    
    def on_prop_right_click(event):
        item = prop_table.identify_row(event.y)
        if item:
            prop_table.selection_set(item)
            prop_menu.post(event.x_root, event.y_root)

    prop_table.bind("<Button-3>", on_prop_right_click)

    # ---------------- XPath 查询方法 ----------------
    def run_xpath(find_all=False):
        nonlocal xpath_engine
        expression = xpath_entry.get().strip()
        if not expression or not inspect_root:
            return

        xpath_result_var.set("XPath: 查询中...")

        def worker():
            nonlocal xpath_engine
            try:
                if xpath_engine is None:
                    xpath_engine = UIXPath(root=inspect_root, max_depth=10, cache=True)

                results = xpath_engine.find_all(expression) if find_all else ([xpath_engine.find_first(expression)] if xpath_engine.find_first(expression) else [])
                root.after(0, xpath_finished, results)
            except Exception as e:
                root.after(0, xpath_error, str(e))

        executor.submit(worker)

    def xpath_finished(results):
        nonlocal xpath_results, xpath_index
        xpath_results = [r for r in results if r is not None]
        xpath_index = 0 if xpath_results else -1
        count = len(xpath_results)

        if not count:
            xpath_result_var.set("XPath: 0 个结果")
            status_var.set("未匹配到 XPath 控件")
            return

        xpath_result_var.set(f"XPath: {count} 个结果 | 1/{count}")
        show_xpath_result(xpath_index)

    def xpath_error(error):
        nonlocal xpath_results, xpath_index
        xpath_results = []
        xpath_index = -1
        xpath_result_var.set("XPath: 查询失败")
        status_var.set(f"XPath 错误: {error}")

    def show_xpath_result(index):
        if not xpath_results or index < 0 or index >= len(xpath_results):
            return
        element = xpath_results[index]
        display_properties(element)

    def xpath_previous():
        nonlocal xpath_index
        if xpath_results:
            xpath_index = (xpath_index - 1) % len(xpath_results)
            xpath_result_var.set(f"XPath: {len(xpath_results)} 个结果 | {xpath_index + 1}/{len(xpath_results)}")
            show_xpath_result(xpath_index)

    def xpath_next():
        nonlocal xpath_index
        if xpath_results:
            xpath_index = (xpath_index + 1) % len(xpath_results)
            xpath_result_var.set(f"XPath: {len(xpath_results)} 个结果 | {xpath_index + 1}/{len(xpath_results)}")
            show_xpath_result(xpath_index)

    def copy_xpath():
        val = xpath_entry.get()
        if val:
            root.clipboard_clear()
            root.clipboard_append(val)
            status_var.set("XPath 已复制到剪贴板")

    def reset_search_cache():
        nonlocal search_cache_root, search_index, search_request_id, search_running_request_id
        nonlocal search_scan_stack, search_scan_complete, search_scan_truncated, search_scanned_count
        search_cache_root = None
        search_index = []
        search_scan_stack = []
        search_scan_complete = False
        search_scan_truncated = False
        search_scanned_count = 0
        search_request_id += 1
        search_running_request_id = None
        search_btn.config(state=tk.NORMAL)
        status_var.set("搜索缓存已清空；下次搜索将分批重新扫描当前窗口")
    refresh_btn.config(command=reset_search_cache)
    xpath_find_btn.config(command=lambda: run_xpath(False))
    xpath_all_btn.config(command=lambda: run_xpath(True))
    xpath_copy_btn.config(command=copy_xpath)
    xpath_prev_btn.config(command=xpath_previous)
    xpath_next_btn.config(command=xpath_next)
    xpath_entry.bind("<Return>", lambda e: run_xpath(False))

    # ---------------- 后台快捷键与鼠标监听 ----------------
    def on_key_press(key):
        nonlocal ctrl_pressed
        if key in (keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r):
            ctrl_pressed = True

    def on_key_release(key):
        nonlocal ctrl_pressed
        if key in (keyboard.Key.ctrl, keyboard.Key.ctrl_l, keyboard.Key.ctrl_r):
            ctrl_pressed = False

    def on_click(x, y, button, pressed):
        nonlocal is_capturing
        if pressed and button == mouse.Button.left and ctrl_pressed:
            if is_capturing:
                return
            is_capturing = True
            root.after(0, lambda: status_var.set("正在定位控件与抓取全窗口 UI 树..."))
            executor.submit(process_capture, x, y)

    key_listener = keyboard.Listener(on_press=on_key_press, on_release=on_key_release)
    # mouse_listener = mouse.Listener(on_click=on_click)

    # 修改变量定义
    last_hover_time = 0
    hover_target_pos = None
    def on_mouse_move(x, y):
        nonlocal last_hover_time, hover_target_pos, is_capturing
        # 只有当按住 Ctrl 键且当前未在处理抓取时触发
        if ctrl_pressed and not is_capturing:
            current_time = time.time()
            # 记录位置变更
            if hover_target_pos is None or abs(x - hover_target_pos[0]) > 5 or abs(y - hover_target_pos[1]) > 5:
                hover_target_pos = (x, y)
                last_hover_time = current_time
            # 悬停超过 0.4 秒自动抓取，不触发任何点击
            elif current_time - last_hover_time > 0.4:
                is_capturing = True
                root.after(0, lambda: status_var.set("悬停识别：正在抓取控件 UI 树..."))
                executor.submit(process_capture, x, y)
                last_hover_time = current_time + 10  # 防止重复抓取
    # 创建并启动新的 Mouse 监听器
    mouse_listener = mouse.Listener(on_move=on_mouse_move)  # 移除 on_click 绑定

    key_listener.start()
    mouse_listener.start()

    def on_closing():
        try:
            key_listener.stop()
            mouse_listener.stop()
            executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_closing)
    root.mainloop()


if __name__ == "__main__":
    InspectElement()








