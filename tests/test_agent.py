"""不需要 Windows 的判斷測試。"""
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import brain as b


class Img:
    size = (1000, 1000)

    def __init__(self, items):
        self.items = items


def it(text, x=100, y=100):
    return {"text": text, "x": x, "y": y}


class Win:
    """畫面是一張狀態圖：move(名稱, 動作) 回傳下一個畫面名稱。"""

    def __init__(self, screens, move, start):
        self.screens, self.move, self.now, self.did = screens, move, start, []

    def capture(self):
        return Img(self.screens(self.now) if callable(self.screens) else self.screens[self.now])

    def is_front(self):
        return True

    def act(self, what):
        self.did.append(what)
        self.now = self.move(self.now, what)

    def click(self, x, y):
        hit = [i["text"] for i in self.capture().items if (i["x"], i["y"]) == (x, y)]
        self.act(hit[0])

    def click_at(self, x, y):
        self.act(("pos", x, y))

    def press(self, vk):
        self.act(vk)

    def drag(self, a, c, d):
        self.act(("drag", tuple(a), tuple(c)))


def agent(win, replies, mode="auto", formulas=None, stop=None, rescue=0, **kw):
    replies = iter(replies)
    asked = []

    def ask(model, system, user, schema, live=None):
        asked.append(user)
        r = next(replies)
        r = r() if callable(r) else r
        live and live("想")
        return dict(zip(("action", "target", "reason"), r + ("r",)))
    cfg = {"idle_mode": "wait", "model": "m", "theme": "歲的界園志異", "mode": mode, "goal": ""}
    a = b.Agent(win, lambda i: i.items, ask, cfg, [], formulas or b.Formulas(),
                stop or threading.Event(), None, lambda t: None, delay=0,
                **{"thumb": lambda i: "AAAA", "icons": lambda im, items: [], "ticks": lambda im: [], "moving": lambda a, b: True,
                   "dims": lambda im, items: [bool(i.get("grey")) for i in items], "sort": lambda im, items: items,
                   "slots": lambda im, left, y: [], "back": lambda im: None, "ready": lambda im: False, **kw})
    a.asked = asked
    a.rescue_limit = rescue
    a.tireless = False  # 預設遇到困難就回報，方便檢查；持續思考另外測
    return a


assert b.simple("分隊電弧輔助緊急") == "分队电弧辅助紧急"
assert b.simple("歲的界園 放棄探索 確認投資") == "岁的界园放弃探索确认投资", b.simple("歲的界園 放棄探索 確認投資")
for name, (word, _) in b.THEMES.items():
    assert word in b.simple(name), name
assert b.partial_reason('{"reason":"看到招募，先') == "看到招募，先"

# 基本操作、停止、封鎖
S = {"a": [it("开始探索"), it("采购中心", 500, 500), it("放弃探索", 700, 700)], "b": [it("招募干员"), it("出发", 5, 5)]}
w = Win(S, lambda n, d: "b" if n == "a" else "a", "a")
a = agent(w, [("click", "0"), ("handback", "x")])
assert a.run() == "x" and w.did == ["开始探索"]
assert '"clickable": {"0": "开始探索"}' in a.asked[0]
w = Win({"a": S["a"]}, lambda n, d: n, "a")
assert "沒進展" in agent(w, [("click", "1")] * 14).run() and not w.did
w = Win({"a": S["a"], "b": [it("充值")]}, lambda n, d: "b", "a")
assert "充值" in agent(w, [("click", "0")]).run()
stop = threading.Event()
w = Win(S, lambda n, d: "b", "a")
assert agent(w, [lambda: stop.set() or ("click", "0")], stop=stop).run() == "玩家停止" and not w.did

# 模型成功兩次的步驟會變成公式，之後不再問模型
f = b.Formulas()
for _ in range(2):
    agent(Win(S, lambda n, d: "b", "a"), [("click", "0"), ("handback", "x")], formulas=f).run()
w = Win(S, lambda n, d: "b", "a")
a = agent(w, [("handback", "x")], formulas=f)
a.run()
assert w.did == ["开始探索"] and len(a.asked) == 1
assert agent(w, [], mode="hard", formulas=f).formulas.find("歲的界園志異", "hard", b.signature(S["a"]), "", set()) is None


# 觀察學習：玩家示範一次就能用
class FakeTap:
    script = {}

    def __init__(self, win):
        self.win = win

    def take(self, before=None):
        return self.script.pop(self.win.reads, [])

    def close(self):
        pass


class WatchWin(Win):
    reads = 0

    def capture(self):
        self.reads += 1
        self.now = min(self.reads - 1, len(self.screens_list) - 1)
        if self.reads > len(self.screens_list) + 1:
            self.stop.set()
        return Img(self.screens_list[self.now])


def watch(frames, script, f):
    w = WatchWin(None, None, 0)
    w.screens_list, w.stop = frames, threading.Event()
    FakeTap.script = script
    a = agent(w, [], mode="watch", formulas=f, stop=w.stop, tap=FakeTap)
    assert a.run() == "玩家停止"
    return a


def click(x, y, t=0):
    return {"t": t, "from": [x, y], "to": [x, y], "dur": 0.1}


f = b.Formulas()
watch([S["a"], S["b"], [it("地图"), it("洪陆楼", 9, 9)]], {2: [click(.1, .1)], 3: [click(.9, .9)]}, f)
steps = f.of("歲的界園志異")["steps"]
assert steps[0]["do"] == {"text": "开始探索"} and steps[1]["do"] == {"pos": [.9, .9]}, steps
w = Win({**S, "c": [it("地图"), it("洪陆楼", 9, 9)]}, lambda n, d: {"a": "b", "b": "c"}[n], "a")
a = agent(w, [("handback", "x")], formulas=f)
a.run()
assert w.did == ["开始探索", ("pos", .9, .9)] and len(a.asked) == 1

# 點了之後畫面慢一拍才變，也要記得住
import time
g = b.Formulas()
watch([S["a"], S["a"], S["a"], S["b"]], {2: [click(.1, .1, time.time())]}, g)
assert [x["do"] for x in g.of("歲的界園志異")["steps"]] == [{"text": "开始探索"}]

# 戰鬥：記住玩家部署後重播；ESC 之後不記錄
f = b.Formulas()
fight = [it("剩余可放置角色8"), it("10")]
import time
T = time.time() + 0.45
watch([S["a"], fight, fight, S["a"], S["a"], S["a"]],
      {2: [click(.1, .1)], 3: [{"t": T, "from": [.8, .9], "to": [.5, .5], "dur": .1}, {"t": T, "key": "ESC"}, click(.1, .1, T)]}, f)
assert f.count("歲的界園志異") == (1, 1) and len(f.of("歲的界園志異")["battles"][0]["events"]) == 1
w = Win({"f": fight, "a": S["a"]}, lambda n, d: "a", "f")
assert agent(w, [("handback", "x")], formulas=f).run() == "x"
assert w.did == [("drag", (.8, .9), (.5, .5)), "开始探索"], w.did


# 一般學習：刷錢和通關的示範要分開
TH = "歲的界園志異"
home = [it("開始探索", 10, 10), it("主題首頁", 500, 500)]
level = [it("難度零", 10, 10), it("難度最高", 900, 900), it("選擇難度", 500, 20)]
ground = [it("剩余可放置角色8"), it("10")]
field = [it("目標生命值", 10, 10), it("離開關卡", 900, 900), it("探索地圖", 500, 500)]
sure = [it("放棄探索", 900, 900), it("保存離開", 10, 10)]
yes = [it("確定", 900, 900), it("要結束這次探索嗎", 10, 10)]
ending = [it("探索結束", 900, 900), it("本次成果", 10, 10)]
lo, hi = [click(0.0100, 0.0100)], [click(0.9000, 0.9000)]


def demo(f, *runs, replies=()):
    """runs 是 (選哪個難度, 打幾場, 怎麼結束)。"""
    frames, script = [], {}

    def add(frame, event=None):
        frames.append(frame)
        if event:
            script[len(frames) + 1] = event  # 看完這一張之後點的
    for pick, fights, end in runs:
        add(home, lo)
        add(level, pick)
        for _ in range(fights):
            frames.extend([ground] * 2 + [field] * 4)
        if end == "quit":
            for page in (field, sure, yes):
                add(page, hi)
        elif end == "over":
            add(ending, hi)
        if end != "stop":
            frames.extend([home] * 2)
    w = WatchWin(None, None, 0)
    w.screens_list, w.stop = frames, threading.Event()
    FakeTap.script = script
    a = agent(w, [], mode="watch", formulas=f, stop=w.stop, tap=FakeTap)
    a.told, a.said = [], []
    a.say = a.said.append
    left = list(replies)
    a.ask = lambda m, s, u, c, live=None: a.told.append(b.json.loads(u)) or left.pop(0)
    a.run()
    a.waiting = len(a.undecided)
    a.sort_demos()  # 停止時還沒判斷完的，停止後補
    return a


def picked(f, aim):
    return {s["do"].get("text") for s in f.of(TH)["steps"] if s.get("aim") == aim}


f = b.Formulas()
a = demo(f, (lo, 1, "quit"), (hi, 3, "over"))
assert "难度零" in picked(f, "money") and "难度最高" not in picked(f, "money"), (a.said, f.of(TH)["steps"])
assert "难度最高" in picked(f, "clear") and "难度零" not in picked(f, "clear"), a.said
assert f.of(TH)["money"] == {"battles": 1, "invest": False} and not a.told  # 這兩種不必問 DeepSeek
sig = b.signature(level)
assert f.find(TH, "money", sig, "", set())["do"] == {"text": "难度零"}
assert f.find(TH, "hard", sig, "", set())["do"] == f.find(TH, "auto", sig, "", set())["do"] == {"text": "难度最高"}
g = b.Formulas()
demo(g, (hi, 3, "over"))
assert g.find(TH, "money", sig, "", set()) is None  # 只示範過通關時，刷錢不會借用
# 剛玩完就按停止：判斷被中斷，停止後補判斷
g = b.Formulas()
a = agent(Win({"q": home}, None, "q"), [], mode="watch", formulas=g)
run = {**a.new_demo(), "quit": True, "steps": [(sig, "", {"text": "难度零"})], "battles": [("AAAA", [], "")] * 2}


def cut(*x):
    a.stop.set()
    raise b.Finished("玩家停止")


a.ask = cut
a.judge_demo(run)
assert a.undecided == [run] and not picked(g, "?")
a.ask = lambda *x: {"reason": "很快退出", "aim": "money"}
assert a.sort_demos() == 1 and "难度零" in picked(g, "money") and not a.undecided
# 打了幾場才退出：請 DeepSeek 判斷；沒有回答就放在未分類
g = b.Formulas()
a = demo(g, (lo, 2, "quit"), replies=[{"reason": "很快就退出", "aim": "money"}])
assert a.told[0]["run"]["戰鬥場數"] == 2 and "难度零" in picked(g, "money") and g.of(TH)["money"]["battles"] == 2, a.said
g = b.Formulas()
demo(g, (lo, 2, "quit"))
assert "难度零" in picked(g, "?") and "money" not in g.of(TH)
g = b.Formulas()
demo(g, (hi, 2, "stop"))  # 玩到一半就停止
assert "难度最高" in picked(g, "clear")
# 舊版學的：存款與放棄探索算刷錢，其餘未分類；有分類過的就不用舊的
old = b.Formulas({TH: {"battles": [], "steps": [
    {"mode": "watch", "sig": sig, "last": "", "do": {"text": "難度最高"}, "ok": 9, "bad": 0},
    {"mode": "watch", "sig": ["甲", "乙"], "last": "", "do": {"text": "確認投資"}, "ok": 1, "bad": 0}]}})
