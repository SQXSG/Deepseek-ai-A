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


def find_doors(image):
    """找藍門（要守的）與紅門（敵人出口）。回傳比例座標，找不到為 None。"""
    import cv2
    import numpy as np
    rgb = np.asarray(image.convert("RGB")).astype("int16")
    height, width = rgb.shape[:2]
    red, green, blue = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    masks = {"blue": (blue > 150) & (blue - red > 80) & (blue - green > 25),
             "red": (red > 150) & (red - green > 90) & (red - blue > 70)}
    out = {}
    for name, mask in masks.items():
        mask = mask.astype("uint8")
        mask[:int(height * 0.12)] = 0  # 上方資訊列
        mask[int(height * 0.76):] = 0  # 下方幹員列
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), "uint8"))
        count, _, stats, centers = cv2.connectedComponentsWithStats(mask)
        sizes = [(int(stats[i][4]), i) for i in range(1, count)
                 if 0.0004 < stats[i][4] / (width * height) < 0.03
                 and 0.3 < stats[i][2] / max(stats[i][3], 1) < 3]
        out[name] = None
        if sizes:
            x, y = centers[max(sizes)[1]]
            out[name] = [round(float(x) / width, 3), round(float(y) / height, 3)]
    return out


def green_tiles(image, before=None, limit=24):
    """拿起幹員時，遊戲會把能部署的地板變成綠色。回傳各格中心的比例座標。

    before 是拿起之前的截圖，用來排除地圖上本來就綠的草地。顏色條件由嚴到寬試三次。"""
    import cv2
    import numpy as np

    def greenness(im):
        rgb = np.asarray(im.convert("RGB")).astype("int16")
        return rgb[..., 1] - np.maximum(rgb[..., 0], rgb[..., 2]), rgb[..., 1]
    green, light = greenness(image)
    height, width = green.shape
    gain = green
    if before is not None and before.size == image.size:
        old = greenness(before)[0].clip(0, 255).astype("uint8")
        # 拿起幹員時鏡頭會稍微移動，所以和附近原本最綠的地方比較
        gain = green - cv2.dilate(old, np.ones((25, 25), "uint8")).astype("int16")
    for need in (24, 14, 8):
        mask = ((green > need) & (gain > need * 0.6) & (light > 60)).astype("uint8")
        mask[:int(height * 0.12)] = 0
        mask[int(height * 0.78):] = 0
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), "uint8"))
        if mask.mean() > 0.6:
            continue  # 整片都綠，不是格子
        depth = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
        out, apart = [], int(width * 0.045)
        while len(out) < limit:
            _, best, _, (x, y) = cv2.minMaxLoc(depth)
            if best < width * 0.011:
                break
            out.append([round(x / width, 3), round(y / height, 3)])
            cv2.circle(depth, (x, y), apart, 0, -1)
        if out:
            return out
    return []


def motion_near(a, b, spot):
    """某個位置附近的變化量（0 到 1），用來發現敵人靠近藍門。"""
    from PIL import ImageChops
    width, height = a.size
    box = (max(0, int((spot[0] - 0.09) * width)), max(0, int((spot[1] - 0.13) * height)),
           min(width, int((spot[0] + 0.09) * width)), min(height, int((spot[1] + 0.13) * height)))
    diff = ImageChops.difference(a.crop(box).convert("L"), b.crop(box).convert("L")).histogram()
    return sum(diff[28:]) / max(sum(diff), 1)


def dim_flags(image, items):
    """每段文字是不是灰暗的。遊戲常用灰暗表示現在不能按；文字辨識本身看不出差別。"""
    import numpy as np
    light = np.asarray(image.convert("RGB")).max(axis=2)
    out = []
    for it in items:
        w, h = it.get("w", 0), it.get("h", 0)
        part = light[max(0, int(it["y"] - h / 2)):int(it["y"] + h / 2),
                     max(0, int(it["x"] - w / 2)):int(it["x"] + w / 2)]
        out.append(bool(part.size and np.percentile(part, 97) < 172))
    return out


