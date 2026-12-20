<p align="center">
  <img src="docs/icon.png" width="96" alt="">
</p>

<h1 align="center">Riot Account Switcher</h1>

<p align="center">
  Switch between your VALORANT and League of Legends accounts in one click,<br>
  with no retyping passwords and no logging out and back in.
</p>

<p align="center">
  <a href="https://github.com/LuKron55/riot-account-switcher/releases/latest"><img src="https://img.shields.io/github/v/release/LuKron55/riot-account-switcher?label=download&color=d63238" alt="Download"></a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-blue" alt="Windows 10 | 11">
  <a href="https://github.com/LuKron55/riot-account-switcher/releases"><img src="https://img.shields.io/github/downloads/LuKron55/riot-account-switcher/total?color=555" alt="Downloads"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT license"></a>
</p>

<p align="center">
  <img src="docs/dark.png" width="740" alt="Riot Account Switcher in dark mode">
</p>

## Features

- **One-click switching.** Double-click an account and the Riot Client restarts already signed in to it.
- **Sign in once per account.** The app saves each account's "Stay signed in" session and swaps it in when you switch.
- **Launch straight into a game.** Give each account a default game (VALORANT, League, or just the client).
- **Optional auto-login.** Save a password and the app types it for you if Riot ever asks you to sign in again.
- **VALORANT store checker.** See today's skins, the Night Market and your wallet in a clean window.
- **tracker.gg stats in one click.** Add an account's Riot ID and open its VALORANT or League profile on tracker.gg.
- **Dark and light mode.** It follows your Windows setting, or you can pick one yourself.
- **Automatic updates.** The app tells you when a new version is out and updates itself in one click.
- **No install needed.** It's a single `.exe` that installs itself if you want it to.

## Download and install

