"""The Benefactor's Discord bot.

Everyone in your server can look things up (/client, /scoreboard). People with the laundry worker role can also save
entries (/entry) and run a timer (/timer). Only you can use /mycut and /newclient.
It reads and writes the same profiles.json as the desktop app, so it has to run on the PC that holds your clients.
Setup is in bot/README.md.
"""
import asyncio
import os
import sys
import time
import traceback
from typing import Optional

import discord
from discord import app_commands

import bot_core as core


class StartupProblem(Exception):
    """Something to fix before the bot can run. The message says what."""


def to_embed(card):
    embed = discord.Embed(title=card.get("title"), description=card.get("description", ""), colour=discord.Colour(core.GOLD))
    for f in card.get("fields", []):
        embed.add_field(name=f["name"], value=f["value"], inline=f.get("inline", True))
    if card.get("footer"):
        embed.set_footer(text=card["footer"])
    return embed


def role_ids(user):
    """The role IDs that come with the command itself (this needs no special Discord permission)."""
    return [r.id for r in getattr(user, "roles", [])]


class BenefactorBot(discord.Client):
    def __init__(self, cfg):
        super().__init__(intents=discord.Intents.default())     # slash commands need no special permissions
        self.cfg = cfg
        self.tree = app_commands.CommandTree(self)
        self.timer_tasks = {}
        register_commands(self)

    async def setup_hook(self):
        guild = discord.Object(id=self.cfg.guild_id)
        self.tree.copy_global_to(guild=guild)                   # commands show up in your server straight away
        try:
            await self.tree.sync(guild=guild)
        except discord.Forbidden:
            raise StartupProblem(
                "Discord wouldn't let me add the commands to your server (Missing Access).\n\n"
                "This is almost always one of these:\n"
                "  1. The bot was never added to that server, or it was added with a link that didn't have the\n"
                "     'applications.commands' scope. Make a new link (OAuth2 -> URL Generator, tick 'bot' AND\n"
                "     'applications.commands') and open it again.\n"
                f"  2. 'guild_id' in your settings ({self.cfg.guild_id}) isn't the ID of the server the bot is in.\n"
                "     Right-click the server icon -> Copy Server ID.") from None
        except discord.HTTPException as e:
            raise StartupProblem(f"Discord wouldn't take the command list ({e.status}: {e.text}). "
                                 "Check your internet connection and try again.") from None
        for t in core.load_timers(self.cfg):                    # timers that were running when the bot last stopped
            self.schedule_timer(t)

    async def on_ready(self):
        print(f"Signed in as {self.user}. Commands are live in server {self.cfg.guild_id}.")
        print("Members can use:", ", ".join(self.cfg.members_can) or "nothing")
        if self.cfg.worker_role_id:
            print("Laundry workers can use:", ", ".join(core.WORKER_COMMANDS))
        else:
            print("No laundry worker role is set yet (worker_role_id), so only you can use /entry.")
        print("Only you:", ", ".join(core.OWNER_COMMANDS))
        for g in list(self.guilds):
            await self.leave_if_stranger(g)

    async def on_guild_join(self, guild):
        await self.leave_if_stranger(guild)

    async def leave_if_stranger(self, guild):
        """The bot serves one server only, so it walks out of any other one it is added to."""
        if guild.id != self.cfg.guild_id:
            print(f"Leaving {guild.name} ({guild.id}): not the configured server.")
            await guild.leave()

    # ----- timers -----

    def schedule_timer(self, t):
        task = asyncio.get_running_loop().create_task(self.run_timer(t))
        self.timer_tasks[t["id"]] = task
        task.add_done_callback(lambda _task, tid=t["id"]: self.timer_tasks.pop(tid, None))

    def stop_timer(self, timer_id):
        task = self.timer_tasks.get(timer_id)
        if task:
            task.cancel()

    async def run_timer(self, t):
        try:
            while True:
                left = t["ends"] - time.time()
                if left <= 0:
                    break
                await asyncio.sleep(min(left, 30))              # short naps, so a PC that slept still goes off on time
            await self.wait_until_ready()
            if not core.finish_timer(self.cfg, t["id"]):
                return                                          # you cancelled it
            await self.announce(t, late=time.time() - t["ends"] > 120)
        except asyncio.CancelledError:
            raise
        except Exception:
            traceback.print_exc()

    async def announce(self, t, late):
        uid = t["user_id"]
        text = f"<@{uid}> your laundry timer is up." + (" (It finished while the bot was off.)" if late else "")
        only_them = discord.AllowedMentions(users=[discord.Object(id=uid)], roles=False, everyone=False)
        try:
            channel = self.get_channel(t["channel_id"]) or await self.fetch_channel(t["channel_id"])
            await channel.send(text, allowed_mentions=only_them)
            return
        except Exception as e:
            print(f"Couldn't post the timer alert in its channel ({e}); trying a direct message.")
        try:
            user = await self.fetch_user(uid)
            await user.send(text.replace(f"<@{uid}> ", "").capitalize())
        except Exception as e:
            print(f"Couldn't deliver the timer alert for user {uid} at all ({e}). "
                  "Give the bot Send Messages in that channel.")


