# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import ttk
from concurrent.futures import ThreadPoolExecutor
import pythoncom
from .winuia import SetDpiAwareness,ControlFromPoint
from pynput import mouse, keyboard
from .uia_xpath import UIXPath
import time


# ============================================================
# UI Automation Inspector (完整UI树 + 实时搜索 + 横向滚动条 + XPath)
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
        main_paned.sashpos(0, 500)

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

    def display_properties(element):
        for item in prop_table.get_children():
            prop_table.delete(item)

        if not element:
            return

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

        for idx, (prop, val) in enumerate(props):
            tag = "even" if idx % 2 == 0 else "odd"
            prop_table.insert("", tk.END, values=(prop, str(val)), tags=(tag,))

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

    # ---------------- UI 树生成核心 (完美的 control_window.py 模式) ----------------
    def populate_node_old(tree_item_id, element):
        """按需展开加载子节点"""
        if tree.get_children(tree_item_id):
            first_child = tree.get_children(tree_item_id)[0]
            if tree.item(first_child, "text") != "<loading>":
                return
            tree.delete(first_child)

        try:
            children = element.GetChildren()
            for child in children:
                c_type = safe_get(child, "LocalizedControlType", "") or safe_get(child, "ControlTypeName", "")
                c_name = safe_get(child, "Name", "")
                label = f"{c_type} '{c_name}'" if c_name else f"{c_type}"

                child_node_id = tree.insert(tree_item_id, tk.END, text=label)
                node_to_element[child_node_id] = child

                if child.GetChildren():
                    tree.insert(child_node_id, tk.END, text="<loading>")
        except Exception:
            pass

    def populate_node(tree_item_id, element):
        """展开加载子节点，避免重复添加"""
        # 检查是否已包含真实的子节点（防止重复 populate）
        existing_children = tree.get_children(tree_item_id)
        if existing_children:
            first_child = existing_children[0]
            if tree.item(first_child, "text") != "<loading>":
                return  # 已经加载过了，直接返回，不再重复 GetChildren[cite: 2]
            tree.delete(first_child)

        try:
            children = element.GetChildren()  # 或者改用 ControlView 过滤后的子节点[cite: 2]
            for child in children:
                c_type = safe_get(child, "LocalizedControlType", "") or safe_get(child, "ControlTypeName", "")
                c_name = safe_get(child, "Name", "")
                label = f"{c_type} '{c_name}'" if c_name else f"{c_type}"

                child_node_id = tree.insert(tree_item_id, tk.END, text=label)
                node_to_element[child_node_id] = child

                # 如果有子节点，先插入一个占位符，等用户展开时再加载
                try:
                    if child.GetChildren():
                        tree.insert(child_node_id, tk.END, text="<loading>")
                except Exception:
                    pass
        except Exception:
            pass

    def update_ui_tree_old(target_element):
        """完整的窗口溯源与整树生成"""
        nonlocal inspect_root, xpath_engine
        tree.delete(*tree.get_children())
        node_to_element.clear()

        if not target_element:
            return

        # 向上溯源完整链条
        ancestors = []
        curr = target_element
        while curr:
            ancestors.append(curr)
            try:
                curr = curr.GetParentControl()
            except Exception:
                break
        ancestors.reverse()

        # 记录根窗口供 XPath 引擎使用
        for item in ancestors:
            if safe_get(item, "ControlTypeName", "") == "Window" and safe_get(item, "ClassName", "") != "#32769":
                inspect_root = item
                break
        if not inspect_root and ancestors:
            inspect_root = ancestors[0]
        xpath_engine = None

        parent_node_id = ""
        target_node_id = None

        for idx, elem in enumerate(ancestors):
            is_target = idx == len(ancestors) - 1

            e_type = safe_get(elem, "LocalizedControlType", "") or safe_get(elem, "ControlTypeName", "")
            e_name = safe_get(elem, "Name", "")
            label = f"{e_type} '{e_name}'" if e_name else f"{e_type}"

            node_id = None
            if parent_node_id:
                for child_id in tree.get_children(parent_node_id):
                    if node_to_element.get(child_id) == elem:
                        node_id = child_id
                        break

            if not node_id:
                node_id = tree.insert(parent_node_id, tk.END, text=label)
                node_to_element[node_id] = elem

            populate_node(node_id, elem)
            tree.item(node_id, open=True)

            parent_node_id = node_id
            if is_target:
                target_node_id = node_id

        if target_node_id:
            tree.selection_set(target_node_id)
            tree.see(target_node_id)
            tree.focus(target_node_id)

            display_properties(target_element)
            xpath = generate_xpath_light(target_element)
            xpath_entry.delete(0, tk.END)
            xpath_entry.insert(0, xpath)

            rect = safe_get(target_element, "BoundingRectangle", None)
            if rect:
                show_highlight((rect.left, rect.top, rect.right, rect.bottom))

            status_var.set(f"成功定位控件：{label}")

    def update_ui_tree(target_element):
        """正确的窗口溯源与整树生成逻辑"""
        nonlocal inspect_root, xpath_engine
        tree.delete(*tree.get_children())
        node_to_element.clear()

        if not target_element:
            return

        # 1. 向上溯源完整链条
        ancestors = []
        curr = target_element
        while curr:
            ancestors.append(curr)
            try:
                curr = curr.GetParentControl()
            except Exception:
                break
        ancestors.reverse()

        if not ancestors:
            return

        # 2. 记录根窗口供 XPath 引擎使用
        for item in ancestors:
            if safe_get(item, "ControlTypeName", "") == "Window" and safe_get(item, "ClassName", "") != "#32769":
                inspect_root = item
                break
        if not inspect_root and ancestors:
            inspect_root = ancestors[0]
        xpath_engine = None

        # 辅助比较两个 UIA 控件是否为同一个真实控件
        def is_same_element(e1, e2):
            if e1 is e2:
                return True
            try:
                # 优先根据 UIA 唯一的 RuntimeId 判断
                rt1 = e1.GetRuntimeId()
                rt2 = e2.GetRuntimeId()
                if rt1 and rt2 and rt1 == rt2:
                    return True
            except Exception:
                pass
            return False

        parent_node_id = ""
        target_node_id = None

        # 3. 逐层构建祖先链条节点
        for idx, elem in enumerate(ancestors):
            is_target = (idx == len(ancestors) - 1)

            e_type = safe_get(elem, "LocalizedControlType", "") or safe_get(elem, "ControlTypeName", "")
            e_name = safe_get(elem, "Name", "")
            label = f"{e_type} '{e_name}'" if e_name else f"{e_type}"

            # 在父节点下寻找是否已经存在这个控件
            existing_node_id = None
            if parent_node_id:
                for child_id in tree.get_children(parent_node_id):
                    child_elem = node_to_element.get(child_id)
                    if child_elem and is_same_element(child_elem, elem):
                        existing_node_id = child_id
                        break

            if existing_node_id:
                node_id = existing_node_id
            else:
                node_id = tree.insert(parent_node_id, tk.END, text=label)
                node_to_element[node_id] = elem

            # 展开当前路径节点
            tree.item(node_id, open=True)

            # 关键修正：如果是祖先路径上的节点，只需把它的兄弟节点也装载出来（非完整深度 populate）
            # 只有到达目标节点 target 时，才去装载它的直接子节点
            if not is_target:
                try:
                    # 把当前祖先节点的子节点放入树中（供用户展开查看其他分支）
                    for sibling in elem.GetChildren():
                        # 检查 sibling 是不是就是下一个 ancestor
                        next_elem = ancestors[idx + 1]
                        if is_same_element(sibling, next_elem):
                            continue  # 留给下一轮循环统一插入，避免重复

                        s_type = safe_get(sibling, "LocalizedControlType", "") or safe_get(sibling, "ControlTypeName",
                                                                                           "")
                        s_name = safe_get(sibling, "Name", "")
                        s_label = f"{s_type} '{s_name}'" if s_name else f"{s_type}"

                        s_id = tree.insert(node_id, tk.END, text=s_label)
                        node_to_element[s_id] = sibling
                        if sibling.GetChildren():
                            tree.insert(s_id, tk.END, text="<loading>")
                except Exception:
                    pass
            else:
                # 到了叶子目标节点，加载它的子控件
                populate_node(node_id, elem)

            parent_node_id = node_id
            if is_target:
                target_node_id = node_id

        # 4. 选中并高亮定位
        if target_node_id:
            tree.selection_set(target_node_id)
            tree.see(target_node_id)
            tree.focus(target_node_id)

            display_properties(target_element)
            xpath = generate_xpath_light(target_element)
            xpath_entry.delete(0, tk.END)
            xpath_entry.insert(0, xpath)

            rect = safe_get(target_element, "BoundingRectangle", None)
            if rect:
                show_highlight((rect.left, rect.top, rect.right, rect.bottom))

            status_var.set(f"成功定位控件：{label}")

    def process_capture(x, y):
        nonlocal is_capturing
        try:
            target = ControlFromPoint(x, y)
            if target:
                root.after(0, update_ui_tree, target)
        except Exception as e:
            root.after(0, lambda err=e: status_var.set(f"抓取出错: {err}"))
        finally:
            is_capturing = False

    # ---------------- 搜索过滤与回车直接跳转 ----------------
    def filter_tree(event=None):
        """实时/回车搜索匹配过滤 UI 树，并自动高亮跳转定位"""
        query = search_var.get().strip().lower()
        if not query or query == "search by name and control type":
            return

        matched_node = None

        def search_node(item_id):
            nonlocal matched_node
            text = tree.item(item_id, "text").lower()
            match = query in text

            child_matched = False
            for child in tree.get_children(item_id):
                if search_node(child):
                    child_matched = True

            if match or child_matched:
                tree.item(item_id, open=True)
                if match and not matched_node:
                    matched_node = item_id
                return True
            return False

        for root_item in tree.get_children():
            search_node(root_item)

        if matched_node:
            tree.selection_set(matched_node)
            tree.see(matched_node)
            tree.focus(matched_node)
            elem = node_to_element.get(matched_node)
            if elem:
                display_properties(elem)
                xpath_entry.delete(0, tk.END)
                xpath_entry.insert(0, generate_xpath_light(elem))
                rect = safe_get(elem, "BoundingRectangle", None)
                if rect:
                    show_highlight((rect.left, rect.top, rect.right, rect.bottom))
            status_var.set(f"已搜索并跳转到匹配节点：{tree.item(matched_node, 'text')}")

    search_entry.bind("<KeyRelease>", filter_tree)
    search_entry.bind("<Return>", filter_tree)  # 支持按回车键直接跳转定位

    # ---------------- UI 树与属性栏交互绑定 ----------------
    def on_tree_select(event):
        selected_items = tree.selection()
        if selected_items:
            item_id = selected_items[0]
            element = node_to_element.get(item_id)
            if element:
                display_properties(element)
                xpath_entry.delete(0, tk.END)
                xpath_entry.insert(0, generate_xpath_light(element))
                rect = safe_get(element, "BoundingRectangle", None)
                if rect:
                    show_highlight((rect.left, rect.top, rect.right, rect.bottom))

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
        if selected:
            elem = node_to_element.get(selected[0])
            if elem:
                xpath = generate_xpath_light(elem)
                root.clipboard_clear()
                root.clipboard_append(xpath)
                status_var.set("已复制当前控件 XPath 到剪贴板！")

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
        rect = safe_get(element, "BoundingRectangle", None)
        if rect:
            show_highlight((rect.left, rect.top, rect.right, rect.bottom))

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

    refresh_btn.config(command=lambda: status_var.set("缓存已清空"))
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








