"""在 Windows 上實測：找到視窗、顯示提示、辨識文字、點擊、按鍵、交還、學習。"""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ["LOCALAPPDATA"] = str(tmp)
root_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root_dir))
import ctypes  # noqa: E402
import fatfish  # noqa: E402

ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
fatfish.DATA.mkdir(parents=True)
steps = []


class Ollama(http.server.BaseHTTPRequestHandler):
    def reply(self, data):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        self.reply({"models": [{"name": "deepseek-r1:14b"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "lessons" in body["format"]["properties"]:
            out = {"lessons": ["看到 START 時點擊它"]}
        else:
            seen = json.loads(body["messages"][1]["content"])["clickable"]
            start = [k for k, v in seen.items() if "START" in v]
            if start:
                out = {"action": "click", "target": start[0]}
            elif len(steps) < 3:
                out = {"action": "key", "target": "SPACE"}
            else:
                out = {"action": "handback", "target": "done"}
            steps.append(out)
        self.reply({"message": {"content": json.dumps(out)}})

    def log_message(self, *args):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 11434), Ollama)
threading.Thread(target=server.serve_forever, daemon=True).start()
mark = tmp / "mark"
game = subprocess.Popen([sys.executable, str(root_dir / "tests/fake_game.py"), str(mark)])
app = fatfish.App()
app.root.iconify()


def pump(until, seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.root.update()
        if until():
            return True
        time.sleep(0.02)
    return False


try:
    assert pump(lambda: app.checks.get("game") and app.checks["model"], 30), app.checks
    print("lights", app.checks)
    hwnd = app.win.find()
    app.win.u.SetForegroundWindow(app.win.w.HWND(hwnd))
    assert pump(app.win.attach, 15), "fake game never became the front window"
    app.start()
    assert app.banner.cget("text").startswith("大肥魚正在操作")
    assert app.win.is_front(), "banner stole focus"
    assert pump(lambda: app.state == "idle", 120), app.state
    print("steps", steps)
    print(app.logbox.get("1.0", "end").encode("ascii", "backslashreplace").decode())
    assert mark.exists(), "click did not reach the game"
    assert Path(str(mark) + ".key").exists(), "key did not reach the game"
    assert json.loads(fatfish.LESSON_FILE.read_text(encoding="utf-8")), "no lessons saved"
    print("E2E OK")
    code = 0
except AssertionError as e:
    print("::error::E2E failed:", str(e).encode("ascii", "backslashreplace").decode())
    print("log:", app.logbox.get("1.0", "end").encode("ascii", "backslashreplace").decode())
    code = 1
game.kill()
sys.stdout.flush()
os._exit(code)
