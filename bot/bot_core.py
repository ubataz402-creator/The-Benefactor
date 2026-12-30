"""Everything the Discord bot decides, with no Discord in it (so it can be tested without a server).

Who may use what, how the client file is read and written, and what each reply says. The numbers come from
scoring.py and launder.py, the same code the desktop app uses, so the bot and the app always agree.
"""
import json
import os
import sys
import threading
from dataclasses import dataclass
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import launder as L          # noqa: E402
import scoring as S          # noqa: E402

VIEW_COMMANDS = ("client", "scoreboard")     # the only commands other members can ever be given (view only)
OWNER_COMMANDS = ("mycut", "entry")          # only you; nothing in the config can open these up
PLACEHOLDER = "PASTE-YOUR-BOT-TOKEN-HERE"
TEMPLATE = {"token": PLACEHOLDER, "owner_id": 0, "guild_id": 0,
            "members_can": list(VIEW_COMMANDS), "public_replies": True}
GOLD = 0xC9A24E
WRITE_LOCK = threading.Lock()                # one change to the client file at a time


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
    if not isinstance(members, list) or any(m not in VIEW_COMMANDS for m in members):
        raise ConfigError(f'"members_can" can only list: {", ".join(VIEW_COMMANDS)}. '
                          f'({", ".join(OWNER_COMMANDS)} always stay yours alone.)')
    public = raw.get("public_replies", True)
    if not isinstance(public, bool):
        raise ConfigError('"public_replies" must be true or false.')
    data_file = L.DEFAULT_FILE
    return Config(token=token, owner_id=_snowflake(raw.get("owner_id"), "owner_id"),
                  guild_id=_snowflake(raw.get("guild_id"), "guild_id"), members_can=tuple(members),
                  public_replies=public, data_file=data_file,
                  prices_file=os.path.join(os.path.dirname(data_file), "prices.json"))


# ---------- who may do what ----------

def check_access(cfg, command, user_id, guild_id):
    """(allowed, reason). You can do everything. Everyone else gets only the view commands you switched on,
    and only inside your own server (not in direct messages, not in any other server)."""
    if user_id == cfg.owner_id:
        return True, ""
    if command not in VIEW_COMMANDS:
        return False, "That command is only for the bot's owner."
    if guild_id != cfg.guild_id:
        return False, "This bot only answers inside its own server."
    if command not in cfg.members_can:
        return False, "That command is turned off for members."
    return True, ""


def is_private(cfg, command):
    """Replies only the person who asked can see: always for your commands, and for the view commands
    when public_replies is off."""
    return command in OWNER_COMMANDS or not cfg.public_replies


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


def client_card(data, name, now=None):
    """What one client has deposited. View only: never your take, the sale prices or your notes."""
    now = now or datetime.now()
    key = L.find(data, name or "")
    if key is None:
        close = names_matching(data, name or "", 5)
        hint = ("  Did you mean: " + ", ".join(clean(n, 30) for n in close) + "?") if close else ""
        raise UserError(f"I don't have a client called \u201c{clean(name or '', 40)}\u201d.{hint}")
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


def add_entry(cfg, name, big=0, avg=0, small=0, free=False, now=None):
    """Save an entry exactly the way the desktop app does (same prices, same fields, same date format)."""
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
        key = L.find(data, name or "")
        if key is None:
            close = names_matching(data, name or "", 5)
            hint = ("  Did you mean: " + ", ".join(clean(n, 30) for n in close) + "?") if close else ""
            raise UserError(f"I don't have a client called \u201c{clean(name or '', 40)}\u201d.{hint}")
        profile = data[key]
        ctype = profile.get("type", "regular")
        cut, sale = L.entry_totals(ctype, counts, bool(free))
        entry = {"date": now.strftime("%Y-%m-%d %H:%M"), "counts": counts, "cut": cut, "sale": sale, "free": bool(free)}
        profile.setdefault("history", []).append(entry)
        profile["last"] = dict(counts)
        L.save(cfg.data_file, data)
        back = read_data(cfg.data_file).get(key, {}).get("history", [])
        if entry not in back[-3:]:
            raise UserError("I tried to save that but couldn't confirm it. Check the app before trying again.")
    bags = " \u00b7 ".join(f"{counts[k]} {k}" for k in ("big", "avg", "small") if counts[k])
    take = sale - cut
    return {"title": f"Saved for {clean(key, 60)}", "description": bags + ("  \u00b7  free laundry" if free else ""),
            "fields": [_field("Their cut" if not free else "They keep", S.whole(cut)), _field("Sale", S.whole(sale)),
                       _field("My take", S.whole(take))],
            "footer": "Press Refresh in the desktop app to see it there."}
