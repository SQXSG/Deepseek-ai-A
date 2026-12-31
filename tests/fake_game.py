"""測試用的假遊戲視窗，標題和真正的遊戲相同。"""
import sys
import tkinter as tk
from pathlib import Path

root = tk.Tk()
root.title("明日方舟")
root.geometry("900x600+80+80")
root.configure(bg="white")
label = tk.Label(root, text="READY", font=("Arial", 32), bg="white")
label.pack(pady=90)


def clicked():
    Path(sys.argv[1]).write_text("clicked")
    label.config(text="FINISHED")
    button.destroy()


button = tk.Button(root, text="START", font=("Arial", 40), command=clicked)
button.pack()
root.bind("<space>", lambda e: Path(sys.argv[1] + ".key").write_text("space"))


def front():
    root.lift()
    root.focus_force()


root.after(300, front)
root.after(120000, root.destroy)
root.mainloop()