assert old.aims(TH) == {"money": 1, "clear": 0, "?": 1}
assert old.find(TH, "money", sig, "", set())["do"]["text"] == "难度最高"
old.learn(TH, "watch", sig, "", {"text": "难度零"}, "money")
assert old.find(TH, "money", sig, "", set())["do"]["text"] == "难度零"
# 刷錢模式照示範：打完第一關就退出，回到首頁開下一輪；自主學習不會跟著退出
road = {("home", "開始探索"): "level", ("level", "難度零"): "fight", ("field", "離開關卡"): "sure",
        ("sure", "放棄探索"): "yes", ("yes", "確定"): "home"}


class Loop(Win):
    rounds = 0

    def act(self, what):
        super().act(what)
        if self.now == "home":
            self.rounds += 1
            if self.rounds == 2:
                self.now = "end"

    def capture(self):
        now = self.now
        if now == "fight":
            self.seen = getattr(self, "seen", 0) + 1
            if self.seen % 6 == 0:
                self.now = "field"
        return super().capture()


pages = {"home": home, "level": level, "fight": ground, "field": field, "sure": sure, "yes": yes, "end": [it("充值")]}
w = Loop(pages, lambda n, d: road.get((n, d), n), "home")
a = agent(w, [], mode="money", formulas=f)
a.fight = lambda items: [w.capture() for _ in range(6) if w.now == "fight"]
assert "充值" in a.run() and not a.asked, (w.did, a.log[-3:])
assert w.did == ["開始探索", "難度零", "離開關卡", "放棄探索", "確定"] * 2 and a.runs >= 1, w.did
a = agent(Win(pages, None, "field"), [], mode="auto", formulas=f)
a.fights = 5
assert not a.leaving and a.blocked("放棄探索") and not a.quick

# 刷錢：投資到沒有變化 → ESC → 放棄探索 → 計一輪；不會提款，存完前不會放棄
class Money:
    ingots = 3


def screens(n):
    return {"shop": [it("诡意行商"), it("确认投资", 200, 200), it("提取", 300, 300), it(f"余额{50 - Money.ingots}", 1, 1)],
            "map": [it("洪陆楼"), it("放弃探索", 400, 400)],
            "home": [it("开始探索"), it("投资系统", 600, 600)], "end": [it("充值")]}[n]


def move(n, d):
    if n == "shop" and d == "确认投资":
        Money.ingots = max(0, Money.ingots - 1)
        return n
    if n == "shop" and d == 0x1B:
        return "map"
    return {"map": "home", "home": "end"}[n]


w = Win(screens, move, "shop")
a = agent(w, [("click", "0")], mode="money")
a.run()
assert w.did == ["确认投资"] * 5 + [0x1B, "放弃探索", "开始探索"], w.did
assert a.runs == 1 and a.deposit_misses == 0
w = Win({"m": [it("洪陆楼"), it("放弃探索", 4, 4)]}, lambda n, d: n, "m")
a = agent(w, [("click", "1")] * 14, mode="money")
a.run()
assert not w.did, "gave up before depositing"
w = Win({"m": [it("當前儲備餘額已達上限")]}, None, "m")
assert "上限" in agent(w, [], mode="money").run()

# 嘗試不同分隊，之後選成績最好的
p = b.Plays()
T1, M = "歲的界園志異", "money"
for score in (5, 20, 8, 5, 21, 8):
    pick = p.pick(T1, M, "分隊", ["指挥分队", "特勤分队", "后勤分队"])
    p.finish(T1, M, [["分隊", pick]], {"指挥分队": 5, "特勤分队": 20, "后勤分队": 8}[pick])
assert {c["n"] for c in p.of(T1, M)["stats"]["分隊"].values()} == {2}
assert not p.exploring(T1, M) and p.pick(T1, M, "分隊", ["指挥分队", "特勤分队", "后勤分队"]) == "特勤分队"

# 分隊一輪只選一次；優先抓電弧，沒有就找助戰；特勤分隊不佔用助戰
squad = [it("指挥分队", 1, 1), it("后勤分队", 2, 2), it("确认", 3, 3)]
own = [it("辅助招募"), it("选择助战", 5, 5), it("希望", 6, 6)]
sup = [it("助战干员"), it("更新列表", 7, 7), it("塑心", 8, 8)]
sup2 = [it("助战干员"), it("更新列表", 7, 7), it("电弧", 9, 9)]
flow = {("sq", "指挥分队"): "sq2", ("sq2", "确认"): "own", ("own", "选择助战"): "sup",
        ("sup", "更新列表"): "sup2", ("sup2", "电弧"): "done"}
scr = {"sq": squad, "sq2": squad + [it("已选择", 4, 4)], "own": own, "sup": sup, "sup2": sup2, "done": [it("地图"), it("洪陆楼", 9, 9)]}
w = Win(scr, lambda n, d: flow.get((n, d), n), "sq")
a = agent(w, [("click", "2"), ("handback", "x")])
assert a.run() == "x"
assert [d for d in w.did if d[0] != "drag"] == ["指挥分队", "确认", "选择助战", "更新列表", "电弧"], w.did
assert "facts" in a.asked[0] and "電弧" in a.asked[0] and a.got_star
w = Win({"own": own}, None, "own")
a = agent(w, [("handback", "x")])
a.squad = "特勤分队"
a.run()
assert not w.did

# 選了節點後不會一直換節點；刷錢優先走商店
m = [it("作战", 1, 1), it("不期而遇", 2, 2), it("诡意行商", 3, 3)]
w = Win({"m": m, "p": m + [it("进入", 4, 4)], "end": [it("充值")]}, lambda n, d: {"m": "p", "p": "end"}[n], "m")
agent(w, [("click", "3")], mode="hard").run()
assert w.did == ["作战", "进入"], w.did

# 卡片確認：✓ 是圖示，要點下方而不是文字
card = [it("取長補短", 227, 402), it("近衛、輔助、醫療招募券", 217, 468), it("你確定要這麼做？", 222, 587)]
card[2]["w"] = 158
tick = {"x": 227, "y": 636, "w": 44, "h": 44, "text": "圖示"}
w = Win({"c": card, "n": [it("充值")]}, lambda n, d: "n" if d == ("pos", .23, .64) else n, "c")
a = agent(w, [], icons=lambda im, items: [dict(tick)])
assert "充值" in a.run() and ("pos", .23, .64) in w.did and w.did.count("近衛、輔助、醫療招募券") <= 1, w.did

# 點了沒反應的文字會移除，並告訴模型換地方；圖示也列入選項
w = Win({"c": [it("取長補短", 1, 1), it("別的字", 2, 2)], "n": [it("充值")]}, lambda n, d: "n" if d == ("pos", .5, .5) else n, "c")
a = agent(w, [("click", "0"), ("click", "1")], icons=lambda im, items: [{"x": 500, "y": 500, "text": "圖示：下方"}])
a.run()
assert w.did == ["取長補短", ("pos", .5, .5)], w.did
assert "請改點其他地方" in a.asked[1] and '"0": "別的字"' in a.asked[1]

# 展示幹員：認不出字也會點空白處，點了沒反應就換位置
END = [it("充值")]
for shown in ([], [it("SUPPORTER"), it("RAIDIAN"), it("電弧")]):
    w = Win({"r": shown, "n": END}, lambda n, d: "n" if d == ("pos", .5, .95) else n, "r")
    a = agent(w, [], thumb=lambda im: b.base64.b64encode(bytes(range(256)) * 9).decode())
    assert "充值" in a.run() and w.did == [("pos", .06, .55), ("pos", .5, .95)], w.did

w = Win({"r": [], "n": END}, lambda n, d: "n", "r")  # 全黑畫面先等兩次，再點空白處
a = agent(w, [])
assert "充值" in a.run() and w.did == [("pos", .06, .55)] and [x["did"] for x in a.log] == ["等待載入"] * 2, a.log

# 模型說不知道時，先自己試圖示、空白處、ESC，不會直接交還
w = Win({"q": [it("奇怪畫面"), it("別的東西", 9, 9)], "n": END}, lambda n, d: "n" if d == 0x1B else n, "q")
a = agent(w, [("handback", "看不懂")] * 9, rescue=8, icons=lambda im, items: [{"x": 300, "y": 400, "text": "圖示"}])
assert "充值" in a.run(), w.did
assert w.did == [("pos", .3, .4)] + [("pos", *p) for p in b.BLANKS] + [0x1B], w.did

# 兩個畫面來回打轉：停用重複的做法，改走別條路
A = [it("甲畫面"), it("前往乙", 1, 1), it("前往丙", 2, 2)]
B = [it("乙畫面"), it("回到甲", 3, 3), it("說明文字", 4, 4)]
w = Win({"a": A, "b": B, "n": END}, lambda n, d: {"前往乙": "b", "回到甲": "a", "前往丙": "n"}.get(d, n), "a")


def stubborn(model, system, user, schema, live=None):
    seen = b.json.loads(user)["clickable"]
    pick = next((k for k, v in seen.items() if v in ("前往乙", "回到甲")), None) or \
        next(k for k, v in seen.items() if v == "前往丙")
    return {"reason": "r", "action": "click", "target": pick}


a = agent(w, [], rescue=8)
a.ask = stubborn
assert "充值" in a.run() and a.spins == 1 and len(w.did) <= 14, w.did

# 陌生的戰場：暫停思考、自己找格子、緊急處理
class Field(Win):
    """假戰場：暫停時不能部署；部署兩位後結束。"""
    paused, left, life, looks = False, 2, 14, 0

    def capture(self):
        self.looks += not self.paused
        if self.left <= 0 and self.looks > self.end:
            return Img([it("地图")])
        return Img([it(f"剩餘可放置角色{self.left}", 900, 850), it("12", 500, 860), it("30", 700, 860),
                    it("15", 950, 700), it(str(self.life), 560, 40)])

    def press(self, vk):
        self.did.append(vk)
        if vk == 0x20:
            self.paused = not self.paused

    def deploy(self, card, pick):
        assert not self.paused, "deployed while paused"
        spot = pick(self.capture())
        self.did.append((card[0], spot))
        if spot and spot[0] not in self.walls:
            self.left -= 1
            self.end = self.looks + 12


DOORS = {"blue": [.2, .5], "red": [.8, .5]}
GREEN = [[.6, .4], [.25, .5], [.33, .6]]


def battle(ask, walls=(), **kw):
    w = Field(None, None, 0)
    w.walls, w.end = list(walls), 0
    f = b.Formulas()
    a = agent(w, [], formulas=f, doors=lambda im: dict(DOORS), tiles=lambda im, before=None: GREEN, motion=lambda *x: 0, **kw)
    a.moving, a.thumb = lambda x, y: not w.paused, lambda im: b.base64.b64encode(bytes(2304)).decode()
    a.ask, a.said = ask, []
    a.say = a.said.append
    return w, a, f


asks = []


def plan(model, system, user, schema, live=None):
    assert w.paused and live.limit, "thought without pausing"
    asks.append(b.json.loads(user))
    return {"reason": "r", "slot": 0, "zone": "wait" if len(asks) == 1 else "rear"}


w, a, f = battle(plan)
a.fight(a.look())
drops = [d for d in w.did if isinstance(d, tuple)]
assert w.did[:2] == [0x20, 0x20] and asks[0]["slots"] == {"0": 12}, w.did
# 第一位一定守藍門（說 wait 也一樣），第二位放後方；都朝紅門
assert drops == [(.5, ([.25, .5], [.39, .5])), (.5, ([.33, .6], [.47, .6]))], drops
assert f.count("歲的界園志異")[1] == 1 and f.battle("歲的界園志異", a.thumb(None))

# 模型太慢：改用基本規則，仍然會部署；放不下的格子會換一格
def late(*x):
    raise ValueError("想太久")


