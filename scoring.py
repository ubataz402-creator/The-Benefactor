"""Numbers shared by the desktop app and the Discord bot: who has deposited what, the scoreboard ranking, and
My take. Everything here is pure (no window, no Discord), so both programs always agree.
"""
import launder as L
from datetime import datetime


def parse_when(text):
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M")
    except (ValueError, TypeError):
        return None


def whole(v):
    return "$" + format(int(round(v)), ",")


def show_when(text):
    """Stored dates stay 'YYYY-MM-DD HH:MM'; they are shown in 12-hour time, e.g. 2026-12-05 8:45 PM."""
    when = parse_when(text)
    if when is None:
        return text
    return f"{when:%Y-%m-%d} {when.hour % 12 or 12}:{when:%M} {'AM' if when.hour < 12 else 'PM'}"


def recent_clients(data, n=3):
    """Client names ordered by their latest entry, newest first (clients with no entries are left out)."""
    last = {}
    for name, p in data.items():
        dates = [d for d in (parse_when(h.get("date")) for h in p.get("history", [])) if d]
        if dates:
            last[name] = max(dates)
    return sorted(last, key=lambda k: (last[k], k.lower()), reverse=True)[:n]


# ---------- scoreboard (pure functions) ----------
TIERS = [(100000, "Legend", "#c58be0"), (40000, "Platinum", "#7fd6d0"), (15000, "Gold", "#d4a94f"),
         (5000, "Silver", "#b8c4c0"), (0, "Bronze", "#c98a5a")]       # by total deposited
SCORE_METRICS = ["Total deposited", "Overall score", "Deposits", "Average deposit", "Biggest deposit", "Frequency"]


def tier_for(total):
    for floor, name, color in TIERS:
        if total >= floor:
            return name, color
    return TIERS[-1][1], TIERS[-1][2]


def deposit_amount(profile, h):
    """A deposit counts at the VIP / Regular price (the cut), not the sale price. A free laundry stores
    its cut as the sale value, so those are priced from the bag counts instead."""
    if h.get("free") and h.get("counts"):
        lines = L.build_lines(profile.get("type", "regular"), h["counts"])
        if lines:
            return sum(x[2] for x in lines)
    return h.get("cut", 0)


def client_stats(name, profile, now):
    """What one client has deposited (a deposit is an entry; its amount is the entry's VIP / Regular price)."""
    hist = profile.get("history", [])
    amounts = [deposit_amount(profile, h) for h in hist]
    when = sorted(d for d in (parse_when(h.get("date")) for h in hist) if d)
    n = len(hist)
    total = sum(amounts)
    gap = None
    if len(when) >= 2:
        span = (when[-1] - when[0]).total_seconds() / 86400
        if span > 0:
            gap = span / (len(when) - 1)             # average days between deposits
    return {"name": name, "type": profile.get("type", "regular"), "n": n, "total": total,
            "avg": total / n if n else 0, "big": max(amounts) if amounts else 0, "gap": gap,
            "per_week": 7 / gap if gap else 0.0,
            "since": (now - when[-1]).total_seconds() / 86400 if when else None,
            "take": sum(h.get("sale", 0) - h.get("cut", 0) for h in hist),
            "free": sum(1 for h in hist if h.get("free"))}


def build_scoreboard(data, metric, now):
    """Rows for every client, ranked by the chosen metric. Overall score (0-100) blends total
    deposited (50%), number of deposits (25%) and how often they deposit (25%)."""
    rows = [client_stats(n, p, now) for n, p in data.items()]
    mt = max([r["total"] for r in rows] + [0])
    mn = max([r["n"] for r in rows] + [0])
    mf = max([r["per_week"] for r in rows] + [0])
    for r in rows:
        r["score"] = round(100 * (0.5 * (r["total"] / mt if mt else 0) + 0.25 * (r["n"] / mn if mn else 0)
                                  + 0.25 * (r["per_week"] / mf if mf else 0)))
        r["tier"], r["tier_color"] = tier_for(r["total"])
    key = {"Overall score": "score", "Total deposited": "total", "Deposits": "n",
           "Average deposit": "avg", "Biggest deposit": "big", "Frequency": "per_week"}.get(metric, "score")
    rows.sort(key=lambda r: (-r[key], -r["total"], r["name"].lower()))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


def metric_text(row, metric):
    if metric == "Total deposited":
        return whole(row["total"])
    if metric == "Deposits":
        return f"{row['n']} deposit{'' if row['n'] == 1 else 's'}"
    if metric == "Average deposit":
        return whole(row["avg"])
    if metric == "Biggest deposit":
        return whole(row["big"])
    if metric == "Frequency":
        return gap_text(row["gap"])
    return f"{row['score']} pts"


def gap_text(gap):
    if gap is None:
        return "\u2014"
    return f"every {gap * 24:.0f} hrs" if gap < 1 else f"every {gap:.1f} days"


def ago_text(days):
    if days is None:
        return "\u2014"
    if days < 1:
        return "today"
    d = int(days)
    return f"{d} day{'' if d == 1 else 's'} ago"


def metric_value(row, metric):
    return {"Total deposited": row["total"], "Overall score": row["score"], "Deposits": row["n"],
            "Average deposit": row["avg"], "Biggest deposit": row["big"],
            "Frequency": row["per_week"]}.get(metric, row["total"])


# ---------- my cut ----------

def build_cut(data):
    """My take (sale - cut) against what every client keeps, per client and for everyone combined."""
    rows = []
    for name, p in data.items():
        hist = p.get("history", [])
        sale = sum(h.get("sale", 0) for h in hist)
        theirs = sum(h.get("cut", 0) for h in hist)
        rows.append({"name": name, "type": p.get("type", "regular"), "n": len(hist), "sale": sale,
                     "theirs": theirs, "take": sale - theirs, "free": sum(1 for h in hist if h.get("free"))})
    rows.sort(key=lambda r: (-r["take"], r["name"].lower()))
    tot = {"n": sum(r["n"] for r in rows), "sale": sum(r["sale"] for r in rows),
           "theirs": sum(r["theirs"] for r in rows), "take": sum(r["take"] for r in rows),
           "free": sum(r["free"] for r in rows), "clients": len(rows)}
    tot["pct"] = 100 * tot["take"] / tot["sale"] if tot["sale"] else 0
    for r in rows:
        r["pct"] = 100 * r["take"] / r["sale"] if r["sale"] else 0
        r["share"] = 100 * r["take"] / tot["take"] if tot["take"] else 0
    return rows, tot
