"""大肥魚：把明日方舟視窗交給本機 DeepSeek（Ollama）操作。只支援 Windows。"""
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import checks

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("LOCALAPPDATA", str(HERE))) / "Fatfish"  # 設定與紀錄，更新時保留
CONFIG_FILE = DATA / "config.json"
LESSON_FILE = DATA / "lessons.json"
LOG_FILE = DATA / "runs.jsonl"
OLLAMA = "http://127.0.0.1:11434/api/chat"

DEFAULTS = {
    "hotkey": "P",
    "window_titles": ["明日方舟", "Arknights"],  # 必須和視窗標題完全相同
    "model": "deepseek-r1:14b",
    "game_path": "",  # 遊戲或啟動器捷徑
    "goal": "進行集成戰略（肉鴿），選擇穩定的路線與招募。看不懂畫面或進入戰鬥時交還給我。",
}
# DeepSeek 只能按這六個鍵
KEYS = {"E": 0x45, "Q": 0x51, "F": 0x46, "V": 0x56, "ESC": 0x1B, "SPACE": 0x20}
HOTKEYS = {c: ord(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" if c not in KEYS}
HOTKEYS.update({f"F{i}": 0x6F + i for i in range(1, 13)})

# 畫面出現這些字就立刻停止
STOP_WORDS = ["儲值", "充值", "支付", "付款", "至純源石", "至纯源石"]
# 含有這些字的項目不會列為可點擊
BLOCK_WORDS = ["採購中心", "采购中心", "尋訪", "寻访", "組合包", "组合包", "帳號", "账号",
               "登出", "刪除", "删除", "放棄探索", "放弃探索", "放棄本次", "放弃本次"]

SYSTEM = """你是《明日方舟》的操作代理，正在控制遊戲視窗。
你看不到圖片，只會收到畫面文字辨識結果。每次只選一個動作：
- click：點擊文字，target 填 clickable 中的編號
- key：按鍵，target 只能是 E、Q、F、V、ESC、SPACE
- wait：等待畫面變化，target 留空
- handback：交還給玩家，target 填原因
規則：只根據提供的文字判斷，不可編造。上一步沒有效果時換一個做法。
不確定時選 handback。reason 用繁體中文，30 字以內。"""

ACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "reason": {"type": "string"},
        "action": {"type": "string", "enum": ["click", "key", "wait", "handback"]},
        "target": {"type": "string"},
    },
    "required": ["reason", "action", "target"],
}
LESSON_SCHEMA = {
    "type": "object",
    "properties": {"lessons": {"type": "array", "items": {"type": "string"}}},
    "required": ["lessons"],
}


