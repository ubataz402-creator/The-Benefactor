"""Builds the phone app (a PWA) into docs/ so GitHub Pages can serve it.
Reads mobile/app.html, drops in the notification sound (taken from launder_app.pyw), draws the icons from tools/gen_logo.py,
and writes index.html, manifest.webmanifest, sw.js and the icons.   Run: python3 tools/build_mobile.py   (needs Pillow)"""
import base64, hashlib, io, json, os, re, sys
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from gen_logo import master                      # noqa: E402

BG = (15, 18, 16, 255)                          # #0f1210
OUT = os.path.join(ROOT, "docs")


def icon(size, scale):
    """seal centred on the app background; scale keeps it inside the maskable safe zone"""
    seal = master().resize((int(size * scale),) * 2, Image.LANCZOS)
    im = Image.new("RGBA", (size, size), BG)
    off = (size - seal.width) // 2
    im.alpha_composite(seal, (off, off))
    return im.convert("RGB")


def wav_b64():
    src = open(os.path.join(ROOT, "launder_app.pyw"), encoding="utf-8").read()
    m = re.search(r"NOTIFY_WAV_B64 = \(\n((?:    \"[^\"]*\"\n)+)\)\n", src)
    return "".join(re.findall(r'"([^"]*)"', m.group(1)))


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, size in (("icon-192.png", 192), ("icon-512.png", 512), ("apple-touch-icon.png", 180)):
        icon(size, 0.78).save(os.path.join(OUT, name), "PNG", optimize=True)
    html = open(os.path.join(ROOT, "mobile", "app.html"), encoding="utf-8").read()
    html = html.replace("__WAV__", wav_b64())
    open(os.path.join(OUT, "index.html"), "w", encoding="utf-8").write(html)
    json.dump({
        "name": "The Benefactor", "short_name": "Benefactor", "description": "Cut calculator and client ledger",
        "start_url": "./", "scope": "./", "display": "standalone", "orientation": "portrait",
        "background_color": "#0f1210", "theme_color": "#0f1210",
        "icons": [{"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
                  {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}]},
        open(os.path.join(OUT, "manifest.webmanifest"), "w", encoding="utf-8"), indent=2)
    ver = hashlib.sha1(html.encode()).hexdigest()[:10]
    open(os.path.join(OUT, "sw.js"), "w", encoding="utf-8").write(f"""// built by tools/build_mobile.py, the cache name changes whenever the app changes
const CACHE = "benefactor-{ver}";
const FILES = ["./", "index.html", "manifest.webmanifest", "icon-192.png", "icon-512.png", "apple-touch-icon.png"];
self.addEventListener("install", e => {{ e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES)).then(() => self.skipWaiting())); }});
self.addEventListener("activate", e => {{
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
}});
self.addEventListener("fetch", e => {{
  if (e.request.method !== "GET" || new URL(e.request.url).origin !== location.origin) return;
  e.respondWith(caches.match(e.request, {{ignoreSearch: true}}).then(hit => hit || fetch(e.request).then(r => {{
    const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); return r; }}).catch(() => caches.match("index.html"))));
}});
self.addEventListener("notificationclick", e => {{
  e.notification.close();
  e.waitUntil(self.clients.matchAll({{type: "window", includeUncontrolled: true}}).then(cs => cs.length ? cs[0].focus() : self.clients.openWindow("./")));
}});
""")
    print("built docs/ (", len(html) // 1024, "KB page, cache benefactor-" + ver + ")")


if __name__ == "__main__":
    main()