w, a, f = battle(late, walls=[[.25, .5]])
a.fight(a.look())
drops = [d[1][0] for d in w.did if isinstance(d, tuple)]
assert drops[:2] == [[.25, .5], [.33, .6]] and w.left == 0, drops

# 費用讀不到：從右到左逐張試，拿不起來就換下一張，不會一直抓同一個空位
class Blind(Field):
    def capture(self):
        im = super().capture()
        im.items = [i for i in im.items if not i["text"].isdecimal()]
        im.crop = lambda box: im
        im.resize = lambda size: Img([])
        return im

    def deploy(self, card, pick):
        self.bare = abs(card[0] - .825) > .03
        spot = pick(self.capture())
        self.did.append(round(card[0], 3))
        if spot and not self.bare:
            self.left, self.end = 0, self.looks + 6


w, a, f = battle(lambda *x: {"reason": "r", "slot": 0, "zone": "door"})
w = Blind(None, None, 0)
w.walls, w.end, a.win = [], 0, w
a.find_tiles = lambda im, before=None: [] if w.bare else GREEN
a.moving = lambda x, y: not w.paused
a.fight(a.look())
tries = [d for d in w.did if isinstance(d, float)]
assert w.left == 0 and tries[-1] == .825, tries

# 扣血就進入緊急處理：暫停後一定守藍門；扣過血的打法不會變成公式
seen = []


def hurt(model, system, user, schema, live=None):
    seen.append(b.json.loads(user)["emergency"])
    w.life = 13
    return {"reason": "r", "slot": 0, "zone": "rear" if seen[-1] else "front"}


w, a, f = battle(hurt)
a.fight(a.look())
assert seen == [False, True] and any("緊急" in t for t in a.said), (seen, a.said)
assert [d[1][0] for d in w.did if isinstance(d, tuple)] == [[.6, .4], [.25, .5]], w.did
assert f.count("歲的界園志異")[1] == 1 and f.battle("歲的界園志異", a.thumb(None)) is None

# 敵人靠近藍門（附近突然有動靜）也會觸發
w, a, f = battle(lambda *x: {"reason": "r", "slot": 0, "zone": "rear"})
w.left, ticks = 0, iter([0, 0, 0, .3] + [0] * 99)
w.end, a.motion = 9, lambda *x: next(ticks)
a.command(a.look(), a.thumb(None), "")
assert any("靠近藍門" in t for t in a.said), a.said

# 讀不到「可放置角色」時，剛按下開始行動、上方有敵人數，也算進入戰鬥
a = agent(Win({"x": [it("0/34", 470, 40), it("14", 560, 40)]}, None, "x"), [])
items = a.look()
assert not a.fighting(items)
a.expect_battle = True
assert a.fighting(items)

# 藍門、紅門與綠色格子的辨識
from PIL import Image as P, ImageDraw
import vision
im = P.new("RGB", (1920, 1080), (85, 88, 92))
d = ImageDraw.Draw(im)
d.rectangle((250, 450, 360, 560), fill=(32, 96, 255))
d.rectangle((1500, 450, 1610, 560), fill=(255, 48, 32))
doors = vision.find_doors(im)
assert abs(doors["blue"][0] - .159) < .01 and abs(doors["red"][0] - .81) < .01 and vision.green_tiles(im) == []
d.rectangle((500, 450, 730, 560), fill=(48, 192, 80))  # 兩格相連
d.rectangle((900, 300, 1010, 410), fill=(48, 192, 80))
assert len(vision.green_tiles(im)) >= 3, vision.green_tiles(im)

# 一輪結束會記錄成績，三輪後整理方法
a = agent(Win(S, None, "a"), [], mode="money")
a.ask = lambda *x: {"method": "選特勤分隊"}
for _ in range(3):
    a.route, a.deposits = [["分隊", "特勤分队"]], 20
    a.check_run_end([it("开始探索")])
d = a.plays.of(T1, M)
assert d["runs"] == 3 and d["method"] == "選特勤分隊" and d["stats"]["分隊"]["特勤分队"]["n"] == 3

a = agent(Win(S, None, "a"), [])
a.log, a.ask = [1, 2, 3], lambda *x: {"lessons": ["a", " "]}
assert a.learn() == ["a"]
# 模型回答文字而不是編號
C = [it("指揮分隊"), it("特勤分隊")]
assert [b.Agent.which(t, C) for t in ("1", "特勤分隊", "特勤分队", "1: 特勤分隊", "「指揮分隊」", "亂寫")] == ["1", "1", "1", "1", "0", "亂寫"]

# 更新：版本比較、核對檔案內容
import hashlib
import io
import tempfile
import update
from version import VERSION
assert update.number("v1.1.0") > update.number("1.0.16") and b.json.loads(
    (Path(update.__file__).parent / "docs/changelog.json").read_text(encoding="utf-8"))[0]["version"] == VERSION
body = b"setup" * 1000
rel = {"tag_name": "v9.0.0", "assets": [{"name": update.SETUP, "size": len(body),
       "browser_download_url": update.FILES + "v9.0.0/" + update.SETUP,
       "digest": "sha256:" + hashlib.sha256(body).hexdigest()}]}
update.open_url = lambda url: io.BytesIO(b.json.dumps(rel).encode() if url == update.LATEST else body)
info, seen = update.newest(), []
folder = Path(tempfile.mkdtemp())
assert info["version"] == "9.0.0" and update.download(info, folder, seen.append).read_bytes() == body and seen[-1] == 100
body = b"tampered"
try:
    update.download(info, folder)
    raise AssertionError("accepted a wrong file")
except ValueError:
    assert not (folder / update.SETUP).exists()
rel["assets"][0]["browser_download_url"] = "https://example.com/x.exe"
try:
    update.newest()
    raise AssertionError("accepted another site")
except ValueError:
    pass

# 招募介面（依玩家截圖的位置）：不是展示畫面，讀得出卡片，選電弧後確認
class Big(Img):
    size = (1919, 1079)


def screen(picked):
    out = [it("希望", 685, 45), it("6◂6", 930, 45), it("選擇助戰", 1694, 44), it("技能", 120, 450),
           it("放棄", 1503, 1024), it("確認招募", 1786, 1024), it("NO INFO/", 303, 552)]
    out.append(it("電弧", 120, 300) if picked else it("輕觸右側幹員以查看詳情", 238, 267))
    for x, y, tag, cost, name in ((878, 236, "進階", 1, "電弧"), (1405, 236, "招募", 2, "海霓"),
                                  (878, 421, "招募", 6, "鈴蘭"), (878, 606, "招募", 2, "但書"),
                                  (1405, 791, "招募", 0, "深海色"), (878, 791, "招募", 9, "某六星")):
        out += [it(tag, x, y), it(str(cost), x + 22, y + 31), it(name, x - 10, y + 68)]
    return out


cards = b.recruit_cards(screen(False), Big.size)
assert [(c["text"], c["cost"], c["advance"]) for c in cards][:3] == [("電弧", 1, True), ("海霓", 2, False), ("鈴蘭", 6, False)], cards
assert b.hope_left(screen(False), Big.size) == 6 and b.hope_left([it("希望", 685, 45), it("66", 930, 45)], Big.size) == 6


class Recruit(Win):
    def capture(self):
        return Big(self.screens[self.now])


w = Recruit({"r": screen(False), "p": screen(True), "n": END}, lambda n, d: {"電弧": "p", "確認招募": "n"}.get(d, n), "r")
a = agent(w, [])
assert "充值" in a.run() and w.did == ["電弧", "確認招募"] and a.got_star, w.did
# 左側提示沒消失、或第一次沒讀到提示，也都能完成招募
stay = screen(False) + [it("已選擇", 1000, 900)]
w = Recruit({"r": screen(False), "p": stay, "n": END}, lambda n, d: "p" if d == "電弧" else "n" if (n, d) == ("p", "確認招募") else n, "r")
assert "充值" in agent(w, []).run() and w.did == ["電弧", "確認招募"], w.did
blind = [i for i in screen(False) if "輕觸" not in i["text"]]
w = Recruit({"r": blind, "p": screen(True), "n": END}, lambda n, d: "p" if d == "電弧" else "n" if (n, d) == ("p", "確認招募") else n, "r")
assert "充值" in agent(w, []).run() and w.did == ["確認招募", "電弧", "確認招募"], w.did
plain = [i for i in screen(False) if i["text"] != "電弧"]
w = Recruit({"r": plain, "p": screen(True), "n": END}, lambda n, d: {"海霓": "p", "確認招募": "n"}.get(d, n), "r")
seen = []
a = agent(w, [], rank=lambda im, x, y: (1, 5), levels=lambda im, spots, read: [60] * len(spots))
a.ask = lambda m, s, u, c, live=None: seen.append(b.json.loads(u)["cards"]) or {
    "reason": "r", "choice": next(int(k) for k, v in seen[0].items() if v.startswith("海霓"))}
assert "充值" in a.run() and w.did == ["海霓", "確認招募"], w.did
assert len(seen[0]) == 4 and not any(v.startswith(("某六星", "放棄")) for v in seen[0].values()), seen  # 希望不夠的不列

# 所有關鍵字的繁體寫法都要能對應
for trad, word in (("編隊", "编队"), ("快捷編隊", "快捷编队"), ("編隊上限", "编队上限"), ("幹員", "干员"), ("錢盒", "钱盒"),
                   ("敵方情報", "敌方情报"), ("地圖", "地图"), ("目標生命值", "目标生命值"), ("指揮等級", "指挥等级"),
                   ("前往出發", "前往出发"), ("開始行動", "开始行动"), ("開始探索", "开始探索"), ("繼續探索", "继续探索"),
                   ("放棄探索", "放弃探索"), ("放棄本次", "放弃本次"), ("放棄行動", "放弃行动"), ("確認投資", "确认投资"),
                   ("投資入口", "投资入口"), ("詭意行商", "诡意行商"), ("緊急作戰", "紧急作战"), ("選擇助戰", "选择助战"),
                   ("確認招募", "确认招募"), ("進階", "进阶"), ("查看詳情", "查看详情"), ("儲值", "储值"), ("至純源石", "至纯源石"),
                   ("採購中心", "采购中心"), ("尋訪", "寻访"), ("組合包", "组合包"), ("帳號", "账号"), ("刪除", "删除"),
                   ("餘額已達上限", "余额已达上限"), ("點擊任意", "点击任意"), ("輕觸繼續", "轻触继续")):
    assert b.simple(trad) == word, (trad, b.simple(trad))

# 地圖 → 前往出發 → 開始行動；誤入編輯隊伍會返回，不再點編隊
board = [it("目標生命值", 290, 28), it("洪陸樓", 990, 40), it("正經生意", 674, 643), it("狡鼴三窟", 674, 462),
         it("敵方情報", 1361, 553), it("地圖", 1534, 552), it("幹員", 1472, 1048), it("編隊", 1677, 1048), it("收藏品", 243, 1048)]
team = [it("快捷編隊", 1550, 52), it("編隊上限", 196, 1032), it("3/6", 360, 1032), it("電弧", 471, 346)]
go, start, back = ("pos", .912, .8), ("pos", .86, .94), ("pos", .085, .043)
w = Win({"edit": team, "map": board, "team": team + [it("開始行動", 1612, 1012)], "n": END},
        lambda n, d: {("edit", back): "map", ("map", go): "team", ("team", start): "n"}.get((n, d), n), "edit")
