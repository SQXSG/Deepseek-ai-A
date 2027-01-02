"""接收 Chrome 擴充功能送來的影片內容。只聽本機（127.0.0.1），也只接受大肥魚自己的擴充功能。"""
import base64
import json
import os
import re
import secrets
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = 47831
EXTENSION = "chrome-extension://iagnpmpcddcameeadndhbfnhhbenmkgd"  # 由 manifest.json 的 key 決定，網頁無法冒用
VIDEO_URL = re.compile(r"https://(www\.youtube\.com/watch\?v=[\w-]{5,20}|www\.bilibili\.com/video/BV\w{6,14}/(\?p=\d{1,4})?)")
MOST = 400 * 2 ** 20  # 一支影片最多暫存多少


class Receiver:
    def __init__(self, folder, status=lambda: {}, port=PORT, origin=EXTENSION, drop=lambda name: None):
        self.folder, self.status, self.port, self.origin = Path(folder), status, port, origin
        self.drop = drop
        self.server, self.open, self.lock = None, {}, threading.Lock()

    def start(self):
        if self.server:
            return
        owner = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 30

            def do_POST(self):
                code, out = 400, {"error": "看不懂的內容"}
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                    if self.headers.get("Origin") != owner.origin or self.headers.get("Host") != f"127.0.0.1:{owner.port}":
                        code, out = 403, {"error": "只接受大肥魚的 Chrome 擴充功能"}
                    elif not 0 < size <= 12 * 2 ** 20:
                        code, out = 413, {"error": "內容太大"}
                    else:
                        code, out = 200, owner.handle(self.path, json.loads(self.rfile.read(size)))
                except (ValueError, KeyError, TypeError, AttributeError) as e:
                    out = {"error": str(e)[:200] or "看不懂的內容"}
                except OSError as e:
                    code, out = 500, {"error": f"無法暫存：{e.strerror or e}"}
                body = json.dumps(out, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        class Server(ThreadingHTTPServer):
            allow_reuse_address = os.name != "nt"  # Windows 上避免別的程式共用同一個埠
            daemon_threads = True
        self.server = Server(("127.0.0.1", self.port), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    def handle(self, path, data):
        if path == "/status":
            return self.status()
        if path == "/drop":  # 只會刪掉還在等待的影片
            self.drop(str(data["id"]))
            return {"ok": True}
        with self.lock:
            if path == "/open":
                return self.begin(data)
            video = self.open.get(str(data.get("id")))
            if not video:
                raise ValueError("這次的傳送已經中斷，請重新開始")
            return {"/part": self.part, "/frame": self.frame, "/close": self.close}[path](video, data)

    def begin(self, data):
        url = str(data["url"])
        if not VIDEO_URL.fullmatch(url):
            raise ValueError("只支援 YouTube 和 Bilibili 的影片")
        for old in self.open.values():  # 上一支沒傳完就換影片
            shutil.rmtree(old["folder"], ignore_errors=True)
        name = f"{int(time.time())}-{secrets.token_hex(4)}"
        folder = self.folder / name
        folder.mkdir(parents=True)
        subs = [{"t": int(s["t"]), "text": str(s["text"])[:300]} for s in data.get("subs", [])[:20000]]
        info = {"url": url, "title": str(data.get("title", ""))[:200], "desc": str(data.get("desc", ""))[:3000], "subs": subs}
        self.open = {name: {"folder": folder, "info": info, "bytes": 0, "parts": [], "frames": []}}
        return {"id": name}

    @staticmethod
    def save(video, name, text):
        raw = base64.b64decode(text, validate=True)
        video["bytes"] += len(raw)
        if video["bytes"] > MOST:
            raise ValueError("影片太長，放不下了")
        (video["folder"] / name).write_bytes(raw)
        return name

    def part(self, video, data):
        """一段聲音：16 kHz、16 位元、單聲道。rate 是播放速度，用來換算回影片時間。"""
        name = self.save(video, f"{len(video['parts']):05}.pcm", data["pcm"])
        video["parts"].append({"t": float(data["t"]), "rate": min(4.0, max(0.25, float(data["rate"]))), "file": name})
        return {"ok": True}

    def frame(self, video, data):
        if len(video["frames"]) < 200:
            name = self.save(video, f"{len(video['frames']):05}.jpg", data["jpeg"])
            video["frames"].append({"t": float(data["t"]), "file": name})
        return {"ok": True}

    def close(self, video, data):
        self.open.pop(data["id"])
        if not (video["info"]["subs"] or video["parts"] or video["frames"]):
            shutil.rmtree(video["folder"], ignore_errors=True)
            raise ValueError("沒有收到字幕、聲音或畫面")
        info = {**video["info"], "parts": video["parts"], "frames": video["frames"]}
        (video["folder"] / "video.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        return {"ok": True}

    def waiting(self):
        """已經收完、還沒學習的影片，先收到的排前面。關掉大肥魚也不會遺失。"""
        return sorted(p.parent for p in self.folder.glob("*/video.json"))

    def tidy(self):
        """啟動時清掉上次沒傳完的。"""
        for folder in self.folder.glob("*"):
            if folder.is_dir() and not (folder / "video.json").exists():
                shutil.rmtree(folder, ignore_errors=True)