class Handback(Exception):
    """停止操作，把控制權還給玩家。"""


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def ask_ollama(model, system, user, schema):
    body = {"model": model, "stream": False, "think": False, "format": schema,
            "options": {"temperature": 0.1, "num_ctx": 8192},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(2):
        req = urllib.request.Request(OLLAMA, json.dumps(body).encode("utf-8"),
                                     {"Content-Type": "application/json"})
        try:
            with opener.open(req, timeout=300) as r:
                text = json.loads(r.read())["message"]["content"]
            break
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise Handback(f"找不到模型，請執行 ollama pull {model}") from e
            if "think" not in body:
                raise Handback(f"Ollama 錯誤 {e.code}") from e
            del body["think"]  # 有些模型不支援這個選項
        except OSError as e:
            raise Handback("連不上 Ollama，請確認它已開啟") from e
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError("回覆中沒有 JSON")
    return json.loads(match.group())


def screen_check(items):
    for it in items:
        for word in STOP_WORDS:
            if word in it["text"]:
                raise Handback(f"畫面出現「{word}」")


def clickable(items):
    return [it for it in items if not any(w in it["text"] for w in BLOCK_WORDS)]


def find_again(old, items):
    """點擊前確認同一段文字還在原位附近。"""
    for it in items:
        if it["text"] == old["text"] and abs(it["x"] - old["x"]) < 40 and abs(it["y"] - old["y"]) < 40:
            return it
    return None


class Agent:
    """一次交接：從按下快捷鍵到交還控制權。"""

    def __init__(self, win, read, ask, cfg, lessons, stop, say=print, delay=1.2):
        self.win, self.read, self.ask = win, read, ask
        self.cfg, self.lessons, self.stop, self.say = cfg, lessons, stop, say
        self.delay = delay
        self.log = []

    def look(self):
        if self.stop.is_set():
            raise Handback("玩家停止")
        items = self.read(self.win.capture())
        screen_check(items)
        return items

    def decide(self, items):
        choices = clickable(items)
        prompt = json.dumps({
            "goal": self.cfg["goal"],
            "lessons": self.lessons,
            "recent": self.log[-6:],
            "screen": [it["text"] for it in items],
            "clickable": {str(i): it["text"] for i, it in enumerate(choices)},
        }, ensure_ascii=False)
        reply = self.ask(self.cfg["model"], SYSTEM, prompt, ACTION_SCHEMA)
        return choices, str(reply["action"]), str(reply["target"]).strip(), str(reply.get("reason", ""))

    def act(self, choices, action, target):
        """執行動作並回傳 (動作說明, 錯誤)。"""
        if action == "handback":
            raise Handback(target or "DeepSeek 不確定下一步")
        if action == "wait":
            self.stop.wait(2)
            return "等待", ""
        if action == "key":
            key = target.upper()
            if key not in KEYS:
                return f"按鍵 {target}", "不允許的按鍵"
            self.look()
            self.guard()
            self.win.press(KEYS[key])
            return f"按 {key}", ""
        if action == "click":
            if not target.isdecimal() or int(target) >= len(choices):
                return f"點擊 {target}", "沒有這個編號"
            old = choices[int(target)]
            now = find_again(old, self.look())
            if not now:
                return f"點擊「{old['text']}」", "畫面已改變，未點擊"
            self.guard()
            self.win.click(now["x"], now["y"])
            return f"點擊「{old['text']}」", ""
        return action, "未知動作"

    def guard(self):
        if self.stop.is_set():
            raise Handback("玩家停止")

    def run(self):
        """持續操作直到交還，回傳原因。"""
        stuck = 0
        try:
            items = self.look()
            while True:
                try:
                    choices, action, target, reason = self.decide(items)
                    did, error = self.act(choices, action, target)
                except (ValueError, KeyError, TypeError):
                    did, error, reason = "無", "回覆格式錯誤", ""
                self.stop.wait(self.delay)
                after = self.look()
                changed = {i["text"] for i in after} != {i["text"] for i in items}
                result = error or ("畫面有變化" if changed else "畫面沒有變化")
                self.log.append({"screen": [i["text"] for i in items][:25],
                                 "did": did, "reason": reason, "result": result})
                self.say(f"{did}：{reason}（{result}）")
                stuck = 0 if changed and not error else stuck + 1
                if stuck >= 5:
                    raise Handback("連續 5 次沒有進展")
                items = after
        except Handback as e:
            return str(e)

    def learn(self):
        """從這次紀錄整理經驗，最多 20 條。"""
        if len(self.log) < 3:
            return self.lessons
        system = ("你是《明日方舟》教練。根據操作紀錄更新經驗，寫成「遇到什麼畫面時，應該做什麼」。"
                  "只根據紀錄，不可編造；合併重複內容，刪除被推翻的經驗，最多 20 條，用繁體中文。")
        user = json.dumps({"lessons": self.lessons, "log": self.log[-30:]}, ensure_ascii=False)
        found = self.ask(self.cfg["model"], system, user, LESSON_SCHEMA)["lessons"]
        found = [str(x).strip()[:200] for x in found if str(x).strip()][:20]
        return found or self.lessons


class GameWindow:
    """只對指定標題的前景視窗截圖和輸入。"""

    def __init__(self, titles):
        import ctypes
        from ctypes import wintypes as w
        self.c, self.w, self.titles, self.hwnd = ctypes, w, titles, None
        u = self.u = ctypes.WinDLL("user32")
        u.GetForegroundWindow.restype = w.HWND
        u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
        u.GetClientRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        u.ClientToScreen.argtypes = [w.HWND, ctypes.POINTER(w.POINT)]
        u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [w.POINT], w.HWND
        u.GetAncestor.argtypes, u.GetAncestor.restype = [w.HWND, w.UINT], w.HWND
        u.GetAsyncKeyState.argtypes, u.GetAsyncKeyState.restype = [ctypes.c_int], ctypes.c_short
        self.enum_type = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        u.EnumWindows.argtypes = [self.enum_type, w.LPARAM]
        u.IsWindowVisible.argtypes = [w.HWND]
        u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        k, a = self.k, self.a = ctypes.WinDLL("kernel32"), ctypes.WinDLL("advapi32")
        k.OpenProcess.argtypes, k.OpenProcess.restype = [w.DWORD, w.BOOL, w.DWORD], w.HANDLE
        k.CloseHandle.argtypes = [w.HANDLE]
        a.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
        size = ctypes.c_size_t
        u.keybd_event.argtypes = [w.BYTE, w.BYTE, w.DWORD, size]
        u.mouse_event.argtypes = [w.DWORD, w.DWORD, w.DWORD, w.DWORD, size]

    def title_ok(self, hwnd):
        buf = self.c.create_unicode_buffer(256)
        self.u.GetWindowTextW(hwnd, buf, 256)
        return buf.value.strip() in self.titles

    def is_front(self):
        hwnd = self.u.GetForegroundWindow()
        return bool(hwnd) and self.title_ok(hwnd) and self.hwnd in (None, hwnd)

    def find(self):
        """找到已開啟的遊戲視窗，沒有則回傳 None。"""
        found = []

        def each(hwnd, _):
            if self.u.IsWindowVisible(hwnd) and self.title_ok(hwnd):
                found.append(hwnd)
                return False
            return True
        self.u.EnumWindows(self.enum_type(each), 0)
        return found[0] if found else None

    def can_control(self, hwnd):
        """遊戲以系統管理員執行、但大肥魚沒有時，Windows 會擋下輸入。"""
        if self.c.windll.shell32.IsUserAnAdmin():
            return True
        k, a, w = self.k, self.a, self.w
        pid = w.DWORD()
        self.u.GetWindowThreadProcessId(hwnd, self.c.byref(pid))
        process = k.OpenProcess(0x1000, False, pid.value)
        if not process:
            return False
        token = w.HANDLE()
        ok = a.OpenProcessToken(process, 0x0008, self.c.byref(token))
        if ok:
            k.CloseHandle(token)
        k.CloseHandle(process)
        return bool(ok)

    def attach(self):
        self.hwnd = None
        if self.is_front():
            self.hwnd = self.u.GetForegroundWindow()
        return bool(self.hwnd)

    def check(self):
        if not self.hwnd or not self.is_front():
            raise Handback("已離開明日方舟視窗")

    def rect(self):
        r, p = self.w.RECT(), self.w.POINT(0, 0)
        self.u.GetClientRect(self.hwnd, self.c.byref(r))
        self.u.ClientToScreen(self.hwnd, self.c.byref(p))
        return p.x, p.y, r.right, r.bottom

    def capture(self):
        from PIL import ImageGrab
        self.check()
        x, y, width, height = self.rect()
        if width < 100 or height < 100:
            raise Handback("遊戲視窗太小或已縮到最小")
        return ImageGrab.grab((x, y, x + width, y + height), all_screens=True)

    def click(self, x, y):
        self.check()
        left, top, width, height = self.rect()
        if not (0 <= x < width and 0 <= y < height):
            raise Handback("點擊位置超出遊戲視窗")
        px, py = left + int(x), top + int(y)
        hit = self.u.WindowFromPoint(self.w.POINT(px, py))
        if self.u.GetAncestor(hit, 2) != self.hwnd:
            raise Handback("點擊位置被其他視窗擋住")
        self.u.SetCursorPos(px, py)
        time.sleep(0.08)
        self.check()
        self.u.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.06)
        self.u.mouse_event(0x0004, 0, 0, 0, 0)

    def press(self, vk):
        self.check()
        scan = self.u.MapVirtualKeyW(vk, 0)
        self.u.keybd_event(vk, scan, 0, 0)
        time.sleep(0.06)
        self.u.keybd_event(vk, scan, 2, 0)

    def key_down(self, vk):
        return bool(self.u.GetAsyncKeyState(vk) & 0x8000)


