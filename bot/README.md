# The Benefactor Discord bot

A bot for your Discord server that reads the same `profiles.json` as the desktop app.

| Command | Who can use it | What it does |
|---|---|---|
| `/scoreboard` | Everyone in your server | The client ranking (pick what to rank by) |
| `/client name` | Everyone in your server | One client: deposits, totals, tier, rank, recent deposits |
| `/mycut` | Only you | Your take across all clients (only you see the reply) |
| `/entry client big avg small free` | Only you | Saves an entry, same prices and rules as the app (only you see the reply) |

**What other members can and can't see.** They get view-only commands. They see what each client has
deposited (the VIP / Regular price). They never see your take, the sale prices or your notes, and they cannot
save, change or delete anything. `/mycut` and `/entry` are refused for anyone but you, and no setting can
change that. The bot also ignores direct messages and any server except yours, and it leaves any other server
it is added to.

## Set it up (about 10 minutes)

1. Go to <https://discord.com/developers/applications>, press **New Application** and name it.
2. Open **Bot** in the left menu. Press **Reset Token** and copy it (it is only shown once). Turn **Public Bot** off,
   so nobody else can add it. Leave the "Privileged Gateway Intents" switches off, it needs none.
3. Open **OAuth2 -> URL Generator**. Tick the scopes `bot` and `applications.commands`. Under bot permissions tick
   *View Channels*, *Send Messages* and *Embed Links*. Open the link it makes and add the bot to your server.
4. In Discord turn on **User Settings -> Advanced -> Developer Mode**. Right-click your **server icon** -> *Copy Server ID*,
   and right-click **your own name** -> *Copy User ID*.
5. Double-click `bot/run_bot.bat`. The first time it installs `discord.py` and makes a settings file at
   `%APPDATA%\The Benefactor\bot_config.json`, then stops. Open that file and fill it in:

       {
         "token": "the token from step 2",
         "owner_id": your user ID from step 4,
         "guild_id": your server ID from step 4,
         "members_can": ["client", "scoreboard"],
         "public_replies": true
       }

6. Run `bot/run_bot.bat` again. When it says it is signed in, type `/` in your server and the commands appear.

Settings: `members_can` is which view commands members get (remove one to turn it off, or use `[]` for none).
`public_replies: false` makes member replies private to whoever asked. The settings file lives outside the code
folder on purpose, so the token can never be uploaded to GitHub. Never paste the token anywhere else. If it leaks,
press Reset Token in the developer portal and put the new one in the file.

## Good to know

- The bot has to be **running on the PC that holds your clients** (keep its window open). When the PC is off, the commands don't answer.
- An entry saved by `/entry` shows in the desktop app after you press **Refresh** (or on its next save). It does not start the app's timer.
- If the bot and the app save at the exact same moment, one of them may report an error; just try again.
- If `/` shows no commands, check the invite included `applications.commands`, then restart Discord.
- If a reply doesn't show up, check the bot has *View Channels*, *Send Messages* and *Embed Links* in that channel.
