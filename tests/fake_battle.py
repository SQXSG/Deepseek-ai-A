"""測試用的假戰場：敵人會走動、空白鍵暫停、拿起幹員才顯示可部署的綠色格子。"""
import sys
import tkinter as tk
from pathlib import Path

out = Path(sys.argv[1])
root = tk.Tk()
root.title("明日方舟")
root.geometry("900x600+80+80")
c = tk.Canvas(root, width=900, height=600, bg="#55585c", highlightthickness=0)
c.pack()
TILES = [(230, 250), (320, 200), (460, 330)]
state = {"paused": False, "held": None, "spot": None, "left": 2, "x": 690, "used": [], "over": False, "picked": None, "casts": 0}
cards = {700: "12", 800: "15"}


def note(text):
    with out.open("a") as f:
        f.write(text + "\n")


def draw():
    c.delete("all")
    if state["over"]:
        c.create_text(450, 300, text="FINISHED", font=("Arial", 36), fill="white")
        return
    c.create_rectangle(125, 225, 175, 275, fill="#2060ff", outline="")
    c.create_rectangle(715, 225, 765, 275, fill="#ff3020", outline="")
    c.create_oval(state["x"] - 14, 300, state["x"] + 14, 328, fill="#e8e8e8")
    c.create_rectangle(0, 470, 900, 600, fill="#202020", outline="")
    for x, cost in cards.items():
        c.create_rectangle(x - 40, 475, x + 40, 595, fill="#404040", outline="")
        c.create_text(x, 492, text=cost, font=("Arial", 20, "bold"), fill="white")
    c.create_text(850, 400, text="20", font=("Arial", 26, "bold"), fill="white")
    c.create_text(650, 440, text=f"DEPLOY LEFT {state['left']}", font=("Arial", 20, "bold"), fill="white")
    if state["held"]:
        for x, y in TILES:
            if (x, y) not in state["used"]:
                c.create_rectangle(x - 26, y - 26, x + 26, y + 26, fill="#5f8f68", outline="")  # 半透明綠疊在灰色地板上
    if state["picked"]:
        c.create_text(450, 130, text="RETREAT", font=("Arial", 26, "bold"), fill="white")
    for x, y in state["used"]:
        c.create_rectangle(x - 20, y - 20, x + 20, y + 20, fill="#c8b060", outline="")


def tick():
    if not state["paused"]:
        state["x"] -= 3
        if state["x"] < 300:
            state["x"] = 690
        draw()
    root.after(60, tick)


def press(e):
    if state["spot"]:
        return
    state["held"] = None if state["paused"] else next(
        (x for x in cards if abs(x - e.x) < 45 and e.y > 470), None)
    # 點選已部署的幹員才會出現技能與撤退
    state["picked"] = next((t for t in state["used"] if abs(t[0] - e.x) < 24 and abs(t[1] - e.y) < 24), None)


def release(e):
    if state["spot"]:
        x, y = state["spot"]
        note("aim " + ("right" if e.x - x > 40 else "other"))
        state["used"].append(state["spot"])
        state["left"] -= 1
        state["spot"] = None
    elif state["held"]:
        hit = next((t for t in TILES if abs(t[0] - e.x) < 26 and abs(t[1] - e.y) < 26
                    and t not in state["used"]), None)
        if hit:
            note(f"deploy {TILES.index(hit)}")
            state["spot"] = hit
            del cards[state["held"]]
        state["held"] = None
    draw()


def skill(e):
    if state["picked"]:
        note("skill")
        state["picked"] = None
        state["casts"] += 1
        if state["casts"] == 2:
            root.after(2500, lambda: (state.update(over=True), draw()))


def space(e):
    state["paused"] = not state["paused"]
    note("pause" if state["paused"] else "resume")


c.bind("<ButtonPress-1>", press)
c.bind("<ButtonRelease-1>", release)
root.bind("<space>", space)
root.bind("e", skill)
root.after(300, lambda: (root.lift(), root.focus_force()))
root.after(180000, root.destroy)
tick()
root.mainloop()
