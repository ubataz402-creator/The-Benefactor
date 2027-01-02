"""Everything the Discord bot decides, with no Discord in it (so it can be tested without a server).

Who may use what, how the client file is read and written, and what each reply says. The numbers come from
scoring.py and launder.py, the same code the desktop app uses, so the bot and the app always agree.
"""
import json
import os
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

# launder.py and scoring.py (the app's own code) live in the main project folder. Look there, and also in the
# folder these bot files are in, so it works whether the bot sits in a "bot" folder or right beside them.
HERE = os.path.dirname(os.path.abspath(__file__))
for _folder in (os.path.dirname(HERE), HERE):
    if _folder not in sys.path:
        sys.path.insert(0, _folder)
try:
    import launder as L      # noqa: E402
    import scoring as S      # noqa: E402
except ImportError as _e:
    raise SystemExit(
        f"The bot can't find {_e.name or 'launder'}.py. It comes with the app, so copy launder.py and scoring.py "
        f"into this folder:\n\n  {HERE}\n\n(or keep this bot folder inside the main project folder).")

VIEW_COMMANDS = ("client", "scoreboard")            # what members get by default (view only)
MEMBER_COMMANDS = VIEW_COMMANDS + ("timer",)        # everything "members_can" is allowed to list
WORKER_COMMANDS = ("client", "scoreboard", "entry", "timer")   # what the laundry worker role gets (everything but yours)
OWNER_COMMANDS = ("mycut", "newclient", "workers", "roles")  # only you; nothing in the config can open these up
PRIVATE_COMMANDS = ("mycut", "newclient", "workers", "roles", "entry")   # replies only the person who asked can see
PERIODS = {"today": "Today", "week": "Last 7 days", "month": "Last 30 days", "all": "All time"}
TIMER_DEFAULT_MIN = 60
TIMER_MAX_MIN = 720
PLACEHOLDER = "PASTE-YOUR-BOT-TOKEN-HERE"
TEMPLATE = {"token": PLACEHOLDER, "owner_id": 0, "guild_id": 0, "worker_role_id": 0,
            "members_can": list(VIEW_COMMANDS), "public_replies": True}
GOLD = 0xC9A24E
WRITE_LOCK = threading.Lock()                # one change to the client file at a time
TIMER_LOCK = threading.Lock()


class ConfigError(Exception):
    """The settings file is missing something. The message says what to fix."""


class UserError(Exception):
    """Something the person who ran the command can fix (unknown client, nothing to save...). Safe to show."""


# ---------- settings ----------

@dataclass
class Config:
    token: str
    owner_id: int
    guild_id: int
    members_can: tuple
    public_replies: bool
    data_file: str
    prices_file: str
    worker_role_id: int = 0          # 0 = no laundry worker role


def default_config_path():
    """Next to your clients (%APPDATA%\\The Benefactor), never inside the code folder, so it can't be uploaded."""
    return os.path.join(os.path.dirname(L.DEFAULT_FILE), "bot_config.json")


