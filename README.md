# The Benefactor

A small Windows desktop app for working out cut prices per client, with saved
client profiles (VIP / Regular), history, lifetime totals and a progress graph.

## Files

| File | What it is |
|---|---|
| `launder_app.pyw` | The app window (the main program) |
| `launder.py` | Prices, profile saving and the command-line version |
| `scoring.py` | The scoreboard, tier and My cut numbers (used by the app and the Discord bot) |
| `bot/` | The Discord bot (see `bot/README.md`) |
| `make_shortcut.py` | Creates `logo.ico` and a shortcut with the logo icon |
| `build_exe.bat` | Builds the `app` folder (`app\The Benefactor.exe` plus its support files) |
| `TheBenefactor.iss` | Inno Setup script that builds `TheBenefactorSetup.exe` |

## Run it

Needs Python 3 (with tkinter, included in the standard Windows installer).

    python launder_app.pyw

## Build the .exe and installer

1. Run `python make_shortcut.py` once (it creates `logo.ico`).
2. Double-click `build_exe.bat` -> the `app` folder (run `app\The Benefactor.exe` to try it; keep the folder together, the .exe needs the files beside it).
3. Install [Inno Setup](https://jrsoftware.org/isinfo.php), right-click `TheBenefactor.iss` -> Compile -> `TheBenefactorSetup.exe` (it packs the whole `app` folder).

The build is a folder, not a single .exe, on purpose: a single .exe has to unpack itself into a temp folder (and get scanned by antivirus) on every launch, which made the app slow to open.

## Prices

Click **Edit prices** (top right) to change what Regular and VIP clients are paid per bag, and the
sale value of each bag. Changes apply to new entries; entries you already saved keep the price they
were saved with. Prices are stored in `prices.json` next to `profiles.json`, and the command-line
version uses them too. **Reset to defaults** in that window restores the built-in prices
(then click Save).

## Your data

Clients are saved in `%APPDATA%\The Benefactor\profiles.json` (prices in `prices.json` beside it), outside the
install folder, so updating or uninstalling never deletes them. Back that file up
before big updates. It is deliberately listed in `.gitignore`.

## Check for updates

The **Check for updates** button (top right of the window) looks at the newest
[GitHub Release](https://github.com/ubataz402-creator/The-Benefactor/releases) of this repository
and offers to open its download page when it is newer than the installed version.

To publish an update so the button finds it:

1. Bump `APP_VERSION` in `launder_app.pyw` and `AppVersion` in `TheBenefactor.iss`.
2. Rebuild the .exe and compile the installer.
3. On GitHub: Releases -> Draft a new release. Use a tag that is higher than the installed
   version (for example `v1.10`), write what changed, attach `TheBenefactorSetup.exe`, and publish.

Until a release exists, the button says "No newer release has been published yet".

## Updating

Change the files, bump `APP_VERSION` in `launder_app.pyw` and `AppVersion` in
`TheBenefactor.iss`, then rebuild the .exe and recompile the installer.
Publish `TheBenefactorSetup.exe` as a GitHub Release (not in the repository files).

## Phone app

`docs/` is an installable phone version (a web app, no app store). It has the Ledger, Scores, My cut and Progress pages, the timer (starts on save, cash register sound, vibrate and notification) and edit / delete for entries, with the same prices and rules as the desktop app.

- Source is `mobile/app.html`. Run `python3 tools/build_mobile.py` to rebuild `docs/` (icons, manifest, service worker and `index.html`).
- Turn on **Settings -> Pages -> Deploy from a branch -> main -> /docs** in the GitHub repo. The page is then at `https://<user>.github.io/<repo>/`.
- On the phone: open that link, then Chrome menu -> *Install app* (Android) or Share -> *Add to Home Screen* (iPhone, in Safari).
- Data stays on the phone (browser storage). **Export** in the menu saves `profiles.json`, the same file the desktop app uses, and **Import** reads one. Export now and then as a backup.
- A phone pauses web pages that are closed or locked, so the timer alert is reliable only while the app is open (the "keep the screen on" switch helps).

## Look

Version 1.11 uses a rounded, glossy "bubble" look (cards, buttons, fields, tabs). If it can't be
applied on a machine, the app quietly falls back to the plain flat look. To force the flat look,
run `python launder_app.pyw --classic` or set the environment variable `BENEFACTOR_CLASSIC=1`.

## Theme, tiles and editing clients (v1.14)

- Red Dead money theme: banknote-green palette with an engraved banknote border and gold seals.
- The History / All clients / Progress menu is now a row of tiles.
- **Edit client** (Client card) renames a client and/or switches VIP/Regular. Past entries keep the
  amounts they were saved with, unless you tick "Recalculate their past entries at the new prices".

- **Notes** (v1.15): a Notes tile keeps free-text notes for each client. They save automatically as you type, and stay with the client when you rename them.

- **Start screen** (v1.19): a welcome screen with your totals opens first. Press Enter, Space or click to continue. Untick "Show this screen when the app opens" to skip it (saved in `settings.json` beside your clients).

- **Free laundry** (v1.21): tick "Free laundry" on an entry for a 100% return (no cut taken, so My take is $0). History marks those entries FREE and counts them per client, and All clients shows a Free laundry column.

- **Scoreboard** (v1.22): a sidebar switches between the Ledger and a Scoreboard that ranks clients by how often and how much they deposit, with a podium for the top three and tiers from Bronze to Legend.
- **My Cut** (v1.28): a third sidebar tab that adds up the My take column of every entry across all clients, with a per-client breakdown and share of the total.
- **v1.30**: a Refresh button in the header reloads the saved file; click a Scoreboard column heading to rank by it (new "Biggest deposit" ranking); fixed the border being covered on the right of the Ledger page.
- **v1.31**: entry times are shown in 12-hour time with AM/PM (stored values are unchanged, so old entries convert automatically).
- **v2.0 redesign**: flat dark surfaces with hairline borders and a single brass accent, one corner radius, quiet sidebar rows instead of big tiles, sentence-case labels, figures in a monospaced face, and a thin engraved frame in place of the banknote border. Artwork is generated by `tools/gen_assets.py`.
- **v2.1**: new logo, a brass seal with a serif B and two ledger rules (`tools/gen_logo.py`). Run `make_shortcut.py` again to refresh `logo.ico`, then rebuild the exe.
- **v2.2**: cleaner, more modern layout: no frame or header card, flat sidebar, four stat cells (lifetime my take, entries, average, last entry) above the entry table, thin scrollbars.
- **v2.3**: Progress graph drawn as thin wire traces with terminals (flat between deposits, right-angle steps); Scoreboard is now four figures, a ranked bar chart and a table with a share column, instead of the podium.
- **v2.4**: an adjustable countdown timer in the sidebar (default 1 h, change it in 1 h / 5 min steps; the length is remembered). The time shows in the window title while it runs, and it beeps and flashes when it ends.
- **v2.5**: saving a new entry starts the timer from the top (tick "Start on save" in the timer box to turn that off). Editing an old entry does not start it.
- **v2.6**: the timer notifies you when it ends even if the window is closed: starting it launches a small hidden helper that waits and shows a Windows notification (plus a sound). Reopening the app picks a running timer back up. "Test alert" checks that notifications reach you. Full-screen games can hide Windows toasts (Focus Assist), so the sound is the backup.
- **v2.7**: the timer's alert sound is a cash register (embedded in the app; swap it with `tools/embed_sound.py`). The notification itself is silent so you only hear one sound.
- **v2.8**: snappier window. The timer only changes what is on screen once a second instead of four times; buttons no longer repaint when nothing about them changed; switching client no longer re-reads the file or rebuilds the other pages; the Progress graph, Scoreboard graph and My cut graph are only redrawn when you can see them; and the unused full-window background layer that slowed every resize is gone.
- **v2.9**: faster start. The packaged app is now a folder build (no unpacking on each launch, so the installer ships the `app` folder); the launch screen is drawn first and the ledger is built behind it; update-check and notification code is only loaded when used; the one-time layout self-check is skipped in the packaged app; buttons share their fonts.
- **v2.10**: **My notepad** on the Ledger, under the Bags card. A notebook just for you, not tied to any client. It saves itself a second after you stop typing (and when you close the app) into `notepad.txt` in the same folder as `profiles.json`, so it is never mixed into client data.
- **v2.11**: the scoreboard, tier and My cut calculations moved into `scoring.py` so the new Discord bot (`bot/`) uses exactly the same numbers. Nothing changes in the app; keep `scoring.py` next to `launder_app.pyw`. Adds the **Discord bot**: members of your server get view-only `/client` and `/scoreboard`; `/mycut` and `/entry` are for you alone.
- **v2.12**: the app **updates by itself when the Discord bot saves an entry**. It checks the clients file every couple of seconds, brings the new entry in, keeps what you're typing and the history row you picked, and shows "New entry for ..." in the status line (no more Refresh). The bot gets a **Laundry Worker role** that can use `/entry` and `/timer`, a pop-up **form** for `/entry`, an owner-only `/newclient`, and a **1 hour `/timer`** that pings you when it's done. See `bot/README.md`.
- **v2.13**: **tracks your workers.** Every entry saved through the Discord bot now remembers who saved it. New owner-only `/workers` shows each person's entries, bags, sale value and your take (Today, 7 days, 30 days or all time) plus the latest entries, and the History table gets a **By** column. Needs the new `launder_app.pyw` and the new `bot_core.py` / `benefactor_bot.py`.
- **Bot update (the app stays v2.13)**: **join role, role menu and approvals** for the Discord bot. New members get a role automatically, members pick roles from a menu, and roles that need your OK come to you with Approve / Deny buttons. New owner-only `/roles` commands set it up. Needs the new `bot/bot_roles.py` plus the updated `benefactor_bot.py`, `bot_core.py` and `run_bot.bat`, and the Server Members Intent turned on. See `bot/README.md`.
- **v1.32**: the app opens on the client you used last, and a "Recent" row under the client picker has quick buttons for the three most recently used clients.

- **Graphics** (v1.23): buttons, tiles, tick boxes and graph dots are now smooth anti-aliased pictures instead of jagged drawn shapes. If the pictures cannot load, the app falls back to the old drawn shapes.
