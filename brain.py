"""大肥魚的判斷：主題、模式、公式、觀察學習與戰鬥重播。不含任何 Windows 呼叫。"""
import base64
import json
import re
import threading
import time
import urllib.error
import urllib.request

OLLAMA = "http://127.0.0.1:11434/api/chat"
KEYS = {"E": 0x45, "Q": 0x51, "F": 0x46, "V": 0x56, "ESC": 0x1B, "SPACE": 0x20}

# 主題：畫面關鍵字（簡體）與難度名稱
THEMES = {
    "傀影與猩紅孤鑽": ("傀影", "正式调查"),
    "水月與深藍之樹": ("水月", "波涛迭起"),
    "探索者的銀凇止境": ("银凇", "挑战自然"),
    "薩卡茲的無終奇語": ("萨卡兹", "直面魂灵"),
    "歲的界園志異": ("界园", "请君入园"),
    "沉淪者的黑流樹海": ("黑流", "保密等级"),
}
MODES = {
    "auto": ("自主學習", "自己操控，邊玩邊累積公式"),
    "watch": ("一般學習", "你來玩，它在後台學你的操作"),
    "hard": ("挑戰高難", "選已解鎖的最高難度，打法保守"),
    "money": ("刷錢", "難度 0，到商店存源石錠後退出重開"),
}
GOALS = {
    "auto": "推進探索並嘗試通關。隊伍未成形時避開緊急作戰，優先補足先鋒、治療和輸出。",
    "hard": "選擇已解鎖的最高難度並盡量通關。保留生命與希望，優先安全節點和強化核心幹員的收藏品。",
    "money": ("刷源石錠存款。難度選 0，走最短路線到第一層的「诡意行商」商店，"
              "把源石錠全部投資存入，不買東西也不提款，存完就放棄探索並重新開始。"),
}
BATTLE_WORD = "可放置角色"  # 戰鬥畫面右下角的「剩余可放置角色」
FULL_WORD = "余额已达上限"

STOP_WORDS = ["储值", "充值", "支付", "付款", "至纯源石"]
BLOCK_WORDS = ["采购中心", "寻访", "组合包", "账号", "登出", "删除", "提取", "取款"]
GIVE_UP_WORDS = ["放弃探索", "放弃本次", "放弃行动"]

# 主題知識：給 DeepSeek 參考的事實，以及優先招募的幹員
TIPS = {
    "歲的界園志異": (
        "電弧（畫面文字「电弧」）是六星輔助，在界園有專屬加成：招募希望消耗較低、召喚物更強、每到新的一層再增強。"
        "優先選有輔助招募券的組合或獎勵，再用輔助券招募電弧。自己的電弧練度不足時，可從助戰選滿練的電弧。"
        "「特勤分队」會自帶電弧，選了它就不必再用助戰抓電弧，可把助戰留給主力輸出。"),
}
STARS = {"歲的界園志異": {"name": "电弧", "voucher": "辅助招募券", "class": "辅助", "squad": "特勤分队"}}
NODES = ["紧急作战", "作战", "不期而遇", "诡意行商", "安全的角落", "幕间余兴", "古堡馈赠", "得偿所愿",
         "兴致盎然", "误入奇境", "指点迷津", "失与得", "先行一步", "拾遗", "传说"]

_T = "儲採購尋訪組帳號刪除餘額達資閱詭棄動確認開進傀影紅鑽藍樹銀薩茲無終語歲園異淪調濤戰請靈級純當備統費選擇難關處"
_S = "储采购寻访组账号删除余额达资阅诡弃动确认开进傀影红钻蓝树银萨兹无终语岁园异沦调涛战请灵级纯当备统费选择难关处"
_TO_SIMPLE = str.maketrans(_T, _S)

