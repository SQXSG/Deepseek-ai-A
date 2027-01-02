"""在 Windows 上實測：玩家示範一次 → 記住步驟與部署 → 大肥魚重做一次。"""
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
import brain  # noqa: E402
import fatfish  # noqa: E402

ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
fatfish.DATA.mkdir(parents=True)
brain.BATTLE_WORD = "DEPLOY"
brain.SELECT_WORDS = ["RETREAT"]
brain.SKILL_WAIT = 2
asked = []
slow = threading.Event()
field, plans = tmp / "field", []


class Ollama(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"models": [{"name": "deepseek-r1:14b"}]}).encode())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "lessons" in body["format"]["properties"]:
            out = {"lessons": ["看到 START 時點擊它"]}
        elif "zone" in body["format"]["properties"]:
            plans.append(field.read_text().split()[-1] if field.exists() else "none")
            time.sleep(1.5)
            out = {"reason": "GUARD FIRST", "slot": 0, "zone": "door" if len(plans) == 1 else "rear"}
        else:
            asked.append(json.loads(body["messages"][1]["content"]))
            if slow.is_set():
                time.sleep(25)  # 模型還在想，玩家就按停止
            seen = asked[-1]["clickable"]
            text = [k for k, v in seen.items() if "PICK" in v]
            icon = [k for k, v in seen.items() if "圖示" in v]
            out = {"reason": "THINKING OUT LOUD", "action": "handback", "target": "done"}
            if any("PICK" in t for t in texts(asked[-1])):
                # 和玩家回報的一樣：先一直點文字，收到提醒後才改點圖示
                out.update(action="click", target=(text or icon or ["99"])[0])
            elif not any(a.get("space") for a in asked):
                asked[-1]["space"] = True
                out.update(action="key", target="SPACE")
        self.send_response(200)
        self.end_headers()
        text = json.dumps(out)
        for i in range(0, len(text), 8):  # 模擬逐字輸出
            self.wfile.write(json.dumps({"message": {"content": text[i:i + 8]}}).encode() + b"\n")
            self.wfile.flush()
            time.sleep(0.05)

    def log_message(self, *args):
        pass


def texts(a):
    """模型收到的所有畫面文字。"""
    return [*a["clickable"].values(), *a.get("info", []), *a.get("notes", []), *a.get("screen", [])]


def plain(text):
    return str(text).encode("ascii", "backslashreplace").decode()


