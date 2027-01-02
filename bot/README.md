# The Benefactor Discord bot

A bot for your Discord server that reads and writes the same `profiles.json` as the desktop app.

| Command | Who can use it | What it does |
|---|---|---|
| `/scoreboard` | Everyone in your server | The client ranking (pick what to rank by) |
| `/client name` | Everyone in your server | One client: deposits, totals, tier, rank, recent deposits |
| `/entry client` | Laundry workers and you | Saves bags for a client. Leave the bags empty and a form pops up (see below) |
| `/timer` | Laundry workers and you | Starts a 1 hour timer and pings you here when it's done |
| `/newclient name type` | Only you | Adds a client (VIP or Regular) |
| `/workers` | Only you | Who saved how much through the bot, and the latest entries (private reply) |
| `/mycut` | Only you | Your take across all clients (only you see the reply) |
| `/roles ...` | Only you | Sets up the join role, the role menu and where approval requests go (see "Roles" below) |

**Who can see and do what.** Plain members get view-only commands: they see what each client has deposited
(the VIP / Regular price), never your take, the sale prices or your notes. Laundry workers (anyone with the
role you pick in step 4) can also save entries and run timers, but their replies never show your take or the
sale value either, and they can't edit or delete anything, add clients, or open `/mycut` or `/workers`. Only you can do
those. The bot ignores direct messages and any server except yours, and it leaves any other server it's added to.

## Entering bags

Two ways, same result:

1. **The form.** Type `/entry` and pick the client (it suggests names as you type). Press Enter and a form pops up
   with Big bags, Average bags, Small bags and Free laundry. Boxes show the client's last counts as a hint. Leave a
   box empty for 0, type `yes` for free laundry, then Submit.
2. **All in the command.** `/entry client:Lotus big:3 small:2`. Add `free:True` for free laundry.

The entry is saved with the same prices and rules as the app. The desktop app (v2.12 or newer) picks it up by
itself within a couple of seconds and shows "New entry for Lotus" in its status line, no Refresh needed.
Every entry is also written, with who entered it, to `bot_entries.log` next to your clients, so you can check it.
A mistake can be fixed in the app (Edit or Delete entry). A client that isn't in the list has to be added first
with `/newclient`.

## Tracking your workers

Every entry saved through the bot remembers **who saved it** (their server name and Discord ID), stored on the
entry in `profiles.json`. Two places show it:

- **`/workers`** (only you, private reply) adds it up per person: entries, bags, sale value and your take, plus the
  5 latest entries. Pick a `period`: Today, Last 7 days (the default), Last 30 days or All time. It also names the
  Laundry Worker role, so if you see the role's name there you know the `worker_role_id` is right.
- **The app's History table** has a **By** column with the worker's name (blank for entries you typed in the app).
  It keeps the name if you edit the entry.

Only entries saved through the bot from now on are counted. Entries typed in the app, and anything saved before this
update, have no name on them. If someone changes their server nickname, their newest name is used.

## The timer

`/timer` starts a 1 hour timer for you. When it ends, the bot posts a message in the same channel that pings
only you. Options: `minutes` (1 to 720) to change the length, and `action` to `check` or `cancel` your timer.
Everybody has one timer at a time. Timers are saved, so they keep going if the bot is restarted (if the bot was
off when one ended, it tells you so). This is a Discord timer; it doesn't start the app's own timer.

## Roles: a join role, a role menu and your approval

- **Join role.** Everyone who joins your server gets the role you pick, automatically.
- **Role menu.** A message with a drop-down list. Members tick the roles they want.
  - A role set to **needs approval** (the default) is sent to you with **Approve** and **Deny** buttons. Nothing is
    given until you press Approve. The member gets a direct message with your answer (if their messages are closed,
    the role is still given or refused, they just aren't told).
  - A role set to **instant** is given straight away.
- Only you can set any of this up, with the `/roles` commands below. Only you can press Approve or Deny.

**Set it up once:**

1. Developer portal -> your application -> **Bot** -> **Privileged Gateway Intents** -> turn on **Server Members
   Intent** (it is how the bot notices new members). Without it the bot still starts and prints a heads-up, but the
   join role can't work. The menu and approvals don't need it.
2. Give the bot the **Manage Roles** permission (Server Settings -> Roles -> the bot's role, or invite it again with
   it ticked). Then **drag the bot's role above every role it should hand out**: Discord only lets a bot give roles
   that sit below its own.
3. `/roles join role:@Member` picks the role new members get. Leave `role` out to turn it off.
4. `/roles add role:@Event Pings approval:False` puts a role on the menu that is given at once.
   `/roles add role:@Laundry Worker` puts one on that needs your approval (`approval` defaults to True).
   `description` is optional text shown under the role in the menu. Up to 25 roles. `/roles remove` takes one off.
5. `/roles approvals channel:#role-requests` picks where requests appear: a channel only you can see. Leave `channel`
   out and they come to your direct messages instead.
6. `/roles post channel:#get-roles` posts the menu. After you change the menu, run `/roles post` again and it
   updates the same message (in a different channel it moves it and takes the old one down).

`/roles list` shows the whole setup and points out anything that's wrong (a missing permission, a role that's too
high, the Members intent being off). The menu and the Approve / Deny buttons keep working after the bot is restarted.

