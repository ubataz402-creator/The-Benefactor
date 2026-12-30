"""The Benefactor's Discord bot.

Members of your server can look things up (/client, /scoreboard). Only you can use /mycut and /entry.
It reads and writes the same profiles.json as the desktop app, so it has to run on the PC that holds your clients.
Setup is in bot/README.md.
"""
import asyncio
import os
import sys
import traceback

import discord
from discord import app_commands

import bot_core as core


def to_embed(card):
    embed = discord.Embed(title=card.get("title"), description=card.get("description", ""), colour=discord.Colour(core.GOLD))
    for f in card.get("fields", []):
        embed.add_field(name=f["name"], value=f["value"], inline=f.get("inline", True))
    if card.get("footer"):
        embed.set_footer(text=card["footer"])
    return embed


class BenefactorBot(discord.Client):
    def __init__(self, cfg):
        super().__init__(intents=discord.Intents.default())     # slash commands need no special permissions
        self.cfg = cfg
        self.tree = app_commands.CommandTree(self)
        register_commands(self)

    async def setup_hook(self):
        guild = discord.Object(id=self.cfg.guild_id)
        self.tree.copy_global_to(guild=guild)                   # commands show up in your server straight away
        await self.tree.sync(guild=guild)

    async def on_ready(self):
        print(f"Signed in as {self.user}. Commands are live in server {self.cfg.guild_id}.")
        print("Members can use:", ", ".join(self.cfg.members_can) or "nothing", "| only you: " + ", ".join(core.OWNER_COMMANDS))
        for g in list(self.guilds):
            await self.leave_if_stranger(g)

    async def on_guild_join(self, guild):
        await self.leave_if_stranger(guild)

    async def leave_if_stranger(self, guild):
        """The bot serves one server only, so it walks out of any other one it is added to."""
        if guild.id != self.cfg.guild_id:
            print(f"Leaving {guild.name} ({guild.id}): not the configured server.")
            await guild.leave()


def register_commands(bot):
    cfg, tree = bot.cfg, bot.tree
    no_mentions = discord.AllowedMentions.none()          # a client named @everyone must never ping anyone

    async def gate(interaction, command):
        ok, why = core.check_access(cfg, command, interaction.user.id, interaction.guild_id)
        if not ok:
            await interaction.response.send_message(why, ephemeral=True, allowed_mentions=no_mentions)
        return ok

    async def run(interaction, command, work):
        """Do the file work off the event loop, then send the reply."""
        try:
            card = await asyncio.get_running_loop().run_in_executor(None, work)
        except core.UserError as e:
            await interaction.response.send_message(str(e), ephemeral=True, allowed_mentions=no_mentions)
            return
        await interaction.response.send_message(embed=to_embed(card), ephemeral=core.is_private(cfg, command),
                                                allowed_mentions=no_mentions)

    async def names_for(interaction, command, typed):
        ok, _ = core.check_access(cfg, command, interaction.user.id, interaction.guild_id)
        if not ok:
            return []
        try:
            names = core.names_matching(core.read_data(cfg.data_file), typed)
        except core.UserError:
            return []
        return [app_commands.Choice(name=n[:100], value=n[:100]) for n in names]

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

    # ----- only you -----

    @tree.command(name="mycut", description="My cut across all clients (owner only)")
    async def mycut(interaction: discord.Interaction):
        if await gate(interaction, "mycut"):
            await run(interaction, "mycut", lambda: core.mycut_card(core.read_data(cfg.data_file)))

    @tree.command(name="entry", description="Save an entry for a client (owner only)")
    @app_commands.describe(client="Client name", big="Big bags", avg="Average bags", small="Small bags",
                           free="Free laundry (100% return, no cut taken)")
    async def entry(interaction: discord.Interaction, client: str, big: app_commands.Range[int, 0, 999] = 0,
                    avg: app_commands.Range[int, 0, 999] = 0, small: app_commands.Range[int, 0, 999] = 0,
                    free: bool = False):
        if await gate(interaction, "entry"):
            await run(interaction, "entry", lambda: core.add_entry(cfg, client, big, avg, small, free))

    @entry.autocomplete("client")
    async def entry_autocomplete(interaction: discord.Interaction, current: str):
        return await names_for(interaction, "entry", current)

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
    BenefactorBot(cfg).run(cfg.token)
    return 0


if __name__ == "__main__":
    sys.exit(main())
