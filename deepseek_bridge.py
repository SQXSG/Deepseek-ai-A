"""DeepSeek(Ollama) 滑鼠鍵盤對接程式。每個動作都要你按 y 才會執行。
安裝: pip install pyautogui     執行: python deepseek_bridge.py
緊急停止: 把滑鼠甩到螢幕左上角
"""
import json
import re
import time
import urllib.request
from pathlib import Path

MODEL = "deepseek-r1:14b"
URL = "http://localhost:11434/api/chat"
BUTTON_FILE = Path(__file__).with_name("buttons.json")
KEYS = ["esc", "space", "enter"]

SYSTEM = """你是《明日方舟》集成戰略的操作代理，已透過程式連接滑鼠和鍵盤。
你看不到畫面，只能依據使用者的描述判斷。每次只選一個動作：
- move：移動滑鼠到按鈕，target 填按鈕名稱
- click：點擊按鈕，target 填按鈕名稱
- key：按鍵，target 填按鍵名稱
- ask：資訊不足時提問，target 填具體問題
- stop：任務完成，或遇到儲值、源石、抽卡、帳號設定
target 只能使用使用者列出的按鈕或按鍵，不可編造。reason 用繁體中文寫實際理由。"""

SCHEMA = {
    "type": "object",
    "properties": {
        "reason": {"type": "string"},
        "action": {"type": "string", "enum": ["move", "click", "key", "ask", "stop"]},
        "target": {"type": "string"},
    },
    "required": ["reason", "action", "target"],
}


def ask_model(messages):
    body = {"model": MODEL, "messages": messages, "stream": False,
            "think": False, "format": SCHEMA, "options": {"temperature": 0.1}}
    req = urllib.request.Request(URL, json.dumps(body).encode("utf-8"),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())["message"]["content"]


def parse(text):
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError("回覆中沒有 JSON")
    data = json.loads(match.group())
    return data["action"], str(data["target"]), str(data.get("reason", ""))


def check(action, target, buttons):
    """回傳錯誤訊息；合法則回傳空字串。"""
    if action in ("move", "click") and target not in buttons:
        return f"沒有名為「{target}」的按鈕"
    if action == "key" and target not in KEYS:
        return f"不允許按鍵「{target}」"
    if action not in ("move", "click", "key", "ask", "stop"):
        return f"未知動作「{action}」"
    return ""


def execute(gui, action, target, buttons):
    if action == "key":
        gui.press(target)
        return
    x, y = buttons[target]
    gui.moveTo(x, y, duration=0.4)
    if action == "click":
        gui.click()


def main():
    import pyautogui as gui
    gui.FAILSAFE = True
    buttons = {}
    if BUTTON_FILE.exists():
        buttons = json.loads(BUTTON_FILE.read_text(encoding="utf-8"))
    messages = [{"role": "system", "content": SYSTEM}]
    last = "尚未執行動作"
    print("指令：存 按鈕名稱（3 秒內把滑鼠移到按鈕上）｜列表｜刪 按鈕名稱｜離開")
    print("其他文字會當成畫面描述，傳給 DeepSeek。")

    while True:
        text = input("\n你> ").strip()
        if not text:
            continue
        if text == "離開":
            break
        if text == "列表":
            print(buttons or "還沒有按鈕")
            continue
        if text.startswith(("存 ", "刪 ")):
            name = text[2:].strip()
            if text[0] == "存":
                print("請把滑鼠移到按鈕上…")
                time.sleep(3)
                buttons[name] = list(gui.position())
                print(f"已儲存「{name}」：{buttons[name]}")
            else:
                buttons.pop(name, None)
                print(f"已刪除「{name}」")
            BUTTON_FILE.write_text(json.dumps(buttons, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
            continue

        messages.append({"role": "user", "content":
                         f"畫面或指示：{text}\n可用按鈕：{list(buttons)}\n"
                         f"可用按鍵：{KEYS}\n上一步結果：{last}"})
        print("DeepSeek 思考中…")
        try:
            reply = ask_model(messages)
            action, target, reason = parse(reply)
        except (OSError, ValueError, KeyError) as e:
            messages.pop()
            print(f"失敗：{e}\n請確認 Ollama 已啟動，且模型名稱是 {MODEL}")
            continue
        messages.append({"role": "assistant", "content": reply})
        messages[1:] = messages[1:][-12:]  # 只保留最近 6 回合
        print(f"DeepSeek> {action}：{target}\n理由：{reason}")

        error = check(action, target, buttons)
        if error:
            last = f"未執行，{error}"
            print(last)
        elif action == "ask":
            last = "已向使用者提問"
        elif action == "stop":
            last = "已停止"
        elif input("執行？(y/n) ").strip().lower() == "y":
            try:
                execute(gui, action, target, buttons)
                last = f"已執行 {action} {target}"
            except gui.FailSafeException:
                print("緊急停止")
                break
            print(last)
        else:
            last = f"使用者拒絕 {action} {target}"


if __name__ == "__main__":
    main()