a = agent(w, [], back=lambda im: [.085, .043])
assert "充值" in a.run() and [d for d in w.did if d[1] <= 1] == [back, go, start] and a.nodes == 1, w.did
# 「開始行動」是美術字，讀不到時用右下角的橘色判斷
w = Win({"team": team, "n": END}, lambda n, d: "n" if d == start else n, "team")
assert "充值" in agent(w, [], back=lambda im: [.085, .043], ready=lambda im: True).run() and w.did == [start]
# 還沒選關卡時，編隊、幹員這些不會列為選項；地圖上不按返回
idle = [i for i in board if i["text"] not in ("敵方情報", "地圖")]
a = agent(Win({"m": idle}, lambda n, d: n, "m"), [("click", "0")] * 14, back=lambda im: [.085, .043])
a.run()
listed = set(b.json.loads(a.asked[0])["clickable"].values())
assert listed == {"洪陸樓", "正經生意", "狡鼴三窟"}, listed
assert back not in a.win.did
# 學過的錯誤公式（點編隊）也不會再用
f = b.Formulas()
f.learn("歲的界園志異", "watch", b.signature(idle), "", {"text": "编队"})
a = agent(Win({"m": idle}, lambda n, d: n, "m"), [("click", "0")] * 14, formulas=f)
a.run()
assert "編隊" not in a.win.did

# 一直有變化但沒進展（像卡了一晚）：每 25 步返回一次，150 步後交還
loop = {i: [it("畫面固定文字甲"), it("固定文字乙", 3, 3), it("固定文字丙", 4, 4), it("按鈕", 5, 5), it(str(i), 6, 6)] for i in range(400)}
w = Win(loop, lambda n, d: n + 1, 0)
a = agent(w, [("click", str(k % 4)) for k in range(400)], back=lambda im: [.085, .043])
a.track = a.check_spin = lambda *x: None
assert "150 步" in a.run() and w.did.count(back) >= 4, w.did.count(back)

# 返回鍵與開始行動的辨識
from PIL import Image as P, ImageDraw
import vision
im = P.new("RGB", (1920, 1080), (196, 196, 196))
assert vision.find_back(im) is None and not vision.start_ready(im)
d = ImageDraw.Draw(im)
d.rectangle((25, 13, 213, 80), fill=(49, 49, 49))
d.rectangle((1450, 950, 1919, 1079), fill=(230, 90, 30))
assert vision.find_back(im) == [.085, .043] and vision.start_ready(im)
assert vision.find_back(P.new("RGB", (1920, 1080), (49, 49, 49))) is None  # 全黑的載入畫面

# 招募券頁面（依玩家截圖）：灰色的不點，只按亮的「繼續招募」
def voucher(one, two, three):
    out = []
    for x, name, state in ((570, "近衛招募券", one), (960, "輔助招募券", two), (1350, "醫療招募券", three)):
        out.append(it(name, x, 513))
        if state:
            out.append({**it("繼續招募" if state == "go" else "招募", x, 797), "grey": state == "grey"})
    return out


class Page(Win):
    def capture(self):
        return Big(self.screens[self.now])


spot = lambda x: ("pos", round(x / 1919, 3), round(797 / 1079, 3))
w = Page({"v": voucher("grey", "go", "grey"), "n": END}, lambda n, d: "n" if d == spot(960) else n, "v")
a = agent(w, [])
assert "充值" in a.run() and w.did == [spot(960)] and "辅助" in a.voucher, w.did
# 都亮時先用能招到電弧的輔助券
w = Page({"v": voucher("on", "on", "on"), "n": END}, lambda n, d: "n", "v")
agent(w, []).run()
assert w.did == [spot(960)], w.did

# 灰暗會標示給模型、排在後面；試過幾次都沒用就學會不再點
f = b.Formulas()
grey = {"g": [{**it("灰按鈕甲", 1, 1), "grey": 1}, it("亮按鈕", 2, 2), it("說明文字", 3, 3)], "n": END}
w = Win(grey, lambda n, d: "n" if d == "亮按鈕" else n, "g")
a = agent(w, [("click", "灰按鈕甲（灰暗）"), ("click", "亮按鈕")], formulas=f)
a.run()
first = b.json.loads(a.asked[0])["clickable"]
assert first == {"0": "亮按鈕", "1": "說明文字", "2": "灰按鈕甲（灰暗）"} and w.did == ["灰按鈕甲", "亮按鈕"], (first, w.did)
assert f.dim_record("歲的界園志異") == {"tried": 1, "worked": 0}
f.of("歲的界園志異")["dim"]["tried"] = 4
a = agent(Win(grey, lambda n, d: "n", "g"), [("click", "0")], formulas=f)
a.run()
assert "灰按鈕甲（灰暗）" not in b.json.loads(a.asked[0])["clickable"].values()

# 評價是參考意見：不會變成固定動作，也不會禁止動作
Q = {"q": [it("選項甲"), it("選項乙", 2, 2), it("說明", 3, 3)], "n": END}


def once(f, pick):
    w = Win(Q, lambda n, d: "n", "q")
    a = agent(w, [("click", pick)], formulas=f)
    a.run()
    return w, a


f = b.Formulas()
w, a = once(f, "選項甲")
assert a.vote(False) == "r"
a.count_votes()
w, a = once(f, "選項甲")
asked = b.json.loads(a.asked[0])
assert "選項甲" in asked["clickable"].values() and w.did == ["選項甲"], "a single dislike must not ban the action"
assert len(asked["player_votes"]) == 1 and asked["player_votes"][0].startswith("不認同（1 次）") and "想法：r" in asked["player_votes"][0]
# 按錯了：再按一次正讚就抵銷
a.vote(True)
a.count_votes()
assert f.vote_score("歲的界園志異", a.sig, {"text": "选项甲"}) == 0 and f.advice("歲的界園志異", "ui", a.sig) == []

# 正讚不會產生公式，DeepSeek 仍然自己想
f = b.Formulas()
w, a = once(f, "選項乙")
before = b.json.dumps(f.of("歲的界園志異")["steps"])
for _ in range(3):
    a.vote(True)
a.count_votes()
assert b.json.dumps(f.of("歲的界園志異")["steps"]) == before
w, a = once(f, "選項甲")
assert len(a.asked) == 1 and w.did == ["選項甲"] and "認同（3 次）" in b.json.loads(a.asked[0])["player_votes"][0]
assert agent(w, []).vote(True) == ""

# 學過的公式被倒讚：不照公式，改成重新想；評價抵銷後又恢復
f = b.Formulas()
f.learn("歲的界園志異", "watch", b.signature(Q["q"]), "", {"text": "选项甲"})
w, a = once(f, "選項乙")
assert w.did == ["選項甲"] and not a.asked
a.vote(False)
a.count_votes()
w, a = once(f, "選項乙")
assert w.did == ["選項乙"] and len(a.asked) == 1

# 還在想的時候就能評價：倒讚會停下來重新想一次
f = b.Formulas()
w = Win(Q, lambda n, d: "n", "q")
a = agent(w, [], formulas=f)
rounds = []


def musing(model, system, user, schema, live=None):
    rounds.append(user)
    live("先點選項甲")
    if len(rounds) == 1:
        a.vote(False)
        live("先點選項甲看看")
    return {"reason": "改點乙", "action": "click", "target": "選項乙"}


a.ask = musing
a.run()
assert len(rounds) == 2 and w.did == ["選項乙"] and "先點選項甲" in rounds[1], w.did

# 部署位置的評價只影響優先順序：倒讚一次換相近的格子，沒有別的選擇時仍會使用
near = {"blue": [.2, .5], "red": [.8, .5], "votes": [{"to": [.25, .5], "score": -1}]}
pick = b.Agent.choose_spot
assert pick([[.25, .5], [.2, .6]], "door", near, []) == [.2, .6]
assert pick([[.25, .5], [.6, .4]], "door", near, []) == [.25, .5]
near["votes"][0]["score"] = 0
assert pick([[.25, .5], [.2, .6]], "door", near, []) == [.25, .5]
# 作戰中的評價會提供給下一次部署思考
blank = b.base64.b64encode(bytes(2304)).decode()
f.judge("歲的界園志異", {"kind": "battle", "sig": [], "do": None, "map": blank, "spot": [.25, .5],
                       "did": "部署到藍門前", "why": "先守住門"}, True)
told = []
w, a, _ = battle(lambda m, s, u, c, live=None: told.append(b.json.loads(u)) or {"reason": "r", "slot": 0, "zone": "door"})
a.formulas = f
a.fight(a.look())
assert told[0]["player_votes"] == ["認同（1 次）｜想法：先守住門｜做法：部署到藍門前"], told[0]

# 1.4.0 的絕對評價會改回參考意見
sig = b.signature(Q["q"])
old = {"歲的界園志異": {"battles": [], "avoid": [{"map": blank, "to": [.3, .3]}],
       "steps": [{"mode": "watch", "sig": sig, "last": "", "do": {"text": "选项甲"}, "ok": 3, "bad": 0},
                 {"mode": "auto", "sig": sig, "last": "", "do": {"text": "选项乙"}, "ok": 2, "bad": 4}],
       "votes": [{"sig": sig, "do": {"text": "选项甲"}, "good": True, "did": "點擊「選項甲」"},
                 {"sig": sig, "do": {"text": "选项乙"}, "good": False, "did": "點擊「選項乙」"}]}}
f = b.Formulas(old)
d = f.of("歲的界園志異")
assert [(s["do"]["text"], s["bad"]) for s in d["steps"]] == [("选项乙", 0)] and "avoid" not in d and d["spots"][0]["score"] == -1
assert [(v["up"], v["down"]) for v in d["votes"]] == [(1, 0), (0, 1)] and len(f.advice("歲的界園志異", "ui", sig)) == 2

# 看到的畫面：灰暗判斷與預覽圖
im = P.new("RGB", (1920, 1080), (20, 60, 55))
d = ImageDraw.Draw(im)
d.rectangle((540, 790, 600, 805), fill=(165, 165, 165))
d.rectangle((930, 790, 990, 805), fill=(255, 255, 255))
two = [dict(text="招募", x=570, y=797, w=64, h=30), dict(text="招募", x=960, y=797, w=64, h=30), dict(text="無框", x=5, y=5)]
assert vision.dim_flags(im, two) == [True, False, False]
assert b.base64.b64decode(vision.preview(im, two, [.5, .5]))[1:4] == b"PNG"

# 招募其他角色：標出練度，不選沒練過的；模型太慢就選練度最高的
ranks = {"海霓": (0, 5, 1), "鈴蘭": (1, 6, 80), "但書": (0, 5, 1), "深海色": (0, 4, 1), "某六星": (2, 6, 90), "波登可": (1, 4, 10)}
others = [i for i in screen(False) if i["text"] not in ("電弧",)]
for x, y, cost, name in ((1405, 606, 0, "波登可"),):
    others += [it("招募", x, y), it(str(cost), x + 22, y + 31), it(name, x - 10, y + 68)]
where = {(c["tag"][0], c["tag"][1]): c["text"] for c in b.recruit_cards(others, Big.size)}


def hire(ask):
    w = Recruit({"r": others, "p": screen(True), "n": END}, lambda n, d: "n" if d == "確認招募" and n == "p" else "p" if n == "r" else n, "r")
    a = agent(w, [], rank=lambda im, x, y: ranks[where[(x, y)]][:2],
              levels=lambda im, spots, read: [ranks[where[tuple(s)]][2] for s in spots])
    a.ask, a.said = ask, []
    a.say = a.said.append
    assert "充值" in a.run()
    return w, a


told = []
w, a = hire(lambda m, s, u, c, live=None: told.append((b.json.loads(u), live.limit)) or {"reason": "練度夠又免費", "choice": 1})
assert told[0][0]["cards"] == {"0": "鈴蘭（招募，精英 1，等級 80，6 星，希望 6）", "1": "波登可（招募，精英 1，等級 10，4 星，希望 0）"}, told
assert told[0][1] == 25 and w.did == ["波登可", "確認招募"], w.did


