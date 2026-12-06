#!/usr/bin/env python3
"""
bkqMcfO4s2s (추석 특집 50편 완전판)에서 아직 앱에 없는 앞부분 01편~30편(4시간 30분)만 정확히 추출해
문장 단위로 정밀 결합(s/e 타임스탬프 보존)하고 챕터·씬별 JSON 초안으로 저장합니다.
"""
import json
import re
from pathlib import Path
import yt_dlp
from youtube_transcript_api import YouTubeTranscriptApi

ROOT = Path(__file__).resolve().parent.parent
CACHE_META = ROOT / "scripts" / "cache_kelly0_chapters.json"
CACHE_RAW = ROOT / "scripts" / "cache_kelly0_raw.json"
CACHE_SCENES = ROOT / "scripts" / "cache_kelly0_scenes.json"
VID = "bkqMcfO4s2s"


def load_chapters():
    if CACHE_META.exists():
        return json.loads(CACHE_META.read_text(encoding="utf-8"))
    ydl = yt_dlp.YoutubeDL({"skip_download": True, "quiet": True, "no_warnings": True, "ignore_no_formats_error": True})
    info = ydl.extract_info(f"https://www.youtube.com/watch?v={VID}", download=False)
    chs = (info.get("chapters") or [])[:30]
    CACHE_META.write_text(json.dumps(chs, ensure_ascii=False, indent=2), encoding="utf-8")
    return chs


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
    chs = load_chapters()
    raw = load_raw()
    print(f"Total raw caption rows in 9h video: {len(raw)} | Extracting first {len(chs)} chapters (01~30)")

    all_scenes = []
    scene_num = 0
    total_sents = 0

    for idx, ch_meta in enumerate(chs, 1):
        pid = f"kelly0_p{idx:02d}"
        picon = f"{idx:02d}"
        raw_title = ch_meta["title"].strip()
        # 예: "01편 모닝루틴 영어표현" -> "모닝루틴 영어표현"
        short_name = re.sub(r"^\d+편\s*", "", raw_title).strip()
        pname = f"Ep {idx:02d} · {short_name}"
        cs = float(ch_meta["start_time"])
        ce = float(ch_meta["end_time"])

        ch_rows = [r for r in raw if cs <= r["start"] < ce]
        sents = build_sentences(ch_rows)
        chunks = chunk_even(sents, max_per_scene=48)
        total_sents += len(sents)
        print(f"  {pid} ({pname}): {len(sents):3d} sents ({int((ce-cs)//60)}m{int((ce-cs)%60):02d}s) -> {len(chunks)} scene(s) {[len(c) for c in chunks]}")

        for ci, ch in enumerate(chunks, 1):
            scene_num += 1
            sid = f"kelly0_{scene_num:02d}"
            stitle = f"{short_name} ({ci}/{len(chunks)})" if len(chunks) > 1 else short_name
            all_scenes.append({
                "id": sid,
                "series": "kelly0",
                "part": pid,
                "ep_num": idx,
                "part_icon": picon,
                "part_name": pname,
                "title": stitle,
                "vid": VID,
                "start_sec": round(ch[0]["s"], 1),
                "end_sec": round(ch[-1]["e"], 1),
                "sentences": ch,
            })

    CACHE_SCENES.write_text(json.dumps(all_scenes, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"TOTAL: {len(chs)} episodes (01~30), {len(all_scenes)} scenes, {total_sents} sentences -> saved to {CACHE_SCENES.name}")


if __name__ == "__main__":
    main()
