import json
from pathlib import Path

ROOT = Path(r"C:\Users\bicdr\.gemini\antigravity\scratch\movie_shadowing")
ALL_PATH = ROOT / "scripts" / "playlist_index_all.json"
RAW_PATH = ROOT / "scripts" / "raw_review_transcripts.json"
OUT_SLICED = ROOT / "scripts" / "raw_episodes_sliced.json"

all_list = json.loads(ALL_PATH.read_text(encoding="utf-8"))
by_ep = {}
for it in all_list:
    ep = int(it.get("ep") or 0)
    if ep > 0 and ep not in by_ep:
        by_ep[ep] = it

cache = json.loads(RAW_PATH.read_text(encoding="utf-8")) if RAW_PATH.exists() else {}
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
ok_eps = sorted(int(k) for k in sliced)
print(f"SLICED TOTAL: {len(ok_eps)} episodes (min={ok_eps[0] if ok_eps else 0}, max={ok_eps[-1] if ok_eps else 0})")
