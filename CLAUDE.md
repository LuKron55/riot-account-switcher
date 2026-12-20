# Riot Account Switcher

A small Windows tkinter app (`riot_switcher.py`, plus `store.py` for the store window) for switching between Riot
accounts (VALORANT / League of Legends). Each account signs in to the Riot Client once, and
its session is then swapped in, so later switches need no typing.

## How switching works
1. Kill all Riot processes (`RIOT_PROCESSES` list, via `taskkill`).
2. Copy the live session folder `%LOCALAPPDATA%\Riot Games\Riot Client\Data` into the
   profile of the currently active account. The session lives in
   `RiotGamesPrivateSettings.yaml` plus `Sessions\`. If no account is active, back it up to
   `profiles\_backup_<timestamp>` instead.
3. If the target account has a saved profile: copy it back over the live `Data` folder and
   launch `RiotClientServices.exe` (with `--launch-product=valorant|league_of_legends
   --launch-patchline=live` if a default game is set). If a login screen still appears
   within `SESSION_CHECK_SECONDS`, the session has expired, so fall through to step 4.
4. First sign-in or expired session: clear the live `Data`, launch, find the login form with
   pywinauto (UIA backend, password field = Edit with `CurrentIsPassword`). If a password is
   saved, type it, tick "Stay signed in" and press Enter. Otherwise the user logs in by hand.
   When the form has been gone for about 4 seconds, copy `Data` into the account's profile.

Captchas and 2FA are never automated. The user completes them in the client.

## Where data is stored (outside this folder, so it survives code changes)
- `%APPDATA%\RiotAccountSwitcher\accounts.json`: account list (`label`, `username`,
  `game`, plus optional `riot_id` (`Name#TAG`) and `region` (League region code) for
  tracker.gg), plus `active` (the signed-in username), `client_path` (optional override)
  and `theme`. `account_record()` decides which dialog fields are saved.
