#!/usr/bin/env python3
"""
QzhAnx1odzs (캘리쌤 브이로그 영어 - 미국 드라이브스루·뉴욕·라스베가스·그랜드캐니언 10개 챕터, 1시간 51분)
전체 영어 자막을 추출해 문장 단위로 정밀 결합(s/e 타임스탬프 보존)하고 챕터·씬별 JSON 초안으로 저장합니다.
"""
import json
import re
from pathlib import Path
from youtube_transcript_api import YouTubeTranscriptApi

ROOT = Path(__file__).resolve().parent.parent
CACHE_RAW = ROOT / "scripts" / "cache_kelly3_raw.json"
CACHE_SCENES = ROOT / "scripts" / "cache_kelly3_scenes.json"
VID = "QzhAnx1odzs"

CHAPTERS = [
    ("kelly3_p01", "01", "Part 1 · 미국 드라이브스루 주문하기",     0.0,    838.0),
    ("kelly3_p02", "02", "Part 2 · 뉴욕 여행 영어표현",            838.0,  1827.0),
    ("kelly3_p03", "03", "Part 3 · 뉴욕 한식당 주문 영어",        1827.0, 2560.0),
    ("kelly3_p04", "04", "Part 4 · 겨울날 루틴 영어",             2560.0, 3360.0),
    ("kelly3_p05", "05", "Part 5 · 미국 겨울 축제",               3360.0, 3787.0),
    ("kelly3_p06", "06", "Part 6 · 미국 미식 축구 경기",          3787.0, 4122.0),
    ("kelly3_p07", "07", "Part 7 · 어버이날 부산 브이로그",       4122.0, 4697.0),
    ("kelly3_p08", "08", "Part 8 · 미국 통나무집 브이로그",       4697.0, 5264.0),
    ("kelly3_p09", "09", "Part 9 · 라스베가스 여행 브이로그",     5264.0, 6127.0),
    ("kelly3_p10", "10", "Part 10 · 그랜드캐니언 헬기 투어",      6127.0, 6710.0),
]


def load_raw():
    if CACHE_RAW.exists():
        return json.loads(CACHE_RAW.read_text(encoding="utf-8"))
    rows = YouTubeTranscriptApi().fetch(VID)
    data = [{"start": round(r.start, 2), "dur": round(r.duration, 2), "text": r.text} for r in rows]
    CACHE_RAW.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def clean_caption_text(t: str) -> str:
    t = re.sub(r"\[[^\]]*\]", " ", t)
    t = t.replace(">>", " ")
    t = t.replace("\n", " ")
    t = re.sub(r"\s+", " ", t).strip()
    return t


def build_sentences(rows):
    words = []
    for r in rows:
        txt = clean_caption_text(r["text"])
        if not txt:
            continue
        toks = txt.split()
        if not toks:
            continue
        s = r["start"]
        d = max(0.2, min(r["dur"], 6.0))
        step = d / len(toks)
        for i, w in enumerate(toks):
            words.append({"w": w, "s": s + i * step, "e": s + (i + 1) * step})

    if not words:
        return []

    raw_sents = []
    cur = []
    for tok in words:
        if cur and (tok["s"] - cur[-1]["e"] > 4.0) and len(cur) >= 3:
            raw_sents.append(cur)
            cur = []
        cur.append(tok)
        w = tok["w"]
        is_end = bool(re.search(r'[.!?]["\']?$', w)) and not re.match(r"^(Mr|Mrs|Ms|Dr|St|Jr|Sr|vs|etc|a\.m|p\.m)\.$", w, re.I)
        if is_end and len(cur) >= 3:
            raw_sents.append(cur)
            cur = []
        elif len(cur) >= 28 and re.search(r"[,;]$", w):
            raw_sents.append(cur)
            cur = []
        elif len(cur) >= 35:
            raw_sents.append(cur)
            cur = []
    if cur:
        raw_sents.append(cur)

    merged = []
    for seg in raw_sents:
        if merged and len(seg) <= 3 and (seg[0]["s"] - merged[-1][-1]["e"] < 2.5) and len(merged[-1]) + len(seg) <= 28:
            merged[-1].extend(seg)
        else:
            merged.append(seg)
    if len(merged) > 1 and len(merged[0]) <= 3:
        merged[1] = merged[0] + merged[1]
        merged.pop(0)

    out = []
    for seg in merged:
        text = " ".join(t["w"] for t in seg).strip()
        if not text:
            continue
        out.append({
            "s": round(max(0.0, seg[0]["s"] - 0.3), 2),
            "e": round(seg[-1]["e"] + 0.4, 2),
            "raw_en": text,
        })
    return out


def chunk_even(items, max_per_scene=48):
    n = len(items)
    if n <= max_per_scene:
        return [items]
    k = (n + max_per_scene - 1) // max_per_scene
    base = n // k
    rem = n % k
    chunks = []
    pos = 0
    for i in range(k):
        sz = base + (1 if i < rem else 0)
        chunks.append(items[pos:pos + sz])
        pos += sz
    return chunks


def main():
    raw = load_raw()
    print(f"Total raw caption rows: {len(raw)}")
    all_scenes = []
    scene_num = 0
    total_sents = 0

    for pid, picon, pname, cs, ce in CHAPTERS:
        ch_rows = [r for r in raw if cs <= r["start"] < ce]
        sents = build_sentences(ch_rows)
        chunks = chunk_even(sents, max_per_scene=48)
        total_sents += len(sents)
        print(f"  {pid} ({pname}): {len(sents):3d} sentences -> {len(chunks)} scene(s) {[len(c) for c in chunks]}")
        short_name = pname.split("·", 1)[1].strip()
        for ci, ch in enumerate(chunks, 1):
            scene_num += 1
            sid = f"kelly3_{scene_num:02d}"
            stitle = f"{short_name} ({ci}/{len(chunks)})" if len(chunks) > 1 else short_name
            all_scenes.append({
                "id": sid,
                "series": "kelly3",
                "part": pid,
                "part_icon": picon,
                "part_name": pname,
                "title": stitle,
                "vid": VID,
                "start_sec": round(ch[0]["s"], 1),
                "end_sec": round(ch[-1]["e"], 1),
                "sentences": ch,
            })

    CACHE_SCENES.write_text(json.dumps(all_scenes, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"TOTAL: {len(CHAPTERS)} parts, {len(all_scenes)} scenes, {total_sents} sentences -> saved to {CACHE_SCENES.name}")


if __name__ == "__main__":
    main()