def preview(image, items, mark=None, width=384):
    """畫出 DeepSeek 看到的內容：綠框是亮的文字、灰框是灰暗的、藍框是圖示、紅圈是上次點的位置。"""
    import base64
    import io
    from PIL import ImageDraw
    scale = width / image.size[0]
    small = image.convert("RGB").resize((width, max(1, int(image.size[1] * scale))))
    draw = ImageDraw.Draw(small)

    def box(it, color):
        x, y, w, h = (it.get(k, 0) * scale for k in ("x", "y", "w", "h"))
        draw.rectangle((x - w / 2 - 1, y - h / 2 - 1, x + w / 2 + 1, y + h / 2 + 1), outline=color)
    for it in items:
        box(it, "#9a9a9a" if it.get("dim") else "#35e06a")
    for icon in find_icons(image, items):
        box(icon, "#4aa3ff")
    if mark:
        x, y = mark[0] * small.size[0], mark[1] * small.size[1]
        draw.ellipse((x - 9, y - 9, x + 9, y + 9), outline="#ff3b30", width=3)
    data = io.BytesIO()
    small.save(data, "PNG")
    return base64.b64encode(data.getvalue())


def card_rank(image, x, y):
    """由招募卡片上的圖示判斷精英化（0 到 2）與星級。x、y 是「招募」字樣的位置。"""
    import numpy as np
    rgb = np.asarray(image.convert("RGB"))
    height, width = rgb.shape[:2]

    def part(left, top, right, bottom):
        return rgb[max(0, int(y + top * height)):max(0, int(y + bottom * height)),
                   max(0, int(x + left * width)):max(0, int(x + right * width))]
    wing = part(-0.1275, -0.014, -0.1135, 0.032)
    solid = float((wing.min(axis=2) > 220).mean()) if wing.size else 0.0
    elite = 2 if solid > 0.125 else 1 if solid > 0.045 else 0  # 空心是 0，一對實心是 1，兩對是 2
    strip = part(0.035, -0.052, 0.048, -0.036)
    if not strip.size:
        return elite, None
    red, green, blue = (float(v) for v in np.median(strip.reshape(-1, 3), axis=0))
    if red > 110 and red > green * 2.2:
        stars = 6
    elif red > green * 1.05 and green > blue * 1.12:
        stars = 5
    elif red > green * 1.2 and blue > green * 1.1:
        stars = 4
    else:
        stars = 3
    return elite, stars


def card_levels(image, spots, read):
    """把每張卡黃圈裡的等級放大、排成一列再辨識。回傳等級清單，讀不到為 None。"""
    from PIL import Image, ImageChops
    width, height = image.size
    w, h, zoom, step = 0.0137 * width, 0.022 * height, 4, 260
    sheet = Image.new("RGB", (step * len(spots) + 60, 200), (45, 45, 45))
    for i, (x, y) in enumerate(spots):
        cx, cy = x - 0.1315 * width, y + 0.0585 * height
        cut = image.convert("RGB").crop((int(cx - w / 2), int(cy - h / 2), int(cx + w / 2), int(cy + h / 2)))
        # 黃圈的藍色很低，取三色最小值後只剩白色數字
        red, green, blue = cut.split()
        cut = ImageChops.darker(ImageChops.darker(red, green), blue).resize(
            (int(w * zoom), int(h * zoom)), Image.LANCZOS).convert("RGB")
        sheet.paste(cut, (i * step + 60, 100 - cut.size[1] // 2))
    out = [None] * len(spots)
    for it in read(sheet):
        digits = "".join(c for c in it["text"] if c.isdigit())
        i = int((it["x"] - 60) // step)
        if digits and 0 <= i < len(out) and 1 <= int(digits) <= 90:
            out[i] = int(digits)
    return out
