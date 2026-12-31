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


def agent(win, replies, mode="auto", formulas=None, stop=None, **kw):
    replies = iter(replies)
    asked = []

    def ask(model, system, user, schema, live=None):
        asked.append(user)
        r = next(replies)
        r = r() if callable(r) else r
        live and live("想")
        return dict(zip(("action", "target", "reason"), r + ("r",)))
    cfg = {"model": "m", "theme": "歲的界園志異", "mode": mode, "goal": ""}
    a = b.Agent(win, lambda i: i.items, ask, cfg, [], formulas or b.Formulas(),
                stop or threading.Event(), None, lambda t: None, delay=0,
                thumb=lambda i: "AAAA", **kw)
    a.asked = asked
    return a


assert len(b._T) == len(b._S)
assert b.simple("歲的界園 放棄探索 確認投資") == "岁的界园放弃探索确认投资", b.simple("歲的界園 放棄探索 確認投資")
for name, (word, _) in b.THEMES.items():
    assert word in b.simple(name), name
assert b.partial_reason('{"reason":"看到招募，先') == "看到招募，先"

# 基本操作、停止、封鎖
S = {"a": [it("开始探索"), it("采购中心", 500, 500), it("放弃探索", 700, 700)], "b": [it("招募干员"), it("确认招募", 5, 5)]}
w = Win(S, lambda n, d: "b" if n == "a" else "a", "a")
a = agent(w, [("click", "0"), ("handback", "x")])
assert a.run() == "x" and w.did == ["开始探索"]
assert '"clickable": {"0": "开始探索"}' in a.asked[0]
w = Win({"a": S["a"]}, lambda n, d: n, "a")
assert agent(w, [("click", "1")] * 6).run() == "連續 6 次沒有進展" and not w.did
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
a = agent(w, [("click", "1")] * 6, mode="money")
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
assert w.did == ["指挥分队", "确认", "选择助战", "更新列表", "电弧"], w.did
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
print("ok")
