"""Draws the logo (brass seal with a serif B and two ledger rules) and writes it into launder_app.pyw
(window icon + header) and make_shortcut.py (logo.ico).  Run: python3 tools/gen_logo.py   (needs Pillow)"""
import base64, io, re
from PIL import Image, ImageDraw, ImageFont

BRASS, BRASS2, INK = "#c9a24e", "#e0c07a", "#141916"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
N = 2048


def master(simple=False):
    im = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, N - 1, N - 1), fill=BRASS)
    ring = int(N * (0.085 if simple else 0.06))
    d.ellipse((ring, ring, N - 1 - ring, N - 1 - ring), fill=INK)
    if not simple:
        r2 = int(N * 0.115)
        d.ellipse((r2, r2, N - 1 - r2, N - 1 - r2), outline=BRASS, width=int(N * 0.008))
    f = ImageFont.truetype(FONT, int(N * 0.56))
    x0, y0, x1, y1 = d.textbbox((0, 0), "B", font=f)
    cx, cy = N / 2, N * (0.44 if not simple else 0.50)
    d.text((cx - (x0 + x1) / 2, cy - (y0 + y1) / 2), "B", font=f, fill=BRASS2)
    if not simple:                                               # two ledger rules under the letter
        for k, half in enumerate((0.17, 0.11)):
            y = N * (0.72 + 0.055 * k)
            d.rounded_rectangle((cx - N * half, y, cx + N * half, y + N * 0.016), N * 0.008, fill=BRASS)
    return im


def png(im, size):
    out = im.resize((size, size), Image.LANCZOS)
    buf = io.BytesIO(); out.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def chunk(b64, indent="    "):
    return "\n".join(f'{indent}"{b64[i:i + 100]}"' for i in range(0, len(b64), 100))


def put(src, name, data):
    i = src.index(name + " = (")
    j = src.index("\n)\n", i)
    return src[:i] + f"{name} = (\n{chunk(base64.b64encode(data).decode())}" + src[j:]


def main():
    full, simple = master(), master(True)
    app = open("launder_app.pyw", encoding="utf-8").read()
    app = put(app, "LOGO_ICON_B64", png(full, 128))
    app = put(app, "LOGO_HEADER_B64", png(simple, 56))
    open("launder_app.pyw", "w", encoding="utf-8").write(app)
    sizes = [(16, simple), (32, simple), (48, full), (64, full), (128, full)]
    frames = [Image.open(io.BytesIO(png(im, s))) for s, im in sizes]
    buf = io.BytesIO()
    frames[-1].save(buf, "ICO", sizes=[(s, s) for s, _ in sizes], append_images=frames[:-1])
    mk = open("make_shortcut.py", encoding="utf-8").read()
    open("make_shortcut.py", "w", encoding="utf-8").write(put(mk, "ICO_B64", buf.getvalue()))
    full.resize((512, 512), Image.LANCZOS).save("/tmp/logo_preview.png")
    print("ok")


if __name__ == "__main__":
    main()
