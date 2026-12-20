"""
Riot Account Switcher
---------------------
Each account gets its own saved Riot Client session ("Stay signed in" data),
so you only log in to each account ONCE. After that, switching just:
  1. closes the Riot Client / VALORANT / League,
  2. saves the current account's session back to its profile,
  3. swaps in the chosen account's saved session,
  4. relaunches the Riot Client (optionally straight into a game) - already signed in.

First time for an account (or if Riot expires the saved session):
  - if you stored a password, the app types it in and ticks "Stay signed in";
  - if not, log in yourself once (tick "Stay signed in") and the app saves it.

Passwords (optional) are stored in Windows Credential Manager via `keyring`.
Account list + saved sessions live in %APPDATA%\\RiotAccountSwitcher.
"""

import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import keyring
from keyring.errors import PasswordDeleteError

APP_NAME = "Riot Account Switcher"
APP_VERSION = "1.3.2"   # bumped by release.ps1 - must match the GitHub release tag (v1.0.0)
GITHUB_REPO = "LuKron55/riot-account-switcher"      # "owner/name" of the GitHub repo whose releases hold the exe
KEYRING_SERVICE = "RiotAccountSwitcher"
DATA_DIR = Path(os.environ.get("APPDATA", Path.home())) / "RiotAccountSwitcher"
ACCOUNTS_FILE = DATA_DIR / "accounts.json"
PROFILES_DIR = DATA_DIR / "profiles"

EXE_NAME = "RiotAccountSwitcher.exe"
INSTALL_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Programs" / "RiotAccountSwitcher"
SHORTCUT_NAME = "Riot Account Switcher.lnk"

RIOT_DATA_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "Riot Games" / "Riot Client" / "Data"
SESSION_FILE = "RiotGamesPrivateSettings.yaml"

RIOT_PROCESSES = [
    "RiotClientServices.exe", "RiotClientUx.exe", "RiotClientUxRender.exe",
    "Riot Client.exe", "RiotClientCrashHandler.exe",
    "VALORANT.exe", "VALORANT-Win64-Shipping.exe",
    "LeagueClient.exe", "LeagueClientUx.exe", "LeagueClientUxRender.exe",
    "League of Legends.exe",
]

GAMES = {
    "None (just the client)": None,
    "VALORANT": "valorant",
    "League of Legends": "league_of_legends",
}

# region codes tracker.gg uses in League profile links
LOL_REGIONS = ["NA", "EUW", "EUNE", "KR", "BR", "LAN", "LAS", "OCE", "TR", "RU", "JP",
               "ME", "PH", "SG", "TH", "TW", "VN"]


def normalize_riot_id(text):
    """'Name #TAG ' -> 'Name#TAG'; '' -> ''; anything that isn't Name#TAG -> None."""
    text = text.strip()
    if not text:
        return ""
    name, sep, tag = text.rpartition("#")
    name, tag = name.strip(), tag.strip()
    if not sep or not name or not tag or len(name) > 16 or len(tag) > 5 or " " in tag:
        return None
    return f"{name}#{tag}"


def tracker_url(account):
    """tracker.gg profile link for the account's Riot ID (League if that's its game, else VALORANT)."""
    riot_id = urllib.parse.quote(account["riot_id"], safe="")  # '#' -> %23, spaces -> %20
    if account.get("game") == "League of Legends":
        return f"https://tracker.gg/lol/profile/riot/{account.get('region') or 'EUW'}/{riot_id}/overview"
    return f"https://tracker.gg/valorant/profile/riot/{riot_id}/overview"


CLIENT_WINDOW_TIMEOUT = 60    # seconds to wait for the Riot Client window
SESSION_CHECK_SECONDS = 12    # after the window shows, how long to watch for a login screen
MANUAL_LOGIN_TIMEOUT = 300    # seconds to wait for you (or the auto-typer) to finish signing in


# --------------------------------------------------------------------------- storage

def load_data():
    if ACCOUNTS_FILE.exists():
        try:
            d = json.loads(ACCOUNTS_FILE.read_text(encoding="utf-8"))
            d.setdefault("accounts", [])
            d.setdefault("client_path", None)
            d.setdefault("active", None)
            return d
        except (OSError, json.JSONDecodeError):
            pass
    return {"accounts": [], "client_path": None, "active": None}


def save_data(data):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ACCOUNTS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def set_password(username, password):
    if password:
        keyring.set_password(KEYRING_SERVICE, username, password)


def get_password(username):
    return keyring.get_password(KEYRING_SERVICE, username)


def delete_password(username):
    try:
        keyring.delete_password(KEYRING_SERVICE, username)
    except PasswordDeleteError:
        pass


# --------------------------------------------------------------------------- session profiles

def profile_dir(username):
    key = hashlib.sha1(username.lower().encode("utf-8")).hexdigest()[:16]
    return PROFILES_DIR / key


def has_session(username):
    return (profile_dir(username) / SESSION_FILE).exists()


def _rmtree_retry(path):
    for _ in range(10):
        if not path.exists():
            return
        try:
            shutil.rmtree(path)
            return
        except PermissionError:
            time.sleep(0.5)
    raise RuntimeError(f"Couldn't clear {path} - is the Riot Client still running?")


def _copy_dir(src, dst):
    _rmtree_retry(dst)
    shutil.copytree(src, dst)


def capture_session(username):
    """Copy the live Riot Client session into this account's profile."""
    if (RIOT_DATA_DIR / SESSION_FILE).exists():
        _copy_dir(RIOT_DATA_DIR, profile_dir(username))
        return True
    return False


def restore_session(username):
    _copy_dir(profile_dir(username), RIOT_DATA_DIR)


def clear_live_session():
    _rmtree_retry(RIOT_DATA_DIR)


def forget_session(username):
    _rmtree_retry(profile_dir(username))


# --------------------------------------------------------------------------- riot client

