"""測試用的假遊戲視窗：首頁 START → 戰鬥（拖曳部署）→ 要按 ✓ 的卡片 → FINISHED。"""
import sys
import tkinter as tk
from pathlib import Path

out = Path(sys.argv[1])
root = tk.Tk()
root.title("明日方舟")
root.geometry("900x600+80+80")
root.configure(bg="white")
label = tk.Label(root, text="READY ROOM", font=("Arial", 30), bg="white")
label.pack(pady=(130, 30))
canvas = tk.Canvas(root, width=860, height=280, bg="white", highlightthickness=0)


def note(text):
    with out.open("a") as f:
        f.write(text + "\n")


def clicked():
    note("start")
    button.destroy()
    label.config(text="DEPLOY LEFT")
    canvas.pack()
    canvas.create_rectangle(380, 20, 480, 120, fill="#3159e0")
    canvas.create_rectangle(640, 180, 740, 270, fill="#ff7a2f")


def picked(e):
    note("tick")
    canvas.pack_forget()
    label.config(text="FINISHED")


def released(e):
    if e.x < 520:  # 從右下拖到左邊才算部署
        note("deploy")
        label.config(text="PICK CARD")
        canvas.delete("all")
        canvas.config(bg="#103030")
        canvas.create_oval(405, 120, 455, 170, fill="white", outline="white", tags="tick")
        canvas.create_line(418, 146, 427, 155, 443, 136, fill="#103030", width=6, tags="tick")
        canvas.unbind("<ButtonRelease-1>")
        canvas.tag_bind("tick", "<Button-1>", picked)


button = tk.Button(root, text="START", font=("Arial", 36), command=clicked)
button.pack()
canvas.bind("<ButtonPress-1>", lambda e: None)
canvas.bind("<ButtonRelease-1>", released)
root.bind("<space>", lambda e: note("space"))
root.after(300, lambda: (root.lift(), root.focus_force()))
root.after(180000, root.destroy)
root.mainloop()
