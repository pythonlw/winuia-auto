#!python3
# -*- coding: utf-8 -*-
import os
import subprocess
import sys
import time

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import uiautomation as auto


def slight_curve(start_x, start_y, target_x, target_y, t):
    """
    A tiny custom curve example compatible with MoveTo(curveFunc=...).
    start_x: start_x parameter.
    start_y: start_y parameter.
    target_x: target_x parameter.
    target_y: target_y parameter.
    """
    bend = 18 * t * (1 - t)
    return (
        start_x + (target_x - start_x) * t,
        start_y + (target_y - start_y) * t + bend,
    )


def main():
    subprocess.Popen('notepad.exe', shell=True)
    window = auto.WindowControl(searchDepth=1, ClassName='Notepad')
    if not window.Exists(5):
        raise LookupError('Notepad was not found.')

    window.SetActive()
    edit = window.EditControl()

    edit.Click(humanLike=True, curveFunc=slight_curve, duration=0.8, jitter=4, waitTime=0.2)
    edit.SendKeys(
        'Human-like input demo from uiautomation 0.0.5{Enter}',
        humanLike=True,
        duration=0.6,
        intervalRange=(0.05, 0.16),
        errorRate=0.0,
    )
    edit.SendKeys(
        'MoveTo, Click, SendKeys, and WheelDown now accept humanLike=True.{Enter}',
        humanLike=True,
        duration=0.6,
        intervalRange=(0.04, 0.14),
    )
    edit.WheelDown(wheelTimes=2, humanLike=True, duration=0.5, intervalRange=(0.12, 0.28))

    time.sleep(1)
    window.GetWindowPattern().Close()
    auto.SendKeys('{Alt}n', waitTime=0.5)


if __name__ == '__main__':
    main()
