"""大肥魚：把明日方舟視窗交給本機 DeepSeek（Ollama）操作。只支援 Windows。"""
import json
import os
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from functools import partial
from pathlib import Path

import cache
import checks
import hotkeys
import update
from brain import KEYS, MODES, THEMES, Agent, Finished, Formulas, Handback, Load, Plays, UserBusy, ask_ollama
from eyes import Eyes
from hotkeys import HOTKEYS
from version import VERSION
from vision import Reader, find_icons, preview

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("LOCALAPPDATA", str(HERE))) / "Fatfish"  # 設定與紀錄，更新時保留
CONFIG_FILE = DATA / "config.json"
LESSON_FILE = DATA / "lessons.json"
LOG_FILE = DATA / "runs.jsonl"
FORMULA_FILE = DATA / "formulas.json"
PLAY_FILE = DATA / "plays.json"

DEFAULTS = {
    "hotkey": "P",
    "window_titles": ["明日方舟", "Arknights"],  # 必須和視窗標題完全相同
    "model": "deepseek-r1:14b",
    "game_path": "",  # 遊戲或啟動器捷徑
    "goal": "",  # 玩家的補充說明
    "theme": "歲的界園志異",
    "mode": "auto",
    "pause_think": True,  # 作戰時用空白鍵暫停思考
    "battle_self": True,  # 沒學過的地圖自己打；關閉則請玩家示範
    "fast": True,  # 作戰時用 F 切換 2 倍速
    "idle_mode": "wait",  # 玩家操作時：wait 等待，learn 順便學習
    "num_ctx": 4096,  # 記憶長度
    "fps": 0,  # 背景每秒看幾次畫面；0 是自動
    "auto_clean": True,  # 自動清除暫存
    "max_minutes": 180,  # 最高思考時間
    "like": "K",  # 正讚
    "dislike": "L",  # 倒讚
    "see": False,  # 顯示 DeepSeek 看到的畫面
    "overlay_pos": [0.5, 0.13],  # 提示框位置：中心 x、上緣 y（相對於遊戲視窗）
}
TIMES = {"10 分鐘": 10, "20 分鐘": 20, "30 分鐘": 30, "45 分鐘": 45, "1 小時": 60, "1 小時 30 分鐘": 90,
         "2 小時": 120, "3 小時": 180, "4 小時": 240, "5 小時": 300, "6 小時": 360}
MEMORY = {"2048（最省，容易忘）": 2048, "4096（預設）": 4096, "8192": 8192, "16384（最占記憶體）": 16384}
FPS = {"自動（預設）": 0, "2 次": 2, "5 次": 5, "10 次": 10}


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def keep_shot(image, name):
    """保留最近的戰鬥截圖在自己電腦上，方便回報問題；不會上傳。"""
    folder = DATA / "battle"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        image.convert("RGB").save(folder / f"{datetime.now():%m%d-%H%M%S}-{name}.jpg", quality=85)
        for old in sorted(folder.glob("*.jpg"))[:-40]:
            old.unlink()
    except OSError:
        pass


