
import uiautomation as auto
import win32gui
auto.SetDpiAwareness()

def Dpi():
    # 1. 设置 DPI 感知（确保坐标准确）
    auto.SetDpiAwareness()

    # 2. 获取虚拟屏幕矩形
    screen_rect = auto.GetVirtualScreenRect()
    print(f"屏幕区域: ({screen_rect.left}, {screen_rect.top}) -> ({screen_rect.right}, {screen_rect.bottom})")

    # 3. 假设我们要模拟点击某个点 (500, 300)
    x, y = 500, 300
    if auto.IsPointInVirtualScreen(x, y):
        print(f"点 ({x}, {y}) 在屏幕内，可以点击")
        # 执行点击操作...
    else:
        print("点不在屏幕内，请检查坐标")


def get_all_window_controls():
    # 1. 获取桌面根控件（即所有顶级窗口的父控件）
    root = auto.GetRootControl()
    # 2. 获取所有顶级窗口（直接子控件）
    top_windows = root.GetChildren()
    print(f"共找到 {len(top_windows)} 个顶级窗口：\n")
    # 3. 遍历并打印每个窗口的信息
    for i, window in enumerate(top_windows):
        try:
            print(f"【窗口 {i + 1}】")
            print(f"  窗口标题: {window.Name}")
            print(f"  类名: {window.ClassName}")
            print(f"  句柄: {window.NativeWindowHandle}")
            print(f"  控件类型: {window.ControlType}")
            print(f"  是否可见: {window.Exists()}")
            print("-" * 50)
            print(window.GetChildren())
        except Exception as e:
            print(f"读取窗口失败: {e}")


def find_windows_by_class_and_title(class_name=None, title_keyword=None):
    # 根据窗口类名和标题查找窗口句柄
    hwnd_list = []
    def enum_window_callback(hwnd, _):
        current_class = win32gui.GetClassName(hwnd)
        title = win32gui.GetWindowText(hwnd)
        # if title and title not in ['Default IME', 'MSCTFIME UI']:
        #     print(f"窗口类名：{current_class}, 标题：{title}")
        if class_name:
            if current_class == class_name and title_keyword in title:
                hwnd_list.append(hwnd)
        else:
            if title_keyword in title:
                hwnd_list.append(hwnd)
        return True

    win32gui.EnumWindows(enum_window_callback, 0)
    return hwnd_list


def get_browser_object(shop_name, class_name=None):
    # 获取紫鸟浏览器对象
    doc_windows = find_windows_by_class_and_title(class_name, shop_name)
    if len(doc_windows) == 0:
        return False
    window2 = auto.ControlFromHandle(doc_windows[0])
    if window2.Exists():
        print(f"成功获取窗口控制对象2: {window2}")
    # window2 = uiautomation.PaneControl(RegexName='紫鸟浏览器专业版Superbrower', ClassName='Chrome_WidgetWin_1')
    return window2

def click_button_by_command(hwnd, command_id):
    """直接向窗口发送命令消息，不依赖鼠标位置"""
    import ctypes
    WM_COMMAND = 0x0111
    ctypes.windll.user32.PostMessageW(hwnd, WM_COMMAND, command_id, 0)


def safe_click():
    # 对被遮挡的控件进行点击
    window2 = get_browser_object('万达云')
    # 控件隐藏也能点击到
    control = window2.ButtonControl(RegexName='智能分流') #
    print(control.IsVisibleOnScreen())
    control.SafeClick()



def relative_position():
    # 先定位一个已知的参考控件（作为“锚点”）
    reference = auto.ButtonControl(Name="智能分流")
    # 然后使用相对位置查找目标 A.RightOf(B) 表示“A 在 B 的右边”
    target = auto.ButtonControl(Name="全局代理").RightOf(reference)
    print(target)
    # 或者写成链式：
    target1 = reference.LeftOf(auto.TextControl(Name="全局代理"))  # 反过来也行？
    # # 注意：通常的写法是：目标控件的条件 .RightOf(参考控件)
    # 目标（智能分流） 在 参照物（全局代理）的左侧
    print(target1)
    #目标（快速连接） 在 参照物（智能分流）的上方
    # target2 = auto.TextControl(RegexName="快速连接").Above(reference)
    # print(target2)


def exists():
    # WaitUntilExists  阻塞等待，直到该控件出现在 UI 树中
    # WaitUntilDisappear 阻塞等待，直到该控件从 UI 树中消失
    import uiautomation as auto
    # 等待某个控件出现（例如加载完成）
    login_btn = auto.ButtonControl(Name="登录")
    if login_btn.WaitUntilExists(timeout=10):
        login_btn.Click()
    else:
        raise TimeoutError("登录按钮未加载")

    # 等待提示框消失
    tip = auto.WindowControl(Name="提示")
    if tip.WaitUntilDisappear(timeout=5):
        print("提示已消失，继续操作")
    else:
        print("提示仍未消失")


