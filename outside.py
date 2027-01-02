"""啟動別的程式。

打包後，大肥魚的 _internal 是 Windows 找 DLL 的位置，而且會傳給它啟動的程式。
遊戲或 Ollama 因此可能一直用著大肥魚的 DLL，害更新時無法替換。啟動前先還原，啟動後再設回來。"""
import os
import subprocess
import sys
import threading
import webbrowser
from contextlib import contextmanager

LOCK = threading.Lock()


@contextmanager
def clean():
    home = getattr(sys, "_MEIPASS", None)
    if sys.platform != "win32" or not home:
        yield
        return
    import ctypes
    with LOCK:
        ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:
            yield
        finally:
            ctypes.windll.kernel32.SetDllDirectoryW(home)


def run(command, **how):
    with clean():
        return subprocess.Popen(command, **how)


def start(path):
    with clean():
        os.startfile(path)


def web(url):
    with clean():
        webbrowser.open(url)


def dll_directory():
    """目前傳給其他程式的 DLL 位置，測試用。"""
    import ctypes
    text = ctypes.create_unicode_buffer(1000)
    ctypes.windll.kernel32.GetDllDirectoryW(1000, text)
    return text.value
