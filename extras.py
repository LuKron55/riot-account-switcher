"""
Little extras for the main window (type a secret word anywhere outside a text box).

Both modes use an Overlay: a borderless, click-through window that sits exactly on top
of the app and follows it around, so everything underneath keeps working.
"""

import ctypes
import math
import random
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

TEXT_WIDGETS = {"Entry", "TEntry", "TCombobox", "Text", "Spinbox", "TSpinbox"}


def _hwnd(win):
    win.update_idletasks()
    return ctypes.windll.user32.GetParent(win.winfo_id())


def _own(win, owner):
    """Make owner the Windows owner of win, so win always stays in front of it."""
    try:
        set_long = getattr(ctypes.windll.user32, "SetWindowLongPtrW", ctypes.windll.user32.SetWindowLongW)
        set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        set_long(_hwnd(win), -8, _hwnd(owner))   # GWLP_HWNDPARENT
    except Exception:  # noqa: BLE001
        pass


def _click_through(win):
    """Let mouse clicks pass through win to whatever is underneath (Windows only)."""
    try:
        hwnd = _hwnd(win)
        GWL_EXSTYLE = -20
        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        # layered | transparent (click-through) | tool window (no taskbar) | no-activate
        style |= 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000
        ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
    except Exception:  # noqa: BLE001
        pass


class Overlay(tk.Toplevel):
    """A click-through window glued to the root window's inside area."""

    def __init__(self, root, alpha=None, transparent_key=None):
        super().__init__(root)
        self.root = root
        self.overrideredirect(True)
        self.transient(root)
        if root.attributes("-topmost"):
            self.attributes("-topmost", True)
        bg = transparent_key or "black"
        self.configure(bg=bg)
        if transparent_key:
            self.attributes("-transparentcolor", transparent_key)
        if alpha is not None:
            self.attributes("-alpha", alpha)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self._follow_id = None
        self._last = None
        self.follow()
        _own(self, root)
        _click_through(self)
        root.after(50, root.focus_force)

    def follow(self):
        if not self.winfo_exists():
            return
        if self.root.state() in ("iconic", "withdrawn"):
            self.withdraw()
        else:
            geo = (self.root.winfo_width(), self.root.winfo_height(),
                   self.root.winfo_rootx(), self.root.winfo_rooty())
            if self.state() == "withdrawn":
                self.deiconify()
                _own(self, self.root)
                _click_through(self)
            if geo != self._last:
                self.geometry("%dx%d+%d+%d" % geo)
                self._last = geo
                self.event_generate("<<Resized>>")
            self._keep_in_front()
        self._follow_id = self.after(60, self.follow)

    def _keep_in_front(self):
        """Stack the overlay directly in front of the app window (not above other apps)."""
        try:
            u = ctypes.windll.user32
            u.GetWindow.restype = ctypes.c_void_p
            u.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_int] * 4 + [ctypes.c_uint]
            app, me = _hwnd(self.root), _hwnd(self)
            above = u.GetWindow(app, 3)          # GW_HWNDPREV: the window just in front of the app
            if above != me:
                # NOSIZE | NOMOVE | NOACTIVATE | NOOWNERZORDER
                u.SetWindowPos(me, above or 0, 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x200)
        except Exception:  # noqa: BLE001
            pass

    def size(self):
        return max(1, self.root.winfo_width()), max(1, self.root.winfo_height())

    def close(self):
        if self._follow_id:
            self.after_cancel(self._follow_id)
        self.destroy()


# --------------------------------------------------------------------------- meko

PINKS = ["#ff69b4", "#ff85c8", "#ffb6e1", "#ff1493", "#f9a8d4", "#ff4fb4"]
SPARKLE_COLORS = ["#ff1493", "#ff69b4", "#c71585", "#ff00ff", "#ffffff", "#da70d6", "#ffd1ec"]
SPARKLES = ["♥", "♡", "✿", "✦", "★", "❀", "♥", "✧", "☆", "💖"]
MEKO_TITLES = ["💖 meko mode 💖", "✨ mekoooooo ✨", "♡ m e k o ♡", "🌸 meko acount swicher 🌸",
               "💕 uwu 💕", "🦄 meko 4 ever 🦄"]
