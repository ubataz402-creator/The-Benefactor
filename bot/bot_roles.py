"""Roles for the Discord bot: the role new members get, the role menu and the approval queue.

There is no Discord code in this file (so it can be tested without Discord); benefactor_bot.py connects it.
Everything is kept in two small files next to your clients: bot_roles.json (what you set up with the /roles
commands) and bot_role_requests.json (requests waiting for your approval).

The safety rules live here too, in role_problem(): the bot never hands out @everyone, bot or integration roles,
a role above its own, or a role that can manage the server. The laundry worker role (it lets people save entries
in your client list) is never the join role and always needs your approval.
"""
import json
import os
import threading
import time
import uuid

import bot_core as core

MENU_MAX = 25                 # Discord allows 25 options in one menu
PENDING_MAX = 100             # requests waiting for you, in all
PENDING_PER_PERSON = 5
PENDING_DAYS = 30             # a request nobody answered for this long is dropped
CATCH_UP_DAYS = 30            # when the bot was off, members who joined up to this long ago still get the join role
LOCK = threading.Lock()

# (Discord permission name, what it is called in Discord). A role with any of these is never handed out by the bot.
DANGEROUS = (("administrator", "Administrator"), ("manage_guild", "Manage Server"), ("manage_roles", "Manage Roles"),
             ("manage_channels", "Manage Channels"), ("manage_webhooks", "Manage Webhooks"),
             ("manage_expressions", "Manage Expressions"), ("kick_members", "Kick Members"),
             ("ban_members", "Ban Members"), ("moderate_members", "Timeout Members"),
             ("manage_messages", "Manage Messages"), ("manage_threads", "Manage Threads"),
             ("manage_nicknames", "Manage Nicknames"), ("mention_everyone", "Mention @everyone"),
             ("view_audit_log", "View Audit Log"))


def role_problem(role, guild_id, bot_top, worker_role_id=0, join=False, approval=True):
    """Why this role must not be handed out (a sentence for you), or None if it's fine.
    role: the Discord role (or None if it no longer exists). bot_top: position of the bot's highest role, if known."""
    if role is None:
        return "That role doesn't exist any more."
    if getattr(role, "id", None) == guild_id:
        return "@everyone can't be handed out."
    if getattr(role, "managed", False):
        return "That is a bot or integration role, and Discord doesn't let anyone hand those out."
    if bot_top is not None and getattr(role, "position", 0) >= bot_top:
        return ("That role is above (or level with) my highest role, so I can't give it. "
                "In Server Settings -> Roles, drag my role above it.")
    perms = getattr(role, "permissions", None)
    risky = [label for attr, label in DANGEROUS if perms is not None and getattr(perms, attr, False)]
    if risky:
        return (f"That role can use {', '.join(risky)}, so I won't hand it out. "
                "If you really want someone to have it, give it to them yourself in Discord.")
    if worker_role_id and role.id == worker_role_id:
        if join:
            return ("That is the laundry worker role. It lets people save entries in your client list, "
                    "so it can't be the join role.")
        if not approval:
            return "That is the laundry worker role, so it always needs your approval."
    return None


# ---------- what you set up (bot_roles.json) ----------

def roles_path(cfg):
    return os.path.join(os.path.dirname(cfg.data_file), "bot_roles.json")


def requests_path(cfg):
    return os.path.join(os.path.dirname(cfg.data_file), "bot_role_requests.json")


