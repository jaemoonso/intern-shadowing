#!/usr/bin/env python3
"""
review_playlist.json의 10편 묶음 복습 영상(#1-10 ~ #1001-1010) 자막을 안전하게 수집하고,
playlist_index_all.json의 각 편 exact period를 이용해 각 편(#66 ~ #1001)의 대사를 슬라이스합니다.
"""
import json
import re
import time
from pathlib import Path
from youtube_transcript_api import YouTubeTranscriptApi

ROOT = Path(r"C:\Users\bicdr\.gemini\antigravity\scratch\movie_shadowing")
REV_PATH = ROOT / "scripts" / "review_playlist.json"
ALL_PATH = ROOT / "scripts" / "playlist_index_all.json"
OUT_RAW = ROOT / "scripts" / "raw_review_transcripts.json"
OUT_SLICED = ROOT / "scripts" / "raw_episodes_sliced.json"

rev_list = json.loads(REV_PATH.read_text(encoding="utf-8"))
all_list = json.loads(ALL_PATH.read_text(encoding="utf-8"))
by_ep = {}
for it in all_list:
    ep = it.get("ep", 0)
    if ep > 0 and ep not in by_ep:
        by_ep[ep] = it

# 1) Parse episode ranges in review_playlist
rev_ranges = []
for it in rev_list:
    m = re.search(r"#\s*0*(\d+)\s*[-~]\s*0*(\d+)", it["title"])
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        if b >= 66 and a <= 1010:
            rev_ranges.append((a, b, it["vid"], it["title"], it["length"]))
rev_ranges.sort()
print(f"Review videos covering #66~#1001: {len(rev_ranges)}", flush=True)
if rev_ranges:
    print(f"  First: {rev_ranges[0][0]}-{rev_ranges[0][1]} | Last: {rev_ranges[-1][0]}-{rev_ranges[-1][1]}", flush=True)

# Check any gaps in #66..#1001
covered = set()
for a, b, *_ in rev_ranges:
    for e in range(a, b + 1):
        covered.add(e)
missing = [e for e in range(66, 1002) if e not in covered]
print(f"Episodes in 66..1001 not in review playlist: {len(missing)} -> {missing[:30]}", flush=True)

# 2) Fetch review video transcripts politely with checkpointing
cache = json.loads(OUT_RAW.read_text(encoding="utf-8")) if OUT_RAW.exists() else {}
api = YouTubeTranscriptApi()

ok_cnt = 0
fail_cnt = 0
for idx, (a, b, vid, title, length) in enumerate(rev_ranges, 1):
    key = f"{a}-{b}"
    if key in cache and cache[key].get("ok"):
        ok_cnt += 1
        continue
    # Try fetching with polite backoff on IpBlocked
    success = False
    last_err = ""
    for attempt in range(3):
        try:
            tr = api.fetch(vid, languages=["en", "en-US", "en-GB"])
            segs = [{"s": round(float(x.start), 2), "d": round(float(x.duration), 2), "t": re.sub(r"\s+", " ", x.text).strip()} for x in tr]
            cache[key] = {"a": a, "b": b, "vid": vid, "length": length, "ok": True, "segs": segs}
            success = True
            ok_cnt += 1
            break
        except Exception as e:
            last_err = type(e).__name__
            if "IpBlocked" in last_err or "RequestBlocked" in last_err:
                print(f"  [backoff] {key} {last_err}, sleeping {12 * (attempt + 1)}s...", flush=True)
                time.sleep(12 * (attempt + 1))
            else:
                break
    if not success:
        cache[key] = {"a": a, "b": b, "vid": vid, "length": length, "ok": False, "err": last_err, "segs": []}
        fail_cnt += 1
    if idx % 5 == 0 or idx == len(rev_ranges):
        OUT_RAW.write_text(json.dumps(cache, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"  Fetched {idx}/{len(rev_ranges)} (ok={ok_cnt}, fail={fail_cnt}, last={key}: {'OK' if success else last_err})", flush=True)
    time.sleep(1.3)

OUT_RAW.write_text(json.dumps(cache, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"DONE RAW REVIEW FETCH: ok={ok_cnt}, fail={fail_cnt}", flush=True)

# 3) Slice each review video into individual episodes using exact known periods from playlist_index_all
sliced = {}
for key, rec in cache.items():
    if not rec.get("ok") or not rec.get("segs"):
        continue
    a, b = rec["a"], rec["b"]
    eps = list(range(a, b + 1))
    # Each episode in review video is repeated 10 times; duration weight ~ period
    periods = []
    for ep in eps:
        it = by_ep.get(ep)
        L = it["length"] if it else 600
        per = max(3.0, (L - 16) / 100.0) if L > 200 else 6.0
        periods.append(per)
    tot_w = sum(periods) or 1.0
    total_dur = rec["length"] or (rec["segs"][-1]["s"] + rec["segs"][-1]["d"])
    # Intro ~ 2.5s, outro ~ 12s
    usable = max(10.0, total_dur - 14.0)
    cur = 2.5
    segs = rec["segs"]
    for ep, per in zip(eps, periods):
        span = usable * (per / tot_w)
        # Take middle 60% of the 10-repeat slice to avoid boundary bleed
        mid_s = cur + span * 0.15
        mid_e = cur + span * 0.85
        sub = [x["t"] for x in segs if mid_s <= x["s"] <= mid_e]
        it = by_ep.get(ep, {})
        sliced[str(ep)] = {
            "ep": ep,
            "vid": it.get("vid", ""),
            "length": it.get("length", 0),
            "period": round(per, 2),
            "s": 2.8,
            "e": round(2.8 + per - 0.15, 2),
            "raw_slice": " | ".join(sub[:14])
        }
        cur += span

OUT_SLICED.write_text(json.dumps(sliced, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"SLICED EPISODES SAVED: {len(sliced)} -> {OUT_SLICED}", flush=True)