def slow(*x):
    raise b.TooSlow("想太久")


w, a = hire(slow)
assert w.did == ["鈴蘭", "確認招募"] and any("想太久" in t for t in a.said), w.did
w, a = hire(lambda *x: {"reason": "r", "choice": 99})
assert w.did == ["鈴蘭", "確認招募"]

# 一般畫面想太久也不會無限等
a = agent(Win(Q, lambda n, d: n, "q"), [])
a.ask = slow
assert "想太久" in a.run()

# 精英化與星級的辨識
from PIL import Image as P, ImageDraw
import vision
for solid, color, want in ((0, (151, 37, 39), (0, 6)), (4, (194, 172, 133), (1, 5)), (9, (114, 73, 96), (2, 4)), (0, (60, 90, 120), (0, 3))):
    im = P.new("RGB", (1919, 1079), (49, 49, 49))
    d = ImageDraw.Draw(im)
    d.rectangle((800, 175, 990, 215), fill=color)
    if solid:
        d.rectangle((634, 222, 659, 222 + solid - 1), fill=(255, 255, 255))
    assert vision.card_rank(im, 878, 236) == want, (vision.card_rank(im, 878, 236), want)
got = vision.card_levels(im, [(878, 236), (1405, 236), (878, 421)], lambda s: [it("70", 60 + 70, 100), it("LV1", 260 + 130, 100)])
assert got == [70, 1, None], got

# 待機學習：用按下瞬間的截圖，連續快速操作也每一步都學到
g = b.Formulas()
fast = [{**click(.1, .1, time.time()), "shot": Img(S["a"])}, {**click(.005, .005, time.time()), "shot": Img(S["b"])}]
shown = []
w = WatchWin(None, None, 0)
w.screens_list, w.stop = [S["a"], [it("地图"), it("洪陆楼", 9, 9)], [it("地图"), it("洪陆楼", 9, 9)]], threading.Event()
FakeTap.script = {2: fast}
a = agent(w, [], mode="watch", formulas=g, stop=w.stop, tap=FakeTap, show=lambda im, items, mark: shown.append(mark))
a.run()
assert [x["do"] for x in g.of(T1)["steps"]] == [{"text": "开始探索"}, {"text": "出发"}], g.of(T1)["steps"]
assert [.1, .1] in shown, "preview did not follow the player"

# 模型還在想時玩家動了：立刻中斷，不等模型
hold = socket_server = __import__("socket").create_server(("127.0.0.1", 0))
b.OLLAMA = hold.getsockname()


def watching(text):
    pass


watching.busy = lambda: True
t0 = time.time()
try:
    b.ask_ollama("m", "s", "u", {}, watching)
    raise AssertionError("kept thinking")
except b.UserBusy:
    assert time.time() - t0 < 2
watching.busy, watching.limit = None, 0.3
try:
    b.ask_ollama("m", "s", "u", {}, watching)
    raise AssertionError("no limit")
except b.TooSlow:
    pass

# 持續思考：遇到困難不會自己停，只有玩家停止或時間到才停
for trouble in ("quiet", "confused", "payment", "error"):
    halt = threading.Event()
    n = {"asks": 0}

    def stubborn(model, system, user, schema, live=None):
        n["asks"] += 1
        if n["asks"] > 60:
            halt.set()
        if trouble == "error" and n["asks"] % 7 == 3:
            raise RuntimeError("boom")
        return {"reason": "r", "action": "handback" if trouble == "confused" else "click", "target": "0"}
    after_pay = lambda n_, d: ("pay" if trouble == "payment" and d == "選項甲" else "q")
    w = Win({"q": Q["q"], "pay": [it("充值")]}, after_pay, "q")
    a = agent(w, [], stop=halt, rescue=8)
    a.ask, a.tireless = stubborn, True
    assert a.run() == "玩家停止" and n["asks"] > 60, (trouble, n)
    if trouble == "payment":
        assert 0x1B in w.did and "充值" not in w.did  # 只關掉，不點付款畫面
assert "handback" not in b.SYSTEM and "handback" not in str(b.ACTION_SCHEMA)
a = agent(Win(Q, lambda n, d: n, "q"), __import__("itertools").repeat(("click", "0")), rescue=8)
a.tireless, a.deadline = True, time.time() + 0.3
a.delay = 0
assert "最高思考時間" in a.run()
# V 是放棄行動，不讓模型按
a = agent(Win(Q, lambda n, d: n, "q"), [("key", "V")] * 14)
a.run()
assert 0x56 not in a.win.did


# 開技能：點選幹員 → 出現撤退與技能 → 按 E；還沒充好就取消選取，晚點再試
class Stage(Win):
    menu, charged = False, True

    def capture(self):
        return Img([it("剩餘可放置角色0", 900, 850)] + ([it("撤退", 400, 300), it("攻擊", 50, 400)] if self.menu else []))

    def click_at(self, x, y):
        self.did.append((x, y))
        self.menu = abs(x - .3) < .01 and abs(y - .54) < .01

    def press(self, vk):
        self.did.append(vk)
        if vk == 0x45 and self.charged:
            self.menu = False


b.SKILL_WAIT = 0
w = Stage(None, None, 0)
a = agent(w, [])
unit = {"zone": "door", "to": [.3, .5], "since": 0}  # 鏡頭移回後，實際位置在下方一點
assert a.use_skills([unit]) == [[.3, .54]] and w.did == [(.3, .5), (.3, .5), (.3, .54), 0x45], w.did
assert a.use_skills([unit]) == []  # 剛開過，不會一直點
w.did, w.charged, unit["next"] = [], False, 0
assert a.use_skills([unit], True) == [] and w.did == [(.3, .54), 0x45, (.5, .2)], w.did  # 直接點對位置；沒充好就取消
w.did, a.shift = [], [0, 0]
ghost = {"zone": "rear", "to": [.8, .2], "since": 0}
assert a.use_skills([ghost]) == [] and ghost["next"] > time.time() + 15 and 0x45 not in w.did  # 點不到人就不按 E


# 整場戰鬥：部署完之後會開技能，並記進公式
class Whole(Field):
    menu = False

    def capture(self):
        im = super().capture()
        if self.menu:
            im.items.append(it("撤退", 400, 300))
        return im

    def click_at(self, x, y):
        self.did.append(("tap", x, y))
        self.menu = True

    def press(self, vk):
        super().press(vk)
        if vk == 0x45:
            self.menu = False


f = b.Formulas()
w = Whole(None, None, 0)
w.walls, w.end = [], 0
a = agent(w, [], formulas=f, doors=lambda im: dict(DOORS), tiles=lambda im, before=None: GREEN, motion=lambda *x: 0)
a.moving, a.thumb = lambda x, y: not w.paused, lambda im: blank
a.ask = lambda *x: {"reason": "r", "slot": 0, "zone": "door"}
a.fight(a.look())
assert 0x45 in w.did, w.did
saved = f.of(T1)["battles"][0]["events"]
assert any("skill" in e for e in saved), saved
b.SKILL_WAIT = 8.0

# 可部署的地板：半透明綠色、草地地圖、還沒變綠時會等
ground = P.new("RGB", (1920, 1080), (120, 118, 112))
g1 = ground.copy()
d = ImageDraw.Draw(g1)
d.rectangle((500, 450, 610, 560), fill=(104, 136, 108))  # 很淡的綠
d.rectangle((900, 300, 1010, 410), fill=(104, 136, 108))
assert len(vision.green_tiles(g1, ground)) == 2, vision.green_tiles(g1, ground)
assert vision.green_tiles(ground, ground) == []
grass = P.new("RGB", (1920, 1080), (80, 125, 70))
g2 = grass.copy()
ImageDraw.Draw(g2).rectangle((500, 450, 610, 560), fill=(60, 200, 80))
assert len(vision.green_tiles(g2, grass)) == 1 and vision.green_tiles(grass, grass) == []


class Late2(Field):
    def deploy(self, card, pick):
        self.tries = [pick(self.capture(), None, False), pick(self.capture(), None, True)]


w = Late2(None, None, 0)
w.walls, w.end, seen = [], 0, iter([[], GREEN])
a = agent(w, [], doors=lambda im: dict(DOORS), tiles=lambda im, before=None: next(seen))
a.look()
a.green_seen, a.no_green = False, 0
a.put_down({"x": .5}, "door", dict(DOORS), [], [], [], None, "")
assert w.tries[0] == "wait" and w.tries[1][0] == [.25, .5], w.tries

# 只讀有變化的地方：沒變不重讀，變了只讀那一塊，結果和整張重讀相同
import eyes


def words(image):
    """假的文字辨識：白色方塊就是文字，內容是它的寬度。"""
    import cv2
    import numpy as np
    sizes.append(image.size)
    count, _, stats, centers = cv2.connectedComponentsWithStats((np.asarray(image.convert("L")) > 200).astype("uint8"))
    return [{"text": f"字{int(s[2])}", "x": s[0] + s[2] / 2, "y": s[1] + s[3] / 2, "w": int(s[2]), "h": int(s[3])}
            for s in stats[1:]]


def board_of(*boxes):
    im = P.new("RGB", (1920, 1080), (40, 50, 60))
    for box in boxes:
        ImageDraw.Draw(im).rectangle(box, fill="white")
    return im


plain_list = lambda items: sorted((i["text"], round(i["x"]), round(i["y"])) for i in items)
sizes = []
e = eyes.Eyes(words)
one = board_of((100, 100, 220, 130), (900, 500, 1000, 530), (1500, 900, 1640, 930))
two_ = board_of((100, 100, 220, 130), (900, 500, 1060, 530), (1500, 900, 1640, 930))
e.scan(one)
assert sizes == [(1920, 1080)] and plain_list(e.scan(one.copy())) == plain_list(words(one)) and len(sizes) == 2
sizes.clear()
got = e.scan(two_)
assert len(sizes) == 1 and sizes[0][0] < 400 and sizes[0][1] < 200, sizes  # 只讀一小塊
assert plain_list(got) == plain_list(words(two_)), got
gone = e.scan(board_of((100, 100, 220, 130)))  # 消失的文字要移除
assert [i["text"] for i in gone] == ["字121"], gone
sizes.clear()
e.scan(one, full=True)
assert sizes == [(1920, 1080)]
e.full_at = 0  # 久了會自動重讀整張
sizes.clear()
e.scan(one)
assert sizes == [(1920, 1080)]
sizes.clear()
hud = e.scan(one, hud=True)
assert len(sizes) == 2 and all(s[1] < 500 for s in sizes) and len(hud) == 2, (sizes, hud)  # 不讀中間的戰場
# 背景每秒 5 次
halt, shots = threading.Event(), []
threading.Timer(1.05, halt.set).start()
eyes.Eyes(words, 5).watch(lambda: shots.append(1) or one, halt)
assert 4 <= len(shots) <= 7, len(shots)

# 思考時畫面變了：停下來重新看，不照舊畫面行動
bright = b.base64.b64encode(bytes([200] * 2304)).decode()
dark = b.base64.b64encode(bytes(2304)).decode()
frames = iter(Img([]) for _ in range(999))
a = agent(Win(Q, lambda n, d: "n", "q"), [], peek=lambda: next(frames))
first = {"n": 0}


def distracted(model, system, user, schema, live=None):
    first["n"] += 1
    if first["n"] == 1:
        assert any(live.changed() for _ in range(8))
        raise b.ScreenChanged("變了")
    return {"reason": "r", "action": "click", "target": "選項乙"}


a.ask = distracted
a.thumb = lambda im: bright if not im.items else dark
a.run()
assert first["n"] == 2 and a.win.did == ["選項乙"], (first, a.win.did)

