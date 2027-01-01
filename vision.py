"""看畫面：文字辨識，以及找出沒有文字的圖示按鈕（例如 ✓）。"""


class Reader:
    """畫面文字辨識。"""

    def __init__(self):
        self.engine = None

    def __call__(self, image):
        import numpy as np
        if self.engine is None:
            from rapidocr import RapidOCR
            self.engine = RapidOCR()
        out = self.engine(np.asarray(image.convert("RGB"))[:, :, ::-1].copy())
        if out.boxes is None or out.txts is None:
            return []
        items = []
        for box, text, score in zip(out.boxes, out.txts, out.scores):
            text = text.strip()
            if not text or float(score) < 0.6 or "大肥" in text:  # 略過自己的提示
                continue
            xs, ys = [float(p[0]) for p in box], [float(p[1]) for p in box]
            items.append({"text": text, "x": sum(xs) / 4, "y": sum(ys) / 4,
                          "w": max(xs) - min(xs), "h": max(ys) - min(ys)})
        return items[:80]


def find_icons(image, items, limit=8):
    """找出明亮、接近圓形或方形、又不是文字的區塊。上方工具列不列入。"""
    import cv2
    import numpy as np
    gray = np.asarray(image.convert("L"))
    height, width = gray.shape
    mask = (gray > 205).astype("uint8")
    count, _, stats, centers = cv2.connectedComponentsWithStats(mask, connectivity=8)
    found = []
    for i in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[i])
        if not (height * 0.022 <= h <= height * 0.11 and 0.65 <= w / h <= 1.55):
            continue
        fill = area / (w * h)
        cx, cy = x + w / 2, y + h / 2
        if fill < 0.4 or cy < height * 0.12:
            continue
        if any(abs(cx - t["x"]) < (t.get("w", 0) + w) / 2 and abs(cy - t["y"]) < (t.get("h", 0) + h) / 2
               for t in items if len(t["text"]) > 1):  # ✓ 常被誤認成單一字元，不能排除
            continue
        # 圓形按鈕：四個角是空的，中間是滿的
        part = mask[y:y + h, x:x + w]
        k = max(1, h // 8)
        corners = np.mean([part[:k, :k].mean(), part[:k, -k:].mean(),
                           part[-k:, :k].mean(), part[-k:, -k:].mean()])
        found.append((fill - corners, {"x": cx, "y": cy, "w": float(w), "h": float(h)}))
    found.sort(key=lambda f: -f[0])
    icons = [icon for _, icon in found[:limit]]
    for icon in icons:
        near = min(items, key=lambda t: abs(t["x"] - icon["x"]) + abs(t["y"] - icon["y"]), default=None)
        if near:
            side = "下方" if icon["y"] > near["y"] + near.get("h", 0) / 2 else \
                "上方" if icon["y"] < near["y"] - near.get("h", 0) / 2 else \
                "右邊" if icon["x"] > near["x"] else "左邊"
            icon["text"] = f"圖示：在「{near['text'][:12]}」{side}"
        else:
            icon["text"] = "圖示"
    return icons


def _area(image, left, top, right, bottom):
    """某個區域（以畫面比例表示）的平均顏色與最大變化。"""
    from PIL import ImageStat
    width, height = image.size
    stat = ImageStat.Stat(image.convert("RGB").crop((
        int(left * width), int(top * height), int(right * width), int(bottom * height))))
    return stat.mean, max(stat.stddev)


def find_back(image):
    """左上角的返回按鈕（一條深灰色橫條）。地圖與戰鬥畫面沒有它，會回傳 None。"""
    bar, noise = _area(image, 0.06, 0.022, 0.108, 0.066)
    gap, _ = _area(image, 0.1135, 0.02, 0.121, 0.066)
    if noise < 6 and all(35 < c < 70 for c in bar) and abs(gap[1] - bar[1]) > 40:
        return [0.085, 0.043]
    return None


def start_ready(image):
    """編隊畫面右下角是否有橘色的「開始行動」。"""
    color, _ = _area(image, 0.775, 0.91, 0.975, 0.975)
    return color[0] > 150 and color[0] - color[2] > 40


def moved(a, b):
    """兩張截圖是否有東西在動，用來判斷戰鬥是否已暫停。"""
    from PIL import ImageChops
    a, b = (im.convert("L").resize((480, 270)) for im in (a, b))
    return sum(ImageChops.difference(a, b).histogram()[24:]) >= 6
