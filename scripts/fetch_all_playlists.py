import urllib.request, re, json, time, xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(r"C:\Users\bicdr\.gemini\antigravity\scratch\movie_shadowing")
OUT = ROOT / "scripts" / "playlist_index_all.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8"
}

PLAYLISTS = [
    ("1-200", "PL9eK2ngLbwNu7ArOjkCbkZsk_flZBYNuv"),
    ("201-400", "PL9eK2ngLbwNs2hNbKBE9LqxIa3HHthAHc"),
    ("401-600", "PL9eK2ngLbwNtTCrcSAxodqwg_1jkXG0mD"),
    ("601-800", "PL9eK2ngLbwNvbs7y7UpgBcCLMP_zcdYrl"),
    ("801-1000", "PL9eK2ngLbwNueqkYvkSDu1zuZP3z4Q1CI"),
    ("1000-1200", "PL9eK2ngLbwNtcvxDyWn4w53Ah9hjSGMsY"),
]
REVIEW_PL = "PL9eK2ngLbwNuh-XxVLStcXvJedN5k57eG"


def dur_to_sec(text: str) -> int:
    parts = [int(x) for x in re.findall(r"\d+", text or "")]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0] if parts else 0


def first_vid_from_rss(pl_id: str) -> str:
    url = f"https://www.youtube.com/feeds/videos.xml?playlist_id={pl_id}"
    xml_text = urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=15).read().decode("utf-8", errors="ignore")
    root = ET.fromstring(xml_text)
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    e = root.find("a:entry", ns)
    return e.find("yt:videoId", ns).text if e is not None else ""


def fetch_panel(vid: str, pl_id: str):
    url = f"https://www.youtube.com/watch?v={vid}&list={pl_id}"
    html = urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=20).read().decode("utf-8", errors="ignore")
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", html)
    if not m:
        return []
    data = json.loads(m.group(1))
    found, seen = [], set()

    def walk(obj):
        if isinstance(obj, dict):
            if "playlistPanelVideoRenderer" in obj:
                r = obj["playlistPanelVideoRenderer"]
                v = r.get("videoId")
                if v and v not in seen:
                    seen.add(v)
                    t = r.get("title", {})
                    title = t.get("simpleText") or "".join(x.get("text", "") for x in t.get("runs", []))
                    dur = r.get("lengthText", {}).get("simpleText", "")
                    found.append({"vid": v, "title": title, "dur": dur, "length": dur_to_sec(dur)})
            for val in obj.values():
                walk(val)
        elif isinstance(obj, list):
            for x in obj:
                walk(x)

    walk(data)
    return found


all_vids = []
seen_global = set()
for label, pl_id in PLAYLISTS:
    first_v = first_vid_from_rss(pl_id)
    if not first_v:
        print(f"[{label}] no RSS first video")
        continue
    items = fetch_panel(first_v, pl_id)
    added = 0
    for it in items:
        if it["vid"] not in seen_global:
            seen_global.add(it["vid"])
            m = re.search(r"#\s*0*(\d+)", it["title"])
            it["ep"] = int(m.group(1)) if m else 0
            it["pl"] = label
            all_vids.append(it)
            added += 1
    print(f"[{label}] panel={len(items)}, added={added}, range={items[0]['title']} .. {items[-1]['title']}")
    time.sleep(0.4)

all_vids.sort(key=lambda x: (x["ep"] if x["ep"] > 0 else 99999))
OUT.write_text(json.dumps(all_vids, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"TOTAL 100LS SAVED: {len(all_vids)} (max ep={max((x['ep'] for x in all_vids), default=0)})")

# Also check review playlist!
rev_first = first_vid_from_rss(REVIEW_PL)
if rev_first:
    rev_items = fetch_panel(rev_first, REVIEW_PL)
    print(f"\n[REVIEW PLAYLIST] count={len(rev_items)}")
    for it in rev_items[:15]:
        print(f"  {it['vid']} ({it['dur']}) | {it['title']}")
    (ROOT / "scripts" / "review_playlist.json").write_text(json.dumps(rev_items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
