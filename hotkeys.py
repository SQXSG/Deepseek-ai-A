"""快捷鍵：可以用哪些鍵、預設值，以及有沒有和別的功能重複。"""
from brain import KEYS

HOTKEYS = {c: ord(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" if c not in KEYS}
HOTKEYS.update({f"F{i}": 0x6F + i for i in range(1, 13)})
NAMES = {"hotkey": "開始／停止", "like": "正讚", "dislike": "倒讚"}
NORMAL = {"hotkey": "P", "like": "K", "dislike": "L"}
GAME = {"E": "開技能", "Q": "撤退", "F": "倍速", "V": "放棄行動", "SPACE": "暫停", "ESC": "返回"}
SHOW = {"SPACE": "空白鍵", "ESC": "Esc"}
CODES = {vk: key for key, vk in {**HOTKEYS, **KEYS}.items()}
# 輸入時不理會：滑鼠按鍵、Shift／Ctrl／Alt、大寫鎖定、Windows 鍵、輸入法
SKIP = {*range(1, 8), 0x10, 0x11, 0x12, 0x14, 0x5B, 0x5C, *range(0xA0, 0xA6), *range(0x15, 0x1B), 0x1C, 0x1D, 0xE5, 0xE7}
WATCHED = [vk for vk in range(8, 0xDF) if vk not in SKIP]


def problem(name, vk, used):
    """這個鍵不能用的原因；可以用就回傳空字串。used 是 {功能: 目前的鍵}。"""
    key = CODES.get(vk)
    if not key:
        return "請用英文字母、數字或 F1 到 F12"
    if key in GAME:
        return f"{SHOW.get(key, key)} 已被「遊戲的{GAME[key]}」使用"
    other = next((n for n, k in used.items() if n != name and k == key), None)
    return f"{key} 已被「{NAMES[other]}」使用" if other else ""