def pump(until, seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.root.update()
        thoughts.add(app.thought.cget("text"))
        if until():
            return True
        time.sleep(0.01)
    return False


def begin(mode, mark, script="fake_game.py"):
    game = subprocess.Popen([sys.executable, str(root_dir / "tests" / script), str(mark)])
    app.mode.set(mode)
    app.save_settings()
    assert app.cfg["mode"] == mode
    assert pump(app.win.find, 30), "game window missing"
    pump(lambda: False, 1.5)
    app.win.u.SetForegroundWindow(app.win.w.HWND(app.win.find()))
    assert pump(app.win.attach, 15), "game never became the front window"
    app.start()
    assert app.win.is_front(), "banner stole focus"
    return game


server = http.server.ThreadingHTTPServer(("127.0.0.1", 11434), Ollama)
threading.Thread(target=server.serve_forever, daemon=True).start()
thoughts = set()
app = fatfish.App()
app.root.update()
print("panel size", app.root.winfo_reqwidth(), app.root.winfo_reqheight(), "dpi", app.root.winfo_fpixels("1i"))
app.root.iconify()
player = fatfish.GameWindow(fatfish.DEFAULTS["window_titles"])
code = 1
try:
    assert pump(lambda: app.checks.get("ollama") and app.checks["model"], 30), app.checks
    # Ollama 安裝不完整：亮紅燈並提供修復；看畫面預設為自動
    good = dict(app.checks)
    app.show_checks({**good, "ollama": "broken"})
    light, text, button = app.rows["ollama"]
    assert (text["text"], button["text"], button["state"]) == ("安裝不完整", "修復", "normal"), text["text"]
    app.show_checks(good)
    assert (text["text"], button["text"]) == ("已啟動", "啟動")
    assert app.cfg["fps"] == 0 and app.fps.get().startswith("自動")
    assert fatfish.checks.memory_left() > 0
    print("CHECKS OK", round(fatfish.checks.memory_left(), 1), "GB")
    # 明亮與灰暗切換：紀錄和還沒儲存的文字都要留著
    app.write("LOOK TEST")
    app.goal.insert("end", "keep me")
    app.look_button.invoke()
    assert app.cfg["look"] == "dark" and "灰" not in app.look_button["text"]
    assert json.loads(fatfish.CONFIG_FILE.read_text(encoding="utf-8"))["look"] == "dark"
    assert "LOOK TEST" in app.logbox.get("1.0", "end") and "keep me" in app.goal.get("1.0", "end")
    assert app.root["bg"] == fatfish.COLORS["dark"]["bg"] and app.rows["ollama"][1]["text"] == "已啟動"
    app.goal.delete("1.0", "end")
    for tab in ("play", "keys", "more", "start"):
        app.nav[tab].invoke()
        app.root.update()
        assert app.pages[tab].winfo_manager() and app.nav[tab]["kind"] == "navon"
    app.mode_cards["hard"].invoke()
    assert app.cfg["mode"] == "hard" and app.mode_cards["hard"]["kind"] == "pick"
    app.mode_cards["auto"].invoke()
    print("LOOK OK")
    # 分隊、組合、特勤幹員：跟著主題換，而且各自記住；有特勤幹員的主題第一次會問
    app.show_tab("start")
    assert app.star_switch.winfo_manager() and app.star_switch.text == "優先電弧"
    app.level_select.pick("N12")
    app.squad_select.pick("天師府分隊")
    assert app.cfg["picks"]["歲的界園志異"]["level"] == "12"
    app.mode_cards["money"].invoke()  # 刷錢固定 N0，但不會忘記原本選的
    assert app.level_pick.get() == "N0" and app.level_select.options == ["N0"]
    app.squad_select.pick("特勤分隊")
    app.mode_cards["hard"].invoke()
    assert app.level_pick.get() == "N12"
    app.mode_cards["auto"].invoke()
    assert app.level_pick.get() == "N12" and app.cfg["picks"]["歲的界園志異"]["level"] == "12"
    app.squad_select.pick("天師府分隊")
    assert app.cfg["picks"]["歲的界園志異"]["squad"] == "天師府分隊"
    app.theme.set("水月與深藍之樹")
    app.change_theme()
    assert not app.star_switch.winfo_manager() and app.squad_pick.get() == app.level_pick.get() == "自動" and app.level_select.options[-1] == "N18" and "心勝於物分隊" in app.squad_select.options
    app.root.deiconify()  # 使用者要點選單，控制台一定是開著的
    app.root.update()
    app.theme.set("沉淪者的黑流樹海")
    app.change_theme()
    app.root.update()
    assert app.star_dialog.winfo_exists() and app.star_switch.text == "優先機械師"
    end = time.time() + 1
    while time.time() < end:  # 等視窗真的移到位
        app.root.update()
        time.sleep(.01)
    print("DIALOG", app.root.geometry(), app.star_dialog.geometry(), app.root.winfo_rootx(), app.star_dialog.winfo_rootx(), app.root.winfo_rooty(), app.star_dialog.winfo_rooty())
    assert app.root.winfo_rootx() <= app.star_dialog.winfo_rootx() < app.root.winfo_rootx() + app.root.winfo_width()
    app.star_dialog.winfo_children()[-1].winfo_children()[0].invoke()  # 不用
    assert app.cfg["picks"]["沉淪者的黑流樹海"]["star"] is False and not app.star_pick.get()
    app.theme.set("歲的界園志異")
    app.change_theme()
    assert app.squad_pick.get() == "天師府分隊" and app.star_pick.get()
    app.squad_select.pick("自動")
    app.level_select.pick("自動")
    assert app.cfg["picks"]["歲的界園志異"]["squad"] == ""
    app.root.iconify()
    app.root.update()
    print("PICKS OK")
    # 擴充功能：第一次自動放到桌面；內容舊了會更新；刪掉後不再自動出現，按按鈕才放回來
    import shutil
    place = fatfish.addon.folder()
    assert pump(lambda: app.cfg["addon"], 10) and (place / "manifest.json").exists(), place
    (place / "popup.js").write_text("old")
    app.place_addon()
    assert (place / "popup.js").read_bytes() == Path("extension/popup.js").read_bytes()
    shutil.rmtree(place)
    app.place_addon()
    assert not place.exists()
    opened = []
    popen, fatfish.subprocess.Popen = fatfish.subprocess.Popen, opened.append
    app.show_addon()
    fatfish.subprocess.Popen = popen
    assert (place / "manifest.json").exists() and "/select," in opened[0]
    shutil.rmtree(place)
    print("ADDON OK")
    # 影片學習：選用，勾選後才接收；收到字幕後整理成心得
    assert app.receiver.server is None and not app.cfg["videos"]
    app.accept_videos.set(True)
    app.toggle_videos()
    assert app.receiver.server and app.speech_button["text"] == "下載語音模型"
    opened = app.receiver.handle("/open", {"url": "https://www.youtube.com/watch?v=abcdefg1234", "title": "界園攻略",
                                           "desc": "明日方舟", "subs": [{"t": 1, "text": "先選指揮分隊"}]})
    app.receiver.handle("/close", opened)
    real, fatfish.ask_ollama = fatfish.ask_ollama, lambda *x: {"related": True, "aim": "both", "notes": ["先選指揮分隊"]}
    assert pump(lambda: app.library, 30), app.logbox.get("1.0", "end")
    pump(lambda: False, 1)
    fatfish.ask_ollama = real
    assert app.library[0]["notes"] == ["先選指揮分隊"] and fatfish.VIDEO_FILE.exists() and not app.receiver.waiting()
    assert "學會「界園攻略」" in app.video_state()["last"]
    # 還沒整理的影片可以刪除：等待中的直接刪，正在學的先停下來
    def busy(*x):
        while not app.study_cancel.is_set():
            time.sleep(.05)
        raise fatfish.Finished("停止")
    fatfish.ask_ollama = busy
    for n in (1, 2):
        got = app.receiver.handle("/open", {"url": "https://www.youtube.com/watch?v=abcdefg1234", "title": f"重複 {n}", "subs": [{"t": 1, "text": "界園分隊"}]})
        app.receiver.handle("/close", got)
        pump(lambda: False, 1.1)
    assert pump(lambda: [x["now"] for x in app.video_state()["got"]] == [True, False], 20), app.video_state()
    first, second = app.video_state()["got"]
    app.receiver.handle("/drop", {"id": second["id"]})
    assert [x["title"] for x in app.video_state()["got"]] == ["重複 1"] and len(app.receiver.waiting()) == 1
    app.receiver.handle("/drop", {"id": first["id"]})
    assert pump(lambda: not app.receiver.waiting() and not app.video_now, 20) and not app.video_state()["got"]
    fatfish.ask_ollama = real
    app.library.clear()
    app.accept_videos.set(False)
    app.toggle_videos()
    assert app.receiver.server is None
    print("VIDEO OK")
    app.show_tab("keys")
    # 自己輸入快捷鍵：真的按鍵；重複時顯示被誰使用，並繼續等
    app.root.deiconify()
    app.root.update()
    u = app.win.u
    top = app.win.w.HWND(app.top_hwnd(app.root))

    def tap(vk):
        u.keybd_event(vk, 0, 0, 0)
        pump(lambda: False, .15)
        u.keybd_event(vk, 0, 2, 0)
        pump(lambda: False, .25)
    u.SetForegroundWindow(top)
    pump(lambda: False, .5)
    app.root.attributes("-topmost", True)  # 點一下空白的標題文字，讓控制台到最前面
    app.root.update()
    u.SetCursorPos(app.hint.winfo_rootx() + 5, app.hint.winfo_rooty() + 5)
    u.mouse_event(2, 0, 0, 0, 0)
    u.mouse_event(4, 0, 0, 0, 0)
    assert pump(lambda: u.GetForegroundWindow() == app.top_hwnd(app.root), 10), "panel not in front"
    app.model.focus_force()
    app.listen_for("hotkey")
    tap(ord("K"))
    assert app.key_note["text"] == "K 已被「正讚」使用" and app.listening == "hotkey", app.key_note["text"]
    from PIL import ImageGrab
    Path("screens").mkdir(exist_ok=True)
    ImageGrab.grab().save("screens/keys.png")
    tap(ord("E"))
    assert app.key_note["text"] == "E 已被「遊戲的開技能」使用", app.key_note["text"]
    tap(0x78)
    assert app.cfg["hotkey"] == "F9" and not app.listening and app.state == "idle", app.cfg["hotkey"]
    assert app.key_buttons["hotkey"]["text"] == "F9" and "F9" in app.status["text"]
    app.normal_keys()
    app.root.attributes("-topmost", False)
    assert [app.cfg[k] for k in ("hotkey", "like", "dislike")] == ["P", "K", "L"]
    app.root.iconify()
    assert app.model.get() == app.cfg["model"], app.model.get()  # 沒有把字打進別的欄位
    print("KEYS OK")
    # 0. 招募卡片的等級：模擬黃圈裡的數字
    from PIL import Image, ImageDraw, ImageFont
    import vision
    sheet = Image.new("RGB", (1919, 1079), (45, 45, 45))
    pen, font = ImageDraw.Draw(sheet), ImageFont.truetype("arial.ttf", 22)
    spots, levels = [], [70, 1, 80, 10, 55, 90]
    for i, n in enumerate(levels):
        x, y = (878, 1405)[i % 2], 236 + 185 * (i // 2)
        spots.append((x, y))
        pen.ellipse((x - 268, y + 46, x - 235, y + 79), outline=(240, 210, 30), width=3)
        pen.text((x - 251, y + 63), str(n), font=font, fill="white", anchor="mm")
    got = vision.card_levels(sheet, spots, fatfish.Reader())
    print("levels", got)
    assert sum(a == b for a, b in zip(got, levels)) >= 5, got
    # 1. 玩家示範
    one = tmp / "one"
    game = begin("watch", one)
    print("overlay hidden from capture:", app.mask is None)
    assert player.attach()
    reader = fatfish.Reader()
    found = [i for i in reader(player.capture()) if "START" in i["text"]]
    assert found, "START not recognised"
    pump(lambda: False, 6)
    player.overlay = app.win.overlay
    player.click(found[0]["x"], found[0]["y"])
    pump(lambda: False, 6)
    threading.Thread(target=player.drag, args=([0.77, 0.72], [0.48, 0.46], 0.5)).start()
    assert pump(lambda: len(app.agent.demo["steps"]) == len(app.agent.demo["battles"]) == 1, 30), app.agent.demo
    app.stop.set()
    assert pump(lambda: app.state == "idle", 60), app.state
    assert app.formulas.count(app.cfg["theme"]) == (1, 1), app.formulas.count(app.cfg["theme"])
    assert one.read_text().split() == ["start", "deploy"], one.read_text()
    assert not asked, "watch mode asked the model to act"
    game.kill()
    print("WATCH OK", plain(json.dumps(app.formulas.of(app.cfg["theme"])["steps"])))
    # 2. 大肥魚重做
    two = tmp / "two"
    game = begin("auto", two)
    assert pump(lambda: "space" in (two.read_text() if two.exists() else ""), 120), "did not get through the game"
    pump(lambda: False, 12)
    assert app.state == "running", "stopped by itself"  # 模型說要交還也不能停
    app.finish("test")
    pump(lambda: False, 2)
    assert "space" in two.read_text(), two.read_text()
    assert any(a["feedback"] for a in asked), "no feedback after a dead click"
    print("log", plain(app.logbox.get("1.0", "end")))
    assert two.read_text().split()[:4] == ["start", "deploy", "tick", "tap"], two.read_text()
    assert not any("START" in x for a in asked for x in texts(a)), "formula was not used"
    assert not any("THINKING" in x for a in asked for x in texts(a)), "read its own overlay"
    assert any("THINKING" in t for t in thoughts), "thoughts were not shown"
    assert json.loads(fatfish.FORMULA_FILE.read_text(encoding="utf-8"))
    # 3. 模型還在思考時停止：要立刻能再次操作與修改設定
    slow.set()
    app.formulas.data.clear()
    app.win.u.SetForegroundWindow(app.win.w.HWND(app.win.find()))
    pump(lambda: False, 0.5)
    assert pump(app.win.attach, 15)
    app.start()
    before = len(asked)
    assert pump(lambda: len(asked) > before, 30), "model was not asked"
    app.look_button.invoke()  # 操作途中也能切換配色
    assert app.state == "running" and app.halt_button["text"] == "停止" and app.cfg["look"] == "light"
    app.halt_button.invoke()
    assert app.state == "idle" and app.overlay.attributes("-alpha") == 0
    app.mode.set("hard")
    app.save_settings()
    assert app.cfg["mode"] == "hard", "settings locked after stopping"
    slow.clear()
    began = time.time()
    app.win.u.SetForegroundWindow(app.win.w.HWND(app.win.find()))
    assert pump(app.win.attach, 15)
    app.start()
    count = len(asked)
    assert pump(lambda: len(asked) > count, 15), "could not start again after stopping"
    print("restart after stop:", round(time.time() - began, 1), "s")
    # 玩家操作時待機：小幅晃動不算，大幅移動或點擊才算，停手 5 秒後接手
    def nudge(dx):
        p = player.w.POINT()
        player.u.GetCursorPos(player.c.byref(p))
        player.u.SetCursorPos(p.x + dx, p.y)

    # 正讚、倒讚與 DeepSeek 看到的畫面；這兩個鍵不會觸發待機
    app.cfg["mode"] = "auto"
    app.see.set(True)
    app.toggle_see()
    assert pump(lambda: app.agent and app.agent.latest and app.view.winfo_ismapped(), 30), "no preview picture"
    assert pump(player.attach, 10)
    app.user.last = 0
    notes = []
    for key in ("L", "K"):
        threading.Thread(target=player.press, args=(ord(key),)).start()  # K 在 2 秒內，不算
        pump(lambda: False, 0.4)
        notes.append(app.banner.cget("text"))
    assert "收到不認同" in notes[0] and "等 2 秒" in notes[1], plain(notes)
    votes = lambda: app.formulas.of(app.cfg["theme"]).get("votes", [])
    assert pump(votes, 30) and [(v["up"], v["down"]) for v in votes()] == [(0, 1)], votes()
    assert not app.user.busy(), "voting triggered standby"
    app.see.set(False)
    app.toggle_see()
    assert not app.view.winfo_ismapped()
    assert app.formulas.data is not None
    print("VOTE OK")
    app.user.last = 0
    for i in range(12):
        nudge(6 if i % 2 else -6)
        pump(lambda: False, 0.05)
    assert not app.user.busy(), "small jitter triggered standby"
    for i in range(40):
        nudge(150 if i % 2 else -150)
        if pump(lambda: app.resting, 0.1):
            break
    assert app.resting, "big movement did not trigger standby"
    assert pump(lambda: "待機" in app.banner.cget("text"), 2), plain(app.banner.cget("text"))
    pump(lambda: False, 1)
    stamp = app.win.acted_at
    pump(lambda: False, 2.5)
    assert app.win.acted_at == stamp and app.resting, "acted while the player was busy"
    assert pump(lambda: not app.resting, 8) and "正在操作" in app.banner.cget("text"), "did not resume"
    print("STANDBY OK")
    app.finish("test")
    game.kill()
    # 4. 一鍵刪除：清空並保留備份
    app.formulas.learn(app.cfg["theme"], "watch", ["甲畫面", "乙畫面"], "", {"text": "甲"})
    app.ask_delete()
    app.root.update()
    app.delete_learned(True)
    assert app.formulas.count(app.cfg["theme"]) == (0, 0) and app.lessons == []
    assert json.loads((fatfish.DATA / "backup/formulas.json").read_text(encoding="utf-8"))
    assert fatfish.CONFIG_FILE.exists()
    # 5. 陌生的戰場：先暫停思考，再自己找綠色格子部署，方向朝紅門
    game = begin("auto", field, "fake_battle.py")
    assert pump(lambda: field.exists() and field.read_text().count("aim") == 2
                and "skill" in field.read_text(), 120), \
        field.read_text() if field.exists() else "nothing happened"
    pump(lambda: app.formulas.count(app.cfg["theme"])[1], 40)
    app.finish("test")
    game.kill()
    print("battle", field.read_text().split("\n"), plans)
    moves = field.read_text().split("\n")
    assert moves[0] == "pause", "did not pause first"
    assert plans[0] == "pause", "was not paused while thinking"
    assert [m for m in moves if m.startswith("deploy")][0] == "deploy 0", "did not guard the blue door first"
    assert moves.count("aim right") == 2, moves
    assert app.formulas.count(app.cfg["theme"])[1] == 1, "battle was not saved"
    assert list((fatfish.DATA / "battle").glob("*.jpg")), "no battle screenshots"
    print("BATTLE OK")
    print("E2E OK")
    code = 0
except Exception as e:
    print("::error::E2E failed:", type(e).__name__, "line", e.__traceback__.tb_lineno, plain(e))
    print("log:", plain(app.logbox.get("1.0", "end")))
    print("thoughts:", plain(sorted(thoughts)))
    if asked:
        app.win.halt = None
        shot = app.win.capture() if app.win.is_front() else None
        print("contrast:", shot and brain.contrast(brain.thumbnail(shot)), shot and shot.size, shot and shot.convert("RGB").resize((6, 4)).tobytes().hex())
        print("last screen:", plain(json.dumps(texts(asked[-1]))), plain(json.dumps(asked[-1]["clickable"])))
sys.stdout.flush()
os._exit(code)