class Reader:
    """畫面文字辨識。"""

    def __init__(self):
        self.engine = None

    def __call__(self, image):
        import numpy as np
        if self.engine is None:
            from rapidocr import RapidOCR
            self.engine = RapidOCR()
        out = self.engine(np.asarray(image.convert("RGB"))[:, :, ::-1].copy())
        if out.boxes is None or out.txts is None:
            return []
        items = []
        for box, text, score in zip(out.boxes, out.txts, out.scores):
            text = text.strip()
            if not text or float(score) < 0.6 or "大肥" in text:  # 略過自己的提示
                continue
            items.append({"text": text, "x": float(sum(p[0] for p in box)) / 4,
                          "y": float(sum(p[1] for p in box)) / 4})
        return items[:80]


class App:
    def __init__(self):
        import tkinter as tk
        self.tk = tk
        self.cfg = {**DEFAULTS, **load(CONFIG_FILE, {})}
        if self.cfg["hotkey"] not in HOTKEYS:
            self.cfg["hotkey"] = "P"
        self.lessons = load(LESSON_FILE, [])
        self.reader = Reader()
        self.win = GameWindow(self.cfg["window_titles"])
        self.state, self.stop, self.was_down, self.messages = "idle", threading.Event(), False, []

        root = self.root = tk.Tk()
        root.title("大肥魚控制台")
        root.resizable(False, False)
        if (HERE / "fatfish.ico").exists():
            root.iconbitmap(str(HERE / "fatfish.ico"))
        self.make_launchpad()
        box = tk.Frame(root, padx=16, pady=14)
        box.pack()
        self.status = tk.Label(box, font=("Microsoft JhengHei UI", 13, "bold"),
                               anchor="w", justify="left", wraplength=440)
        self.status.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
        tk.Label(box, text="快捷鍵").grid(row=1, column=0, sticky="w")
        self.hotkey = tk.StringVar(value=self.cfg["hotkey"])
        tk.OptionMenu(box, self.hotkey, *HOTKEYS).grid(row=1, column=1, sticky="w")
        tk.Label(box, text="模型").grid(row=2, column=0, sticky="w")
        self.model = tk.Entry(box, width=36)
        self.model.insert(0, self.cfg["model"])
        self.model.grid(row=2, column=1, sticky="w", pady=4)
        tk.Label(box, text="目標").grid(row=3, column=0, sticky="nw")
        self.goal = tk.Text(box, width=44, height=4)
        self.goal.insert("1.0", self.cfg["goal"])
        self.goal.grid(row=3, column=1)
        tk.Button(box, text="儲存設定", command=self.save_settings).grid(
            row=4, column=1, sticky="w", pady=8)
        self.logbox = tk.Text(box, width=52, height=10, state="disabled")
        self.logbox.grid(row=5, column=0, columnspan=2)
        self.make_overlay()
        self.idle_text()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(30, self.tick)
        threading.Thread(target=self.watch, daemon=True).start()

    # 啟動台 ---------------------------------------------------------------
    def make_launchpad(self):
        tk, font = self.tk, "Microsoft JhengHei UI"
        pad = tk.Frame(self.root, bg="white", padx=16, pady=12)
        pad.pack(fill="x")
        self.hint = tk.Label(pad, text="正在檢查…", bg="white", fg="#17306e", anchor="w",
                             justify="left", wraplength=440, font=(font, 11, "bold"))
        self.hint.grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
        self.rows, self.checks = {}, {}
        rows = [("game", "明日方舟", "啟動", self.start_game),
                ("ollama", "Ollama", "啟動", lambda: self.write(checks.start_ollama())),
                ("model", "DeepSeek 模型", "下載", self.get_model),
                ("rights", "操作權限", "修正", self.restart_as_admin)]
        for i, (key, name, action, command) in enumerate(rows, 1):
            light = tk.Label(pad, text="●", bg="white", fg="#9aa3b5", font=(font, 16))
            light.grid(row=i, column=0)
            tk.Label(pad, text=name, bg="white", width=15, anchor="w", font=(font, 11)).grid(row=i, column=1)
            text = tk.Label(pad, text="檢查中", bg="white", width=18, anchor="w", font=(font, 10))
            text.grid(row=i, column=2)
            button = tk.Button(pad, text=action, command=command, width=8)
            button.grid(row=i, column=3, pady=2)
            self.rows[key] = (light, text, button)
        tk.Button(pad, text="一鍵啟動", command=self.start_all, bg="#3159e0", fg="white",
                  font=(font, 12, "bold")).grid(row=5, column=0, columnspan=3, sticky="we", pady=(10, 0))
        tk.Button(pad, text="遊戲位置", command=self.choose_game, width=8).grid(
            row=5, column=3, pady=(10, 0))

    def watch(self):
        """每 2 秒檢查一次，在背景執行。"""
        while True:
            try:
                hwnd = self.win.find()
                models = checks.ollama_models()
                state = {"game": bool(hwnd), "ollama": models is not None,
                         "model": checks.has_model(models, self.cfg["model"]),
                         "rights": self.win.can_control(hwnd) if hwnd else None}
                self.messages.append(("checks", state))
            except Exception as e:  # 檢查失敗不能影響操作
                self.messages.append(("log", f"狀態檢查失敗：{e}"))
                time.sleep(10)
            time.sleep(2)

    def show_checks(self, state):
        self.checks = state
        words = {"game": ("已啟動", "未啟動"), "ollama": ("已啟動", "未啟動"),
                 "model": ("已安裝", "未安裝"), "rights": ("正常", "需要系統管理員")}
        for key, (light, text, button) in self.rows.items():
            ok = state[key]
            if key == "model" and not state["ollama"]:
                ok = None
            light.config(fg={True: "#1a9b50", False: "#d93025", None: "#9aa3b5"}[ok])
            text.config(text={True: words[key][0], False: words[key][1],
                              None: "等待上方項目啟動"}[ok])
            button.config(state="normal" if ok is False else "disabled")
        if not state["game"]:
            hint = "請先啟動明日方舟"
        elif not state["ollama"]:
            hint = "請啟動 Ollama"
        elif not state["model"]:
            hint = "請下載 DeepSeek 模型"
        elif state["rights"] is False:
            hint = "遊戲以系統管理員執行，請按「修正」重開大肥魚"
        else:
            hint = f"全部就緒，切到明日方舟按 {self.cfg['hotkey']}"
        self.hint.config(text=hint)

    def choose_game(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(
            title="選擇明日方舟、鷹角啟動器或模擬器", parent=self.root,
            filetypes=[("程式或捷徑", "*.exe *.lnk *.url")])
        if path:
            self.cfg["game_path"] = path
            save(CONFIG_FILE, self.cfg)
            self.write(f"遊戲位置：{path}")
        return bool(path)

    def start_game(self):
        path = self.cfg["game_path"]
        if not path or not Path(path).exists():
            path = checks.find_game()
        if not path:
            self.write("找不到明日方舟，請選擇它的捷徑或程式")
            if not self.choose_game():
                return
            path = self.cfg["game_path"]
        try:
            os.startfile(path)
            self.write(f"正在開啟 {Path(path).stem}。如果出現啟動器，請在裡面按開始遊戲")
        except OSError as e:
            self.write(f"無法啟動遊戲：{e}")

    def get_model(self):
        from tkinter import messagebox
        model = self.cfg["model"]
        if messagebox.askokcancel("下載模型", f"要下載 {model} 嗎？檔案可能有數 GB。", parent=self.root):
            self.write(checks.pull_model(model))

    def start_all(self):
        if not self.checks:
            return
        if not self.checks["ollama"]:
            self.write(checks.start_ollama())
        elif not self.checks["model"]:
            self.get_model()
        if not self.checks["game"]:
            self.start_game()

    def restart_as_admin(self):
        import ctypes
        release_lock()
        args = None if getattr(sys, "frozen", False) else f'"{HERE / "fatfish.py"}"'
        result = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, args, str(HERE), 1)
        if result > 32:
            self.close()
        else:
            take_lock()
            self.write("沒有取得系統管理員權限")

    def make_overlay(self):
        """置頂提示。滑鼠可穿透，也不會搶走遊戲焦點。"""
        tk = self.tk
        o = self.overlay = tk.Toplevel(self.root, bg="#3159e0")
        o.overrideredirect(True)
        o.attributes("-topmost", True)
        o.attributes("-alpha", 0.0)
        self.banner = tk.Label(o, bg="#3159e0", fg="white", padx=18, pady=6,
                               font=("Microsoft JhengHei UI", 14, "bold"))
        self.banner.pack()

    def show_overlay(self, text):
        o, u = self.overlay, self.win.u
        self.banner.config(text=text)
        if text:
            o.update_idletasks()
            x, y, width, _ = self.win.rect()
            o.geometry(f"+{x + (width - o.winfo_reqwidth()) // 2}+{y + 4}")
        o.attributes("-alpha", 0.92 if text else 0.0)
        o.update_idletasks()
        hwnd = u.GetAncestor(self.win.w.HWND(o.winfo_id()), 2)
        style = u.GetWindowLongW(self.win.w.HWND(hwnd), -20)
        # LAYERED | TRANSPARENT | TOOLWINDOW | NOACTIVATE
        u.SetWindowLongW(self.win.w.HWND(hwnd), -20, style | 0x80000 | 0x20 | 0x80 | 0x8000000)

    def idle_text(self, note=""):
        self.status.config(text=f"{note}\n待命中：切到明日方舟，按 {self.cfg['hotkey']} 交給大肥魚".strip())

    def write(self, text):
        self.logbox.config(state="normal")
        self.logbox.insert("end", text + "\n")
        self.logbox.see("end")
        self.logbox.config(state="disabled")

    def save_settings(self):
        if self.state != "idle":
            self.write("請先停止操作，再修改設定")
            return
        self.cfg.update(hotkey=self.hotkey.get(), model=self.model.get().strip() or DEFAULTS["model"],
                        goal=self.goal.get("1.0", "end").strip() or DEFAULTS["goal"])
        save(CONFIG_FILE, self.cfg)
        self.was_down = True
        self.idle_text("設定已儲存")

    def tick(self):
        down = self.win.key_down(HOTKEYS[self.cfg["hotkey"]])
        if down and not self.was_down:
            if self.state == "running":
                self.stop.set()
                self.show_overlay("")
            elif self.state == "idle" and self.win.attach():
                self.start()
        self.was_down = down
        while self.messages:
            kind, value = self.messages.pop(0)
            if kind == "checks":
                self.show_checks(value)
            elif kind == "log":
                self.write(value)
            elif kind == "learning":
                self.state = "learning"
                self.show_overlay("")
                self.status.config(text=f"已交還控制權：{value}\n大肥魚正在學習這次操作…")
            else:
                self.state = "idle"
                self.idle_text(value)
        self.root.after(30, self.tick)

    def start(self):
        self.state, self.stop = "running", threading.Event()
        key = self.cfg["hotkey"]
        self.status.config(text=f"大肥魚正在操作，按 {key} 停止")
        self.show_overlay(f"大肥魚正在操作　按 {key} 停止")
        threading.Thread(target=self.work, args=(self.stop,), daemon=True).start()

    def work(self, stop):
        say = lambda text: self.messages.append(("log", text))
        try:
            agent = Agent(self.win, self.reader, ask_ollama, self.cfg, self.lessons, stop, say)
            reason = agent.run()
            self.messages.append(("learning", reason))
            say(f"已交還：{reason}")
            if agent.log:
                with LOG_FILE.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"time": datetime.now().isoformat(timespec="seconds"),
                                        "end": reason, "log": agent.log}, ensure_ascii=False) + "\n")
            try:
                self.lessons = agent.learn()
                save(LESSON_FILE, self.lessons)
                note = f"已交還：{reason}。目前有 {len(self.lessons)} 條經驗"
            except (Handback, ValueError, KeyError, TypeError) as e:
                note = f"已交還：{reason}。這次沒有學到經驗（{e}）"
        except Exception as e:  # 任何錯誤都要交還控制權並顯示原因
            self.messages.append(("learning", "程式錯誤"))
            say(f"錯誤：{type(e).__name__}: {e}")
            note = "程式發生錯誤，請看下方訊息"
        self.messages.append(("idle", note))

    def close(self):
        self.stop.set()
        self.root.destroy()