def write_template(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(TEMPLATE, f, indent=2)


def _snowflake(value, key):
    """Discord IDs are long numbers; people paste them as numbers or in quotes."""
    if isinstance(value, bool):
        value = None
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if not isinstance(value, int) or not (10 ** 14 <= value < 2 ** 64):
        raise ConfigError(f'"{key}" is not filled in. It should be a long number (17 to 20 digits). '
                          "See bot/README.md for how to copy it from Discord.")
    return value


def load_config(path=None, env=None):
    env = os.environ if env is None else env
    path = path or default_config_path()
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except OSError:
        raise ConfigError(f"Couldn't open the settings file: {path}")
    except ValueError as e:
        raise ConfigError(f"The settings file isn't valid JSON ({e}): {path}")
    if not isinstance(raw, dict):
        raise ConfigError(f"The settings file should be a JSON object: {path}")
    token = str(env.get("BENEFACTOR_BOT_TOKEN") or raw.get("token") or "").strip()
    if not token or token == PLACEHOLDER:
        raise ConfigError('"token" is not filled in. Paste your bot token into the settings file.')
    members = raw.get("members_can", list(VIEW_COMMANDS))
    if not isinstance(members, list) or any(m not in MEMBER_COMMANDS for m in members):
        raise ConfigError(f'"members_can" can only list: {", ".join(MEMBER_COMMANDS)}. '
                          f'(entry is for the laundry worker role; {", ".join(OWNER_COMMANDS)} always stay yours alone.)')
    public = raw.get("public_replies", True)
    if not isinstance(public, bool):
        raise ConfigError('"public_replies" must be true or false.')
    owner_id = _snowflake(raw.get("owner_id"), "owner_id")
    guild_id = _snowflake(raw.get("guild_id"), "guild_id")
    role = raw.get("worker_role_id", 0)
    if role in (None, "", 0, "0"):
        role = 0
    else:
        role = _snowflake(role, "worker_role_id")
        if role == guild_id:
            raise ConfigError('"worker_role_id" is your server ID, which would be the @everyone role and give '
                              "everybody the worker commands. Copy the ID of the Laundry Worker role instead.")
    data_file = L.DEFAULT_FILE
    return Config(token=token, owner_id=owner_id, guild_id=guild_id, members_can=tuple(members),
                  public_replies=public, data_file=data_file,
                  prices_file=os.path.join(os.path.dirname(data_file), "prices.json"), worker_role_id=role)


# ---------- who may do what ----------

def check_access(cfg, command, user_id, guild_id, role_ids=()):
    """(allowed, reason). You can do everything. Everyone else only works inside your own server (not in direct
    messages, not in any other server): members get the commands you switched on, and people with the laundry
    worker role get everything except /mycut and /newclient, which are never available to anyone but you."""
    if user_id == cfg.owner_id:
        return True, ""
    if command not in WORKER_COMMANDS:
        return False, "That command is only for the bot's owner."
    if guild_id != cfg.guild_id:
        return False, "This bot only answers inside its own server."
    worker = bool(cfg.worker_role_id) and cfg.worker_role_id in set(role_ids)
    if command in cfg.members_can or (worker and command in WORKER_COMMANDS):
        return True, ""
    if command in MEMBER_COMMANDS:
        return False, "That command is turned off for members."
    return False, "That command is for the laundry worker role."


def is_private(cfg, command):
    """Replies only the person who asked can see: always for the entry commands, and for the view commands
    when public_replies is off. The timer is always public, since its alert goes to the channel too."""
    return command in PRIVATE_COMMANDS or (command != "timer" and not cfg.public_replies)


# ---------- reading and writing the client file ----------

def read_data(path):
    """The clients. A missing file means no clients yet. A damaged file is reported and left exactly as it is
    (the desktop app moves damaged files aside, the bot never touches them)."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise UserError("I couldn't read the client file right now. Try again in a moment.")
    if not isinstance(data, dict):
        raise UserError("I couldn't read the client file right now. Try again in a moment.")
    return {n: p for n, p in data.items() if isinstance(p, dict) and isinstance(p.get("history", []), list)}


def names_matching(data, typed, limit=25):
    """Client names for the autocomplete: names that start with what you typed first, then ones containing it."""
    t = (typed or "").strip().lower()
    names = sorted(data, key=str.lower)
    starts = [n for n in names if n.lower().startswith(t)]
    inside = [n for n in names if t in n.lower() and n not in starts]
    return (starts + inside)[:limit]


# ---------- text helpers ----------

def clean(text, width=None):
    """One line of plain text that can't break the formatting (no backticks or new lines)."""
    t = " ".join(str(text).replace("`", "'").split())
    return t if width is None or len(t) <= width else t[:width - 1] + "\u2026"


def short_when(text):
    d = S.parse_when(text)
    if d is None:
        return clean(text, 20)
    return f"{d:%b} {d.day}, {d.hour % 12 or 12}:{d:%M} {'AM' if d.hour < 12 else 'PM'}"


def _field(name, value, inline=True):
    return {"name": name, "value": value, "inline": inline}


# ---------- replies (plain dicts; the Discord layer turns them into embeds) ----------

def scoreboard_card(data, metric="Total deposited", now=None, limit=10):
    now = now or datetime.now()
    if metric not in S.SCORE_METRICS:
        metric = "Total deposited"
    rows = S.build_scoreboard(data, metric, now)
    title = f"Scoreboard \u00b7 ranked by {metric.lower()}"
    if not rows:
        return {"title": title, "description": "No clients yet."}
    shown = rows[:limit]
    head = {"Total deposited": "Total", "Overall score": "Score", "Deposits": "Deposits",
            "Average deposit": "Average", "Biggest deposit": "Biggest", "Frequency": "How often"}[metric]
    cells = [(str(r["rank"]), clean(r["name"], 18), r["tier"], S.metric_text(r, metric)) for r in shown]
    w = [max(len(c[i]) for c in cells + [("#", "Client", "Tier", head)]) for i in range(4)]
    lines = [f"{'#':>{w[0]}}  {'Client':<{w[1]}}  {'Tier':<{w[2]}}  {head:>{w[3]}}"]
    lines += [f"{c[0]:>{w[0]}}  {c[1]:<{w[1]}}  {c[2]:<{w[2]}}  {c[3]:>{w[3]}}" for c in cells]
    total = sum(r["total"] for r in rows)
    more = f"  \u00b7  showing the top {limit}" if len(rows) > limit else ""
    return {"title": title, "description": "```\n" + "\n".join(lines) + "\n```",
            "footer": f"{len(rows)} client{'' if len(rows) == 1 else 's'}  \u00b7  {S.whole(total)} deposited in all{more}"}


def need_client(data, name):
    """The stored name of a client, or a UserError that suggests close matches."""
    key = L.find(data, name or "")
    if key is None:
        close = names_matching(data, name or "", 5)
        hint = ("  Did you mean: " + ", ".join(clean(n, 30) for n in close) + "?") if close else ""
        raise UserError(f"I don't have a client called \u201c{clean(name or '', 40)}\u201d.{hint}")
    return key


def client_card(data, name, now=None):
    """What one client has deposited. View only: never your take, the sale prices or your notes."""
    now = now or datetime.now()
    key = need_client(data, name)
    now_rows = S.build_scoreboard(data, "Total deposited", now)
    row = next(r for r in now_rows if r["name"] == key)
    p = data[key]
    fields = [_field("Deposits", str(row["n"])),
              _field("Total deposited", S.whole(row["total"])),
              _field("Average deposit", S.whole(row["avg"]) if row["n"] else "\u2014"),
              _field("Biggest deposit", S.whole(row["big"]) if row["n"] else "\u2014"),
              _field("How often", S.gap_text(row["gap"])),
              _field("Last deposit", S.ago_text(row["since"]))]
    recent = []
    for h in reversed(p.get("history", [])[-5:]):
        note = " (free laundry)" if h.get("free") else ""
        recent.append(f"{short_when(h.get('date'))} \u2014 {S.whole(S.deposit_amount(p, h))}{note}")
    if recent:
        fields.append(_field("Recent deposits", "\n".join(recent), False))
    return {"title": clean(key, 80),
            "description": f"{L.label(row['type'])} client \u00b7 {row['tier']} tier \u00b7 rank #{row['rank']} of {len(now_rows)}",
            "fields": fields}


def mycut_card(data):
    rows, tot = S.build_cut(data)
    if not rows:
        return {"title": "My cut", "description": "No clients yet."}
    top = [f"{i}. {clean(r['name'], 24)} \u2014 {S.whole(r['take'])} ({r['share']:.0f}%)" for i, r in enumerate(rows[:5], 1)]
    return {"title": "My cut, all clients combined", "description": f"**{S.whole(tot['take'])}**",
            "fields": [_field("Entries", str(tot["n"])), _field("Free laundries", str(tot["free"])),
                       _field("Sale value", S.whole(tot["sale"])), _field("Paid to clients", S.whole(tot["theirs"])),
                       _field("Top clients", "\n".join(top), False)],
            "footer": f"{tot['clients']} client{'' if tot['clients'] == 1 else 's'}"}


def worker_report(data, since=None):
    """Add up every entry that was saved through the bot, per person: {id: stats}, plus the entries themselves
    (oldest first). Entries typed in the desktop app have no name on them, so they aren't counted here."""
    people, rows = {}, []
    for client, p in data.items():
        for h in (p.get("history") or []) if isinstance(p, dict) else []:
            if not isinstance(h, dict) or not (h.get("by_id") or h.get("by")):
                continue
            when = S.parse_when(h.get("date"))
            if when is None or (since is not None and when < since):
                continue
            rows.append((when, client, h))
    rows.sort(key=lambda r: r[0])
    for when, client, h in rows:
        who = str(h.get("by_id") or "name:" + str(h.get("by")))
        w = people.setdefault(who, {"id": who, "name": "", "entries": 0, "bags": 0, "sale": 0, "take": 0, "free": 0, "last": when})

        def num(v):
            return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0
        counts = h.get("counts") if isinstance(h.get("counts"), dict) else {}
        w["name"] = clean(h.get("by") or "unknown", 40)      # the newest name wins, so a nickname change follows them
        w["entries"] += 1
        w["bags"] += sum(num(counts.get(k)) for k in ("big", "avg", "small"))
        w["sale"] += num(h.get("sale"))
        w["take"] += num(h.get("sale")) - num(h.get("cut"))
        w["free"] += 1 if h.get("free") else 0
        w["last"] = when
    return people, rows


def workers_card(cfg, data, period="week", now=None, limit=15):
    """For you only: who saved how much through the bot, and the latest entries."""
    now = now or datetime.now()
    period = period if period in PERIODS else "week"
    since = {"today": now.replace(hour=0, minute=0, second=0, microsecond=0), "week": now - timedelta(days=7),
             "month": now - timedelta(days=30), "all": None}[period]
    people, rows = worker_report(data, since)
    role = (f"Laundry worker role: <@&{cfg.worker_role_id}>" if cfg.worker_role_id
            else "No laundry worker role is set yet (add worker_role_id to the bot's settings).")
    title = f"Workers \u00b7 {PERIODS[period].lower()}"
    if not people:
        return {"title": title, "description": "No entries saved through the bot in this period yet.\n" + role}
    ranked = sorted(people.values(), key=lambda w: (-w["entries"], -w["sale"], w["name"].lower()))
    shown = ranked[:limit]

    def label(w):
        return clean(w["name"], 16) + (" (you)" if w["id"] == str(cfg.owner_id) else "")
    cells = [(label(w), str(w["entries"]), str(w["bags"]), S.whole(w["sale"]), S.whole(w["take"])) for w in shown]
    if len(ranked) > 1:
        cells.append(("All", str(sum(w["entries"] for w in ranked)), str(sum(w["bags"] for w in ranked)),
                      S.whole(sum(w["sale"] for w in ranked)), S.whole(sum(w["take"] for w in ranked))))
    head = ("Worker", "Entries", "Bags", "Sale", "My take")
    wd = [max(len(c[i]) for c in cells + [head]) for i in range(5)]
    fmt = lambda c: f"{c[0]:<{wd[0]}}  " + "  ".join(f"{c[i]:>{wd[i]}}" for i in range(1, 5))
    lines = [fmt(head)] + [fmt(c) for c in cells]
    latest = []
    for when, client, h in reversed(rows[-5:]):
        c = h.get("counts") if isinstance(h.get("counts"), dict) else {}
        bags = ", ".join(f"{c[k]} {k}" for k in ("big", "avg", "small") if isinstance(c.get(k), int) and c.get(k))
        latest.append(f"{clean(h.get('by') or 'unknown', 20)} \u00b7 {clean(client, 24)} \u00b7 {bags or 'no bags'}"
                      + (" \u00b7 free" if h.get("free") else "") + f" \u00b7 {short_when(when.strftime('%Y-%m-%d %H:%M'))}")
    n = sum(w["entries"] for w in ranked)
    more = f"  \u00b7  showing the top {limit}" if len(ranked) > limit else ""
    return {"title": title, "description": "```\n" + "\n".join(lines) + "\n```\n" + role,
            "fields": [_field("Latest entries", "\n".join(latest), inline=False)],
            "footer": f"{n} entr{'y' if n == 1 else 'ies'} saved through the bot{more}  \u00b7  entries typed in the app aren't counted"}


# ---------- writing (entries and new clients) ----------

def _save_json(path, data):
    """Write the client file the way the app does (temp file, then swap it in), with a temp name of its own so
    the bot and the app can never write into the same temp file. If Windows says the file is busy (the app is
    reading it that instant), wait a moment and try again."""
    tmp = path + ".bot.tmp"
    last = None
    try:
        for _ in range(6):
            try:
                with open(tmp, "w") as f:
                    json.dump(data, f, indent=2)
                os.replace(tmp, path)
                return
            except PermissionError as e:
                last = e
                time.sleep(0.25)
        raise UserError("The client file is busy right now. Try again in a moment.") from last
    finally:
        try:
            os.remove(tmp)                  # only still there if something went wrong
        except OSError:
            pass


def _log(cfg, text):
    """One line per change in bot_entries.log (next to your clients), so you can see who entered what."""
    try:
        with open(os.path.join(os.path.dirname(cfg.data_file), "bot_entries.log"), "a", encoding="utf-8") as f:
            f.write(datetime.now().strftime("%Y-%m-%d %H:%M") + " | " + text + "\n")
    except OSError:
        pass


save_json, log_line = _save_json, _log     # the names the other bot files use


def parse_count(text, label):
    t = (text or "").strip()
    if t == "":
        return 0
    if not (t.isascii() and t.isdigit()) or len(t) > 3:
        raise UserError(f"{label} must be a whole number from 0 to 999 (you typed \u201c{clean(t, 20)}\u201d).")
    return int(t)


def parse_yes_no(text):
    t = (text or "").strip().lower()
    if t in ("", "n", "no", "false", "0"):
        return False
    if t in ("y", "yes", "true", "1", "free"):
        return True
    raise UserError(f"Free laundry should be \u201cyes\u201d or \u201cno\u201d (you typed \u201c{clean(t, 20)}\u201d).")


def entry_form_info(cfg, name):
    """For the pop-up form: the client's stored name and their last bag counts (shown as hints)."""
    data = read_data(cfg.data_file)
    key = need_client(data, name)
    last = data[key].get("last") or {}
    return key, {k: last.get(k, 0) for k in ("big", "avg", "small")}


def add_entry(cfg, name, big=0, avg=0, small=0, free=False, now=None, show_take=True, by_id=None, by_name=None):
    """Save an entry exactly the way the desktop app does (same prices, same fields, same date format).
    show_take=False (for the laundry workers) leaves your take and the sale value out of the reply.
    by_id / by_name (who ran the command) are stored on the entry, so /workers can add up each person's work."""
    now = now or datetime.now()
    counts = {"big": big, "avg": avg, "small": small}
    for k, v in counts.items():
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 999:
            raise UserError("Bag counts must be whole numbers from 0 to 999.")
    if not any(counts.values()):
        raise UserError("Enter at least one bag first.")
    with WRITE_LOCK:
        L.load_prices(cfg.prices_file)                       # pick up any price changes made in the app
        data = read_data(cfg.data_file)
        key = need_client(data, name)
        profile = data[key]
        ctype = profile.get("type", "regular")
        cut, sale = L.entry_totals(ctype, counts, bool(free))
        entry = {"date": now.strftime("%Y-%m-%d %H:%M"), "counts": counts, "cut": cut, "sale": sale, "free": bool(free)}
        if by_id is not None:
            entry["by"] = clean(by_name or "unknown", 40)    # the app keeps these two fields when you edit the entry
            entry["by_id"] = str(by_id)
        profile.setdefault("history", []).append(entry)
        profile["last"] = dict(counts)
        _save_json(cfg.data_file, data)
        back = read_data(cfg.data_file).get(key, {}).get("history", [])
        if entry not in back[-3:]:
            raise UserError("I tried to save that but couldn't confirm it. Check the app before trying again.")
        _log(cfg, f"{clean(key, 40)} | big {big} avg {avg} small {small} | free={bool(free)} | by {clean(by_name or 'unknown', 40)} ({by_id})")
    bags = " \u00b7 ".join(f"{counts[k]} {k}" for k in ("big", "avg", "small") if counts[k])
    fields = [_field("They keep" if free else "Their cut", S.whole(cut))]
    if show_take:
        fields += [_field("Sale", S.whole(sale)), _field("My take", S.whole(sale - cut))]
    return {"title": f"Saved for {clean(key, 60)}", "description": bags + ("  \u00b7  free laundry" if free else ""),
            "fields": fields}


def add_client(cfg, name, ctype, by=None):
    """Create a client the way the app does (a name up to 40 characters, VIP or Regular, no history yet)."""
    name = " ".join(str(name or "").split())
    if not name:
        raise UserError("Give the client a name.")
    if len(name) > 40:
        raise UserError("Client names can be up to 40 characters.")
    if ctype not in ("vip", "regular"):
        raise UserError("The type must be VIP or Regular.")
    with WRITE_LOCK:
        data = read_data(cfg.data_file)
        if L.find(data, name):
            raise UserError(f"{clean(name, 40)} already exists.")
        L.create_profile(data, name, ctype)
        _save_json(cfg.data_file, data)
        if name not in read_data(cfg.data_file):
            raise UserError("I tried to save that but couldn't confirm it. Check the app before trying again.")
        _log(cfg, f"NEW CLIENT | {clean(name, 40)} | {ctype} | by {clean(by or 'unknown', 60)}")
    return {"title": f"Added {clean(name, 60)}", "description": f"{L.label(ctype)} client. Use /entry to add their first deposit."}


# ---------- the timer ----------

def duration_text(minutes):
    if minutes % 60 == 0:
        h = minutes // 60
        return f"{h} hour{'' if h == 1 else 's'}"
    return f"{minutes} minute{'' if minutes == 1 else 's'}"


def timers_path(cfg):
    return os.path.join(os.path.dirname(cfg.data_file), "bot_timers.json")


def _valid_timer(t):
    def num(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)

    def whole_number(v):
        return isinstance(v, int) and not isinstance(v, bool)
    return (isinstance(t, dict) and isinstance(t.get("id"), str) and whole_number(t.get("user_id"))
            and whole_number(t.get("channel_id")) and num(t.get("ends")) and num(t.get("started"))
            and whole_number(t.get("minutes")))


def load_timers(cfg):
    """Timers still waiting to go off. They live in a file so a restart of the bot doesn't forget them."""
    try:
        with open(timers_path(cfg), encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return []
    return [t for t in raw if _valid_timer(t)] if isinstance(raw, list) else []


def _save_timers(cfg, timers):
    path = timers_path(cfg)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(timers, f, indent=2)
    os.replace(tmp, path)


def timer_of(cfg, user_id):
    return next((t for t in load_timers(cfg) if t["user_id"] == user_id), None)


def start_timer(cfg, user_id, channel_id, minutes=TIMER_DEFAULT_MIN, now=None):
    now = time.time() if now is None else now
    if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= TIMER_MAX_MIN:
        raise UserError(f"A timer can run from 1 to {TIMER_MAX_MIN} minutes.")
    with TIMER_LOCK:
        timers = load_timers(cfg)
        mine = next((t for t in timers if t["user_id"] == user_id), None)
        if mine:
            raise UserError(f"You already have a timer running, it ends <t:{int(mine['ends'])}:R>. "
                            "Use `/timer` with action cancel to stop it first.")
        t = {"id": uuid.uuid4().hex[:8], "user_id": user_id, "channel_id": channel_id,
             "started": now, "ends": now + minutes * 60, "minutes": minutes}
        _save_timers(cfg, timers + [t])
    return t


def cancel_timer(cfg, user_id):
    """Stop your timer. Returns the timer that was stopped, or None if you had none."""
    with TIMER_LOCK:
        timers = load_timers(cfg)
        mine = next((t for t in timers if t["user_id"] == user_id), None)
        if mine:
            _save_timers(cfg, [t for t in timers if t["id"] != mine["id"]])
        return mine


def finish_timer(cfg, timer_id):
    """Take a timer off the list when it goes off. False means it was cancelled first, so don't announce it."""
    with TIMER_LOCK:
        timers = load_timers(cfg)
        if not any(t["id"] == timer_id for t in timers):
            return False
        _save_timers(cfg, [t for t in timers if t["id"] != timer_id])
        return True


def timer_started_card(t):
    ts = int(t["ends"])
    return {"title": f"Laundry timer \u00b7 {duration_text(t['minutes'])}",
            "description": f"<@{t['user_id']}> your timer is running. It ends <t:{ts}:R> (<t:{ts}:t>).",
            "footer": "I'll ping you here when it's done."}


def timer_status_card(t, now=None):
    now = time.time() if now is None else now
    ts = int(t["ends"])
    return {"title": "Your laundry timer", "description": f"Ends <t:{ts}:R> (<t:{ts}:t>)."} if t["ends"] > now else \
           {"title": "Your laundry timer", "description": "It's finished (I'll announce it in a moment)."}