def tab_FindAll():
    window = auto.WindowControl(ClassName='Chrome_WidgetWin_1', RegexName='.*Google Chrome')
    tabs = window.FindAll(auto.ControlType.TabItemControl, maxDepth=10)
    for tab in tabs:
        url = tab.GetTabUrl(window=window)
        print(tab.Name, url)
    # 获取所有的tab页面url
    # tab_urls = auto.GetAllTabUrls(window)
    tab_urls = window.GetAllTabUrls()
    print('tabs:', tabs)
    print('tab_urls:', tab_urls)
    current_tab = window.GetCurrentTab()
    print(current_tab)
    # window.SwitchToTabByName("PyPI -") # 切换到名包含’PyPI -‘tab页面
    window.SwitchToTabByUrl("zongguan.app.gerpgo.com") # 切换url包含zongguan.app.gerpgo.com 的tab页面
    url = window.GetCurrentUrl()
    print(url)



def  hotkey_Helper():
    window = auto.WindowControl(ClassName='Chrome_WidgetWin_1', RegexName='.*Google Chrome')
    control = window.EditControl(RegexName='地址和搜索栏')
    control.Press_Hotkey("ctrl", "a")
    control.Press_Hotkey("backspace")
    control.SendKeys('https://pypi.org/project/uiautomation-new/')
    # control.Press_Hotkey("ctrl", "v")
    control.Press_Hotkey("enter")


def Screenshot_img():
    window = auto.WindowControl(ClassName='Chrome_WidgetWin_1', RegexName='.*Google Chrome')
    control = window.EditControl(RegexName='地址和搜索栏')
    control.Screenshot("./control.png", offscreen=True)
    control.Highlight()  # 高亮

    data = control.ToDict()
    print('data:', data)
    control.ExportTreeToJson("./tree.json", maxDepth=5)
    control.ExportTreeToMarkdown("./tree.md", maxDepth=5)




def image_click():
    path = r'C:\Users\YHCX\Desktop\ScreenShot_2026-07-27_165832_374.png'
    match_result = auto.FindImageOnScreen(path, confidence=0.85)
    print(match_result)

    # 1. 解包数据
    x, y, w, h, confidence = match_result

    # 2. 计算中心点
    center_x = x + w // 2  # 780
    center_y = y + h // 2  # 161

    # 3. 移动鼠标
    # 方法 A: 如果你的 auto 库有 MoveTo 方法 (根据你之前的代码风格推测)
    auto.MoveTo(center_x, center_y)

    # 4. 移动鼠标到坐标点进行点击
    auto.Click(center_x, center_y)

    # 5. 静默点击这个坐标
    auto.SafeClick(center_x, center_y)

    # 6. 传入图片路径 -> 找到图片所在坐标 -> 进行点击
    auto.ClickImage(path)


def show_window(handle):
    """ cmdShow 值及效果
    SW_HIDE     0   隐藏窗口（最常用，让程序在后台运行不显示界面）
    SW_SHOW     5   显示窗口（如果之前被隐藏了，就恢复显示）
    SW_MINIMIZE 6   最小化窗口到任务栏
    SW_MAXIMIZE 3   最大化窗口（全屏）
    SW_RESTORE  9   还原窗口（从最小化或最大化恢复到之前的大小）
    :return:
    """
    # 展示最初的桌面
    # auto.ShowDesktop()
    # 显示窗口的状态
    # auto.ShowWindow(handle, cmdShow)


def text_click():
    # 使用文本进行点击
    window = auto.WindowControl(ClassName='Chrome_WidgetWin_1', RegexName='.*Google Chrome')
    control = window.DocumentControl(Name='搜索 - Microsoft 必应')
    match = auto.OCRClickText(
        "国际版",
        control,
        minScore=0.8,
        # 如果控件/窗口被其他顶层窗口遮挡
        offscreen=True,
        ocrArgs={
            "text_detection_model_name": "PP-OCRv6_medium_det",
            "text_recognition_model_name": "PP-OCRv6_medium_rec",
        },
        # 调整图片缩放限制
        predictArgs={
            "text_det_limit_side_len": 256,
        },
        # SafeClick 开启由Click进行兜底点击
        safeClickArgs={
            "fallbackToClick": True,
        },
    )
    print(match)