SYSTEM = """你是《明日方舟》集成戰略的操作代理，正在控制遊戲視窗。
你看不到圖片，只會收到畫面文字辨識結果。每次只選一個動作：
- click：點擊文字，target 填 clickable 中的編號
- key：按鍵，target 只能是 E、Q、F、V、ESC、SPACE
- wait：等待畫面變化，target 留空
- handback：交還給玩家，target 填原因
規則：只進行 theme 指定的主題，依照 goal 行動。只根據提供的文字判斷，不可編造。
上一步沒有效果時換一個做法。
facts 是已查證的資料，優先遵守。try_new 為 true 時，在合理範圍內選 tried 裡較少試過的幹員、技能或路線；
為 false 時，依照 method 和平均成績最好的選項。
不確定時選 handback。
reason 先寫，用繁體中文說明你看到什麼、為什麼這樣做，50 字以內。"""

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


METHOD_SCHEMA = {
    "type": "object",
    "properties": {"method": {"type": "string"}},
    "required": ["method"],
}


class Handback(Exception):
    """停止操作，把控制權還給玩家。"""


def simple(text):
    """統一成簡體，讓繁簡版本共用同一套文字。"""
    return text.translate(_TO_SIMPLE).replace(" ", "")


def partial_reason(text):
    """從還沒寫完的 JSON 取出 reason，用來即時顯示想法。"""
    match = re.search(r'"reason"\s*:\s*"((?:[^"\\]|\\.)*)', text)
    return match.group(1).replace("\\n", " ").replace('\\"', '"') if match else ""


