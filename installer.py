"""大肥魚安裝程式：確認後安裝到使用者資料夾並建立桌面捷徑。"""
import os
import shutil
import struct
import subprocess
import sys
import threading
from pathlib import Path

SRC = Path(__file__).resolve().parent
DEST = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Fatfish"
FILES = ["fatfish.py", "checks.py", "requirements.txt", "fatfish.ico"]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

SHORTCUT_PS = """$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$d=[Environment]::GetFolderPath('Desktop')
$p=Join-Path $d 'Fatfish-setup.lnk'
$s=(New-Object -ComObject WScript.Shell).CreateShortcut($p)
$s.TargetPath=$env:FF_TARGET
$s.Arguments='"'+$env:FF_SCRIPT+'"'
$s.WorkingDirectory=$env:FF_DIR
$s.IconLocation=$env:FF_ICON
$s.Save()
Write-Output $d"""


def problem():
    """回傳無法安裝的原因；可以安裝則回傳空字串。"""
    if sys.version_info < (3, 10) or struct.calcsize("P") != 8:
        return "需要 64 位元的 Python 3.10 以上版本"
    missing = [f for f in FILES if not (SRC / f).exists()]
    if missing:
        return "檔案不完整，請先把 ZIP「解壓縮全部」再安裝"
    return ""


def run(args, **kw):
    out = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                         errors="replace", creationflags=NO_WINDOW, **kw)
    if out.returncode:
        raise RuntimeError((out.stderr or out.stdout).strip()[-600:])
    return out.stdout.strip()


def install(say, shortcut=True):
    say("1/4 複製程式")
    DEST.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        if (SRC / name).resolve() != (DEST / name).resolve():
            shutil.copy2(SRC / name, DEST / name)
    python = DEST / ".venv/Scripts/python.exe"
    say("2/4 安裝套件，可能需要幾分鐘")
    if not python.exists():
        run([sys.executable, "-m", "venv", str(DEST / ".venv")])
    run([str(python), "-m", "pip", "install", "--disable-pip-version-check",
         "-r", str(DEST / "requirements.txt")])
    say("3/4 確認文字辨識可以使用")
    run([str(python), "-c", "from rapidocr import RapidOCR; RapidOCR()"], cwd=DEST)
    if shortcut:
        say("4/4 建立桌面捷徑")
        env = {**os.environ, "FF_TARGET": str(DEST / ".venv/Scripts/pythonw.exe"),
               "FF_SCRIPT": str(DEST / "fatfish.py"), "FF_DIR": str(DEST),
               "FF_ICON": str(DEST / "fatfish.ico")}
        desktop = Path(run(["powershell", "-NoProfile", "-Command", SHORTCUT_PS], env=env))
        (desktop / "Fatfish-setup.lnk").replace(desktop / "大肥魚.lnk")


def launch():
    subprocess.Popen([str(DEST / ".venv/Scripts/pythonw.exe"), str(DEST / "fatfish.py")], cwd=DEST)


def main():
    import tkinter as tk
    from tkinter import ttk
    root = tk.Tk()
    root.title("安裝大肥魚")
    root.resizable(False, False)
    box = tk.Frame(root, padx=24, pady=20, bg="white")
    box.pack()
    font = "Microsoft JhengHei UI"
    tk.Label(box, text="安裝大肥魚", font=(font, 18, "bold"), bg="white", fg="#17306e").pack(anchor="w")
    tk.Label(box, text=f"會安裝到：\n{DEST}\n並從網路下載需要的套件。", justify="left",
             font=(font, 10), bg="white", wraplength=400).pack(anchor="w", pady=10)
    want = tk.BooleanVar(value=True)
    tk.Checkbutton(box, text="在桌面建立「大肥魚」捷徑", variable=want, bg="white",
                   font=(font, 10)).pack(anchor="w")
    status = tk.Label(box, text=problem(), justify="left", font=(font, 10), bg="white",
                      fg="#b3261e", wraplength=400)
    status.pack(anchor="w", pady=8)
    bar = ttk.Progressbar(box, mode="indeterminate", length=400)
    bar.pack()
    button = tk.Button(box, text="確認安裝", font=(font, 12, "bold"), bg="#3159e0", fg="white",
                       padx=20, pady=6)
    button.pack(anchor="e", pady=(16, 0))
    events, state = [], {"busy": False}

    def work(shortcut):
        try:
            install(lambda t: events.append(("say", t)), shortcut)
            events.append(("done", "安裝完成"))
        except Exception as e:  # 顯示給使用者
            events.append(("fail", f"安裝失敗：{e}"))

    def begin():
        state["busy"] = True
        button.config(state="disabled")
        bar.start(12)
        threading.Thread(target=work, args=(want.get(),), daemon=True).start()

    def finish():
        launch()
        root.destroy()

    def poll():
        while events:
            kind, text = events.pop(0)
            status.config(text=text, fg="#b3261e" if kind == "fail" else "#17306e")
            if kind != "say":
                state["busy"] = False
                bar.stop()
                button.config(state="normal", text="立即啟動" if kind == "done" else "再試一次",
                              command=finish if kind == "done" else begin)
        root.after(100, poll)

    button.config(command=begin, state="disabled" if problem() else "normal")
    root.protocol("WM_DELETE_WINDOW", lambda: None if state["busy"] else root.destroy())
    poll()
    root.mainloop()


if __name__ == "__main__":
    main()