MEKO_HEADINGS = {"active": "♡", "label": "cutie name ✿", "username": "secrit usrname",
                 "game": "fav game uwu", "session": "sesh ♥"}
MEKO_STATUS = "  ♡ meko mode activated ♡ everything is pink now ♡ no going back (jk theres a button) ♡ uwu ♡ "


def _meko_theme(style):
    if "meko" not in style.theme_names():
        comic = ("Comic Sans MS", 9, "bold")
        style.theme_create("meko", parent="clam", settings={
            ".": {"configure": {"background": "#ff85c8", "foreground": "#8b008b", "font": comic,
                                "fieldbackground": "#ffd1ec", "bordercolor": "#ff1493",
                                "lightcolor": "#ffb6e1", "darkcolor": "#ff1493",
                                "selectbackground": "#ff00aa", "selectforeground": "#ffffff",
                                "troughcolor": "#ffd1ec", "focuscolor": "#ff00ff"}},
            "TButton": {"configure": {"background": "#ff1493", "foreground": "#ffffff", "padding": (4, 2),
                                      "font": comic, "width": -4},
                        "map": {"background": [("pressed", "#c71585"), ("active", "#ff69b4")]}},
            "Treeview": {"configure": {"background": "#ffd1ec", "fieldbackground": "#ffd1ec",
                                       "foreground": "#c71585", "rowheight": 26, "font": comic},
                         "map": {"background": [("selected", "#ff00aa")],
                                 "foreground": [("selected", "#ffffff")]}},
            "Treeview.Heading": {"configure": {"background": "#ff69b4", "foreground": "#ffffff",
                                               "font": ("Comic Sans MS", 11, "bold")},
                                 "map": {"background": [("active", "#ff1493")]}},
            "Vertical.TScrollbar": {"configure": {"background": "#ff69b4", "arrowcolor": "#ffffff"}},
        })


