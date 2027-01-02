"""大肥魚的判斷：主題、模式、公式、觀察學習與戰鬥重播。不含任何 Windows 呼叫。"""
import base64
import json
import queue
import re
import threading
import time
from difflib import SequenceMatcher
from http.client import HTTPConnection, HTTPException

from vision import (card_levels, card_rank, classify, dim_flags, find_back, find_doors, find_icons, green_tiles, motion_near, moved,
                    find_ticks, place_name, skill_slots, start_ready)
from picks import COMBOS, STARS, show
from zh import simple

OLLAMA = ("127.0.0.1", 11434)
# PC 版按鍵：E 開技能、Q 撤退、F 倍速、空白鍵暫停、V 放棄行動（所以不讓 DeepSeek 按 V）
MODEL_KEYS = ("ESC", "SPACE", "E", "Q", "F")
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
AIMS = {"money": "刷錢", "clear": "通關", "?": "未分類"}  # 一般學習時，每輪示範各屬於哪個目標
AIM_SYSTEM = """玩家剛玩完一輪《明日方舟》集成戰略，請判斷這輪的目標。
- money：刷錢。打完前面一點點就主動放棄探索，馬上再開下一輪
- clear：通關。想一路打到最後，打不下去才放棄
run 是這輪的經過。reason 用繁體中文，20 字以內。"""
AIM_SCHEMA = {
    "type": "object",
    "properties": {"reason": {"type": "string", "maxLength": 50}, "aim": {"type": "string", "enum": ["money", "clear"]}},
    "required": ["reason", "aim"],
}
BATTLE_WORD = "可放置角色"  # 戰鬥畫面右下角的「剩余可放置角色」
# 展示幹員時的英文職業名，以及「點擊繼續」類的提示
CLASS_WORDS = {"VANGUARD", "GUARD", "DEFENDER", "SNIPER", "CASTER", "MEDIC", "SUPPORTER", "SPECIALIST"}
TAP_WORDS = ["点击任意", "点击空白", "点击屏幕", "点击继续", "触摸继续", "轻触继续", "轻触屏幕", "轻触任意"]
# 投錢結果這類只是展示的頁面：看完按 ✓ 就會繼續
SHOW_WORDS = ["已投出", "投出的通宝", "将在本层生效"]
BLANKS = [[0.06, 0.55], [0.5, 0.95], [0.94, 0.6]]  # 通常沒有按鈕的位置
FULL_WORD = "余额已达上限"
# 點選已部署的幹員後才會出現的文字
SELECT_WORDS = ["撤退", "攻击", "防御", "法术抗性", "法抗", "阻挡"]
SKILL_WAIT = 8.0  # 部署幾秒後開始嘗試開技能

STOP_WORDS = ["储值", "充值", "支付", "付款", "至纯源石"]
BLOCK_WORDS = ["采购中心", "寻访", "组合包", "账号", "登出", "删除", "提取", "取款"]
# 只是查看資料或進入編輯的按鈕，按了不會前進（必須完全相同才算）
MENU_WORDS = {"编队", "快捷编队", "编队上限", "干员", "收藏品", "钱盒", "敌方情报", "地图", "目标生命值", "指挥等级"}
ENTER_SPOT = [0.924, 0.46]  # 初始招募完成後，右側「安全第一・由此進入」
GO_SPOT, START_SPOT = [0.912, 0.8], [0.86, 0.94]  # 「前往出發」與「開始行動」的位置
GIVE_UP_WORDS = ["放弃探索", "放弃本次", "放弃行动"]

# 主題知識：給 DeepSeek 參考的事實，以及優先招募的幹員
TIPS = {
    "歲的界園志異": (
        "電弧（畫面文字「电弧」）是六星輔助，在界園有專屬加成：招募希望消耗較低、召喚物更強、每到新的一層再增強。"
        "優先選有輔助招募券的組合或獎勵，再用輔助券招募電弧。自己的電弧練度不足時，可從助戰選滿練的電弧。"
        "「特勤分队」會自帶電弧，選了它就不必再用助戰抓電弧，可把助戰留給主力輸出。"),
    "沉淪者的黑流樹海": (
        "機械師（畫面文字「机械师」）是六星重裝，黑流樹海的主題特勤幹員，他的結構性原理在這個主題持續時間無限。"
        "優先選有重裝招募券的組合或獎勵，再用重裝券招募機械師。自己的練度不足時，可從助戰選。"
        "機械師精英化 2 後，「特勤分队」會自帶他。"),
}
# 幹員技能的已查證資料與平常的選擇；其他幹員由 DeepSeek 依常識與過去成績判斷
SKILLS = {
    "电弧": {"usual": 2, "about": {
        1: "律動線：自身與召喚物防禦提升並獲得屏障，召喚物放近戰位。適合需要擋人、怕守不住時",
        2: "環形鱗地：自身與召喚物攻擊提升，召喚物持續向前方發射更多、更遠的子彈，放近戰位。平常首選，適合敵人沿直線走的地圖",
        3: "手牽手：攻擊大幅提升，使敵人停頓、減速並更怕法術，召喚物放遠程位。需要精英化 2，適合有高台、敵人血厚時"}},
}
NODES = ["紧急作战", "作战", "不期而遇", "诡意行商", "安全的角落", "幕间余兴", "古堡馈赠", "得偿所愿",
         "兴致盎然", "误入奇境", "指点迷津", "失与得", "先行一步", "拾遗", "传说"]

SYSTEM = """你在操作《明日方舟》集成戰略。你看不到圖片，只有文字辨識結果。
快速選一個最合理的動作就好，不必考慮所有可能。做錯或沒反應，下一步會告訴你，到時再換。
action：
- click：target 填 clickable 的編號
- blank：點空白處，用在看完就繼續的展示畫面
- key：target 只能是 ESC、SPACE、E、Q、F
- wait：等畫面變化
「✓ 確認按鈕」用來確認並繼續；沒有其他事要選時就按它。「按鈕」優先於「文字」，（灰暗）通常不能按。
info 和 notes 只供參考，不能點。feedback 有內容時，一定要換別的做法。
facts 是已查證的資料。player_votes 是玩家的意見，video_notes 是攻略影片的心得，都只當參考。
reason 用繁體中文，15 字以內。"""

ACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "reason": {"type": "string", "maxLength": 40},
        "action": {"type": "string", "enum": ["click", "key", "blank", "wait"]},
        "target": {"type": "string"},
    },
    "required": ["reason", "action", "target"],
}
LESSON_SCHEMA = {
    "type": "object",
    "properties": {"lessons": {"type": "array", "items": {"type": "string"}}},
    "required": ["lessons"],
}


DEPLOY_SYSTEM = """你在《明日方舟》作戰中，負責決定下一位要部署的幹員。遊戲通常已暫停。
你看不到圖片。slots 是費用足夠的幹員（只知道費用），deployed 是已部署的位置種類。
player_votes 是玩家對你先前思路的評價，只是參考，可能有誤，學習其中的判斷方式就好。
zone 選一個：
- door：藍門前，阻擋快要進門的敵人。還沒有人守藍門，或 emergency 為 true 時必選
- front：靠近紅門，提早攔截
- rear：藍門旁稍後方，適合輸出與治療
- skill：不部署，讓已部署的幹員開技能。敵人很多或快守不住，而且已有幹員在場時選
- wait：先不部署，只有已經守住藍門時才能選
通常先放低費幹員守藍門，再補輸出。reason 用繁體中文，25 字以內。"""
DEPLOY_SCHEMA = {
    "type": "object",
    "properties": {"reason": {"type": "string"},
                   "slot": {"type": "integer"},
                   "zone": {"type": "string", "enum": ["door", "front", "rear", "skill", "wait"]}},
    "required": ["reason", "slot", "zone"],
}
PREP_SYSTEM = """你在《明日方舟》集成戰略，準備出戰，要為隊伍選技能。
map 是剛才看過的演示地圖與關卡說明，那只是示意圖，不能操作。team 是隊員、可用技能、目前選的技能與資料。
想想每個技能在這張地圖的作用：要擋住路線、遠程輸出、減速還是治療；敵人路線長短、紅門離藍門多遠。
- facts 是已查證的資料，usual 是平常的首選；沒有特別理由就用平常的首選
- history 是過去的成績，只試過一次的不可靠
- 不熟悉的幹員就維持 now，不要亂改或編造技能效果
skills 依 team 的順序，填每位要用第幾技能。reason 用繁體中文，60 字以內，說明技能在這張地圖的作用。"""
PREP_SCHEMA = {
    "type": "object",
    "properties": {"reason": {"type": "string"}, "skills": {"type": "array", "items": {"type": "integer"}}},
    "required": ["reason", "skills"],
}
RECRUIT_SYSTEM = """你在《明日方舟》集成戰略選擇要招募的幹員。cards 是希望足夠的人選。
- 練度最重要：精英化與等級越高越強。精英 0、等級 1 代表沒練過，幾乎沒有戰力，除非別無選擇不要選
- 練度相近時，再看星級、希望消耗，以及隊伍還缺什麼
- try_new 為 true 時，可以在練度夠的人選中，選 used 裡較少用過的
player_votes 是玩家對你先前思路的評價，只是參考，可能有誤。
choice 填編號。reason 用繁體中文，30 字以內，說明練度與理由。"""
RECRUIT_SCHEMA = {
    "type": "object",
    "properties": {"reason": {"type": "string"}, "choice": {"type": "integer"}},
    "required": ["reason", "choice"],
}
ZONES = {"door": "藍門前", "front": "靠近紅門", "rear": "藍門後方"}
METHOD_SCHEMA = {
    "type": "object",
    "properties": {"method": {"type": "string"}},
    "required": ["method"],
}


class Handback(Exception):
    """停止操作，把控制權還給玩家。"""


class ModelTrouble(Handback):
    """Ollama 執行失敗，例如記憶體不足。"""


COMBO_WORDS = {simple(name): jobs for name, jobs in COMBOS.items()}


class TooSlow(ValueError):
    """模型超過時間還沒想好。"""


class ScreenChanged(ValueError):
    """思考期間畫面變了，原本的想法不適用。"""


class Hurry(TooSlow):
    """玩家覺得想太久、沒有意義，要它直接決定。"""


class Rethink(ValueError):
    """玩家不認同正在想的思路，重新想一次。"""


class Finished(Handback):
    """真正該結束的情況：玩家停止、時間到、目標完成。其他情況都要繼續想辦法。"""


class UserBusy(Handback):
    """玩家正在操作滑鼠或鍵盤，先待機。"""


def partial_reason(text):
    """從還沒寫完的 JSON 取出 reason，用來即時顯示想法。"""
    match = re.search(r'"reason"\s*:\s*"((?:[^"\\]|\\.)*)', text)
    return match.group(1).replace("\\n", " ").replace('\\"', '"') if match else ""


def _receive(link, body, lines):
    """在另一個執行緒接收回覆，主流程才不會被模型卡住。"""
    try:
        link.request("POST", "/api/chat", json.dumps(body).encode("utf-8"),
                     {"Content-Type": "application/json", "Connection": "close"})
        reply = link.getresponse()
        if reply.status != 200:
            raw = reply.read(4000).decode("utf-8", "replace")
            try:
                raw = str(json.loads(raw).get("error", raw))
            except (ValueError, AttributeError):
                pass
            lines.put(("status", (reply.status, raw.strip())))
            return
        for line in reply:
            if line.strip():
                lines.put(("line", line))
        lines.put(("end", None))
    except (OSError, HTTPException, ValueError, AttributeError):
        lines.put(("lost", None))
    finally:
        link.close()


def tokens(text):
    """粗略估計長度：中文一字約 1，其他約 0.35。"""
    return sum(1 if ord(c) > 0x2E7F else 0.35 for c in text)


