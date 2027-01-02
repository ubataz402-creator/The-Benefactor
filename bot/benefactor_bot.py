"""The Benefactor's Discord bot.

Everyone in your server can look things up (/client, /scoreboard). People with the laundry worker role can also save
entries (/entry) and run a timer (/timer). Only you can use /mycut, /newclient, /workers and /roles.
The bot can also give new members a role, post a menu where members pick roles, and send you the requests for
roles you want to approve yourself (Approve / Deny buttons).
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
import bot_roles as broles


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
    def __init__(self, cfg, members_intent=True):
        intents = discord.Intents.default()                     # slash commands need no special permissions
        intents.members = members_intent                        # only to see new members join (needs a switch in the developer portal)
        super().__init__(intents=intents)
        self.cfg = cfg
        self.tree = app_commands.CommandTree(self)
        self.timer_tasks = {}
        self.deciding = set()                                   # approval messages being handled right now
        self.roles_started = False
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
        self.add_view(ApprovalView(self))                       # Approve / Deny buttons on old requests keep working
        menu = broles.load_roles(self.cfg)["menu"]
        if menu:
            self.add_view(RoleMenu(self, menu))                 # and so does a role menu posted before a restart

    async def on_ready(self):
        print(f"Signed in as {self.user}. Commands are live in server {self.cfg.guild_id}.")
        print("Members can use:", ", ".join(self.cfg.members_can) or "nothing")
        if self.cfg.worker_role_id:
            print("Laundry workers can use:", ", ".join(core.WORKER_COMMANDS))
        else:
            print("No laundry worker role is set yet (worker_role_id), so only you can use /entry.")
        print("Only you:", ", ".join(core.OWNER_COMMANDS))
        state = broles.load_roles(self.cfg)
        print(f"Join role: {'on' if state['join_role_id'] else 'off'}"
              f"{'' if self.intents.members else ' (but the Server Members intent is off, so it cannot work yet)'}. "
              f"Role menu: {len(state['menu'])} role(s). Requests waiting for you: {len(broles.load_requests(self.cfg))}.")
        for g in list(self.guilds):
            await self.leave_if_stranger(g)
        if not self.roles_started:                              # (on_ready can fire again after a reconnect)
            self.roles_started = True
            await self.catch_up()
            asyncio.get_running_loop().create_task(self.heartbeat())

    async def on_guild_join(self, guild):
        await self.leave_if_stranger(guild)

    async def leave_if_stranger(self, guild):
        """The bot serves one server only, so it walks out of any other one it is added to."""
        if guild.id != self.cfg.guild_id:
            print(f"Leaving {guild.name} ({guild.id}): not the configured server.")
            await guild.leave()

    # ----- roles: the join role, the role menu and your approvals -----

    def bot_top(self, guild):
        me = guild.me if guild else None
        return me.top_role.position if me is not None else None

    async def give_role(self, member, role, why):
        """Give a role. Returns None when it worked, or a short reason when it didn't (details go to this window)."""
        try:
            await member.add_roles(role, reason=f"The Benefactor: {why}")
        except discord.Forbidden:
            print(f"Couldn't give {role.name} to {member}: Discord says I'm not allowed. I need the Manage Roles permission, "
                  f"and my role has to be above {role.name} in Server Settings -> Roles.")
            return "I'm not allowed to give that role yet. The owner needs to fix my permissions."
        except discord.HTTPException as e:
            print(f"Couldn't give {role.name} to {member}: Discord said {e.status} {e.text}")
            return "Discord wouldn't let me do that just now."
        core.log_line(self.cfg, f"ROLE GIVEN | {core.clean(member.display_name, 40)} ({member.id}) | {core.clean(role.name, 40)} | {why}")
        return None

    async def give_join_role(self, member):
        rid = broles.load_roles(self.cfg)["join_role_id"]
        if not rid:
            return False
        guild = member.guild
        role = guild.get_role(rid)
        problem = broles.role_problem(role, guild.id, self.bot_top(guild), self.cfg.worker_role_id, join=True)
        if problem:
            print(f"Join role not given to {member}: {problem}")
            return False
        return await self.give_role(member, role, "join role") is None

    async def on_member_join(self, member):
        if member.guild.id == self.cfg.guild_id and not member.bot:
            await self.give_join_role(member)

    async def catch_up(self):
        """People who joined while the bot was off still get the join role (it remembers when it was last running)."""
        state = broles.load_roles(self.cfg)
        guild = self.get_guild(self.cfg.guild_id)
        if not (state["join_role_id"] and guild and self.intents.members):
            return
        late = broles.joined_while_off(guild.members, state["last_seen"], time.time(), state["join_role_id"])
        given = 0
        for m in late[:50]:
            given += 1 if await self.give_join_role(m) else 0
            await asyncio.sleep(0.5)                            # gently, so Discord never slows us down
        if late:
            print(f"Gave the join role to {given} of {len(late)} member(s) who joined while I was off.")

    async def heartbeat(self):
        while True:
            try:
                broles.touch_seen(self.cfg)
            except Exception:
                traceback.print_exc()
            await asyncio.sleep(60)

    async def handle_picks(self, interaction, picked):
        """Someone chose roles in the menu: hand out the instant ones, send the others to the owner."""
        cfg, member, guild = self.cfg, interaction.user, interaction.guild
        if guild is None or guild.id != cfg.guild_id or getattr(member, "bot", False):
            await interaction.response.send_message("This menu only works inside the server.", ephemeral=True)
            return
        state = broles.load_roles(cfg)
        live = {m["role_id"]: guild.get_role(m["role_id"]) for m in state["menu"]}
        plan = broles.plan_picks(cfg, state, picked, set(role_ids(member)), live, guild.id, self.bot_top(guild),
                                 is_owner=member.id == cfg.owner_id)
        await interaction.response.defer(ephemeral=True)
        lines = []
        for rid, action, note in plan:
            role = live.get(rid)
            name = role.mention if role else f"<@&{rid}>"
            if action == "give":
                problem = await self.give_role(member, role, "role menu")
                lines.append(f"{name}: {problem or 'Given.'}")
            elif action == "ask":
                try:
                    req = broles.add_request(cfg, member.id, rid)
                except core.UserError as e:
                    lines.append(f"{name}: {e}")
                    continue
                sent = await self.send_request(guild, member, role, req)
                lines.append(f"{name}: " + ("Sent to the owner. You'll get it as soon as they approve."
                                           if sent else "I couldn't reach the owner just now. Try again later."))
            else:
                lines.append(f"{name}: {note}")
        await interaction.followup.send("\n".join(lines) or "Nothing picked.", ephemeral=True,
                                        allowed_mentions=discord.AllowedMentions.none())

    async def send_request(self, guild, member, role, req):
        """Post the request, with Approve / Deny buttons, where you said (or in your direct messages)."""
        cfg = self.cfg
        embed = to_embed(broles.request_card(req, member.display_name, role.name))
        try:
            channel_id = broles.load_roles(cfg)["approvals_channel_id"]
            if channel_id:
                dest = guild.get_channel(channel_id) or await self.fetch_channel(channel_id)
            else:
                dest = await self.fetch_user(cfg.owner_id)
            msg = await dest.send(embed=embed, view=ApprovalView(self), allowed_mentions=discord.AllowedMentions.none())
        except (discord.Forbidden, discord.NotFound, discord.HTTPException) as e:
            print(f"Couldn't send {member}'s role request to you ({e}). Check /roles approvals, and that I can post there "
                  "(or that you allow direct messages from this server).")
            broles.drop_request(cfg, req["id"])
            return False
        broles.attach_message(cfg, req["id"], msg.channel.id, msg.id)
        return True

    async def decide(self, interaction, approve):
        """You pressed Approve or Deny on a request."""
        cfg = self.cfg
        if interaction.user.id != cfg.owner_id:
            await interaction.response.send_message("Only the owner can answer role requests.", ephemeral=True)
            return
        mid = interaction.message.id
        req = broles.request_for_message(cfg, mid)
        if req is None or mid in self.deciding:
            await interaction.response.send_message("That request was already answered.", ephemeral=True)
            return
        self.deciding.add(mid)
        try:
            await interaction.response.defer()
            guild = self.get_guild(cfg.guild_id)
            role = guild.get_role(req["role_id"]) if guild else None
            member = None
            if approve:
                problem = broles.role_problem(role, cfg.guild_id, self.bot_top(guild), cfg.worker_role_id)
                if problem is None:
                    try:
                        member = guild.get_member(req["user_id"]) or await guild.fetch_member(req["user_id"])
                    except discord.NotFound:
                        problem = "They have left the server."
                if problem is None:
                    problem = await self.give_role(member, role, "approved by the owner")
                if problem:
                    await interaction.followup.send(f"Not done: {problem} The request is still waiting. Fix it and press Approve again, or press Deny.", ephemeral=True)
                    return
            broles.drop_request(cfg, req["id"])
            role_name = role.name if role else "deleted role"
            card = broles.decision_card(req, role_name, approve, interaction.user.id)
            await interaction.edit_original_response(embed=to_embed(card), view=None)
            if not approve:
                core.log_line(cfg, f"ROLE DENIED | user {req['user_id']} | {core.clean(role_name, 40)}")
            try:                                                # tell them (they may have direct messages turned off)
                member = member or (guild.get_member(req["user_id"]) if guild else None) or await self.fetch_user(req["user_id"])
                await member.send(broles.member_message(role_name, approve))
            except (discord.Forbidden, discord.NotFound, discord.HTTPException, AttributeError):
                pass
        finally:
            self.deciding.discard(mid)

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


