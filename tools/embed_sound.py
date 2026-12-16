"""Embeds a sound file as the timer's notification sound in launder_app.pyw.
Run:  python3 tools/embed_sound.py path/to/sound.mp3   (needs ffmpeg; the app itself needs nothing extra)"""
import base64, re, subprocess, sys, tempfile, os

src = sys.argv[1]
with tempfile.TemporaryDirectory() as d:
    out = os.path.join(d, "n.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-ac", "1", "-ar", "22050", "-c:a", "pcm_s16le", out], check=True)
    data = base64.b64encode(open(out, "rb").read()).decode()
body = "NOTIFY_WAV_B64 = (\n" + "\n".join(f'    "{data[i:i + 100]}"' for i in range(0, len(data), 100)) + "\n)\n"
app = open("launder_app.pyw", encoding="utf-8").read()
if "NOTIFY_WAV_B64 = (" in app:
    app = re.sub(r"NOTIFY_WAV_B64 = \(\n(?:    \"[^\"]*\"\n)+\)\n", lambda m: body, app, count=1)
else:
    app = app.replace("def notify_done(", body + "\n\ndef notify_done(", 1)
open("launder_app.pyw", "w", encoding="utf-8").write(app)
print("embedded", len(data) * 3 // 4, "bytes of audio")