# 顏色與類別：按鈕有說明、數字與長句不當選項
def sort(im, items):
    for i in items:
        i.update(TAGS.get(i["text"], {}))
    return items


TAGS = {"確認": {"kind": "button", "color": "藍色", "where": "右下"}, "8": {"kind": "info", "color": "黑色", "where": "中上"},
        "這是一段很長很長的劇情說明文字不能點": {"kind": "text", "color": "白色", "where": "左上"},
        "標題": {"kind": "text", "color": "灰色", "where": "中上"}}
tagged = {"q": [it("標題", 5, 5), it("8", 6, 6), it("這是一段很長很長的劇情說明文字不能點", 7, 7), it("確認", 8, 8)], "n": END}
f = b.Formulas()
a = agent(Win(tagged, lambda n, d: "n" if d == "確認" else n, "q"), [("click", "確認（藍色按鈕，右下）")], sort=sort, formulas=f)
a.run()
ask = b.json.loads(a.asked[0])
assert ask["clickable"] == {"0": "確認（藍色按鈕，右下）", "1": "標題（灰色文字，中上）"}, ask["clickable"]
assert ask["info"] == ["8"] and ask["notes"] == ["這是一段很長很長的劇情說明文字不能點"] and a.win.did == ["確認"]
# 從點擊結果修正：標題點了有反應就視為按鈕
f.touch(T1, "标题", True)
a = agent(Win(tagged, lambda n, d: "n", "q"), [("click", "0")], sort=sort, formulas=f)
a.run()
assert "標題（灰色按鈕，中上）" in b.json.loads(a.asked[0])["clickable"].values()

# 真正的分類器
im = P.new("RGB", (1920, 1080), (200, 200, 200))
d = ImageDraw.Draw(im)
d.rectangle((1600, 980, 1890, 1060), fill=(0, 114, 170))
d.rectangle((1690, 1005, 1800, 1035), fill="white")
d.rectangle((300, 300, 420, 326), fill=(90, 90, 90))
got = vision.classify(im, [dict(text="確認招募", x=1745, y=1020, w=112, h=32), dict(text="說明", x=360, y=313, w=122, h=28),
                           dict(text="3/6", x=360, y=313, w=122, h=28)])
assert [(g["kind"], g["color"], g["where"]) for g in got][0] == ("button", "藍色", "右下") and got[1]["kind"] == "text" \
    and got[2]["kind"] == "info", got

# 記憶長度：太長時先縮減較不重要的資料，選項一定保留
big = {"lessons": ["經驗" * 50] * 20, "clickable": {"0": "確認"}, "recent": list(range(50))}
short = b.fit(big, 300, ("lessons", "recent"))
assert b.tokens(short) <= 300 and "確認" in short
a = agent(Win(Q, lambda n, d: "n", "q"), [("click", "0")])
a.lessons = ["很長的經驗" * 40] * 20
a.run()
assert b.tokens(a.asked[0]) + b.tokens(b.SYSTEM) < 4096 - 600 and "選項甲" in a.asked[0]

# 清除暫存：只刪暫存，設定、學習內容和備份都保留
import os
import cache
box = Path(tempfile.mkdtemp())
for folder in ("battle", "update", "backup"):
    (box / folder).mkdir()
for name in ("config.json", "formulas.json", "plays.json", "lessons.json", "backup/formulas.json"):
    (box / name).write_text("{}")
(box / "update/Fatfish-Setup.exe").write_bytes(b"x" * 1000)
for i in range(45):
    (box / f"battle/{i:02}.jpg").write_bytes(b"x")
os.utime(box / "battle/44.jpg", (1, 1))
(box / "runs.jsonl").write_text(("y" * 999 + "\n") * 3500)
count, freed = cache.clean(box)
assert len(list((box / "battle").glob("*"))) == 40 and not (box / "battle/44.jpg").exists() and freed > 2_000_000
assert not (box / "update/Fatfish-Setup.exe").exists() and 0 < (box / "runs.jsonl").stat().st_size <= 1_000_000
cache.clean(box, True)
assert sorted(str(x.relative_to(box)) for x in box.rglob("*") if x.is_file()) == sorted(
    ["config.json", "formulas.json", "plays.json", "lessons.json", str(Path("backup/formulas.json"))])

# 初始招募完成：不再點電弧，改點右側入口
done_page = [it("目標生命值", 290, 28), it("初始招募", 1003, 48), it("OPERATOR", 348, 281), it("OPERATOR", 738, 281),
             it("OPERATOR", 1128, 281), it("阿米婭", 376, 722), it("電弧", 748, 722), it("桑葚", 1138, 722), it("TICKET", 1776, 733)]
enter = ("pos", .924, .46)
w = Page({"d": done_page, "n": END}, lambda n, d: "n" if d == enter else n, "d")
assert "充值" in agent(w, []).run() and w.did == [enter], w.did
assert not b.Agent.recruit_done(voucher("grey", "go", None) + [it("OPERATOR", 1, 1)])  # 還有券就不進入

# 出戰前：看演示地圖 → 點空白處退出 → 出發 → 依地圖選技能 → 開始行動
front = [it("目標生命值", 290, 28), it("作戰", 1521, 299), it("正經生意", 1576, 339), it("場地中有阻擋敵人的城防路障", 1458, 473),
         it("敵方情報", 1361, 553), it("地圖", 1534, 552), it("編隊", 1677, 1048)]
pair = [it("快捷編隊", 1550, 52), it("編隊上限", 196, 1032), it("開始行動", 1612, 1012), it("電弧", 471, 346), it("桑葚", 471, 679)]


class Camp(Win):
    skill = 1

    def capture(self):
        im = Big(self.screens[self.now])
        im.name = self.now
        return im

    def act(self, what):
        if self.now == "team" and what == ("pos", .2, .27):
            self.skill = 2
            self.did.append("skill2")
            return
        super().act(what)


spots_ = {("front", ("pos", round(1534 / 1919 + .03, 3), round(552 / 1079 + .045, 3))): "map", ("map", ("pos", .5, .04)): "front",
          ("front", ("pos", .912, .8)): "team", ("team", ("pos", .86, .94)): "n"}


def camp(ask):
    w = Camp({"front": front, "map": [it("演示", 900, 500)], "team": pair, "n": END},
             lambda n, d: spots_.get((n, d), n), "front")

    def slots(im, left, y):
        if y == 346:
            return [{"n": 1, "pos": [.1, .27], "on": w.skill == 1}, {"n": 2, "pos": [.2, .27], "on": w.skill == 2}]
        return [{"n": 1, "pos": [.1, .6], "on": True}] if y == 679 else []
    a = agent(w, [], slots=slots, doors=lambda im: {"blue": [.2, .5], "red": [.9, .5]})
    a.thumb = lambda im: bright if getattr(im, "name", "") == "map" else dark
    a.ask, a.said = ask, []
    a.say = a.said.append
    assert "充值" in a.run(), (w.did, a.said)
    return w, a


told = []
w, a = camp(lambda m, s, u, c, live=None: told.append(b.json.loads(u)) or {"reason": "直線路線適合子彈", "skills": [2]})
assert [d for d in w.did if d != "skill2"] == [k[1] for k in spots_], w.did
assert w.did.index("skill2") == 3, w.did  # 先看地圖、出發，選好技能才開始行動
assert told[0]["map"]["紅門到藍門"] == "很遠" and told[0]["map"]["藍門"] == "左側" and "城防路障" in str(told[0]["map"]["notes"])
assert told[0]["team"] == [{"name": "電弧", "can_use": [1, 2], "now": 1, "usual": 2, "facts": told[0]["team"][0]["facts"]}]
assert ["技能", "电弧2技能"] in a.route
w, a = camp(lambda *x: {"reason": "需要擋人", "skills": [1]})  # DeepSeek 可以依地圖改選
assert "skill2" not in w.did


def broken(*x):
    raise b.ModelTrouble("電腦記憶體不足（500：x）")


w, a = camp(broken)  # 模型出錯時用平常的 2 技能，不會卡住
assert "skill2" in w.did

# 技能圖示的辨識：1 可用未選、2 選中、3 上鎖
im = P.new("RGB", (1920, 1079), (200, 200, 200))
d = ImageDraw.Draw(im)
for k in range(3):
    cx, cy = 430 + 77 * k, 292
    d.rectangle((cx - 40, cy - 45, cx - 24, cy - 26), fill=(30, 30, 30))
    if k < 2:
        d.rectangle((cx - 34, cy - 38, cx - 31, cy - 30), fill="white")
    if k == 1:
        d.rectangle((cx - 35, cy + 32, cx + 35, cy + 37), fill="white")
got = vision.skill_slots(im, 449, 346)
assert [(s["n"], s["on"]) for s in got] == [(1, False), (2, True)], got

# Ollama 500：讀出真正原因、先重試、再釋放並減輕負擔；只有模型不支援 think 時才拿掉它
import http.server
hits = []


class Sick(http.server.BaseHTTPRequestHandler):
    plan = []

    def do_POST(self):
        body = b.json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        hits.append((self.path, body))
        code, text = Sick.plan.pop(0) if self.path == "/api/chat" else (200, "{}")
        self.send_response(code)
        self.end_headers()
        self.wfile.write(text.encode() + b"\n")

    def log_message(self, *args):
        pass


sick = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Sick)
threading.Thread(target=sick.serve_forever, daemon=True).start()
b.OLLAMA = sick.server_address
ram = (500, '{"error":"model requires more system memory (9.5 GiB) than is available (3.1 GiB)"}')
fine = (200, '{"message":{"content":"{\\"reason\\":\\"好\\"}"}}')


def attempt():
    try:
        return b.ask_ollama("m", "s", "u", {})
    except b.ModelTrouble as e:
        return str(e)


Sick.plan = [ram, ram, fine]
one_, two_, three_ = attempt(), attempt(), attempt()
assert "RAM" in one_ and "9.5 GiB" in one_ and "重試" in one_, one_
assert "3072" in two_ and ("/api/generate", {"model": "m", "keep_alive": 0}) in hits, two_
assert three_ == {"reason": "好"} and [h[1]["options"]["num_ctx"] for h in hits if h[0] == "/api/chat"] == [4096, 4096, 3072]
assert all("think" in h[1] for h in hits if h[0] == "/api/chat")
Sick.plan = [(500, '{"error":"llama runner process has terminated: CUDA error: out of memory"}')] * 2 + [fine]
assert "顯示卡" in attempt() and "24 層" in attempt() and attempt() and hits[-1][1]["options"]["num_gpu"] == 24
Sick.plan = [(400, '{"error":"\\"m\\" does not support thinking"}'), fine]
assert attempt() == {"reason": "好"} and "think" not in hits[-1][1]
assert agent(Win(Q, None, "q"), []).ctx == 3072  # 題目也跟著縮短
b.Relief.ctx = b.Relief.layers = None
b.Relief.fails = 0
# 快捷鍵：重複時說明被誰使用
import hotkeys as hk
used = dict(hk.NORMAL)
assert hk.problem("hotkey", ord("K"), used) == "K 已被「正讚」使用"
assert hk.problem("like", ord("P"), used) == "P 已被「開始／停止」使用"
assert hk.problem("like", ord("E"), used) == "E 已被「遊戲的開技能」使用"
assert hk.problem("like", 0x20, used) == "空白鍵 已被「遊戲的暫停」使用"
assert hk.problem("like", ord("K"), used) == hk.problem("like", 0x78, used) == ""  # 原本的鍵、F9
assert "英文字母" in hk.problem("like", 0xBA, used)
assert set(hk.HOTKEYS.values()) <= set(hk.WATCHED) and set(b.KEYS.values()) <= set(hk.WATCHED)

# 分隊與組合一頁放不下（玩家截圖）：往右翻到底，知道全部有哪些；指定的會翻出來選
import picks