**What the bot will never hand out:** @everyone, roles made by bots or integrations, roles above its own, and any role
that has Administrator, Manage Server, Manage Roles, Manage Channels, Manage Webhooks, Manage Expressions, Kick,
Ban, Timeout, Manage Messages, Manage Threads, Manage Nicknames, Mention @everyone or View Audit Log. The rule is
checked again at the moment you press Approve, so a role that became risky after the request was made is refused.
The laundry worker role can't be the join role and always needs your approval, even if the file says otherwise.
You get a role you pick yourself straight away (you don't approve yourself).

**Limits:** a person can have 5 requests waiting at a time, 100 wait in all, and a request nobody answers is dropped
after 30 days. Picking a role on the menu never takes one away, remove roles in Discord as usual. If the bot was
switched off while people joined, it gives them the join role when it starts again (people who joined in the last
30 days, up to 50 per start). The join role only applies to people who join while the bot is on or who it catches up
on; it doesn't change your existing members.

## Set it up (about 10 minutes)

1. Go to <https://discord.com/developers/applications>, press **New Application** and name it.
2. Open **Bot** in the left menu. Press **Reset Token** and copy it (it is only shown once). Turn **Public Bot** off,
   so nobody else can add it. Leave the "Privileged Gateway Intents" switches off for now (only the join role needs one, see "Roles").
3. Open **OAuth2 -> URL Generator**. Tick the scopes `bot` and `applications.commands`. Under bot permissions tick
   *View Channels*, *Send Messages*, *Embed Links* and (for the role menu) *Manage Roles*. Open the link it makes and add the bot to your server.
4. In Discord turn on **User Settings -> Advanced -> Developer Mode**. Then copy three numbers:
   - right-click your **server icon** -> *Copy Server ID*
   - right-click **your own name** -> *Copy User ID*
   - **Server Settings -> Roles**: make a role (for example *Laundry Worker*), right-click it -> *Copy Role ID*,
     then give that role to your crew. (Never use *@everyone*, that would give everybody the worker commands.)
5. Double-click `bot/run_bot.bat`. The first time it installs `discord.py` and makes a settings file at
   `%APPDATA%\The Benefactor\bot_config.json`, then stops. Open that file and fill it in:

       {
         "token": "the token from step 2",
         "owner_id": your user ID from step 4,
         "guild_id": your server ID from step 4,
         "worker_role_id": your role ID from step 4,
         "members_can": ["client", "scoreboard"],
         "public_replies": true
       }

6. Run `bot/run_bot.bat` again. When it says it is signed in, type `/` in your server and the commands appear.

Settings: `worker_role_id` is the laundry worker role (`0` or leave it out for none, then only you can use
`/entry`). `members_can` is what plain members get: any of `client`, `scoreboard`, `timer` (remove one to turn it
off, or use `[]` for none). Laundry workers always get every command except yours. `public_replies: false` makes
member replies private to whoever asked. The settings file lives outside the code folder on purpose, so the token
can never be uploaded to GitHub. Never paste the token anywhere else. If it leaks, press Reset Token in the
developer portal and put the new one in the file.

## Good to know

- The bot has to be **running on the PC that holds your clients** (keep its window open). When the PC is off, the commands don't answer.
- After updating the bot files, close the bot window and start `run_bot.bat` again. If a new command doesn't show up, restart Discord.
- If the bot and the app save at the exact same moment, the bot waits a moment and retries by itself.
- Next to `profiles.json` the bot keeps `bot_config.json` (your token, keep it private), `bot_timers.json` (running timers), `bot_entries.log` (who entered what, and every role it gave or refused), `bot_roles.json` (the join role and the menu) and `bot_role_requests.json` (requests waiting for you).
- The bot files are now `benefactor_bot.py`, `bot_core.py`, `bot_roles.py` and `run_bot.bat`. Copy all of them when you update.
- The bot files need `launder.py` and `scoring.py` from the app. Keep the `bot` folder inside the main project folder, or copy those two files into the folder with the bot files.
- If it stops at start-up with "Missing Access", the invite didn't include `applications.commands` (redo step 3), or `guild_id` isn't your server's ID.
- If a worker gets "That command is for the laundry worker role": check `worker_role_id` in the settings (run `/workers` and look for the role's name), that they really have that role, and that you restarted the bot after changing the file.
- If `/` shows no commands, check the invite included `applications.commands`, then restart Discord.
- If a reply or a timer ping doesn't show up, check the bot has *View Channels*, *Send Messages* and *Embed Links* in that channel. (If it can't post, it tries a direct message.)