class EntryForm(discord.ui.Modal):
    """The pop-up for /entry. Bag counts are typed as text; empty means 0."""

    def __init__(self, submit, name, last, free_default=False):
        super().__init__(title=f"Entry for {core.clean(name, 30)}"[:45])
        self.submit, self.name = submit, name

        def hint(k):
            return f"last time: {last[k]}" if last.get(k) else "0"
        self.big = discord.ui.TextInput(label="Big bags", placeholder=hint("big"), required=False, max_length=3)
        self.avg = discord.ui.TextInput(label="Average bags", placeholder=hint("avg"), required=False, max_length=3)
        self.small = discord.ui.TextInput(label="Small bags", placeholder=hint("small"), required=False, max_length=3)
        self.free = discord.ui.TextInput(label="Free laundry? (yes or no)", placeholder="no", required=False,
                                         max_length=5, default="yes" if free_default else None)
        for item in (self.big, self.avg, self.small, self.free):
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction):
        await self.submit(interaction, self.name, self.big.value, self.avg.value, self.small.value, self.free.value)

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        traceback.print_exception(type(error), error, error.__traceback__)
        try:
            await interaction.response.send_message("Something went wrong. The details are in the bot's window.", ephemeral=True)
        except Exception:
            pass


def register_commands(bot):
    cfg, tree = bot.cfg, bot.tree
    no_mentions = discord.AllowedMentions.none()          # a client named @everyone must never ping anyone

    async def tell(interaction, text, **kw):
        await interaction.response.send_message(text, ephemeral=True, allowed_mentions=no_mentions, **kw)

    async def gate(interaction, command):
        ok, why = core.check_access(cfg, command, interaction.user.id, interaction.guild_id, role_ids(interaction.user))
        if not ok:
            await tell(interaction, why)
        return ok

    async def off_loop(work):
        return await asyncio.get_running_loop().run_in_executor(None, work)

    async def run(interaction, command, work):
        """Do the file work off the event loop, then send the reply."""
        try:
            card = await off_loop(work)
        except core.UserError as e:
            await tell(interaction, str(e))
            return
        await interaction.response.send_message(embed=to_embed(card), ephemeral=core.is_private(cfg, command),
                                                allowed_mentions=no_mentions)

    async def names_for(interaction, command, typed):
        ok, _ = core.check_access(cfg, command, interaction.user.id, interaction.guild_id, role_ids(interaction.user))
        if not ok:
            return []
        try:
            names = core.names_matching(core.read_data(cfg.data_file), typed)
        except core.UserError:
            return []
        return [app_commands.Choice(name=n[:100], value=n[:100]) for n in names]

    async def save_entry(interaction, name, big, avg, small, free):
        """Used by both ways of entering bags (typed in the command, or the pop-up form)."""
        if not await gate(interaction, "entry"):
            return
        owner = interaction.user.id == cfg.owner_id
        who = dict(by_id=interaction.user.id, by_name=interaction.user.display_name)
        try:
            counts = (core.parse_count(big, "Big bags"), core.parse_count(avg, "Average bags"),
                      core.parse_count(small, "Small bags"), core.parse_yes_no(free))
        except core.UserError as e:
            await tell(interaction, str(e))
            return
        await run(interaction, "entry", lambda: core.add_entry(cfg, name, *counts, show_take=owner, **who))

    # ----- everyone (view only) -----

    @tree.command(name="scoreboard", description="Client ranking")
    @app_commands.describe(rank_by="What to rank by (default: total deposited)")
    @app_commands.choices(rank_by=[app_commands.Choice(name=m, value=m) for m in core.S.SCORE_METRICS])
    async def scoreboard(interaction: discord.Interaction, rank_by: app_commands.Choice[str] = None):
        if await gate(interaction, "scoreboard"):
            metric = rank_by.value if rank_by else "Total deposited"
            await run(interaction, "scoreboard", lambda: core.scoreboard_card(core.read_data(cfg.data_file), metric))

    @tree.command(name="client", description="Look up one client")
    @app_commands.describe(name="Client name")
    async def client(interaction: discord.Interaction, name: str):
        if await gate(interaction, "client"):
            await run(interaction, "client", lambda: core.client_card(core.read_data(cfg.data_file), name))

    @client.autocomplete("name")
    async def client_autocomplete(interaction: discord.Interaction, current: str):
        return await names_for(interaction, "client", current)

    # ----- the laundry worker role (and you) -----

    @tree.command(name="entry", description="Save an entry for a client. Leave the bags empty to get a form")
    @app_commands.describe(client="Client name", big="Big bags", avg="Average bags", small="Small bags",
                           free="Free laundry (100% return, no cut taken)")
    async def entry(interaction: discord.Interaction, client: str,
                    big: Optional[app_commands.Range[int, 0, 999]] = None,
                    avg: Optional[app_commands.Range[int, 0, 999]] = None,
                    small: Optional[app_commands.Range[int, 0, 999]] = None,
                    free: Optional[bool] = None):
        if not await gate(interaction, "entry"):
            return
        if big is None and avg is None and small is None:        # no bags typed: show the form
            try:
                key, last = await off_loop(lambda: core.entry_form_info(cfg, client))
            except core.UserError as e:
                await tell(interaction, str(e))
                return
            await interaction.response.send_modal(EntryForm(save_entry, key, last, free_default=bool(free)))
            return
        await save_entry(interaction, client, str(big or 0), str(avg or 0), str(small or 0), "yes" if free else "no")

    @entry.autocomplete("client")
    async def entry_autocomplete(interaction: discord.Interaction, current: str):
        return await names_for(interaction, "entry", current)

    @tree.command(name="timer", description="Start a laundry timer (1 hour by default). I ping you when it's done")
    @app_commands.describe(minutes="How long, in minutes (default 60)", action="Start (the default), check or cancel your timer")
    @app_commands.choices(action=[app_commands.Choice(name=a, value=a) for a in ("start", "check", "cancel")])
    async def timer(interaction: discord.Interaction,
                    minutes: app_commands.Range[int, 1, core.TIMER_MAX_MIN] = core.TIMER_DEFAULT_MIN,
                    action: app_commands.Choice[str] = None):
        if not await gate(interaction, "timer"):
            return
        what = action.value if action else "start"
        uid = interaction.user.id
        try:
            if what == "start":
                if interaction.channel_id is None:
                    raise core.UserError("I can't tell which channel this is.")
                t = core.start_timer(cfg, uid, interaction.channel_id, minutes)
                bot.schedule_timer(t)
                card = core.timer_started_card(t)
            elif what == "check":
                t = core.timer_of(cfg, uid)
                if t is None:
                    raise core.UserError("You don't have a timer running.")
                card = core.timer_status_card(t)
            else:
                t = core.cancel_timer(cfg, uid)
                if t is None:
                    raise core.UserError("You don't have a timer running.")
                bot.stop_timer(t["id"])
                card = {"title": "Timer cancelled", "description": "I won't ping you for it."}
        except core.UserError as e:
            await tell(interaction, str(e))
            return
        await interaction.response.send_message(embed=to_embed(card), ephemeral=(what != "start"),
                                                allowed_mentions=no_mentions)

    # ----- only you -----

    @tree.command(name="mycut", description="My cut across all clients (owner only)")
    async def mycut(interaction: discord.Interaction):
        if await gate(interaction, "mycut"):
            await run(interaction, "mycut", lambda: core.mycut_card(core.read_data(cfg.data_file)))

    @tree.command(name="workers", description="Who saved how much through the bot (owner only)")
    @app_commands.describe(period="Which entries to count (default: last 7 days)")
    @app_commands.choices(period=[app_commands.Choice(name=label, value=key) for key, label in core.PERIODS.items()])
    async def workers(interaction: discord.Interaction, period: app_commands.Choice[str] = None):
        if await gate(interaction, "workers"):
            key = period.value if period else "week"
            await run(interaction, "workers", lambda: core.workers_card(cfg, core.read_data(cfg.data_file), key))

    @tree.command(name="newclient", description="Add a new client (owner only)")
    @app_commands.describe(name="Client name (up to 40 characters)", client_type="VIP or Regular")
    @app_commands.rename(client_type="type")
    @app_commands.choices(client_type=[app_commands.Choice(name="VIP", value="vip"),
                                       app_commands.Choice(name="Regular", value="regular")])
    async def newclient(interaction: discord.Interaction, name: app_commands.Range[str, 1, 40],
                        client_type: app_commands.Choice[str]):
        if await gate(interaction, "newclient"):
            by = f"{interaction.user.display_name} ({interaction.user.id})"
            await run(interaction, "newclient", lambda: core.add_client(cfg, name, client_type.value, by=by))

    @tree.error
    async def on_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
        traceback.print_exception(type(error), error, error.__traceback__)      # details stay in this window
        msg = "Something went wrong. The details are in the bot's window."
        try:
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
        except Exception:
            pass


def main():
    path = os.environ.get("BENEFACTOR_BOT_CONFIG") or core.default_config_path()
    if not os.path.exists(path):
        core.write_template(path)
        print(f"I made a settings file for you here:\n\n  {path}\n\nOpen it, fill it in (see bot/README.md), then start me again.")
        return 1
    try:
        cfg = core.load_config(path)
    except core.ConfigError as e:
        print(f"Settings problem: {e}\n\nSettings file: {path}")
        return 1
    try:
        BenefactorBot(cfg).run(cfg.token)
    except discord.LoginFailure:
        print("Discord rejected the bot token. Open the developer portal -> your application -> Bot -> Reset Token, "
              f"copy the new one into the \"token\" line of:\n\n  {path}")
        return 1
    except StartupProblem as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