- `%APPDATA%\RiotAccountSwitcher\profiles\<sha1(username.lower())[:16]>\`: saved session
  per account.
- Passwords (optional): Windows Credential Manager via `keyring`, service name
  `RiotAccountSwitcher`, keyed by username. Never write passwords to files.

## Riot Client location
Read from `C:\ProgramData\Riot Games\RiotClientInstalls.json` (`rc_default`). On this PC it
is `C:\Riot Games\Riot Client\RiotClientServices.exe`.

## Packaging: one exe
- `build.bat` builds `RiotAccountSwitcher.exe` in this folder with PyInstaller (`--onefile
  --windowed`). It first runs `make_icon.py` to draw `icon.ico` with Pillow, and bundles
  the icon. The exe needs no Python on the target PC.
- When run from anywhere else, the exe offers to install or update itself
  (`maybe_install()`): it copies itself to `%LOCALAPPDATA%\Programs\RiotAccountSwitcher\`,
  creates Desktop and Start menu shortcuts named `Riot Account Switcher.lnk`, then launches
  the installed copy. It must launch that copy with `PYINSTALLER_RESET_ENVIRONMENT=1`,
  otherwise the child reuses the parent's temp folder and dies.
- `RiotAccountSwitcher.exe --selftest <file>` writes a check of keyring, pywinauto UIA,
  win32com and the bundled icon to `<file>`. Run it after every build.
- After changing the code: run `build.bat`, then run the new exe and choose Yes to update
  the installed copy.

## Updates via GitHub Releases
- The public repo `LuKron55/riot-account-switcher` (`GITHUB_REPO`) holds the source on
  `main`, plus the releases. This folder is a git clone of it. The exe, `build/`,
  `dist/`, the spec file and `icon.ico` are gitignored (`make_icon.py` regenerates the
  icon). `README.md` is the GitHub page. Its screenshots in `docs/` were taken with demo
  accounts, never real ones.
- The repo is public, so never commit anything personal (account names, local paths
  beyond generic `%APPDATA%`-style ones, tokens).
- On startup the exe calls `api.github.com/repos/<repo>/releases/latest`. If `tag_name`
  (`vX.Y.Z`) is newer than `APP_VERSION` and the release has an asset named exactly
  `RiotAccountSwitcher.exe`, it asks to update. The update downloads `<name>.new.exe`,
  renames the running exe to `<name>.old.exe` (Windows allows renaming a running exe),
  moves the new one into place, relaunches it and exits. The next launch deletes `.old.exe`.
  A 404 (no releases yet) counts as "no update".
- To publish: `powershell -ExecutionPolicy Bypass -File .\release.ps1 -Version 1.1.0 -Notes
  "what changed"`. It bumps `APP_VERSION`, builds, self-tests, commits and pushes, then
  runs `gh release create --target <commit>`. Versions must only go up. For code-only
  changes with no release, commit and push as normal. Users only get changes through a
  release.
- The GitHub CLI is at `C:\Program Files\GitHub CLI\gh.exe` (it may not be on PATH),
  signed in as LuKron55.
- Test updates without publishing: build a copy with a lower `APP_VERSION` (e.g. 0.9.0)
  and run it. It should offer the current release. Restore the version in the source
  afterwards. In UI Automation, tk messageboxes appear nested under the app window, not
  as top-level windows.
- Released: v1.0.0 (first), v1.1.0 (dark mode, plus `cleanup_old_exe()` now runs before
  the install prompt), v1.2.0 (tracker.gg button, and the bottom rows are packed first so a
  short window shrinks the list instead of cutting off the status bar).
- v1.3.0: the VALORANT store window (`store.py`).
- v1.3.1: tooltips, keyboard shortcuts (Ctrl+N, F2, Ctrl+Up/Down), zebra rows, an
  account summary in the status bar, and the window remembers its size/position
  (`window` in accounts.json). Also `extras.py` (not in the README or release notes, on
  purpose): typing a word with no text box focused starts a mode. `meko` = loud pink
  Comic Sans theme with floating hearts; `stef` = Romanian flag behind the window. Both draw
  on a click-through `Overlay` Toplevel glued to the main window, add an off button to the
  top bar, and switch the app to its light look while on (`App._extras_changed`). Changing
  the theme turns a mode off.
- v1.3.2: fixed the overlay hiding behind the main window in normal use (it only showed
  when the window was always-on-top, which is how 1.3.1 was tested). `Overlay` now sets the
  app as its Windows owner and `_keep_in_front()` restacks it directly in front of the app
  on every follow tick. Test the modes in a normal window and click into it. Also: right-click
  menu on accounts, status-bar details for the selected account (`show_selection()`),
  `last_used` per account (set on switch, kept on edit, shown with `time_ago()`), and a
  hint inside the empty list. `refresh()` sets `_quiet` briefly so its selection events
  don't overwrite status messages.

## VALORANT store window (`store.py`)
- "🛒 Store" (top bar) runs `App.open_store()`, which opens one `store.StoreWindow`
  (a Toplevel, not a separate process). Clicking again lifts and refreshes it. It shows
  the account signed in to the Riot Client right now. The data loads in a thread, and
  `ImageTk` photos are made on the main thread.
- Data flow in `fetch_store()`:
  - Read the lockfile at `%LOCALAPPDATA%\Riot Games\Riot Client\Config\lockfile`
    (`name:pid:port:password:proto`), then call the local API with Basic `riot:<password>`
    and a self-signed certificate (verification is off for 127.0.0.1 only).
  - Local endpoints: `/entitlements/v1/token` (accessToken, entitlements token,
    subject=puuid), `/player-account/aliases/v1/active` (Riot ID) and
    `/rso-auth/v1/authorization/id-token`.
  - Shard: PUT `riot-geo.pas.si.riotgames.com/pas/v1/product/valorant` with
    `{"id_token"}` gives `affinities.live` (latam/br use the `na` pd shard).
  - Store: POST `pd.<shard>.a.pvp.net/store/v3/storefront/<puuid>` with body `{}`. Wallet:
    GET `/store/v1/wallet/<puuid>`. Headers: Bearer access token,
    `X-Riot-Entitlements-JWT`, `X-Riot-ClientPlatform` (base64 JSON),
    `X-Riot-ClientVersion` (from valorant-api.com `/v1/version`).
  - Offers: `SkinsPanelLayout.SingleItemStoreOffers[].Rewards[0].ItemID` (a skin
    *level* uuid) and `Cost[VP]`. Night Market: `BonusStore.BonusStoreOffers[]`
    (`DiscountCosts`, `DiscountPercent`).
- `Catalog` caches valorant-api.com skins, tiers and currencies in
  `%APPDATA%\RiotAccountSwitcher\cache\skins.json`. It re-downloads after 7 days or
  when an offer's level uuid is missing. Pictures are cached in `cache\img\<uuid>.png`.
  Currency icons are white, so `tint()` darkens them in light mode.
- Tokens are never saved or logged. The store endpoints are unofficial, so Riot can
  change them.
- To test against the live client, open `StoreWindow` on a hidden root and screenshot
  it. README screenshots must replace `riot_id` and `wallet` with made-up values.
  Pillow is a runtime dependency now (requirements.txt), and the self-test checks
  `store` + `ImageTk`.

## tracker.gg button
- "📊 tracker.gg" (top bar) opens `tracker_url(account)` with `webbrowser.open`:
  `https://tracker.gg/valorant/profile/riot/<Name%23TAG>/overview`, or for accounts whose
  game is League, `https://tracker.gg/lol/profile/riot/<REGION>/<Name%23TAG>/overview`.
  The Riot ID is encoded with `urllib.parse.quote(safe="")`.
- With no `riot_id`, it asks, then opens Edit with focus on the Riot ID field
  (`edit(focus_riot_id=True)`, which returns True when saved).
  `normalize_riot_id()` accepts `Name#TAG` (name up to 16 chars, tag up to 5 with no
  spaces) or blank.
- To test without a browser or real data, patch `webbrowser.open`, `load_data`/`save_data`
  and `messagebox.askyesno`, and drive the dialog with `after()`.

## Theme (dark mode)
- `apply_theme(root, dark)`: light mode uses the native `vista` ttk theme. Dark mode
  switches to `clam`, because vista can't be recoloured, and restyles it with the `DARK`
  palette. Clam buttons get `width=-6` so the bottom button row still fits at 740px.
- `set_dark_titlebar()` uses DwmSetWindowAttribute (attribute 20, or 19 on older
  builds) and nudges the window size so the title bar repaints.
- The choice is saved as `theme` (`"dark"`/`"light"`) in accounts.json. When it's unset,
  the app follows Windows' `AppsUseLightTheme` setting. Messageboxes stay native (light).
- To check the look without touching real data, patch `load_data`/`save_data` with demo
  accounts and grab screenshots with `PIL.ImageGrab`.

## Running from source
- Python 3.12 is at `%LOCALAPPDATA%\Programs\Python\Python312` and may not be on PATH
  (`python` may be the Microsoft Store stub). Call it by full path.
- Dependencies: `requirements.txt` (`keyring`, `pywinauto`). For building, also
  `pyinstaller` and `pillow`. All are installed.
- Quick check after edits: `python -m py_compile riot_switcher.py`, then launch with
  `pythonw.exe riot_switcher.py`. `run.bat` does the same.
- A real switch can only be tested with the user's own accounts. Never enter credentials
  yourself.
