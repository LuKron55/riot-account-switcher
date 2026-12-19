"""
VALORANT store checker for Riot Account Switcher.

Shows the daily store (and the Night Market when it's on) of the account that is
signed in to the Riot Client right now.

How it gets the data:
  1. The running Riot Client writes a lockfile with a local port + password. Its local
     API hands out the signed-in account's tokens (nothing is typed or stored by us).
  2. Riot's region service says which VALORANT shard the account is on (eu, na, ...).
  3. The store + wallet come from Riot's game servers - the same calls the game makes.
     These are not an official public API, so Riot can change them at any time.
  4. Skin names, pictures and rarity colours come from https://valorant-api.com
     (community-run) and are cached in %APPDATA%\\RiotAccountSwitcher\\cache.
"""

import base64
import io
import json
import os
import ssl
import threading
import time
import tkinter as tk
import urllib.error
import urllib.request
from pathlib import Path
from tkinter import font as tkfont

LOCKFILE = Path(os.environ.get("LOCALAPPDATA", "")) / "Riot Games" / "Riot Client" / "Config" / "lockfile"

VP = "85ad13f7-3d1b-5128-9eb2-7cd8ee0b5741"          # VALORANT Points
RADIANITE = "e59aa87c-4cbf-517a-5983-6e81511be9b7"
KINGDOM = "85ca954a-41f2-ce94-9b45-8ca3dd39a00d"      # Kingdom Credits

# what the game reports about itself in X-Riot-ClientPlatform
CLIENT_PLATFORM = base64.b64encode(json.dumps({
    "platformType": "PC", "platformOS": "Windows",
    "platformOSVersion": "10.0.19042.1.256.64bit", "platformChipset": "Unknown",
}).encode()).decode()

USER_AGENT = "RiotAccountSwitcher"


class StoreError(Exception):
    """A problem worth showing to the user as-is."""


# --------------------------------------------------------------------------- http helpers

_LOCAL_SSL = ssl.create_default_context()
_LOCAL_SSL.check_hostname = False          # the Riot Client uses a self-signed cert on 127.0.0.1
_LOCAL_SSL.verify_mode = ssl.CERT_NONE


def _request(url, headers=None, method="GET", body=None, timeout=15, context=None, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    hdrs = {"User-Agent": USER_AGENT, **(headers or {})}
    if data is not None:
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, headers=hdrs, method=method, data=data)
    with urllib.request.urlopen(req, timeout=timeout, context=context) as r:
        payload = r.read()
    return payload if raw else json.loads(payload)


class LocalClient:
    """The Riot Client's local API (only while the client is running)."""

    def __init__(self):
        try:
            _name, _pid, port, password, _proto = LOCKFILE.read_text(encoding="utf-8").split(":")
        except (OSError, ValueError):
            raise StoreError("The Riot Client isn't running.\n\n"
                             "Switch to an account (or open the Riot Client), then press Refresh.")
        self.base = f"https://127.0.0.1:{port}"
        self.auth = "Basic " + base64.b64encode(f"riot:{password}".encode()).decode()

    def get(self, path):
        try:
            return _request(self.base + path, {"Authorization": self.auth}, timeout=5, context=_LOCAL_SSL)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404):
                raise StoreError("The Riot Client isn't signed in.\n\n"
                                 "Switch to an account, then press Refresh.")
            raise
        except urllib.error.URLError:
            raise StoreError("Couldn't reach the Riot Client. It may still be starting -\n"
                             "wait a moment, then press Refresh.")


# --------------------------------------------------------------------------- store data

_client_version = None


def _riot_client_version():
    global _client_version
    if not _client_version:
        _client_version = _request("https://valorant-api.com/v1/version")["data"]["riotClientVersion"]
    return _client_version


