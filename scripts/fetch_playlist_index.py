#!/usr/bin/env python3
"""
인턴 100LS 재생목록 전체(1~1001편)의 영상 ID 및 제목 인덱스를 안전하게 수집합니다.
watch?v=...&list=... 페이지의 playlistPanel을 마지막 영상 기준으로 호핑하여 전체 목록을 확보합니다.
"""
import json
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "scripts" / "playlist_index.json"
PLAYLIST_ID = "PL9eK2ngLbwNu7ArOjkCbkZsk_flZBYNuv"
START_VID = "RTjAUhnJLJU"


def fetch_panel(vid: str, playlist_id: str):
    url = f"https://www.youtube.com/watch?v={vid}&list={playlist_id}"
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8"
    })
    html = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", errors="ignore")
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", html)
    if not m:
        return []
    data = json.loads(m.group(1))
    found = []
    seen = set()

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
                    found.append({"vid": v, "title": title, "dur": dur})
            for val in obj.values():
                walk(val)
        elif isinstance(obj, list):
            for x in obj:
                walk(x)

    walk(data)
    return found


def parse_ep_num(title: str, fallback: int) -> int:
    m = re.search(r"#\s*0*(\d+)", title)
    return int(m.group(1)) if m else fallback


def main():
    all_map = {}
    order = []
    cur_vid = START_VID

    for hop in range(1, 20):
        batch = fetch_panel(cur_vid, PLAYLIST_ID)
        if not batch:
            print(f"[hop {hop}] empty batch, stopping.")
            break
        added = 0
        for item in batch:
            if item["vid"] not in all_map:
                all_map[item["vid"]] = item
                order.append(item)
                added += 1
        print(f"[hop {hop}] fetched={len(batch)}, newly_added={added}, total={len(order)}, last={batch[-1]['title']}")
        if added == 0:
            break
        cur_vid = batch[-1]["vid"]
        time.sleep(0.6)

    for idx, item in enumerate(order, 1):
        item["ep"] = parse_ep_num(item["title"], idx)
        item["idx"] = idx

    OUT.write_text(json.dumps(order, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"SAVED {len(order)} videos -> {OUT}")


if __name__ == "__main__":
    main()
