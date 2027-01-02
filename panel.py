"""大肥魚控制台的介面：左側分頁，右側內容，明亮與灰暗兩種配色。"""
import io
import tkinter as tk

import hotkeys
import picks
from brain import MODES, THEMES
from version import VERSION

FONT = "Microsoft JhengHei UI"
TABS = {"start": "開始", "play": "玩法", "keys": "快捷鍵", "more": "進階"}
LOOKS = {"light": "明亮", "dark": "灰暗"}
COLORS = {
    "light": dict(bg="#f4f7ff", side="#17306e", side_hover="#24428c", side_text="#ffffff", side_muted="#c3d0f7",
                  card="#ffffff", hover="#eaf0ff", text="#17306e", muted="#4a5c8f", line="#a9bbef", soft="#d3ddf8",
                  accent="#3159e0", accent_hover="#2446b5", pick="#e6edff", ok="#15703a", bad="#b02a1d", bad_bg="#fdeeec",
                  link="#2748c4", navon="#f4f7ff", off="#e1e7f6", off_text="#67759c", wait="#8b96b3"),
    "dark": dict(bg="#22252c", side="#181a20", side_hover="#2b2f39", side_text="#eef1f8", side_muted="#aab2c4",
                 card="#2d313b", hover="#383d49", text="#e8ebf2", muted="#b1b9ca", line="#596175", soft="#3d4350",
                 accent="#3f66ea", accent_hover="#5577f0", pick="#2f3d69", ok="#7bd79c", bad="#ff9a8d", bad_bg="#4b2c2c",
                 link="#a9bfff", navon="#434a5a", off="#31353f", off_text="#9199aa", wait="#8b93a5"),
}


class Skin:
    """目前的配色、螢幕縮放比例，以及畫好的圓角圖。"""

    def __init__(self, root, look):
        self.look = look if look in COLORS else "light"
        self.c, self.scale, self.pictures = COLORS[self.look], root.winfo_fpixels("1i") / 96, {}

    def px(self, n):
        return round(n * self.scale)

    def font(self, size=15, bold=False):
        return (FONT, -self.px(size), "bold" if bold else "normal")

    def picture(self, key, width, height, paint):
        """放大 4 倍畫好再縮小，邊緣才會平滑。"""
        if key not in self.pictures:
            from PIL import Image, ImageDraw
            image = Image.new("RGB", (width * 4, height * 4), key[0])
            paint(ImageDraw.Draw(image), 4)
            data = io.BytesIO()
            image.resize((width, height), Image.LANCZOS).save(data, "PNG")
            self.pictures[key] = tk.PhotoImage(data=data.getvalue())
        return self.pictures[key]

    def box(self, back, width, height, fill, line, radius, thick):
        def paint(d, k):
            d.rounded_rectangle((0, 0, width * k - 1, height * k - 1), radius * k, fill=fill, outline=line, width=thick * k)
        return self.picture((back, width, height, fill, line, radius, thick), width, height, paint)

    def mark(self, back, kind, on):
        """勾選框（check）、單選圈（radio）、狀態燈（lamp，on 是顏色）。"""
        c, n = self.c, self.px(12 if kind == "lamp" else 22)

        def paint(d, k):
            m, edge = n * k - 1, max(1, round(n * k / 11))
            if kind == "lamp":
                d.ellipse((0, 0, m, m), fill=on)
            elif kind == "radio":
                d.ellipse((0, 0, m, m), fill=c["card"], outline=c["accent"] if on else c["line"], width=edge)
                if on:
                    d.ellipse((m * .28, m * .28, m * .72, m * .72), fill=c["accent"])
            else:
                d.rounded_rectangle((0, 0, m, m), m * .25, fill=c["accent"] if on else c["card"],
                                    outline=c["accent"] if on else c["line"], width=edge)
                if on:
                    d.line([(m * .25, m * .52), (m * .43, m * .7), (m * .76, m * .32)], fill="#ffffff",
                           width=round(edge * 1.5), joint="curve")
        return self.picture((back, kind, on, n), n, n, paint)