def find_riot_client(saved_path=None):
    if saved_path and Path(saved_path).exists():
        return saved_path
    installs = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Riot Games" / "RiotClientInstalls.json"
    try:
        info = json.loads(installs.read_text(encoding="utf-8"))
        for key in ("rc_default", "rc_live", "rc_beta"):
            p = info.get(key)
            if p and Path(p).exists():
                return str(Path(p))
    except (OSError, json.JSONDecodeError):
        pass
    for p in (r"C:\Riot Games\Riot Client\RiotClientServices.exe",
              r"D:\Riot Games\Riot Client\RiotClientServices.exe"):
        if Path(p).exists():
            return p
    return None


def kill_riot():
    flags = subprocess.CREATE_NO_WINDOW
    for name in RIOT_PROCESSES:
        subprocess.run(["taskkill", "/F", "/IM", name],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
    for _ in range(20):
        out = subprocess.run(["tasklist"], capture_output=True, text=True, creationflags=flags).stdout.lower()
        if not any(n.lower() in out for n in RIOT_PROCESSES):
            time.sleep(0.5)  # let file handles close
            return
        time.sleep(0.5)


def launch_client(client_path, product=None):
    args = [client_path]
    if product:
        args += [f"--launch-product={product}", "--launch-patchline=live"]
    subprocess.Popen(args, cwd=str(Path(client_path).parent))


def _riot_windows():
    from pywinauto import Desktop
    try:
        return Desktop(backend="uia").windows(title_re=r"^Riot Client.*", visible_only=True)
    except Exception:
        return []


def wait_for_client_window(timeout):
    end = time.time() + timeout
    while time.time() < end:
        wins = _riot_windows()
        if wins:
            return wins[0]
        time.sleep(1)
    return None


def find_login_form():
    """Return (window, username_edit, password_edit) if a login screen is showing, else None."""
    for win in _riot_windows():
        try:
            edits = [e for e in win.descendants(control_type="Edit") if e.is_visible()]
        except Exception:
            continue
        for i, e in enumerate(edits):
            try:
                is_pw = bool(e.element_info.element.CurrentIsPassword)
            except Exception:
                is_pw = False
            if is_pw:
                user = edits[i - 1] if i > 0 else None
                return win, user, e
        if len(edits) >= 2 and len(edits) <= 3:  # fallback if IsPassword isn't exposed
            return win, edits[0], edits[1]
    return None


def wait_for_login_form(timeout):
    end = time.time() + timeout
    while time.time() < end:
        form = find_login_form()
        if form:
            return form
        time.sleep(1)
    return None


def wait_until_signed_in(timeout):
    """Signed in = client window is up and the login form has been gone for a few seconds."""
    end = time.time() + timeout
    gone_for = 0
    while time.time() < end:
        if _riot_windows() and not find_login_form():
            gone_for += 1
            if gone_for >= 4:
                return True
        else:
            gone_for = 0
        time.sleep(1)
    return False


def _escape_keys(text):
    return "".join("{%s}" % c if c in "+^%~(){}[]" else c for c in text)


def type_into(edit, text):
    from pywinauto.keyboard import send_keys
    edit.click_input()
    time.sleep(0.15)
    send_keys("^a{BACKSPACE}", pause=0.02)
    send_keys(_escape_keys(text), with_spaces=True, pause=0.01)


def tick_stay_signed_in(win):
    try:
        for cb in win.descendants(control_type="CheckBox"):
            if not cb.is_visible():
                continue
            try:
                state = cb.get_toggle_state()
            except Exception:
                state = 0
            if state == 0:
                cb.click_input()
            return True
    except Exception:
        pass
    return False


def type_credentials(form, username, password):
    from pywinauto.keyboard import send_keys
    win, user_edit, pw_edit = form
    try:
        win.set_focus()
    except Exception:
        pass
    time.sleep(0.8)
    if user_edit is not None:
        type_into(user_edit, username)
    type_into(pw_edit, password)
    tick_stay_signed_in(win)
    time.sleep(0.2)
    pw_edit.click_input()
    send_keys("{ENTER}")


# --------------------------------------------------------------------------- the switch

def switch_account(client, data, acc, password, product, status):
    username = acc["username"]

    status("Closing Riot apps...")
    kill_riot()

    # 1. save whoever is signed in right now back into their profile
    active = data.get("active")
    if active and any(a["username"] == active for a in data["accounts"]):
        capture_session(active)
    elif (RIOT_DATA_DIR / SESSION_FILE).exists():
        # unknown session from before the app was used - keep a backup instead of deleting it
        backup = PROFILES_DIR / f"_backup_{time.strftime('%Y%m%d-%H%M%S')}"
        shutil.copytree(RIOT_DATA_DIR, backup)

    # 2. fast path: swap in the saved session
    if has_session(username):
        status("Restoring saved session...")
        restore_session(username)
        data["active"] = username
        acc["last_used"] = int(time.time())
        save_data(data)
        launch_client(client, product)
        if not wait_for_client_window(CLIENT_WINDOW_TIMEOUT):
            raise RuntimeError("The Riot Client window didn't appear. Try again once it's done updating.")
        form = wait_for_login_form(SESSION_CHECK_SECONDS)
        if not form:
            status(f"Switched to {acc['label']}" + (" - launching game..." if product else "."))
            return
        status("Saved session expired - signing in again...")
    else:
        # 3. first time for this account: start from a clean, signed-out client
        clear_live_session()
        data["active"] = username
        acc["last_used"] = int(time.time())
        save_data(data)
        launch_client(client, product)
        status("Waiting for the login screen...")
        form = wait_for_login_form(CLIENT_WINDOW_TIMEOUT)
        if not form:
            raise RuntimeError("Couldn't find the Riot Client login screen. Try again once it's done updating.")

    # 4. sign in once (typed for you, or by hand), then save the session
    if password:
        status("Entering credentials...")
        type_credentials(form, username, password)
        status("Waiting for sign-in (finish any captcha / 2FA in the client)...")
    else:
        status(f"Log in to {username} in the Riot Client and tick 'Stay signed in'...")

    if not wait_until_signed_in(MANUAL_LOGIN_TIMEOUT):
        raise RuntimeError("Didn't detect a finished sign-in, so the session wasn't saved. Try switching again.")
    time.sleep(3)  # give the client a moment to write its session file
    if capture_session(username):
        status(f"Signed in and saved session for {acc['label']}. Next time it's instant.")
    else:
        status("Signed in, but no session was saved - make sure 'Stay signed in' is ticked.")


# --------------------------------------------------------------------------- themes

DARK = {
    "bg": "#1e1f22", "fg": "#e6e6e6", "field": "#2b2d31", "muted": "#9aa0a6",
    "border": "#3a3c42", "button": "#313338", "button_active": "#3d4047", "accent": "#d63238",
}


def system_prefers_dark():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def set_dark_titlebar(win, dark):
    """Ask Windows 10/11 to draw the window's title bar dark (or light)."""
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        value = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (newer / older builds)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
        # nudge the size so Windows repaints the title bar right away
        w, h = win.winfo_width(), win.winfo_height()
        if w > 1 and h > 1:
            win.geometry(f"{w + 1}x{h}")
            win.update_idletasks()
            win.geometry(f"{w}x{h}")
    except Exception:
        pass


def apply_theme(root, dark):
    style = ttk.Style(root)
    if not hasattr(root, "_light_theme"):
        root._light_theme = style.theme_use()  # "vista" on Windows
    if not dark:
        style.theme_use(root._light_theme)
        style.configure("Muted.TLabel", foreground="gray")
        root.configure(bg=style.lookup("TFrame", "background") or "SystemButtonFace")
        root.option_clear()  # drop the dark dropdown-list colours
        return

    c = DARK
    style.theme_use("clam")  # the native "vista" theme can't be recoloured
    style.configure(".", background=c["bg"], foreground=c["fg"], fieldbackground=c["field"],
                    bordercolor=c["border"], lightcolor=c["bg"], darkcolor=c["bg"],
                    troughcolor=c["field"], focuscolor=c["accent"], insertcolor=c["fg"],
                    selectbackground=c["accent"], selectforeground="#ffffff")
    style.configure("TButton", background=c["button"], foreground=c["fg"],
                    bordercolor=c["border"], lightcolor=c["button"], darkcolor=c["button"],
                    padding=(6, 2), width=-6)  # clam's default min width is wider than vista's
    style.map("TButton",
              background=[("disabled", c["bg"]), ("pressed", c["accent"]), ("active", c["button_active"])],
              foreground=[("disabled", c["muted"])],
              lightcolor=[("active", c["button_active"])], darkcolor=[("active", c["button_active"])])
    style.configure("Treeview", background=c["field"], fieldbackground=c["field"],
                    foreground=c["fg"], bordercolor=c["border"], lightcolor=c["field"],
                    darkcolor=c["field"])
    style.map("Treeview", background=[("selected", c["accent"])], foreground=[("selected", "#ffffff")])
    style.configure("Treeview.Heading", background=c["button"], foreground=c["fg"],
                    bordercolor=c["border"], lightcolor=c["button"], darkcolor=c["button"])
    style.map("Treeview.Heading", background=[("active", c["button_active"])])
    style.configure("TEntry", fieldbackground=c["field"], foreground=c["fg"], insertcolor=c["fg"],
                    lightcolor=c["border"], darkcolor=c["border"])
    style.configure("TCombobox", fieldbackground=c["field"], background=c["button"],
                    foreground=c["fg"], arrowcolor=c["fg"], lightcolor=c["border"], darkcolor=c["border"])
    style.map("TCombobox", fieldbackground=[("readonly", c["field"])],
              foreground=[("readonly", c["fg"])], background=[("active", c["button_active"])],
              selectbackground=[("readonly", c["field"])], selectforeground=[("readonly", c["fg"])])
    style.configure("Vertical.TScrollbar", background=c["button"], troughcolor=c["bg"],
                    arrowcolor=c["fg"], bordercolor=c["border"], lightcolor=c["button"],
                    darkcolor=c["button"])
    style.map("Vertical.TScrollbar", background=[("active", c["button_active"])])
    style.configure("Muted.TLabel", foreground=c["muted"])
    root.configure(bg=c["bg"])
    root.option_add("*TCombobox*Listbox.background", c["field"])
    root.option_add("*TCombobox*Listbox.foreground", c["fg"])
    root.option_add("*TCombobox*Listbox.selectBackground", c["accent"])
    root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")


# --------------------------------------------------------------------------- UI

def account_record(r):
    """The fields of an AccountDialog result that are saved in accounts.json."""
    rec = {"label": r["label"], "username": r["username"], "game": r["game"]}
    if r.get("riot_id"):
        rec["riot_id"] = r["riot_id"]
        rec["region"] = r.get("region") or "EUW"
    return rec


class AccountDialog(tk.Toplevel):
    def __init__(self, parent, title, account=None, focus_riot_id=False):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.result = None
        account = account or {}

        frm = ttk.Frame(self, padding=14)
        frm.pack(fill="both", expand=True)

        self.label = tk.StringVar(value=account.get("label", ""))
        self.username = tk.StringVar(value=account.get("username", ""))
        self.password = tk.StringVar()
        self.game = tk.StringVar(value=account.get("game", "VALORANT"))
        self.riot_id = tk.StringVar(value=account.get("riot_id", ""))
        self.region = tk.StringVar(value=account.get("region", "EUW"))

        ttk.Label(frm, text="Nickname").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Entry(frm, textvariable=self.label, width=32).grid(row=0, column=1, pady=3)
        ttk.Label(frm, text="Riot username").grid(row=1, column=0, sticky="w", pady=3)
        user_entry = ttk.Entry(frm, textvariable=self.username, width=32)
        user_entry.grid(row=1, column=1, pady=3)
        ttk.Label(frm, text="Password (optional)").grid(row=2, column=0, sticky="w", pady=3)
        ttk.Entry(frm, textvariable=self.password, show="•", width=32).grid(row=2, column=1, pady=3)
        hint = ("leave blank to keep the current one" if account
                else "only used if you need to sign in again;\nleave blank to log in yourself once")
        ttk.Label(frm, text=hint, style="Muted.TLabel").grid(row=3, column=1, sticky="w")
        ttk.Label(frm, text="Default game").grid(row=4, column=0, sticky="w", pady=3)
        ttk.Combobox(frm, textvariable=self.game, values=list(GAMES), state="readonly",
                     width=29).grid(row=4, column=1, pady=3)

        # optional: Riot ID for the tracker.gg button
        ttk.Separator(frm).grid(row=5, column=0, columnspan=2, sticky="ew", pady=(10, 6))
        ttk.Label(frm, text="Riot ID (optional)").grid(row=6, column=0, sticky="w", pady=3)
        riot_entry = ttk.Entry(frm, textvariable=self.riot_id, width=32)
        riot_entry.grid(row=6, column=1, pady=3)
        ttk.Label(frm, text="your in-game name, like Name#TAG -\nused for the tracker.gg stats button",
                  style="Muted.TLabel").grid(row=7, column=1, sticky="w")
        ttk.Label(frm, text="League region").grid(row=8, column=0, sticky="w", pady=3)
        ttk.Combobox(frm, textvariable=self.region, values=LOL_REGIONS, state="readonly",
                     width=29).grid(row=8, column=1, pady=3)
        ttk.Label(frm, text="only needed for League stats", style="Muted.TLabel").grid(
            row=9, column=1, sticky="w")

        btns = ttk.Frame(frm)
        btns.grid(row=10, column=0, columnspan=2, pady=(10, 0), sticky="e")
        ttk.Button(btns, text="Save", command=self._ok).pack(side="right", padx=(6, 0))
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right")

        self.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self.destroy())
        dark = getattr(parent, "dark", False)
        self.configure(bg=DARK["bg"] if dark else parent.cget("bg"))
        set_dark_titlebar(self, dark)
        (riot_entry if focus_riot_id else user_entry).focus_set()
        self.grab_set()
        self.wait_window()

    def _ok(self):
        username = self.username.get().strip()
        if not username:
            messagebox.showwarning(APP_NAME, "Username is required.", parent=self)
            return
        riot_id = normalize_riot_id(self.riot_id.get())
        if riot_id is None:
            messagebox.showwarning(APP_NAME, "Riot ID should look like Name#TAG "
                                             "(or leave it blank).", parent=self)
            return
        self.result = {
            "label": self.label.get().strip() or username,
            "username": username,
            "game": self.game.get(),
            "password": self.password.get(),
            "riot_id": riot_id,
            "region": self.region.get(),
        }
        self.destroy()