def ask_ollama(model, system, user, schema, on_text=None):
    body = {"model": model, "stream": True, "think": False, "format": schema,
            "options": {"temperature": 0.1, "num_ctx": 8192},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    text = ""
    for _ in range(2):
        req = urllib.request.Request(OLLAMA, json.dumps(body).encode("utf-8"),
                                     {"Content-Type": "application/json"})
        try:
            with opener.open(req, timeout=300) as r:
                for line in r:
                    if not line.strip():
                        continue
                    part = json.loads(line)
                    if "error" in part:
                        raise Handback(f"Ollama 錯誤：{part['error']}")
                    text += part.get("message", {}).get("content", "")
                    if on_text:
                        on_text(partial_reason(text))
            break
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise Handback(f"找不到模型 {model}，請先下載") from e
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


# 畫面 ----------------------------------------------------------------------
def signature(items):
    """畫面特徵：去掉數字與單字，數值變動不影響比對。"""
    found = {re.sub(r"[\d./%:：×xX+-]", "", simple(it["text"])) for it in items}
    return sorted(t for t in found if len(t) >= 2)


def similar(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a and b else 0.0


def thumbnail(image):
    """戰場縮圖，用來確認是同一張地圖和同一組幹員。"""
    return base64.b64encode(image.convert("L").resize((64, 36)).tobytes()).decode()


def same_battle(a, b):
    a, b = base64.b64decode(a), base64.b64decode(b)
    if len(a) != len(b) or not a:
        return False
    cut = len(a) * 5 // 6  # 下方是幹員列，分開比對

    def gap(x, y):
        return sum(abs(p - q) for p, q in zip(x, y)) / len(x)
    return gap(a[:cut], b[:cut]) < 14 and gap(a[cut:], b[cut:]) < 14


def has(items, word):
    return any(word in simple(it["text"]) for it in items)


def in_battle(items):
    return has(items, BATTLE_WORD)


def screen_check(items):
    for word in STOP_WORDS:
        if has(items, word):
            raise Handback(f"畫面出現「{word}」")


def nearest(items, x, y, size):
    """點擊位置附近的文字；純圖示按鈕會回傳 None。"""
    width, height = size
    best = min(items, key=lambda i: abs(i["x"] - x) + abs(i["y"] - y) * 2, default=None)
    if best and abs(best["x"] - x) < width * 0.05 and abs(best["y"] - y) < height * 0.035:
        return best
    return None


# 公式 ----------------------------------------------------------------------
class Formulas:
    """把有效的操作存成「畫面 → 動作」，下次不必再問模型。"""

    def __init__(self, data=None):
        self.data = data if isinstance(data, dict) else {}

    def of(self, theme):
        return self.data.setdefault(theme, {"steps": [], "battles": []})

    def find(self, theme, mode, sig, last, skip):
        best, best_score = None, 0.72
        for step in self.of(theme)["steps"]:
            if id(step) in skip or step["mode"] not in (mode, "watch"):
                continue
            if step["bad"] >= 2 and step["bad"] >= step["ok"]:
                continue
            # 模型自己想的要成功兩次才信任；玩家示範一次就可以
            if step["mode"] != "watch" and step["ok"] < 2:
                continue
            score = similar(sig, step["sig"])
            if score < 0.72:
                continue
            score += 0.15 * (step["last"] == last) + 0.05 * (step["mode"] == mode)
            if score > best_score:
                best, best_score = step, score
        return best

    def learn(self, theme, mode, sig, last, do):
        if len(sig) < 2:  # 文字太少，無法可靠辨認
            return
        steps = self.of(theme)["steps"]
        for step in steps:
            if (step["do"] == do and step["mode"] == mode and step["last"] == last
                    and similar(sig, step["sig"]) >= 0.85):
                step["ok"] += 1
                return
        steps.append({"mode": mode, "sig": sig, "last": last, "do": do, "ok": 1, "bad": 0})
        if len(steps) > 400:
            steps.remove(min(steps[:-50], key=lambda s: s["ok"] - s["bad"]))

    def battle(self, theme, thumb):
        for b in reversed(self.of(theme)["battles"]):
            if same_battle(b["map"], thumb):
                return b
        return None

    def add_battle(self, theme, thumb, events):
        battles = self.of(theme)["battles"]
        battles[:] = [b for b in battles if not same_battle(b["map"], thumb)][-59:]
        battles.append({"map": thumb, "events": events})

    def count(self, theme):
        d = self.of(theme)
        return len(d["steps"]), len(d["battles"])


class Plays:
    """記錄每一輪選了什麼、成績如何，用來嘗試不同玩法並找出最好的。"""

    def __init__(self, data=None):
        self.data = data if isinstance(data, dict) else {}

    def of(self, theme, mode):
        return self.data.setdefault(theme, {}).setdefault(
            mode, {"runs": 0, "stats": {}, "recent": [], "method": ""})

    def exploring(self, theme, mode):
        """前 6 輪都在嘗試；之後每 4 輪再試一次新的，其餘用成績最好的。"""
        n = self.of(theme, mode)["runs"]
        return n < 6 or n % 4 == 3

    def pick(self, theme, mode, kind, options):
        """嘗試時選最少用過的；否則選平均成績最好的。"""
        stats = self.of(theme, mode)["stats"].get(kind, {})

        def used(o):
            return stats.get(o, {"n": 0})["n"]

        def average(o):
            return stats[o]["sum"] / stats[o]["n"] if used(o) else -1.0
        if self.exploring(theme, mode):
            return min(options, key=lambda o: (used(o), -average(o)))
        return max(options, key=average)

    def finish(self, theme, mode, route, score):
        d = self.of(theme, mode)
        d["runs"] += 1
        for kind, option in {tuple(x) for x in route}:
            cell = d["stats"].setdefault(kind, {}).setdefault(option, {"n": 0, "sum": 0.0})
            cell["n"] += 1
            cell["sum"] = round(cell["sum"] + score, 2)
        d["recent"] = (d["recent"] + [{"choices": route[:30], "score": score}])[-12:]

    def table(self, theme, mode):
        """各選項的平均成績，附試過的次數。"""
        out = {}
        for kind, options in self.of(theme, mode)["stats"].items():
            ranked = sorted(options.items(), key=lambda x: -x[1]["sum"] / x[1]["n"])[:6]
            out[kind] = {o: f"平均 {c['sum'] / c['n']:.1f}，試過 {c['n']} 次" for o, c in ranked}
        return out


class Tap:
    """記錄玩家在遊戲視窗內的滑鼠操作與六個按鍵。其他按鍵完全不讀取。"""

    def __init__(self, win):
        self.win, self.events, self.done = win, [], threading.Event()
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def loop(self):
        down, start, held = False, None, set(KEYS)
        while not self.done.wait(0.008):
            if not self.win.is_front():
                down, start = False, None
                continue
            now, pressed = time.time(), self.win.key_down(1)
            if pressed and not down:
                pos = self.win.cursor()
                start = (now, pos) if pos else None
            elif down and not pressed and start:
                end = self.win.cursor()
                if end:
                    self.events.append({"t": start[0], "from": start[1], "to": end,
                                        "dur": round(now - start[0], 3)})
                start = None
            down = pressed
            for name, vk in KEYS.items():
                if self.win.key_down(vk):
                    if name not in held:
                        self.events.append({"t": now, "key": name})
                    held.add(name)
                else:
                    held.discard(name)

    def take(self, before=None):
        """取出記錄；before 之後的留到下次。"""
        got = list(self.events)
        out = [e for e in got if before is None or e["t"] < before]
        for e in out:
            self.events.remove(e)
        return out

    def close(self):
        self.done.set()


# 代理 ----------------------------------------------------------------------
class Agent:
    """一次交接：從按下快捷鍵到交還控制權。"""

    def __init__(self, win, read, ask, cfg, lessons, formulas, stop, plays=None,
                 say=print, think=lambda t: None, delay=0.7, thumb=thumbnail, tap=Tap):
        self.win, self.read, self.ask, self.cfg = win, read, ask, cfg
        self.lessons, self.formulas, self.stop = lessons, formulas, stop
        self.say, self.think, self.delay = say, think, delay
        self.thumb, self.new_tap = thumb, tap
        self.theme, self.mode = cfg["theme"], cfg["mode"]
        self.log, self.last, self.runs = [], "", 0
        self.used = set()  # 這個畫面已試過而沒有效果的公式
        self.deposits, self.deposit_misses, self.stuck = 0, 0, 0
        self.plays = plays or Plays()
        self.new_run()

    def new_run(self):
        """每一輪重新開始記錄選擇。"""
        self.route, self.nodes, self.began = [], 0, time.time()
        self.deposits = self.deposit_misses = self.refreshes = 0
        self.got_star, self.squad, self.tried = False, "", set()

    # 共用
    def guard(self):
        if self.stop.is_set():
            raise Handback("玩家停止")

    def look(self):
        self.guard()
        self.image = self.win.capture()
        items = self.read(self.image)
        self.guard()
        screen_check(items)
        return items

    @property
    def deposit_done(self):
        return self.deposit_misses >= 2

    def blocked(self, text):
        text = simple(text)
        if any(w in text for w in BLOCK_WORDS):
            return True
        # 只有刷錢模式存完款之後，才可以放棄探索
        return (any(w in text for w in GIVE_UP_WORDS)
                and not (self.mode == "money" and self.deposit_done))

    def clickable(self, items):
        return [it for it in items if not self.blocked(it["text"])]

    def note(self, items, did, reason, result):
        self.log.append({"screen": [i["text"] for i in items][:25],
                         "did": did, "reason": reason, "result": result})
        self.log = self.log[-200:]
        self.say(f"{did}（{result}）")

    def run(self):
        try:
            if self.mode == "watch":
                self.watch()
            else:
                self.play()
        except Handback as e:
            return str(e)

    # 一般學習：只看，不操作
    def watch(self):
        tap, items, last = self.new_tap(self.win), [], ""
        self.think("你先玩，我在旁邊看")
        try:
            while True:
                self.guard()
                if not self.win.is_front():
                    self.stop.wait(0.5)
                    continue
                began = time.time()
                try:
                    after = self.look()
                except Handback as e:
                    self.guard()
                    if not str(e).startswith("畫面出現"):
                        continue  # 暫時切走視窗，回來後繼續
                    after = []    # 付款相關畫面不記錄
                events = tap.take(began)
                if items and events:
                    last = self.learn_from(items, after, events[0], last)
                if in_battle(after):
                    self.watch_battle(tap, after)
                    items, last = [], "戰鬥"
                    continue
                items = after
                self.stop.wait(0.4)
        finally:
            tap.close()

    def learn_from(self, items, after, event, last):
        if {i["text"] for i in after} == {i["text"] for i in items}:
            return last
        if "key" in event:
            do, name = {"key": event["key"]}, f"按 {event['key']}"
        else:
            x, y = event["from"]
            size = self.image.size
            hit = nearest(items, x * size[0], y * size[1], size)
            if hit and any(w in simple(hit["text"]) for w in BLOCK_WORDS):
                return last
            do = {"text": simple(hit["text"])} if hit else {"pos": [round(x, 4), round(y, 4)]}
            name = f"點擊「{hit['text']}」" if hit else "點擊圖示"
        if any(w in simple(last) for w in GIVE_UP_WORDS):
            do["quit"] = 1  # 放棄探索後的確認，只有刷錢存完款才會重播
        self.formulas.learn(self.theme, "watch", signature(items), last, do)
        self.note(items, name, "玩家示範", "已學會")
        self.think(f"學到了：在這個畫面{name}")
        return name

    def watch_battle(self, tap, items):
        """記錄玩家這場戰鬥的部署與技能，下次重播。"""
        thumb, start = self.thumb(self.image), time.time()
        self.think("這場戰鬥請你來打，我會記住部署順序和時間")
        tap.take()
        events, missing = [], 0
        while missing < 3:
            self.stop.wait(0.4)
            self.guard()
            events += tap.take()
            if not self.win.is_front():
                continue
            missing = 0 if in_battle(self.look()) else missing + 1
        out = []
        for e in events:
            if e.get("key") == "ESC":
                break  # 開啟選單後的操作不重播
            out.append({**e, "t": round(e["t"] - start, 3)})
        if out:
            self.formulas.add_battle(self.theme, thumb, out)
            self.note(items, "記住一場戰鬥", "玩家示範", f"{len(out)} 個動作")
            self.think(f"記住這場戰鬥了，共 {len(out)} 個動作")

    # 自己操控
    def play(self):
        items = self.look()
        while True:
            if in_battle(items):
                self.fight(items)
                items, self.stuck, self.used, self.last = self.look(), 0, set(), "戰鬥"
                self.tried = set()
                continue
            self.check_run_end(items)
            step, error = None, ""
            try:
                step, did, reason, error, do = self.next_step(items)
            except (ValueError, KeyError, TypeError):
                did, reason, error, do = "無", "", "回覆格式錯誤", None
            self.stop.wait(self.delay)
            after = self.look()
            changed = {i["text"] for i in after} != {i["text"] for i in items}
            good = changed and not error
            if step:
                step["ok" if good else "bad"] += 1
                if not good:
                    self.used.add(id(step))
            elif good and do and "invest" not in do and "choice" not in do:
                self.formulas.learn(self.theme, self.mode, signature(items), self.last, do)
            if do and "choice" in do:
                self.tried.add(do["text"])
            if good and do:
                self.remember_choice(items, do)
            if do and "invest" in do:
                self.deposits += good
                self.deposit_misses = 0 if good else self.deposit_misses + 1
            if changed:
                self.used = set()
                if similar(signature(items), signature(after)) < 0.4:
                    self.tried = set()
                self.last = did
            self.note(items, did, reason, error or ("畫面有變化" if changed else "畫面沒有變化"))
            self.stuck = 0 if good else self.stuck + 1
            if do and "invest" in do and self.deposit_done:
                self.stuck = 0  # 存不進去代表存完了，接著離開
            if self.stuck >= 6:
                raise Handback("連續 6 次沒有進展")
            items = after

    def next_step(self, items):
        """依序使用：刷錢公式 → 嘗試不同選擇 → 學過的公式 → DeepSeek。"""
        if self.mode == "money":
            rule = self.money_rule(items)
            if rule:
                did, do, target = rule
                self.think(f"公式：{did}")
                self.perform(do, target)
                return None, did, "刷錢公式", "", do
        rule = self.choice_rule(items)
        if rule:
            why, do, target = rule
            did = f"點擊「{target['text']}」"
            self.think(f"{why}：{target['text']}")
            self.perform(do, target)
            return None, did, why, "", do
        sig = signature(items)
        # 嘗試新玩法的那幾輪，幹員和技能不照舊公式，交給 DeepSeek 想
        fresh = self.plays.exploring(self.theme, self.mode) and self.kind(items) in ("招募", "技能")
        while True:
            step = self.formulas.find(self.theme, self.mode, sig, self.last, self.used)
            if not step:
                break
            do, target = step["do"], None
            if do.get("quit") and not (self.mode == "money" and self.deposit_done):
                self.used.add(id(step))
                continue
            if fresh and self.is_option(do.get("text", "")):
                self.used.add(id(step))
                continue
            if do.get("text", "").endswith("分队") and do["text"] != self.squad:
                self.used.add(id(step))  # 分隊由每輪的嘗試決定
                continue
            if self.deposit_done and "投资" in do.get("text", ""):
                self.used.add(id(step))
                continue
            if "text" in do:
                target = next((i for i in items if simple(i["text"]) == do["text"]), None)
                if not target or self.blocked(target["text"]):
                    self.used.add(id(step))
                    continue
            name = (f"點擊「{target['text']}」" if target else
                    f"按 {do['key']}" if "key" in do else "點擊圖示")
            self.think(f"公式：這個畫面我學過，{name}")
            self.perform(do, target)
            return step, name, "學過的公式", "", do
        return self.ask_step(items)

    def money_rule(self, items):
        """刷錢固定流程：投資到不能再存 → 放棄探索 → 重新開始。"""
        if has(items, FULL_WORD):
            raise Handback("存款已達上限，不用再刷了")
        if self.deposit_done:
            for it in items:
                if any(w in simple(it["text"]) for w in GIVE_UP_WORDS):
                    return f"點擊「{it['text']}」", {"text": simple(it["text"])}, it
            if self.stuck < 2 and (has(items, "诡意行商") or has(items, "确认投资")):
                return "按 ESC", {"key": "ESC"}, None
            return None
        if has(items, "开始探索") or has(items, "继续探索"):
            return None  # 主題首頁的投資入口只能查看餘額
        for word in ("确认投资", "投资入口", "投资"):
            for it in items:
                text = simple(it["text"])
                if word in text and len(text) <= 8 and not self.blocked(it["text"]):
                    return f"點擊「{it['text']}」", {"text": text, "invest": 1}, it
        return None

    @staticmethod
    def kind(items):
        """這個畫面在做哪一種選擇。"""
        if has(items, "招募") or has(items, "助战"):
            return "招募"
        if has(items, "技能") and (has(items, "选择") or has(items, "更换")):
            return "技能"
        return ""

    def choice_rule(self, items):
        """優先招募的幹員、每輪的分隊與路線。回傳 (原因, 動作, 目標)。"""
        if self.at_home(items):
            return None
        seen = {}
        for it in self.clickable(items):
            seen.setdefault(simple(it["text"]), it)

        def go(why, text, kind, option):
            return why, {"text": text, "choice": [kind, option]}, seen[text]
        squads = [t for t in seen if t.endswith("分队") and 4 <= len(t) <= 8]
        if len(squads) >= 2:
            if self.squad:
                return None
            option = self.plays.pick(self.theme, self.mode, "分隊", squads)
            new = self.plays.exploring(self.theme, self.mode)
            return go("這輪試試不同分隊" if new else "用成績最好的分隊", option, "分隊", option)
        star = STARS.get(self.theme)
        if star and not self.got_star and self.kind(items) == "招募" and not has(items, "诡意行商"):
            name = star["name"]
            found = next((t for t in seen if name in t and len(t) <= 6), None)
            if found and found not in self.tried:
                return go("這個主題有專屬加成，優先招募", found, "招募", name)
            if not found:
                voucher = next((t for t in seen if star["voucher"] in t), None)
                if voucher and voucher not in self.tried:
                    return go("先拿能招募電弧的券", voucher, "招募券", star["voucher"])
                # 特勤分隊已自帶電弧，不必佔用助戰
                if self.squad != star["squad"]:
                    if "更新列表" in seen and self.refreshes < 2:
                        self.refreshes += 1
                        return go("助戰還沒看到電弧，更新列表", "更新列表", "助戰", "更新列表")
                    if "选择助战" in seen and has(items, star["class"]) and "选择助战" not in self.tried:
                        return go("從助戰找滿練的電弧", "选择助战", "助戰", "选择助战")
        nodes = [t for t in seen if t in NODES and t not in self.tried]
        if len({t for t in seen if t in NODES}) >= 2 and nodes and not self.picked_node:
            if self.mode == "money" and "诡意行商" in nodes:
                return go("目標是商店", "诡意行商", "路線", "诡意行商")
            if self.mode == "hard":
                nodes = [n for n in nodes if n != "紧急作战"] or nodes
            option = self.plays.pick(self.theme, self.mode, "路線", nodes)
            return go("這輪走走看", option, "路線", option)
        return None

    @property
    def picked_node(self):
        """剛選了節點，接著要按進入，不要再換節點。"""
        return bool(self.route) and self.last == f"點擊「{self.route[-1][1]}」" and self.route[-1][0] == "路線"

    @staticmethod
    def at_home(items):
        return has(items, "开始探索") and not has(items, "分队") and not has(items, "招募")

    def remember_choice(self, items, do):
        if "choice" in do:
            kind, option = do["choice"]
            if kind == "分隊":
                self.squad = option
            elif kind == "路線":
                self.nodes += 1
            elif kind == "招募":
                self.got_star = True
            self.route.append([kind, option])
        elif "text" in do and self.kind(items):
            text = do["text"]
            if self.is_option(text):
                self.route.append([self.kind(items), text])

    @staticmethod
    def is_option(text):
        """像幹員名或技能名的短文字；確認、返回這類按鈕不算選擇。"""
        return 2 <= len(text) <= 8 and not any(
            w in text for w in ("确认", "招募", "取消", "返回", "选择", "确定", "跳过", "继续", "编队"))

    def check_run_end(self, items):
        """回到主題首頁代表一輪結束：記下成績，並定期統整成方法。"""
        if not self.at_home(items) or not (self.route or self.deposits or self.deposit_misses):
            return
        self.runs += 1
        if self.mode == "money":
            minutes = max((time.time() - self.began) / 60, 1)
            score = round(self.deposits * 10 / minutes, 1)
            self.say(f"完成第 {self.runs} 輪：存入約 {self.deposits} 次，每 10 分鐘約 {score}")
        else:
            score = self.nodes
            self.say(f"完成第 {self.runs} 輪：走過 {score} 個節點")
        self.plays.finish(self.theme, self.mode, self.route, score)
        self.new_run()
        if self.plays.of(self.theme, self.mode)["runs"] % 3 == 0:
            self.make_method()
        self.began = time.time()

    def make_method(self):
        """請 DeepSeek 把比較結果整理成一套方法，下一輪開始使用。"""
        d = self.plays.of(self.theme, self.mode)
        self.think("比較這幾輪的成績，整理成一套方法…")
        meaning = "每 10 分鐘存入的源石錠" if self.mode == "money" else "走過的節點數"
        system = ("你是《明日方舟》集成戰略教練。根據每輪的選擇與成績，整理出目前最好的方法："
                  "分隊、招募、技能、路線各選什麼、為什麼。只根據資料，試過一次的只能說「還要再試」，"
                  "不可編造。用繁體中文，200 字以內。")
        user = json.dumps({"theme": self.theme, "mode": MODES[self.mode][0], "score_means": meaning,
                           "facts": TIPS.get(self.theme, ""), "table": self.plays.table(self.theme, self.mode),
                           "recent": d["recent"], "old_method": d["method"]}, ensure_ascii=False)
        try:
            reply = self.ask(self.cfg["model"], system, user, METHOD_SCHEMA, lambda _: self.guard())
            d["method"] = str(reply["method"]).strip()[:600] or d["method"]
            self.say(f"目前的{MODES[self.mode][0]}方法：{d['method']}")
        except (ValueError, KeyError, TypeError):
            self.say("這次沒有整理出方法，下次再試")

    def perform(self, do, target):
        self.guard()
        if "key" in do:
            self.win.press(KEYS[do["key"]])
        elif "pos" in do:
            self.win.click_at(*do["pos"])
        else:
            self.win.click(target["x"], target["y"])

    def ask_step(self, items):
        choices = self.clickable(items)
        word, level = THEMES[self.theme]
        goal = GOALS[self.mode]
        if self.mode == "money" and self.deposit_done:
            goal += "目前已經存完，請離開商店並放棄探索。"
        prompt = json.dumps({
            "theme": f"{self.theme}（畫面關鍵字 {word}，難度名稱 {level}）",
            "facts": TIPS.get(self.theme, ""),
            "method": self.plays.of(self.theme, self.mode)["method"],
            "tried": self.plays.table(self.theme, self.mode),
            "try_new": self.plays.exploring(self.theme, self.mode),
            "goal": goal, "player_note": self.cfg.get("goal", ""),
            "lessons": self.lessons, "recent": self.log[-6:],
            "screen": [it["text"] for it in items],
            "clickable": {str(i): it["text"] for i, it in enumerate(choices)},
        }, ensure_ascii=False)
        self.think("思考中…")

        def live(text):
            self.guard()  # 按下快捷鍵時，不必等模型說完
            if text:
                self.think(text)
        reply = self.ask(self.cfg["model"], SYSTEM, prompt, ACTION_SCHEMA, live)
        action, target = str(reply["action"]), str(reply["target"]).strip()
        reason = str(reply.get("reason", ""))
        if action == "handback":
            raise Handback(target or reason or "DeepSeek 不確定下一步")
        if action == "wait":
            self.stop.wait(1.5)
            return None, "等待", reason, "", None
        if action == "key":
            key = target.upper()
            if key not in KEYS:
                return None, f"按鍵 {target}", reason, "不允許的按鍵", None
            self.look()
            self.perform({"key": key}, None)
            return None, f"按 {key}", reason, "", {"key": key}
        if action == "click":
            if not target.isdecimal() or int(target) >= len(choices):
                return None, f"點擊 {target}", reason, "沒有這個編號", None
            old = choices[int(target)]
            now = next((i for i in self.look() if i["text"] == old["text"]
                        and abs(i["x"] - old["x"]) < 40 and abs(i["y"] - old["y"]) < 40), None)
            did, do = f"點擊「{old['text']}」", {"text": simple(old["text"])}
            if not now:
                return None, did, reason, "畫面已改變，未點擊", None
            self.perform(do, now)
            return None, did, reason, "", do
        return None, action, reason, "未知動作", None

    def fight(self, items):
        thumb = self.thumb(self.image)
        recipe = self.formulas.battle(self.theme, thumb)
        if not recipe:
            self.say("這場戰鬥沒有學過，請你來打")
            tap = self.new_tap(self.win)
            try:
                self.watch_battle(tap, items)
            finally:
                tap.close()
            return
        self.think(f"公式：這張圖我學過，照著部署 {len(recipe['events'])} 個動作")
        start = time.time()
        for e in recipe["events"]:
            self.stop.wait(max(0.0, start + e["t"] - time.time()))
            self.guard()
            if "key" in e:
                self.win.press(KEYS[e["key"]])
            else:
                self.win.drag(e["from"], e["to"], e["dur"])
        self.note(items, "重播戰鬥", "學過的公式", f"{len(recipe['events'])} 個動作")
        self.think("部署完成，等戰鬥結束")
        missing = 0
        while missing < 3:
            if time.time() - start > 900:
                raise Handback("戰鬥超過 15 分鐘")
            self.stop.wait(0.7)
            missing = 0 if in_battle(self.look()) else missing + 1

    def learn(self):
        """從這次紀錄整理經驗，最多 20 條。"""
        if len(self.log) < 3:
            return self.lessons
        system = ("你是《明日方舟》集成戰略教練。根據操作紀錄更新經驗，寫成「遇到什麼畫面時，應該做什麼」。"
                  "只根據紀錄，不可編造；合併重複內容，刪除被推翻的經驗，最多 20 條，用繁體中文。")
        user = json.dumps({"theme": self.theme, "mode": MODES[self.mode][0],
                           "lessons": self.lessons, "log": self.log[-30:]}, ensure_ascii=False)
        found = self.ask(self.cfg["model"], system, user, LESSON_SCHEMA)["lessons"]
        found = [str(x).strip()[:200] for x in found if str(x).strip()][:20]
        return found or self.lessons