def fit(data, budget, order):
    """資料太長時，依 order 的順序把較不重要的欄位減半，直到放得進記憶長度。"""
    data = dict(data)
    for _ in range(60):
        text = json.dumps(data, ensure_ascii=False)
        if tokens(text) <= budget:
            return text
        key = next((k for k in order if data.get(k)), None)
        if not key:
            return text
        value = data[key]
        if isinstance(value, dict):
            data[key] = dict(list(value.items())[:len(value) // 2])
        elif key in ("log", "recent", "lessons"):  # 留下較新的
            data[key] = value[len(value) - len(value) // 2:]
        else:
            data[key] = value[:len(value) // 2]
    return text


class Relief:
    """Ollama 記憶體不足時逐步減輕負擔，直到這次程式關閉。"""
    ctx = None    # 縮短後的記憶長度
    layers = None  # 放在顯示卡的層數；None 由 Ollama 決定
    fails = 0
    missing = 0  # 連續幾次找不到 llama-server


class Load:
    """「自動」：看 DeepSeek 還有沒有餘力，決定看幾次畫面、給多少資料。"""
    auto = False
    thinking = False
    speed = None  # 最近一次想了幾秒
    free = staticmethod(lambda: None)  # 系統還能分配幾 GB；不知道時回傳 None

    @classmethod
    def level(cls):
        """0 吃緊、1 普通、2 有餘力。"""
        free = cls.free()
        if Relief.fails or Relief.ctx or Relief.layers is not None or (free is not None and free < 3) or (
                cls.speed or 0) > 45:
            return 0
        return 2 if cls.speed is not None and cls.speed < 15 and (free is None or free > 6) else 1

    @classmethod
    def fps(cls):
        level = cls.level()
        if cls.thinking:  # 想的時候把電腦讓給 DeepSeek，只留意畫面有沒有變
            return 1 if level == 0 else 2
        return (2, 4, 5)[level]

    @classmethod
    def share(cls):
        """補充資料可以用掉多少空間。必要的資料一定會給。"""
        return (0.45, 0.7, 1.0)[cls.level()] if cls.auto else 1.0


def real_ctx(ctx):
    return min(ctx, Relief.ctx) if Relief.ctx else ctx


def explain(code, message):
    """把 Ollama 的錯誤說成看得懂的原因。"""
    low = message.lower()
    if "binary not found" in low:
        return f"Ollama 安裝不完整，缺少 llama-server.exe，請重新安裝 Ollama（{code}：{message[:80]}）"
    if "system memory" in low or "requires more" in low:
        why = "電腦記憶體（RAM）不足，模型載入不了"
    elif "cuda" in low or "vram" in low or "gpu" in low:
        why = "顯示卡記憶體不足或顯示卡出錯"
    elif "memory" in low or "alloc" in low:
        why = "記憶體不足"
    elif "terminated" in low or "exit status" in low or "runner" in low or "eof" in low:
        why = "模型程式中途當掉，通常是記憶體不足"
    elif "busy" in low or "queue" in low or code == 503:
        why = "Ollama 正在忙"
    else:
        why = "Ollama 執行失敗"
    return f"{why}（{code}：{message[:160] or '沒有說明'}）"


def unload(model):
    """請 Ollama 釋放模型占用的記憶體。"""
    link = HTTPConnection(*OLLAMA, timeout=10)
    try:
        link.request("POST", "/api/generate", json.dumps({"model": model, "keep_alive": 0}).encode("utf-8"),
                     {"Content-Type": "application/json"})
        link.getresponse().read()
    except (OSError, HTTPException):
        pass
    finally:
        link.close()


def ease(model, message):
    """第一次失敗先重試；再失敗就卸載模型並減輕負擔。回傳做了什麼。"""
    if "binary not found" in message.lower():  # 和記憶體無關，減輕負擔沒有用；可能正在更新，先等幾次
        Relief.missing += 1
        if Relief.missing >= 5:
            Relief.missing = 0
            raise Finished("Ollama 缺少 llama-server.exe，DeepSeek 無法啟動。請到 ollama.com/download 重新安裝，"
                           "直接安裝就好，不要先解除安裝")
        return "可能正在更新，稍等後重試"
    Relief.fails += 1
    if Relief.fails % 2:
        return "稍等後重試"
    unload(model)
    low = message.lower()
    if "cuda" in low or "vram" in low:
        Relief.layers = 24 if Relief.layers is None else max(0, Relief.layers - 12)
        return f"改成只用顯示卡跑 {Relief.layers} 層，其他交給 CPU"
    if Relief.ctx is None:
        Relief.ctx = 3072
        return "已釋放模型，記憶長度暫時縮短為 3072"
    return "已釋放模型，重新載入"


def ask_ollama(model, system, user, schema, on_text=None, cancel=None, ctx=4096):
    """詢問本機模型，並記下花了多久。"""
    began, Load.thinking = time.time(), True
    try:
        answer = _ask(model, system, user, schema, on_text, cancel, ctx)
        Load.speed = time.time() - began
        return answer
    except TooSlow:
        Load.speed = time.time() - began
        raise
    finally:
        Load.thinking = False


def _ask(model, system, user, schema, on_text, cancel, ctx):
    """cancel 被設定時立刻中斷，不等模型說完。"""
    body = {"model": model, "stream": True, "think": False, "format": schema,
            # 作戰時限制長度，避免想太久；模型留在記憶體 30 分鐘，不必重新載入
            "options": {"temperature": 0.1, "num_ctx": real_ctx(ctx),
                        **({} if Relief.layers is None else {"num_gpu": Relief.layers}),
                        "num_predict": 120 if schema in (DEPLOY_SCHEMA, RECRUIT_SCHEMA, ACTION_SCHEMA) else 600},
            "keep_alive": "30m",
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]}
    cancel = cancel or threading.Event()
    limit, busy = getattr(on_text, "limit", None), getattr(on_text, "busy", None)
    changed, hurry = getattr(on_text, "changed", None), getattr(on_text, "hurry", None)
    deadline = time.time() + limit if limit else None
    text = ""
    for _ in range(2):
        link, lines = HTTPConnection(*OLLAMA, timeout=300), queue.Queue()
        threading.Thread(target=_receive, args=(link, dict(body), lines), daemon=True).start()
        retry = False
        try:
            while True:
                if cancel.is_set():
                    raise Finished("玩家停止")
                if deadline and time.time() > deadline:
                    raise TooSlow("想太久")
                if hurry and hurry():
                    raise Hurry("玩家覺得想太久")  # 還沒說出任何想法時也有效
                if busy and busy():
                    raise UserBusy("玩家正在操作")  # 不等模型說完，立刻待機
                if changed and changed():
                    raise ScreenChanged("畫面已經改變")  # 想的是舊畫面，重新看
                try:
                    kind, value = lines.get(timeout=0.1)
                except queue.Empty:
                    continue
                if kind == "end":
                    break
                if kind == "lost":
                    raise Handback("連不上 Ollama，請確認它已開啟")
                if kind == "status":
                    code, message = value
                    if code == 404:
                        raise Finished(f"找不到模型 {model}，請先下載")
                    if code == 400 and "think" in message.lower() and "think" in body:
                        del body["think"]  # 有些模型不支援這個選項
                        retry = True
                        break
                    raise ModelTrouble(f"{explain(code, message)}。{ease(model, message)}")
                part = json.loads(value)
                if "error" in part:
                    raise ModelTrouble(f"{explain(500, str(part['error']))}。{ease(model, str(part['error']))}")
                Relief.fails = Relief.missing = 0
                text += part.get("message", {}).get("content", "")
                if on_text:
                    on_text(partial_reason(text))
        finally:  # 中斷連線，Ollama 也會跟著停止產生
            if link.sock:
                try:
                    link.sock.shutdown(2)
                except OSError:
                    pass
        if not retry:
            break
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


def gap(a, b):
    """兩張縮圖的平均差異（0 到 255）。"""
    a, b = base64.b64decode(a), base64.b64decode(b)
    return sum(abs(p - q) for p, q in zip(a, b)) / len(a) if a and len(a) == len(b) else 255.0


def same_map(a, b):
    """只比對戰場，不管下方的幹員列。"""
    a, b = base64.b64decode(a), base64.b64decode(b)
    cut = len(a) * 5 // 6
    return cut > 0 and len(a) == len(b) and sum(
        abs(p - q) for p, q in zip(a[:cut], b[:cut])) / cut < 14


def contrast(thumb):
    """畫面的明暗差異；接近 0 是單一顏色，通常是載入中的黑屏或白屏。"""
    data = base64.b64decode(thumb)
    mean = sum(data) / len(data)
    return sum(abs(p - mean) for p in data) / len(data)


def speed_label(items, size):
    """右上角的速度顯示：1X 或 2X。"""
    for it in items:
        text = it["text"].upper().replace(" ", "").replace("×", "X")
        if text in ("1X", "2X") and it["x"] > size[0] * 0.65 and it["y"] < size[1] * 0.25:
            return text
    return ""


def same_battle(a, b):
    a, b = base64.b64decode(a), base64.b64decode(b)
    if len(a) != len(b) or not a:
        return False
    cut = len(a) * 5 // 6  # 下方是幹員列，分開比對

    def part(x, y):
        return sum(abs(p - q) for p, q in zip(x, y)) / len(x)
    return part(a[:cut], b[:cut]) < 14 and part(a[cut:], b[cut:]) < 14


def differs(old, new):
    """兩次讀到的文字是否真的不同。背景會動時，同一行字常會讀成略有差異，不能算變化。

    回傳 0 沒變、1 只多或少了一段字、2 確實變了。"""
    a, b = ({simple(i["text"]) for i in items} for items in (old, new))
    gone, came = a - b, b - a
    for x in sorted(gone):
        twin = next((y for y in came if min(len(x), len(y)) >= 4 and re.findall(r"\d+", x) == re.findall(r"\d+", y)
                     and SequenceMatcher(None, x, y).ratio() >= 0.75), None)
        if twin:
            gone = gone - {x}
            came = came - {twin}
    count = len(gone) + len(came)
    return 2 if count >= 2 or (count and max(len(a), len(b)) < 8) else count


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
def recruit_cards(items, size):
    """讀出招募介面的幹員卡：名字、是否進階、希望消耗。練度由 Agent.rate_cards 補上。"""
    width, height = size
    cards = []
    for tag in items:
        kind = simple(tag["text"])
        if kind not in ("招募", "进阶"):
            continue
        cost, name = None, None
        for it in items:
            dx, dy = abs(it["x"] - tag["x"]) / width, (it["y"] - tag["y"]) / height
            text = simple(it["text"])
            if text.isdecimal() and dx < 0.035 and 0.012 < dy < 0.045:
                cost = int(text)
            elif not text.isdecimal() and dx < 0.06 and 0.045 < dy < 0.085 and (
                    name is None or dx < abs(name["x"] - tag["x"]) / width):
                name = it
        if name:
            cards.append({**name, "tag": [tag["x"], tag["y"]], "advance": kind == "进阶", "cost": cost,
                          "show": f"{name['text']}（{'進階' if kind == '进阶' else '招募'}，"
                                  f"希望 {'?' if cost is None else cost}）"})
    return cards


def hope_left(items, size):
    """上方的剩餘希望；讀不到時回傳 None。"""
    label = next((i for i in items if "希望" in simple(i["text"]) and i["y"] < size[1] * 0.1), None)
    if not label:
        return None
    for it in sorted(items, key=lambda i: i["x"]):
        if it["x"] >= label["x"] and abs(it["y"] - label["y"]) < size[1] * 0.03:
            digits = re.findall(r"\d+", it["text"])
            if digits:
                n = digits[0]
                half = len(n) // 2  # 「6◂6」可能連在一起讀成 66
                return int(n[:half] if half and n[:half] == n[half:] else n)
    return None


def clean(do):
    """只留下動作本身，用來比對與儲存。"""
    return {k: do[k] for k in ("text", "pos", "key") if k in do}


def same_action(a, b):
    if "pos" in a and "pos" in b:
        return abs(a["pos"][0] - b["pos"][0]) + abs(a["pos"][1] - b["pos"][1]) < 0.03
    return clean(a) == clean(b)


class Formulas:
    """把有效的操作存成「畫面 → 動作」，下次不必再問模型。"""

    def __init__(self, data=None):
        self.data = data if isinstance(data, dict) else {}
        for theme in self.data.values():  # 舊版的對照表不完整，重新轉換
            for step in theme["steps"]:
                step["sig"] = sorted({simple(t) for t in step["sig"]})
                if "text" in step["do"]:
                    step["do"]["text"] = simple(step["do"]["text"])
            self.soften(theme)
            for step in theme["steps"]:  # 1.8.1 以前沒有分目標：只有存款和放棄探索能確定是刷錢
                if "text" in step["do"]:  # 對照表補字後，以前學的也要對得上
                    step["do"]["text"] = simple(step["do"]["text"])
                step["sig"] = [simple(x) for x in step["sig"]]
                if step["mode"] == "watch" and "aim" not in step:
                    text = step["do"].get("text", "")
                    step["aim"] = "money" if "quit" in step["do"] or "投资" in text or any(
                        w in text for w in GIVE_UP_WORDS) else "?"

    @staticmethod
    def soften(theme):
        """1.4.0 的評價太絕對（直接變成公式或禁止），改回參考意見。"""
        for v in [v for v in theme.get("votes", []) if "good" in v]:
            for step in list(theme["steps"]):
                if not same_action(step["do"], v["do"]):
                    continue
                if v["good"] and step["mode"] == "watch" and step["sig"] == v["sig"] and step["ok"] >= 3:
                    theme["steps"].remove(step)  # 由正讚產生的固定動作
                elif not v["good"] and similar(step["sig"], v["sig"]) >= 0.75:
                    step["bad"] = max(0, step["bad"] - step["ok"] - 2)
            good = v.pop("good")
            v.update(kind="ui", why="", up=int(good), down=int(not good))
        for a in theme.pop("avoid", []):
            theme.setdefault("spots", []).append({"map": a["map"], "to": a["to"], "score": -1})

    def of(self, theme):
        return self.data.setdefault(theme, {"steps": [], "battles": []})

    def find(self, theme, mode, sig, last, skip, strict=False):
        """找這個畫面的公式。示範只用同一個目標的；沒有時才用未分類的舊資料。"""
        best, best_score, aim = None, (False, 0.0), "money" if mode == "money" else "clear"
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
            known = step["mode"] == mode or step.get("aim") == aim
            if not known and (strict or step.get("aim", "?") != "?"):
                continue  # 另一個目標的玩法，不混用
            score = known, score + 0.15 * (step["last"] == last) + 0.05 * (step["mode"] == mode)
            if score > best_score:
                best, best_score = step, score
        return best

    def learn(self, theme, mode, sig, last, do, aim=None):
        if len(sig) < 2:  # 文字太少，無法可靠辨認
            return
        steps = self.of(theme)["steps"]
        for step in steps:
            if (step["do"] == do and step["mode"] == mode and step["last"] == last and step.get("aim") == aim
                    and similar(sig, step["sig"]) >= 0.85):
                step["ok"] += 1
                return
        steps.append({"mode": mode, "sig": sig, "last": last, "do": do, "ok": 1, "bad": 0,
                      **({"aim": aim} if aim else {})})
        if len(steps) > 400:
            steps.remove(min(steps[:-50], key=lambda s: s["ok"] - s["bad"]))

    def spoil(self, theme, sig, do):
        """這個動作重複做也離不開畫面：降低信任，避免照著公式打轉。"""
        for step in self.of(theme)["steps"]:
            if step["do"] == do and similar(sig, step["sig"]) >= 0.72:
                step["ok"] //= 2
                step["bad"] += 1

    def judge(self, theme, latest, good):
        """玩家對某個思路的評價。只累計正反次數當參考，不會變成固定動作，也不會禁止任何動作。"""
        data = self.of(theme)
        if latest.get("spot"):
            near = next((s for s in data.setdefault("spots", []) if same_map(s["map"], latest["map"])
                         and abs(s["to"][0] - latest["spot"][0]) + abs(s["to"][1] - latest["spot"][1]) < 0.045), None)
            if not near:
                near = {"map": latest["map"], "to": latest["spot"], "score": 0}
                data["spots"] = data["spots"][-60:] + [near]
            near["score"] = max(-3, min(3, near["score"] + (1 if good else -1)))
        votes, do = data.setdefault("votes", []), clean(latest.get("do") or {})
        vote = next((v for v in votes if v["kind"] == latest["kind"] and v["did"] == latest["did"]
                     and similar(v["sig"], latest["sig"]) >= 0.75 and (do or v["why"] == latest["why"])), None)
        if vote:
            votes.remove(vote)  # 移到最後，代表最近評價過
        else:
            vote = {"kind": latest["kind"], "sig": latest["sig"], "do": do, "did": latest["did"], "up": 0, "down": 0}
        vote["why"] = latest["why"][:80] or vote.get("why", "")
        vote["up" if good else "down"] += 1
        data["votes"] = (votes + [vote])[-200:]

    def slow(self, theme, kind, sig, change=0):
        """玩家在類似畫面表示「想太久」的次數，0 到 3；用來縮短下次的思考。"""
        records = self.of(theme).setdefault("slow", [])
        found = next((r for r in records if r["kind"] == kind and (r["sig"] == sig or similar(r["sig"], sig) >= 0.6)), None)
        if change and not found:
            found = {"kind": kind, "sig": sig[:25], "n": 0}
            records.append(found)
            del records[:-100]
        if change:
            found["n"] = max(0, min(3, found["n"] + change))
        return found["n"] if found else 0

    def vote_score(self, theme, sig, do):
        """這個畫面做這個動作的評價：正讚減倒讚，最多正負 3。"""
        total = sum(v["up"] - v["down"] for v in self.of(theme).get("votes", [])
                    if v["do"] and same_action(v["do"], do) and similar(v["sig"], sig) >= 0.75)
        return max(-3, min(3, total))

    def advice(self, theme, kind, sig, limit=6):
        """給模型參考的評價，和目前畫面越像、越近期的越優先。"""
        votes = [v for v in self.of(theme).get("votes", []) if v["kind"] == kind and v["up"] != v["down"]]
        votes = sorted(enumerate(votes), key=lambda x: (round(similar(x[1]["sig"], sig), 1), x[0]))[-limit:]
        out = []
        for _, v in reversed(votes):
            good, times = v["up"] > v["down"], abs(v["up"] - v["down"])
            where = "、".join(v["sig"][:3])
            out.append(f"{'認同' if good else '不認同'}（{times} 次）"
                       + (f"｜畫面：{where}" if where else "") + f"｜想法：{v['why'] or '無'}｜做法：{v['did']}")
        return out

    def touch(self, theme, text, worked=None):
        """某段文字點下去有沒有反應的經驗，用來修正「是不是按鈕」的判斷。"""
        records = self.of(theme).setdefault("touch", {})
        if worked is not None:
            record = records.setdefault(text, [0, 0])
            record[0 if worked else 1] += 1
            while len(records) > 500:
                records.pop(next(iter(records)))
        return records.get(text, [0, 0])

    def dim_record(self, theme, worked=None):
        """點灰暗文字的經驗：試過幾次、有效幾次。"""
        record = self.of(theme).setdefault("dim", {"tried": 0, "worked": 0})
        if worked is not None:
            record["tried"] += 1
            record["worked"] += bool(worked)
        return record

    def battle(self, theme, thumb, aim=None):
        """同一張地圖的打法：先用同一個目標的，沒有時其他目標的也能參考。"""
        found = [b for b in reversed(self.of(theme)["battles"])
                 if same_battle(b["map"], thumb) and not b.get("lost")]  # 扣過血的打法不重播
        return next((b for b in found if b.get("aim") == aim), found[0] if found else None)

    def tiles(self, theme, thumb):
        """同一張地圖上，玩家曾成功部署的位置與方向。"""
        out = []
        for b in self.of(theme)["battles"]:
            if not same_map(b["map"], thumb):
                continue
            drags = [e for e in b["events"] if "from" in e]
            for e, turn in zip(drags, drags[1:] + [None]):
                if e["from"][1] < 0.78 or e["to"][1] > 0.78:
                    continue
                aim = None
                if turn and abs(turn["from"][0] - e["to"][0]) + abs(turn["from"][1] - e["to"][1]) < 0.1:
                    aim = turn["to"]
                if aim and all(abs(t["to"][0] - e["to"][0]) + abs(t["to"][1] - e["to"][1]) > 0.03 for t in out):
                    out.append({"to": e["to"], "aim": aim})
        return out[:16]

    def add_battle(self, theme, thumb, events, speed="", lost=0, aim="?"):
        battles = self.of(theme)["battles"]
        if lost and self.battle(theme, thumb):
            return  # 已經有更好的打法
        battles[:] = [b for b in battles if b.get("aim", "?") != aim or not same_battle(b["map"], thumb)][-59:]
        battles.append({"map": thumb, "events": events, "speed": speed, "lost": lost, "aim": aim})

    def aims(self, theme):
        """示範的步驟各有幾個屬於刷錢、通關、未分類。"""
        out = dict.fromkeys(AIMS, 0)
        for step in self.of(theme)["steps"]:
            if step["mode"] == "watch":
                out[step.get("aim", "?")] += 1
        return out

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
        self.shots = True  # 按下的瞬間先截圖，才知道玩家當時看到什麼；作戰中不截
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def shot(self):
        if not self.shots or sum("shot" in e for e in self.events) >= 12:
            return {}
        try:
            return {"shot": self.win.capture()}
        except Handback:
            return {}

    def loop(self):
        down, start, held = False, None, set(KEYS)
        while not self.done.wait(0.008):
            if not self.win.is_front() or getattr(self.win, "acting", False):  # 不記大肥魚自己的操作
                down, start = False, None
                continue
            now, pressed = time.time(), self.win.key_down(1)
            if pressed and not down:
                pos = self.win.cursor()
                start = (now, pos, self.shot()) if pos else None
            elif down and not pressed and start:
                end = self.win.cursor()
                if end:
                    self.events.append({"t": start[0], "from": start[1], "to": end,
                                        "dur": round(now - start[0], 3), **start[2]})
                start = None
            down = pressed
            for name, vk in KEYS.items():
                if self.win.key_down(vk):
                    if name not in held:
                        self.events.append({"t": now, "key": name, **self.shot()})
                    held.add(name)
                else:
                    held.discard(name)

    def take(self, before=None):
        """取出記錄；before 之後的留到下次。"""
        got = list(self.events)
        out = [e for e in got if before is None or e["t"] + e.get("dur", 0) < before]
        for e in out:
            self.events.remove(e)
        return out

    def close(self):
        self.done.set()


# 代理 ----------------------------------------------------------------------
class Agent:
    """一次交接：從按下快捷鍵到交還控制權。"""
    level_set = None  # 這次已經調好的 (主題, 難度)，遊戲會記住，不必每輪重調

    def __init__(self, win, read, ask, cfg, lessons, formulas, stop, plays=None,
                 say=print, think=lambda t: None, delay=0.35, thumb=thumbnail, tap=Tap,
                 icons=find_icons, moving=moved, busy=lambda: False,
                 back=find_back, ready=start_ready, doors=find_doors, tiles=green_tiles,
                 motion=motion_near, keep_shot=lambda image, name: None,
                 dims=dim_flags, show=lambda image, items, mark: None,
                 rank=card_rank, levels=card_levels, scan=None, sort=classify, peek=lambda: None, slots=skill_slots,
                 ticks=find_ticks):
        self.win, self.read, self.ask, self.cfg = win, read, ask, cfg
        self.lessons, self.formulas, self.stop = lessons, formulas, stop
        self.say, self.think, self.delay = say, think, delay
        self.thumb, self.new_tap, self.find_icons, self.moving = thumb, tap, icons, moving
        self.busy, self.tap, self.voucher = busy, None, ""
        self.find_back, self.start_ready = back, ready
        self.find_doors, self.find_tiles, self.motion = doors, tiles, motion
        self.rank, self.levels = rank, levels
        # scan 只重讀變化處；peek 是背景最新的截圖；sort 分辨按鈕、資訊與說明
        self.scan = scan or (lambda image, full=False, hud=False: self.read(image))
        self.sort, self.peek, self.rechecks = sort, peek, 0
        self.full_ctx = cfg.get("num_ctx") or 4096
        self.scouted, self.map_info, self.prepared = None, {}, False  # 出戰前：看過的關卡、地圖資訊、技能是否選好
        self.slots, self.find_ticks = slots, ticks
        self.undecided, self.sorting = [], []
        self.video_notes = []  # 從攻略影片整理的心得
        self.weak, self.here = False, 0  # 上次只差一段字；在同一個畫面停留幾步
        self.dims, self.show, self.mark = dims, show, None  # 灰暗判斷；給玩家看的畫面；上次點的位置
        self.latest, self.votes, self.sig, self.battle_score = None, [], [], 0
        self.tireless, self.trouble, self.units, self.shift = True, 0, [], [0.0, 0.0]
        limit = cfg.get("max_minutes")
        self.deadline = time.time() + limit * 60 if limit else None
        self.rethink = False  # 玩家不認同正在想的思路
        self.asking, self.hurry = None, False  # 正在問的題目；玩家覺得想太久
        self.keep_shot, self.expect_battle = keep_shot, False  # 保留戰鬥截圖；剛按下開始行動
        self.quiet, self.go_back = 0, False  # 多少步沒有實際進展；下一步要不要返回
        self.dead, self.counts, self.feedback = set(), {}, ""  # 這個畫面點了沒用的地方
        self.theme, self.mode = cfg["theme"], cfg["mode"]
        self.log, self.last, self.runs = [], "", 0
        self.used = set()  # 這個畫面已試過而沒有效果的公式
        self.deposits, self.deposit_misses, self.stuck = 0, 0, 0
        self.plays = plays or Plays()
        self.asked_here = 0  # 在同一個畫面問過模型幾次
        self.rescues, self.rescue_limit = 0, 8  # 自己想辦法的次數；用完才交還
        self.places, self.place = [], -1  # 看過的畫面
        self.trail, self.banned, self.steps, self.spins = [], {}, 0, 0
        self.new_run()

    def new_run(self):
        """每一輪重新開始記錄選擇。"""
        self.route, self.nodes, self.began = [], 0, time.time()
        self.deposits = self.deposit_misses = self.refreshes = 0
        self.got_star, self.squad, self.tried = False, "", set()
        self.fights = 0
        self.level_done, self.level_tries = False, 0
        self.combo, self.lost_pick = "", set()  # 這輪選的招募組合；找不到的指定項目

    # 共用
    def vote(self, good):
        """玩家按下正讚或倒讚。回傳被評價的動作名稱，沒有動作則回傳空字串。"""
        latest = self.latest
        if not good and self.too_long():  # 想了很久才按倒讚：嫌的是拖太久，不是那個想法
            asking = self.asking
            self.votes.append((False, {"kind": asking["kind"], "sig": asking["sig"], "did": "想太久", "why": "", "slow": True}))
            return "想太久"
        if not latest:
            return ""
        self.votes.append((good, latest))
        return latest["why"][:30] or latest["did"]

    def too_long(self):
        """這一題是不是已經想了很久。"""
        asking = self.asking
        return bool(asking) and time.time() - asking["at"] >= asking["patience"]

    def hurried(self):
        self.count_votes()
        hurry, self.hurry = self.hurry, False
        return hurry

    def question(self, kind, limit, system, prompt, schema, live):
        """問 DeepSeek 一題。玩家在類似畫面嫌過太久，就少給一點時間。"""
        sig = list(self.sig) if kind == "ui" else []
        limit = max(min(limit, 12), limit * (1, 0.6, 0.4, 0.3)[self.formulas.slow(self.theme, kind, sig)])
        live.limit, live.busy, live.hurry = limit, self.busy, self.hurried
        self.hurry = False
        self.asking = {"at": time.time(), "patience": min(20, limit / 2), "kind": kind, "sig": sig}
        try:
            return self.ask(self.cfg["model"], system, prompt, schema, live)
        finally:
            self.asking = None

    def consider(self, kind, text):
        """模型正在想：玩家可以直接評價目前的思路。不認同就停下來重新想一次。"""
        self.guard()
        if self.hurried():
            raise Hurry("玩家覺得想太久")
        if self.rethink:
            self.rethink = False
            raise Rethink("玩家不認同這個思路")
        if text:
            self.latest = {"kind": kind, "sig": self.sig if kind == "ui" else [], "do": None,
                           "did": "還在想", "why": text, "thinking": True}

    def count_votes(self):
        while self.votes:
            good, latest = self.votes.pop(0)
            if latest.get("slow"):
                self.formulas.slow(self.theme, latest["kind"], latest["sig"], 1)
                self.hurry = True
                self.say("玩家覺得想太久、沒有意義，直接決定")
                self.log.append({"screen": latest["sig"][:25], "did": "思考", "reason": "",
                                 "result": "玩家覺得想太久、沒有意義；類似畫面要快點決定"})
                continue
            if good and latest.get("thinking") and self.formulas.slow(self.theme, latest["kind"], latest["sig"]):
                self.formulas.slow(self.theme, latest["kind"], latest["sig"], -1)  # 認同這段思考，恢復一些時間
            self.formulas.judge(self.theme, latest, good)
            if latest["kind"] == "battle":
                self.battle_score += 1 if good else -1
            self.rethink = not good and latest.get("thinking", False) and latest is self.latest
            self.say(f"玩家{'認同' if good else '不認同'}：{latest['why'][:40] or latest['did']}")
            self.log.append({"screen": latest["sig"][:25], "did": latest["did"], "reason": latest["why"],
                             "result": f"玩家{'認同' if good else '不認同'}這個思路（參考，可能誤按）"})

    def guard(self):
        self.count_votes()
        if self.stop.is_set():
            raise Finished("玩家停止")

    @property
    def ctx(self):
        return real_ctx(self.full_ctx)

    def room(self, system):
        """題目可以用多少空間。設為自動時，DeepSeek 沒有餘力就少給補充資料。"""
        return int((self.ctx - 700 - tokens(system)) * Load.share())

    def check_time(self):
        """玩家設定的最高思考時間。戰鬥中不檢查，打完那場才停。"""
        if self.deadline and time.time() > self.deadline:
            raise Finished("到了你設定的最高思考時間")

    def keep_going(self, reason):
        """遇到困難不停下：清掉走不通的紀錄，等一下再換方法。"""
        self.trouble += 1
        self.say(f"遇到困難（{reason}），換個方法繼續")
        self.dead, self.counts, self.used, self.trail, self.banned = set(), {}, set(), [], {}
        self.stuck = self.rescues = self.asked_here = self.quiet = self.spins = 0
        self.go_back = "（5" not in reason and "Ollama" not in reason  # 模型的問題和畫面無關，不必返回
        rest = min(2 * self.trouble, 20) if self.delay else 0
        if self.trouble == 6 and not self.go_back and "llama-server" not in reason:
            self.say("模型一直載入失敗。建議關掉其他程式，或把模型改成 deepseek-r1:8b")
        if reason.startswith("畫面出現"):
            self.think("這是付款相關的畫面，我不會點，先關掉它")
            if self.win.is_front() and not self.busy():
                self.win.press(KEYS["ESC"])
        elif "視窗" in reason:
            self.think("等明日方舟回到最上層")
            while not self.win.is_front():
                self.guard()
                self.check_time()
                self.stop.wait(0.5)
        else:
            self.think(f"{reason}。休息 {rest} 秒，再換個方法想")
        end = time.time() + rest
        while time.time() < end:
            self.guard()
            self.stop.wait(0.3)
        self.check_time()

    def look(self, full=False, hud=False):
        """立刻拍一張並辨識。full 重讀整張；hud 只讀作戰資訊列。"""
        self.guard()
        self.image = self.win.capture()
        items = self.scan(self.image, full, hud)
        self.guard()
        self.sort(self.image, items)
        for it in items:
            hit, miss = self.formulas.touch(self.theme, simple(it["text"]))
            if it.get("kind") == "text" and hit > miss:
                it["kind"] = "button"  # 看起來像說明，但以前點了有反應
            elif it.get("kind") == "button" and miss >= 3 and not hit:
                it["kind"] = "text"
        for it, dim in zip(items, self.dims(self.image, items)):
            it["dim"] = dim
        self.show(self.image, items, self.mark)
        screen_check(items)
        return items

    def change_watch(self):
        """思考期間用：背景截圖持續約 1 秒和原本不同，就代表想的是舊畫面。最多連續打斷兩次。"""
        start, state = self.thumb(self.image), {"frame": None, "count": 0}

        def changed():
            frame = self.peek()
            if frame is None or frame is state["frame"] or self.rechecks >= 2:
                return False
            state["frame"] = frame
            state["count"] = state["count"] + 1 if gap(start, self.thumb(frame)) > 12 else 0
            return state["count"] >= 5
        return changed

    def settle(self, limit=2.0):
        """等過場動畫跑完。有些畫面背景一直在動，最多等 2 秒，不必等到完全靜止。"""
        self.stop.wait(self.delay)
        end, last = time.time() + limit, None
        while time.time() < end:
            self.guard()
            now = self.thumb(self.win.capture())
            if last is not None and gap(last, now) < 3:
                return
            last = now
            self.stop.wait(0.2 if self.delay else 0)

    @staticmethod
    def key_of(do):
        return json.dumps({k: do[k] for k in ("text", "pos", "key") if k in do}, sort_keys=True)

    def is_dead(self, do):
        key = self.key_of(do)
        return key in self.dead or self.banned.get((self.place, key), 0) > self.steps

    @staticmethod
    def on_map(items):
        return has(items, "目标生命值")

    def progress(self):
        """有實際進展：重新計算打轉與停滯。"""
        self.quiet = self.spins = self.trouble = 0

    def back_step(self, items, why):
        """按左上角返回上一步。戰鬥和地圖畫面不按。"""
        if self.fighting(items) or self.on_map(items):
            return None
        pos = self.find_back(self.image)
        if not pos or self.is_dead({"pos": pos}):
            return None
        self.think(why)
        self.perform({"pos": pos}, None)
        return None, "按左上角返回", why, "", {"pos": pos, "rule": "back"}

    def nav_rule(self, items):
        """出戰流程：地圖按「前往出發」，編隊按「開始行動」，走錯就返回。"""
        def press(why, name, pos, rule):
            if self.is_dead({"pos": pos}):
                return None
            self.think(why)
            self.perform({"pos": pos}, None)
            return None, f"點擊「{name}」", why, "", {"pos": pos, "rule": rule}
        if has(items, "初始招募") and self.recruit_done(items):
            self.got_star = True  # 已經招募過，不要再點幹員卡片
            step = press("三張招募券都用完了，從右邊進入關卡", "由此進入", ENTER_SPOT, "enter")
            if step:
                return step
        if has(items, "编队上限") or has(items, "快捷编队"):
            if has(items, "开始行动") or self.start_ready(self.image):
                if not self.prepared:
                    self.prepared = True
                    self.prepare_skills(items)
                step = press("隊伍準備好了，開始行動", "開始行動", START_SPOT, "start")
            else:
                step = self.back_step(items, "這裡只是編輯隊伍，不能出戰，返回上一步")
            if step:
                return step
        if self.go_back:
            self.go_back = False
            step = self.back_step(items, "一直沒有進展，返回上一步重新來")
            if step:
                return step
        if self.on_map(items) and any(has(items, w) for w in ("敌方情报", "READYTO", "前往出发")):
            stage = sorted(simple(i["text"]) for i in items if i["x"] > self.image.size[0] * 0.66
                           and i["y"] < self.image.size[1] * 0.5)
            if self.scouted is None or similar(stage, self.scouted) < 0.7:
                self.scouted, self.prepared = stage, False
                self.scout(items)
            return press("看過地圖了，前往出發", "前往出發", GO_SPOT, "go")
        return None

    @staticmethod
    def recruit_done(items):
        """初始招募頁面：招募券都變成幹員卡，右側出現入口。"""
        if any(simple(i["text"]).endswith("招募券") or simple(i["text"]) in ("招募", "继续招募") for i in items):
            return False
        words = [simple(i["text"]).upper() for i in items]
        cards = sum("OPERATOR" in w for w in words)
        return cards >= 3 or any(k in w for w in words for k in ("由此", "安全第一", "TICKET", "CRAVE"))

    def scout(self, items):
        """出發前打開演示地圖，記下藍門與紅門的位置，再點空白處退出。"""
        size, panel = self.image.size, self.image
        side = [i for i in items if i["x"] > size[0] * 0.66]
        notes = [i["text"] for i in side if len(i["text"]) >= 6 and i["y"] < size[1] * 0.5]
        names = [i["text"] for i in side if 2 <= len(i["text"]) < 8 and i["y"] < size[1] * 0.37]
        self.map_info = {"stage": names, "notes": notes[:5]}
        button = next((i for i in items if simple(i["text"]) == "地图" and i["y"] < size[1] * 0.7), None)
        if not button:
            return
        before = self.thumb(panel)
        self.think("先看一下地圖，這是演示用的，只看不操作")
        self.perform({"pos": [round(button["x"] / size[0] + 0.03, 3), round(button["y"] / size[1] + 0.045, 3)]}, None)
        self.settle(3)
        self.look(full=True)
        if gap(before, self.thumb(self.image)) < 4:
            self.say("地圖沒有打開，直接出發")
            return
        self.keep_shot(self.image, "map")
        doors = self.find_doors(self.image)
        blue, red = doors.get("blue"), doors.get("red")
        for key, door in (("藍門", blue), ("紅門", red)):
            if door:
                self.map_info[key] = place_name(door[0] * size[0], door[1] * size[1], size)
        if blue and red:
            far = ((blue[0] - red[0]) ** 2 + ((blue[1] - red[1]) * 0.56) ** 2) ** 0.5
            self.map_info["紅門到藍門"] = "很近" if far < 0.25 else "中等" if far < 0.5 else "很遠"
        self.say("看過演示地圖：" + ("、".join(f"{k}{v}" for k, v in self.map_info.items() if k not in ("stage", "notes"))
                                or "看不出藍門和紅門的位置"))
        for pos in ([0.5, 0.04], [0.06, 0.55], [0.5, 0.95]):  # 點空白處退出
            self.think("地圖看完了，點空白處退出")
            self.perform({"pos": pos}, None)
            self.settle(3)
            if gap(before, self.thumb(self.win.capture())) < 4:
                return
        self.say("地圖還沒關掉，等一下再處理")

    def read_team(self, items):
        """讀出編隊中的幹員與技能。"""
        size, team = self.image.size, []
        for it in items:
            text = simple(it["text"])
            if not (0.12 < it["y"] / size[1] < 0.9 and 1 < len(text) <= 8) or text in MENU_WORDS or text.isascii():
                continue
            skills = self.slots(self.image, it["x"] - it.get("w", 0) / 2, it["y"])
            if any(s["on"] for s in skills):
                team.append({"name": it["text"], "skills": skills})
        return team

    def prepare_skills(self, items):
        """出戰前思考每位幹員的技能在這張地圖的作用，需要時更換。"""
        team = self.read_team(items)
        choices = [m for m in team if len(m["skills"]) > 1]
        if not choices:
            self.say("沒有可以更換的技能" if team else "沒有讀到編隊中的技能，直接開始")
            return
        stats = self.plays.of(self.theme, self.mode)["stats"].get("技能", {})
        rows = []
        for m in choices:
            name = simple(m["name"])
            known = SKILLS.get(name, {})
            m["now"] = next(s["n"] for s in m["skills"] if s["on"])
            usual = known.get("usual")
            m["want"] = usual if any(s["n"] == usual for s in m["skills"]) else m["now"]
            past = {f"第{s['n']}技能": f"平均 {c['sum'] / c['n']:.1f}，{c['n']} 次" for s in m["skills"]
                    if (c := stats.get(f"{name}{s['n']}技能"))}
            rows.append({"name": m["name"], "can_use": [s["n"] for s in m["skills"]], "now": m["now"],
                         **({"usual": usual, "facts": {f"第{k}技能": v for k, v in known["about"].items()
                                                       if any(s["n"] == k for s in m["skills"])}} if known else {}),
                         **({"history": past} if past else {})})
        prompt = fit({"map": self.map_info, "team": rows, "all_members": [m["name"] for m in team],
                      "note": self.cfg.get("goal", "")[:100], "video_notes": self.hints(items, 3),
                      "player_votes": self.formulas.advice(self.theme, "ui", self.sig, 3)},
                     self.room(PREP_SYSTEM), ("video_notes", "player_votes", "all_members"))
        self.think("看隊伍的技能適不適合這張地圖，思考中…")

        def live(text):
            self.consider("ui", text)
            if text:
                self.think("選技能：" + text)
        try:
            reply = self.question("ui", 30, PREP_SYSTEM, prompt, PREP_SCHEMA, live)
            for m, n in zip(choices, reply["skills"]):
                if any(s["n"] == int(n) for s in m["skills"]):
                    m["want"] = int(n)
            self.say(f"選技能：{str(reply.get('reason', ''))[:80]}")
        except (UserBusy, Finished):
            self.prepared = False  # 回來後再想一次
            raise
        except (ValueError, KeyError, TypeError, Handback):
            self.say("沒有想出結果，用平常的技能")
        for m in choices:
            self.switch_skill(m)
            self.route.append(["技能", f"{simple(m['name'])}{m['want']}技能"])

    def switch_skill(self, member):
        """點選技能圖示，並確認真的換過去。"""
        if member["want"] == member["now"]:
            return
        slot = next(s for s in member["skills"] if s["n"] == member["want"])
        for _ in range(2):
            self.think(f"{member['name']}改用第 {member['want']} 技能")
            self.perform({"pos": slot["pos"]}, None)
            self.stop.wait(0.5 if self.delay else 0)
            for m in self.read_team(self.look(full=True)):
                if simple(m["name"]) == simple(member["name"]) and any(
                        s["on"] and s["n"] == member["want"] for s in m["skills"]):
                    self.say(f"{member['name']}已改用第 {member['want']} 技能")
                    return
        self.say(f"{member['name']}的技能沒有換成功，維持原本的")
        member["want"] = member["now"]

    def allow_again(self, do):
        key = self.key_of(do)
        self.dead.discard(key)
        self.counts.pop(key, None)

    def locate(self, items):
        """認出這是哪一個看過的畫面；沒有文字的畫面都算同一個。"""
        sig = self.sig = signature(items)
        self.quiet += 1
        if self.quiet >= 150:
            raise Handback("試了 150 步都沒有實際進展")
        if self.quiet % 25 == 0:
            self.say("很久沒有進展，返回上一步重新來")
            self.go_back = True
        if len(sig) < 2:
            self.place = -1
            return
        for i, old in enumerate(self.places):
            if similar(sig, old) >= 0.75:
                self.place = i
                return
        if len(self.places) < 60:
            self.quiet = 0  # 到了沒看過的畫面，也算進展
        self.places.append(sig)
        self.place = len(self.places) - 1

    def check_spin(self, do):
        """最近 12 步都在重複同樣幾個動作，就是在打轉：暫時禁用它們，逼自己換做法。"""
        if not do or "invest" in do:
            return
        self.trail = (self.trail + [(self.place, self.key_of(do))])[-12:]
        pairs = set(self.trail)
        if len(self.trail) < 12 or len(pairs) > 4:
            return
        self.spins += 1
        if self.spins > 4:
            raise Handback("換過好幾種做法，還是一直回到同樣的畫面")
        for pair in pairs:
            self.banned[pair] = self.steps + 20
        self.trail, self.go_back = [], True
        self.feedback = "你一直在同樣幾個畫面打轉。剛才那些做法已停用，請改用完全不同的選擇"
        self.say("發現自己在打轉，換一種做法")

    def blank_step(self, why):
        """點空白處，每次換一個位置，避開文字與圖示。"""
        width, height = self.image.size
        for pos in BLANKS:
            if self.is_dead({"pos": pos}):
                continue
            self.think(why)
            self.perform({"pos": pos}, None)
            return None, "點擊空白處", why, "", {"pos": pos}
        return None

    def reveal_rule(self, items):
        """展示幹員、獎勵或載入畫面：文字太少，看完點空白處就會繼續。"""
        texts = [simple(i["text"]) for i in items]
        showing = len(items) <= 10 and any(t.upper() in CLASS_WORDS for t in texts) and not (
            has(items, "招募") or has(items, "确认") or has(items, "编队"))
        tap = len(items) <= 12 and any(w in t for t in texts for w in TAP_WORDS) and not has(items, "确认")
        sig = signature(items)
        # 完全沒有文字，或只剩一段英文（美術字常只認得出英文名）
        empty = not sig or (len(sig) == 1 and sig[0].isascii())
        if not (showing or tap or empty):
            return None
        level = contrast(self.thumb(self.image))
        if not (showing or tap) and level < 2 and self.stuck < 2:
            self.think("畫面還在載入，等一下")
            self.stop.wait(1.5 if self.delay else 0)
            return None, "等待載入", f"畫面沒有內容（{level:.1f}）", "", None
        return self.blank_step("這是展示畫面，點空白處繼續")

    def rescue(self, items, reason):
        """不知道該做什麼時自己想辦法：圖示 → 返回 → 空白處 → 等待 → ESC。都不行才交還。"""
        self.rescues += 1
        if self.rescues > self.rescue_limit:
            raise Handback(reason or "試過各種方法，還是不知道下一步")
        self.say(f"不確定（{reason[:40]}），自己試試看")
        if self.rescues > 1 and not has(items, "确认招募"):
            step = self.back_step(items, "不確定下一步，先返回上一步")
            if step:
                return step
        icons = self.icon_choices(items)
        if icons:
            why = "不確定下一步，試試這個圖示"
            self.think(why)
            self.perform({"pos": icons[0]["pos"]}, None)
            return None, f"點擊{icons[0]['text']}", why, "", {"pos": icons[0]["pos"]}
        step = self.blank_step("不確定下一步，先點空白處看看")
        if step:
            return step
        if self.rescues % 2:
            self.think("先等等，看畫面會不會自己變化")
            self.stop.wait(2 if self.delay else 0)
            return None, "等待", "看畫面會不會變化", "", None
        if self.is_dead({"key": "ESC"}):
            raise Handback(reason or "試過各種方法，還是不知道下一步")
        self.think("都沒有反應，試著返回上一頁")
        self.perform({"key": "ESC"}, None)
        return None, "按 ESC", "返回上一頁重新找路", "", {"key": "ESC"}

    def track(self, items, after, do, changed):
        """記住哪些地方點了沒用，並告訴 DeepSeek 換地方。"""
        self.feedback = ""
        a, c = signature(items), signature(after)
        if similar(a, c) < 0.7 and (len(a) > 1 or len(c) > 1 or changed):
            self.dead, self.counts, self.rescues, self.asked_here = set(), {}, 0, 0  # 已經換到別的畫面
            return
        if not do or "invest" in do:
            return
        key = self.key_of(do)
        self.counts[key] = self.counts.get(key, 0) + 1
        if not changed or self.counts[key] >= 2:
            self.dead.add(key)
            if changed:
                self.formulas.spoil(self.theme, a, clean(do))  # 看似有變化，其實一直沒離開：不再當成公式
            self.feedback = f"剛才的動作 {self.counts[key]} 次都沒有離開這個畫面，請改點其他地方"
            self.say("剛才點的地方沒有反應，換個地方試")

    @property
    def deposit_done(self):
        return self.deposit_misses >= 2

    @property
    def quick(self):
        """玩家示範過的刷錢方式是「打完第幾場就退出」時，回傳場數；否則 0，照舊去商店存款。"""
        plan = self.formulas.of(self.theme).get("money")
        return plan["battles"] if self.mode == "money" and plan and not plan["invest"] else 0

    @property
    def leaving(self):
        """刷錢這一輪已經達成，可以放棄探索。其他模式永遠不行。"""
        return self.mode == "money" and (self.deposit_done or bool(self.quick and self.fights >= self.quick))

    def blocked(self, text):
        text = simple(text)
        if text in MENU_WORDS or any(w in text for w in BLOCK_WORDS):
            return True
        # 只有刷錢模式達成之後，才可以放棄探索
        return any(w in text for w in GIVE_UP_WORDS) and not self.leaving

    def clickable(self, items):
        out = [it for it in items if not self.blocked(it["text"])
               and not self.is_dead({"text": simple(it["text"])})]
        bright = [it for it in out if not it.get("dim")]
        record = self.formulas.dim_record(self.theme)
        if bright and record["tried"] >= 4 and not record["worked"]:
            return bright  # 學到了：灰暗的按了都沒用
        return bright + [it for it in out if it.get("dim")]

    def icon_choices(self, items):
        """可以嘗試的圖示按鈕，去掉已經試過沒用的。"""
        if any(w in simple(i["text"]) for i in items for w in GIVE_UP_WORDS) and \
                (has(items, "确定") or has(items, "确认")) and not self.leaving:
            return []  # 可能是放棄探索的確認視窗
        width, height = self.image.size
        out, ticks = [], self.find_ticks(self.image)
        others = [i for i in self.find_icons(self.image, items)
                  if not any(abs(i["x"] - t["x"]) < t["w"] and abs(i["y"] - t["y"]) < t["h"] for t in ticks)]
        for icon in ticks + others:  # ✓ 排在最前面
            pos = [round(icon["x"] / width, 2), round(icon["y"] / height, 2)]
            if self.on_map(items) and pos[1] > 0.88:
                continue  # 地圖下方是收藏品、幹員、編隊，按了不會前進
            if not self.is_dead({"pos": pos}):
                out.append({**icon, "pos": pos})
        return out

    def confirm_rule(self, items):
        """「你確定要這麼做？」：要按的是下方的 ✓，不是卡片上的文字。"""
        ask = next((i for i in items if "确定要这么做" in simple(i["text"])), None)
        if not ask:
            return None
        wide = ask.get("w", 0) or self.image.size[0] * 0.08
        icon = next((i for i in self.icon_choices(items)
                     if abs(i["x"] - ask["x"]) < wide and 0 < i["y"] - ask["y"] < wide), None)
        return ("按下方的 ✓ 確認", {"pos": icon["pos"]}, icon) if icon else None

    def hints(self, items, most=5):
        """影片心得裡，和目前畫面有關的幾條；都沒有關係時給最新的兩條。"""
        words = {simple(i["text"]) for i in items if 2 <= len(i["text"]) <= 8}
        ranked = [(sum(w in simple(n) for w in words), -k, n) for k, n in enumerate(self.video_notes)]
        close = [n for hit, _, n in sorted(ranked, reverse=True) if hit]
        return close[:most] or self.video_notes[:2]

    # 分隊與招募組合：一頁放不下，右邊還有
    @property
    def wish(self):
        """玩家在控制台為這個主題指定的分隊、組合，以及要不要優先招募特勤幹員。"""
        return (self.cfg.get("picks") or {}).get(self.theme, {})

    @property
    def star(self):
        return STARS.get(self.theme) if self.wish.get("star", True) else None

    @property
    def facts(self):
        """主題資料；玩家不想優先招募特勤幹員時就不提。"""
        return TIPS.get(self.theme, "") if self.star else ""

    def carousel(self, items):
        """是不是選分隊或招募組合的頁面。回傳 (種類, {名稱: 文字位置})，只算完整露出來的。"""
        width = self.image.size[0]
        squads, combos = {}, {}
        for it in items:
            text, half = simple(it["text"]), it.get("w", 0) / 2
            if half and (it["x"] - half < width * 0.004 or it["x"] + half > width * 0.996):
                continue  # 被螢幕邊緣切掉的名字不完整
            if text.endswith("分队") and 4 <= len(text) <= 8 and text != "选择分队":
                squads.setdefault(text, it)
            elif 3 <= len(text) <= 5:
                name = next((c for c in COMBO_WORDS if text == c or SequenceMatcher(None, text, c).ratio() >= 0.75), None)
                if name:
                    combos.setdefault(name, it)
        if len(squads) >= 2:
            return "分隊", squads
        if len(combos) >= 2 or (combos and has(items, "招募组合")):
            return "組合", combos
        return "", {}

    def slide(self, way):
        """翻到右邊（1）或左邊（-1）的卡片。回傳這一頁的名稱；和之前一樣代表到底了。"""
        start, end = ([0.72, 0.5], [0.26, 0.5]) if way > 0 else ([0.28, 0.5], [0.74, 0.5])
        self.guard()
        if self.busy():
            raise UserBusy("玩家正在操作")
        self.mark = None
        self.win.drag(start, end, 0.5)
        self.settle(3)
        return self.carousel(self.look(full=True))

    def find_card(self, kind, wanted):
        """把名為 wanted 的卡片翻出來，先往右、再往左。wanted 是空的就把全部看一遍。回傳 (位置, 看過的名稱)。"""
        found_kind, shown = self.carousel(self.look(full=True))
        names = list(shown)
        for way in (1, -1):
            for _ in range(12):
                if found_kind != kind:
                    return None, names
                if wanted in shown:
                    return shown[wanted], names
                before = set(shown)
                self.think(f"往{'右' if way > 0 else '左'}看還有哪些{kind}" + (f"，找「{show(wanted)}」" if wanted else ""))
                found_kind, shown = self.slide(way)
                names += [n for n in shown if n not in names]
                if set(shown) == before:
                    break
            if not wanted:
                break
        return None, names

    def choose_card(self, kind):
        """選分隊或招募組合：玩家指定的優先，否則由程式依成績嘗試。"""
        known = self.plays.data.setdefault("cards", {}).setdefault(self.theme, {})
        want = simple(self.wish.get("squad" if kind == "分隊" else "combo", ""))
        want = "" if want in self.lost_pick else want
        why = "你指定的" + kind
        for _ in range(3):
            if not want:
                again = self.plays.of(self.theme, self.mode)["runs"] % 5 == 0  # 每 5 輪重看一次，才會發現新解鎖的
                if kind not in known or again:  # 第一次先全部看過，才知道右邊還有什麼
                    _, known[kind] = self.find_card(kind, "")
                    self.say(f"這個主題可以選的{kind}：" + "、".join(show(n) for n in known[kind]))
                options = [n for n in known[kind] if n not in self.lost_pick]
                if kind == "組合" and self.star and self.squad != self.star["squad"]:
                    close = [n for n in options if self.star["class"] in COMBO_WORDS.get(n, ())]
                    options, why = close or options, f"有{self.star['job']}招募券，可以招募{self.star['show']}" if close else ""
                if not options:
                    known.pop(kind, None)
                    return None
                if kind == "分隊" or not why or why.startswith("你指定"):
                    why = f"這輪試試不同{kind}" if self.plays.exploring(self.theme, self.mode) else f"用成績最好的{kind}"
                want = self.plays.pick(self.theme, self.mode, kind, options)
            target, names = self.find_card(kind, want)
            if target:
                known[kind] = list(dict.fromkeys(known.get(kind, []) + names)) if kind in known else known.get(kind) or []
                if not known[kind]:
                    known.pop(kind)  # 沒有全部看過，不要當成完整名單
                return why, {"text": want, "choice": [kind, want]}, target
            self.lost_pick.add(want)
            self.say(f"沒有找到「{show(want)}」，可能還沒解鎖，改用其他{kind}")
            known.pop(kind, None)  # 名單可能變了，重新看一次
            want = ""
        return None

    def tick_rule(self, items):
        """展示結果的頁面直接按 ✓；其他頁面試過一次沒進展，也先按 ✓。"""
        if self.on_map(items) and not self.stuck:
            return None
        texts = [simple(i["text"]) for i in items]
        showing = any(w in t for t in texts for w in SHOW_WORDS)
        if not (showing or self.stuck) or any(w in t for t in texts for w in BLOCK_WORDS):
            return None
        icon = next((i for i in self.icon_choices(items) if i["text"].startswith("✓")), None)
        return ("看完了，按 ✓ 繼續" if showing else "剛才沒有進展，按 ✓ 試試", {"pos": icon["pos"]}, icon) if icon else None

    def still(self):
        """畫面和做決定時是否相同；相同就直接動作，不必重讀一次。"""
        return gap(self.thumb(self.image), self.thumb(self.win.capture())) < 6

    def note(self, items, did, reason, result):
        self.log.append({"screen": [i["text"] for i in items][:25],
                         "did": did, "reason": reason, "result": result})
        self.log = self.log[-200:]
        self.say(f"{did}（{result}）" if did != "等待載入" else reason)

    def run(self):
        try:
            if self.mode == "watch":
                self.watch()
            else:
                if self.cfg.get("idle_mode") == "learn":
                    self.tap = self.new_tap(self.win)
                self.keep_playing()
        except Handback as e:
            return str(e)
        finally:
            self.count_votes()
            if self.tap:
                self.tap.close()

    def keep_playing(self):
        """一直玩到玩家停止、時間到或目標完成。其他狀況都自己處理後繼續。"""
        faults = 0
        while True:
            try:
                self.play()
            except Finished:
                raise
            except Handback as e:
                if not self.tireless:
                    raise
                self.keep_going(str(e))
            except Exception as e:  # 單一步驟出錯不該讓整個程式停下
                faults += 1
                if not self.tireless or faults > 30:
                    raise
                self.keep_going(f"{type(e).__name__}：{e}")

    def standby(self, items):
        """玩家正在操作：待機，停手 5 秒後才接手。可以選擇待機時順便學。"""
        self.say("你在操作，大肥魚待機")

        def ready():
            return not self.busy() and self.win.is_front()
        if self.tap:
            self.think("你在操作，我在旁邊學。停手 5 秒後我再接手")
            self.watch(self.tap, items, ready)
        else:
            self.think("你在操作，我先等。停手 5 秒後我再接手")
        while not ready():
            self.guard()
            self.check_time()
            self.stop.wait(0.2)
        self.say("你停手了，大肥魚接手")
        self.dead, self.counts, self.used, self.trail = set(), {}, set(), []
        self.stuck = self.rescues = self.asked_here = 0
        self.feedback, self.last = "", ""
        self.level_set, self.level_done = None, False  # 玩家可能改過難度，重新確認

    # 示範屬於哪個目標
    @property
    def aim(self):
        return "money" if self.mode == "money" else "clear"

    @staticmethod
    def new_demo():
        return {"steps": [], "battles": [], "quit": False, "invest": False, "did": []}

    def end_demo(self, over=True):
        """一輪示範結束：自己判斷目標，再分開存。over 是 False 代表玩到一半就停止。"""
        run = self.demo
        if over and not (run["battles"] or run["quit"]):
            return  # 還沒真的開始
        self.demo = self.new_demo()
        if not (run["steps"] or run["battles"]):
            return
        fights = len(run["battles"])
        if run["invest"] and (run["quit"] or not over):
            self.keep_demo(run, "money", "存款後就退出")
        elif not over:
            self.keep_demo(run, "clear" if fights >= 2 else "?", "這輪沒有玩完")
        elif not run["quit"]:
            self.keep_demo(run, "clear", "一路打到結束")
        elif fights == 1:
            self.keep_demo(run, "money", "打完第一關就退出")
        elif not fights:
            self.keep_demo(run, "?", "還沒戰鬥就退出")
        else:  # 打了幾場才退出，看不出來：在背景請 DeepSeek 判斷，不耽誤看下一輪
            worker = threading.Thread(target=self.judge_demo, args=(run,), daemon=True)
            self.sorting.append(worker)
            worker.start()

    def judge_demo(self, run, late=False):
        def live(text):
            pass
        live.limit = 60
        try:
            reply = self.ask(self.cfg["model"], AIM_SYSTEM, json.dumps({"run": {
                "戰鬥場數": len(run["battles"]), "結束方式": "玩家主動放棄探索", "存款": "有" if run["invest"] else "沒有",
                "操作": run["did"][:12] + run["did"][-12:] if len(run["did"]) > 24 else run["did"]}}, ensure_ascii=False),
                AIM_SCHEMA, live)
            aim = reply["aim"] if reply["aim"] in ("money", "clear") else "?"
            self.keep_demo(run, aim, str(reply.get("reason", ""))[:40])
        except Exception:  # 模型沒開：先放著，不要猜
            if self.stop.is_set() and not late:
                self.undecided.append(run)  # 判斷到一半被停止，停止後再補
            else:
                self.keep_demo(run, "?", "沒有判斷結果")

    def sort_demos(self):
        """停止之後，補判斷還沒分類的示範。"""
        runs, self.undecided = self.undecided, []
        for run in runs:
            self.judge_demo(run, late=True)
        return len(runs)

    def keep_demo(self, run, aim, why):
        for sig, last, do in run["steps"]:
            self.formulas.learn(self.theme, "watch", sig, last, do, aim)
        for thumb, events, speed in run["battles"]:
            if events:
                self.formulas.add_battle(self.theme, thumb, events, speed, aim=aim)
        if aim == "money" and run["quit"] and run["battles"]:
            self.formulas.of(self.theme)["money"] = {"battles": len(run["battles"]), "invest": run["invest"]}
        self.say(f"這輪示範歸類為「{AIMS[aim]}」：{why}（{len(run['steps'])} 個步驟、{len(run['battles'])} 場戰鬥）")

    # 一般學習：只看，不操作
    def watch(self, tap=None, items=(), until=lambda: False):
        own, items, last, waiting = tap is None, list(items), "", []
        if own:
            tap = self.new_tap(self.win)
            self.demo, self.sorting = self.new_demo(), []
            self.think("你先玩，我在旁邊看")
        try:
            while not until():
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
                waiting += tap.take(began)
                same = {i["text"] for i in after} == {i["text"] for i in items}
                if same and waiting and began - waiting[0]["t"] < 4:
                    self.stop.wait(0.2)
                    continue  # 已經點了但畫面還沒變，等過場結束再記
                events, waiting = waiting, []
                if any("shot" in e for e in events):
                    last = self.learn_shots(events, after, last)
                elif items and events:
                    last = self.learn_from(items, after, events[0], last)
                if in_battle(after):
                    self.watch_battle(tap, after)
                    items, last = [], "戰鬥"
                    continue
                if own and self.at_home(after):
                    self.end_demo()
                    last = last if self.demo["steps"] else ""
                items = after
                self.stop.wait(0.4)
        finally:
            if own:
                tap.close()
                self.end_demo(over=False)
                for worker in self.sorting:
                    worker.join(3)

    def learn_shots(self, events, after, last):
        """用每次按下瞬間的截圖學習，玩家操作再快也不會漏掉中間的步驟。"""
        events = [e for e in events if "shot" in e]
        seen = []
        for e in events:
            self.guard()
            image = e.pop("shot")
            items = self.read(image)
            self.mark = e.get("from")
            self.show(image, items, self.mark)  # 讓玩家看到它正在看哪一步
            seen.append(items)
        for i, (e, items) in enumerate(zip(events, seen)):
            if any(has(items, w) for w in STOP_WORDS) or in_battle(items):
                last = ""
                continue
            last = self.learn_from(items, seen[i + 1] if i + 1 < len(seen) else after, e, last)
        return last

    def learn_from(self, items, after, event, last):
        if {i["text"] for i in after} == {i["text"] for i in items}:
            return last
        if "key" in event:
            do, name = {"key": event["key"]}, f"按 {event['key']}"
        else:
            x, y = event["from"]
            size = self.image.size
            hit = nearest(items, x * size[0], y * size[1], size)
            if hit and (simple(hit["text"]) in MENU_WORDS or
                        any(w in simple(hit["text"]) for w in BLOCK_WORDS)):
                return last
            do = {"text": simple(hit["text"])} if hit else {"pos": [round(x, 4), round(y, 4)]}
            name = f"點擊「{hit['text']}」" if hit else "點擊圖示"
        if any(w in simple(last) for w in GIVE_UP_WORDS):
            do["quit"] = 1  # 放棄探索後的確認，只有刷錢存完款才會重播
        if self.mode == "watch":  # 等這一輪結束、知道目標後再存
            if len(signature(items)) >= 2:
                self.demo["steps"].append((signature(items), last, do))
            self.demo["did"].append(name)
            # 在寫著「放棄探索」的畫面按了它、確定或沒有字的 ✓，都算主動退出
            asked = any(has(items, w) for w in GIVE_UP_WORDS[:2])
            sure = "text" not in do or any(w in do["text"] for w in GIVE_UP_WORDS[:2] + ["确定", "确认"])
            self.demo["quit"] = self.demo["quit"] or "quit" in do or ("key" not in do and asked and sure)
            self.demo["invest"] = self.demo["invest"] or "确认投资" in do.get("text", "")
        else:
            self.formulas.learn(self.theme, "watch", signature(items), last, do, self.aim)
        if "text" in do:
            self.formulas.touch(self.theme, do["text"], True)
        self.note(items, name, "玩家示範", "已學會")
        self.think(f"學到了：在這個畫面{name}")
        if self.mode == "watch" and self.at_home(after):
            self.end_demo()
            return ""
        return name

    def watch_battle(self, tap, items):
        """記錄玩家這場戰鬥的部署與技能，下次重播。"""
        thumb, start = self.thumb(self.image), time.time()
        speed = speed_label(items, self.image.size)
        self.think("這場戰鬥請你來打，我會記住部署順序和時間")
        tap.shots = False
        tap.take()
        events, missing = [], 0
        while missing < 3:
            self.stop.wait(0.4)
            self.guard()
            events += tap.take()
            if not self.win.is_front():
                continue
            missing = 0 if in_battle(self.look()) else missing + 1
        tap.shots = True
        out = []
        for e in events:
            if e.get("key") in ("ESC", "V"):
                break  # 開啟選單後的操作不重播
            out.append({**e, "t": round(e["t"] - start, 3)})
        if self.mode == "watch":
            self.demo["battles"].append((thumb, out, speed))
            self.demo["quit"] = False  # 又開始戰鬥，代表剛才沒有真的退出
            self.demo["did"].append("打了一場戰鬥")
        elif out:
            self.formulas.add_battle(self.theme, thumb, out, speed, aim=self.aim)
        if out:
            self.note(items, "記住一場戰鬥", "玩家示範", f"{len(out)} 個動作")
            self.think(f"記住這場戰鬥了，共 {len(out)} 個動作")

    # 自己操控
    def play(self):
        items = self.look()
        while True:
            if self.fighting(items):
                try:
                    self.fight(items)
                except UserBusy:
                    self.say("你接手了這場戰鬥，打完我再繼續")
                    self.think("這場交給你，打完我再繼續")
                    self.wait_battle_end(time.time())
                items, self.stuck, self.used, self.last = self.look(), 0, set(), "戰鬥"
                self.progress()
                self.fights += 1
                self.expect_battle = False
                self.units = []
                self.scouted, self.prepared = None, False  # 下一場重新看地圖、選技能
                self.tried = set()
                continue
            if self.busy():
                self.standby(items)
                items = self.look()
                continue
            if self.tap and time.time() - self.began > 1:
                self.tap.take(time.time() - 10)  # 太久以前的點擊不再需要
            self.check_time()
            self.check_run_end(items)
            self.steps += 1
            self.locate(items)
            before = self.thumb(self.image)
            step, error = None, ""
            try:
                step, did, reason, error, do = self.next_step(items)
            except UserBusy:
                self.standby(items)
                items = self.look()
                continue
            except ScreenChanged:
                self.rechecks += 1
                self.say("思考時畫面變了，重新看一次")
                items = self.look()
                continue
            except Rethink:
                self.think("你不認同這個想法，我重新想想")
                self.say("重新想一次")
                continue
            except (ValueError, KeyError, TypeError):
                did, reason, error, do = "無", "", "回覆格式錯誤", None
            if do:
                self.latest = {"kind": "ui", "sig": signature(items), "do": do, "did": did, "why": reason}
            try:
                self.rechecks = 0
                self.settle()
                after = self.look(full=self.stuck > 0)  # 沒進展時多拍一張，重讀整個畫面
            except UserBusy:
                self.standby(items)
                items = self.look()
                continue
            change = differs(items, after)
            # 只差一段字可能是讀錯：第一次相信有變化，連續第二次就不信
            changed = change == 2 or (change == 1 and (not self.weak or gap(before, self.thumb(self.image)) > 4))
            self.weak = change == 1
            staying = similar(signature(items), signature(after)) >= 0.75
            self.here = self.here + 1 if staying and not (do and "invest" in do) else 0
            if len(signature(items)) < 2 and len(signature(after)) < 2:
                changed = gap(before, self.thumb(self.image)) > 14  # 沒有文字時比對畫面本身
            good = changed and not error
            if step:
                step["ok" if good else "bad"] += 1
                if not good:
                    self.used.add(id(step))
            elif good and do and not {"invest", "choice", "rule"} & set(do):
                self.formulas.learn(self.theme, self.mode, signature(items), self.last, clean(do))
            if do and "text" in do and "invest" not in do:
                self.formulas.touch(self.theme, do["text"], good)
            if do and do.get("dim"):
                self.formulas.dim_record(self.theme, good)
            if do and "choice" in do:
                self.tried.add(do["text"])
            if good and do:
                self.remember_choice(items, do)
                if "invest" in do or do.get("rule") in ("go", "start"):
                    self.progress()
                self.nodes += do.get("rule") == "go"
                self.expect_battle = do.get("rule") == "start" or (self.expect_battle and not self.on_map(after))
            if do and "invest" in do:
                self.deposits += good
                self.deposit_misses = 0 if good else self.deposit_misses + 1
            if changed:
                self.used = set()
                if similar(signature(items), signature(after)) < 0.4:
                    self.tried = set()
                self.last = did
            self.track(items, after, do, changed)
            self.check_spin(do)
            self.note(items, did, reason, error or ("畫面有變化" if changed else "畫面沒有變化"))
            self.stuck = 0 if good else self.stuck + 1
            if self.here >= 3:  # 文字有些不同，但其實一直在同一個畫面
                self.stuck = max(self.stuck, 1)
            if do and "invest" in do and self.deposit_done:
                self.stuck = 0  # 存不進去代表存完了，接著離開
            if self.stuck >= 14:
                raise Handback("連續 14 次沒有進展")
            items = after

    def next_step(self, items):
        """依序使用：刷錢公式 → 嘗試不同選擇 → 學過的公式 → DeepSeek。"""
        if self.mode == "money":
            if self.leaving and not self.deposit_done:  # 打完就退出：先照玩家示範的方式離開
                step = self.formula_step(items, strict=True)
                if step:
                    return step
            rule = self.money_rule(items)
            if rule and not self.is_dead(rule[1]):
                did, do, target = rule
                self.think(f"公式：{did}")
                self.perform(do, target)
                return None, did, "刷錢公式", "", do
        step = None if self.leaving else self.nav_rule(items)
        if step:
            return step
        reveal = self.reveal_rule(items)
        if reveal:
            return reveal
        if has(items, "确认招募"):
            return self.recruit_step(items)
        step = self.voucher_step(items)
        if step:
            return step
        rule = None if self.leaving else self.level_rule(items) or self.choice_rule(items)
        if rule and self.formulas.vote_score(self.theme, self.sig, rule[1]) <= -2:
            rule = None  # 多次不認同內建的選擇，改由 DeepSeek 判斷
        if rule:
            why, do, target = rule
            did = f"點擊「{target['text']}」"
            self.think(f"{why}：{target['text']}")
            self.perform(do, target)
            return None, did, why, "", do
        rule = self.confirm_rule(items) or self.tick_rule(items)
        if rule:
            why, do, target = rule
            self.think(why)
            self.perform(do, target)
            return None, "點擊 ✓", why, "", do
        step = self.formula_step(items)
        if step:
            return step
        return self.ask_step(items)

    def formula_step(self, items, strict=False):
        """照學過的公式做。strict 只用確定屬於目前目標的示範。"""
        sig = signature(items)
        # 嘗試新玩法的那幾輪，幹員和技能不照舊公式，交給 DeepSeek 想
        fresh = self.plays.exploring(self.theme, self.mode) and self.kind(items) in ("招募", "技能")
        while True:
            step = self.formulas.find(self.theme, self.mode, sig, self.last, self.used, strict)
            if not step:
                return None
            do, target = step["do"], None
            if self.is_dead(do):
                self.used.add(id(step))
                continue
            if do.get("key") == "V":
                self.used.add(id(step))  # V 是放棄行動
                continue
            if "pos" in do and self.on_map(items) and do["pos"][1] > 0.88:
                self.used.add(id(step))  # 舊版學到的「點編隊」不再使用
                continue
            if any(w in do.get("text", "") for w in GIVE_UP_WORDS) and not self.leaving:
                self.used.add(id(step))
                continue
            if self.formulas.vote_score(self.theme, sig, do) < 0:
                self.used.add(id(step))  # 玩家不太認同：不照公式，交給 DeepSeek 重新想
                continue
            if do.get("quit") and not self.leaving:
                self.used.add(id(step))
                continue
            if fresh and self.is_option(do.get("text", "")):
                self.used.add(id(step))
                continue
            if (do.get("text", "").endswith("分队") and do["text"] != self.squad) or (do.get("text") in COMBO_WORDS and do["text"] != self.combo):
                self.used.add(id(step))  # 分隊由每輪的嘗試決定
                continue
            if self.level and self.at_home(items) and (THEMES[self.theme][1] in do.get("text", "") or "难度" in do.get("text", "")):
                self.used.add(id(step))  # 難度由設定決定，不照以前的示範改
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

    def money_rule(self, items):
        """刷錢固定流程：投資到不能再存 → 放棄探索 → 重新開始。"""
        if has(items, FULL_WORD):
            raise Finished("存款已達上限，不用再刷了")
        if self.leaving:
            for it in items:
                if any(w in simple(it["text"]) for w in GIVE_UP_WORDS):
                    return f"點擊「{it['text']}」", {"text": simple(it["text"])}, it
            if self.stuck < 2 and (has(items, "诡意行商") or has(items, "确认投资") or self.on_map(items)):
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

    def voucher_step(self, items):
        """招募券頁面：三張券同時只有亮的那張能按，灰暗的要等前一張用完。"""
        titles = [i for i in items if simple(i["text"]).endswith("招募券")]
        if not titles:
            return None
        size, options = self.image.size, []
        for it in items:
            text = simple(it["text"])
            if text not in ("招募", "继续招募") or it["y"] < size[1] * 0.6 or it.get("dim"):
                continue
            title = min(titles, key=lambda t: abs(t["x"] - it["x"]))
            do = {"pos": [round(it["x"] / size[0], 3), round(it["y"] / size[1], 3)]}
            if abs(title["x"] - it["x"]) < size[0] * 0.08 and not self.is_dead(do):
                options.append((text != "继续招募", title, it, do))
        if not options:
            return None
        star = (self.star or {}).get("class", "")
        _, title, it, do = min(options, key=lambda o: (
            o[0], self.got_star or not star or star not in simple(o[1]["text"]), o[1]["x"]))
        self.voucher = simple(title["text"])
        why = f"這張券是亮的，可以按：{title['text']}"
        self.think(why)
        self.perform(do, None)
        return None, f"點擊「{it['text']}」（{title['text']}）", why, "", {**do, "rule": "voucher"}

    def recruit_step(self, items):
        """招募介面：選一位負擔得起的幹員，再按確認招募。"""
        def press(why, item, do):
            self.think(why)
            self.perform(do, item)
            return None, f"點擊「{item['text']}」", why, "", do
        confirm = next(i for i in items if "确认招募" in simple(i["text"]))
        sure = {"text": simple(confirm["text"])}
        # 還沒選人時，左側會寫「輕觸右側幹員以查看詳情」
        every = recruit_cards(items, self.image.size)
        picked = any(self.last == f"點擊「{c['text']}」" for c in every)
        if (picked or not has(items, "查看详情")) and not self.is_dead(sure):
            return press("已經選好幹員，確認招募", confirm, sure)
        hope = hope_left(items, self.image.size)
        cards = [c for c in every
                 if (hope is None or c["cost"] is None or c["cost"] <= hope)
                 and not self.is_dead({"text": simple(c["text"])})]

        def take(card, why):
            name = simple(card["text"])
            self.allow_again(sure)  # 換了人選，確認招募可以再按
            return press(why, card, {"text": name, "choice": ["招募", name]})
        star = self.star
        if star:
            mine = next((c for c in cards if star["name"] in simple(c["text"])), None)
            if mine:
                return take(mine, f"{mine['show']}有專屬加成，優先選")
            if (not self.got_star and self.squad != star["squad"] and star["class"] in self.voucher
                    and not self.is_dead({"text": "选择助战"})):
                helper = next((i for i in items if "选择助战" in simple(i["text"])), None)
                if helper:
                    return press("這裡沒有電弧，從助戰找", helper, {"text": "选择助战"})
        if not self.plays.exploring(self.theme, self.mode):
            shown = {s["do"].get("text") for s in self.formulas.of(self.theme)["steps"]
                     if s["mode"] == "watch" and s.get("aim", "?") in (self.aim, "?")}
            mine = next((c for c in cards if simple(c["text"]) in shown), None)
            if mine:
                return take(mine, "這是你示範過的選擇")
        if not cards:  # 沒有負擔得起的人選才考慮放棄這張券或找助戰
            cards = [i for i in items if simple(i["text"]) in ("放弃", "选择助战")
                     and not self.is_dead({"text": simple(i["text"])})]
        self.allow_again(sure)
        if cards and "tag" in cards[0]:
            return self.pick_recruit(items, cards, hope, take)
        return self.ask_step(items, cards or None)

    def rate_cards(self, cards):
        """補上練度：精英化、星級看圖示，等級放大再讀。"""
        try:
            levels = self.levels(self.image, [c["tag"] for c in cards], self.read)
        except (ValueError, AttributeError):
            levels = [None] * len(cards)
        for c, level in zip(cards, levels):
            c["elite"], c["stars"] = self.rank(self.image, *c["tag"])
            c["level"] = level
            # 空心翅膀就是精英 0；等級沒讀到時按精英化估計
            c["power"] = c["elite"] * 100 + (level or (40 if c["elite"] else 1)) + (c["stars"] or 3) * 6
            raw = c["elite"] == 0 and (level is None or level <= 20)
            c["show"] = (f"{c['text']}（{'進階' if c['advance'] else '招募'}，精英 {c['elite']}，"
                         f"等級 {level or '?'}，{c['stars'] or '?'} 星，希望 {'?' if c['cost'] is None else c['cost']}"
                         f"{'，幾乎沒練' if raw else ''}）")
            c["raw"] = raw
        return sorted(cards, key=lambda c: -c["power"])

    def pick_recruit(self, items, cards, hope, take):
        """請 DeepSeek 從人選中挑一位；題目很短，最多想 40 秒，超過就選練度最高的。"""
        cards = self.rate_cards(cards)
        trained = [c for c in cards if not c["raw"]]
        pool = (trained or cards)[:8]
        if len(pool) == 1:
            return take(pool[0], f"只有 {pool[0]['show']} 練度夠")
        self.say("人選：" + "、".join(c["show"] for c in pool[:4]))
        team = [o for k, o in self.route if k == "招募"]
        table = self.plays.of(self.theme, self.mode)["stats"].get("招募", {})
        prompt = json.dumps({
            "voucher": self.voucher, "hope": hope, "team": team,
            "cards": {str(i): c["show"] for i, c in enumerate(pool)},
            "used": {c["text"]: table.get(simple(c["text"]), {"n": 0})["n"] for c in pool},
            "try_new": self.plays.exploring(self.theme, self.mode),
            "note": self.cfg.get("goal", "")[:100], "video_notes": self.hints(items, 3),
            "player_votes": self.formulas.advice(self.theme, "ui", self.sig, 3)}, ensure_ascii=False)
        self.think("比較人選的練度，思考中…")

        def live(text):
            self.consider("ui", text)
            if text:
                self.think("選人：" + text)
        live.changed = self.change_watch()
        try:
            reply = self.question("ui", 25, RECRUIT_SYSTEM, prompt, RECRUIT_SCHEMA, live)
            card, why = pool[int(reply["choice"])], str(reply["reason"])
            if int(reply["choice"]) < 0:
                raise IndexError
            return take(card, why)
        except (Rethink, ScreenChanged):
            raise
        except TooSlow:
            self.say("選人想太久了，先選練度最高的")
        except (ValueError, KeyError, TypeError, IndexError):
            self.say("沒有選出編號，先選練度最高的")
        return take(pool[0], f"練度最高：{pool[0]['show']}")

    # 難度：上下捲動的數字盤，越上面越難，按「選擇」確定
    @property
    def level(self):
        """這輪要用的難度："0" 到 "18"、"max"，或空字串（自動）。刷錢固定 0。"""
        if self.mode == "money":
            return "0"
        return str(self.wish.get("level") or ("max" if self.mode == "hard" else ""))

    def dial(self, items):
        """是不是選難度的畫面。回傳 {nums: {難度: 文字}, cur: 目前的難度, sure: 確定鈕}。"""
        width, height = self.image.size
        name, nums, named, sure, about = THEMES[self.theme][1], {}, None, None, False
        for it in items:
            text = re.sub(r"\s+", "", simple(it["text"]))
            about = about or name in text or "难度" in text or "DIFF" in text.upper()
            if text in ("选择", "确认选择", "确认难度"):
                sure = it
            m = re.fullmatch(rf"(?:N|{name})?[·・.\-]?(\d{{1,2}})", text, re.I)
            if m and int(m[1]) <= 20 and 0.12 < it["x"] / width < 0.64 and 0.08 < it["y"] / height < 0.95:
                n = int(m[1])
                if name in text:
                    named = n
                elif n not in nums or it.get("h", 0) > nums[n].get("h", 0):
                    nums[n] = it
        if not (sure and about) or has(items, "招募"):
            return None
        cur, clear = named, named is not None
        if cur is None and nums:
            tall = sorted(nums, key=lambda n: -nums[n].get("h", 0))
            if len(tall) > 1 and nums[tall[0]].get("h", 0) < nums[tall[1]].get("h", 0) * 1.25:  # 大小差不多：選中的在中間
                tall.sort(key=lambda n: abs(nums[n]["y"] / height - 0.53))
                clear = abs(nums[tall[0]]["y"] / height - 0.53) < 0.08
            else:
                clear = True
            cur = tall[0]
        return {"nums": nums, "cur": cur, "sure": sure, "clear": clear}

    def turn_dial(self, want, dial):
        """把難度轉到 want，回傳 (最後的畫面, 結果)。結果是 "ok"、"locked"（還沒解鎖）或 ""（轉不到）。"""
        still, sure, blurry = 0, 0, 0
        size = self.image.size
        for _ in range(60):
            cur = dial["cur"]
            if not dial["clear"] and blurry < 3:  # 可能還在轉動，先看清楚再動
                blurry += 1
                self.stop.wait(0.3 if self.delay else 0)
                dial = self.dial(self.look(full=True)) or dial
                continue
            blurry = 0
            if want.isdigit() and cur == int(want):
                sure += 1
                if sure >= 2:  # 數字可能在轉動中讀錯，連續兩次相同才算
                    return dial, "ok"
                self.stop.wait(0.3 if self.delay else 0)
                dial = self.dial(self.look(full=True)) or dial
                continue
            sure = 0
            up = want == "max" if not want.isdigit() else cur is not None and int(want) > cur
            if want == "0":
                up = False
            self.guard()
            if self.busy():
                raise UserBusy("玩家正在操作")
            self.think(f"調整難度：現在 {'看不清楚' if cur is None else f'N{cur}'}，要{'最高' if want == 'max' else f'N{want}'}")
            self.mark = None
            near = dial["nums"].get(int(want)) if want.isdigit() else None
            if near and not still:
                self.win.click(near["x"], near["y"])
            else:
                x = next((i["x"] / size[0] for i in dial["nums"].values()), 0.4)
                far = not want.isdigit() or cur is None or abs(int(want) - cur) > 3
                a, c = (0.36, 0.72) if far else (0.46, 0.58)
                self.win.drag([x, a if up else c], [x, c if up else a], 0.5)
            self.settle(3)
            new = None
            for _ in range(3):  # 轉動中可能讀不到
                new = self.dial(self.look(full=True))
                if new:
                    break
                self.stop.wait(0.4 if self.delay else 0)
            if not new:
                return None, ""
            still = still + 1 if (new["cur"], set(new["nums"])) == (cur, set(dial["nums"])) else 0
            dial = new
            if still >= 2:  # 轉不動：到底了
                if want in ("max", "0"):
                    return dial, "ok"
                return dial, "locked" if up else ""
        return dial, ""

    def level_rule(self, items):
        """開始探索前，先把難度調到指定的。回傳 (原因, 動作, 目標)。"""
        want = self.level
        if not want or self.level_done:
            return None
        if self.carousel(items)[0]:
            self.level_done = True  # 已經過了選難度
            return None
        dial = self.dial(items)
        name = "最高難度" if want == "max" else f"難度 N{want}"
        if dial:
            self.level_done = True
            dial, result = self.turn_dial(want, dial)
            if not dial:
                self.say(f"沒有調到{name}，改由 DeepSeek 判斷")
                return None
            now = "" if dial["cur"] is None else f"N{dial['cur']}"
            if result == "locked":
                self.say(f"{name} 可能還沒解鎖，改用 {now or '目前的難度'}")
            elif not result:
                self.say(f"沒有調到{name}，先用 {now or '目前的難度'}")
            else:
                self.say(f"已選{name}" + (f"（{now}）" if want == "max" and now else ""))
            self.level_set = (self.theme, want)
            return f"確定{name}", {"text": simple(dial["sure"]["text"])}, dial["sure"]
        if self.at_home(items) and self.level_set != (self.theme, want) and self.level_tries < 2:
            level = THEMES[self.theme][1]
            doors = [i for i in items if level in simple(i["text"])] or [
                i for i in items if "难度" in simple(i["text"]) and len(i["text"]) <= 8]
            for door in doors:
                if re.sub(r"\D", "", door["text"]) == want:
                    self.level_set = (self.theme, want)
                    return None
            if doors:
                self.level_tries += 1
                self.allow_again({"text": simple(doors[0]["text"])})
                return f"開始前先選{name}", {"text": simple(doors[0]["text"])}, doors[0]
        return None

    def choice_rule(self, items):
        """優先招募的幹員、每輪的分隊與路線。回傳 (原因, 動作, 目標)。"""
        if self.at_home(items):
            return None
        seen = {}
        for it in self.clickable(items):
            seen.setdefault(simple(it["text"]), it)

        def go(why, text, kind, option):
            return why, {"text": text, "choice": [kind, option]}, seen[text]
        kind, shown = self.carousel(items)
        if kind:
            if self.squad if kind == "分隊" else self.combo:
                return None
            return self.choose_card(kind)
        star = self.star
        if star and not self.got_star and self.kind(items) == "招募" and not has(items, "诡意行商"):
            name = star["name"]
            found = next((t for t in seen if name in t and len(t) <= 6), None)
            if found and found not in self.tried:
                return go("這個主題有專屬加成，優先招募", found, "招募", name)
            if not found:
                voucher = next((t for t in seen if "招募券" in t and star["class"] in t and len(t) <= 30), None)
                if voucher and voucher not in self.tried:
                    return go(f"先拿能招募{star['show']}的券", voucher, "招募券", star["class"])
                # 特勤分隊已自帶電弧，不必佔用助戰
                if self.squad != star["squad"]:
                    if "更新列表" in seen and self.refreshes < 2:
                        self.refreshes += 1
                        return go(f"助戰還沒看到{star['show']}，更新列表", "更新列表", "助戰", "更新列表")
                    if "选择助战" in seen and has(items, star["class"]) and "选择助战" not in self.tried:
                        return go(f"從助戰找滿練的{star['show']}", "选择助战", "助戰", "选择助战")
        nodes = [t for t in seen if t in NODES and t not in self.tried]
        if len({t for t in seen if t in NODES}) >= 2 and nodes and not self.picked_node:
            if self.mode == "money" and "诡意行商" in nodes:
                return go("目標是商店", "诡意行商", "路線", "诡意行商")
            if self.quick and "作战" in nodes:
                return go("打完這場就退出", "作战", "路線", "作战")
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
            elif kind == "組合":
                self.combo = option
            elif kind == "招募券":
                self.voucher = do["text"]
            elif kind == "招募" and option == (self.star or {}).get("name"):
                self.got_star = True
            self.route.append([kind, option])
        elif "text" in do and self.kind(items):
            text = do["text"]
            if "招募券" in text:
                self.voucher = text
            if self.is_option(text):
                self.route.append([self.kind(items), text])

    @staticmethod
    def is_option(text):
        """像幹員名或技能名的短文字；確認、返回這類按鈕不算選擇。"""
        return 2 <= len(text) <= 8 and not any(
            w in text for w in ("确认", "招募", "取消", "返回", "选择", "确定", "跳过", "继续", "编队"))

    def check_run_end(self, items):
        """回到主題首頁代表一輪結束：記下成績，並定期統整成方法。"""
        if not self.at_home(items) or not (self.route or self.deposits or self.deposit_misses or self.fights):
            return
        self.runs += 1
        if self.mode == "money":
            minutes = max((time.time() - self.began) / 60, 1)
            score = round((1 if self.quick else self.deposits) * 10 / minutes, 1)
            self.say(f"完成第 {self.runs} 輪：" + (f"花了 {minutes:.1f} 分鐘，每 10 分鐘約 {score} 輪" if self.quick else
                                              f"存入約 {self.deposits} 次，每 10 分鐘約 {score}"))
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
        meaning = ("每 10 分鐘完成的輪數" if self.quick else "每 10 分鐘存入的源石錠") if self.mode == "money" else "走過的節點數"
        system = ("你是《明日方舟》集成戰略教練。根據每輪的選擇與成績，整理出目前最好的方法："
                  "分隊、招募、技能、路線各選什麼、為什麼。只根據資料，試過一次的只能說「還要再試」，"
                  "不可編造。用繁體中文，200 字以內。")
        user = fit({"theme": self.theme, "mode": MODES[self.mode][0], "score_means": meaning,
                           "facts": self.facts, "video_notes": self.video_notes[:10], "table": self.plays.table(self.theme, self.mode),
                           "recent": d["recent"], "old_method": d["method"]},
                   self.room(system), ("recent", "table", "video_notes", "old_method"))
        try:
            reply = self.ask(self.cfg["model"], system, user, METHOD_SCHEMA, lambda _: self.guard())
            d["method"] = str(reply["method"]).strip()[:600] or d["method"]
            self.say(f"目前的{MODES[self.mode][0]}方法：{d['method']}")
        except (ValueError, KeyError, TypeError):
            self.say("這次沒有整理出方法，下次再試")

    def perform(self, do, target):
        self.guard()
        if self.busy():
            raise UserBusy("玩家正在操作")
        if "key" in do:
            self.mark = None
            self.win.press(KEYS[do["key"]])
        elif "pos" in do:
            self.mark = do["pos"]
            self.win.click_at(*do["pos"])
        else:
            self.mark = [target["x"] / self.image.size[0], target["y"] / self.image.size[1]]
            self.win.click(target["x"], target["y"])

    def ask_step(self, items, only=None):
        self.asked_here += 1
        if self.asked_here > 4 and self.stuck >= 4:  # 問了幾次都沒進展，先自己換方法
            return self.rescue(items, "同一個畫面試了幾次都沒進展")
        choices = only or self.clickable(items)
        sorted_kinds = any("kind" in i for i in items) and not only
        if sorted_kinds:  # 數字和長句不當作選項；按鈕排前面，灰暗的排最後
            usable = [c for c in choices if c.get("kind") != "info" and
                      (c.get("kind") != "text" or len(c["text"]) <= 16)]
            choices = sorted(usable or choices, key=lambda c: (bool(c.get("dim")), c.get("kind") != "button"))
        if only:
            pass
        else:
            icons = self.icon_choices(items)
            ticks = [i for i in icons if i["text"].startswith("✓")]
            more = self.stuck or len(choices) < 6 or has(items, "确定") or has(items, "确认")
            choices = ticks + choices[:16] + ([i for i in icons if i not in ticks] if more else [])
        word, level = THEMES[self.theme]
        goal = GOALS[self.mode]
        if self.mode != "money" and self.wish.get("level"):
            goal += f"難度選{'已解鎖的最高' if self.level == 'max' else ' ' + self.level}。"
        if self.quick:
            goal = f"刷錢。難度選 0，打完第 {self.quick} 場戰鬥就直接退出並放棄探索，馬上開下一輪。"
        if self.leaving:
            goal += "目前已經達成，請離開並放棄探索，不要再往前走。"
        if sorted_kinds:
            chosen = {id(c) for c in choices}
            rest = [i for i in items if id(i) not in chosen]
            view = {"info": [i["text"] for i in rest if i.get("kind") == "info"][:25],
                    "notes": [i["text"] for i in rest if i.get("kind") != "info"][:25]}
        else:
            view = {"screen": [it["text"] for it in items][:50]}

        def label(c):
            if "show" in c:
                return c["show"]
            kind = "按鈕" if c.get("kind") == "button" else "文字"
            return (c["text"] + (f"（{c['color']}{kind}，{c['where']}）" if c.get("color") else "")
                    + ("（灰暗）" if c.get("dim") else ""))
        failed = self.stuck or self.asked_here > 1  # 第一次只給必要資料，快速決定；沒成功才多給
        picking = self.kind(items) in ("招募", "技能") or has(items, "分队")
        prompt = {
            "theme": f"{self.theme}（畫面關鍵字 {word}，難度名稱 {level}）",
            "facts": self.facts,
            "method": self.plays.of(self.theme, self.mode)["method"],
            "tried": self.plays.table(self.theme, self.mode),
            "try_new": self.plays.exploring(self.theme, self.mode),
            "goal": goal, "player_note": self.cfg.get("goal", ""),
            "feedback": self.feedback,
            "dim_record": "點過 {tried} 次，有效 {worked} 次".format(**self.formulas.dim_record(self.theme)),
            "player_votes": self.formulas.advice(self.theme, "ui", self.sig),
            "video_notes": self.hints(items),
            "lessons": self.lessons[:5],
            "recent": [{k: e[k] for k in ("did", "result")} for e in self.log[-3:]],  # 題目越短想得越快
            **view,
            "clickable": {str(i): label(it) for i, it in enumerate(choices)},
        }
        need = {"goal", "player_note", "player_votes", "feedback", "clickable", "screen", "info", "notes"}
        need |= {"theme", "facts", "method", "tried", "try_new", "video_notes"} if picking else set()
        need |= {"recent", "lessons", "dim_record", "video_notes"} if failed else set()
        prompt = fit({k: v for k, v in prompt.items() if k in need and v not in ("", [], {})}, self.room(SYSTEM),
                     ("tried", "lessons", "method", "notes", "recent", "video_notes", "player_votes", "facts"))
        short = fit({"goal": goal, "player_note": self.cfg.get("goal", ""),
                     "feedback": self.feedback + "玩家覺得想太久沒有意義，直接選最合理的一項，reason 20 字以內",
                     "info": view.get("info", [])[:8], "clickable": {str(i): label(it) for i, it in enumerate(choices)}},
                    self.room(SYSTEM), ("info",))
        prefix = "剛才那裡沒反應，換個地方。" if self.feedback else ""
        self.think(prefix + "思考中…")

        def live(text):
            self.consider("ui", text)
            if text:
                self.think(prefix + text)
        live.changed = self.change_watch()
        brief = self.formulas.slow(self.theme, "ui", self.sig) >= 2  # 常被嫌慢的畫面，一開始就用簡短的題目
        try:
            try:
                reply = self.question("ui", 120 if Load.speed is None else 40, SYSTEM, short if brief else prompt, ACTION_SCHEMA, live)
            except Hurry:
                if brief:
                    raise
                self.think("你覺得想太久了，我直接決定，思考中…")
                reply = self.question("ui", 30, SYSTEM, short, ACTION_SCHEMA, live)
        except TooSlow:
            return self.rescue(items, "想太久還沒有結果")
        action, target = str(reply["action"]), str(reply["target"]).strip()
        reason = str(reply.get("reason", ""))
        if action == "handback":
            return self.rescue(items, target or reason or "DeepSeek 不確定下一步")
        if action == "blank":
            return self.blank_step(reason or "點空白處繼續") or self.rescue(items, "空白處點了沒反應")
        if action == "wait":
            self.stop.wait(1.5)
            return None, "等待", reason, "", None
        if action == "key":
            key = target.upper()
            if key not in MODEL_KEYS:
                return None, f"按鍵 {target}", reason, "不允許的按鍵", None
            self.perform({"key": key}, None)
            return None, f"按 {key}", reason, "", {"key": key}
        if action == "click":
            target = self.which(target, choices)
            if not target.isdecimal() or int(target) >= len(choices):
                return None, f"點擊 {target}", reason, "沒有這個編號", None
            old = choices[int(target)]
            if "pos" in old:
                self.perform({"pos": old["pos"]}, None)
                return None, f"點擊{old['text']}", reason, "", {"pos": old["pos"]}
            now = old if self.still() else next((i for i in self.look() if i["text"] == old["text"]
                        and abs(i["x"] - old["x"]) < 40 and abs(i["y"] - old["y"]) < 40), None)
            did, do = f"點擊「{old['text']}」", {"text": simple(old["text"])}
            if old.get("dim"):
                do["dim"] = 1
            if not now:
                return None, did, reason, "畫面已改變，未點擊", None
            self.perform(do, now)
            return None, did, reason, "", do
        return None, action, reason, "未知動作", None

    @staticmethod
    def which(target, choices):
        """模型有時會回答選項的文字而不是編號，換算回編號。"""
        if target.isdecimal():
            return target
        name = simple(re.sub(r"^\s*\d+\s*[:：.、]\s*", "", target).strip("「」\"' ").split("（灰暗）")[0])
        for i, c in enumerate(choices):
            # 選項後面附有顏色與位置說明，只比對前面的文字
            if name and (name in (simple(c["text"]), simple(c.get("show", "")))
                         or name.split("（")[0].split("(")[0] == simple(c["text"])):
                return str(i)
        lead = re.match(r"\s*(\d+)\s*[:：.、]", target)
        return lead.group(1) if lead else target

    def fight(self, items):
        thumb, speed = self.thumb(self.image), speed_label(items, self.image.size)
        recipe = self.formulas.battle(self.theme, thumb, self.aim)
        if recipe:
            return self.replay(items, recipe, speed)
        if self.cfg.get("battle_self", True):
            return self.command(items, thumb, speed)
        self.say("這張地圖沒有學過，請你來打")
        tap = self.new_tap(self.win)
        try:
            self.watch_battle(tap, items)
        finally:
            tap.close()

    def replay(self, items, recipe, speed):
        self.think(f"公式：這張圖我學過，照著部署 {len(recipe['events'])} 個動作")
        start = time.time()
        if speed and recipe.get("speed") and speed != recipe["speed"]:
            self.win.press(KEYS["F"])  # 速度要和示範時一樣
        for e in recipe["events"]:
            self.stop.wait(max(0.0, start + e["t"] - time.time()))
            self.guard()
            if self.busy():
                raise UserBusy("玩家正在操作")
            if "skill" in e:
                self.win.click_at(*e["skill"])
                self.stop.wait(0.35 if self.delay else 0)
                self.win.press(KEYS["E"])
            elif "key" in e:
                self.win.press(KEYS[e["key"]])
            else:
                self.win.drag(e["from"], e["to"], e["dur"])
        # 示範裡沒有開技能時，等待期間由大肥魚自己開
        if not any("skill" in e or e.get("key") == "E" for e in recipe["events"]):
            self.units = [{"zone": "rear", "to": e["to"], "since": start + e["t"]} for e in recipe["events"]
                          if "from" in e and e["from"][1] > 0.78 and e["to"][1] < 0.78]
        self.note(items, "重播戰鬥", "學過的公式", f"{len(recipe['events'])} 個動作")
        self.think("部署完成，等戰鬥結束")
        self.wait_battle_end(start)

    def selected(self, items):
        """是否已點選場上的幹員（出現技能與撤退）。"""
        return any(has(items, w) for w in SELECT_WORDS)

    def cast(self, unit):
        """點選已部署的幹員，按 E 開技能。回傳點到的位置；沒有點到或還沒充好則回傳 None。"""
        spots = [self.shift, [0, 0], [0, 0.04], [0, -0.05], [0.025, 0], [-0.025, 0], [0, 0.09]]
        hit = None
        for dx, dy in spots[:1] if unit.get("at") else spots:  # 放下後鏡頭會移回來，位置可能稍有偏移
            pos = unit.get("at") or [round(unit["to"][0] + dx, 3), round(unit["to"][1] + dy, 3)]
            if self.busy():
                raise UserBusy("玩家正在操作")
            self.mark = pos
            self.win.click_at(*pos)
            self.stop.wait(0.35 if self.delay else 0)
            items = self.look()
            if not self.selected(items) and not self.fighting(items):
                unit["next"] = time.time() + 5
                return None  # 戰鬥可能已經結束，不要再點
            if self.selected(items):
                hit, self.shift = pos, [pos[0] - unit["to"][0], pos[1] - unit["to"][1]]
                break
        if not hit:
            unit["miss"] = unit.get("miss", 0) + 1
            unit.pop("at", None)
            unit["next"] = time.time() + 20 * unit["miss"]  # 可能已經退場，少試幾次
            return None
        unit.update(at=hit, miss=0)
        self.win.press(KEYS["E"])
        self.stop.wait(0.5 if self.delay else 0)
        if self.selected(self.look()):  # 選單還在，代表技能還沒充好
            self.win.click_at(0.5, 0.2)  # 取消選取
            unit["next"] = time.time() + 7
            return None
        unit["next"] = time.time() + 15
        return hit

    def use_skills(self, units, urgent=False):
        """讓到時間的幹員輪流開技能，守藍門的優先。回傳這次開成功的位置。"""
        now = time.time()
        due = [u for u in units if now - u["since"] >= SKILL_WAIT and now >= u.get("next", 0)]
        due.sort(key=lambda u: (u["zone"] != "door", u.get("next", 0)))
        done = []
        for unit in due[:3 if urgent else 1]:
            self.think("緊急！點選幹員開技能" if urgent else "點選幹員，看技能能不能開")
            pos = self.cast(unit)
            if pos:
                done.append(pos)
                self.say("開技能（成功）")
                self.latest = {"kind": "battle", "sig": [], "do": None, "did": "開技能",
                               "why": "緊急時開技能" if urgent else "技能好了就開"}
        return done

    def wait_battle_end(self, start):
        missing = 0
        while missing < 3:
            if self.units and not missing and not self.busy():
                try:
                    self.use_skills(self.units)
                except UserBusy:
                    self.units = []  # 玩家接手了，不再插手
            if not self.win.is_front() and self.busy():
                self.guard()
                self.stop.wait(0.5)
                continue
            if time.time() - start > 900:
                raise Handback("戰鬥超過 15 分鐘")
            self.stop.wait(0.7 if self.delay else 0)
            missing = 0 if self.fighting(self.look(hud=True)) else missing + 1

    def pause(self, want):
        """用空白鍵切換暫停，並看畫面有沒有在動來確認。"""
        for attempt in range(3):
            self.guard()
            a = self.win.capture()
            self.stop.wait(0.35 if self.delay else 0)
            if self.moving(a, self.win.capture()) != want:
                return True
            if attempt < 2:
                self.win.press(KEYS["SPACE"])
                self.stop.wait(0.35 if self.delay else 0)
        return False

    def read_battle(self, items):
        """讀出可部署的幹員、目前費用、剩餘可部署數、目標生命。"""
        width, height = self.image.size
        slots, cost, left, life = [], None, None, None
        for it in sorted(items, key=lambda i: i["x"]):
            text, x, y = simple(it["text"]), it["x"] / width, it["y"] / height
            if BATTLE_WORD in text:
                digits = re.findall(r"\d+", text)
                left = int(digits[-1]) if digits else left
            elif text.isdecimal() and len(text) <= 2:
                if x > 0.88 and 0.6 < y < 0.82:
                    cost = int(text)
                elif y >= 0.78:
                    slots.append({"cost": int(text), "x": round(x, 4)})
                elif y < 0.1 and 0.45 < x < 0.68:
                    life = int(text)
        return slots, cost, left, life

    def read_bar(self):
        """整張畫面讀不到費用時，把下方幹員列放大再讀一次。"""
        width, height = self.image.size
        top = int(height * 0.78)
        bar = self.image.crop((0, top, width, height)).resize((width * 2, (height - top) * 2))
        out = []
        for it in sorted(self.read(bar), key=lambda i: i["x"]):
            text = simple(it["text"])
            if text.isdecimal() and len(text) <= 2:
                out.append({"cost": int(text), "x": round(it["x"] / 2 / width, 4)})
        return out

    def fighting(self, items):
        """是否在作戰中。讀不到「可放置角色」時，改看上方的敵人數與速度。"""
        if in_battle(items):
            return True
        if not self.expect_battle or self.on_map(items):
            return False
        width, height = self.image.size
        count = any(re.fullmatch(r"\d+/\d+", it["text"].replace(" ", "")) and it["y"] < height * 0.1
                    and 0.36 < it["x"] / width < 0.62 for it in items)
        return count or bool(speed_label(items, self.image.size))

    def think_deploy(self, ready, cost, deployed, life, emergency, limit):
        """請 DeepSeek 決定部署；太慢或格式錯誤時用固定規則，不會空等。"""
        cheap = min(range(len(ready)), key=lambda i: ready[i]["cost"] or 0)
        zones = [d["zone"] for d in deployed]
        backup = (cheap, "door" if emergency or "door" not in zones else
                  "rear" if zones.count("rear") <= zones.count("front") else "front", "")
        prompt = json.dumps({
            "emergency": emergency, "cost": cost, "life": life,
            "slots": {str(i): s["cost"] for i, s in enumerate(ready)},
            "deployed": [ZONES[z] for z in zones],
            "player_votes": self.formulas.advice(self.theme, "battle", [], 4), "facts": self.facts[:80]}, ensure_ascii=False)
        title = "緊急！" if emergency else "作戰思考："

        def live(text):
            self.consider("battle", text)
            if text:
                self.think(title + text)
        try:
            plan = self.question("battle", limit, DEPLOY_SYSTEM, prompt, DEPLOY_SCHEMA, live)
            slot, zone = int(plan["slot"]), str(plan["zone"])
            if not 0 <= slot < len(ready):
                slot = cheap
            if zone == "skill" and zones:
                return slot, zone, str(plan.get("reason", ""))
            if emergency or zone not in (*ZONES, "wait") or (zone == "wait" and "door" not in zones):
                zone = "door"  # 藍門沒人守時不能等
            return slot, zone, str(plan.get("reason", ""))
        except Rethink:
            self.say("你不認同這個想法，換成基本規則")
            return backup
        except (ValueError, KeyError, TypeError):
            self.say("想太久了，先用基本規則部署")
            return backup

    @staticmethod
    def choose_spot(options, zone, doors, taken):
        """從可部署的格子中，依用途挑一格。"""
        free = [p for p in options if all(abs(p[0] - t[0]) + abs(p[1] - t[1]) > 0.045 for t in taken)]
        if not free:
            return None
        blue, red = doors.get("blue"), doors.get("red")

        def far(p, q):
            return ((p[0] - q[0]) ** 2 + ((p[1] - q[1]) * 0.56) ** 2) ** 0.5

        def taste(p):
            """玩家的評價換算成距離：倒讚一次約等於遠半格，正讚一次約等於近半格。"""
            return -0.03 * sum(v["score"] for v in doors.get("votes", []) if far(p, v["to"]) < 0.035)
        if zone == "front" and red:
            return min(free, key=lambda p: far(p, red) + taste(p))
        if zone == "rear" and blue:
            return min(free, key=lambda p: abs(far(p, blue) - 0.13) + taste(p))
        return min(free, key=lambda p: far(p, blue or [0.5, 0.45]) + taste(p))

    @staticmethod
    def aim_from(spot, doors):
        """面向敵人來的方向：朝紅門，或背對藍門。回傳拖曳方向的終點。"""
        blue, red = doors.get("blue"), doors.get("red")
        dx, dy = (red[0] - spot[0], red[1] - spot[1]) if red else \
            (spot[0] - blue[0], spot[1] - blue[1]) if blue else (-1, 0)
        if abs(dx) >= abs(dy) * 0.56:
            return [round(min(max(spot[0] + (0.14 if dx > 0 else -0.14), 0.02), 0.98), 3), spot[1]]
        return [spot[0], round(min(max(spot[1] + (0.24 if dy > 0 else -0.24), 0.05), 0.95), 3)]

    def command(self, items, thumb, speed):
        """自己打：暫停思考 → 解除 → 找能放的格子部署；敵人靠近藍門時緊急處理。"""
        use_pause = self.cfg.get("pause_think", True)
        start, paused, events = time.time(), 0.0, []
        deployed = self.units  # 中途重新接手時，仍記得場上有誰
        bad, self.battle_score = [], 0
        # 玩家對部署位置的評價，只會讓那一格比較優先或比較後面
        doors_votes = [s for s in self.formulas.of(self.theme).get("spots", []) if same_map(s["map"], thumb)]
        began = time.time()
        stopped = bool(use_pause and self.pause(True))  # 一進戰鬥就先暫停，再慢慢讀畫面
        if use_pause and not stopped:
            self.say("暫停沒有成功，改為邊打邊想")
        doors = self.find_doors(self.image)
        doors["votes"] = doors_votes
        self.keep_shot(self.image, "start")
        tiles = self.formulas.tiles(self.theme, thumb)
        self.say(f"沒有現成公式，自己試。藍門：{'找到' if doors.get('blue') else '沒找到'}，"
                 f"紅門：{'找到' if doors.get('red') else '沒找到'}")
        slots, cost, left, life = self.read_battle(items)
        full, missing, still, calm, alarm = life, 0, 0, [], False
        last_frame, sped, empty = None, speed != "1X", []
        self.no_green = 0
        self.green_seen = False  # 這場看過綠色格子後，沒亮就代表沒拿到幹員

        def resume():
            nonlocal stopped, paused
            if stopped:
                self.pause(False)
                paused += time.time() - began
                stopped = False

        while time.time() - start < 1200:
            try:
                if not slots and left and not missing:
                    slots = self.read_bar()
                ready = [s for s in slots if cost is None or s["cost"] <= cost]
                if not slots and left:  # 還是讀不到費用：從右到左逐一試
                    ready = [{"cost": None, "x": round(0.96 - 0.045 * i, 3)} for i in range(12)]
                if ready:
                    usable = [s for s in ready if all(abs(s["x"] - x) > 0.02 for x in empty)]
                    if not usable:
                        empty.clear()  # 全部試過一輪，等一下再重來
                        self.stop.wait(1.5 if self.delay else 0)
                    ready = usable
                if missing == 0 and ready and left != 0:
                    if use_pause and not stopped:
                        began = time.time()
                        stopped = self.pause(True)
                    self.think("緊急！敵人靠近藍門，先暫停想辦法" if alarm else
                               "已暫停，想一下怎麼部署" if stopped else "想一下怎麼部署")
                    limit = (20 if alarm else 45) if stopped else 6
                    slot, zone, reason = self.think_deploy(ready, cost, deployed, life, alarm, limit)
                    resume()
                    if zone == "skill":
                        for unit in deployed:
                            unit["next"] = 0
                        self.use_skills(deployed, True)
                        alarm = False
                    elif zone != "wait":
                        done = self.put_down(ready[slot], zone, doors, tiles, deployed, bad, left, reason)
                        if done:
                            at = round(time.time() - start - paused, 2)
                            events += [{"t": max(0.0, at - 1.2), "from": done["from"], "to": done["to"], "dur": 0.3},
                                       {"t": max(0.5, at - 0.6), "from": done["to"], "to": done["aim"], "dur": 0.2}]
                            deployed.append({"zone": zone, "to": done["to"], "since": time.time()})
                            self.latest = {"kind": "battle", "sig": [], "do": None, "map": thumb, "spot": done["to"],
                                           "did": f"部署到{ZONES[zone]}", "why": reason}
                            self.note(items, f"部署到{ZONES[zone]}", reason, "成功")
                            alarm = False
                            empty.clear()
                        else:
                            empty.append(ready[slot]["x"])  # 這張卡拿不起來或放不下，先換別張
                resume()
                # 沒有人可以部署，或情況緊急時，用技能撐住
                if deployed and not missing and (alarm or not ready or left == 0):
                    for pos in self.use_skills(deployed, alarm):
                        events.append({"t": round(time.time() - start - paused, 2), "skill": pos})
                        alarm = False
                if not sped and self.cfg.get("fast", True) and len(deployed) >= 3 and not alarm:
                    self.win.press(KEYS["F"])  # 先站穩再加速
                    sped = True
                self.stop.wait(0.1 if self.delay else 0)
                items = self.look(hud=True)
            except UserBusy:
                stopped = False
                self.standby(items)
                items = self.look(hud=True)
            missing = 0 if self.fighting(items) else missing + 1
            if missing >= 3:
                break
            slots, cost, left, now_life = self.read_battle(items)
            # 緊急狀況：扣血，或藍門附近突然有動靜
            hurt = life is not None and now_life is not None and now_life < life
            life = now_life if now_life is not None else life
            frame, near = self.image, 0
            if last_frame is not None and doors.get("blue"):
                near = self.motion(last_frame, frame, doors["blue"])
            close = len(calm) >= 3 and near > max(max(calm) * 2.5, max(calm) + 0.06)
            if last_frame is not None and len(calm) < 3:
                calm.append(near)  # 開場的平常狀態
            if (hurt or close) and not alarm:
                alarm = True
                self.say("緊急：" + ("目標生命減少" if hurt else "有敵人靠近藍門"))
            # 應該在進行卻完全靜止，可能還停在暫停
            still = 0 if last_frame is None or self.moving(last_frame, frame) else still + 1
            last_frame = frame
            if still >= 4 and not missing:
                self.say("畫面停住了，解除暫停")
                self.win.press(KEYS["SPACE"])
                still = 0
        lost = max(0, full - life) if full is not None and life is not None else 0
        if deployed:
            self.formulas.add_battle(self.theme, thumb, events, "", lost or int(self.battle_score < 0), aim=self.aim)
            self.say(f"這場部署了 {len(deployed)} 位，扣 {lost} 點生命" +
                     ("，下次試別的打法" if lost or self.battle_score < 0 else "，記成公式"))

    def put_down(self, card, zone, doors, tiles, deployed, bad, left, reason):
        """拿起幹員，看哪些格子發亮，放到合適的位置。最多試 3 格。"""
        grab, taken = [card["x"], 0.92], [d["to"] for d in deployed]
        for _ in range(3):
            picked = {}

            def pick(held, before=None, final=True):
                options = self.find_tiles(held, before)
                if not options and not final:
                    return "wait"  # 地板還沒變綠，再等一下
                self.keep_shot(held, "hold")
                w, h = held.size
                self.show(held, [{"text": "可部署", "x": p[0] * w, "y": p[1] * h, "w": w * 0.05, "h": h * 0.07}
                                 for p in options], None)
                if options:
                    self.green_seen = True
                    self.think(f"地板有 {len(options)} 格變綠，挑一格部署到{ZONES[zone]}")
                else:
                    self.no_green += 1
                    self.say("沒看到變綠的地板，先放回去")
                    # 只有連續幾張卡都看不出綠色，才用學過的位置或藍門附近碰運氣
                    if self.green_seen or self.no_green < 3:
                        return None
                    middle = doors.get("blue") or [0.5, 0.45]
                    options = [t["to"] for t in tiles] or [
                        [round(middle[0] + x * 0.065, 3), round(middle[1] + y * 0.11, 3)]
                        for x in range(-4, 5) for y in range(-2, 3) if x or y]
                    options = [p for p in options if 0.08 < p[0] < 0.92 and 0.15 < p[1] < 0.74]
                spot = self.choose_spot(options, zone, doors, taken + bad)
                if not spot:
                    return None
                known = next((t["aim"] for t in tiles if t["to"] == spot), None)
                picked.update(to=spot, aim=known or self.aim_from(spot, doors))
                return spot, picked["aim"]
            self.think(f"部署到{ZONES[zone]}。{reason}")
            if self.busy():
                raise UserBusy("玩家正在操作")
            self.win.deploy(grab, pick)
            if not picked:
                return None
            self.stop.wait(0.4 if self.delay else 0)
            now_left = self.read_battle(self.look(hud=True))[2]
            if left is None or now_left is None or now_left < left:
                return {"from": grab, **picked}
            bad.append(picked["to"])
            self.say("這格放不下去，換一格")
        return None

    def learn(self):
        """從這次紀錄整理經驗，最多 20 條。"""
        if len(self.log) < 3:
            return self.lessons
        system = ("你是《明日方舟》集成戰略教練。根據操作紀錄更新經驗，寫成「遇到什麼畫面時，應該做什麼」。"
                  "玩家的認同與不認同是參考意見，學習背後的判斷方式，不要寫成固定動作或絕對禁止。"
                  "只根據紀錄，不可編造；合併重複內容，刪除被推翻的經驗，最多 12 條，每條 40 字以內，用繁體中文。")
        log = [{**e, "screen": e["screen"][:8]} if isinstance(e, dict) else e for e in self.log[-30:]]
        user = fit({"theme": self.theme, "mode": MODES[self.mode][0], "lessons": self.lessons, "log": log},
                   self.room(system), ("log", "lessons"))
        found = self.ask(self.cfg["model"], system, user, LESSON_SCHEMA)["lessons"]
        found = [str(x).strip()[:200] for x in found if str(x).strip()][:20]
        return found or self.lessons