def time_ago(ts):
    """'just now', '5 minutes ago', '3 hours ago', 'yesterday', '12 days ago'."""
    secs = max(0, int(time.time() - ts))
    for size, name in ((86400, "day"), (3600, "hour"), (60, "minute")):
        n = secs // size
        if n:
            if name == "day" and n == 1:
                return "yesterday"
            return f"{n} {name}{'s' if n != 1 else ''} ago"
    return "just now"


class Tooltip:
    """A small hint that appears when the mouse rests on a widget."""

    def __init__(self, widget, text, delay=600):
        self.widget, self.text, self.delay = widget, text, delay
        self.tip = None
        self.job = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _e=None):
        self._hide()
        self.job = self.widget.after(self.delay, self._show)

    def _show(self):
        if self.tip or not self.widget.winfo_exists():
            return
        dark = getattr(self.widget.winfo_toplevel(), "dark", False)
        x = self.widget.winfo_rootx() + 8
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.tip = tk.Toplevel(self.widget)
        self.tip.overrideredirect(True)
        self.tip.geometry(f"+{x}+{y}")
        tk.Label(self.tip, text=self.text, justify="left", padx=8, pady=4,
                 bg="#2b2d31" if dark else "#ffffe8", fg="#e6e6e6" if dark else "#202124",
                 relief="solid", borderwidth=1).pack()

    def _hide(self, _e=None):
        if self.job:
            self.widget.after_cancel(self.job)
            self.job = None
        if self.tip:
            self.tip.destroy()
            self.tip = None


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME}  v{APP_VERSION}")
        self.minsize(520, 300)
        self.data = load_data()
        self.geometry(self._saved_geometry() or "740x400")
        self.busy = False
        theme = self.data.get("theme")
        self.dark = system_prefers_dark() if theme is None else theme == "dark"
        apply_theme(self, self.dark)

        top = ttk.Frame(self, padding=(10, 10, 10, 0))
        top.pack(fill="x")
        self.top = top
        ttk.Label(top, text="Double-click an account to switch to it.").pack(side="left")
        self.theme_btn = ttk.Button(top, command=self.toggle_theme)
        self.theme_btn.pack(side="right")
        tracker_btn = ttk.Button(top, text="📊  tracker.gg", command=self.open_tracker)
        tracker_btn.pack(side="right", padx=6)
        store_btn = ttk.Button(top, text="🛒  Store", command=self.open_store)
        store_btn.pack(side="right")
        self.store_win = None
        Tooltip(store_btn, "VALORANT store of the account signed in to the Riot Client")
        Tooltip(tracker_btn, "Open the selected account's stats on tracker.gg")
        Tooltip(self.theme_btn, "Switch between dark and light mode")

        mid = ttk.Frame(self, padding=10)
        mid.pack(fill="both", expand=True)
        cols = ("active", "label", "username", "game", "session")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", selectmode="browse")
        for c, text, w, anchor in (("active", "", 28, "center"), ("label", "Nickname", 140, "w"),
                                   ("username", "Username", 160, "w"), ("game", "Default game", 130, "w"),
                                   ("session", "Session", 110, "w")):
            self.tree.heading(c, text=text)
            self.tree.column(c, width=w, anchor=anchor, stretch=(c != "active"))
        self.tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        sb.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<Double-1>", lambda e: self.switch())
        self.tree.bind("<Return>", lambda e: self.switch())
        self.tree.bind("<Delete>", lambda e: self.remove())
        self.tree.bind("<Button-3>", self._row_menu)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.show_selection())
        self.empty_hint = tk.Label(self.tree, text="No accounts yet.\nClick Add (Ctrl+N) to add your first one.",
                                   justify="center", font=("Segoe UI", 10))
        self.menu = tk.Menu(self, tearoff=False)
        self.menu.add_command(label="▶  Switch to this account", command=self.switch)
        self.menu.add_separator()
        self.menu.add_command(label="Edit…", command=self.edit, accelerator="F2")
        self.menu.add_command(label="Open on tracker.gg", command=self.open_tracker)
        self.menu.add_command(label="Copy Riot ID", command=self.copy_riot_id)
        self.menu.add_separator()
        self.menu.add_command(label="Forget session", command=self.forget)
        self.menu.add_command(label="Remove", command=self.remove, accelerator="Del")

        btns = ttk.Frame(self, padding=(10, 0, 10, 6))
        btns.pack(fill="x")
        self.switch_btn = ttk.Button(btns, text="▶  Switch", command=self.switch)
        self.switch_btn.pack(side="left")
        add_btn = ttk.Button(btns, text="Add", command=self.add)
        add_btn.pack(side="left", padx=(12, 0))
        edit_btn = ttk.Button(btns, text="Edit", command=self.edit)
        edit_btn.pack(side="left", padx=4)
        remove_btn = ttk.Button(btns, text="Remove", command=self.remove)
        remove_btn.pack(side="left")
        forget_btn = ttk.Button(btns, text="Forget session", command=self.forget)
        forget_btn.pack(side="left", padx=4)
        up_btn = ttk.Button(btns, text="↑", width=3, command=lambda: self.move(-1))
        up_btn.pack(side="left", padx=(8, 0))
        down_btn = ttk.Button(btns, text="↓", width=3, command=lambda: self.move(1))
        down_btn.pack(side="left", padx=2)
        self.update_btn = ttk.Button(btns, text="Check for updates",
                                     command=lambda: self.check_updates(manual=True))
        self.update_btn.pack(side="right")
        client_btn = ttk.Button(btns, text="Client path…", command=self.pick_client)
        client_btn.pack(side="right", padx=4)
        for widget, tip in ((self.switch_btn, "Switch to the selected account  (Enter / double-click)"),
                            (add_btn, "Add an account  (Ctrl+N)"),
                            (edit_btn, "Edit the selected account  (F2)"),
                            (remove_btn, "Remove the selected account  (Delete)"),
                            (forget_btn, "Make the selected account sign in again next time"),
                            (up_btn, "Move up  (Ctrl+Up)"), (down_btn, "Move down  (Ctrl+Down)"),
                            (client_btn, "Choose where RiotClientServices.exe is"),
                            (self.update_btn, "Look for a newer version on GitHub")):
            Tooltip(widget, tip)

        self.status_var = tk.StringVar(value="Ready.")
        status = ttk.Label(self, textvariable=self.status_var, relief="sunken", anchor="w",
                           padding=(6, 2))
        # pack the bottom rows first so a short window shrinks the list, not them
        status.pack(fill="x", side="bottom", before=top)
        btns.pack(fill="x", side="bottom", before=top)

        self.bind("<Control-n>", lambda e: self.add())
        self.bind("<F2>", lambda e: self.edit())
        self.bind("<Control-Up>", lambda e: self.move(-1))
        self.bind("<Control-Down>", lambda e: self.move(1))
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        import extras
        self.extras = extras.Extras(self, self._extras_changed)

        self._style_rows()
        self.refresh()
        self.show_summary()
        self._update_theme_button()
        self.after(10, lambda: set_dark_titlebar(self, self.dark))
        self.after(1500, self.check_updates)

    # ---- window
    def _saved_geometry(self):
        import re
        m = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", self.data.get("window") or "")
        if not m:
            return None
        w, h, x, y = map(int, m.groups())
        vx, vy = self.winfo_vrootx(), self.winfo_vrooty()
        vw, vh = self.winfo_screenwidth(), self.winfo_screenheight()
        try:  # whole virtual desktop (all monitors)
            vx, vy = ctypes.windll.user32.GetSystemMetrics(76), ctypes.windll.user32.GetSystemMetrics(77)
            vw, vh = ctypes.windll.user32.GetSystemMetrics(78), ctypes.windll.user32.GetSystemMetrics(79)
        except Exception:  # noqa: BLE001
            pass
        if w < 520 or h < 300 or not (vx - w + 80 <= x <= vx + vw - 80 and vy <= y <= vy + vh - 60):
            return None   # off-screen (e.g. a monitor was unplugged)
        return f"{w}x{h}+{x}+{y}"

    def on_close(self):
        if self.state() == "normal":
            self.data["window"] = self.geometry()
            save_data(self.data)
        self.destroy()

    def show_summary(self):
        accs = self.data["accounts"]
        if not accs:
            self.status_var.set("No accounts yet - click Add (Ctrl+N) to add your first one.")
            return
        saved = sum(1 for a in accs if has_session(a["username"]))
        self.status_var.set(f"{len(accs)} account{'s' if len(accs) != 1 else ''}  ·  "
                            f"{saved} with a saved session")

    def show_selection(self, force=False):
        """Status bar details for the selected account."""
        i = self.selected_index()
        if i is None or self.busy or (getattr(self, "_quiet", False) and not force):
            return
        a = self.data["accounts"][i]
        bits = [a["label"]]
        if a.get("riot_id"):
            bits.append(a["riot_id"])
        bits.append("signed in now" if a["username"] == self.data.get("active")
                    else f"last used {time_ago(a['last_used'])}" if a.get("last_used")
                    else "not used yet")
        bits.append("session saved" if has_session(a["username"]) else "needs to sign in once")
        self.status_var.set("  ·  ".join(bits))

    def _row_menu(self, event):
        row = self.tree.identify_row(event.y)
        if not row:
            return
        self.tree.selection_set(row)
        self.tree.focus(row)
        acc = self.data["accounts"][int(row)]
        self.menu.entryconfigure("Copy Riot ID", state="normal" if acc.get("riot_id") else "disabled")
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def copy_riot_id(self):
        i = self.selected_index()
        if i is None or not self.data["accounts"][i].get("riot_id"):
            return
        self.clipboard_clear()
        self.clipboard_append(self.data["accounts"][i]["riot_id"])
        self.status_var.set(f"Copied {self.data['accounts'][i]['riot_id']} to the clipboard.")

    def _style_rows(self):
        """Subtle zebra stripes for the account list."""
        self.tree.tag_configure("odd", background="#26282d" if self.dark else "#f4f5f7")
        self.tree.tag_configure("even", background=DARK["field"] if self.dark else "#ffffff")
        self.empty_hint.configure(bg=DARK["field"] if self.dark else "#ffffff",
                                  fg="#9aa0a6" if self.dark else "#6b6f76")

    def _extras_changed(self, light):
        dark = False if light else self.dark
        apply_theme(self, dark)
        set_dark_titlebar(self, dark)
        saved, self.dark = self.dark, dark
        self._style_rows()
        self.dark = saved

    # ---- theme
    def _update_theme_button(self):
        self.theme_btn.configure(text="☀  Light mode" if self.dark else "☾  Dark mode")

    def toggle_theme(self):
        self.extras.stop()
        self.dark = not self.dark
        self.data["theme"] = "dark" if self.dark else "light"
        save_data(self.data)
        apply_theme(self, self.dark)
        set_dark_titlebar(self, self.dark)
        self._style_rows()
        self._update_theme_button()

    # ---- updates
    def check_updates(self, manual=False):
        if not getattr(sys, "frozen", False):
            if manual:
                messagebox.showinfo(APP_NAME, "Update checks only work in the .exe version of the app.")
            return
        if not GITHUB_REPO:
            if manual:
                messagebox.showinfo(APP_NAME, "This build has no update source set.")
            return
        if manual:
            self.status_var.set("Checking for updates...")

        def worker():
            rel, err = None, None
            try:
                rel = newer_release()
            except Exception as e:  # noqa: BLE001 - offline, rate-limited, etc.
                err = e
            self.after(0, lambda: self._on_update_result(rel, err, manual))

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_result(self, rel, err, manual):
        if err:
            if manual:
                self.status_var.set("Ready.")
                messagebox.showerror(APP_NAME, f"Couldn't check for updates:\n{err}")
            return
        if not rel:
            if manual:
                self.status_var.set("Ready.")
                messagebox.showinfo(APP_NAME, f"You're on the latest version (v{APP_VERSION}).")
            return
        self.update_btn.configure(text=f"⬆ Update to v{rel['version']}",
                                  command=lambda: self.prompt_update(rel))
        self.status_var.set(f"Update available: v{rel['version']}")
        self.prompt_update(rel)

    def prompt_update(self, rel):
        notes = rel["notes"]
        if len(notes) > 600:
            notes = notes[:600] + "…"
        msg = f"Version {rel['version']} is available (you have {APP_VERSION})."
        if notes:
            msg += f"\n\nWhat's new:\n{notes}"
        if messagebox.askyesno(APP_NAME, msg + "\n\nUpdate now? The app will restart."):
            self.apply_update(rel)

    def apply_update(self, rel):
        if self._guard():
            return
        self.busy = True
        self.switch_btn.state(["disabled"])
        self.update_btn.state(["disabled"])

        def worker():
            try:
                exe = download_and_apply_update(rel, self.set_status)
            except Exception as e:  # noqa: BLE001
                msg = str(e)
                self.set_status("Update failed.")
                self.after(0, lambda: messagebox.showerror(APP_NAME, f"Update failed: {msg}"))
                self.after(0, lambda: self.update_btn.state(["!disabled"]))
                self.after(0, self._done)
                return
            self.after(0, lambda: (relaunch(exe), self.destroy()))

        threading.Thread(target=worker, daemon=True).start()

    # ---- list helpers
    def refresh(self, select_index=None):
        self._quiet = True      # selection changes made here shouldn't overwrite the status bar
        self.after(150, lambda: setattr(self, "_quiet", False))
        if select_index is None:
            select_index = self.selected_index()
        self.tree.delete(*self.tree.get_children())
        for i, a in enumerate(self.data["accounts"]):
            active = "●" if a["username"] == self.data.get("active") else ""
            session = "Saved" if has_session(a["username"]) else "Sign in once"
            self.tree.insert("", "end", iid=str(i), tags=("odd" if i % 2 else "even",),
                             values=(active, a["label"], a["username"], a.get("game", ""), session))
        if select_index is not None and self.data["accounts"]:
            iid = str(max(0, min(select_index, len(self.data["accounts"]) - 1)))
            self.tree.selection_set(iid)
            self.tree.focus(iid)
        if self.data["accounts"]:
            self.empty_hint.place_forget()
        else:
            self.empty_hint.place(relx=0.5, rely=0.55, anchor="center")

    def selected_index(self):
        sel = self.tree.selection() if hasattr(self, "tree") else ()
        return int(sel[0]) if sel else None

    def set_status(self, text):
        self.after(0, self.status_var.set, text)

    def _guard(self):
        if self.busy:
            messagebox.showinfo(APP_NAME, "Wait for the current switch to finish.")
            return True
        return False

    # ---- actions
    def add(self):
        if self._guard():
            return
        dlg = AccountDialog(self, "Add account")
        if not dlg.result:
            return
        r = dlg.result
        if any(a["username"].lower() == r["username"].lower() for a in self.data["accounts"]):
            messagebox.showwarning(APP_NAME, "That username is already in the list.")
            return
        set_password(r["username"], r["password"])
        self.data["accounts"].append(account_record(r))
        save_data(self.data)
        self.refresh(len(self.data["accounts"]) - 1)
        self.show_summary()

    def edit(self, focus_riot_id=False):
        i = self.selected_index()
        if i is None or self._guard():
            return False
        acc = self.data["accounts"][i]
        dlg = AccountDialog(self, "Edit account", acc, focus_riot_id=focus_riot_id)
        if not dlg.result:
            return False
        r = dlg.result
        old, new = acc["username"], r["username"]
        if new != old:
            pw = r["password"] or get_password(old)
            delete_password(old)
            set_password(new, pw)
            if profile_dir(old).exists():
                _rmtree_retry(profile_dir(new))
                profile_dir(old).rename(profile_dir(new))
            if self.data.get("active") == old:
                self.data["active"] = new
        else:
            set_password(new, r["password"])
        rec = account_record(r)
        if acc.get("last_used"):
            rec["last_used"] = acc["last_used"]
        self.data["accounts"][i] = rec
        save_data(self.data)
        self.refresh(i)
        self.show_selection(force=True)
        return True

    def open_store(self):
        """VALORANT store of whoever is signed in to the Riot Client (see store.py)."""
        if self.store_win is not None and self.store_win.winfo_exists():
            self.store_win.deiconify()
            self.store_win.lift()
            self.store_win.focus_force()
            self.store_win.refresh()
            return
        import store
        icon = resource_path("icon.ico")
        self.store_win = store.StoreWindow(self, self.dark, DATA_DIR / "cache",
                                           set_titlebar=set_dark_titlebar,
                                           icon=str(icon) if icon.exists() else None)

    def open_tracker(self):
        i = self.selected_index()
        if i is None:
            messagebox.showinfo(APP_NAME, "Select an account first.")
            return
        acc = self.data["accounts"][i]
        if not acc.get("riot_id"):
            if not messagebox.askyesno(
                    APP_NAME, f"'{acc['label']}' has no Riot ID yet.\n\n"
                              "Add its in-game name (like Name#TAG) to open its tracker.gg page?"):
                return
            if not self.edit(focus_riot_id=True):
                return
            acc = self.data["accounts"][i]
            if not acc.get("riot_id"):
                return
        webbrowser.open(tracker_url(acc))
        self.status_var.set(f"Opened tracker.gg for {acc['riot_id']}.")

    def remove(self):
        i = self.selected_index()
        if i is None or self._guard():
            return
        acc = self.data["accounts"][i]
        if not messagebox.askyesno(APP_NAME, f"Remove '{acc['label']}' with its saved password and session?"):
            return
        delete_password(acc["username"])
        forget_session(acc["username"])
        if self.data.get("active") == acc["username"]:
            self.data["active"] = None
        del self.data["accounts"][i]
        save_data(self.data)
        self.refresh(i)
        self.show_summary()

    def forget(self):
        i = self.selected_index()
        if i is None or self._guard():
            return
        acc = self.data["accounts"][i]
        if messagebox.askyesno(APP_NAME, f"Forget the saved session for '{acc['label']}'? "
                                         "You'll sign in again next time you switch to it."):
            forget_session(acc["username"])
            if self.data.get("active") == acc["username"]:
                self.data["active"] = None  # don't re-save the live session into it
                save_data(self.data)
            self.refresh(i)
            self.show_summary()

    def move(self, delta):
        i = self.selected_index()
        if i is None:
            return
        j = i + delta
        accs = self.data["accounts"]
        if 0 <= j < len(accs):
            accs[i], accs[j] = accs[j], accs[i]
            save_data(self.data)
            self.refresh(j)

    def pick_client(self):
        path = filedialog.askopenfilename(
            title="Select RiotClientServices.exe",
            filetypes=[("Riot Client", "RiotClientServices.exe"), ("Executables", "*.exe")])
        if path:
            self.data["client_path"] = path
            save_data(self.data)
            self.status_var.set(f"Client path set: {path}")

    def switch(self):
        if self.busy:
            return
        i = self.selected_index()
        if i is None:
            messagebox.showinfo(APP_NAME, "Select an account first.")
            return
        acc = self.data["accounts"][i]
        client = find_riot_client(self.data.get("client_path"))
        if not client:
            messagebox.showerror(APP_NAME, "Couldn't find RiotClientServices.exe. Use 'Client path…' to select it.")
            return

        password = get_password(acc["username"])
        product = GAMES.get(acc.get("game"))
        self.busy = True
        self.switch_btn.state(["disabled"])

        def worker():
            try:
                switch_account(client, self.data, acc, password, product, self.set_status)
            except Exception as e:  # noqa: BLE001 - show any failure to the user
                self.set_status("Switch failed.")
                msg = str(e)
                self.after(0, lambda: messagebox.showerror(APP_NAME, msg))
            finally:
                self.after(0, self._done)

        threading.Thread(target=worker, daemon=True).start()

    def _done(self):
        self.busy = False
        self.switch_btn.state(["!disabled"])
        self.refresh()