class Tile(tk.Canvas):
    """圓角按鈕，可以有第二行說明。用法和一般按鈕相同：config(text=, state=, kind=)、invoke()。"""

    def __init__(self, parent, skin, text="", command=None, width=120, height=44, kind="plain", about="",
                 align="center", size=15, bold=False, radius=10):
        self.skin, self.command, self.about, self.align = skin, command, about, align
        self.text, self.state, self.kind, self.hot, self.focused = text, "normal", kind, False, False
        self.size, self.bold, self.radius, self.back = size, bold, skin.px(radius), parent["bg"]
        self.w, self.h = skin.px(width), skin.px(height)
        super().__init__(parent, width=self.w, height=self.h, bg=self.back, highlightthickness=0, bd=0, takefocus=1)
        self.bind("<Enter>", lambda e: self.draw(hot=True))
        self.bind("<Leave>", lambda e: self.draw(hot=False))
        self.bind("<ButtonRelease-1>", self.released)
        self.bind("<FocusIn>", lambda e: self.draw(focused=True))
        self.bind("<FocusOut>", lambda e: self.draw(focused=False))
        for key in ("<space>", "<Return>"):
            self.bind(key, lambda e: self.invoke())
        self.draw()

    def released(self, event):
        if 0 <= event.x < self.w and 0 <= event.y < self.h:
            self.invoke()

    def invoke(self):
        if self.state == "normal" and self.command:
            self.command()

    def colors(self):
        c = self.skin.c
        if self.state == "disabled":
            return c["off"], c["off"], c["off_text"]
        fill, line, ink = {
            "plain": (c["card"], c["line"], c["text"]), "main": (c["accent"], c["accent"], "#ffffff"),
            "danger": (c["card"], c["bad"], c["bad"]), "pick": (c["pick"], c["accent"], c["text"]),
            "clash": (c["bad_bg"], c["bad"], c["bad"]), "nav": (c["side"], c["side"], c["side_text"]),
            "navon": (c["navon"], c["navon"], c["text"]), "side": (c["side"], c["side_muted"], c["side_text"])}[self.kind]
        if self.hot:
            fill = {"plain": c["hover"], "main": c["accent_hover"], "danger": c["bad_bg"], "nav": c["side_hover"],
                    "side": c["side_hover"]}.get(self.kind, fill)
            line = fill if self.kind in ("main", "nav") else line
        return fill, line, ink

    def draw(self, **change):
        for name, value in change.items():
            setattr(self, name, value)
        fill, line, ink = self.colors()
        if self.focused:
            line = "#f2a33a"  # 用 Tab 選到時看得出來
        px, strong = self.skin.px, self.focused or self.kind in ("pick", "clash")
        self.delete("all")
        self.create_image(0, 0, anchor="nw", image=self.skin.box(
            self.back, self.w, self.h, fill, line, self.radius, px(2) if strong else max(1, px(1))))
        x, side = (self.w // 2, "center") if self.align == "center" else (px(14), "w")
        font = self.skin.font(self.size, self.bold)
        if self.about:
            self.create_text(x, self.h * .34, text=self.text, fill=ink, font=self.skin.font(self.size, True), anchor=side)
            self.create_text(x, self.h * .68, text=self.about, fill=self.skin.c["muted"], font=self.skin.font(13), anchor=side)
        else:
            self.create_text(x, self.h // 2, text=self.text, fill=ink, font=font, anchor=side)
        self.extra(ink)
        super().configure(cursor="hand2" if self.state == "normal" and self.command else "")

    def extra(self, ink):
        pass

    def configure(self, **options):
        own = {k: options.pop(k) for k in ("text", "state", "kind", "command", "about") if k in options}
        if options:
            super().configure(**options)
        if any(getattr(self, k) != v for k, v in own.items()):
            self.draw(**own)
    config = configure

    def cget(self, key):
        return getattr(self, key) if key in ("text", "state", "kind") else super().cget(key)
    __getitem__ = cget


class Select(Tile):
    """下拉選單。"""

    def __init__(self, parent, skin, var, options, command, width, size=15):
        self.var, self.options, self.chosen = var, list(options), command
        super().__init__(parent, skin, var.get(), self.open, width, 44, align="left", size=size)
        self.trace = var.trace_add("write", lambda *_: self.config(text=var.get()))

    def extra(self, ink):
        px = self.skin.px
        x, y = self.w - px(20), self.h // 2
        self.create_line(x - px(5), y - px(3), x, y + px(3), x + px(5), y - px(3), fill=ink, width=px(2))

    def pick(self, value):
        self.var.set(value)
        self.chosen()

    def open(self):
        c = self.skin.c
        menu = tk.Menu(self, tearoff=0, font=self.skin.font(), bg=c["card"], fg=c["text"],
                       activebackground=c["accent"], activeforeground="#ffffff", bd=0)
        for value in self.options:
            menu.add_command(label=value, command=lambda v=value: self.pick(v))
        try:
            menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.h)
        finally:
            menu.grab_release()

    def destroy(self):
        self.var.trace_remove("write", self.trace)
        super().destroy()


class Switch(tk.Canvas):
    """勾選框；給 value 時是單選圈。"""

    def __init__(self, parent, skin, var, text, command, value=None, about="", width=300):
        self.skin, self.var, self.text, self.about, self.command, self.value = skin, var, text, about, command, value
        self.back, self.focused = parent["bg"], False
        super().__init__(parent, width=skin.px(width), height=skin.px(44), bg=self.back, highlightthickness=0, bd=0,
                         takefocus=1, cursor="hand2")
        self.bind("<ButtonRelease-1>", lambda e: self.invoke())
        self.bind("<space>", lambda e: self.invoke())
        self.bind("<FocusIn>", lambda e: self.draw(True))
        self.bind("<FocusOut>", lambda e: self.draw(False))
        self.trace = var.trace_add("write", lambda *_: self.draw())
        self.draw()

    def invoke(self):
        self.var.set((not self.var.get()) if self.value is None else self.value)
        self.command()

    def draw(self, focused=None):
        self.focused = self.focused if focused is None else focused
        c, px = self.skin.c, self.skin.px
        on = bool(self.var.get()) if self.value is None else self.var.get() == self.value
        self.delete("all")
        y = px(22)
        self.create_image(px(2), y, anchor="w", image=self.skin.mark(self.back, "check" if self.value is None else "radio", on))
        name = self.create_text(px(34), y, anchor="w", text=self.text, fill=c["text"], font=self.skin.font(15, bool(self.about)))
        if self.about:
            self.create_text(self.bbox(name)[2] + px(14), y, anchor="w", text=self.about, fill=c["muted"], font=self.skin.font(14))
        if self.focused:
            self.create_rectangle(px(31), px(8), self.bbox("all")[2] + px(4), px(37), outline="#f2a33a")

    def destroy(self):
        self.var.trace_remove("write", self.trace)
        super().destroy()


class Panel:
    """控制台的畫面。App 繼承它，負責實際功能。"""

    def make_vars(self):
        """畫面上的選項；換配色時會重畫，但選項留著。"""
        text, yes = tk.StringVar, tk.BooleanVar
        self.theme, self.mode, self.idle_mode, self.limit, self.memory, self.fps = (text() for _ in range(6))
        self.hotkey, self.like, self.dislike = (text() for _ in range(3))
        self.level_pick, self.squad_pick, self.combo_pick, self.star_pick = text(), text(), text(), yes()
        self.auto_clean, self.see, self.pause_think, self.fast, self.battle_self = (yes() for _ in range(5))
        self.accept_videos = tk.BooleanVar(value=self.cfg["videos"])
        self.listening, self.listen_down, self.tab = None, set(), "start"
        self.holder, self.checks, self.note, self.updating = None, {}, "", False
        self.show_settings()

    def label(self, parent, text="", size=15, bold=False, ink="text", **more):
        return tk.Label(parent, text=text, font=self.skin.font(size, bold), fg=self.skin.c[ink], bg=parent["bg"],
                        anchor="w", justify="left", bd=0, padx=0, pady=0, **more)

    def frame(self, parent, **more):
        return tk.Frame(parent, bg=more.pop("bg", parent["bg"]), **more)

    def build(self):
        """畫出整個控制台；切換配色時會再呼叫一次。"""
        kept = None
        if self.holder:
            kept = self.logbox.get("1.0", "end-1c"), self.model.get(), self.goal.get("1.0", "end-1c")
            for box in (self.model, self.goal):
                box.unbind("<FocusOut>")
            self.holder.destroy()
        skin = self.skin = Skin(self.root, self.cfg["look"])
        c, px = skin.c, skin.px
        self.root.configure(bg=c["bg"])
        self.holder = tk.Frame(self.root, bg=c["bg"], width=px(920), height=px(640))
        self.holder.pack_propagate(False)
        self.holder.pack()
        self.make_side(self.holder)
        main = tk.Frame(self.holder, bg=c["bg"], padx=px(28), pady=px(20))
        main.pack(side="left", fill="both", expand=True)
        self.make_head(main)
        self.tail = self.label(main, size=14, ink="muted", wraplength=px(660))
        self.pages = {name: self.frame(main) for name in TABS}
        for name, page in self.pages.items():
            getattr(self, f"page_{name}")(page)
        if kept:
            self.fill(self.logbox, kept[0])
            self.logbox.config(state="disabled")
            self.logbox.see("end")
            self.tail.config(text=kept[0].strip().split("\n")[-1])
            self.model.delete(0, "end")
            self.model.insert(0, kept[1])
            self.goal.delete("1.0", "end")
            self.goal.insert("1.0", kept[2])
        self.show_tab(self.tab)
        self.show_learned()
        self.show_status()
        self.show_keys()
        if self.checks:
            self.show_checks(self.checks)
        self.dark_title(self.root)

    @staticmethod
    def fill(box, text):
        box.config(state="normal")
        box.delete("1.0", "end")
        box.insert("end", text)

    def make_side(self, parent):
        skin, c, px = self.skin, self.skin.c, self.skin.px
        side = tk.Frame(parent, bg=c["side"], width=px(196), padx=px(14), pady=px(18))
        side.pack_propagate(False)
        side.pack(side="left", fill="y")
        top = self.frame(side)
        top.pack(fill="x", pady=(0, px(16)))
        self.logo = self.make_logo(c["side"])
        if self.logo:
            tk.Label(top, image=self.logo, bg=c["side"], bd=0).pack(side="left")
        self.label(top, "大肥魚", 19, True, "side_text").pack(side="left", padx=(px(10), 0))
        self.nav = {}
        for name, title in TABS.items():
            self.nav[name] = Tile(side, skin, title, lambda n=name: self.show_tab(n), 168, 46, "nav", align="left")
            self.nav[name].pack(pady=(0, px(6)))
        self.update_button = Tile(side, skin, "更新版本", self.ask_update, 168, 44, "side")
        self.update_button.pack(side="bottom")
        if self.updating:
            self.update_button.config(state="disabled")
        self.label(side, f"版本 Beta.{VERSION}", 13, ink="side_muted").pack(side="bottom", fill="x", pady=(px(12), px(6)))
        other = "light" if skin.look == "dark" else "dark"
        self.look_button = Tile(side, skin, f"切換成{LOOKS[other]}", lambda: self.switch_look(other), 168, 44, "side")
        self.look_button.pack(side="bottom")

    def make_logo(self, back):
        from PIL import Image
        try:
            fish = Image.open(self.icon_path()).convert("RGBA").resize((self.skin.px(46),) * 2, Image.LANCZOS)
        except OSError:
            return None
        flat = Image.new("RGBA", fish.size, back)
        flat.alpha_composite(fish)
        data = io.BytesIO()
        flat.convert("RGB").save(data, "PNG")
        return tk.PhotoImage(data=data.getvalue())

    def make_head(self, main):
        skin, c, px = self.skin, self.skin.c, self.skin.px
        head = self.frame(main, height=px(82))  # 高度固定，提示出現時版面不會跳動
        head.pack_propagate(False)
        head.pack(fill="x")
        self.run_button = self.halt_button = Tile(head, skin, "一鍵啟動", self.start_all, 132, 48, "main", size=17, bold=True, radius=12)
        self.run_button.pack(side="right")
        words = self.frame(head)
        words.pack(side="left", fill="x", expand=True)
        self.status = self.label(words, size=19, bold=True, wraplength=px(510))
        self.status.pack(fill="x")
        self.hint = self.label(words, "正在檢查…", ink="muted", wraplength=px(510))
        self.hint.pack(fill="x", pady=(px(2), 0))
        tk.Frame(main, bg=c["soft"], height=max(1, px(1))).pack(fill="x", pady=(px(10), px(14)))

    def show_tab(self, name):
        if self.listening:
            self.end_listen("沒有更改")
        self.tab = name
        for key, page in self.pages.items():
            page.pack_forget()
            self.nav[key].config(kind="navon" if key == name else "nav")
        self.tail.pack_forget()
        if name != "start":  # 其他頁看不到紀錄，在下方顯示最新一則
            self.tail.pack(side="bottom", fill="x")
        self.pages[name].pack(fill="both", expand=True)

    # 各分頁 -----------------------------------------------------------------
    def page_start(self, page):
        skin, c, px = self.skin, self.skin.c, self.skin.px
        grid = self.frame(page)
        grid.pack(fill="x")
        self.rows = {}
        rows = [("game", "明日方舟", "啟動", self.start_game), ("ollama", "Ollama", "啟動", self.fix_ollama),
                ("model", "DeepSeek 模型", "下載", self.get_model), ("rights", "操作權限", "修正", self.restart_as_admin)]
        for i, (key, name, action, command) in enumerate(rows):
            cell = tk.Frame(grid, bg=c["bg"], height=px(36), width=px(324))
            cell.pack_propagate(False)
            cell.grid(row=i // 2, column=i % 2, padx=(0, px(20) if i % 2 == 0 else 0))
            light = tk.Label(cell, image=skin.mark(c["bg"], "lamp", c["wait"]), bg=c["bg"], bd=0)
            light.pack(side="left")
            self.label(cell, name, bold=True).pack(side="left", padx=(px(10), 0))
            button = Tile(cell, skin, action, command, 64, 34, size=14, radius=8)
            text = self.label(cell, "檢查中", 14, ink="muted")
            text.pack(side="right")
            self.rows[key] = (light, text, button)
        line = self.frame(page)
        line.pack(fill="x", pady=(px(12), px(10)))
        self.label(line, "肉鴿主題", bold=True).pack(side="left")
        Select(line, skin, self.theme, THEMES, self.change_theme, 582).pack(side="right")
        line = self.frame(page)
        line.pack(fill="x", pady=(0, px(10)))
        for name, title, var, width in (("level_select", "難度", self.level_pick, 92), ("squad_select", "分隊", self.squad_pick, 160),
                                        ("combo_select", "組合", self.combo_pick, 134)):
            self.label(line, title, bold=True).pack(side="left")
            pick = Select(line, skin, var, [], self.save_picks, width, size=14)
            pick.pack(side="left", padx=(px(6), px(8)))
            setattr(self, name, pick)
        self.star_switch = Switch(line, skin, self.star_pick, "", self.save_picks, width=128)
        self.show_picks()
        cards = self.frame(page)
        cards.pack(fill="x")
        self.mode_cards = {}
        for i, (key, (name, about)) in enumerate(MODES.items()):
            card = Tile(cards, skin, name, lambda k=key: self.pick_mode(k), 329, 68, about=about, align="left", radius=12)
            card.grid(row=i // 2, column=i % 2, padx=(0, px(10) if i % 2 == 0 else 0), pady=(0, px(10)))
            self.mode_cards[key] = card
        if getattr(self, "mode_trace", None):
            self.mode.trace_remove("write", self.mode_trace)
        self.mode_trace = self.mode.trace_add("write", lambda *_: self.show_mode())
        self.show_mode()
        self.learned = self.label(page, size=14, ink="link")
        self.learned.pack(fill="x", pady=(0, px(8)))
        self.logbox = tk.Text(page, width=10, height=3, state="disabled", font=skin.font(14), bg=c["card"], fg=c["muted"], bd=0,
                              highlightthickness=0, padx=px(14), pady=px(10), wrap="char", spacing1=px(3))
        self.logbox.pack(fill="both", expand=True)

    def show_picks(self):
        """依目前主題換成對應的分隊、組合與特勤幹員。"""
        theme = self.cfg["theme"]
        chosen, star = self.cfg["picks"].get(theme, {}), picks.STARS.get(theme)
        mode, level = self.cfg["mode"], chosen.get("level", "")
        fixed = mode == "money"  # 刷錢固定 N0
        self.level_pick.set("N0" if fixed else f"N{level}" if level.isdigit() else picks.MOST if level or mode == "hard" else picks.AUTO)
        self.squad_pick.set(chosen.get("squad") or picks.AUTO)
        self.combo_pick.set(chosen.get("combo") or picks.AUTO)
        self.star_pick.set(chosen.get("star", True))
        if not getattr(self, "star_switch", None) or not self.star_switch.winfo_exists():
            return  # 畫面還沒建立
        self.level_select.options = ["N0"] if fixed else [x for x in picks.levels(theme) if mode != "hard" or x != picks.AUTO]
        self.squad_select.options = [picks.AUTO, *picks.SQUADS[theme]]
        self.combo_select.options = [picks.AUTO, *picks.combos(theme)]
        self.star_switch.pack_forget()
        if star:
            self.star_switch.text = f"優先{star['show']}"
            self.star_switch.draw()
            self.star_switch.pack(side="right")

    def show_mode(self):
        for key, card in self.mode_cards.items():
            card.config(kind="pick" if key == self.mode.get() else "plain")

    def pick_mode(self, key):
        self.mode.set(key)
        self.save_settings()
        self.show_picks()  # 刷錢固定 N0

    def page_play(self, page):
        skin, c, px = self.skin, self.skin.c, self.skin.px
        for var, name, about, command in (
                (self.pause_think, "作戰暫停思考", "想好部署再解除暫停", self.save_settings),
                (self.battle_self, "陌生地圖自己打", "關閉時由你示範", self.save_settings),
                (self.fast, "2 倍速", "作戰時自動按 F", self.save_settings),
                (self.see, "顯示 DeepSeek 看到的畫面", "在提示框下方顯示", self.toggle_see)):
            Switch(page, skin, var, name, command, about=about, width=660).pack(anchor="w")
        line = self.frame(page)
        line.pack(fill="x", pady=(px(10), px(6)))
        self.label(line, "我操作時，大肥魚", bold=True).pack(side="left", padx=(0, px(18)))
        for key, name in (("wait", "等待"), ("learn", "學習")):
            Switch(line, skin, self.idle_mode, name, self.save_settings, value=key, width=100).pack(side="left")
        self.label(page, "補充說明", bold=True).pack(fill="x", pady=(px(10), px(6)))
        self.goal = tk.Text(page, width=10, height=4, font=skin.font(), padx=px(10), pady=px(8), **self.field())
        self.goal.insert("1.0", self.cfg["goal"])
        self.goal.pack(fill="x")
        self.label(page, "想提醒大肥魚的事，例如「ESC 是返回」。", 14, ink="muted").pack(fill="x", pady=(px(6), px(10)))
        Tile(page, skin, "儲存設定", self.save_settings, 120).pack(anchor="w")
        self.goal.bind("<FocusOut>", lambda e: self.keep_text())

    def field(self):
        c, px = self.skin.c, self.skin.px
        return dict(bg=c["card"], fg=c["text"], insertbackground=c["text"], bd=0, relief="flat", highlightthickness=max(1, px(1)),
                    highlightbackground=c["line"], highlightcolor=c["accent"], selectbackground=c["accent"], selectforeground="#ffffff")

    def page_keys(self, page):
        skin, px = self.skin, self.skin.px
        source = self.frame(page)
        source.pack(fill="x", pady=(0, px(14)))
        self.normal_button = Tile(source, skin, "預設（P、K、L）", self.normal_keys, 160)
        self.normal_button.pack(side="left", padx=(0, px(10)))
        self.own_button = Tile(source, skin, "自己輸入", lambda: self.end_listen(), 120)
        self.own_button.pack(side="left")
        about = {"hotkey": "交給大肥魚，或拿回控制權", "like": "認同它現在的想法", "dislike": "不認同，或想太久"}
        self.key_rows = self.frame(page)
        self.key_rows.pack(fill="x")
        self.key_rows.columnconfigure(0, minsize=px(210))
        self.key_buttons = {}
        for i, (name, title) in enumerate(hotkeys.NAMES.items()):
            words = self.frame(self.key_rows)
            words.grid(row=i, column=0, sticky="w")
            self.label(words, title, bold=True).pack(fill="x")
            self.label(words, about[name], 13, ink="muted").pack(fill="x")
            self.key_buttons[name] = Tile(self.key_rows, skin, "", lambda n=name: self.listen_for(n), 150, 52, size=19, bold=True, radius=12)
            self.key_buttons[name].grid(row=i, column=1, pady=px(5))
        self.key_note = self.label(page, "點一下按鍵，再按你要的鍵", ink="muted", wraplength=px(660))
        self.key_note.pack(fill="x", pady=(px(10), px(14)))
        tk.Frame(page, bg=skin.c["soft"], height=max(1, px(1))).pack(fill="x", pady=(0, px(12)))
        self.label(page, "遊戲本身使用：E 開技能、Q 撤退、F 倍速、V 放棄行動、空白鍵暫停、Esc 返回。這些鍵不能選。",
                   14, ink="muted", wraplength=px(660)).pack(fill="x")

    def show_speech(self):
        have, busy = self.speech_ready(), bool(self.fetching and self.fetching.is_alive())
        self.speech_button.config(text="語音模型已安裝" if have else "下載中…" if busy else "下載語音模型",
                                  state="disabled" if have or busy else "normal")

    def show_keys(self):
        for name, var in (("hotkey", self.hotkey), ("like", self.like), ("dislike", self.dislike)):
            self.key_buttons[name].config(text=var.get(), kind="plain")
        normal = {n: self.cfg[n] for n in hotkeys.NAMES} == hotkeys.NORMAL
        self.normal_button.config(kind="pick" if normal else "plain")
        self.own_button.config(kind="plain" if normal else "pick")

    def page_more(self, page):
        skin, px = self.skin, self.skin.px

        def line(title, gap=10):
            row = self.frame(page)
            row.pack(fill="x", pady=(0, px(gap)))
            self.label(row, title, bold=True).pack(side="left")
            return row
        row = line("模型")
        c = skin.c
        wide = tk.Frame(row, width=px(520), height=px(42), bg=c["card"], highlightthickness=max(1, px(1)),
                        highlightbackground=c["line"], padx=px(12))
        wide.pack_propagate(False)
        wide.pack(side="right")
        self.model = tk.Entry(wide, font=skin.font(), **{**self.field(), "highlightthickness": 0})
        self.model.insert(0, self.cfg["model"])
        self.model.pack(fill="both", expand=True)
        self.model.bind("<FocusOut>", lambda e: self.keep_text())
        self.model.bind("<Return>", lambda e: self.keep_text())
        for title, var, options in (("最高思考時間", self.limit, self.TIMES), ("記憶長度", self.memory, self.MEMORY),
                                    ("每秒看畫面", self.fps, self.FPS)):
            Select(line(title), skin, var, options, self.save_settings, 520).pack(side="right")
        Switch(page, skin, self.auto_clean, "自動清除暫存", self.toggle_clean, about="設定和學習內容都會保留", width=660).pack(anchor="w")
        row = self.frame(page)
        row.pack(fill="x")
        Switch(row, skin, self.accept_videos, "接收影片學習", self.toggle_videos, about="搭配 Chrome 擴充功能，選用", width=450).pack(side="left")
        self.speech_button = Tile(row, skin, "", self.get_speech, 170, 40, size=14)
        self.speech_button.pack(side="right")
        self.show_speech()
        for group in ((("儲存設定", self.save_settings, "plain"), ("查看目前方法", self.show_method, "plain"), ("遊戲位置", self.choose_game, "plain"), ("擴充功能教學", self.video_guide, "plain")),
                      (("打開資料夾", self.open_folder, "plain"), ("清除暫存", lambda: self.clean_cache(True), "plain"),
                       ("一鍵刪除學習", self.ask_delete, "danger"), ("擴充功能資料夾", self.show_addon, "plain"))):
            row = self.frame(page)
            row.pack(fill="x", pady=(px(10), 0))
            for title, command, kind in group:
                Tile(row, skin, title, command, 140, kind=kind).pack(side="left", padx=(0, px(10)))

    # 狀態 -------------------------------------------------------------------
    def show_status(self):
        """標題與右上角的按鈕：啟動、已就緒或停止。"""
        key = self.cfg["hotkey"]
        if self.state == "running":
            self.status.config(text=self.note)
            self.run_button.config(text="停止", kind="danger", state="normal", command=lambda: self.finish("你按了停止"))
            return
        self.status.config(text=f"{self.note}\n待命中，按 {key} 開始".strip())
        s = self.checks
        ready = bool(s) and s["game"] and s["ollama"] is True and s["model"] and s["rights"] is not False
        self.run_button.config(text="已就緒" if ready else "一鍵啟動", kind="main", state="disabled" if ready else "normal",
                               command=self.start_all)

    def show_checks(self, state):
        self.checks = state
        skin, c = self.skin, self.skin.c
        words = {"game": ("已啟動", "未啟動"), "ollama": ("已啟動", "未啟動"),
                 "model": ("已安裝", "未安裝"), "rights": ("正常", "需要系統管理員")}
        for key, (light, text, button) in self.rows.items():
            ok, broken = state[key], state[key] == "broken"
            if key == "model" and not state["ollama"]:
                ok = None
            if key == "ollama":
                button.config(text="修復" if broken else "啟動")
            if broken:
                ok = False
            light.config(image=skin.mark(c["bg"], "lamp", {True: c["ok"], False: c["bad"], None: c["wait"]}[ok]))
            text.config(text="安裝不完整" if broken else {True: words[key][0], False: words[key][1], None: "等待上方項目啟動"}[ok],
                        fg={True: c["ok"], False: c["bad"], None: c["muted"]}[ok])
            button.config(state="normal" if ok is False else "disabled")
            if ok is False:
                button.pack(side="right", padx=(skin.px(8), 0), before=text)
            else:
                button.pack_forget()
        key = self.cfg["hotkey"]
        self.hint.config(text=(
            "請先啟動明日方舟" if not state["game"] else "請啟動 Ollama" if not state["ollama"] else
            "Ollama 缺少檔案，請按「修復」重新安裝" if state["ollama"] == "broken" else
            "請下載 DeepSeek 模型" if not state["model"] else
            "遊戲以系統管理員執行，請按「修正」重開大肥魚" if state["rights"] is False else
            f"全部就緒，切到明日方舟按 {key}" if self.state != "running" else f"按 {key} 停止"))
        self.show_status()

    def say_key(self, text, ink="muted"):
        self.key_note.config(text=text, fg=self.skin.c[ink])

    def switch_look(self, look):
        """明亮與灰暗切換；操作途中也可以。"""
        if self.listening:
            self.end_listen("沒有更改")
        self.cfg["look"] = look
        self.save_cfg()
        self.build()

    def dark_title(self, window):
        """讓視窗標題列也跟著變色；舊版 Windows 不支援時維持原樣。"""
        import ctypes
        window.update_idletasks()
        try:
            on = ctypes.c_int(self.skin.look == "dark")
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(self.top_hwnd(window)), 20, ctypes.byref(on), 4)
        except (OSError, AttributeError):
            pass