class MekoMode:
    def __init__(self, app):
        self.app = app
        self.after_ids = []
        self.step = 0
        style = ttk.Style(app)
        _meko_theme(style)
        style.theme_use("meko")
        app.configure(bg="#ff85c8")
        app.tree.tag_configure("odd", background="#ffc0e3")
        app.tree.tag_configure("even", background="#ffd1ec")
        self.saved_title = app.title()
        self.saved_headings = {c: app.tree.heading(c, "text") for c in MEKO_HEADINGS}
        for c, text in MEKO_HEADINGS.items():
            app.tree.heading(c, text=text)
        self.saved_status = app.status_var.get()
        self.marquee = MEKO_STATUS * 3

        self.overlay = Overlay(app, transparent_key="#010203")
        self.particles = []
        self.fonts = [tkfont.Font(family="Comic Sans MS", size=s, weight="bold") for s in (12, 16, 20, 26, 34)]
        for _ in range(28):
            self._spawn(initial=True)
        self.home = (app.winfo_x(), app.winfo_y())
        self._shake(0)
        self._loop()
        self._animate()

    # floating hearts / sparkles
    def _spawn(self, initial=False):
        w, h = self.overlay.size()
        x = random.uniform(0, w)
        y = random.uniform(0, h) if initial else h + 30
        item = self.overlay.canvas.create_text(
            x, y, text=random.choice(SPARKLES), fill=random.choice(SPARKLE_COLORS),
            font=random.choice(self.fonts))
        self.particles.append({"id": item, "x": x, "y": y, "speed": random.uniform(0.8, 2.6),
                               "phase": random.uniform(0, 6.28), "wobble": random.uniform(8, 30)})

    def _animate(self):
        if not self.overlay.winfo_exists():
            return
        c = self.overlay.canvas
        for p in list(self.particles):
            p["y"] -= p["speed"]
            p["phase"] += 0.08
            c.coords(p["id"], p["x"] + math.sin(p["phase"]) * p["wobble"], p["y"])
            if p["y"] < -40:
                c.delete(p["id"])
                self.particles.remove(p)
                self._spawn()
        self.after_ids.append(self.app.after(40, self._animate))

    # pulsing pink, silly titles, scrolling status text
    def _loop(self):
        self.step += 1
        color = PINKS[self.step % len(PINKS)]
        ttk.Style(self.app).configure(".", background=color)
        self.app.configure(bg=color)
        if self.step % 4 == 0:
            self.app.title(MEKO_TITLES[(self.step // 4) % len(MEKO_TITLES)])
        self.marquee = self.marquee[1:] + self.marquee[0]
        self.app.status_var.set(self.marquee[:120])
        self.after_ids.append(self.app.after(350, self._loop))

    def _shake(self, n):
        x, y = self.home
        try:
            if n > 14:
                self.app.geometry(f"+{x}+{y}")
                return
            dx = (-1) ** n * (12 - n * 0.7)
            self.app.geometry(f"+{int(x + dx)}+{y}")
        except tk.TclError:
            return
        self.after_ids.append(self.app.after(30, lambda: self._shake(n + 1)))

    def stop(self):
        for i in self.after_ids:
            try:
                self.app.after_cancel(i)
            except tk.TclError:
                pass
        self.overlay.close()
        self.app.title(self.saved_title)
        for c, text in self.saved_headings.items():
            self.app.tree.heading(c, text=text)
        self.app.status_var.set(self.saved_status)


# --------------------------------------------------------------------------- stef

RO_BLUE, RO_YELLOW, RO_RED = "#002B7F", "#FCD116", "#CE1126"


class StefMode:
    def __init__(self, app):
        self.app = app
        self.saved_title = app.title()
        app.title(f"{self.saved_title}  ·  România")
        self.overlay = Overlay(app, alpha=0.55)
        self.overlay.bind("<<Resized>>", lambda e: self._draw())
        self._draw()

    def _draw(self):
        c = self.overlay.canvas
        c.delete("all")
        w, h = self.overlay.size()
        third = w / 3
        for i, color in enumerate((RO_BLUE, RO_YELLOW, RO_RED)):
            c.create_rectangle(i * third, 0, (i + 1) * third + 1, h, fill=color, width=0)

    def stop(self):
        self.overlay.close()
        self.app.title(self.saved_title)


# --------------------------------------------------------------------------- the listener

class Extras:
    """Watches for secret words typed into the main window."""

    WORDS = {"meko": MekoMode, "stef": StefMode}

    def __init__(self, app, on_change):
        self.app = app
        self.on_change = on_change      # called after a mode starts/stops (to restyle the app)
        self.typed = ""
        self.mode = None
        self.name = None
        self.off_btn = None
        app.bind_all("<KeyPress>", self._key, add="+")

    def _key(self, event):
        try:
            if event.widget.winfo_class() in TEXT_WIDGETS:
                return
        except Exception:  # noqa: BLE001 - some events have no real widget
            return
        if len(event.char) != 1 or not event.char.isalpha():
            return
        self.typed = (self.typed + event.char.lower())[-12:]
        for word in self.WORDS:
            if self.typed.endswith(word):
                self.typed = ""
                self.start(word)

    def start(self, word):
        self.stop()
        self.name = word
        self.on_change(light=True)          # both read best over the light theme
        self.mode = self.WORDS[word](self.app)
        if word == "meko":
            self.off_btn = tk.Button(self.app.top, text="💔 make it stop", command=self.stop,
                                     bg="#ff1493", fg="white", activebackground="#c71585",
                                     activeforeground="white", relief="flat", padx=6,
                                     font=("Comic Sans MS", 9, "bold"), cursor="hand2")
        else:
            self.off_btn = tk.Button(self.app.top, text="✕  Turn off", command=self.stop,
                                     bg=RO_BLUE, fg="white", activebackground="#00205f",
                                     activeforeground="white", relief="flat", padx=10, cursor="hand2")
        self.off_btn.pack(side="left", padx=12)

    def stop(self):
        if not self.mode:
            return
        self.mode.stop()
        self.mode = None
        self.name = None
        if self.off_btn is not None:
            self.off_btn.destroy()
            self.off_btn = None
        self.on_change(light=False)