# --------------------------------------------------------------------------- packaging (exe)

def resource_path(name):
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return base / name


def _shell():
    import win32com.client
    return win32com.client.Dispatch("WScript.Shell")


def make_shortcut(lnk_path, target):
    s = _shell().CreateShortcut(str(lnk_path))
    s.TargetPath = str(target)
    s.WorkingDirectory = str(Path(target).parent)
    s.IconLocation = f"{target},0"
    s.Description = "Switch between Riot accounts"
    s.Save()


def maybe_install():
    """When run as a downloaded exe, offer to install/update itself.
    Returns True if this process should exit (installed copy was launched, or cancelled)."""
    if not getattr(sys, "frozen", False):
        return False
    exe = Path(sys.executable).resolve()
    target = INSTALL_DIR / EXE_NAME
    if INSTALL_DIR.exists() and exe.parent == INSTALL_DIR.resolve():
        return False  # already running the installed copy

    root = tk.Tk()
    root.withdraw()
    verb = "Update" if target.exists() else "Install"
    choice = messagebox.askyesnocancel(
        APP_NAME,
        f"{verb} Riot Account Switcher on this PC?\n\n"
        "Yes - install it and add Desktop + Start menu shortcuts\n"
        "No - just run it from here this time")
    root.destroy()
    if choice is None:
        return True
    if not choice:
        return False

    try:
        INSTALL_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(exe, target)
        shell = _shell()
        make_shortcut(Path(shell.SpecialFolders("Desktop")) / SHORTCUT_NAME, target)
        make_shortcut(Path(shell.SpecialFolders("Programs")) / SHORTCUT_NAME, target)
    except PermissionError:
        messagebox.showerror(APP_NAME, "Couldn't install - close Riot Account Switcher if it's open, then try again.")
        return True
    except Exception as e:  # noqa: BLE001
        messagebox.showerror(APP_NAME, f"Install failed: {e}")
        return True
    # Start the installed copy as a fresh app, not as a child of this exe
    # (otherwise it tries to reuse this exe's temp files, which vanish when we exit).
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    subprocess.Popen([str(target)], cwd=str(INSTALL_DIR), env=env)
    return True