LOCK = []


def take_lock():
    """避免同時開兩個大肥魚。已有一個在執行時回傳 False。"""
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    handle = k.CreateMutexW(None, False, "FatfishController")
    if handle and ctypes.get_last_error() == 183:
        k.CloseHandle(ctypes.c_void_p(handle))
        return False
    LOCK[:] = [handle]
    return True


def release_lock():
    import ctypes
    if LOCK:
        ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(LOCK.pop()))


def selftest(report):
    """建置時確認打包後的程式能辨識文字並開啟控制台。"""
    import traceback
    from PIL import Image, ImageDraw
    code = 1
    try:
        image = Image.new("RGB", (640, 240), "white")
        ImageDraw.Draw(image).text((60, 80), "START 123", fill="black", font_size=64)
        texts = [i["text"] for i in Reader()(image)]
        assert any("START" in t for t in texts), texts
        app = App()
        app.root.update()
        app.root.destroy()
        result, code = f"ok {texts}", 0
    except Exception:
        result = traceback.format_exc()
    Path(report).write_text(result, encoding="utf-8")
    os._exit(code)


def main():
    if sys.platform != "win32":
        sys.exit("這個程式只支援 Windows")
    import ctypes
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)  # 讓座標和截圖一致
    except OSError:
        pass
    DATA.mkdir(parents=True, exist_ok=True)
    if sys.stderr is None:  # 從捷徑啟動時沒有主控台，改寫到紀錄檔
        sys.stdout = sys.stderr = (DATA / "fatfish.log").open("w", encoding="utf-8", buffering=1)
    if "--selftest" in sys.argv:
        selftest(sys.argv[-1])
    box = ctypes.windll.user32.MessageBoxW
    if not take_lock():
        box(None, "大肥魚已經在執行了", "大肥魚", 0x40)
        return
    try:
        App().root.mainloop()
    except Exception as e:
        box(None, f"無法啟動：{type(e).__name__}: {e}", "大肥魚", 0x10)
        raise


if __name__ == "__main__":
    main()