def card(text, x):
    return {"text": text, "x": x, "y": 728, "w": 34 * len(text), "h": 34}


class Shelf(Win):
    """用玩家截圖的位置排出三頁分隊、兩頁組合；拖曳換頁，點了卡片就到下一關。"""
    decks = {
        "分隊": [[card("指揮分隊", 229), card("特勤分隊", 612), card("後勤分隊", 995), card("突擊戰術分隊", 1379), card("遠程戰術分隊", 1763)],
               [card("分隊", 27), card("破壞戰術分隊", 332), card("高台突破分隊", 716), card("地面突破分隊", 1099), card("高規格分隊", 1482), card("遊客分隊", 1865)],
               [card("客分隊", 42), card("司歲台分隊", 397), card("天師府分隊", 780), card("花團錦簇分隊", 1164), card("棋行險著分隊", 1547), card("歲影回", 1872)],
               [card("棋行險著分隊", 1100), card("歲影回音分隊", 1500)]],
        "組合": [[card("先手必勝", 179), card("穩紮穩打", 562), card("取長補短", 946), card("靈活部署", 1329), card("堅不可摧", 1713)],
               [card("靈活部署", 900), card("堅不可摧", 1300), card("隨心所欲", 1690)]]}

    def __init__(self):
        super().__init__(None, None, "分隊")
        self.page, self.took, self.turns = 0, [], 0

    def capture(self):
        if self.now == "end":
            im = Big([it("充值")])
        else:
            title = "選擇分隊" if self.now == "分隊" else "選擇招募組合"
            im = Big([it(title, 1000, 45), it("目標生命值", 290, 26)] + [dict(c) for c in self.decks[self.now][self.page]])
        im.name = f"{self.now}{self.page}"
        return im

    def drag(self, a, c, d):
        self.turns += 1
        way = 1 if a[0] > c[0] else -1
        self.page = max(0, min(len(self.decks[self.now]) - 1, self.page + way))

    def act(self, what):
        self.took.append(what)
        if self.now == "分隊":
            self.now, self.page = "組合", 0
        else:
            self.now = "end"


def pick_run(theme="歲的界園志異", plays=None, **wish):
    w = Shelf()
    a = agent(w, [])
    a.plays = plays or b.Plays()
    a.cfg["picks"], a.theme, a.said = {theme: wish}, theme, []
    a.say = a.said.append
    assert "充值" in a.run(), (w.took, a.said)
    return w, a


w, a = pick_run(squad="天師府分隊", combo="隨心所欲")
assert w.took == ["天師府分隊", "隨心所欲"], (w.took, a.said)
w, a = pick_run(squad="商賈分隊", combo="取長補短")  # 指定的還沒解鎖：說明後改用其他的
assert any("商賈分隊" in t and "解鎖" in t for t in a.said) and w.took[1] == "取長補短", (w.took, a.said)
shelf = b.Plays()
w, a = pick_run(plays=shelf)  # 沒指定：先看過全部，界園優先有輔助券的組合
known = shelf.data["cards"]["歲的界園志異"]
assert len(known["分隊"]) == 14 and "岁影回音分队" in known["分隊"] and "客分队" not in known["分隊"], known
assert len(known["組合"]) == 6 and w.took[1] in ("取長補短", "靈活部署") or w.took[0] == "特勤分隊", w.took
turns = w.turns
shelf.of("歲的界園志異", "auto")["runs"] = 1
w, a = pick_run(plays=shelf, squad="指揮分隊", star=False)  # 名單記得了，不必每次重翻
assert w.took[0] == "指揮分隊" and w.turns < turns and a.star is None and a.facts == ""
w, a = pick_run("沉淪者的黑流樹海", squad="指揮分隊")
assert w.took[1] in ("穩紮穩打", "堅不可摧") and "機械師" in a.facts, w.took  # 黑流樹海優先重裝券
sets = {t: {b.simple(x) for x in s} for t, s in picks.SQUADS.items()}
assert {"天师府分队", "堡垒战术分队", "商贾分队", "棋行险着分队"} <= sets["歲的界園志異"] and "多边贸易分队" in sets["沉淪者的黑流樹海"]
assert set(picks.SQUADS) == set(picks.STARS) | set(b.THEMES) == set(b.THEMES)

# 難度：上下捲動的數字盤，越上面越難；要轉到指定的再按選擇
class Dial(Win):
    def __init__(self, cur=3, top=9, show=True, flaky=False, jump=5):
        super().__init__(None, None, "home")
        self.cur, self.top, self.show, self.flaky, self.jump, self.took, self.opened, self.reads = cur, top, show, flaky, jump, None, 0, 0

    def capture(self):
        self.reads += 1
        if self.now == "home":
            items = [it("開始探索", 1700, 900)] + ([it("請君入園", 1600, 700)] if self.show else [])
        elif self.now == "dial":
            items = [it("DIFFICULTY", 700, 400), it("請君入園", 1200, 200), it("選擇", 1750, 950), it("目標生命上限 -2", 1300, 500)]
            for n in range(max(0, self.cur - 2), min(self.top, self.cur + 2) + 1):
                big = n == self.cur
                if self.flaky and big and self.reads % 3 == 0:
                    continue  # 轉動中讀不到大數字
                items.append({"text": str(n), "x": 770, "y": 570 - (n - self.cur) * 190, "w": 60, "h": 120 if big else 60})
        else:
            items = [it("充值")]
        im = Big(items)
        im.name = f"{self.now}{self.cur}"
        return im

    def act(self, what):
        self.did.append(what)
        if self.now == "home":
            self.now = "dial" if what == "請君入園" or not self.show else "end"
            self.opened += self.now == "dial"
        elif what == "選擇":
            self.took, self.now = self.cur, "end"
        elif what.isdigit():
            self.cur = int(what)

    def drag(self, a, c, d):
        far = abs(a[1] - c[1]) > 0.3
        way = 1 if c[1] > a[1] else -1  # 往下拖，上面較難的會出現
        self.cur = max(0, min(self.top, self.cur + way * (self.jump if far else 1)))


def dial_run(mode="auto", level="", theme="歲的界園志異", **kw):
    w = Dial(**kw)
    a = agent(w, [], mode=mode)
    a.cfg["picks"], a.said = {theme: {"level": level}}, []
    a.say = a.said.append
    a.ask_step = lambda items, only=None: (_ for _ in ()).throw(AssertionError([i["text"] for i in items])) if w.now != "home" else (
        w.act("開始探索"), (None, "點擊「開始探索」", "r", "", {"text": "开始探索"}))[1]
    assert "充值" in a.run(), (w.did, a.said)
    return w, a


for kw in ({}, {"jump": 3}, {"cur": 0}, {"cur": 9}, {"flaky": True}, {"show": False}):
    for level, want in (("0", 0), ("5", 5), ("6", 6), ("9", 9), ("max", 9), ("15", 9)):
        w, a = dial_run(level=level, **kw)
        assert w.took == want, (kw, level, w.took, w.did, a.said)
        assert any("解鎖" in t for t in a.said) == (level == "15"), a.said
assert dial_run("money", "9")[0].took == 0  # 刷錢固定 N0
assert dial_run("hard")[0].took == 9 and dial_run("hard", "4")[0].took == 4
w, a = dial_run()  # 自動：不去動難度
assert w.opened == 0 and not w.did[:-1], w.did
a = agent(Dial(), [])
a.image = Big([])
assert a.dial([it("选择", 1750, 950), it("请君入园·12", 700, 500)])["cur"] == 12
assert a.dial([it("選擇分隊", 900, 50), it("3", 700, 500), it("請君入園", 5, 5)]) is None
assert picks.levels("歲的界園志異")[:3] == ["自動", "最高", "N0"] and picks.levels("歲的界園志異")[-1] == "N18" and set(picks.LEVELS) == set(b.THEMES)

# 影片學習：只接受自己的擴充功能，收到後整理成心得
import http.client
import receiver
import speech
import videos
import numpy as np
from types import SimpleNamespace
box = receiver.Receiver(__import__("pathlib").Path(__import__("tempfile").mkdtemp()), lambda: {"speech": True}, port=0)
box.start()


def send(path, data, origin=receiver.EXTENSION, host=None):
    link = http.client.HTTPConnection("127.0.0.1", box.port, timeout=5)
    body = b.json.dumps(data).encode()
    link.putrequest("POST", path, skip_host=True)
    for k, v in {"Host": host or f"127.0.0.1:{box.port}", "Origin": origin, "Content-Length": len(body)}.items():
        link.putheader(k, str(v))
    link.endheaders(body)
    r = link.getresponse()
    return r.status, b.json.loads(r.read())


U = "https://www.youtube.com/watch?v=abcdefg1234"
assert send("/status", {}) == (200, {"speech": True})
assert send("/status", {}, origin="https://evil.example")[0] == 403 and send("/status", {}, origin="null")[0] == 403
assert send("/status", {}, host="evil.example")[0] == 403
for bad in ("http://localhost/x", "https://www.youtube.com.evil.example/watch?v=abcdefg", U + "/../x", "file:///c:/x"):
    assert send("/open", {"url": bad})[0] == 400, bad
b64 = lambda raw: b.base64.b64encode(raw).decode()
code, got = send("/open", {"url": U, "title": "界園攻略", "desc": "明日方舟 集成戰略", "subs": [{"t": 3, "text": "先選指揮分隊"}]})
loud = (np.sin(np.arange(16000 * 10) * .2) * 9000).astype("<i2").tobytes()
assert send("/part", {"id": got["id"], "t": 30, "rate": .5, "pcm": b64(loud)})[0] == 200
assert send("/part", {"id": got["id"], "t": 35, "rate": .5, "pcm": b64(loud)})[0] == 200
pic = __import__("io").BytesIO()
P.new("RGB", (640, 360), "white").save(pic, "JPEG")
for t in (10, 12):
    assert send("/frame", {"id": got["id"], "t": t, "jpeg": b64(pic.getvalue())})[0] == 200
assert send("/part", {"id": "../../x", "t": 1, "rate": 1, "pcm": ""})[0] == 400
assert not box.waiting() and send("/close", {"id": got["id"]})[0] == 200 and len(box.waiting()) == 1
assert send("/open", {"url": U})[0] == 200  # 沒傳完的會在下次啟動時清掉
box.tidy()
assert len(box.waiting()) == 1
asked = []


def teach(system, user, schema):
    asked.append(b.json.loads(user))
    return {"related": True, "aim": "clear", "notes": ["指揮分隊開局，先拿輔助招募券找電弧", "一層先去商店"]}


words = iter([["選擇分隊", "指揮分隊", "12"], ["選擇分隊", "初始招募"]])
ears = SimpleNamespace(hear=lambda x: f"聽到{len(x) // 16000}秒")
v = videos.study(box.waiting()[0], lambda im: [it(t) for t in next(words)], ears, teach, 4096)
L = asked[0]["lines"]
assert L[0] == "0:03 說：先選指揮分隊" and "0:10 畫面：" in L[1] and "12" not in L[1].split("：")[1] and L[2] == "0:12 畫面：初始招募", L
assert L[3].startswith("0:30 說：聽到") and v["theme"] == "歲的界園志異" and v["aim"] == "clear" and len(v["notes"]) == 2, (L, v)
lib = []
videos.add(lib, v)
videos.add(lib, {**v, "notes": ["換成新的"]})
assert len(lib) == 1 and videos.notes_for(lib, TH, "clear") == ["換成新的"]
assert videos.notes_for(lib, TH, "money") == [] == videos.notes_for(lib, "水月與深藍之樹", "clear")  # 目標與主題都分開
other = videos.study(box.waiting()[0], lambda im: [], None, lambda *x: {"related": False, "aim": "both", "notes": ["抽獎"]}, 4096)
assert other["notes"] == []  # 無關的影片不學
long_talk = [f"{i}:00 說：" + "很長的內容" * 20 for i in range(80)]
assert all(b.tokens("".join(x)) < 2100 for x in videos.chunks(long_talk, 2000)) and sum(map(len, videos.chunks(long_talk, 2000))) == 80