# --------------------------------------------------------------------------- updates (GitHub Releases)

def parse_version(tag):
    parts = []
    for p in str(tag).lstrip("vV").split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple((parts + [0, 0, 0])[:3])


def _http(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": "RiotAccountSwitcher",
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def fetch_latest_release():
    if not GITHUB_REPO:
        return None
    try:
        with _http(f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest", 10) as r:
            rel = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:  # no releases published yet
            return None
        raise
    asset = next((a for a in rel.get("assets", []) if a.get("name") == EXE_NAME), None)
    if not asset:
        return None
    return {
        "version": rel.get("tag_name", "").lstrip("vV"),
        "notes": (rel.get("body") or "").strip(),
        "url": asset["browser_download_url"],
        "size": asset.get("size"),
    }


def newer_release():
    rel = fetch_latest_release()
    if rel and parse_version(rel["version"]) > parse_version(APP_VERSION):
        return rel
    return None


def _old_exe_path(exe):
    return exe.with_name(exe.stem + ".old.exe")


def download_and_apply_update(rel, progress):
    """Download the new exe next to the running one and swap them.
    Windows lets a running exe be renamed, so: running -> .old.exe, new -> original name."""
    exe = Path(sys.executable).resolve()
    new = exe.with_name(exe.stem + ".new.exe")
    old = _old_exe_path(exe)
    progress("Downloading update...")
    with _http(rel["url"], 30) as r, open(new, "wb") as f:
        total = rel.get("size") or int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if total:
                progress(f"Downloading update... {done * 100 // total}%")
    if rel.get("size") and new.stat().st_size != rel["size"]:
        new.unlink()
        raise RuntimeError("The download was incomplete. Try again.")
    with open(new, "rb") as f:
        if f.read(2) != b"MZ":
            new.unlink()
            raise RuntimeError("The downloaded file isn't a valid program.")
    if old.exists():
        old.unlink()
    exe.rename(old)
    try:
        new.rename(exe)
    except OSError:
        old.rename(exe)  # put the working version back
        raise
    progress("Update installed - restarting...")
    return exe


def relaunch(exe):
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    subprocess.Popen([str(exe)], cwd=str(exe.parent), env=env)


def cleanup_old_exe():
    """Delete the previous version left behind by an update (it may take a moment to exit)."""
    if not getattr(sys, "frozen", False):
        return
    old = _old_exe_path(Path(sys.executable).resolve())
    def worker():
        for _ in range(20):
            try:
                old.unlink(missing_ok=True)
                return
            except PermissionError:
                time.sleep(0.5)
    threading.Thread(target=worker, daemon=True).start()


def self_test(out_file):
    """Used by the build script: checks the bundled libraries work inside the exe."""
    lines = []
    try:
        lines.append(f"keyring backend: {keyring.get_keyring()!r}")
        from pywinauto import Desktop
        from pywinauto.keyboard import send_keys  # noqa: F401
        lines.append(f"uia windows found: {len(Desktop(backend='uia').windows())}")
        import win32com.client  # noqa: F401
        lines.append(f"icon bundled: {resource_path('icon.ico').exists()}")
        import store  # noqa: F401
        from PIL import Image, ImageTk  # noqa: F401 - store window pictures
        lines.append("store module + Pillow ImageTk: ok")
        import extras  # noqa: F401
        lines.append("extras module: ok")
        lines.append(f"version: {APP_VERSION}, repo: {GITHUB_REPO or '(none)'}")
        with _http("https://api.github.com/rate_limit", 10) as r:
            lines.append(f"https to github: {r.status}")
        if GITHUB_REPO:
            rel = fetch_latest_release()
            lines.append(f"latest release: {rel['version'] if rel else '(none with exe)'}")
        lines.append("OK")
    except Exception as e:  # noqa: BLE001
        lines.append(f"FAIL: {e!r}")
    Path(out_file).write_text("\n".join(lines), encoding="utf-8")


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        self_test(sys.argv[2])
        return
    try:  # make click coordinates match the screen on high-DPI displays
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    cleanup_old_exe()
    if maybe_install():
        time.sleep(3)  # give the cleanup thread a moment before exiting
        return
    app = App()
    try:
        app.iconbitmap(default=str(resource_path("icon.ico")))
    except Exception:
        pass
    app.mainloop()


if __name__ == "__main__":
    main()
