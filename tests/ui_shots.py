"""只在測試分支使用：把控制台每一頁的樣子印到紀錄裡。"""
import base64, ctypes, io, os, sys, tempfile, time
from pathlib import Path
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import fatfish
from PIL import ImageGrab
ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
fatfish.DATA.mkdir(parents=True)
fatfish.App.watch = lambda self: None
app = fatfish.App()
def pump(s):
    end = time.time() + s
    while time.time() < end:
        app.root.update(); time.sleep(.01)
def shot(name):
    app.root.attributes("-topmost", True); app.root.geometry("+40+10"); pump(.6)
    r = app.root; x, y = r.winfo_rootx(), r.winfo_rooty()
    im = ImageGrab.grab((x - 8, y - 32, x + r.winfo_width() + 8, y + r.winfo_height() + 8))
    b = io.BytesIO(); im.convert("RGB").save(b, "WEBP", quality=70)
    t = base64.b64encode(b.getvalue()).decode()
    for i in range(0, len(t), 3000): print(f"SHOT {name} {t[i:i+3000]}")
good = {"game": True, "ollama": True, "model": True, "rights": True}
app.show_checks(good)
app.cfg["picks"] = {"沉淪者的黑流樹海": {"level": "12", "squad": "突擊戰術分隊", "combo": "隨心所欲", "star": True}}
app.theme.set("沉淪者的黑流樹海"); app.change_theme(); shot("light-a")
app.mode_cards["money"].invoke(); shot("light-b")
print("DONE", app.root.winfo_width(), app.root.winfo_height(), app.skin.scale)
sys.stdout.flush(); os._exit(0)