def fetch_store():
    """Everything the store window shows, for the account signed in to the Riot Client."""
    local = LocalClient()
    ent = local.get("/entitlements/v1/token")
    puuid, access, entitlements = ent.get("subject"), ent.get("accessToken"), ent.get("token")
    if not (puuid and access and entitlements):
        raise StoreError("The Riot Client isn't signed in.\n\nSwitch to an account, then press Refresh.")

    try:
        alias = local.get("/player-account/aliases/v1/active")
        riot_id = f"{alias['game_name']}#{alias['tag_line']}"
    except Exception:  # noqa: BLE001 - only used for the title
        riot_id = None

    # which VALORANT shard the account lives on
    try:
        id_token = local.get("/rso-auth/v1/authorization/id-token")["token"]
        pas = _request("https://riot-geo.pas.si.riotgames.com/pas/v1/product/valorant",
                       {"Authorization": f"Bearer {access}"}, "PUT", {"id_token": id_token})
        region = pas["affinities"]["live"]
    except Exception as e:  # noqa: BLE001
        raise StoreError(f"Couldn't find this account's VALORANT region.\n\n({e})")
    shard = {"latam": "na", "br": "na"}.get(region, region)

    headers = {
        "Authorization": f"Bearer {access}",
        "X-Riot-Entitlements-JWT": entitlements,
        "X-Riot-ClientPlatform": CLIENT_PLATFORM,
        "X-Riot-ClientVersion": _riot_client_version(),
    }
    base = f"https://pd.{shard}.a.pvp.net"
    try:
        store = _request(f"{base}/store/v3/storefront/{puuid}", headers, "POST", {})
        wallet = _request(f"{base}/store/v1/wallet/{puuid}", headers).get("Balances", {})
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise StoreError("This account has no VALORANT store yet.\n\n"
                             "Play VALORANT on it once, then press Refresh.")
        raise StoreError(f"Riot's store didn't answer (error {e.code}).\n\n"
                         "Riot may have changed something - try again later.")

    panel = store.get("SkinsPanelLayout", {})
    daily = [{"item": o["Rewards"][0]["ItemID"], "cost": o["Cost"].get(VP, 0)}
             for o in panel.get("SingleItemStoreOffers", []) if o.get("Rewards")]

    night = None
    bonus = store.get("BonusStore")
    if bonus and bonus.get("BonusStoreOffers"):
        night = [{"item": b["Offer"]["Rewards"][0]["ItemID"],
                  "cost": b["Offer"]["Cost"].get(VP, 0),
                  "discounted": b.get("DiscountCosts", {}).get(VP, 0),
                  "percent": b.get("DiscountPercent", 0)}
                 for b in bonus["BonusStoreOffers"] if b.get("Offer", {}).get("Rewards")]

    now = time.time()
    return {
        "riot_id": riot_id,
        "region": region.upper(),
        "daily": daily,
        "daily_ends": now + panel.get("SingleItemOffersRemainingDurationInSeconds", 0),
        "night": night,
        "night_ends": now + (bonus or {}).get("BonusStoreRemainingDurationInSeconds", 0),
        "wallet": {"vp": wallet.get(VP, 0), "rad": wallet.get(RADIANITE, 0), "kc": wallet.get(KINGDOM, 0)},
    }


# --------------------------------------------------------------------------- skin catalogue + images

class Catalog:
    """Skin level -> name / picture / rarity, from valorant-api.com, cached on disk."""

    def __init__(self, cache_dir):
        self.dir = Path(cache_dir)
        self.img_dir = self.dir / "img"
        self.file = self.dir / "skins.json"
        self.data = None

    def _download(self):
        skins = _request("https://valorant-api.com/v1/weapons/skins", timeout=30)["data"]
        tiers = _request("https://valorant-api.com/v1/contenttiers")["data"]
        currencies = _request("https://valorant-api.com/v1/currencies")["data"]
        levels = {}
        for s in skins:
            fallback = s.get("displayIcon") or next(
                (c.get("fullRender") for c in s.get("chromas") or [] if c.get("fullRender")), None)
            for lv in s.get("levels") or []:
                levels[lv["uuid"]] = [s["displayName"], lv.get("displayIcon") or fallback, s.get("contentTierUuid")]
        data = {
            "saved": time.time(),
            "levels": levels,
            "tiers": {t["uuid"]: [t["devName"], "#" + t["highlightColor"][:6], t.get("displayIcon")] for t in tiers},
            "currencies": {c["uuid"]: c.get("displayIcon") for c in currencies},
        }
        self.dir.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps(data), encoding="utf-8")
        self.data = data

    def ensure(self, wanted_items=()):
        """Load the cache; re-download it if it's missing, a week old, or lacks a wanted skin."""
        if self.data is None and self.file.exists():
            try:
                self.data = json.loads(self.file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                self.data = None
        stale = (self.data is None or time.time() - self.data.get("saved", 0) > 7 * 86400
                 or any(i not in self.data["levels"] for i in wanted_items))
        if stale:
            self._download()

    def skin(self, level_uuid):
        name, icon, tier = self.data["levels"].get(level_uuid, ["Unknown item", None, None])
        tier_name, color, tier_icon = self.data["tiers"].get(tier, ["", "#8b8f98", None])
        return {"name": name, "icon": icon, "tier": tier_name, "color": color, "tier_icon": tier_icon}

    def image(self, url, key):
        """A PIL image for url, cached on disk as <key>.png (None if unavailable)."""
        if not url:
            return None
        from PIL import Image
        path = self.img_dir / f"{key}.png"
        try:
            if not path.exists():
                self.img_dir.mkdir(parents=True, exist_ok=True)
                path.write_bytes(_request(url, raw=True, timeout=20))
            return Image.open(io.BytesIO(path.read_bytes())).convert("RGBA")
        except Exception:  # noqa: BLE001 - a missing picture shouldn't break the window
            return None


def tint(img, color):
    """Recolour a (white) icon to color, keeping its transparency."""
    from PIL import Image
    solid = Image.new("RGBA", img.size, color)
    solid.putalpha(img.getchannel("A"))
    return solid


def fit(img, w, h):
    """Scale a PIL image to fit inside w x h, keeping its shape."""
    from PIL import Image
    scale = min(w / img.width, h / img.height)
    return img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.LANCZOS)


