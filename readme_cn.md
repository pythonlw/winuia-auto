# uiautomation 模块

uiautomation是我业余时间开发的供我自己使用的一个模块。

uiautomation封装了微软UIAutomation API，支持自动化Win32，MFC，WPF，Modern UI(Metro UI), Qt, IE, Firefox(**version<=56 or >=60**, Firefox57是第一个Rust开发版本,前几个Rust开发版本个人测试发现不支持), Chrome和基于Electron开发的应用程序(Chrome浏览器和Electron应用需要加启动参数--force-renderer-accessibility才能支持UIAutomation).

最新版uiautomation2.0只支持Python 3版本，依赖comtypes和typing这两个包，但不要使用3.7.6和3.8.1这两个版本，comtypes在这两个版本中不能正常工作（[issue](https://github.com/enthought/comtypes/issues/202)）。

2.0版本之前的代码请参考[API changes](https://github.com/yinkaisheng/Python-UIAutomation-for-Windows/blob/master/API%20changes.txt)修改代码。

uiautomation支持在Windows XP SP3或更高版本的Windows桌面系统上运行。

如果是Windows XP系统，请确保系统目录有这个文件：UIAutomationCore.dll。如果没有，需要安装补丁
**[KB971513](https://github.com/yinkaisheng/WindowsUpdateKB971513ForIUIAutomation)** 才能支持UIAutomtion.

在Windows 7或更高版本Windows系统上使用uiautomation时，要以管理员权限运行Python，
否则uiautomation运行时很多函数可能会执行失败或抛出异常。
或者先以管理员权限运行cmd.exe，在cmd中再调用Python，如下图中cmd窗口标题中显示了**管理员**。

安装pip install uiautomation后，在Python的Scripts(比如C:\Python37\Scripts)目录中会有一个文件automation.py，
或者使用源码根目录里的automation.py。automation.py是用来枚举控件树结构的一个脚本。

运行'**automation.py -h**'，查看命令帮助，写自动化代码时要根据它的输出结果来写对应的代码。
![help](images/uiautomation-h.png)

理解上图中各个参数的意义并运行下面命令查看程序的执行结果。  
**automation.py -t 0**,   打印当前激活窗口的所有控件  
**automation.py -r -d 1 -t 0**, 通过 Win32 `EnumWindows` 打印顶层窗口
**automation.py -r -u -d 1 -t 0**, 使用原始 UI Automation Desktop 控件树

![top level windows](images/automation_toplevels.png)

automation.py 显示了控件树中的各个控件(Control)的部分属性和控件支持的Pattern.

根据微软 UIAutomation API，一个具体类型的Control必须支持或选择支持某种Pattern，如下图

![patterns](images/control_pattern.png)

参考 [Control Pattern Mapping for UI Automation Clients](https://docs.microsoft.com/en-us/windows/win32/winauto/uiauto-controlpatternmapping) 查看全部的Control-Pattern支持表格。

uiautomation中封装了Windows UIAutomation中的各个Control和Pattern.

Control类型有ButtonControl, TextControl, TreeControl等等。

Pattern类型有ExpandCollapsePattern,InvokePattern等等。

实际使用时，要用Control或Pattern对象来获取控件信息或操作控件。

uiautomation根据你提供的控件属性在控件树中从上往下查找控件。

假设控件树如下：

root(Name='Desktop', Depth=0)  
　　window1(Depth=1)  
　　　　control1-001(Depth=2)  
　　　　control1-...(Depth=2)  
　　　　...  
　　　　control1-100(Depth=2)  
　　window2(Name='window2', Depth=1)  
　　　　control2-1(Depth=2)  
　　　　　　control2-1-001(Depth=3)  
　　　　　　control2-1-...(Depth=3)  
　　　　　　...  
　　　　　　control2-1-100(Depth=3)  
　　　　control2-2(Depth=2)  
　　　　control2-3(Depth=2)  
　　　　control2-4(Name='2-4', Depth=2)  
　　　　　　editcontrol(Name='myedit1', Depth=3)  
　　　　　　**editcontrol(Name='myedit2', Depth=3)**  

如果你想找到名字为myedit2的EditControl，并在这个EditControl打字，你可以这样写：

```python
uiautomation.EditControl(searchDepth=3, Name='myedit2').SendKeys('hi')
```

但是这个代码运行效率并不高，因为控件树中有很多控件，你所查找的EditControl在树的末尾，
从树根部搜索整个控件树需要遍历200多次才能找到这个EditControl，
如果用分层查找并指定查找深度，就可以只查找几次，很快就能找到控件。

代码如下:

```python
window2 = uiautomation.WindowControl(searchDepth=1, Name='window2')#search 2 times
sub = window2.Control(searchDepth=1, Name='2-4')# search 4 times
edit = sub.EditControl(searchDepth=1, Name='myedit2')# search 2 times
edit.SendKeys('hi')
```

先在root的第一层子控件中查找window2，需要查找2次。
再在window2的第一层子控件中查找control2-4，需要查找4次。
最后在control2-4的第一层子控件中查找myedit2，需要查找2次。
总共需要查找8次就能找到控件。

你还可以 把上面的四行代码合并成一行：

```python
uiautomation.WindowControl(searchDepth=1, Name='window2').Control(searchDepth=1, Name='2-4').EditControl(searchDepth=1, Name='myedit2').SendKeys('hi')
```

### 拟人化输入

常规输入 API 可以通过 `humanLike=True` 显式启用拟人化节奏。默认调用方式不变，
只有传入该参数时才会使用更平滑的鼠标轨迹、随机点击停顿、随机键盘输入间隔和更自然的滚轮间隔。

```python
import uiautomation as auto

# 默认使用三阶贝塞尔曲线移动鼠标。
auto.MoveTo(500, 300, humanLike=True, duration=0.8)

# 点击时会包含拟人化移动、点击前停顿和按下/抬起间隔。
auto.Click(500, 300, humanLike=True, duration=0.8)
control.Click(humanLike=True, duration=0.8, jitter=4)

# 输入时使用随机间隔。duration 控制输入前鼠标到达控件的耗时。
# errorRate 默认是 0，可以按需开启极低概率的打错退格修正。
control.SendKeys(
    'hello from uiautomation',
    humanLike=True,
    duration=0.8,
    intervalRange=(0.05, 0.18),
    errorRate=0.01,
)

# 滚轮使用非固定间隔，并且可以指定鼠标到达控件的耗时。
control.WheelDown(wheelTimes=5, humanLike=True, duration=0.8, intervalRange=(0.1, 0.3))
```

高级用户可以给 `MoveTo()` 传入 `curveFunc` 自定义轨迹函数。函数接收
`(startX, startY, targetX, targetY, t)`，返回当前进度对应的 `(x, y)`：

```python
def linear_curve(start_x, start_y, target_x, target_y, t):
    return (
        start_x + (target_x - start_x) * t,
        start_y + (target_y - start_y) * t,
    )

auto.MoveTo(500, 300, humanLike=True, duration=0.8, curveFunc=linear_curve)
```

使用 `duration=秒数` 可以固定鼠标到达目标点/控件的耗时。
使用 `durationRange=(最短秒数, 最长秒数)` 可以让到达耗时随机化。
如果两个参数同时传入，`duration` 优先。

`SafeClick(humanLike=True)` 会跳过静默的 UIA Invoke/PostMessage 路径，改走真实鼠标点击路径。
这些参数只用于需要真实输入节奏的正常桌面 UI 自动化，不用于绕过访问控制或验证挑战。

### 事件监听

`EventHub` 可以监听 UI Automation 事件，例如焦点变化、窗口打开、属性变化。事件监听依赖 COM 消息泵，默认会启动后台 pump 线程。回调中不要执行耗时操作。

实际使用场景通常不是替代 `Click()`，而是替代反复轮询：

- 等待登录、保存、导出后弹出的新窗口或对话框，而不是循环查找窗口。
- 等待按钮、菜单项、输入框从禁用变为可用，再继续点击或输入。
- 记录用户当前操作到了哪个控件，用于调试自动化脚本、辅助录制脚本、观察焦点跳转。

```python
import time
import uiautomation as auto
from uiautomation import uiautomation as auto_core

hub = auto.EventHub(auto_core._AutomationClient.instance().IUIAutomation)

def on_focus(sender):
    ctrl = auto.Control.CreateControlFromElement(sender)
    print(ctrl.ControlTypeName, ctrl.Name)

with hub.listen_focus_changed(on_focus):
    time.sleep(10)
```

也可以用 `WaitForProperty()` 等待属性满足条件：

```python
auto.WaitForProperty(
    button,
    auto.PropertyId.IsEnabledProperty,
    lambda current: bool(current),
    timeout=10,
    hub=hub,
)
```

下面来看下操作系统记事本程序的例子.  
运行notepad.exe，再运行automation.py -t 3，切换到记事本使记事本成为当前激活窗口，
3秒后automation.py就会把记事本的所有控件打印出来，并保存到日志文件@AutomationLog.txt。

在我的电脑上，输出如下:  

ControlType: PaneControl    ClassName: #32769    Name: 桌面    Depth: 0    **(桌面窗口,树的根控件)**  
　　ControlType: WindowControl    ClassName: Notepad    Depth: 1    **(顶层窗口，记事本窗口)**  
　　　　ControlType: EditControl    ClassName: Edit    Depth: 2  
　　　　　　ControlType: ScrollBarControl    ClassName:     Depth: 3  
　　　　　　　　ControlType: ButtonControl    ClassName:     Depth: 4  
　　　　　　　　ControlType: ButtonControl    ClassName:     Depth: 4  
　　　　　　ControlType: ThumbControl    ClassName:     Depth: 3  
　　　　ControlType: TitleBarControl    ClassName:     Depth: 2  
　　　　　　ControlType: MenuBarControl    ClassName:     Depth: 3  
　　　　　　　　ControlType: MenuItemControl    ClassName:     Depth: 4  
　　　　　　ControlType: ButtonControl    ClassName:     Name: 最小化    Depth: 3  
　　　　　　ControlType: ButtonControl    ClassName:     Name: 最大化    Depth: 3  
　　　　　　ControlType: ButtonControl    ClassName:     Name: 关闭    Depth: 3  
...  

运行如下代码：

```python
# -*- coding: utf-8 -*-
# this script only works with Win32 notepad.exe
# if you notepad.exe is the Windows Store version in Windows 11, you need to uninstall it.
import subprocess
import uiautomation as auto

def test():
    print(auto.GetRootControl())
    subprocess.Popen('notepad.exe', shell=True)
    # 首先从桌面的第一层子控件中找到记事本程序的窗口WindowControl，再从这个窗口查找子控件
    notepadWindow = auto.WindowControl(searchDepth=1, ClassName='Notepad')
    print(notepadWindow.Name)
    notepadWindow.SetTopmost(True)
    # 查找notepadWindow所有子孙控件中的第一个EditControl，因为EditControl是第一个子控件，可以不指定深度
    edit = notepadWindow.EditControl()
    try:
        # 获取EditControl支持的ValuePattern，并用Pattern设置控件文本为"Hello"
        edit.GetValuePattern().SetValue('Hello')# or edit.GetPattern(auto.PatternId.ValuePattern)
    except auto.comtypes.COMError as ex:
        # 如果遇到COMError, 一般是没有以管理员权限运行Python, 或者这个控件没有实现pattern的方法(如果是这种情况，基本没有解决方法)
        # 大多数情况不需要捕捉COMError，如果遇到了就加到try block
        pass
    edit.Click() # 不调用Click也能打字，但有的Edit可能需要先点击获取焦点
    edit.SendKeys('{Ctrl}{End}{Enter}World')# 在文本末尾打字
    print('current text:', edit.GetValuePattern().Value)# 获取当前文本
    notepadWindow.CaptureToImage('notepad.png')
    notepadWindow.MenuBarControl(searchDepth=1).CaptureToImage('notepad_menubar.png')

    # generate an animated gif
    bitmap = notepadWindow.ToBitmap(x=0, y=0, width=160, height=160)
    side = int(bitmap.Width * 1.42)
    gifBmp = auto.Bitmap(side, side)
    gifBmp.Clear(0xFFFF_FFFF) # set bitmap background color to white
    gifBmp.Paste(x=(side-bitmap.Width)//2, y=(side-bitmap.Height)//2, bitmap=bitmap)
    gifFrameCount = 20
    bmps = [gifBmp.RotateWithSameSize(gifBmp.Width//2, gifBmp.Height//2, i*360/gifFrameCount) for i in range(0, gifFrameCount)]
    auto.GIF.ToGifFile('notepad_part.gif', bitmaps=bmps, delays=[100]*gifFrameCount)

    # 先从notepadWindow的第一层子控件中查找TitleBarControl, 
    # 然后从TitleBarControl的子孙控件中找第二个ButtonControl, 即最大化按钮，并点击按钮
    maximizeButton = notepadWindow.TitleBarControl().ButtonControl(foundIndex=2)
    maximizeButton.Click(waitTime=2)
    maximizeButton.Click()
    # 从notepadWindow前两层子孙控件中查找Name为'关闭'或'Close'的按钮并点击按钮
    notepadWindow.ButtonControl(searchDepth=2, Compare=lambda c, d: c.Name in ['Close', '关闭']).Click()
    # 这时记事本弹出是否保存提示，按热键Alt+N不保存退出。
    notepadWindow.WindowControl(searchDepth=1).CaptureToImage('notepad_save.png')
    auto.SendKeys('{Alt}n')

if __name__ == '__main__':
    test()
```

auto.GetRootControl()返回控件树的根节点(即桌面窗口Desktop)  
auto.WindowControl(searchDepth=1, ClassName='Notepad') 创建了一个WindowControl对象, 括号中的参数指定按照什么条件或控件属性在控件树中查找此控件。 

控件的\_\_init__函数中，有下列参数可以使用：  
searchFromControl = None,  从哪个控件开始查找，如果为None，从根节点Desktop开始查找  
searchDepth = 0xFFFFFFFF, 搜索深度  
searchInterval = SEARCH_INTERVAL, 搜索间隔  
foundIndex = 1 ，搜索到的满足搜索条件的控件索引，索引从1开始  
Name  控件名字  
SubName  控件部分名字  
RegexName  使用re.match匹配符合正则表达式的名字，Name,SubName,RegexName只能使用一个，不能同时使用  
ClassName 类名字  
AutomationId  控件AutomationId  
ControlType  控件类型  
Depth  控件相对于searchFromControl的精确深度  
Compare  自定义比较函数function(control: Control, depth: int)->bool

searchDepth和Depth的区别是：  
searchDepth在指定的深度范围内（包括1\~searchDepth层中的所有子孙控件）搜索第一个满足搜索条件的控件  
Depth只在Depth所在的深度（如果Depth>1，排除1\~searchDepth-1层中的所有子孙控件）搜索第一个满足搜索条件的控件

Control.Element返回IUIAutomation底层COM对象[IUIAutomationElement](https://docs.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationelement)，
基本上Control的所有属性或方法都是通过调用IUIAutomationElement COM API和Win32 API实现的。
当你使用一个Control的属性或方法时，属性或方法内部调用Control.Element并且Control.Element是None时uiautomation才开始搜索控件。
如果在uiautomation.TIME_OUT_SECOND(默认为10)秒内找不到控件，uiautomation就会抛出一个LookupError异常。
搜索到控件后，Control.Element将会有个有效值。
你可以调用Control.Exists(maxSearchSeconds, searchIntervalSeconds)来检查一个控件是否存在，此函数不会抛出异常。
另外可以调用Control.Refind或Control.Exists使Control.Element无效并触发重新搜索逻辑。

例子：  
```python
#!python3
# -*- coding:utf-8 -*-
# this script only works with Win32 notepad.exe
# if you notepad.exe is the Windows Store version in Windows 11, you need to uninstall it.
import subprocess
import uiautomation as auto
auto.uiautomation.SetGlobalSearchTimeout(15)  # 设置全局搜索超时 15


def main():
    subprocess.Popen('notepad.exe', shell=True)
    window = auto.WindowControl(searchDepth=1, ClassName='Notepad')
    # 或者使用Compare自定义搜索条件
    # window = auto.WindowControl(searchDepth=1, ClassName='Notepad', Compare=lambda control,depth:control.ProcessId==100)
    edit = window.EditControl()
    # 当第一次调用SendKeys时, uiautomation开始在15秒内搜索控件window和edit
    # 因为SendKeys内部会间接调用Control.Element并且Control.Element值是None
    # 如果在15秒内找不到window和edit，会抛出LookupError异常
    try:
        edit.SendKeys('first notepad')
    except LookupError as ex:
        print("The first notepad doesn't exist in 15 seconds")
        return
    # 第二次调用SendKeys不会触发搜索, 之前的调用保证Control.Element有效
    edit.SendKeys('{Ctrl}a{Del}')
    window.GetWindowPattern().Close()  # 关闭第一个Notepad, window和edit的Element虽然有值，但是无效了

    subprocess.Popen('notepad.exe')  # 运行第二个Notepad
    window.Refind()  # 必须重新搜索
    edit.Refind()  # 必须重新搜索
    edit.SendKeys('second notepad')
    edit.SendKeys('{Ctrl}a{Del}')
    window.GetWindowPattern().Close()  # 关闭第二个Notepad, window和edit的Element虽然有值，但是再次无效了

    subprocess.Popen('notepad.exe')  # 运行第三个Notepad
    if window.Exists(3, 1): # 触发重新搜索
        if edit.Exists(3):  # 触发重新搜索
            edit.SendKeys('third notepad')  # 之前的Exists保证edit.Element有效
            edit.SendKeys('{Ctrl}a{Del}')
        window.GetWindowPattern().Close()
    else:
        print("The third notepad doesn't exist in 3 seconds")


if __name__ == '__main__':
    main()
    
```

另外可以设置DEBUG_SEARCH_TIME查看搜索控件所遍历的控件数和搜索时间。
```python
import uiautomation as auto
auto.uiautomation.DEBUG_SEARCH_TIME = True
```
参考demos/automation_calculator.py

目录 **demos** 中提供了一些例子，请根据这些例子学习使用uiautomation.  
运行 `demos\human_like_input_demo.py` 可以查看 `humanLike=True` 的拟人化输入示例。  

### 图像模板匹配

```python
match = auto.FindImageOnScreen("button.png", confidence=0.9)
match = auto.WaitImageAppear("button.png", timeout=10)
auto.ClickImage("button.png", timeout=10)

# 模板也可以传入已解码的图片 bytes。
with open("button.png", "rb") as f:
    image_bytes = f.read()
match = auto.FindImageOnScreen(image_bytes, confidence=0.9)

# 截图得到的 Bitmap 可以直接转成 PNG bytes。
root = auto.GetRootControl()
bitmap = root.ToBitmap(100, 200, 500, 300)
if bitmap:
    with bitmap:
        png_bytes = bitmap.Bytes
        # 需要其它格式时仍可使用 bitmap.ToBytes('jpg') 或 bitmap.ToBytes('BGRA')
```

---

如果你发现automation.py不能打印你所看到的程序的控件，这并不是uiautomation的bug，
是因为这个程序是使用DirectUI或自定义控件实现的，不是用微软提供的标准控件实现的，
这个软件必须实现[UI Automation Provider](https://docs.microsoft.com/en-us/windows/win32/winauto/uiauto-providersoverview)才能支持UIAutomation。
微软提供的标准控件默认支持UIAutomation。

### Chromium 浏览器封装

### 安全枚举顶层窗口

0.0.8 新增 `GetTopLevelWindowHandles()` 和 `GetTopLevelControls()`。它们先通过
Win32 `EnumWindows` 枚举顶层窗口句柄，再按需转换为 UI Automation 控件。枚举桌面窗口
时优先使用这两个 API，而不是遍历 `GetRootControl().GetChildren()`；单个窗口在
`ControlFromHandle()` 转换时仍可能受其自身 UIA provider 影响。

```python
handles = auto.GetTopLevelWindowHandles()
windows = auto.GetTopLevelControls()
```

### 非 UIA 窗口

`NonUIAWindow` 是独立的 HWND 窗口封装，用于不提供可靠 UI Automation 控件的程序。
支持 UIA 的程序仍应使用 `WindowControl` 和其他 `Control`；非 UIA 窗口则使用
`NonUIAWindow` 进行窗口管理、截图、图像匹配、OCR 和屏幕坐标输入。

```python
window = auto.NonUIAWindow(
    title_keyword="My App",
    class_name="MyWindowClass",
)

window.activate()
window.click(120, 48)  # 相对窗口左上角的坐标
window.send_keys("hello")
window.screenshot("window.png")

match = window.find_image("save.png", confidence=0.9)
window.click_image("save.png", timeout=5)
```

已经取得 HWND 时可直接传入 `hwnd`，它的优先级高于关键词。不传 HWND 时，
`title_keyword` 和 `class_name` 均按“完全相等或包含”匹配；零匹配或多匹配会抛出
`LookupError`。

`to_bitmap()` 会优先使用 `PrintWindow`，失败时回退到 Win32/GDI 屏幕截图。
图像匹配自动限制在窗口当前矩形内；`click_image()` 点击前会重新校验窗口边界。

`close()` 默认只发送 `WM_CLOSE`，应用可以关闭窗口但保留后台进程。需要强制退出
窗口所属进程时显式传入 `terminateProcess=True`；`killProcessTree=True` 会继续结束
该进程的全部子进程。强制终止不会保存应用中的未保存数据。

```python
window.close()  # 仅请求关闭窗口
window.close(terminateProcess=True, killProcessTree=True)

# 已知应用根进程 PID 时，结束该根进程及其全部子进程。
auto.TerminateProcessTree(root_process_id)
```

如果 `hide()` 或 `set_topmost()` 后应用自行销毁了 HWND，这两个方法会返回 `False`；
这表示应用自身选择退出窗口，库不会把它误报为操作成功。

OCR 为可选依赖：

```powershell
pip install "uiautomation-new[ocr]"
```

OCR 后端使用 RapidOCR 和 ONNXRuntime。`CreateRapidOCR(params=...)` 用于创建可复用的
识别实例，`params` 为初始化参数；`rapidOCR_img(...)` 直接返回 RapidOCR 的
`result_json`，其余关键字参数会传给本次识别调用。

```python
ocr = auto.CreateRapidOCR(
    params={
        "Global.text_score": 0.8,
        "Rec.lang_type": "ch",
    },
)

result_json = auto.rapidOCR_img(
    "window.png",
    params={"Global.text_score": 0.8},
    use_cls=False,
)
print(result_json)
# [{"box": [[10, 20], [120, 20], [120, 50], [10, 50]],
#   "txt": "确定", "score": 0.998}]
```

```python
match = window.find_text("OK", minScore=0.8, offscreen=True)
window.click_text("OK", minScore=0.8, offscreen=True)
```

需要 UIA 控件方法时，由用户显式转换；转换失败表示当前窗口没有可用的 UIA provider：

```python
uia_window = window.to_uia_control()
if uia_window:
    uia_window.ButtonControl(Name="OK").Click()
```

0.0.7 新增 `Browser`，用于封装调用方已经定位到的 Chromium 浏览器窗口。
它复用现有的标签页和 URL 工具，自动尝试中英文地址栏名称，并在导航状态发生变化后等待
连续稳定的 UIA 状态。

```python
import uiautomation as auto

window = auto.WindowControl(
    ClassName="Chrome_WidgetWin_1",
    RegexName=".*Google Chrome",
)
browser = auto.Browser(window)

browser.navigate("https://example.com", timeout=30)
print(browser.get_current_url())
print(browser.get_current_tab().Name)

browser.select_tab("Example Domain")
browser.select_tab_by_url("example.com")
for tab in browser.get_all_tab_urls():
    print(tab["index"], tab["name"], tab["url"])
```

首版针对 Chrome、Edge 等 Chromium 窗口。请显式传入窗口对象，避免多开浏览器时绑定到
错误窗口。页面加载通过 URL、窗口标题和文档控件状态综合判断，不表示网页中的每个后台请求
都已经结束。网页内容仍需要按下文说明开启浏览器无障碍支持。

P1 还提供按进程名过滤的工厂函数，以及浏览器标准历史导航动作：

```python
chrome = auto.Chrome(title="Example Domain")
edge = auto.Edge(title="Example Domain")

chrome.back()
chrome.forward()
chrome.reload()
document = chrome.get_current_document()
```

当目标可执行文件未运行，或没有窗口标题匹配时，工厂会抛出 `LookupError`。
`get_current_document()` 会优先返回可见的 `DocumentControl`；网页内容仍需通过
`--force-renderer-accessibility` 开启渲染器无障碍支持。
当没有可用历史记录时，`back()` 和 `forward()` 会在默认 1 秒
`no_change_timeout` 后返回 `False`，不再等待完整导航超时。`reload()` 即使 URL
不变也会等待 UIA 状态稳定；只需要发出刷新快捷键时可传入 `wait=False`。

真实浏览器集成测试会启动独立的临时 profile，默认不执行：

```powershell
$env:UIAUTOMATION_RUN_BROWSER_INTEGRATION = "1"
$env:UIAUTOMATION_BROWSER = "chrome" # 或 "edge" 或 "firefox"
python tests\test_browser_integration.py
```

### Firefox Profile 与页面内容抽取

Firefox 在定位到顶层窗口后同样可以使用 `Browser`，但需要传入
`FIREFOX_PROFILE`。该 profile 同时尝试 Firefox 的固定地址栏名称和随搜索引擎变化的
地址栏名称。

```python
firefox_window = auto.WindowControl(
    ClassName="MozillaWindowClass",
    SubName="Example Domain",
)
firefox = auto.Browser(firefox_window, profile=auto.FIREFOX_PROFILE)
```

从当前文档抽取 UIA 页面内容：

```python
links = browser.get_all_links()
for link in links:
    print(link.Name)

text = browser.get_all_text()
print(text)
```

`get_all_text()` 优先使用 `TextPattern`，不可用时回退到可见 `TextControl` 的名称。
部分 Chromium 版本会把这些控件暴露在窗口树而不是 `DocumentControl` 的直接子树中；
回退路径会过滤为具有 `DocumentControl` 祖先的控件。UIA 文本不是 DOM 序列化结果，
浏览器无障碍提供程序未暴露的内容无法由该方法取得。

### 浏览器标签页与 JavaScript 执行方式

可以通过浏览器标准快捷键新建、关闭标签页。`new_tab(url)` 会在新激活标签页打开
URL。`close_tab()` 默认关闭当前标签页；也可关闭从零开始的单个索引，或关闭所有按标题
和 URL 条件匹配的标签页：

```python
browser.new_tab()
browser.new_tab("https://example.com")
browser.close_tab()
browser.close_tab(2)
browser.close_tab(
    "Example Domain",
    url="https://example.com/orders/42",
    exact=True,
)
```

`close_tab()` 中，整数 `tab` 始终按标签索引处理，忽略 `url`，只关闭该索引对应的
一个标签页。非空字符串 `tab` 会关闭全部标题匹配的标签页；同时传入非空 `url` 时，
关闭标题和 URL 都匹配的全部标签页。传入 `tab=""` 且 URL 非空时只按 URL 关闭全部
匹配标签页。实现会按索引从大到小关闭，避免关闭前一个标签页后索引左移影响后续目标；
`tab=""`、`url=""` 同时为空时会抛出 `ValueError`。

需要明确执行页面侧脚本时，默认方式仍是通过地址栏输入 JavaScript：

```python
browser.execute_javascript("document.title = 'Ready'")
```

控制台方式传入 `method="console"`。该方式会聚焦 Console 命令行并直接输入脚本，从而避免 DevTools 的粘贴保护。若本次调用打开 DevTools，默认执行完成后会关闭它；传入 `close_console=False` 可保持其打开。调用前已经打开的控制台不会被快捷键切换，也不会在执行结束后关闭：

```python
browser.execute_javascript(
    "document.title = 'Ready'",
    method="console",
    close_console=True,
)
```

传入 `paste=True` 才使用文本剪贴板，且方法返回前会恢复先前的文本剪贴板内容。部分 DevTools 会先阻止粘贴，要求输入 `allow pasting`；遇到这种提示时传入 `allow_pasting=True`：

```python
browser.execute_javascript(
    "document.title = 'Ready'",
    method="console",
    paste=True,
    allow_pasting=True,
)
```

Chrome 可能会把自动化输入的 `allow pasting` 拒绝为自我 XSS 防护的一部分。这种情况下，先在 DevTools 控制台手动输入一次该短语，再调用 `paste=True` 模式。两种方式都不读取 JavaScript 返回值，也不绕过浏览器安全策略；脚本副作用由调用方负责。

比如Chrome浏览器，默认你只能看到最外层的PaneControl Chrome_WidgetWin_1，看不到Chrome具体的子控件，
如果加了参数--force-renderer-accessibility运行Chrome浏览器，就能看到Chrome的子控件了。
这是因为Chrome实现了UI Automation Provider，并做了参数开关
。如果一个软件是用DirectUI实现的，但没有实现UI Automation Provider，那么这个软件是不支持UIAutomation的。

---

一些截图:

批量重命名pdf书签
![bookmark](images/rename_pdf_bookmark.gif)


获取Microsoft Word中的文本
![Word](images/word.png)


Wireshark 3.0 (Qt 5.12)
![Wireshark](images/wireshark3.0.gif)


GitHub Desktop (Electron App)
![GitHubDesktop](images/github_desktop.png)


显示QQ        
![QQ](images/automation_qq.png)


打印好看的目录结构

![PrettyPrint](images/pretty_print_dir.png)


捐助：                    
![微信](images/yks-wx.png) ![支付宝](images/yks-zfb.png)
