#!/usr/bin/env python3
"""
review_playlist.json에서 지정 구간(--from-ep ~ --to-ep)의 10편 묶음 복습 영상 자막만
안전한 속도(--delay)로 수집해 raw_review_transcripts.json과 raw_episodes_sliced.json에 병합합니다.
"""
import argparse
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


def slice_all():
    all_list = json.loads(ALL_PATH.read_text(encoding="utf-8"))
    by_ep = {}
    for it in all_list:
        ep = int(it.get("ep") or 0)
        if ep > 0 and ep not in by_ep:
            by_ep[ep] = it

    cache = json.loads(OUT_RAW.read_text(encoding="utf-8")) if OUT_RAW.exists() else {}
    sliced = json.loads(OUT_SLICED.read_text(encoding="utf-8")) if OUT_SLICED.exists() else {}

    for key, rec in cache.items():
        if not rec.get("ok") or not rec.get("segs"):
            continue
        a, b = rec["a"], rec["b"]
        eps = list(range(a, b + 1))
        periods = []
        for ep in eps:
            it = by_ep.get(ep)
            L = it["length"] if it else 600
            per = max(3.0, (L - 16) / 100.0) if L > 200 else 6.0
            periods.append(per)
        tot_w = sum(periods) or 1.0
        total_dur = rec["length"] or (rec["segs"][-1]["s"] + rec["segs"][-1]["d"])
        usable = max(10.0, total_dur - 14.0)
        cur = 2.5
        segs = rec["segs"]
        for ep, per in zip(eps, periods):
            span = usable * (per / tot_w)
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
    return len(sliced)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--from-ep", type=int, required=True)
    p.add_argument("--to-ep", type=int, required=True)
    p.add_argument("--delay", type=float, default=1.8)
    args = p.parse_args()

    rev_list = json.loads(REV_PATH.read_text(encoding="utf-8"))
    targets = []
    for it in rev_list:
        m = re.search(r"#\s*0*(\d+)\s*[-~]\s*0*(\d+)", it["title"])
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if b >= args.from_ep and a <= args.to_ep:
                targets.append((a, b, it["vid"], it["length"]))
    targets.sort()

    cache = json.loads(OUT_RAW.read_text(encoding="utf-8")) if OUT_RAW.exists() else {}
    api = YouTubeTranscriptApi()

    ok_cnt = 0
    fail_cnt = 0
    blocked_streak = 0
    for idx, (a, b, vid, length) in enumerate(targets, 1):
        key = f"{a}-{b}"
        if key in cache and cache[key].get("ok"):
            ok_cnt += 1
            continue
        try:
            tr = api.fetch(vid, languages=["en", "en-US", "en-GB"])
            segs = [{"s": round(float(x.start), 2), "d": round(float(x.duration), 2), "t": re.sub(r"\s+", " ", x.text).strip()} for x in tr]
            cache[key] = {"a": a, "b": b, "vid": vid, "length": length, "ok": True, "segs": segs}
            ok_cnt += 1
            blocked_streak = 0
            status = "OK"
        except Exception as e:
            err = type(e).__name__
            cache[key] = {"a": a, "b": b, "vid": vid, "length": length, "ok": False, "err": err, "segs": []}
            fail_cnt += 1
            status = err
            if "IpBlocked" in err or "RequestBlocked" in err:
                blocked_streak += 1
                if blocked_streak >= 3:
                    print(f"  [STOP] {blocked_streak} consecutive {err} at {key}, saving & exiting cleanly.", flush=True)
                    break
            else:
                blocked_streak = 0

        if idx % 5 == 0 or idx == len(targets):
            OUT_RAW.write_text(json.dumps(cache, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"  [{idx}/{len(targets)}] {key}: {status} (ok={ok_cnt}, fail={fail_cnt})", flush=True)
        time.sleep(args.delay)

    OUT_RAW.write_text(json.dumps(cache, ensure_ascii=False) + "\n", encoding="utf-8")
    total_sliced = slice_all()
    print(f"BATCH DONE ({args.from_ep}-{args.to_ep}): ok={ok_cnt}, fail={fail_cnt}, total_sliced={total_sliced}", flush=True)


if __name__ == "__main__":
    main()
