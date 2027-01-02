"""Chrome 擴充功能：把解壓縮好的資料夾放到桌面，使用者不用自己找 zip。"""
import os
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parent / "extension"
NAME = "大肥魚擴充功能"


def desktop():
    """真正的桌面位置；桌面可能被 OneDrive 移到別的地方。"""
    if sys.platform == "win32":
        import ctypes
        path = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, path) == 0 and path.value:
            return Path(path.value)
    return Path.home() / "Desktop"


def folder():
    return desktop() / NAME


def put(target=None, source=SOURCE):
    """放到桌面，內容不同的檔案才更新。回傳資料夾位置。"""
    target = Path(target or folder())
    files = [p for p in sorted(Path(source).iterdir()) if p.is_file()]
    if not files:
        raise OSError("大肥魚裡缺少擴充功能檔案，請重新安裝")
    target.mkdir(parents=True, exist_ok=True)
    for src in files:
        new, old = src.read_bytes(), target / src.name
        if not old.exists() or old.read_bytes() != new:
            part = target / (src.name + ".part")
            part.write_bytes(new)
            os.replace(part, old)
    return target