class ApprovalView(discord.ui.View):
    """The Approve / Deny buttons under a role request. The buttons have fixed names, so they still work after the
    bot has been restarted; the request itself is found from the message they are on."""

    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Approve", style=discord.ButtonStyle.success, custom_id="benefactor:approve")
    async def approve(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.bot.decide(interaction, True)

    @discord.ui.button(label="Deny", style=discord.ButtonStyle.danger, custom_id="benefactor:deny")
    async def deny(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.bot.decide(interaction, False)


class RoleMenu(discord.ui.View):
    """The menu members use to pick roles."""

    def __init__(self, bot, items):
        super().__init__(timeout=None)
        self.bot = bot
        options = [discord.SelectOption(label=i["label"][:100] or "Role", value=str(i["role_id"]),
                                        description=(i["description"] or ("Needs the owner's approval" if i["approval"] else "Given straight away"))[:100])
                   for i in items[:broles.MENU_MAX]]
        select = discord.ui.Select(custom_id="benefactor:rolemenu", placeholder="Pick the roles you want",
                                   min_values=1, max_values=len(options), options=options)
        select.callback = self.picked
        self.add_item(select)

    async def picked(self, interaction: discord.Interaction):
        values = [int(v) for v in (interaction.data or {}).get("values", []) if str(v).isdigit()]
        await self.bot.handle_picks(interaction, values)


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

    # ----- only you: the join role, the role menu and approvals -----

    roles_group = app_commands.Group(name="roles", description="The join role, the role menu and approvals (owner only)")

    async def my_guild(interaction):
        guild = interaction.guild
        if guild is None or guild.id != cfg.guild_id:
            await tell(interaction, "Use this inside your server.")
            return None
        return guild

    def manage_note(guild):
        me = guild.me
        return "" if me is not None and me.guild_permissions.manage_roles else (
            "\n\nNote: I don't have the **Manage Roles** permission yet, so I can't give roles. "
            "In Server Settings -> Roles, open my role and turn on Manage Roles.")

    @roles_group.command(name="join", description="The role every new member gets (leave empty to turn it off)")
    @app_commands.describe(role="The role to give new members")
    async def roles_join(interaction: discord.Interaction, role: Optional[discord.Role] = None):
        if not await gate(interaction, "roles") or not (guild := await my_guild(interaction)):
            return
        if role is None:
            broles.set_join_role(cfg, 0)
            await tell(interaction, "New members won't get a role automatically any more.")
            return
        problem = broles.role_problem(role, guild.id, bot.bot_top(guild), cfg.worker_role_id, join=True)
        if problem:
            await tell(interaction, problem)
            return
        broles.set_join_role(cfg, role.id)
        note = "" if bot.intents.members else (
            "\n\nNote: the **Server Members intent** is off, so I can't see new members yet. "
            "Turn it on in the developer portal (Bot -> Privileged Gateway Intents) and restart me.")
        await tell(interaction, f"New members will get {role.mention}.{note}{manage_note(guild)}")

    @roles_group.command(name="add", description="Put a role on the menu")
    @app_commands.describe(role="The role members can pick", approval="True: you approve each request. False: they get it straight away",
                           description="A short line shown under the role on the menu")
    async def roles_add(interaction: discord.Interaction, role: discord.Role, approval: bool = True,
                        description: Optional[app_commands.Range[str, 1, 100]] = None):
        if not await gate(interaction, "roles") or not (guild := await my_guild(interaction)):
            return
        problem = broles.role_problem(role, guild.id, bot.bot_top(guild), cfg.worker_role_id, approval=approval)
        if problem:
            await tell(interaction, problem)
            return
        try:
            what = broles.menu_add(cfg, role.id, role.name, description or "", approval)
        except core.UserError as e:
            await tell(interaction, str(e))
            return
        await tell(interaction, f"{role.mention} {what} on the menu ({'needs your approval' if approval else 'given straight away'}). "
                                f"Use /roles post to show or refresh the menu.{manage_note(guild)}")

    @roles_group.command(name="remove", description="Take a role off the menu")
    @app_commands.describe(role="The role to take off")
    async def roles_remove(interaction: discord.Interaction, role: discord.Role):
        if not await gate(interaction, "roles") or not await my_guild(interaction):
            return
        gone = broles.menu_remove(cfg, role.id)
        await tell(interaction, (f"{role.mention} is off the menu. Use /roles post to refresh the posted menu." if gone
                                 else f"{role.mention} wasn't on the menu."))

    @roles_group.command(name="approvals", description="Where role requests are sent (leave empty for your direct messages)")
    @app_commands.describe(channel="A private channel only you can see")
    async def roles_approvals(interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None):
        if not await gate(interaction, "roles") or not (guild := await my_guild(interaction)):
            return
        if channel is None:
            broles.set_approvals_channel(cfg, 0)
            await tell(interaction, "Role requests will come to your direct messages (allow direct messages from this server's members).")
            return
        perms = channel.permissions_for(guild.me)
        missing = [n for n, ok in (("View Channel", perms.view_channel), ("Send Messages", perms.send_messages),
                                   ("Embed Links", perms.embed_links)) if not ok]
        if missing:
            await tell(interaction, f"I can't use {channel.mention} yet: I'm missing {', '.join(missing)} there.")
            return
        broles.set_approvals_channel(cfg, channel.id)
        await tell(interaction, f"Role requests will be sent to {channel.mention}. Keep that channel private, so only you see them.")

    @roles_group.command(name="post", description="Post the role menu (or refresh it if it's already posted)")
    @app_commands.describe(channel="Where to post it (default: this channel)")
    async def roles_post(interaction: discord.Interaction, channel: Optional[discord.TextChannel] = None):
        if not await gate(interaction, "roles") or not (guild := await my_guild(interaction)):
            return
        state = broles.load_roles(cfg)
        live = [(m, guild.get_role(m["role_id"])) for m in state["menu"]]
        items = [dict(m, label=r.name) for m, r in live if r is not None]
        if not items:
            await tell(interaction, "The menu is empty. Add roles with /roles add first.")
            return
        target = channel or interaction.channel
        perms = target.permissions_for(guild.me)
        if not (perms.view_channel and perms.send_messages and perms.embed_links):
            await tell(interaction, f"I can't post in {target.mention} yet: I need View Channel, Send Messages and Embed Links there.")
            return
        await interaction.response.defer(ephemeral=True)
        embed, view, old, msg = to_embed(broles.menu_card(items)), RoleMenu(bot, items), state["menu_message"], None
        if old and old["channel_id"] == target.id:                     # refresh the menu that is already there
            try:
                msg = await target.fetch_message(old["message_id"])
                await msg.edit(embed=embed, view=view)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                msg = None
        if msg is None:
            msg = await target.send(embed=embed, view=view, allowed_mentions=no_mentions)
            if old and old["channel_id"] != target.id:                 # moved: take the old one down
                try:
                    was_in = guild.get_channel(old["channel_id"]) or await bot.fetch_channel(old["channel_id"])
                    await (await was_in.fetch_message(old["message_id"])).delete()
                except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                    pass
        bot.add_view(view)
        broles.set_menu_message(cfg, msg.channel.id, msg.id)
        gone = len(state["menu"]) - len(items)
        await interaction.followup.send(f"The menu is posted in {target.mention}."
                                        + (f" ({gone} role(s) that no longer exist were left out.)" if gone else "")
                                        + manage_note(guild), ephemeral=True, allowed_mentions=no_mentions)

    @roles_group.command(name="list", description="Show the current setup and anything that needs fixing")
    async def roles_list(interaction: discord.Interaction):
        if not await gate(interaction, "roles") or not (guild := await my_guild(interaction)):
            return
        state, top = broles.load_roles(cfg), bot.bot_top(guild)

        def problem(role, **kw):
            p = broles.role_problem(role, guild.id, top, cfg.worker_role_id, **kw)
            return f"\n   Problem: {p}" if p else ""
        jr = state["join_role_id"]
        menu = [f"<@&{m['role_id']}>  \u00b7  {'needs approval' if m['approval'] else 'instant'}"
                + problem(guild.get_role(m["role_id"]), approval=m["approval"]) for m in state["menu"]]
        mm = state["menu_message"]
        card = {"title": "Roles setup", "fields": [
            {"name": "New members get", "value": (f"<@&{jr}>" + problem(guild.get_role(jr), join=True)) if jr else "Nothing (off)", "inline": False},
            {"name": "Requests go to", "value": f"<#{state['approvals_channel_id']}>" if state["approvals_channel_id"] else "Your direct messages", "inline": False},
            {"name": "Menu", "value": "\n".join(menu) or "Empty. Add roles with /roles add.", "inline": False},
            {"name": "Posted menu", "value": f"https://discord.com/channels/{guild.id}/{mm['channel_id']}/{mm['message_id']}" if mm else "Not posted yet. Use /roles post.", "inline": False},
            {"name": "Waiting for your approval", "value": str(len(broles.load_requests(cfg)))},
            {"name": "Manage Roles permission", "value": "Yes" if guild.me.guild_permissions.manage_roles else "No (turn it on for my role)"},
            {"name": "Server Members intent", "value": "On" if bot.intents.members else "Off (the join role can't work until you turn it on)"}]}
        await interaction.response.send_message(embed=to_embed(card), ephemeral=True, allowed_mentions=no_mentions)

    tree.add_command(roles_group)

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
    members = True
    while True:
        try:
            BenefactorBot(cfg, members_intent=members).run(cfg.token)
            return 0
        except discord.PrivilegedIntentsRequired:
            if not members:
                raise
            members = False
            print("\nHeads-up: the 'Server Members Intent' switch is off for this bot, so I can't see new members join. "
                  "I'll keep running without it, but the join role won't work until you turn it on:\n"
                  "  developer portal -> your application -> Bot -> Privileged Gateway Intents -> Server Members Intent, "
                  "then restart me.\n")
        except discord.LoginFailure:
            print("Discord rejected the bot token. Open the developer portal -> your application -> Bot -> Reset Token, "
                  f"copy the new one into the \"token\" line of:\n\n  {path}")
            return 1
        except StartupProblem as e:
            print(e)
            return 1


if __name__ == "__main__":
    sys.exit(main())