def _id(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    core.save_json(path, data)


def load_roles(cfg):
    """Your role setup, cleaned up (a damaged or odd file never crashes anything)."""
    raw = _read(roles_path(cfg))
    raw = raw if isinstance(raw, dict) else {}
    menu, seen = [], set()
    for m in raw.get("menu") if isinstance(raw.get("menu"), list) else []:
        rid = _id(m.get("role_id")) if isinstance(m, dict) else 0
        if not rid or rid in seen:
            continue
        seen.add(rid)
        menu.append({"role_id": rid, "label": core.clean(m.get("label") or "Role", 100),
                     "description": core.clean(m.get("description") or "", 100),
                     "approval": m.get("approval") is not False})          # anything but an explicit false needs approval
    mm = raw.get("menu_message")
    mm = {"channel_id": _id(mm.get("channel_id")), "message_id": _id(mm.get("message_id"))} if isinstance(mm, dict) else None
    return {"join_role_id": _id(raw.get("join_role_id")), "approvals_channel_id": _id(raw.get("approvals_channel_id")),
            "menu": menu[:MENU_MAX], "menu_message": mm if mm and mm["channel_id"] and mm["message_id"] else None,
            "last_seen": _num(raw.get("last_seen"))}


def _change(cfg, fn):
    with LOCK:
        state = load_roles(cfg)
        result = fn(state)
        _write(roles_path(cfg), state)
        return result


def set_join_role(cfg, role_id):
    _change(cfg, lambda s: s.update(join_role_id=_id(role_id)))


def set_approvals_channel(cfg, channel_id):
    _change(cfg, lambda s: s.update(approvals_channel_id=_id(channel_id)))


def set_menu_message(cfg, channel_id, message_id):
    _change(cfg, lambda s: s.update(menu_message={"channel_id": channel_id, "message_id": message_id}))


def touch_seen(cfg, now=None):
    """Note that the bot is running right now, so that after a gap it knows who joined while it was off."""
    _change(cfg, lambda s: s.update(last_seen=time.time() if now is None else now))


def menu_add(cfg, role_id, label, description="", approval=True):
    def go(s):
        item = {"role_id": role_id, "label": core.clean(label or "Role", 100),
                "description": core.clean(description or "", 100), "approval": bool(approval)}
        for i, m in enumerate(s["menu"]):
            if m["role_id"] == role_id:
                s["menu"][i] = item
                return "updated"
        if len(s["menu"]) >= MENU_MAX:
            raise core.UserError(f"The menu can hold {MENU_MAX} roles. Remove one first.")
        s["menu"].append(item)
        return "added"
    return _change(cfg, go)


def menu_remove(cfg, role_id):
    def go(s):
        before = len(s["menu"])
        s["menu"] = [m for m in s["menu"] if m["role_id"] != role_id]
        return len(s["menu"]) < before
    return _change(cfg, go)


# ---------- requests waiting for you (bot_role_requests.json) ----------

def _valid_request(r):
    return (isinstance(r, dict) and isinstance(r.get("id"), str) and _id(r.get("user_id")) and _id(r.get("role_id"))
            and isinstance(r.get("created"), (int, float)) and not isinstance(r.get("created"), bool)
            and isinstance(r.get("channel_id"), int) and isinstance(r.get("message_id"), int))


def load_requests(cfg):
    raw = _read(requests_path(cfg))
    return [r for r in raw if _valid_request(r)] if isinstance(raw, list) else []


def add_request(cfg, user_id, role_id, now=None):
    """Note that this person asked for this role. Raises UserError if they already asked, or asked for too much."""
    now = time.time() if now is None else now
    with LOCK:
        reqs = [r for r in load_requests(cfg) if now - r["created"] < PENDING_DAYS * 86400]
        mine = [r for r in reqs if r["user_id"] == user_id]
        if any(r["role_id"] == role_id for r in mine):
            raise core.UserError("You already asked for that role. It's waiting for the owner.")
        if len(mine) >= PENDING_PER_PERSON:
            raise core.UserError(f"You already have {PENDING_PER_PERSON} requests waiting. Wait for the owner to answer some first.")
        if len(reqs) >= PENDING_MAX:
            raise core.UserError("There are too many requests waiting right now. Try again later.")
        req = {"id": uuid.uuid4().hex[:8], "user_id": user_id, "role_id": role_id, "created": now,
               "channel_id": 0, "message_id": 0}
        _write(requests_path(cfg), reqs + [req])
        return req


def attach_message(cfg, req_id, channel_id, message_id):
    """Remember which message in your approvals channel belongs to this request (that is how a click finds it)."""
    with LOCK:
        reqs = load_requests(cfg)
        for r in reqs:
            if r["id"] == req_id:
                r["channel_id"], r["message_id"] = channel_id, message_id
        _write(requests_path(cfg), reqs)


def drop_request(cfg, req_id):
    with LOCK:
        reqs = load_requests(cfg)
        left = [r for r in reqs if r["id"] != req_id]
        if len(left) != len(reqs):
            _write(requests_path(cfg), left)
        return len(left) != len(reqs)


def request_for_message(cfg, message_id):
    return next((r for r in load_requests(cfg) if message_id and r["message_id"] == message_id), None)


# ---------- deciding what to do ----------

def plan_picks(cfg, state, picked, held, live, guild_id, bot_top, is_owner=False):
    """What to do about each role someone picked in the menu. Returns [(role_id, action, note)] where action is:
    'give' (hand it over now), 'ask' (send to the owner), 'have' (already theirs) or 'unavailable'.
    live maps role id -> the Discord role (None if it's gone); held is the set of role ids they already have."""
    plan, seen = [], set()
    items = {m["role_id"]: m for m in state["menu"]}
    for rid in picked[:MENU_MAX]:
        if rid in seen:
            continue
        seen.add(rid)
        item = items.get(rid)
        if item is None:
            plan.append((rid, "unavailable", "That role isn't on the menu any more."))
        elif rid in held:
            plan.append((rid, "have", "You already have it."))
        elif role_problem(live.get(rid), guild_id, bot_top, cfg.worker_role_id, approval=item["approval"]):
            plan.append((rid, "unavailable", "That role isn't available right now."))
        elif item["approval"] and not is_owner:
            plan.append((rid, "ask", "Sent to the owner."))
        else:
            plan.append((rid, "give", "Given."))
    return plan


def joined_while_off(members, since, now, role_id):
    """Members who joined after the bot was last seen (with a little slack) and still lack the join role.
    members: objects with .bot, .joined_at (aware datetime or None) and .roles. since=0 means 'no idea', so nobody."""
    if not since:
        return []
    start = max(since - 120, now - CATCH_UP_DAYS * 86400)
    out = []
    for m in members:
        if getattr(m, "bot", False) or m.joined_at is None or any(r.id == role_id for r in m.roles):
            continue
        if m.joined_at.timestamp() >= start:
            out.append(m)
    return out


# ---------- the messages (plain dicts; the Discord layer turns them into embeds) ----------

def menu_card(items):
    blocks = []
    for i in items:
        line = f"<@&{i['role_id']}>  \u00b7  " + ("needs approval" if i["approval"] else "instant")
        blocks.append(line + (f"\n{i['description']}" if i["description"] else ""))
    return {"title": "Choose your roles", "description": "Pick the roles you want from the menu below.\n\n" + "\n\n".join(blocks),
            "footer": "Roles that need approval are sent to the owner first."}


def request_card(req, user_name, role_name):
    ts = int(req["created"])
    return {"title": "Role request",
            "description": f"<@{req['user_id']}> ({core.clean(user_name, 40)}) asked for <@&{req['role_id']}> ({core.clean(role_name, 40)}).\n"
                           f"Asked <t:{ts}:R>.",
            "footer": f"Request {req['id']}"}


def decision_card(req, role_name, approved, by_id, now=None):
    ts = int(time.time() if now is None else now)
    return {"title": "Role approved" if approved else "Role denied",
            "description": f"<@{req['user_id']}>  \u00b7  <@&{req['role_id']}> ({core.clean(role_name, 40)})\n"
                           f"{'Approved' if approved else 'Denied'} by <@{by_id}> <t:{ts}:R>.",
            "footer": f"Request {req['id']}"}


def member_message(role_name, approved):
    name = core.clean(role_name, 60)
    return (f"You were given the {name} role." if approved else f"Your request for the {name} role wasn't approved.")
