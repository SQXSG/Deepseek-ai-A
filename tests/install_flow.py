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
addon = link.parent / "大肥魚擴充功能"
if not wait(lambda: {p.name for p in addon.glob("*")} == {p.name for p in Path("extension").iterdir()}, 20):
    fail("extension folder missing on the desktop")
print("EXTENSION ON DESKTOP OK")
subprocess.run(["taskkill", "/f", "/im", "Fatfish.exe"], check=True)
time.sleep(2)
os.startfile(link)
if not wait(lambda: window("大肥魚控制台"), 60):
    fail("shortcut did not open the app")


def pids():
    out = subprocess.run(["tasklist", "/fi", "imagename eq Fatfish.exe", "/fo", "csv", "/nh"],
                         capture_output=True, text=True).stdout
    return {line.split('","')[1] for line in out.splitlines() if "Fatfish.exe" in line}


# 別的程式還在用大肥魚的 DLL（例如由大肥魚打開的遊戲）：更新不能卡住
inside = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Fatfish" / "_internal"
dll = next(p for p in (inside / "msvcp140.dll", inside / "VCRUNTIME140.dll") if p.exists())
holder = subprocess.Popen([sys.executable, "-c", f"import ctypes,time;ctypes.WinDLL({str(dll)!r});print('held',flush=True);time.sleep(600)"],
                          stdout=subprocess.PIPE, text=True)
assert holder.stdout.readline().strip() == "held"
try:
    dll.unlink()
    fail("the DLL was not really in use")
except PermissionError:
    print("DLL IN USE", dll.name)
# 手動更新，大肥魚還開著：詢問後關閉，再繼續安裝
time.sleep(4)
old = pids()
subprocess.Popen(["dist\\Fatfish-Setup.exe"])
u.FindWindowExW.restype = ctypes.c_void_p
if not wait(lambda: u.FindWindowW("#32770", None), 30):
    fail("no question about closing the running app")
time.sleep(1)
pyautogui.screenshot("screens/3-close.png")
texts()
u.SetForegroundWindow(ctypes.c_void_p(u.FindWindowW("#32770", None)))
time.sleep(0.5)
pyautogui.press("enter")
if not wait(lambda: not pids() & old, 30):
    fail("running app was not closed")
if not wait(lambda: window("安裝大肥魚"), 30):
    fail("setup did not continue")
time.sleep(2)
u.SetForegroundWindow(ctypes.c_void_p(window("安裝大肥魚")))
time.sleep(0.5)
pyautogui.hotkey("alt", "i")
if not wait(lambda: window("大肥魚控制台"), 180):
    fail("app did not reopen after manual update")
moved = list((inside.parent / "_old").glob("*"))
if not dll.exists() or not any(dll.name in p.name for p in moved) or holder.poll() is not None:
    fail(f"file in use was not moved away: {moved}")
print("LOCKED DLL OK", [p.name for p in moved])
holder.kill()
holder.wait()
print("MANUAL UPDATE OK")

# 從程式裡更新：不用按任何按鈕，會自己關閉、安裝、重新打開
time.sleep(4)
old = pids()
subprocess.run(["dist\\Fatfish-Setup.exe", "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/UPDATE=1"], check=True)
if not wait(lambda: pids() and not pids() & old and window("大肥魚控制台"), 60):
    fail("app did not reopen after self update")
if (inside.parent / "_old").exists():
    fail("old files were not cleaned up")
print("SELF UPDATE OK")
subprocess.run(["taskkill", "/f", "/im", "Fatfish.exe"], check=True)
print("INSTALL FLOW OK")
