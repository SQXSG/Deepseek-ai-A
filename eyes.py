"""大肥魚的眼睛：背景持續截圖、只辨識有變化的地方。"""
import threading
import time


def changed_regions(old, new, limit=6):
    """找出兩張同尺寸截圖不同的區域。回傳 (區域清單, 變化比例)；區域為 (左, 上, 右, 下) 像素。"""
    import cv2
    import numpy as np
    step = 8
    width, height = new.size
    small = (max(1, width // step), max(1, height // step))
    a, b = (np.asarray(im.convert("L").resize(small)).astype("int16") for im in (old, new))
    mask = (abs(a - b) > 14).astype("uint8")
    share = float(mask.mean())
    if not share:
        return [], 0.0
    # 橫向多擴張一些，讓同一行字併成一塊
    mask = cv2.dilate(mask, np.ones((5, 9), "uint8"))
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    boxes = sorted((tuple(int(v) for v in stats[i][:4]) for i in range(1, count)), key=lambda s: -s[2] * s[3])
    out = [(x * step, y * step, min(width, (x + w) * step), min(height, (y + h) * step)) for x, y, w, h in boxes]
    if len(out) > limit:  # 太零碎時合併成一塊，辨識次數才不會太多
        rest = out[limit - 1:]
        out = out[:limit - 1] + [(min(r[0] for r in rest), min(r[1] for r in rest),
                                  max(r[2] for r in rest), max(r[3] for r in rest))]
    return out, share


def box_of(item):
    w, h = item.get("w", 0) / 2, item.get("h", 0) / 2
    return item["x"] - w, item["y"] - h, item["x"] + w, item["y"] + h


def touch(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


class Eyes:
    """read 是整張圖的文字辨識。scan 只重讀有變化的區域，並定期重讀整張避免漏字。"""
    FULL_EVERY = 12.0

    def __init__(self, read, fps=5):
        """fps 是每秒次數，或會回傳次數的函式（自動）。"""
        self.read, self.fps = read, fps if callable(fps) else lambda: fps
        self.base, self.items, self.full_at = None, [], 0.0
        self.frame, self.frame_at, self.stats = None, 0.0, {"full": 0, "part": 0, "same": 0}
        self.lock = threading.Lock()

    def scan(self, image, full=False, hud=False):
        """辨識畫面。hud 只讀作戰資訊列（上方與下方），不讀一直在動的戰場。"""
        with self.lock:
            if hud:
                return self.read_parts(image, [(0, 0, image.size[0], int(image.size[1] * 0.12)),
                                               (0, int(image.size[1] * 0.58), image.size[0], image.size[1])])
            if full or self.base is None or self.base.size != image.size or \
                    time.time() - self.full_at > self.FULL_EVERY:
                return self.keep(image, self.read(image), "full")
            regions, share = changed_regions(self.base, image)
            if not regions:
                self.stats["same"] += 1
                return [dict(i) for i in self.items]
            if share > 0.3:
                return self.keep(image, self.read(image), "full")
            grown = [self.grow(r, image.size) for r in regions]
            if sum((r[2] - r[0]) * (r[3] - r[1]) for r in grown) > 0.5 * image.size[0] * image.size[1]:
                return self.keep(image, self.read(image), "full")
            kept = [i for i in self.items if not any(touch(box_of(i), r) for r in grown)]
            return self.keep(image, kept + self.read_parts(image, grown), "part")

    def grow(self, region, size):
        """把區域擴大到完整包含碰到的舊文字，避免只讀到半個字。"""
        left, top, right, bottom = region
        for _ in range(3):
            for item in self.items:
                b = box_of(item)
                if touch(b, (left, top, right, bottom)):
                    left, top, right, bottom = min(left, b[0]), min(top, b[1]), max(right, b[2]), max(bottom, b[3])
        pad = 16
        return (int(max(0, left - pad)), int(max(0, top - pad)),
                int(min(size[0], right + pad)), int(min(size[1], bottom + pad)))

    def read_parts(self, image, regions):
        out = []
        for left, top, right, bottom in regions:
            if right - left < 8 or bottom - top < 8:
                continue
            for it in self.read(image.crop((left, top, right, bottom))):
                moved = {**it, "x": it["x"] + left, "y": it["y"] + top}
                if not any(o["text"] == moved["text"] and touch(box_of(o), box_of(moved)) for o in out):
                    out.append(moved)
        return out

    def keep(self, image, items, kind):
        self.stats[kind] += 1
        self.base = image
        self.items = sorted((dict(i) for i in items), key=lambda i: (i["y"] // 12, i["x"]))
        if kind == "full":
            self.full_at = time.time()
        return [dict(i) for i in self.items]

    def glance(self, capture, age=0.35):
        """最近一張截圖；太舊就立刻補拍一張。"""
        frame, at = self.frame, self.frame_at
        if frame is not None and time.time() - at < age:
            return frame
        return capture()

    def watch(self, capture, stop, on_frame=lambda image: None):
        """背景每秒截圖 fps 次，直到 stop。視窗暫時離開時略過。"""
        while not stop.is_set():
            began = time.time()
            try:
                image = capture()
                self.frame, self.frame_at = image, time.time()
                on_frame(image)
            except Exception:  # 視窗切走或縮小，下一次再看
                pass
            stop.wait(max(0.01, 1 / max(1, self.fps()) - (time.time() - began)))
