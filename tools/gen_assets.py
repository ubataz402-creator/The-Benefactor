"""Regenerates the flat artwork (cards, fields, buttons, nav rows, tiles, tick boxes) embedded in launder_app.pyw.
Run:  python3 tools/gen_assets.py   (needs Pillow; the app itself does not)."""
import base64, io, re, sys, math
from PIL import Image, ImageDraw

SRC = sys.argv[1] if len(sys.argv) > 1 else "launder_app.pyw"
S = 4                                                   # supersampling

BG, PANEL, PANEL2, LINE = "#0f1210", "#161b18", "#1e2421", "#2c3430"
TEXT, MUTED, FIELD = "#e8e5da", "#8f9b93", "#111512"
GOLD, GOLD2 = "#c9a24e", "#e0c07a"
HOVER, ACTIVE = "#232a26", "#252d29"


def mix(a, b, t):
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(pa, pb))


def canvas(w, h, bg):
    return Image.new("RGB", (w * S, h * S), bg)


def box(im, x0, y0, x1, y1, r, fill, outline=None, width=1):
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((x0 * S, y0 * S, x1 * S - 1, y1 * S - 1), r * S, fill=fill, outline=outline, width=width * S)


def done(im, w, h):
    out = im.resize((w, h), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def rounded(w, h, r, fill, line, outside):
    im = canvas(w, h, outside)
    box(im, 0, 0, w, h, r, fill, line, 1)
    return done(im, w, h)


# ---- glyphs, drawn at supersampled coordinates inside a 20px box centred on (cx, cy)
def glyph(d, name, cx, cy, col, wd=1.6):
    k = S
    w = max(1, round(wd * k))
    def P(x, y): return (cx * k + x * k, cy * k + y * k)
    def line(*c): d.line([P(c[i], c[i + 1]) for i in range(0, len(c), 2)], fill=col, width=w, joint="curve")
    def arc(x0, y0, x1, y1, a0, a1): d.arc((*P(x0, y0), *P(x1, y1)), a0, a1, fill=col, width=w)
    def rect(x0, y0, x1, y1, r=2): d.rounded_rectangle((*P(x0, y0), *P(x1, y1)), r * k, outline=col, width=w)
    def oval(x0, y0, x1, y1): d.ellipse((*P(x0, y0), *P(x1, y1)), outline=col, width=w)
    if name in ("book", "ledger"):
        rect(-8, -9, 8, 9, 2); line(-3, -9, -3, 9); line(1, -4, 5, -4); line(1, 0, 5, 0); line(1, 4, 5, 4)
    elif name == "trophy":
        line(-6, -8, 6, -8, 5, 0, 0, 4, -5, 0, -6, -8); line(0, 4, 0, 8); line(-5, 9, 5, 9)
        arc(-12, -7, -5, 0, 90, 270); arc(5, -7, 12, 0, 270, 90)
    elif name == "coins":
        for dy in (5, 0, -5):
            oval(-9, dy - 3.5, 9, dy + 3.5)
    elif name in ("history", "clock"):
        oval(-9, -9, 9, 9); line(0, 0, 0, -5); line(0, 0, 4, 2)
    elif name in ("clients", "people"):
        oval(-3.5, -9, 3.5, -2); arc(-9, 1, 9, 19, 180, 360)
    elif name in ("progress", "chart"):
        line(-9, 8, 9, 8); line(-9, 4, -3, -2, 1, 2, 9, -7)
    elif name in ("notes", "page"):
        rect(-7, -9, 7, 9, 2); line(-3, -3, 3, -3); line(-3, 1, 3, 1); line(-3, 5, 1, 5)


def nav(name, state):
    W, H = 168, 40
    fills = {"n": PANEL, "h": HOVER, "a": ACTIVE}
    im = canvas(W, H, PANEL)
    if state != "n":
        box(im, 0, 0, W, H, 8, fills[state], LINE if state == "a" else None, 1)
    d = ImageDraw.Draw(im)
    if state == "a":
        d.rounded_rectangle((1 * S, 11 * S, 4 * S, 29 * S), S, fill=GOLD)
    glyph(d, name, 24, 20, GOLD2 if state == "a" else (TEXT if state == "h" else MUTED), 1.5)
    return done(im, W, H)


def tile(name, state):
    W, H = 150, 60
    fills = {"n": PANEL, "h": HOVER, "a": ACTIVE}
    im = canvas(W, H, PANEL)
    box(im, 0, 0, W, H, 8, fills[state], LINE if state != "n" else mix(LINE, PANEL, 0.35), 1)
    d = ImageDraw.Draw(im)
    if state == "a":
        d.rounded_rectangle((1 * S, 17 * S, 4 * S, 43 * S), S, fill=GOLD)
    glyph(d, name, 30, 30, GOLD2 if state == "a" else (TEXT if state == "h" else MUTED), 1.5)
    return done(im, W, H)


def btn(kind, state, which):
    H = 28 if kind == "sml" else 34
    cap = 14 if kind == "sml" else 17
    W = 60
    if kind == "acc":
        fill, line, = {"n": GOLD, "h": GOLD2, "p": mix(GOLD, "#000000", 0.18), "d": mix(GOLD, PANEL, 0.7)}[state], None
    elif kind == "sml":
        fill = {"n": PANEL, "h": HOVER, "p": mix(PANEL, "#000000", 0.2), "d": PANEL}[state]
        line = {"n": LINE, "h": MUTED, "p": LINE, "d": mix(LINE, PANEL, 0.5)}[state]
    else:
        fill = {"n": PANEL2, "h": ACTIVE, "p": mix(PANEL2, "#000000", 0.2), "d": PANEL}[state]
        line = {"n": LINE, "h": MUTED, "p": LINE, "d": mix(LINE, PANEL, 0.5)}[state]
    im = canvas(W, H, PANEL)
    box(im, 0, 0, W, H, 8, fill, line, 1)
    small = im.resize((W, H), Image.LANCZOS)
    if which == "L":
        part = small.crop((0, 0, cap, H))
    elif which == "R":
        part = small.crop((W - cap, 0, W, H))
    else:
        part = small.crop((W // 2, 0, W // 2 + 1, H))
    buf = io.BytesIO(); part.save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def step(state):
    fill = {"n": PANEL2, "h": ACTIVE, "p": mix(PANEL2, "#000000", 0.2), "d": PANEL}[state]
    line = {"n": LINE, "h": MUTED, "p": LINE, "d": mix(LINE, PANEL, 0.5)}[state]
    im = canvas(32, 32, PANEL); box(im, 0, 0, 32, 32, 8, fill, line, 1)
    return done(im, 32, 32)


def chk(on, hover):
    im = canvas(20, 20, PANEL)
    if on:
        box(im, 0, 0, 20, 20, 5, GOLD2 if hover else GOLD, None)
        d = ImageDraw.Draw(im)
        d.line([(5 * S, 10.5 * S), (8.6 * S, 14 * S), (15 * S, 6.2 * S)], fill="#15120a", width=round(2.2 * S), joint="curve")
    else:
        box(im, 0, 0, 20, 20, 5, FIELD, MUTED if hover else LINE, 1)
    return done(im, 20, 20)


def field(state):
    line = {"n": LINE, "f": GOLD, "d": mix(LINE, PANEL, 0.5)}[state]
    fill = FIELD if state != "d" else mix(FIELD, PANEL, 0.5)
    return rounded(240, 32, 8, fill, line, PANEL)


def tab(state):
    fill = {"n": PANEL, "h": PANEL2, "s": PANEL2}[state]
    return rounded(60, 32, 8, fill, LINE if state == "s" else PANEL, PANEL)


ASSETS = {"card": (16, 420, 420, rounded(420, 420, 12, PANEL, LINE, BG)),
          "inset": (10, 300, 300, rounded(300, 300, 8, FIELD, LINE, PANEL)),
          "fld_n": (12, 240, 32, field("n")), "fld_f": (12, 240, 32, field("f")), "fld_d": (12, 240, 32, field("d")),
          "tab_n": (14, 60, 32, tab("n")), "tab_h": (14, 60, 32, tab("h")), "tab_s": (14, 60, 32, tab("s"))}
NEW = {}
for kind in ("btn", "acc", "sml"):
    for st in "nhpd":
        for part in "LMR":
            NEW[f"{kind}_{st}_{part}"] = btn(kind, st, part)
for st in "nhpd":
    NEW[f"stp_{st}"] = step(st)
for g in ("history", "clients", "progress", "notes"):
    for st in "nha":
        NEW[f"tile_{g}_{st}"] = tile(g, st)
for g in ("book", "trophy", "coins"):
    for st in "nha":
        NEW[f"nav_{g}_{st}"] = nav(g, st)
for on in (0, 1):
    for h in "nh":
        NEW[f"chk_{on}_{h}"] = chk(on, h == "h")


def emit_str(b64):
    return "\n".join('        "%s"' % b64[i:i + 100] for i in range(0, len(b64), 100))


def main():
    s = open(SRC, encoding="utf-8").read()
    # --- BUBBLE_ASSETS
    i = s.index("BUBBLE_ASSETS = {")
    j = s.index("\n}\n", i) + 3
    out = "BUBBLE_ASSETS = {\n"
    for name, (b, w, h, data) in ASSETS.items():
        out += f'    "{name}": ({b}, {w}, {h},\n{emit_str(data)}\n    ),\n'
    out += "}\n"
    s = s[:i] + out + s[j:]
    # --- SPRITES: keep the dots, replace the rest
    i = s.index("SPRITES = {")
    j = s.index("\n}\n", i) + 3
    old = {}
    for m in re.finditer(r'    "(\w+)": \(\n((?:\s+"[^"]*"\n)+)\s*\),\n', s[i:j]):
        old[m.group(1)] = "".join(re.findall(r'"([^"]*)"', m.group(2)))
    out = "SPRITES = {\n"
    for name, data in {**NEW, **{k: v for k, v in old.items() if k.startswith("dot_")}}.items():
        out += f'    "{name}": (\n{emit_str(data)}\n    ),\n'
    out += "}\n"
    s = s[:i] + out + s[j:]
    open(SRC, "w", encoding="utf-8").write(s)
    print("assets:", len(ASSETS), "sprites:", len(NEW), "dots kept:", sum(k.startswith("dot_") for k in old))


if __name__ == "__main__":
    main()
