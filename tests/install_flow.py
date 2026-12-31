"""像使用者一樣安裝：打開安裝檔、按確認安裝、檢查捷徑、確認程式自動打開。"""
import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

import pyautogui

Path("screens").mkdir(exist_ok=True)
u = ctypes.windll.user32
u.FindWindowW.restype = ctypes.c_void_p


def wait(check, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.5)
    return False


def texts():
    """列出所有可見視窗與其中的文字。"""
    kind = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def read(hwnd):
        buf = ctypes.create_unicode_buffer(500)
        u.GetWindowTextW(ctypes.c_void_p(hwnd), buf, 500)
        return buf.value

    def child(hwnd, _):
        if u.IsWindowVisible(ctypes.c_void_p(hwnd)) and read(hwnd):
            print("    |", repr(read(hwnd)))
        return True

    def top(hwnd, _):
        if u.IsWindowVisible(ctypes.c_void_p(hwnd)) and read(hwnd):
            print("  WINDOW", repr(read(hwnd)))
            u.EnumChildWindows(ctypes.c_void_p(hwnd), kind(child), None)
        return True
    u.EnumWindows(kind(top), None)
    sys.stdout.flush()


def fail(text):
    texts()
    pyautogui.screenshot("screens/fail.png")
    print("::error::" + text)
    sys.exit(1)


def window(title):
    return u.FindWindowW(None, title)


subprocess.Popen(["dist\\Fatfish-Setup.exe"])
if not wait(lambda: window("安裝大肥魚"), 60):
    fail("setup window did not open")
time.sleep(2)
pyautogui.screenshot("screens/1-confirm.png")
texts()
u.SetForegroundWindow(ctypes.c_void_p(window("安裝大肥魚")))
time.sleep(0.5)
pyautogui.hotkey("alt", "i")
if not wait(lambda: window("大肥魚控制台"), 180):
    fail("app did not open after install")
time.sleep(6)
pyautogui.screenshot("screens/2-app.png")
texts()
link = Path(os.environ["USERPROFILE"]) / "Desktop" / "大肥魚.lnk"
if not link.exists() or link.stat().st_size == 0:
    fail("desktop shortcut missing")
subprocess.run(["taskkill", "/f", "/im", "Fatfish.exe"], check=True)
time.sleep(2)
os.startfile(link)
if not wait(lambda: window("大肥魚控制台"), 60):
    fail("shortcut did not open the app")
subprocess.run(["taskkill", "/f", "/im", "Fatfish.exe"], check=True)
print("INSTALL FLOW OK")
