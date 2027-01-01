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


def preview(image, items, mark=None, width=384, icons=None):
    """畫出 DeepSeek 看到的內容。

    綠框可互動、灰框暫時不能按、黃框資訊、白框說明文字、藍框圖示、紅圈是上次點的位置；背景不框。"""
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
        kind = it.get("kind", "button")
        box(it, "#ffd23c" if kind == "info" else "#8a8a8a" if it.get("dim") else
            "#35e06a" if kind == "button" else "#ffffff")
    for icon in find_icons(image, items) if icons is None else icons:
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


def color_name(rgb):
    """把顏色說成一般用語，讓只讀文字的模型也知道。"""
    import colorsys
    hue, sat, value = colorsys.rgb_to_hsv(*(float(c) / 255 for c in rgb))
    if value < 0.16:
        return "黑色"
    if sat < 0.16:
        return "白色" if value > 0.85 else "淺灰" if value > 0.6 else "灰色" if value > 0.32 else "深灰"
    hue *= 360
    name = ("紅" if hue < 15 or hue >= 340 else "橘" if hue < 40 else "黃" if hue < 68 else "綠" if hue < 165
            else "青" if hue < 190 else "藍" if hue < 255 else "紫" if hue < 300 else "粉紅")
    return ("深" if value < 0.5 else "") + name + ("" if value < 0.5 else "色")


def place_name(x, y, size):
    """大概的位置，例如右下。"""
    side = "左" if x < size[0] / 3 else "右" if x > size[0] * 2 / 3 else "中"
    level = "上" if y < size[1] / 3 else "下" if y > size[1] * 2 / 3 else ""
    return ("正中間" if side == "中" else side + "側") if not level else side + level


def classify(image, items):
    """替每段文字標上類別與底色：button 可互動、info 資訊數字、text 說明文字。"""
    import re
    import numpy as np
    rgb = np.asarray(image.convert("RGB")).astype("int16")
    height, width = rgb.shape[:2]

    def patch(left, top, right, bottom):
        part = rgb[max(0, int(top)):max(0, int(bottom)), max(0, int(left)):max(0, int(right))].reshape(-1, 3)
        return (np.median(part, axis=0), float(part.std(axis=0).mean())) if len(part) >= 6 else None
    for it in items:
        text, w, h = it["text"].replace(" ", ""), it.get("w", 0), it.get("h", 0)
        if not w or not h:
            continue
        left, right, top, bottom = it["x"] - w / 2, it["x"] + w / 2, it["y"] - h / 2, it["y"] + h / 2
        near = [patch(left, top - h * 0.2, right, top), patch(left, bottom, right, bottom + h * 0.2),
                patch(left - h * 0.35, top, left - 2, bottom), patch(right + 2, top, right + h * 0.35, bottom)]
        near = [p for p in near if p]
        if not near:
            continue
        base = np.median([p[0] for p in near], axis=0)
        it["color"] = color_name(base)
        it["where"] = place_name(it["x"], it["y"], (width, height))
        # 按鈕是一塊有邊界的底色：文字旁邊平整，往外走一段距離顏色就變了
        # 允許一邊有花紋或漸層
        flat = sum(p[1] < 34 and abs(p[0] - base).max() < 42 for p in near) >= max(1, len(near) - 1)
        edges = 0
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            for far in (0.7, 1.1, 1.6, 2.4, 3.4):
                cx = it["x"] + dx * (w / 2 + h * far)
                cy = it["y"] + dy * (h / 2 + h * far)
                spot = patch(cx - h * 0.2, cy - h * 0.2, cx + h * 0.2, cy + h * 0.2)
                if spot and abs(spot[0] - base).max() > 24:
                    edges += 1
                    break
        if re.fullmatch(r"[\d/.,%:：+\-◂◀<>xX×LVlv]+", text):
            it["kind"] = "info"
        elif flat and edges >= 3 and len(text) <= 10:
            it["kind"] = "button"
        else:
            it["kind"] = "text"
    return items


def skill_slots(image, left, y):
    """編隊卡片上的技能。left、y 是幹員名字的左緣與中心（像素）。

    回傳 [{"n": 第幾技能, "pos": 比例座標, "on": 是否選中}]，只列出可以使用的技能。"""
    import numpy as np
    rgb = np.asarray(image.convert("RGB"))
    height, width = rgb.shape[:2]
    sx, sy = width / 1920, height / 1079

    def part(x0, y0, x1, y1):
        return rgb[max(0, int(y0)):max(0, int(y1)), max(0, int(x0)):max(0, int(x1))]
    out = []
    for k in range(3):
        cx, cy = left + (77 * k - 19) * sx, y - 54 * sy
        tag = part(cx - 38 * sx, cy - 42 * sy, cx - 25 * sx, cy - 27 * sy)  # 左上角的技能等級小黑框
        bar = part(cx - 28 * sx, cy + 33 * sy, cx + 28 * sx, cy + 36 * sy)  # 選中時下方的白色橫條
        if not tag.size or not bar.size:
            continue
        light = tag.max(axis=2)
        if not ((light < 70).mean() > 0.58 and 0.06 < (light > 170).mean() < 0.4):
            continue  # 上鎖或沒有這個技能
        out.append({"n": k + 1, "pos": [round(cx / width, 4), round(cy / height, 4)],
                    "on": bool((bar.min(axis=2) > 215).mean() > 0.7)})
    return out


def find_ticks(image):
    """找白色圓形的 ✓ 確認按鈕。✕ 和其他圓形圖案不算。"""
    import cv2
    import numpy as np
    gray = np.asarray(image.convert("L"))
    height = gray.shape[0]
    mask = (gray > 205).astype("uint8")
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    out = []
    for x, y, w, h, _ in stats[1:count].tolist():
        if not (height * 0.022 <= h <= height * 0.11 and 0.85 <= w / h <= 1.18):
            continue
        part = mask[y:y + h, x:x + w]
        yy, xx = np.mgrid[0:h, 0:w]
        xx, yy = (xx + 0.5) / w, (yy + 0.5) / h
        far = np.hypot(xx - 0.5, yy - 0.5) * 2
        if part[(far > 0.78) & (far < 0.95)].mean() < 0.9 or part[far > 1.12].mean() > 0.35:
            continue  # 不是實心圓
        ink = (part == 0) & (far < 0.75)
        if not 0.1 < ink[far < 0.75].mean() < 0.5:
            continue
        ix, iy = xx[ink], yy[ink]
        # ✓：左上角是空的，右上角有筆畫，最低點在中間偏左
        left = ((ix < 0.42) & (iy < 0.4)).mean()
        right = ((ix > 0.58) & (iy < 0.5)).mean()
        low = ix[iy > iy.max() - 0.08].mean()
        if left < 0.03 and right > 0.15 and 0.3 < low < 0.55 and ix.max() - ix.min() > 0.45:
            out.append({"text": "✓ 確認按鈕", "x": x + w / 2, "y": y + h / 2, "w": float(w), "h": float(h)})
    return out