def halt_now():
    raise videos.Stopped


try:
    videos.study(box.waiting()[0], lambda im: [], ears, teach, 4096, check=halt_now)
    assert False
except videos.Stopped:
    assert len(box.waiting()) == 1  # 玩家要操作時先放下，影片還在
videos.done(box.waiting()[0])
assert not box.waiting()
box.stop()
# 心得會用在選擇的時候；挑和畫面有關的
a = agent(Win(Q, None, "q"), [])
a.video_notes = ["商店先存錢", "指揮分隊開局最穩", "最新的"]
assert a.hints([it("指揮分隊"), it("其他")]) == ["指揮分隊開局最穩"] and a.hints([it("無關畫面")]) == a.video_notes[:2]
# 語音：靜音不辨識；長的會在安靜處切開
quiet = np.zeros(16000 * 30, "float32")
talk = np.sin(np.arange(16000 * 30) * .2) * 9000
talk[16000 * 12:16000 * 13] = 0
assert speech.pieces(quiet) == [] and abs(speech.pieces(talk)[1][0] / 16000 - 12.5) < .6
assert speech.fbank(talk[:16000]).shape == (98, 80) and not speech.ready("/nowhere")

# 投錢結果頁（玩家截圖）：背景會動，每次讀到的字都略有不同，只有 ✓ 能離開
tick = {"text": "✓ 確認按鈕", "x": 1595, "y": 836, "w": 70, "h": 70}


class Coin(Win):
    """words 之外，每次截圖都多讀或少讀一段字。"""
    turn = 0

    def capture(self):
        self.turn += 1
        im = Big([dict(i) for i in self.screens[self.now]])
        if self.now == "c":
            im.items = im.items + [it(["天命聽憑", "奇土覆幣"][self.turn % 2], 1738, 440)]
        im.name = self.now
        return im


def coins(words, **kw):
    w = Coin({"c": [it(t, 300 + 90 * i, 500) for i, t in enumerate(words)], "n": END},
             lambda n, d: "n" if d == ("pos", .83, .77) else n, "c")
    a = agent(w, [], ticks=lambda im: [tick] if im.name == "c" else [], **kw)
    a.ask = lambda m, s, u, c, live=None: sent.append(b.json.loads(u)) or {
        "reason": "看看", "action": "click", "target": str(next(k for k, v in sent[-1]["clickable"].items() if "✓" not in v))}
    return w, a


sent = []
real = ["衡-奇土生金", "衡-金寒水衍", "花-火灼土沃", "已投出", "投出時，立即獲得源石錠+4", "投出時，立即獲得希望+1", "下次投錢前變化為大炎通寶",
        "投出的通寶將在本層生效"]
w, a = coins(real)
assert "充值" in a.run() and w.did == [("pos", .83, .77)] and not sent, w.did  # 不必問，直接按 ✓
other = ["沒看過的標題", "說明甲乙丙", "說明丁戊己", "物品名稱一", "物品名稱二", "物品名稱三", "物品名稱四", "物品名稱五"]
w, a = coins(other)  # 沒見過的頁面：✓ 第一次就列在選項最前面；選錯了很快就會改按 ✓
assert "充值" in a.run() and len(w.did) <= 4 and "✓" in sent[0]["clickable"]["0"], (w.did, sent[:1])
assert not a.formulas.find(a.theme, a.mode, b.signature(w.screens["c"]), "", set())  # 沒用的點擊不會變成公式
# 舊版已經學壞的公式會很快失去信任
w, a = coins(other)
a.formulas.of(a.theme)["steps"].append({"mode": "auto", "sig": b.signature(w.screens["c"]), "last": "", "do": {"text": "物品名稱一"}, "ok": 9, "bad": 0})
assert "充值" in a.run() and len(w.did) <= 6, w.did
assert b.differs([it("獲得希望+1（下次")], [it("獲得希望+1(下次")]) == 0 and b.differs([it("存款餘額12")], [it("存款餘額16")]) == 2
# 第一次只給必要資料
assert not {"lessons", "recent", "tried", "method", "dim_record"} & set(sent[0]), sent[0].keys()

# ✓ 的辨識：白色圓形裡的勾；✕ 與空心圓不算
im = P.new("RGB", (1920, 1080), (120, 200, 180))
d = ImageDraw.Draw(im)
for x in (400, 800, 1200):
    d.ellipse((x - 35, 565, x + 35, 635), fill="white")
d.line([(382, 601), (395, 614), (419, 587)], fill=(239, 100, 124), width=8)
d.line([(784, 584), (816, 616)], fill=(80, 80, 80), width=8)
d.line([(816, 584), (784, 616)], fill=(80, 80, 80), width=8)
assert [round(t["x"]) for t in vision.find_ticks(im)] in ([400], [401]), vision.find_ticks(im)

# 想很久才按倒讚：意思是「想太久」，改用簡短題目直接決定，並記得下次少想
w = Win(Q, lambda n, d: n, "q")
a = agent(w, [])
a.said, a.say, sent = [], None, []
a.say = a.said.append


def dawdle(model, system, user, schema, live=None):
    sent.append((b.json.loads(user), live.limit))
    if "直接選" in sent[-1][0].get("feedback", ""):
        return {"reason": "快選", "action": "click", "target": "0"}
    assert a.vote(False) == "" and not live.hurry()  # 剛開始想，還沒有東西可以評價
    a.asking["at"] -= 25
    assert a.too_long() and a.vote(False) == "想太久"
    assert live.hurry()
    raise b.Hurry("x")


a.ask, b.Load.speed = dawdle, None  # 第一次要載入模型，給久一點
a.sig = b.signature(Q["q"])
a.image = w.capture()
a.ask_step(Q["q"])
assert len(sent) == 2 and sent[0][1] == 120 and "facts" not in sent[1][0] and len(w.did) == 1, (sent, w.did)
assert a.formulas.slow(a.theme, "ui", a.sig) == 1 and not a.formulas.of(a.theme).get("votes")  # 不算否定那個想法
assert a.asking is None and not a.too_long()
a.formulas.slow(a.theme, "ui", a.sig, 1)
sent.clear()
a.ask_step(Q["q"])  # 被嫌兩次後，一開始就用簡短題目、時間更短
assert len(sent) == 1 and sent[0][1] == 48
a.votes.append((True, {"kind": "ui", "sig": a.sig, "do": None, "did": "還在想", "why": "好", "thinking": True}))
a.count_votes()
assert a.formulas.slow(a.theme, "ui", a.sig) == 1  # 正讚會恢復一些時間


class Mute(http.server.BaseHTTPRequestHandler):  # 一個字都還沒說的模型，也要能立刻打斷
    def do_POST(self):
        time.sleep(3)

    def log_message(self, *args):
        pass


mute = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Mute)
threading.Thread(target=mute.serve_forever, daemon=True).start()
b.OLLAMA, was = mute.server_address, time.time()
talk = lambda text: None
talk.hurry = lambda: time.time() - was > .3
try:
    b.ask_ollama("m", "s", "u", {}, talk)
    assert False
except b.Hurry:
    assert time.time() - was < 1.5
b.OLLAMA, b.Load.speed = sick.server_address, None
assert update.site("1.7.3").endswith("/?from=1.7.3#changelog")

# 缺少 llama-server.exe：說明是安裝問題，不縮短記憶；等幾次仍缺少才停下
gone = (500, b.json.dumps({"error": "error starting llama-server: llama-server binary not found (checked: C:/x)"}))
Sick.plan = [gone] * 5
for _ in range(4):
    text = attempt()
    assert "安裝不完整" in text and "重新安裝" in text, text
assert b.Relief.ctx is None and b.Relief.fails == 0
try:
    attempt()
    assert False
except b.Finished as e:
    assert "llama-server.exe" in str(e)
import pathlib
import tempfile
import checks
home = pathlib.Path(tempfile.mkdtemp())
version = ['{"version":"0.40.25"}']


class Ver(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(version[0].encode())

    def log_message(self, *args):
        pass


ver = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ver)
threading.Thread(target=ver.serve_forever, daemon=True).start()
old_url, checks.TAGS_URL = checks.TAGS_URL, f"http://127.0.0.1:{ver.server_address[1]}/api/tags"
assert not checks.runner_missing(home)  # 沒裝在這裡，不亂報
(home / "ollama.exe").touch()
assert checks.runner_missing(home)
version[0] = '{"version":"0.12.3"}'
assert not checks.runner_missing(home)  # 舊版本來就沒有這個檔案
version[0] = '{"version":"0.40.25"}'
(home / "lib/ollama").mkdir(parents=True)
(home / "lib/ollama/llama-server.exe").touch()
assert not checks.runner_missing(home)
checks.TAGS_URL = old_url

# 自動：有餘力才多看、多給資料；想的時候少看
L = b.Load
L.auto, L.speed, L.free = True, None, staticmethod(lambda: 10)
assert (L.level(), L.fps(), L.share()) == (1, 4, .7)
L.speed = 5
assert (L.level(), L.fps(), L.share()) == (2, 5, 1.0)
L.thinking = True
assert L.fps() == 2
L.thinking = False
L.free = staticmethod(lambda: 1)
assert (L.level(), L.fps(), L.share()) == (0, 2, .45)
a = agent(Win(Q, None, "q"), [])
less = a.room("x")
L.auto = False
assert less < a.room("x") and L.share() == 1.0
L.speed, L.free = None, staticmethod(lambda: None)
Sick.plan = [fine]
assert attempt() == {"reason": "好"} and L.speed is not None and not L.thinking
L.speed = None
# 模型出錯時會繼續嘗試，不會停下，也不會亂按返回
halt, bad = threading.Event(), {"n": 0}


def sickly(*x):
    bad["n"] += 1
    if bad["n"] > 8:
        halt.set()
    raise b.ModelTrouble("電腦記憶體（RAM）不足（500：x）。稍等後重試")


w = Win(Q, lambda n, d: n, "q")
a = agent(w, [], stop=halt, rescue=8, back=lambda im: [.085, .043])
a.ask, a.tireless, a.said = sickly, True, []
a.say = a.said.append
assert a.run() == "玩家停止" and not w.did and any("8b" in t for t in a.said), (w.did, a.said)

# 玩家操作時待機，停手後才接手；待機時可以學習
hands = [True] * 6
w = Win(S, lambda n, d: "b", "a")
a = agent(w, [("handback", "x")], busy=lambda: bool(hands) and hands.pop())
a.choice_rule = lambda items: None
a.run()
assert not hands and w.did == [] and len(a.asked) == 1


class Late:
    n = 0

    def __call__(self):  # 想好了，正要點的時候玩家動了
        self.n += 1
        return self.n in (2, 3, 4)


w = Win({**S, "b": END}, lambda n, d: "b", "a")
a = agent(w, [("click", "0"), ("click", "0")], busy=Late())
a.run()
assert len(a.asked) == 2 and w.did == ["开始探索"], w.did

# 停止時立刻中斷還在等待的模型
import socket
srv = socket.create_server(("127.0.0.1", 0))
b.OLLAMA = srv.getsockname()
cancel = threading.Event()
threading.Timer(0.4, cancel.set).start()
t0 = time.time()
try:
    b.ask_ollama("m", "s", "u", {}, cancel=cancel)
    raise AssertionError("not cancelled")
except b.Handback as e:
    assert str(e) == "玩家停止" and time.time() - t0 < 3
print("ok")
