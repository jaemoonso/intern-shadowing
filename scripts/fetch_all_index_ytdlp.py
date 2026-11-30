import json, re
from pathlib import Path
import yt_dlp

OUT = Path(r"C:\Users\bicdr\.gemini\antigravity\scratch\movie_shadowing\scripts\playlist_index.json")
URL = "https://www.youtube.com/playlist?list=PL9eK2ngLbwNu7ArOjkCbkZsk_flZBYNuv"

opts = {
    "extract_flat": True,
    "quiet": True,
    "no_warnings": True,
    "ignoreerrors": True,
}
with yt_dlp.YoutubeDL(opts) as ydl:
    info = ydl.extract_info(URL, download=False)

entries = info.get("entries") or []
items = []
for idx, e in enumerate(entries, 1):
    if not e:
        continue
    vid = e.get("id")
    title = e.get("title") or ""
    dur = int(e.get("duration") or 0)
    m = re.search(r"#\s*0*(\d+)", title)
    ep = int(m.group(1)) if m else idx
    items.append({"idx": idx, "ep": ep, "vid": vid, "title": title, "length": dur})

OUT.write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"TOTAL_EXTRACTED: {len(items)}")
if items:
    print("FIRST:", items[0])
    print("MID:", items[len(items)//2])
    print("LAST:", items[-1])
