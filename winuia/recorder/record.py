# -*- coding: utf-8 -*-
"""Mouse/keyboard recorder for winuia-auto.

The recorder emits action dictionaries with winuia-auto UIXPath strings.
It does not import or call easy-uiauto runtime functions.
"""
from __future__ import annotations

import json
import threading
import time
from queue import Queue, Empty
from pathlib import Path

import tkinter as tk
from pynput import mouse, keyboard
from pynput.mouse import Button

from .draw import ScreenLineBox
from .utils import (
    VK_KEY_NAME, INPUT_VK_KEY, MODIFIER_VK, control_metadata,
    format_action_data_by_xpath, get_control_info, push_message,
)

RUN_TIME = time.strftime("%Y%m%d%H%M%S", time.localtime())


class RecordThread(threading.Thread):
    """Record mouse and keyboard actions; the Tk overlay runs on its own thread."""

    def __init__(self, action_callback=None, close_callback=None):
        super().__init__(daemon=True)
        self.action_callback = action_callback
        self.close_callback = close_callback
        self.pressed_keys = set()
        self.pressed_key_sequence = []
        self.combo_handled = False
        self.actions_data = []
        self.running = True
        self.last_click_time = 0.0
        self.last_click_position = (0, 0)
        self.last_click_action_index = None
        self.last_input = None
        self.last_input_time = 0.0
        self.input_merge_interval = 1.0

        self.ui_cmd_queue = Queue()
        self.ui_ready = threading.Event()
        self.ui_thread = None

        self.mouse_listener = mouse.Listener(on_click=self.on_click, on_scroll=self.on_scroll)
        self.keyboard_listener = keyboard.Listener(on_press=self.on_press, on_release=self.on_release)

    def run(self):
        self.start_ui_thread()
        self.mouse_listener.start()
        self.keyboard_listener.start()
        push_message(f"\033[1;32m{'录制开始'.center(52, '-')}\033[0m")
        while self.running:
            time.sleep(0.05)

    def start_ui_thread(self):
        def ui_thread_func():
            from comtypes import CoInitialize, CoUninitialize
            CoInitialize()
            root = None
            try:
                root = tk.Tk()
                root.withdraw()
                box = ScreenLineBox(root=root, control=None, mode="track", interval_ms=50, topmost=True)

                def pump():
                    try:
                        while True:
                            cmd = self.ui_cmd_queue.get_nowait()
                            if cmd.get("cmd") == "set_control":
                                box.set_control(cmd.get("control"))
                            elif cmd.get("cmd") == "close":
                                try:
                                    box.destroy()
                                except Exception:
                                    pass
                                root.after(10, root.destroy)
                                return
                    except Empty:
                        pass
                    if root.winfo_exists():
                        root.after(16, pump)

                pump()
                self.ui_ready.set()
                root.mainloop()
            except Exception as exc:
                push_message(f"高亮窗口线程异常: {exc}")
                self.ui_ready.set()
            finally:
                try:
                    if root is not None:
                        root.destroy()
                except Exception:
                    pass
                CoUninitialize()

        self.ui_thread = threading.Thread(target=ui_thread_func, daemon=True)
        self.ui_thread.start()
        self.ui_ready.wait(timeout=5.0)

    def stop(self):
        if not self.running:
            return
        self.flush_last_input()
        self.running = False
        for listener in (self.mouse_listener, self.keyboard_listener):
            try:
                listener.stop()
            except Exception:
                pass

        push_message(f"\033[1;32m{'开始推送动作信息'.center(49, '-')}\033[0m")
        for test_id, action_data in enumerate(self.actions_data, start=1):
            action_data["TEST_ID"] = str(test_id)
            if self.action_callback:
                try:
                    self.action_callback(action_data)
                except Exception as exc:
                    push_message(f"动作回调异常: {exc}")
        if self.close_callback:
            self.close_callback()
        self.ui_cmd_queue.put({"cmd": "close"})

    def flush_last_input(self):
        if not self.last_input:
            return
        action_data = format_action_data_by_xpath(
            action_name="输入文本",
            test_id=len(self.actions_data) + 1,
            Xpath="",
            PARAMETERS={"输入文本": self.last_input["value"]},
        )
        self.actions_data.append(action_data)
        self.last_input = None

    def track_control(self, control):
        if control is None:
            return
        try:
            self.ui_cmd_queue.put({"cmd": "set_control", "control": control})
            info = control_metadata(control)
            push_message(f"锁定控件: {info.get('Name', '')} ({info.get('ControlType', '')})")
        except Exception as exc:
            push_message(f"更新高亮控件失败: {exc}")

    def _append_mouse_action(self, action_name, xpath, control=None, parameters=None):
        metadata = control_metadata(control)
        action_data = format_action_data_by_xpath(
            action_name=action_name,
            test_id=len(self.actions_data) + 1,
            Xpath=xpath,
            PARAMETERS=parameters or {},
        )
        # Store the selected control's descriptive fields separately from XPath.
        location = action_data["LOCATION"]
        location.update({
            "WindowName": metadata.get("Name", "") if metadata.get("ControlType") == "WindowControl" else "",
            "Name": metadata.get("Name", ""),
            "ClassName": metadata.get("ClassName", ""),
            "ControlType": metadata.get("ControlType", ""),
            "AutomationId": metadata.get("AutomationId", ""),
        })
        self.actions_data.append(action_data)
        return len(self.actions_data) - 1

    def on_click(self, x, y, button, pressed):
        try:
            if pressed:
                self.flush_last_input()
                current_time = time.time()
                xpath, control = get_control_info(x, y)
                self.track_control(control)

                if button == Button.left:
                    if self.last_click_action_index is not None and current_time - self.last_click_time < 0.35:
                        # Replace the preceding click with a double-click action.
                        if self.last_click_action_index < len(self.actions_data):
                            self.actions_data.pop(self.last_click_action_index)
                        index = self._append_mouse_action("双击", xpath, control, {"x": -1, "y": -1})
                        self.last_click_action_index = index
                    else:
                        self.last_click_action_index = self._append_mouse_action(
                            "点击", xpath, control, {"x": -1, "y": -1}
                        )
                elif button == Button.right:
                    self._append_mouse_action("右击", xpath, control, {"x": -1, "y": -1})
                elif button == Button.middle:
                    self._append_mouse_action("中击", xpath, control, {"x": -1, "y": -1})

                self.last_click_time = current_time
                self.last_click_position = (int(x), int(y))
            else:
                current_time = time.time()
                # A release at a different point after a long press is treated as drag.
                if self.last_click_time and current_time - self.last_click_time > 0.2 and (
                    int(x), int(y)
                ) != self.last_click_position:
                    src_xpath, src_control = get_control_info(*self.last_click_position)
                    dest_xpath, dest_control = get_control_info(x, y)
                    self.track_control(dest_control)
                    dest = control_metadata(dest_control)
                    parameters = {
                        "目的控件父窗口名称": dest.get("Name", ""),
                        "目的控件Name": dest.get("Name", ""),
                        "目的控件ClassName": dest.get("ClassName", ""),
                        "目的控件ControlType": dest.get("ControlType", ""),
                        "目的控件AutomationId": dest.get("AutomationId", ""),
                        "目的控件Xpath": dest_xpath,
                    }
                    if self.last_click_action_index is not None and self.last_click_action_index < len(self.actions_data):
                        self.actions_data.pop(self.last_click_action_index)
                    self._append_mouse_action("拖拽", src_xpath, src_control, parameters)
                    self.last_click_action_index = None
        except Exception as exc:
            push_message(f"鼠标事件处理错误: {exc}")

    def on_scroll(self, x, y, dx, dy):
        # Keep scroll recording intentionally conservative: wheel delta units vary by device.
        return

    def _pressed_vk_numbers(self):
        result = []
        for vk, name in VK_KEY_NAME.items():
            if name in self.pressed_keys:
                result.append(vk)
        return result

    @staticmethod
    def _key_vk(key):
        try:
            return key.vk
        except AttributeError:
            try:
                return key.value.vk
            except Exception:
                return None

    def on_press(self, key):
        try:
            if key == keyboard.Key.esc:
                self.stop()
                return
            vk_number = self._key_vk(key)
            key_name = VK_KEY_NAME.get(vk_number, str(key))
            if key_name not in self.pressed_keys:
                self.pressed_keys.add(key_name)
                self.pressed_key_sequence.append(key_name)

            if len(self.pressed_keys) > 1 and any(vk in MODIFIER_VK for vk in self._pressed_vk_numbers()):
                self.flush_last_input()
                combo = "+".join(self.pressed_key_sequence)
                self.actions_data.append(format_action_data_by_xpath(
                    "组合键", len(self.actions_data) + 1, "",
                    {"组合键": combo},
                ))
                self.combo_handled = True
        except Exception as exc:
            push_message(f"键盘按下事件处理错误: {exc}")

    def on_release(self, key):
        try:
            vk_number = self._key_vk(key)
            key_name = VK_KEY_NAME.get(vk_number, str(key))
            self.pressed_keys.discard(key_name)
            if key_name in self.pressed_key_sequence:
                self.pressed_key_sequence.remove(key_name)

            if self.combo_handled:
                if not self.pressed_keys:
                    self.combo_handled = False
                    self.pressed_key_sequence.clear()
                return

            if vk_number in INPUT_VK_KEY:
                now = time.time()
                if self.last_input and now - self.last_input_time < self.input_merge_interval:
                    self.last_input["value"] += key_name
                else:
                    self.flush_last_input()
                    self.last_input = {"value": key_name}
                self.last_input_time = now
            else:
                self.flush_last_input()
                self.actions_data.append(format_action_data_by_xpath(
                    "键盘点击", len(self.actions_data) + 1, "",
                    {"键盘按键": key_name},
                ))
        except Exception as exc:
            push_message(f"键盘释放事件处理错误: {exc}")


