"""檢查新版並下載安裝檔。只從自己的 GitHub 發布頁下載，並核對 SHA-256。"""
import hashlib
import json
import re
import urllib.request
from pathlib import Path

LATEST = "https://api.github.com/repos/SQXSG/Deepseek-ai-A/releases/latest"
FILES = "https://github.com/SQXSG/Deepseek-ai-A/releases/download/"
SITE = "https://sqxsg.github.io/Deepseek-ai-A/"
SETUP = "Fatfish-Setup.exe"


def site(version):
    """更新日誌頁。帶著目前版本，網頁檢查完會自己關閉。"""
    return f"{SITE}?from={version}#changelog"


def number(text):
    return tuple(int(n) for n in re.findall(r"\d+", text)[:3])


def open_url(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Fatfish"}), timeout=30)


def newest():
    """回傳最新版的 {version, url, sha256, size}。"""
    with open_url(LATEST) as r:
        data = json.loads(r.read())
    asset = next(a for a in data["assets"] if a["name"] == SETUP)
    url, digest = asset["browser_download_url"], asset.get("digest") or ""
    if not url.startswith(FILES) or not digest.startswith("sha256:"):
        raise ValueError("發布資料不完整")
    return {"version": data["tag_name"].lstrip("v"), "url": url,
            "sha256": digest[7:].lower(), "size": int(asset["size"])}


def download(info, folder, progress=lambda percent: None):
    """下載並核對安裝檔，內容不符就刪除。"""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path, check, got = folder / SETUP, hashlib.sha256(), 0
    with open_url(info["url"]) as r, path.open("wb") as f:
        while chunk := r.read(1 << 18):
            f.write(chunk)
            check.update(chunk)
            got += len(chunk)
            progress(min(100, got * 100 // max(info["size"], 1)))
    if check.hexdigest() != info["sha256"]:
        path.unlink()
        raise ValueError("下載的檔案不完整，請再試一次")
    return path