# --------------------------------------------------------------------------- window

PALETTES = {
    True: {"bg": "#16171a", "card": "#202227", "hover": "#292c33", "fg": "#ececec",
           "muted": "#9aa0a6", "line": "#2e3138", "accent": "#ff4655", "button": "#2b2e35"},
    False: {"bg": "#f3f4f6", "card": "#ffffff", "hover": "#f7f8fa", "fg": "#1d1f23",
            "muted": "#6b7078", "line": "#e2e4e8", "accent": "#ff4655", "button": "#e8eaee"},
}

CARD_W, CARD_H = 230, 196
IMG_W, IMG_H = 196, 92
COLUMNS = 4


def _countdown(ends):
    left = max(0, int(ends - time.time()))
    d, rem = divmod(left, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m:02d}m"
    return f"{m}m {s:02d}s"


class StoreWindow(tk.Toplevel):
    def __init__(self, parent, dark, cache_dir, set_titlebar=None, icon=None):
        super().__init__(parent)
        self.title("VALORANT Store")
        self.dark = bool(dark)
        self.p = PALETTES[self.dark]
        self.configure(bg=self.p["bg"])
        self.minsize(CARD_W * COLUMNS + 60, 300)
        self.catalog = Catalog(cache_dir)
        self.images = []            # keep PhotoImage references alive
        self.timers = []            # (label, ends) countdowns to refresh
        self.loading = False
        self.vp_icon = None
        if icon:
            try:
                self.iconbitmap(icon)
            except Exception:  # noqa: BLE001
                pass

        family = "Segoe UI"
        self.f_title = tkfont.Font(family=family, size=16, weight="bold")
        self.f_section = tkfont.Font(family=family, size=12, weight="bold")
        self.f_body = tkfont.Font(family=family, size=10)
        self.f_name = tkfont.Font(family=family, size=10, weight="bold")
        self.f_small = tkfont.Font(family=family, size=9)
        self.f_price = tkfont.Font(family=family, size=11, weight="bold")
        self.f_strike = tkfont.Font(family=family, size=9, overstrike=1)

        self._build_header()
        self.body = tk.Frame(self, bg=self.p["bg"])
        self.body.pack(fill="both", expand=True, padx=14, pady=(4, 14))

        if set_titlebar:
            self.after(10, lambda: set_titlebar(self, dark))
        self.bind("<F5>", lambda e: self.refresh())
        self.after(1000, self._tick)
        self.refresh()

    # ---- layout pieces
    def _label(self, parent, text="", font=None, fg=None, bg=None, **kw):
        return tk.Label(parent, text=text, font=font or self.f_body, fg=fg or self.p["fg"],
                        bg=bg or self.p["bg"], **kw)

    def _build_header(self):
        p = self.p
        head = tk.Frame(self, bg=p["bg"])
        head.pack(fill="x", padx=20, pady=(18, 6))
        left = tk.Frame(head, bg=p["bg"])
        left.pack(side="left")
        self._label(left, "Daily Store", self.f_title).pack(anchor="w")
        self.sub = self._label(left, "Loading…", self.f_body, p["muted"])
        self.sub.pack(anchor="w")

        right = tk.Frame(head, bg=p["bg"])
        right.pack(side="right")
        self.refresh_btn = tk.Label(right, text="⟳  Refresh", font=self.f_body, fg=p["fg"], bg=p["button"],
                                    padx=12, pady=5, cursor="hand2")
        self.refresh_btn.pack(side="right", padx=(10, 0))
        self.refresh_btn.bind("<Button-1>", lambda e: self.refresh())
        self.refresh_btn.bind("<Enter>", lambda e: self.refresh_btn.configure(bg=p["hover"]))
        self.refresh_btn.bind("<Leave>", lambda e: self.refresh_btn.configure(bg=p["button"]))
        self.wallet = tk.Frame(right, bg=p["bg"])
        self.wallet.pack(side="right")

        tk.Frame(self, bg=p["line"], height=1).pack(fill="x", padx=20, pady=(8, 8))

    def _photo(self, pil_img):
        from PIL import ImageTk
        ph = ImageTk.PhotoImage(pil_img)
        self.images.append(ph)
        return ph

    def _clear_body(self):
        for w in self.body.winfo_children():
            w.destroy()
        self.timers = [t for t in self.timers if t[0].winfo_exists()]

    def _message(self, text, retry=False):
        self._clear_body()
        box = tk.Frame(self.body, bg=self.p["bg"])
        box.pack(expand=True, pady=40)
        self._label(box, text, self.f_body, self.p["muted"], justify="center").pack()
        if retry:
            btn = tk.Label(box, text="Try again", font=self.f_body, fg="#ffffff", bg=self.p["accent"],
                           padx=14, pady=5, cursor="hand2")
            btn.pack(pady=(14, 0))
            btn.bind("<Button-1>", lambda e: self.refresh())

    def _section(self, title, ends):
        row = tk.Frame(self.body, bg=self.p["bg"])
        row.pack(fill="x", padx=6, pady=(10, 2))
        self._label(row, title, self.f_section).pack(side="left")
        timer = self._label(row, "", self.f_small, self.p["muted"])
        timer.pack(side="right")
        self.timers.append((timer, ends))
        grid = tk.Frame(self.body, bg=self.p["bg"])
        grid.pack(fill="x")
        return grid

    def _card(self, grid, index, offer, skin, pil):
        p = self.p
        card = tk.Frame(grid, bg=p["card"], width=CARD_W, height=CARD_H,
                        highlightthickness=1, highlightbackground=p["line"])
        card.grid(row=index // COLUMNS, column=index % COLUMNS, padx=6, pady=6)
        card.pack_propagate(False)

        tk.Frame(card, bg=skin["color"], height=3).pack(fill="x")      # rarity stripe
        art = tk.Label(card, bg=p["card"], height=IMG_H + 16)
        if pil is not None:
            art.configure(image=self._photo(pil), height=IMG_H + 16)
        else:
            art.configure(text="no image", fg=p["muted"], font=self.f_small)
        art.pack(fill="x")

        name = self._label(card, skin["name"], self.f_name, p["fg"], p["card"],
                           wraplength=CARD_W - 24, justify="left", anchor="w")
        name.pack(fill="x", padx=12)

        foot = tk.Frame(card, bg=p["card"])
        foot.pack(side="bottom", fill="x", padx=12, pady=(0, 10))
        tier = self._label(foot, skin["tier"], self.f_small, skin["color"], p["card"])
        tier.pack(side="left")

        price = tk.Frame(foot, bg=p["card"])
        price.pack(side="right")
        if "discounted" in offer:
            # discount badge sits on the top-right corner of the picture
            badge = self._label(card, f"-{offer['percent']}%", self.f_name, "#ffffff", p["accent"], padx=6, pady=1)
            badge.place(relx=1.0, x=-10, y=12, anchor="ne")
            self._label(price, f"{offer['cost']:,}", self.f_strike, p["muted"], p["card"]).pack(side="left", padx=(0, 6))
            amount = offer["discounted"]
        else:
            amount = offer["cost"]
        if self.vp_icon is not None:
            self._label(price, image=self.vp_icon, bg=p["card"]).pack(side="left", padx=(0, 3))
        self._label(price, f"{amount:,}", self.f_price, p["fg"], p["card"]).pack(side="left")

        widgets = [card, art, name, foot, tier, price] + list(price.winfo_children())

        def hover(on):
            color = p["hover"] if on else p["card"]
            for w in widgets:
                if w.winfo_exists() and w.cget("bg") in (p["card"], p["hover"]):
                    w.configure(bg=color)
        for w in widgets:
            w.bind("<Enter>", lambda e: hover(True))
            w.bind("<Leave>", lambda e: hover(False))

    def _wallet_chip(self, icon, amount):
        chip = tk.Frame(self.wallet, bg=self.p["button"], padx=10, pady=4)
        chip.pack(side="left", padx=(8, 0))
        if icon is not None:
            self._label(chip, image=icon, bg=self.p["button"]).pack(side="left", padx=(0, 5))
        self._label(chip, f"{amount:,}", self.f_name, self.p["fg"], self.p["button"]).pack(side="left")

    # ---- loading
    def refresh(self):
        if self.loading:
            return
        self.loading = True
        self.refresh_btn.configure(text="⟳  Loading…")
        self.sub.configure(text="Loading…")
        if not self.body.winfo_children():
            self._message("Loading your store…")

        def worker():
            try:
                store = fetch_store()
                items = [o["item"] for o in store["daily"] + (store["night"] or [])]
                self.catalog.ensure(items)
                skins = {i: self.catalog.skin(i) for i in items}
                pics = {}
                for i in items:
                    img = self.catalog.image(skins[i]["icon"], i)
                    pics[i] = fit(img, IMG_W, IMG_H) if img else None
                cur = self.catalog.data.get("currencies", {})
                icons = {}
                for key, uuid in (("vp", VP), ("rad", RADIANITE), ("kc", KINGDOM)):
                    img = self.catalog.image(cur.get(uuid), uuid)
                    if img is not None:
                        img = fit(img, 16, 16)
                        if not self.dark:
                            img = tint(img, self.p["fg"])   # the icons are white
                    icons[key] = img
                result = (store, skins, pics, icons, None)
            except StoreError as e:
                result = (None, None, None, None, str(e))
            except Exception as e:  # noqa: BLE001
                result = (None, None, None, None, f"Something went wrong loading the store.\n\n({e})")
            self.after(0, lambda: self._show(*result))

        threading.Thread(target=worker, daemon=True).start()

    def _show(self, store, skins, pics, icons, error):
        self.loading = False
        if not self.winfo_exists():
            return
        self.refresh_btn.configure(text="⟳  Refresh")
        self.images = []
        for w in self.wallet.winfo_children():
            w.destroy()
        if error:
            self.sub.configure(text="Couldn't load the store")
            self._message(error, retry=True)
            return

        who = store["riot_id"] or "Signed-in account"
        self.sub.configure(text=f"{who}  ·  {store['region']}")
        self.title(f"VALORANT Store — {who}")
        photos = {k: (self._photo(v) if v is not None else None) for k, v in icons.items()}
        self.vp_icon = photos["vp"]
        self._wallet_chip(photos["vp"], store["wallet"]["vp"])
        self._wallet_chip(photos["rad"], store["wallet"]["rad"])
        self._wallet_chip(photos["kc"], store["wallet"]["kc"])

        self._clear_body()
        grid = self._section("Daily offers", store["daily_ends"])
        for n, offer in enumerate(store["daily"]):
            self._card(grid, n, offer, skins[offer["item"]], pics[offer["item"]])
        if store["night"]:
            grid = self._section("Night Market", store["night_ends"])
            for n, offer in enumerate(store["night"]):
                self._card(grid, n, offer, skins[offer["item"]], pics[offer["item"]])
        self._tick(reschedule=False)
        self.update_idletasks()
        self.geometry("")          # shrink/grow to fit the content

    def _tick(self, reschedule=True):
        if not self.winfo_exists():
            return
        for label, ends in self.timers:
            if label.winfo_exists():
                left = ends - time.time()
                label.configure(text=f"Refreshes in {_countdown(ends)}" if left > 0 else "Refreshed - press Refresh")
        if reschedule:
            self.after(1000, self._tick)

