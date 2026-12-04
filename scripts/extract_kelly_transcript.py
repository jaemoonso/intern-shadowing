#!/usr/bin/env python3
"""
VxeHfel7hgw (캘리쌤 브이로그 영어, 10개 챕터 2시간 30분) 전체 영어 자막을 추출해
문장 단위로 정밀 결합(정확한 s/e 타임스탬프 보존)하고 챕터·씬별 JSON 초안으로 저장합니다.
"""
import json
import re
from pathlib import Path
from youtube_transcript_api import YouTubeTranscriptApi

ROOT = Path(__file__).resolve().parent.parent
CACHE_RAW = ROOT / "scripts" / "cache_kelly_raw.json"
CACHE_SCENES = ROOT / "scripts" / "cache_kelly_scenes.json"
VID = "VxeHfel7hgw"

CHAPTERS = [
    ("kelly_p01", "01", "Part 1 · 주말 한강 브이로그",           0.0,    848.0),
    ("kelly_p02", "02", "Part 2 · 다이어트 루틴 영어",          848.0,  2202.0),
    ("kelly_p03", "03", "Part 3 · 오징어 게임 테마 브이로그",   2202.0, 3414.0),
    ("kelly_p04", "04", "Part 4 · 구독자 투표 카페 투어",       3414.0, 4402.0),
    ("kelly_p05", "05", "Part 5 · 서울대 투어 & 인터뷰",        4402.0, 5067.0),
    ("kelly_p06", "06", "Part 6 · 부산 이사 브이로그",          5067.0, 5485.0),
    ("kelly_p07", "07", "Part 7 · 부산 뉴 모닝루틴",            5485.0, 6164.0),
    ("kelly_p08", "08", "Part 8 · 부산 뉴 주말루틴",            6164.0, 6927.0),
    ("kelly_p09", "09", "Part 9 · 부산 뉴 출근루틴",            6927.0, 7981.0),
    ("kelly_p10", "10", "Part 10 · 부산 뉴 저녁루틴",           7981.0, 9040.0),
]


def load_raw():
    if CACHE_RAW.exists():
        return json.loads(CACHE_RAW.read_text(encoding="utf-8"))
    rows = YouTubeTranscriptApi().fetch(VID)
    data = [{"start": round(r.start, 2), "dur": round(r.duration, 2), "text": r.text} for r in rows]
    CACHE_RAW.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def clean_caption_text(t: str) -> str:
    t = re.sub(r"\[[^\]]*\]", " ", t)  # [Music], [Applause], [Laughter]
    t = t.replace(">>", " ")
    t = t.replace("\n", " ")
    t = re.sub(r"\s+", " ", t).strip()
    return t


def build_sentences(rows):
    """
    연속된 자동자막 조각을 문장 끝(. ? !) 또는 긴 공백(>3.5s) 기준으로 자연스러운 학습 문장 단위로 묶음.
    각 문장의 시작(s)·끝(e) 초를 정확히 유지하여 YouTube 원음 연동이 정확히 동작하도록 함.
    """
    # 먼저 각 row의 텍스트를 토큰(단어) 단위로 풀고, 각 단어에 근사 타임스탬프 부여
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
            words.append({
                "w": w,
                "s": s + i * step,
                "e": s + (i + 1) * step,
                "row_s": s,
            })

    if not words:
        return []

    raw_sents = []
    cur = []
    for idx, tok in enumerate(words):
        # 이전 단어와 시간 공백이 4초 이상 벌어지면 이전 문장 마감
        if cur and (tok["s"] - cur[-1]["e"] > 4.0) and len(cur) >= 3:
            raw_sents.append(cur)
            cur = []
        cur.append(tok)
        w = tok["w"]
        # 문장 부호 종결 체크 (약어 Mr./Ms./Dr./a.m./p.m. 제외)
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

    # 너무 짧은 파편(<=3단어)은 인접 문장과 합쳐 자연스러운 쉐도잉 문장으로 정리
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
            sid = f"kelly_{scene_num:02d}"
            stitle = f"{short_name} ({ci}/{len(chunks)})" if len(chunks) > 1 else short_name
            all_scenes.append({
                "id": sid,
                "series": "kelly",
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