class GameWindow:
    """只對指定標題的前景視窗截圖和輸入。"""

    def __init__(self, titles):
        import ctypes
        from ctypes import wintypes as w
        self.c, self.w, self.titles, self.hwnd, self.overlay = ctypes, w, titles, None, None
        self.acting, self.acted_at, self.user = False, 0.0, None  # 大肥魚自己的操作；玩家偵測
        self.handles, self.halt = set(), None  # 可以按的提示列；停止旗標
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
        u.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
        u.SetWindowDisplayAffinity.argtypes = [w.HWND, w.DWORD]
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
        if self.halt and self.halt.is_set():
            raise Finished("玩家停止")
        if not self.hwnd or not self.is_front():
            if self.user and self.user.busy():
                raise UserBusy("玩家正在操作")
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

    def cursor(self):
        """滑鼠在遊戲視窗內的相對位置（0 到 1）；在外面則回傳 None。"""
        p = self.w.POINT()
        self.u.GetCursorPos(self.c.byref(p))
        left, top, width, height = self.rect()
        if width < 1 or height < 1:
            return None
        if self.u.GetAncestor(self.u.WindowFromPoint(p), 2) in self.handles:
            return None  # 正在按提示列，不是在操作遊戲
        x, y = (p.x - left) / width, (p.y - top) / height
        return [round(x, 4), round(y, 4)] if 0 <= x < 1 and 0 <= y < 1 else None

    def point(self, x, y):
        """換算成螢幕座標，並確認那裡是遊戲視窗。"""
        left, top, width, height = self.rect()
        if not (0 <= x < width and 0 <= y < height):
            raise Handback("點擊位置超出遊戲視窗")
        px, py = left + int(x), top + int(y)
        hit = self.u.GetAncestor(self.u.WindowFromPoint(self.w.POINT(px, py)), 2)
        if hit not in {self.hwnd, self.overlay} | self.handles:
            raise Handback("點擊位置被其他視窗擋住")
        return px, py

    def let_through(self, on):
        """操作期間讓提示列不擋滑鼠，並標記這是大肥魚自己的操作。"""
        self.acting = on
        self.acted_at = time.time()
        for h in list(self.handles):
            style = self.u.GetWindowLongW(self.w.HWND(h), -20)
            self.u.SetWindowLongW(self.w.HWND(h), -20, style | 0x20 if on else style & ~0x20)

    def glide(self, x, y):
        """把滑鼠移動過去，不直接跳到目標，讓遊戲和玩家都看得到移動。"""
        p = self.w.POINT()
        self.u.GetCursorPos(self.c.byref(p))
        far = ((x - p.x) ** 2 + (y - p.y) ** 2) ** 0.5
        steps = max(1, int((0.08 + min(far / 8000, 0.22)) / 0.012))
        now = self.w.POINT()
        for i in range(1, steps + 1):
            self.check()
            px, py = p.x + (x - p.x) * i // steps, p.y + (y - p.y) * i // steps
            self.u.SetCursorPos(px, py)
            time.sleep(0.012)
            self.u.GetCursorPos(self.c.byref(now))
            if self.user and abs(now.x - px) + abs(now.y - py) > UserWatch.MOVE:
                self.user.touch()  # 移動途中被玩家拉走
                raise UserBusy("玩家正在操作")

    def click_at(self, x, y):
        _, _, width, height = self.rect()
        self.click(x * width, y * height)

    def drag(self, start, end, seconds):
        """重播玩家的點擊或拖曳。"""
        self.check()
        _, _, width, height = self.rect()
        ax, ay = self.point(start[0] * width, start[1] * height)
        bx, by = self.point(end[0] * width, end[1] * height)
        self.let_through(True)
        try:
            self.glide(ax, ay)
            time.sleep(0.03)
            self.u.mouse_event(0x0002, 0, 0, 0, 0)
            try:
                steps = max(1, int(min(max(seconds, 0.06), 3) / 0.015))
                for i in range(1, steps + 1):
                    time.sleep(0.015)
                    self.check()
                    self.u.SetCursorPos(ax + (bx - ax) * i // steps, ay + (by - ay) * i // steps)
                time.sleep(0.03)
            finally:
                self.u.mouse_event(0x0004, 0, 0, 0, 0)
        finally:
            self.let_through(False)

    def deploy(self, card, pick):
        """拿起幹員不放，截圖找能部署的格子，再放下並決定方向。

        pick(截圖, 拿起前的截圖, 是否最後一次) 回傳 (格子, 方向終點)、"wait" 再等一下，或 None 放回去。"""
        self.check()
        _, _, width, height = self.rect()
        p, down, up = self.w.POINT(), 0x0002, 0x0004

        def move(spot, seconds):
            x, y = self.point(spot[0] * width, spot[1] * height)
            self.u.GetCursorPos(self.c.byref(p))
            x0, y0, steps = p.x, p.y, max(2, int(seconds / 0.015))
            for i in range(1, steps + 1):
                self.check()
                self.u.SetCursorPos(x0 + (x - x0) * i // steps, y0 + (y - y0) * i // steps)
                time.sleep(0.015)
        self.let_through(True)
        try:
            before = self.capture()
            self.glide(*self.point(card[0] * width, card[1] * height))
            self.u.mouse_event(down, 0, 0, 0, 0)
            try:
                # 要真的拖進地圖，地板才會變綠
                move([card[0], 0.74], 0.12)
                move([card[0] * 0.5 + 0.25, 0.52], 0.15)
                for left in (3, 2, 1, 0):
                    time.sleep(0.25)
                    self.check()
                    spot = pick(self.capture(), before, left == 0)
                    if spot != "wait":
                        break
                move(spot[0] if spot else card, 0.2)
                time.sleep(0.08)
            finally:
                self.u.mouse_event(up, 0, 0, 0, 0)
            if not spot:
                return
            time.sleep(0.3)
            self.u.mouse_event(down, 0, 0, 0, 0)
            try:
                move(spot[1], 0.18)
                time.sleep(0.05)
            finally:
                self.u.mouse_event(up, 0, 0, 0, 0)
        finally:
            self.let_through(False)

    def click(self, x, y):
        self.check()
        px, py = self.point(x, y)
        self.let_through(True)
        try:
            self.glide(px, py)
            time.sleep(0.06)
            self.check()
            self.u.mouse_event(0x0002, 0, 0, 0, 0)
            time.sleep(0.06)
            self.u.mouse_event(0x0004, 0, 0, 0, 0)
        finally:
            self.let_through(False)

    def press(self, vk):
        self.check()
        scan = self.u.MapVirtualKeyW(vk, 0)
        self.acting = True
        try:
            self.u.keybd_event(vk, scan, 0, 0)
            time.sleep(0.06)
            self.u.keybd_event(vk, scan, 2, 0)
        finally:
            self.acting, self.acted_at = False, time.time()

    def key_hit(self, vk, was_down):
        """回傳 (現在是否按著, 是否剛按下)。就算按得很快、中間沒查到，也會算一次。"""
        state = self.u.GetAsyncKeyState(vk)
        down = bool(state & 0x8000)
        return down, (down or bool(state & 1)) and not was_down

    def key_down(self, vk):
        return bool(self.u.GetAsyncKeyState(vk) & 0x8000)


class UserWatch:
    """偵測玩家是否在操作。只看「有沒有動」，不記錄按了什麼。"""
    MOVE = 60    # 0.6 秒內移動超過這個距離（像素）才算，小幅震動不算
    QUIET = 5.0  # 停手幾秒後才接手

    def __init__(self, win, ignore):
        self.win, self.ignore, self.last = win, set(ignore), 0.0  # 快捷鍵與評價鍵不算操作

    def busy(self):
        return time.time() - self.last < self.QUIET

    def touch(self):
        self.last = time.time()

    def loop(self, stop):
        """只在大肥魚操控時執行。"""
        p, base, since = self.win.w.POINT(), None, 0.0
        # 剛開始就按著的鍵（例如快捷鍵）要先放開才算
        # 快捷鍵與評價鍵由介面查詢，這裡不碰，才不會把「剛按過」的記錄用掉
        keys = [vk for vk in range(1, 255) if vk not in self.ignore]
        held = {vk for vk in keys if self.win.key_down(vk)}
        while not stop.wait(0.03):
            now = time.time()
            if self.win.acting or now - self.win.acted_at < 0.12:
                base = None
                continue
            self.win.u.GetCursorPos(self.win.c.byref(p))
            if base is None or now - since > 0.6:
                base, since = (p.x, p.y), now
            elif abs(p.x - base[0]) + abs(p.y - base[1]) > self.MOVE:
                self.touch()
                base = None
            down = {vk for vk in keys if self.win.key_down(vk)}
            held &= down
            if down - held:
                self.touch()


class App:
    def __init__(self):
        import tkinter as tk
        self.tk = tk
        self.cfg = {**DEFAULTS, **load(CONFIG_FILE, {})}
        if not self.cfg.get("auto_sight"):  # 1.7.2 起預設為自動，舊設定改一次
            self.cfg.update(auto_sight=True, fps=0)
        for name in ("hotkey", "like", "dislike"):
            if self.cfg[name] not in HOTKEYS:
                self.cfg[name] = DEFAULTS[name]
        if len({self.cfg[n] for n in hotkeys.NAMES}) < 3:  # 設定檔裡重複時恢復預設
            self.cfg.update(hotkeys.NORMAL)
        self.agent, self.voted, self.vote_down = None, 0.0, set()
        self.flash, self.banner_now, self.thought_at = None, None, ("", 0.0, 0)
        if self.cfg["goal"].startswith("進行集成戰略（肉鴿），選擇穩定"):
            self.cfg["goal"] = ""  # 舊版預設文字已改由模式決定
        if self.cfg["theme"] not in THEMES:
            self.cfg["theme"] = DEFAULTS["theme"]
        if self.cfg["mode"] not in MODES:
            self.cfg["mode"] = DEFAULTS["mode"]
        self.lessons = load(LESSON_FILE, [])
        self.formulas = Formulas(load(FORMULA_FILE, {}))
        self.plays = Plays(load(PLAY_FILE, {}))
        self.closing, self.user, self.resting, self.doing = False, None, False, ""
        self.mask = None  # 提示框位置，只有無法從截圖隱藏時才使用
        self.reader = Reader()
        self.win = GameWindow(self.cfg["window_titles"])
        self.state, self.stop, self.was_down, self.messages = "idle", threading.Event(), False, []
        self.round, self.worker, self.learn_cancel = 0, None, threading.Event()

        root = self.root = tk.Tk()
        root.title("大肥魚控制台")  # 安裝測試依這個標題找視窗
        root.resizable(False, False)
        if (HERE / "fatfish.ico").exists():
            root.iconbitmap(str(HERE / "fatfish.ico"))
        self.make_launchpad()
        box = tk.Frame(root, padx=16, pady=14)
        box.pack(side="left", anchor="n")
        self.status = tk.Label(box, font=("Microsoft JhengHei UI", 13, "bold"),
                               anchor="w", justify="left", wraplength=440)
        self.status.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
        tk.Label(box, text="肉鴿主題").grid(row=1, column=0, sticky="w")
        self.theme = tk.StringVar(value=self.cfg["theme"])
        tk.OptionMenu(box, self.theme, *THEMES, command=lambda _: self.save_settings()).grid(
            row=1, column=1, sticky="w")
        tk.Label(box, text="模式").grid(row=2, column=0, sticky="nw", pady=4)
        modes = tk.Frame(box)
        modes.grid(row=2, column=1, sticky="w")
        self.mode = tk.StringVar(value=self.cfg["mode"])
        for key, (name, about) in MODES.items():
            tk.Radiobutton(modes, text=f"{name}：{about}", value=key, variable=self.mode,
                           command=self.save_settings).pack(anchor="w")
        self.learned = tk.Label(box, anchor="w", fg="#3159e0")
        self.learned.grid(row=3, column=1, sticky="w")
        tk.Label(box, text="快捷鍵").grid(row=4, column=0, sticky="w")
        self.hotkey, self.like, self.dislike = (tk.StringVar(value=self.cfg[k]) for k in hotkeys.NAMES)
        self.listening, self.listen_down, self.key_buttons = None, set(), {}
        keys = tk.Frame(box)
        keys.grid(row=4, column=1, sticky="w", pady=(2, 0))
        for name, title in hotkeys.NAMES.items():
            tk.Label(keys, text=title).pack(side="left")
            button = tk.Button(keys, text=self.cfg[name], width=7, bg="white", takefocus=False,
                               command=lambda n=name: self.listen_for(n))
            button.pack(side="left", padx=(2, 8))
            self.key_buttons[name] = button
        tk.Button(keys, text="預設", command=self.normal_keys).pack(side="left")
        self.key_note = tk.Label(box, text="點一下按鍵，再按你要的鍵", anchor="w", fg="#5b6785")
        self.key_note.grid(row=5, column=1, sticky="w")
        tk.Label(box, text="模型").grid(row=6, column=0, sticky="w")
        self.model = tk.Entry(box, width=36)
        self.model.insert(0, self.cfg["model"])
        self.model.grid(row=6, column=1, sticky="w", pady=4)
        tk.Label(box, text="補充說明").grid(row=7, column=0, sticky="nw")
        self.goal = tk.Text(box, width=44, height=2)
        self.goal.insert("1.0", self.cfg["goal"])
        self.goal.grid(row=7, column=1)
        buttons = tk.Frame(box)
        buttons.grid(row=8, column=1, sticky="w", pady=6)
        self.halt_button = tk.Button(buttons, text="停止", state="disabled", bg="#3159e0", fg="white",
                                     disabledforeground="#b9c8f7", width=6,
                                     command=lambda: self.finish("你按了停止"))
        self.halt_button.pack(side="left", padx=(0, 8))
        tk.Button(buttons, text="儲存設定", command=self.save_settings).pack(side="left")
        tk.Button(buttons, text="查看目前方法", command=self.show_method).pack(side="left", padx=8)
        tk.Button(buttons, text="一鍵刪除", bg="#d93025", fg="white",
                  command=self.ask_delete).pack(side="left")
        about = tk.Frame(box)
        about.grid(row=15, column=0, columnspan=2, sticky="we", pady=(6, 0))
        tk.Label(about, text=f"版本 {VERSION}").pack(side="left")
        self.update_button = tk.Button(about, text="更新版本", command=self.ask_update)
        self.update_button.pack(side="right")
        tk.Button(about, text="打開資料夾", command=self.open_folder).pack(side="left", padx=(10, 4))
        tk.Button(about, text="清除暫存", command=lambda: self.clean_cache(True)).pack(side="left")
        self.auto_clean = tk.BooleanVar(value=self.cfg["auto_clean"])
        tk.Checkbutton(about, text="自動清除", variable=self.auto_clean,
                       command=self.toggle_clean).pack(side="left")
        fights = tk.Frame(box)
        fights.grid(row=9, column=1, sticky="w")
        votes = tk.Frame(box)
        votes.grid(row=11, column=0, columnspan=2, sticky="w")
        limits = tk.Frame(box)
        limits.grid(row=12, column=0, columnspan=2, sticky="w")
        tk.Label(limits, text="大肥魚最高思考時間").pack(side="left")
        names = {v: k for k, v in TIMES.items()}
        self.limit = tk.StringVar(value=names.get(self.cfg["max_minutes"], "3 小時"))
        tk.OptionMenu(limits, self.limit, *TIMES, command=lambda _: self.save_settings()).pack(side="left")
        sights = tk.Frame(box)
        sights.grid(row=13, column=0, columnspan=2, sticky="w")
        self.memory = tk.StringVar(value={v: k for k, v in MEMORY.items()}.get(self.cfg["num_ctx"], "4096（預設）"))
        self.fps = tk.StringVar(value={v: k for k, v in FPS.items()}.get(self.cfg["fps"], "自動（預設）"))
        for name, var, options in (("記憶長度", self.memory, MEMORY), ("每秒看畫面", self.fps, FPS)):
            tk.Label(sights, text=name).pack(side="left")
            tk.OptionMenu(sights, var, *options, command=lambda _: self.save_settings()).pack(side="left", padx=(0, 8))
        self.see = tk.BooleanVar(value=self.cfg["see"])
        tk.Checkbutton(votes, text="顯示 DeepSeek 看到的畫面", variable=self.see,
                       command=self.toggle_see).pack(side="left")
        idle = tk.Frame(box)
        idle.grid(row=10, column=0, columnspan=2, sticky="w")
        tk.Label(idle, text="我操作滑鼠或鍵盤時，大肥魚：").pack(side="left")
        self.idle_mode = tk.StringVar(value=self.cfg["idle_mode"])
        for key, name in (("wait", "等待"), ("learn", "學習")):
            tk.Radiobutton(idle, text=name, value=key, variable=self.idle_mode,
                           command=self.save_settings).pack(side="left")
        self.pause_think = tk.BooleanVar(value=self.cfg["pause_think"])
        self.fast = tk.BooleanVar(value=self.cfg["fast"])
        tk.Checkbutton(fights, text="作戰暫停思考", variable=self.pause_think,
                       command=self.save_settings).pack(side="left")
        self.battle_self = tk.BooleanVar(value=self.cfg["battle_self"])
        tk.Checkbutton(fights, text="陌生地圖自己打", variable=self.battle_self,
                       command=self.save_settings).pack(side="left")
        tk.Checkbutton(fights, text="2 倍速（F）", variable=self.fast,
                       command=self.save_settings).pack(side="left")
        self.logbox = tk.Text(box, width=54, height=7, state="disabled")
        self.logbox.grid(row=14, column=0, columnspan=2)
        self.show_learned()
        self.make_overlay()
        self.idle_text()
        for window in (root, self.overlay, self.grip):
            window.protocol("WM_DELETE_WINDOW", self.close)
        root.after(30, self.tick)
        if self.cfg["auto_clean"]:
            root.after(3000, self.clean_cache)
        threading.Thread(target=self.watch, daemon=True).start()

    # 啟動台 ---------------------------------------------------------------
    def make_launchpad(self):
        tk, font = self.tk, "Microsoft JhengHei UI"
        pad = tk.Frame(self.root, bg="white", padx=16, pady=12)
        pad.pack(side="left", fill="y")
        self.hint = tk.Label(pad, text="正在檢查…", bg="white", fg="#17306e", anchor="w",
                             justify="left", wraplength=380, font=(font, 11, "bold"))
        self.hint.grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
        self.rows, self.checks = {}, {}
        rows = [("game", "明日方舟", "啟動", self.start_game),
                ("ollama", "Ollama", "啟動", self.fix_ollama),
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
                ollama = models is not None
                if ollama and checks.runner_missing():
                    ollama = "broken"
                state = {"game": bool(hwnd), "ollama": ollama,
                         "model": checks.has_model(models, self.cfg["model"]),
                         "rights": self.win.can_control(hwnd) if hwnd else None}
                self.messages.append(("checks", state, 0))
            except Exception as e:  # 檢查失敗不能影響操作
                self.messages.append(("log", f"狀態檢查失敗：{e}", 0))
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
            broken = ok == "broken"
            if key == "ollama":
                button.config(text="修復" if broken else "啟動")
            if broken:
                ok = False
            light.config(fg={True: "#1a9b50", False: "#d93025", None: "#9aa3b5"}[ok])
            text.config(text={True: words[key][0], False: words[key][1],
                              None: "等待上方項目啟動"}[ok] if not broken else "安裝不完整")
            button.config(state="normal" if ok is False else "disabled")
        if not state["game"]:
            hint = "請先啟動明日方舟"
        elif not state["ollama"]:
            hint = "請啟動 Ollama"
        elif state["ollama"] == "broken":
            hint = "Ollama 缺少檔案，請按「修復」重新安裝"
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

    def fix_ollama(self):
        self.write(checks.repair_ollama() if self.checks.get("ollama") == "broken" else checks.start_ollama())

    def start_all(self):
        if not self.checks:
            return
        if self.checks["ollama"] is not True:
            self.fix_ollama()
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
        self.banner = tk.Label(o, bg="#3159e0", fg="white", padx=18, pady=5,
                               font=("Microsoft JhengHei UI", 14, "bold"))
        self.banner.pack(fill="x")
        self.thought = tk.Label(o, bg="#17306e", fg="white", padx=14, pady=5, justify="left",
                                wraplength=520, font=("Microsoft JhengHei UI", 11))
        self.thought.pack(fill="x")
        self.view = tk.Label(o, bg="#17306e")  # DeepSeek 看到的畫面，勾選後才顯示

        # 旁邊的小把手可以拖曳，也有停止按鈕
        g = self.grip = tk.Toplevel(self.root, bg="#17306e")
        g.overrideredirect(True)
        g.attributes("-topmost", True)
        g.attributes("-alpha", 0.0)
        move = tk.Label(g, text="✥ 拖曳", bg="#17306e", fg="white", cursor="fleur", padx=8, pady=4,
                        font=("Microsoft JhengHei UI", 10))
        move.pack(fill="x")
        move.bind("<ButtonPress-1>", self.grab)
        move.bind("<B1-Motion>", self.drag_overlay)
        move.bind("<ButtonRelease-1>", lambda e: save(CONFIG_FILE, self.cfg))
        tk.Button(g, text="停止", bg="#3159e0", fg="white", relief="flat", padx=10,
                  font=("Microsoft JhengHei UI", 10, "bold"),
                  command=lambda: self.finish("你按了停止")).pack(fill="x")

    def grab(self, event):
        self.grabbed = (event.x_root, event.y_root, *self.cfg["overlay_pos"])

    def drag_overlay(self, event):
        x0, y0, px, py = self.grabbed
        _, _, width, height = self.win.rect()
        self.cfg["overlay_pos"] = [
            round(min(max(px + (event.x_root - x0) / width, 0.05), 0.95), 4),
            round(min(max(py + (event.y_root - y0) / height, 0.0), 0.9), 4)]
        self.place_overlay()

    def top_hwnd(self, window):
        return self.win.u.GetAncestor(self.win.w.HWND(window.winfo_id()), 2)

    def place_overlay(self):
        o, g = self.overlay, self.grip
        o.update_idletasks()
        x, y, width, height = self.win.rect()
        wide, tall = o.winfo_reqwidth() + 4 + g.winfo_reqwidth(), o.winfo_reqheight()
        px, py = self.cfg["overlay_pos"]
        left = int(min(max(width * px - wide / 2, 0), max(width - wide, 0)))
        top = int(min(max(height * py, 0), max(height - tall, 0)))
        o.geometry(f"+{x + left}+{y + top}")
        g.geometry(f"+{x + left + o.winfo_reqwidth() + 4}+{y + top}")
        self.box = (left, top, left + wide, top + max(tall, g.winfo_reqheight()))
        if self.mask:
            self.mask = self.box

    def open_folder(self):
        DATA.mkdir(parents=True, exist_ok=True)
        os.startfile(DATA)

    def toggle_clean(self):
        self.cfg["auto_clean"] = bool(self.auto_clean.get())
        save(CONFIG_FILE, self.cfg)

    def clean_cache(self, everything=False):
        """清除暫存。設定、學習內容和備份都會保留。"""
        count, freed = cache.clean(DATA, everything)
        if everything or count:
            self.write(f"已清除 {count} 個暫存檔，釋放 {freed / 1e6:.1f} MB；設定和學習內容都保留")

    def toggle_see(self):
        """可以在操作途中開關。"""
        self.cfg["see"] = bool(self.see.get())
        save(CONFIG_FILE, self.cfg)
        if not self.cfg["see"]:
            self.show_view(None)

    def show_view(self, data):
        if data:
            self.picture = self.tk.PhotoImage(data=data)
            self.view.config(image=self.picture)
            self.view.pack()
        else:
            self.view.pack_forget()
        if self.state == "running":
            self.place_overlay()

    def check_votes(self):
        """自主學習時，玩家評價目前的思路（介面或作戰都可以）；每 2 秒一次。"""
        fresh = set()
        for k in ("like", "dislike"):
            down, hit = self.win.key_hit(HOTKEYS[self.cfg[k]], k in self.vote_down)
            (self.vote_down.add if down else self.vote_down.discard)(k)
            if hit:
                fresh.add(k)
        if not fresh or self.cfg["mode"] != "auto" or not self.agent or not self.win.is_front():
            return
        wait = 2 - (time.time() - self.voted)
        if wait > 0:
            self.flash = ("評價太快了，等 2 秒再按", "#5b6785", time.time() + 0.8)
            return
        good = "like" in fresh
        did = self.agent.vote(good)
        if did == "想太久":
            self.voted = time.time()
            self.flash = ("↺ 收到：想太久，請直接決定", "#c2571a", time.time() + 1.6)
        elif did:
            self.voted = time.time()
            self.flash = ((f"✓ 收到認同：{did[:16]}", "#1a8f4c") if good else
                          (f"↺ 收到不認同：{did[:16]}", "#c2571a")) + (time.time() + 1.6,)
        else:
            self.flash = ("還沒有思路可以評價", "#5b6785", time.time() + 1)

    def refresh_banner(self):
        """橫幅依序顯示：評價提示 → 待機 → 操作中；思考時顯示已經想了幾秒。"""
        if self.flash and time.time() < self.flash[2]:
            now = self.flash[:2]
        elif self.resting:
            learn = self.cfg["idle_mode"] == "learn"
            now = (f"大肥魚{'在看你操作並學習' if learn else '待機中'}　你停手 5 秒後繼續", "#3159e0")
        else:
            now = (self.doing, "#3159e0")
        if now != self.banner_now:
            self.banner_now = now
            self.banner.config(text=now[0], bg=now[1])
            self.place_overlay()
        text, since, shown = self.thought_at
        seconds = int(time.time() - since)
        if "思考中" in text and seconds >= 3 and seconds != shown:
            self.thought_at = (text, since, seconds)
            slow = self.cfg["mode"] == "auto" and self.agent and self.agent.too_long()
            tip = f"，按 {self.cfg['dislike']} 表示想太久" if slow else ""
            self.thought.config(text=f"大肥魚在想：{text}（{seconds} 秒{tip}）")

    def show_thought(self, text):
        self.thought_at = (text[:120], time.time(), 0)
        self.thought.config(text=f"大肥魚在想：{text[:120]}")
        self.place_overlay()

    def show_overlay(self, text):
        o, g, u, w = self.overlay, self.grip, self.win.u, self.win.w
        self.banner.config(text=text)
        if text:
            self.show_thought("看一下畫面…")
        # 半透明，後面的遊戲資訊仍然看得到
        o.attributes("-alpha", 0.62 if text else 0.0)
        g.attributes("-alpha", 0.8 if text else 0.0)
        o.update_idletasks()
        hidden = True
        self.win.overlay = self.top_hwnd(o)
        self.win.handles = {self.top_hwnd(g)} if text else set()
        for window, through in ((o, True), (g, not text)):
            hwnd = w.HWND(self.top_hwnd(window))
            # LAYERED | TOOLWINDOW | NOACTIVATE，提示文字再加 TRANSPARENT
            style = u.GetWindowLongW(hwnd, -20) | 0x80000 | 0x80 | 0x8000000
            u.SetWindowLongW(hwnd, -20, style | 0x20 if through else style & ~0x20)
            # 不讓提示框出現在截圖裡；舊版 Windows 不支援時，改為忽略那個區域
            hidden = bool(u.SetWindowDisplayAffinity(hwnd, 0x11)) and hidden
        self.mask = None if hidden or not text else self.box

    def read_screen(self, image):
        return self.unmask(self.reader(image))

    def unmask(self, items):
        m = self.mask
        if m:
            items = [i for i in items if not (m[0] <= i["x"] <= m[2] and m[1] <= i["y"] <= m[3])]
        return items

    def show_method(self):
        d = self.plays.of(self.cfg["theme"], self.cfg["mode"])
        self.write(f"【{self.cfg['theme']}・{MODES[self.cfg['mode']][0]}】" +
                   (d["method"] or "還沒有方法，完成 3 輪後會自動整理"))
        for kind, options in self.plays.table(self.cfg["theme"], self.cfg["mode"]).items():
            self.write(f"{kind}：" + "；".join(f"{o} {v}" for o, v in options.items()))

    def show_learned(self):
        steps, battles = self.formulas.count(self.cfg["theme"])
        self.learned.config(text=f"這個主題已學會 {steps} 個步驟、{battles} 場戰鬥，"
                                 f"這個模式試過 {self.plays.of(self.cfg['theme'], self.cfg['mode'])['runs']} 輪")

    def idle_text(self, note=""):
        self.status.config(text=f"{note}\n待命中：切到明日方舟，按 {self.cfg['hotkey']} 交給大肥魚".strip())

    def write(self, text):
        self.logbox.config(state="normal")
        self.logbox.insert("end", text + "\n")
        self.logbox.see("end")
        self.logbox.config(state="disabled")

    def listen_for(self, name):
        """點了快捷鍵欄位：等玩家按下新的鍵。再點一次就取消。"""
        if self.state != "idle":
            self.write("請先停止操作，再修改設定")
            return
        if self.listening == name:
            self.end_listen("沒有更改")
            return
        self.end_listen()
        self.listening = name
        self.key_note.focus_set()  # 避免按的字跑進「模型」或「補充說明」
        self.listen_down = {vk for vk in hotkeys.WATCHED if self.win.key_hit(vk, False)[0]}  # 之前按的不算
        self.key_buttons[name].config(text="請按鍵", bg="#dbe5ff")
        self.key_note.config(text=f"正在等你按「{hotkeys.NAMES[name]}」的新按鍵", fg="#2748c4")

    def end_listen(self, note="點一下按鍵，再按你要的鍵", color="#5b6785"):
        self.listening = None
        for name, var in (("hotkey", self.hotkey), ("like", self.like), ("dislike", self.dislike)):
            self.key_buttons[name].config(text=var.get(), bg="white")
        self.key_note.config(text=note, fg=color)

    def listen(self):
        """只有在等待輸入、而且控制台在最前面時才看按鍵。"""
        if self.win.u.GetForegroundWindow() != self.top_hwnd(self.root):
            self.end_listen("沒有更改")
            return
        name, hits = self.listening, []
        for vk in hotkeys.WATCHED:
            down, hit = self.win.key_hit(vk, vk in self.listen_down)
            (self.listen_down.add if down else self.listen_down.discard)(vk)
            if hit:
                hits.append(vk)
        if not hits:
            return
        why = hotkeys.problem(name, hits[0], {n: self.cfg[n] for n in hotkeys.NAMES})
        if why:  # 繼續等，可以直接改按別的鍵
            self.key_buttons[name].config(bg="#fbdcd8")
            self.key_note.config(text=why, fg="#b02a1d")
            return
        key = hotkeys.CODES[hits[0]]
        {"hotkey": self.hotkey, "like": self.like, "dislike": self.dislike}[name].set(key)
        self.end_listen(f"「{hotkeys.NAMES[name]}」改成 {key}", "#15703a")
        self.save_settings()

    def normal_keys(self):
        if self.state != "idle":
            self.write("請先停止操作，再修改設定")
            return
        for name, var in (("hotkey", self.hotkey), ("like", self.like), ("dislike", self.dislike)):
            var.set(hotkeys.NORMAL[name])
        self.end_listen("已恢復預設：P、K、L", "#15703a")
        self.save_settings()

    def save_settings(self):
        if self.state != "idle":
            self.theme.set(self.cfg["theme"])
            self.mode.set(self.cfg["mode"])
            self.write("請先停止操作，再修改設定")
            return
        keys = [self.hotkey.get(), self.like.get(), self.dislike.get()]
        if len(set(keys)) < 3:
            for var, name in ((self.hotkey, "hotkey"), (self.like, "like"), (self.dislike, "dislike")):
                var.set(self.cfg[name])
            self.end_listen()
            self.write("快捷鍵、正讚、倒讚不能用同一個鍵")
            return
        self.cfg.update(num_ctx=MEMORY.get(self.memory.get(), 4096), fps=FPS.get(self.fps.get(), 0), max_minutes=TIMES.get(self.limit.get(), 180), like=keys[1], dislike=keys[2], theme=self.theme.get(), mode=self.mode.get(), hotkey=self.hotkey.get(),
                        pause_think=bool(self.pause_think.get()),
                        battle_self=bool(self.battle_self.get()), fast=bool(self.fast.get()),
                        idle_mode=self.idle_mode.get(),
                        model=self.model.get().strip() or DEFAULTS["model"],
                        goal=self.goal.get("1.0", "end").strip())
        save(CONFIG_FILE, self.cfg)
        self.was_down = True
        self.show_learned()
        self.idle_text("設定已儲存")

    def tick(self):
        if self.listening:
            self.listen()
            self.was_down = True  # 剛輸入的鍵不能馬上觸發
        down, hit = self.win.key_hit(HOTKEYS[self.cfg["hotkey"]], self.was_down)
        if hit:
            if self.state == "running":
                self.finish(f"你按了 {self.cfg['hotkey']}")
            elif self.win.attach():
                self.start()
        self.was_down = down
        if self.state == "running":
            self.check_votes()
        if self.state == "running" and self.user:
            resting = self.user.busy()
            self.resting = resting
        if self.state == "running":
            self.refresh_banner()
        while self.messages:
            kind, value, number = self.messages.pop(0)
            current = number == self.round and self.state == "running"
            if kind == "checks":
                self.show_checks(value)
            elif kind == "log":
                self.write(value)
            elif kind == "think":
                newest = not any(m[0] == "think" for m in self.messages)
                if newest and current:
                    self.show_thought(value)
            elif kind == "view":
                if current and self.cfg["see"] and not any(m[0] == "view" for m in self.messages):
                    self.show_view(value)
            elif kind == "ended":
                if current:
                    self.finish(value)
            elif kind == "updated":
                if value:
                    self.install_update(value)
                    return self.root.after(30, self.tick)
                self.update_button.config(state="normal")
            elif kind == "learned":
                self.write(value)
                self.show_learned()
        self.root.after(30, self.tick)

    def finish(self, reason):
        """立刻停止並交還控制權。整理經驗在背景進行，不影響其他操作。"""
        if self.state != "running":
            return
        self.stop.set()
        self.state, self.agent = "idle", None
        self.show_overlay("")
        self.show_view(None)
        self.halt_button.config(state="disabled")
        self.idle_text(f"已停止：{reason}")
        if self.cfg["auto_clean"]:
            self.clean_cache()

    # 刪除學習紀錄 ---------------------------------------------------------
    def ask_delete(self):
        """先確認範圍再刪除；設定不受影響，並保留最近一次的備份。"""
        if self.state != "idle":
            self.write("請先停止操作，再刪除")
            return
        tk, theme = self.tk, self.cfg["theme"]
        d = tk.Toplevel(self.root, padx=20, pady=16)
        d.title("一鍵刪除")
        d.transient(self.root)
        d.resizable(False, False)
        steps, battles = self.formulas.count(theme)
        tk.Label(d, justify="left", text=(
            f"要刪除哪些學習紀錄？\n\n只刪「{theme}」：{steps} 個步驟、{battles} 場戰鬥和嘗試成績\n"
            "全部刪除：所有主題的紀錄，以及整理過的經驗\n\n"
            "設定會保留。刪除前會備份一份，下次刪除時覆蓋。")).pack(anchor="w")
        row = tk.Frame(d)
        row.pack(anchor="e", pady=(14, 0))

        def choose(everything):
            d.destroy()
            self.delete_learned(everything)
        tk.Button(row, text="取消", command=d.destroy).pack(side="left")
        tk.Button(row, text="只刪這個主題", command=lambda: choose(False)).pack(side="left", padx=8)
        tk.Button(row, text="全部刪除", bg="#d93025", fg="white",
                  command=lambda: choose(True)).pack(side="left")
        d.grab_set()

    def delete_learned(self, everything):
        self.learn_cancel.set()  # 背景還在整理經驗的話先放棄，避免刪完又寫回來
        if self.worker:
            self.worker.join(5)
        backup = DATA / "backup"
        backup.mkdir(parents=True, exist_ok=True)
        for path, data in ((FORMULA_FILE, self.formulas.data), (PLAY_FILE, self.plays.data),
                           (LESSON_FILE, self.lessons)):
            save(backup / path.name, data)
        if everything:
            self.formulas.data.clear()
            self.plays.data.clear()
            self.lessons = []
            LOG_FILE.unlink(missing_ok=True)
        else:
            self.formulas.data.pop(self.cfg["theme"], None)
            self.plays.data.pop(self.cfg["theme"], None)
        save(FORMULA_FILE, self.formulas.data)
        save(PLAY_FILE, self.plays.data)
        save(LESSON_FILE, self.lessons)
        self.show_learned()
        self.write("已刪除" + ("全部學習紀錄" if everything else f"「{self.cfg['theme']}」的學習紀錄") +
                   f"，備份在 {backup}")

    # 更新 -----------------------------------------------------------------
    def ask_update(self):
        from tkinter import messagebox
        if not messagebox.askokcancel(
                "更新版本", f"目前版本是 {VERSION}。\n\n要前往網站檢查更新嗎？檢查完網頁會自動關閉。\n"
                "有新版時會自動下載，關閉大肥魚並完成更新。", parent=self.root):
            return
        webbrowser.open(update.site(VERSION))
        self.finish("準備更新")
        self.update_button.config(state="disabled")
        threading.Thread(target=self.fetch_update, daemon=True).start()

    def fetch_update(self):
        def post(kind, value):
            self.messages.append((kind, value, 0))
        try:
            post("log", "正在檢查更新…")
            info = update.newest()
            if update.number(info["version"]) <= update.number(VERSION):
                post("log", f"已經是最新版（{VERSION}）")
                post("updated", None)
                return
            post("log", f"找到新版 {info['version']}，開始下載")
            shown = [-25]

            def progress(percent):
                if percent - shown[0] >= 25:
                    shown[0] = percent
                    post("log", f"下載 {percent}%")
            post("updated", update.download(info, DATA / "update", progress))
        except Exception as e:  # 網路、權限或檔案問題都要說明，並能再試
            post("log", f"更新失敗：{e}。可以改從網站手動下載")
            post("updated", None)

    def install_update(self, path):
        """啟動安裝檔後關閉自己；安裝完成會自動重新打開。"""
        self.write("下載完成，正在關閉並更新…")
        try:
            subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/UPDATE=1"])
        except OSError as e:
            self.write(f"無法啟動安裝檔：{e}")
            self.update_button.config(state="normal")
            return
        self.root.after(300, self.close)

    def warn_memory(self):
        """Windows 可用的記憶體額度太少時，模型很容易載入失敗。"""
        free = checks.memory_left()
        if free is not None and free < 4:
            self.write(f"注意：系統只剩 {free:.1f} GB 可用的記憶體額度，模型可能會載入失敗。建議先關掉不用的程式")
        if self.checks.get("ollama") == "broken":
            self.write("注意：Ollama 缺少 llama-server.exe，DeepSeek 無法啟動。請按 Ollama 旁邊的「修復」")

    def start(self):
        self.warn_memory()
        self.learn_cancel.set()  # 還在整理上次的經驗就先放棄，優先開始
        self.learn_cancel = threading.Event()
        self.state, self.stop = "running", threading.Event()
        self.round += 1
        key, mode = self.cfg["hotkey"], self.cfg["mode"]
        doing = "大肥魚正在學習" if mode == "watch" else "大肥魚正在操作"
        self.status.config(text=f"{doing}（{MODES[mode][0]}），按 {key} 停止")
        self.halt_button.config(state="normal")
        votes = f"　{self.cfg['like']} 認同　{self.cfg['dislike']} 不認同" if mode == "auto" else ""
        self.doing, self.resting = f"{doing}　按 {key} 停止{votes}", False
        self.flash = self.banner_now = None
        for k in ("like", "dislike"):  # 開始前按過的不算
            self.win.key_hit(HOTKEYS[self.cfg[k]], False)
        self.show_overlay(self.doing)
        # 一般學習本來就是玩家在操作，不需要待機
        self.user = None if mode == "watch" else UserWatch(
            self.win, [HOTKEYS[self.cfg[k]] for k in ("hotkey", "like", "dislike")])
        self.win.user = self.user
        if self.user:
            threading.Thread(target=self.user.loop, args=(self.stop,), daemon=True).start()
        args = (self.stop, self.learn_cancel, self.round, self.worker)
        self.worker = threading.Thread(target=self.work, args=args, daemon=True)
        self.worker.start()

    def work(self, stop, learn_cancel, number, previous):
        def post(kind, value):
            self.messages.append((kind, value, number))

        Load.auto, Load.speed, Load.free = not self.cfg["fps"], None, staticmethod(checks.memory_left)
        eyes = Eyes(self.reader, self.cfg["fps"] or Load.fps)
        seen = {"items": [], "mark": None, "icons": [], "until": 0.0}

        def show(image, items, mark):
            """記住 DeepSeek 剛讀到的內容，小畫面就用它疊在即時畫面上。"""
            if self.cfg["see"]:
                seen.update(items=[dict(i) for i in items], mark=mark, icons=find_icons(image, items))
                post("view", preview(image, seen["items"], mark, icons=seen["icons"]))

        def on_frame(image):
            if self.cfg["see"] and not any(m[0] == "view" for m in self.messages):
                post("view", preview(image, seen["items"], seen["mark"], icons=seen["icons"]))

        def scan(image, full=False, hud=False):
            return self.unmask(eyes.scan(image, full, hud))
        try:
            if previous:
                previous.join(10)  # 等上一次完全結束，避免兩個同時操作
            if stop.is_set():
                return
            self.win.halt = stop
            ask = partial(ask_ollama, ctx=self.cfg["num_ctx"])
            threading.Thread(target=eyes.watch, args=(self.win.capture, stop, on_frame), daemon=True).start()
            agent = Agent(self.win, self.read_screen, partial(ask, cancel=stop), dict(self.cfg),
                          self.lessons, self.formulas, stop, self.plays,
                          partial(post, "log"), partial(post, "think"),
                          scan=scan, peek=lambda: eyes.frame, show=show, keep_shot=keep_shot, busy=self.user.busy if self.user else lambda: False)
            if not stop.is_set():
                self.agent = agent
            try:
                reason = agent.run()
            finally:  # 就算中途出錯，也保留已學會的公式
                save(FORMULA_FILE, self.formulas.data)
                save(PLAY_FILE, self.plays.data)
            post("log", "看畫面：整張 {full} 次、只讀變化 {part} 次、沒變 {same} 次".format(**eyes.stats))
            post("log", f"已交還：{reason}")
            post("ended", reason)
            if agent.log:
                with LOG_FILE.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"time": datetime.now().isoformat(timespec="seconds"),
                                        "end": reason, "log": agent.log}, ensure_ascii=False) + "\n")
            try:
                agent.ask = partial(ask, cancel=learn_cancel)
                self.lessons = agent.learn()
                save(LESSON_FILE, self.lessons)
                post("learned", f"經驗已整理，目前有 {len(self.lessons)} 條")
            except (Handback, ValueError, KeyError, TypeError) as e:
                post("learned", f"這次沒有整理出經驗（{e}）")
        except Exception as e:  # 任何錯誤都要交還控制權並顯示原因
            post("log", f"錯誤：{type(e).__name__}: {e}")
            post("ended", "程式發生錯誤，請看下方訊息")

    def close(self):
        self.stop.set()
        self.learn_cancel.set()
        if self.closing:
            return
        self.closing = True
        self.show_overlay("")
        if self.worker:
            self.worker.join(4)  # 讓學到的東西先存檔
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
        os._exit(0)  # 不等背景執行緒，確保程式真的結束
    except Exception as e:
        box(None, f"無法啟動：{type(e).__name__}: {e}", "大肥魚", 0x10)
        raise


if __name__ == "__main__":
    main()