def on_action_callback(action_data):
    """Print and append recorded action data to a timestamped Python file."""
    global RUN_TIME
    action_name = f"TEST_INFO_{action_data['TEST_ID']}"
    push_message(f"\n{action_name} = {action_data}")
    output_path = Path(f"Record{RUN_TIME}.py")
    with output_path.open("a", encoding="utf-8") as file:
        file.write(f"\n{action_name} = {action_data!r}\n")


def on_close_callback():
    push_message(f"\033[1;32m{'录制结束'.center(52, '-')}\033[0m")


def record_help():
    push_message(f"\033[1;33m{'控件录制'.center(52)}\033[0m")
    push_message("\033[1;32m支持录制操作:\033[0m")
    push_message(f"\033[1;34m{'鼠标事件'.center(52, '-')}\033[0m")
    push_message("1. 鼠标点击（点击控件时自动生成 winuia-auto UIXPath 并显示高亮框）")
    push_message("2. 鼠标双击")
    push_message("3. 鼠标右击")
    push_message("4. 鼠标拖拽")
    push_message(f"\033[1;34m{'键盘事件'.center(52, '-')}\033[0m")
    push_message("1. 键盘输入")
    push_message("2. 键盘按键")
    push_message("3. 键盘组合键")
    push_message("\033[1;31mESC键: 停止录制\033[0m")


def run_record(write_file=True):
    """Start the recorder. Recorded output is data, not an easy-uiauto run_action script."""
    global RUN_TIME
    RUN_TIME = time.strftime("%Y%m%d%H%M%S", time.localtime())
    if write_file:
        with open(f"Record{RUN_TIME}.py", "w", encoding="utf-8") as file:
            file.write(
                "# -*- coding: utf-8 -*-\n"
                f"# winuia-auto recorder output: {RUN_TIME}\n"
                "from winuia.uia_xpath import UIXPath\n\n"
                "# Recorded TEST_INFO_* dictionaries follow.\n"
            )
    record_help()
    record_thread = RecordThread(action_callback=on_action_callback, close_callback=on_close_callback)
    try:
        record_thread.start()
        record_thread.join()
    except KeyboardInterrupt:
        push_message("用户中断录制")
        record_thread.stop()
    except Exception as exc:
        push_message(f"录制出错: {exc}")
        record_thread.stop()


if __name__ == "__main__":
    run_record(True)