1. Download **`RiotAccountSwitcher.exe`** from the [latest release](https://github.com/LuKron55/riot-account-switcher/releases/latest).
2. Run it. It asks whether to install:
   - **Yes:** it installs to your user folder and adds Desktop and Start menu shortcuts.
   - **No:** it runs once from wherever you saved it.

> [!NOTE]
> Windows may show **"Windows protected your PC"** because the app isn't code-signed.
> Click **More info**, then **Run anyway**. Some antivirus programs also flag apps
> packaged with PyInstaller by mistake. The full source is in this repo if you want to
> check it or build the app yourself.

You need the **Riot Client** installed. The app finds it automatically. If you installed it
somewhere unusual, use **Client path…** to point to `RiotClientServices.exe`.

## How to use it

1. Click **Add** and enter a nickname, your Riot username and a default game.
   The password and Riot ID are optional (see [Security](#security-and-privacy) and
   [tracker.gg stats](#trackergg-stats-optional)).

   <img src="docs/add-account.png" width="340" alt="Add account dialog">

2. Double-click the account. The first time, sign in to the Riot Client and **tick
   "Stay signed in"**. If you saved a password, the app types it for you.
3. Once you're in, the **Session** column shows **Saved**. Do this once for each account.
4. From then on, double-click any account to switch to it instantly.

The **●** marks the account that's signed in right now. **Forget session** makes an account
sign in again next time. **↑ / ↓** change the order of the list.

Click an account to see its details in the status bar, including when you last used it.
Right-click an account for a quick menu (switch, edit, tracker.gg, copy Riot ID, forget session,
remove). Hover over any button for a hint. Keyboard shortcuts: **Enter** switches, **Ctrl+N**
adds, **F2** edits, **Delete** removes, and **Ctrl+↑ / Ctrl+↓** move the selected account. The
window remembers its size and position.

### VALORANT store

Click **🛒 Store** to see the daily store of the account that's **signed in to the Riot
Client right now**: today's four skins with prices and rarity, the Night Market with its
discounts when it's on, how long until each one refreshes, and your VP, Radianite and
Kingdom Credits. Press **Refresh** (or F5) after switching accounts to see the new account's store.

<p align="center">
  <img src="docs/store.png" width="740" alt="VALORANT store window">
</p>

- The Riot Client has to be running and signed in. Switching to an account in the app does both.
- An account that has never played VALORANT has no store yet.
- The store comes from the same servers the game uses, which aren't an official public
  API. If Riot changes them, the store window may stop working until the app is updated.

### tracker.gg stats (optional)

Select an account and click **📊 tracker.gg** to open its stats page in your browser.

- The first time, the app asks for the account's **Riot ID**, the in-game name shown as
  `Name#TAG`. You can also add it any time with **Edit**.
- Accounts whose default game is **League of Legends** open their League profile. Pick
  the account's **League region** (NA, EUW, …) in the same window. All other accounts
  open their VALORANT profile.
- If tracker.gg says the profile is private, sign in once on
  [tracker.gg](https://tracker.gg/valorant) with that Riot account to make it public.

<details>
<summary><b>What happens when you switch?</b></summary>

1. The Riot Client and any running VALORANT or League game are closed.
2. The current account's session (the Riot Client's `Data` folder) is saved to its profile.
3. The chosen account's saved session is copied back into place.
4. The Riot Client starts, already signed in, and opens the account's default game.

If Riot has expired a saved session, the app notices the login screen. It signs in with your
saved password, or waits for you to do it, and saves the new session.

</details>

<p align="center">
  <img src="docs/light.png" width="740" alt="Riot Account Switcher in light mode">
</p>

## Security and privacy

- **Passwords are optional.** If you save one, it goes in **Windows Credential Manager**,
  encrypted to your Windows account. It is never written to a file.
- **Sessions and your account list** stay on your PC, in `%APPDATA%\RiotAccountSwitcher`.
- **Your data stays private.** The app only goes online to check this repo for updates
  and, when you open the store, to fetch it:
  - **Riot's own servers** provide the store and wallet. They're reached with the Riot
    Client's login, which the app borrows while the store loads and never saves.
  - **[valorant-api.com](https://valorant-api.com)** provides skin names and pictures,
    which are cached on your PC.
  - **The tracker.gg button** just opens a link in your browser.
- **Captchas and 2FA codes** are never automated. If Riot asks for one, you enter it yourself.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| A switch shows the login screen again | The saved session expired. Sign in once and it's saved again. Make sure **Stay signed in** is ticked. |
| "Couldn't find the Riot Client login screen" | The Riot Client may be updating. Wait for it to finish, then switch again. |
| Session column says "Sign in once" after logging in | "Stay signed in" wasn't ticked, so Riot didn't save a session. Switch again and tick it. |
| "Couldn't find RiotClientServices.exe" | Use **Client path…** and select it, usually in `C:\Riot Games\Riot Client\`. |
| Store says "The Riot Client isn't running/signed in" | Switch to an account (or open the Riot Client and sign in), then press **Refresh**. |
| tracker.gg shows the wrong player or no profile | Check the Riot ID with **Edit**, including the part after `#`. For League, check the region too. |

## Uninstall

Delete `%LOCALAPPDATA%\Programs\RiotAccountSwitcher` and the two shortcuts. To remove your
saved accounts too, delete `%APPDATA%\RiotAccountSwitcher`, and remove the
`RiotAccountSwitcher` entries from Windows Credential Manager.

## Building from source

You need Python 3.12 on Windows.

```powershell
git clone https://github.com/LuKron55/riot-account-switcher
cd riot-account-switcher
pip install -r requirements.txt
python riot_switcher.py      # run from source
.\build.bat                  # build RiotAccountSwitcher.exe (PyInstaller)
```

| File | What it is |
| --- | --- |
| `riot_switcher.py` | The main app (tkinter UI, session swapping, auto-login, updater) |
| `store.py` | The VALORANT store window |
| `build.bat` | Builds the single-file exe with PyInstaller |
| `make_icon.py` | Draws the app icon |
| `release.ps1` | Builds, tests and publishes a new GitHub release |

## License

[MIT](LICENSE). You're free to use, change and share this code. Keep the license notice
in any copies.

## Disclaimer

This is a fan-made tool. It is not affiliated with, endorsed or sponsored by Riot Games.
VALORANT, League of Legends and Riot Games are trademarks of Riot Games, Inc. The app only
manages the Riot Client's own sign-in files on your PC and doesn't touch the games
themselves. Use it at your own risk.
