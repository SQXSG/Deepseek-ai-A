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
box = receiver.Receiver(tmp / "got", lambda: state)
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

    def go(url, mode, rate="1", touch=True, until=("已交給",)):
        for old in c.pages[1:]:
            old.close()
        page = c.new_page()
        page.goto(url)
        page.wait_for_function("document.querySelector('video').readyState > 2")
        if touch:
            page.mouse.click(700, 300)
        tab = worker.evaluate("async (u) => (await chrome.tabs.query({})).find(t => t.url === u).id", page.url)
        pop = c.new_page()
        pop.goto(f"{ext}/popup.html?tab={tab}")
        pop.wait_for_timeout(700)
        pop.check(f"[value={mode}]")
        pop.select_option("#rate", rate)
        title = pop.inner_text("#title")
        if pop.is_enabled("#go"):
            pop.evaluate("document.querySelector('#go').click()")
        page.bring_to_front()
        end, seen = time.time() + 90, []
        while time.time() < end:
            s = pop.inner_text("#state")
            if not seen or seen[-1] != s:
                seen.append(s)
            if any(u in s for u in until):
                break
            page.wait_for_timeout(300)
        shot = tmp / f"popup-{time.time():.0f}.png"
        pop.screenshot(path=str(shot))
        return page, pop, title, seen

    YTU = "https://www.youtube.com/watch?v="
    page, pop, title, seen = go(YTU + "captions01", "auto", until=("連不到",))
    assert "進階" in seen[-1] and not pop.is_enabled("#go"), seen  # 大肥魚沒開或沒勾選
    box.start()
    page, pop, title, seen = go(YTU + "captions01", "auto")
    info, _ = newest()
    assert title == "界園攻略" and info["subs"] == [{"t": i, "text": f"第 {i} 句 界園"} for i in range(3)] and not info["parts"], (info, seen)
    assert page.evaluate("window.closed2") == 1 and info["desc"] == "明日方舟", (page.evaluate("window.closed2"), info, page.content()[:1500])
    page, pop, title, seen = go(YTU + "nocaption1", "auto", until=("語音模型",))  # 沒有字幕又沒有語音模型
    assert "下載語音模型" in seen[-1], seen
    state["speech"] = True
    page, pop, title, seen = go(YTU + "nocaption1", "auto", "0.5")
    info, folder = newest()
    sound = np.concatenate([np.frombuffer((folder / x["file"]).read_bytes(), "<i2") for x in info["parts"]])
    length = len(sound) / 16000
    print("慢速播放：收到", round(length, 1), "秒聲音、", [round(f["t"], 1) for f in info["frames"]], "秒的畫面；", seen[-4:])
    assert 27 < length < 34, length  # 16 秒影片用 0.5 倍播放，約 32 秒

    def pitch(x):
        return float(np.abs(np.fft.rfft(x * np.hanning(len(x)))).argmax() * 16000 / len(x))
    assert abs(pitch(sound[16000 * 4:16000 * 8]) - 440) < 15 and abs(pitch(sound[16000 * 22:16000 * 26]) - 880) < 25  # 放慢但音調不變
    assert abs(info["parts"][1]["t"] - 5) < 1.2 and all(x["rate"] == 0.5 for x in info["parts"]), info["parts"]
    assert len(info["frames"]) >= 3 and (folder / info["frames"][0]["file"]).read_bytes()[:2] == b"\xff\xd8"
    assert page.evaluate("document.querySelector('video').playbackRate") == 1
    page, pop, title, seen = go("https://www.bilibili.com/video/BV1test12345/", "auto")
    info, _ = newest()
    assert info["subs"] == [{"t": 1, "text": "先选指挥分队"}] and info["title"] == "界园攻略・全局", info  # 不會拿到別支影片的字幕
    page, pop, title, seen = go("https://www.bilibili.com/video/BV1test12345/?p=2", "quick")
    info, _ = newest()
    assert len(info["frames"]) == 8 and not info["subs"] and info["url"].endswith("?p=2"), (info["url"], seen)
    # 按停止：用目前收到的內容
    page = c.new_page()
    page.goto(YTU + "nocaption2")
    page.wait_for_function("document.querySelector('video').readyState > 2")
    page.mouse.click(700, 300)
    worker.evaluate("async (u) => { const t = (await chrome.tabs.query({})).find(t => t.url === u).id; await send(t, 'full', 0.5); setTimeout(() => stop(t), 7000); }", page.url)
    before = len(box.waiting())
    page.wait_for_timeout(11000)
    info, _ = newest()
    assert len(box.waiting()) == before + 1 and info["parts"] and info["url"].endswith("nocaption2"), info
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
