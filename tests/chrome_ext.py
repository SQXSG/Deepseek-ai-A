"""用真正的 Chrome 載入擴充功能，對仿造的影片頁面跑完整流程。需要 google-chrome、ffmpeg、openssl、playwright 與桌面環境（或 xvfb）。"""
import http.server
import json
import os
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import receiver  # noqa: E402

tmp = Path(tempfile.mkdtemp())
# 16 秒的影片：前 8 秒 440 Hz、後 8 秒 880 Hz；畫面每 4 秒換顏色
subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=red:s=640x360:d=4", "-f", "lavfi", "-i", "color=blue:s=640x360:d=4",
                "-f", "lavfi", "-i", "color=white:s=640x360:d=4", "-f", "lavfi", "-i", "color=green:s=640x360:d=4",
                "-f", "lavfi", "-i", "sine=440:d=8", "-f", "lavfi", "-i", "sine=880:d=8",
                "-filter_complex", "[0][1][2][3]concat=n=4[v];[4][5]concat=n=2:v=0:a=1[a]", "-map", "[v]", "-map", "[a]",
                "-c:v", "libvpx", "-g", "10", "-c:a", "libopus", str(tmp / "v.webm")], check=True)
subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", tmp / "k.pem", "-out", tmp / "c.pem", "-days", "2",
                "-subj", "/CN=test"], check=True, capture_output=True)
SEGMENTS = "".join(f'<transcript-segment-view-model><div class="ytwTranscriptSegmentViewModelTimestamp">0:0{i}</div>'
                   f'<span role="text">第 {i} 句 界園</span></transcript-segment-view-model>' for i in range(3))
YT = """<title>界園攻略 - YouTube</title><ytd-watch-metadata><h1>界園攻略</h1><div id="description">明日方舟</div></ytd-watch-metadata>
<video src="/v.webm" width=640 height=360 controls muted></video>%s"""
PANEL = """<template id="t">%s</template><ytd-video-description-transcript-section-renderer>
<button onclick="setTimeout(()=>document.querySelector('#p').append(document.querySelector('#t').content),500)">x</button>
</ytd-video-description-transcript-section-renderer><ytd-engagement-panel-section-list-renderer><div id="visibility-button"><button onclick="window.closed2=1">c</button></div>
<div id="p"></div></ytd-engagement-panel-section-list-renderer>""" % SEGMENTS


class Site(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        host, path, kind, body = self.headers["Host"], self.path, "text/html; charset=utf-8", b""
        if path.startswith("/v.webm"):
            data = (tmp / "v.webm").read_bytes()
            start = int((self.headers.get("Range") or "bytes=0-").split("=")[1].split("-")[0])
            self.send_response(206)
            for k, v in {"Content-Type": "video/webm", "Accept-Ranges": "bytes", "Content-Length": len(data) - start,
                         "Content-Range": f"bytes {start}-{len(data) - 1}/{len(data)}"}.items():
                self.send_header(k, str(v))
            self.end_headers()
            try:
                self.wfile.write(data[start:])
            except OSError:
                pass
            return
        if host == "www.youtube.com":
            body = YT % (PANEL if "captions01" in path else "")
        elif host == "www.bilibili.com":
            body = '<title>界园_哔哩哔哩_bilibili</title><video src="/v.webm" width=640 height=360 controls></video>'
        elif "web-interface/view" in path:
            body = {"code": 0, "data": {"aid": 11, "cid": 22, "title": "界园攻略", "desc": "说明", "pages": [{"cid": 22, "page": 1, "part": "全局"}, {"cid": 33, "page": 2, "part": "第二"}]}}
        elif "player/v2" in path:
            lan = "need" if "cid=33" in path else ""
            body = {"code": 0, "data": {"need_login_subtitle": bool(lan), "subtitle": {"subtitles": [] if lan else [
                {"lan": "ai-zh", "subtitle_url": "//aisubtitle.hdslb.com/bfs/ai_subtitle/prod/9999x"},
                {"lan": "zh-Hans", "subtitle_url": "//aisubtitle.hdslb.com/bfs/subtitle/good.json"}]}}}
        elif host == "aisubtitle.hdslb.com":
            body = {"body": [{"from": 1.2, "to": 2, "content": "先选指挥分队" if "good" in path else "别的影片"}]}
        if isinstance(body, dict):
            body, kind = json.dumps(body), "application/json"
        raw = (body or "").encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "https://www.bilibili.com")
        self.send_header("Access-Control-Allow-Credentials", "true")
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


site = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
tls.load_cert_chain(tmp / "c.pem", tmp / "k.pem")
site.socket = tls.wrap_socket(site.socket, server_side=True)
threading.Thread(target=site.serve_forever, daemon=True).start()
state = {"speech": False, "busy": "", "last": ""}
box = receiver.Receiver(tmp / "got", lambda: {**state, "got": state.get("got", [])}, drop=lambda name: state.update(got=[x for x in state["got"] if x["id"] != name]))
hosts = ("www.youtube.com", "www.bilibili.com", "api.bilibili.com", "aisubtitle.hdslb.com")


def newest():
    return json.loads((box.waiting()[-1] / "video.json").read_text(encoding="utf-8")), box.waiting()[-1]


with sync_playwright() as p:
    c = p.chromium.launch_persistent_context(str(tmp / "profile"), headless=False, executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=[
        "--no-sandbox", "--ignore-certificate-errors", "--no-proxy-server", f"--load-extension={ROOT / 'extension'}",
        f"--disable-extensions-except={ROOT / 'extension'}",
        "--host-resolver-rules=" + ",".join(f"MAP {h}:443 127.0.0.1:{site.server_address[1]}" for h in hosts)])
    worker = c.service_workers[0] if c.service_workers else c.wait_for_event("serviceworker")
    ext = worker.url.rsplit("/", 1)[0]
    assert ext == receiver.EXTENSION, ext

    YTU, BILI = "https://www.youtube.com/watch?v=", "https://www.bilibili.com/video/"

    def queue():
        return worker.evaluate("load()")

    def popup(url=None):
        tab = 0
        if url:
            page = c.new_page()
            page.goto(url)
            page.wait_for_function("document.querySelector('video').readyState > 1")
            tab = worker.evaluate("async (u) => (await chrome.tabs.query({})).find(t => t.url === u).id", page.url)
        pop = c.new_page()
        pop.goto(f"{ext}/popup.html?tab={tab or worker.evaluate('chrome.tabs.query({}).then(t => t[0].id)')}")
        pop.wait_for_timeout(700)
        return pop

    def until(check, seconds=90):
        end = time.time() + seconds
        while time.time() < end:
            if check():
                return True
            c.pages[0].wait_for_timeout(300)
        print("queue", json.dumps({**queue(), "step": worker.evaluate("step")}, ensure_ascii=False)[:3000])
        return False

    def press(pop, what):
        pop.evaluate("(q) => document.querySelector(q).click()", what)

    def got():
        return [json.loads((f / "video.json").read_text(encoding="utf-8")) for f in box.waiting()]

    pop = popup(YTU + "captions01&t=5s")
    assert "進階" in pop.inner_text("#state") and pop.inner_text("#title") == "界園攻略", pop.inner_text("body")
    press(pop, "#go")  # 大肥魚還沒開也能先排隊，字幕當場讀好
    assert until(lambda: queue()["queue"]), "not queued"
    item = queue()["queue"][0]
    assert item["url"] == YTU + "captions01" and item["title"] == "界園攻略" and len(item["info"]["subs"]) == 3, item
    pop.wait_for_timeout(1500)
    assert "再加一次" in pop.inner_text("#go") and len(queue()["queue"]) == 1 and not got()
    press(pop, "#go")  # 同一支可以再加一次，會標示重複，自己決定要不要刪
    assert until(lambda: len(queue()["queue"]) == 2, 20)
    pop.wait_for_timeout(1500)
    assert [("重複" in x) for x in pop.locator("#queue li").all_inner_texts()] == [False, True], pop.inner_text("#queue")
    pop.screenshot(path=str(tmp / "popup-1.png"), full_page=True)
    press(pop, "#queue li:nth-child(2) button")
    assert until(lambda: len(queue()["queue"]) == 1, 10)
    box.start()
    state["got"] = [{"id": "a", "title": "舊影片", "now": True}, {"id": "b", "title": "舊影片", "now": False}]
    worker.evaluate("change((s) => { s.hold = '測試'; })")
    pop.wait_for_timeout(1500)
    rows = pop.locator("#queue li").all_inner_texts()
    assert len(rows) == 3 and "整理中" in rows[0] and "重複" in rows[1] and "整理" in rows[1], rows
    pop.screenshot(path=str(tmp / "popup-4.png"), full_page=True)
    press(pop, "#queue li:nth-child(2) button")  # 已經交給大肥魚的也能刪
    assert until(lambda: [x["id"] for x in state["got"]] == ["a"], 10)
    state["got"] = []
    worker.evaluate("change((s) => { s.hold = ''; })")
    windows = worker.evaluate("chrome.windows.getAll().then(w => w.length)")
    worker.evaluate("pump()")
    assert until(lambda: len(got()) == 1 and not queue()["queue"], 20)  # 有字幕就不開視窗，看完自動刪掉
    assert got()[0]["subs"] == [{"t": i, "text": f"第 {i} 句 界園"} for i in range(3)] and got()[0]["desc"] == "明日方舟", got()
    assert worker.evaluate("chrome.windows.getAll().then(w => w.length)") == windows
    print("字幕直接交付 OK")

    # 貼上多個網址：沒有字幕也沒有語音模型的會標示失敗，後面的照常繼續
    pop = popup()
    worker.evaluate("change((s) => { s.hold = '測試'; })")
    pop.fill("#links", f"{YTU}captions01 {YTU}captions01 {BILI}BV1test12345")
    press(pop, "#paste")
    assert until(lambda: len(queue()["queue"]) == 3, 10)
    pop.wait_for_timeout(1500)
    press(pop, "#clear")
    pop.wait_for_timeout(500)
    assert len(queue()["queue"]) == 3
    press(pop, "#clear")  # 按兩次才全部刪除
    assert until(lambda: not queue()["queue"], 10)
    worker.evaluate("change((s) => { s.hold = ''; })")
    pop.fill("#links", f"看這個 https://youtu.be/nocaption1?si=x\n{BILI}BV1test12345/?p=1&vd_source=1，{BILI}BV1test12345/?p=2\nhttps://example.com/")
    press(pop, "#paste")
    assert until(lambda: len(queue()["queue"]) == 3, 20)
    assert [x["url"] for x in queue()["queue"]] == [YTU + "nocaption1", BILI + "BV1test12345/", BILI + "BV1test12345/?p=2"], queue()
    assert until(lambda: len(got()) == 2 and len([x for x in queue()["queue"] if x.get("error")]) == 2)
    assert got()[1]["subs"] == [{"t": 1, "text": "先选指挥分队"}] and got()[1]["title"] == "界园攻略・全局", got()[1]  # 不會拿到別支影片的字幕
    assert "下載語音模型" in queue()["queue"][0]["error"] and "登入" in queue()["queue"][1]["error"], queue()
    assert until(lambda: not queue()["win"], 10)  # 看完會關掉視窗
    pop.wait_for_timeout(1200)
    pop.screenshot(path=str(tmp / "popup-2.png"), full_page=True)
    print("多個網址 OK")

    # 有語音模型：在背景視窗靜音播放，連續看兩支
    state["speech"] = True
    worker.evaluate("async () => { await act.drop((await load()).queue[1].key); await change((s) => { s.queue[0].rate = 0.5; }); }")
    pop.fill("#links", YTU + "nocaption3")
    press(pop, "[value=quick]")
    press(pop, "#paste")
    assert until(lambda: len(queue()["queue"]) == 2 and len(got()) >= 2, 20)
    press(pop, "#retry")
    assert until(lambda: queue()["win"], 20)
    muted = worker.evaluate("load().then(s => chrome.tabs.get(s.win.tab)).then(t => t.mutedInfo.muted)")
    assert muted
    pop.wait_for_timeout(9000)
    pop.screenshot(path=str(tmp / "popup-3.png"), full_page=True)
    print("進行中：", pop.inner_text("#state"))
    assert until(lambda: len(got()) == 4 and not queue()["queue"], 150)
    info = next(x for x in got() if x["url"].endswith("nocaption1"))
    folder = next(f for f in box.waiting() if "nocaption1" in (f / "video.json").read_text(encoding="utf-8"))
    sound = np.concatenate([np.frombuffer((folder / x["file"]).read_bytes(), "<i2") for x in info["parts"]])
    length = len(sound) / 16000
    print("慢速播放：收到", round(length, 1), "秒聲音、", [round(f["t"], 1) for f in info["frames"]], "秒的畫面")
    assert 27 < length < 35, length  # 16 秒影片用 0.5 倍播放，約 32 秒

    def pitch(x):
        return float(np.abs(np.fft.rfft(x * np.hanning(len(x)))).argmax() * 16000 / len(x))
    assert abs(pitch(sound[16000 * 4:16000 * 8]) - 440) < 15 and abs(pitch(sound[16000 * 22:16000 * 26]) - 880) < 25  # 放慢但音調不變
    assert abs(info["parts"][1]["t"] - 5) < 1.2 and all(x["rate"] == 0.5 for x in info["parts"]), info["parts"]
    assert len(info["frames"]) >= 3 and (folder / info["frames"][0]["file"]).read_bytes()[:2] == b"\xff\xd8"
    quick = next(x for x in got() if x["url"].endswith("nocaption3"))
    assert len(quick["frames"]) == 8 and not quick["parts"], quick["frames"]
    assert until(lambda: not queue()["win"], 10)
    print("背景連看兩支 OK")

    # 換下一支：用已經看的部分；關掉視窗會暫停，按繼續從頭看；刪除會馬上換
    pop.fill("#links", "\n".join(YTU + f"nocaption{i}" for i in (4, 5, 6)))
    press(pop, "[value=full]")
    press(pop, "#paste")
    assert until(lambda: "播放 0:0" in worker.evaluate("step"), 30)
    pop.wait_for_timeout(5000)
    press(pop, "#stop")
    assert until(lambda: len(got()) == 5 and got()[-1]["parts"], 20) and got()[-1]["url"].endswith("nocaption4")
    assert until(lambda: "播放" in worker.evaluate("step"), 30)
    worker.evaluate("load().then(s => chrome.windows.remove(s.win.window))")
    assert until(lambda: "關掉" in queue()["hold"] and not queue()["run"], 10) and len(queue()["queue"]) == 2
    pop.wait_for_timeout(1500)
    assert pop.inner_text("#hold") == "繼續" and "關掉" in pop.inner_text("#state"), pop.inner_text("body")
    press(pop, "#hold")
    assert until(lambda: queue()["run"] and "播放" in worker.evaluate("step"), 30)
    pop.wait_for_selector("#queue li.now button", state="attached")
    press(pop, "#queue li.now button")
    assert until(lambda: len(queue()["queue"]) == 1 and queue()["run"] and queue()["run"]["key"] == queue()["queue"][0]["key"], 20)
    box.stop()  # 看到一半大肥魚被關掉：留在排隊，打開後再繼續
    assert until(lambda: not queue()["run"] and worker.evaluate("step").startswith("連不到"), 40) and "error" not in queue()["queue"][0]
    box.start()
    worker.evaluate("pump()")
    assert until(lambda: len(got()) == 6 and not queue()["queue"] and not queue()["win"], 90)
    print("換下一支、關視窗、刪除、斷線 OK")
    other = c.new_page()  # 一般網頁不能冒充擴充功能
    other.goto("https://www.bilibili.com/")
    got = other.evaluate("""fetch('http://127.0.0.1:47831/open',{method:'POST',body:'{"url":"https://www.youtube.com/watch?v=aaaaaaaa"}'}).then(r=>r.status,e=>'blocked')""")
    assert got in (403, "blocked"), got
    c.close()
    import shutil
    if len(sys.argv) > 1:
        for f in tmp.glob("popup-*.png"):
            shutil.copy(f, sys.argv[1])
print("CHROME OK")
