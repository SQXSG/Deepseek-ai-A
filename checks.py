"""啟動台：檢查並啟動明日方舟、Ollama、模型。"""
import json
import os
import shutil
import subprocess
import urllib.request
import webbrowser
from pathlib import Path

TAGS_URL = "http://127.0.0.1:11434/api/tags"
SHORTCUT_NAMES = ["明日方舟", "arknights"]
LAUNCHER_NAMES = ["鷹角啟動器", "鹰角启动器", "hypergryph launcher"]
NOT_THIS_GAME = ["終末地", "终末地", "endfield", "uninstall", "卸载", "解除安裝"]


def ollama_models():
    """回傳已安裝的模型清單；Ollama 沒開時回傳 None。"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(TAGS_URL, timeout=2) as r:
            return [m["name"] for m in json.loads(r.read())["models"]]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def runner_missing(folder=None):
    """Ollama 0.30 起靠 llama-server.exe 執行模型；安裝不完整時會缺少它。"""
    folder = Path(folder or Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama")
    if not (folder / "ollama.exe").exists():
        return False  # 不是裝在預設位置，無法判斷
    if any((folder / p / "llama-server.exe").exists() for p in ("", "lib/ollama")):
        return False
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(TAGS_URL.replace("tags", "version"), timeout=2) as r:
            major, minor = json.loads(r.read())["version"].split(".")[:2]
            return (int(major), int(minor)) >= (0, 30)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def repair_ollama():
    webbrowser.open("https://ollama.com/download/windows")
    return "已打開 Ollama 下載頁。下載後直接安裝就好，不要先解除安裝，否則模型可能會被刪除"


def memory_left():
    """Windows 還能分配幾 GB 記憶體；讀不到時回傳 None。"""
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("ram", "ram_free", "page", "page_free", "v", "v_free", "x")]
    s = Status()
    s.size = ctypes.sizeof(s)
    try:
        ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    except (AttributeError, OSError):
        return None
    return s.page_free / 2 ** 30 if ok else None


def has_model(models, wanted):
    wanted = wanted if ":" in wanted else wanted + ":latest"
    return wanted in (models or [])


def shortcut_dirs():
    parts = [("APPDATA", "Microsoft/Windows/Start Menu/Programs"),
             ("PROGRAMDATA", "Microsoft/Windows/Start Menu/Programs"),
             ("USERPROFILE", "Desktop"), ("OneDrive", "Desktop"), ("PUBLIC", "Desktop")]
    return [Path(os.environ[env]) / sub for env, sub in parts if os.environ.get(env)]


def find_game(dirs=None):
    """從桌面和開始選單找遊戲捷徑，找不到就找鷹角啟動器。"""
    links = []
    for folder in dirs or shortcut_dirs():
        try:
            links += [p for p in folder.rglob("*") if p.suffix.lower() in (".lnk", ".url")]
        except OSError:
            continue
    links = [p for p in links if not any(w in p.stem.lower() for w in NOT_THIS_GAME)]
    for names in (SHORTCUT_NAMES, LAUNCHER_NAMES):
        for p in links:
            if any(n in p.stem.lower() for n in names):
                return str(p)
    return ""


def start_ollama():
    """啟動 Ollama；沒有安裝就打開下載頁。回傳提示文字。"""
    app = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama app.exe"
    if app.exists():
        os.startfile(app)
        return "正在啟動 Ollama"
    exe = shutil.which("ollama")
    if exe:
        subprocess.Popen([exe, "serve"], creationflags=subprocess.CREATE_NO_WINDOW)
        return "正在啟動 Ollama"
    webbrowser.open("https://ollama.com/download")
    return "還沒安裝 Ollama，已打開下載頁"


def pull_model(model):
    exe = shutil.which("ollama") or str(
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe")
    if not Path(exe).exists():
        return "找不到 Ollama，請先安裝"
    subprocess.Popen([exe, "pull", model], creationflags=subprocess.CREATE_NEW_CONSOLE)
    return "正在新視窗下載模型，完成後會亮綠燈"
