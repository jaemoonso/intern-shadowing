#!/usr/bin/env python3
"""
유튜브 영화 장면 URL -> 리스닝 블록 쉐도잉 JSON 자동 생성 및 앱 등록 스크립트

사용 예:
  python scripts/add_youtube.py "https://www.youtube.com/watch?v=VIDEO_ID" \
      --id about_time_01 --group about_time --movie "어바웃 타임 (About Time)" \
      --title "Scene 1 · 첫 만남" --start 10 --end 95
"""
import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import List, Dict, Any, Tuple

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
LESSONS_PATH = DATA_DIR / "lessons.json"
SW_PATH = ROOT / "sw.js"

# 자연스러운 리스닝 블록 분할 지점(접속사·전치사·관계사)
SPLIT_WORDS = {
    "and", "but", "or", "so", "because", "when", "while", "if", "that", "which", "who",
    "where", "to", "for", "with", "in", "on", "at", "about", "from", "into", "through"
}


def extract_video_id(url_or_id: str) -> str:
    s = url_or_id.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", s):
        return s
    parsed = urllib.parse.urlparse(s)
    if parsed.hostname in ("youtu.be",):
        return parsed.path.lstrip("/").split("/")[0]
    qs = urllib.parse.parse_qs(parsed.query)
    if "v" in qs and qs["v"]:
        return qs["v"][0]
    m = re.search(r"/(embed|shorts)/([A-Za-z0-9_-]{11})", parsed.path)
    if m:
        return m.group(2)
    raise ValueError(f"유효한 유튜브 URL 또는 11자리 영상 ID가 아닙니다: {url_or_id}")


def check_embed_and_meta(video_id: str) -> Dict[str, Any]:
    url = f"https://www.youtube.com/watch?v={video_id}"
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0",
        "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8"
    })
    html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", errors="ignore")
    m = re.search(r"ytInitialPlayerResponse\s*=\s*(\{.*?\});\s*(?:var|const|let|<)", html)
    meta = {"title": video_id, "embeddable": True, "length": 0}
    if m:
        pr = json.loads(m.group(1))
        ps = pr.get("playabilityStatus", {})
        vd = pr.get("videoDetails", {})
        meta["title"] = vd.get("title") or video_id
        meta["embeddable"] = bool(ps.get("playableInEmbed", True))
        meta["length"] = int(vd.get("lengthSeconds") or 0)
    return meta


def fetch_transcript(video_id: str, lang: str = "en") -> List[Dict[str, Any]]:
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        sys.exit("youtube-transcript-api가 필요합니다: pip install youtube-transcript-api")

    api = YouTubeTranscriptApi()
    raw = api.fetch(video_id, languages=[lang, "en-US", "en-GB", "en"])
    items = []
    for seg in raw:
        text = re.sub(r"\s+", " ", seg.text.replace(">>", " ")).strip()
        # 음악/효과음 태그 제거
        text = re.sub(r"\[[^\]]*\]", "", text).strip()
        if not text:
            continue
        items.append({
            "start": float(seg.start),
            "duration": float(seg.duration),
            "text": text
        })
    return items


def merge_into_sentences(items: List[Dict[str, Any]], start_sec: float, end_sec: float) -> List[Dict[str, Any]]:
    # 구간 필터링 및 실제 종료 시간 보정
    filtered = []
    for i, it in enumerate(items):
        s = it["start"]
        next_s = items[i + 1]["start"] if i + 1 < len(items) else s + it["duration"]
        e = min(s + it["duration"], next_s)
        if e <= start_sec:
            continue
        if end_sec > 0 and s >= end_sec:
            break
        filtered.append({"s": round(max(s, start_sec), 2), "e": round(min(e, end_sec) if end_sec > 0 else e, 2), "text": it["text"]})

    # 문장 부호 또는 긴 휴지 기준으로 문장 병합
    sentences = []
    buf_text = []
    buf_s = None
    buf_e = None

    for it in filtered:
        if buf_s is None:
            buf_s = it["s"]
        gap = (it["s"] - buf_e) if buf_e is not None else 0.0
        if buf_text and (gap > 1.2 or len(" ".join(buf_text).split()) >= 16):
            sentences.append({"s": buf_s, "e": buf_e, "en": " ".join(buf_text).strip()})
            buf_text = []
            buf_s = it["s"]

        buf_text.append(it["text"])
        buf_e = it["e"]

        joined = " ".join(buf_text).strip()
        if re.search(r"[.!?][\"']?$", joined) and len(joined.split()) >= 3:
            sentences.append({"s": buf_s, "e": buf_e, "en": joined})
            buf_text = []
            buf_s = None
            buf_e = None

    if buf_text and buf_s is not None and buf_e is not None:
        sentences.append({"s": buf_s, "e": buf_e, "en": " ".join(buf_text).strip()})

    return sentences


def split_into_blocks(en: str, s: float, e: float) -> List[Dict[str, Any]]:
    words = en.split()
    if len(words) <= 5 or (e - s) < 1.8:
        return [{"s": round(s, 2), "e": round(e, 2), "en": en, "pr": "", "ko": ""}]

    # 1차: 쉼표/대시/구두점 분할, 2차: 길이 초과 시 의미 단위 분할
    chunks: List[List[str]] = [[]]
    for w in words:
        clean = re.sub(r"[^a-zA-Z']", "", w).lower()
        if len(chunks[-1]) >= 4 and clean in SPLIT_WORDS and len(words) - sum(len(c) for c in chunks) >= 3:
            chunks.append([])
        chunks[-1].append(w)
        if re.search(r"[,;:.!?]$", w) and len(chunks[-1]) >= 3:
            chunks.append([])

    chunks = [c for c in chunks if c]
    # 너무 짧은 마지막 청크는 앞에 합치기
    if len(chunks) > 1 and len(chunks[-1]) <= 2:
        chunks[-2].extend(chunks[-1])
        chunks.pop()

    total_chars = sum(len(" ".join(c)) for c in chunks) or 1
    dur = max(0.5, e - s)
    blocks = []
    cur = s
    for idx, c in enumerate(chunks):
        text = " ".join(c)
        share = dur * (len(text) / total_chars)
        nxt = e if idx == len(chunks) - 1 else min(e, cur + share)
        blocks.append({
            "s": round(cur, 2),
            "e": round(nxt, 2),
            "en": text,
            "pr": "",
            "ko": ""
        })
        cur = nxt
    return blocks


def format_duration_ko(sec: float, line_count: int) -> str:
    sec = int(round(max(0, sec)))
    m, s = divmod(sec, 60)
    t = f"{m}분 {s:02d}초" if m else f"{s}초"
    return f"{t} · {line_count}문장"


def update_lessons_and_sw(lesson_id: str, group_id: str, movie: str, title: str, desc: str, video_id: str, dur_text: str, icon: str):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    catalog = json.loads(LESSONS_PATH.read_text(encoding="utf-8")) if LESSONS_PATH.exists() else {"groups": [], "lessons": []}

    if not any(g["id"] == group_id for g in catalog["groups"]):
        catalog["groups"].append({"id": group_id, "icon": icon, "name": movie, "desc": desc or movie})

    entry = {
        "id": lesson_id,
        "group": group_id,
        "movie": movie,
        "title": title,
        "desc": desc or f"{movie} 쉐도잉 장면",
        "videoId": video_id,
        "durationText": dur_text
    }
    catalog["lessons"] = [x for x in catalog["lessons"] if x["id"] != lesson_id] + [entry]
    LESSONS_PATH.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # sw.js 업데이트 (신규 JSON 추가 & 캐시 버전 +1)
    if SW_PATH.exists():
        sw = SW_PATH.read_text(encoding="utf-8")
        json_ref = f"data/{lesson_id}.json"
        if json_ref not in sw:
            sw = sw.replace("];", f",\n  '{json_ref}'\n];", 1)
        sw = re.sub(r"lb-shell-v(\d+)", lambda m: f"lb-shell-v{int(m.group(1)) + 1}", sw, count=1)
        SW_PATH.write_text(sw, encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description="유튜브 영화 장면을 리스닝 블록 JSON으로 변환합니다.")
    p.add_argument("url", help="유튜브 영상 URL 또는 11자리 videoId")
    p.add_argument("--id", required=True, help="저장할 장면 ID (예: about_time_01)")
    p.add_argument("--group", default="movies", help="영화 그룹 ID (예: intern, about_time)")
    p.add_argument("--movie", required=True, help="영화 제목 (예: 어바웃 타임)")
    p.add_argument("--title", required=True, help="장면 제목 (예: Scene 1 · 첫 만남)")
    p.add_argument("--desc", default="", help="장면 한 줄 설명")
    p.add_argument("--icon", default="映", help="그룹 모노그램 1글자 (기본: 映)")
    p.add_argument("--start", type=float, default=0.0, help="장면 시작 초 (기본: 0)")
    p.add_argument("--end", type=float, default=0.0, help="장면 종료 초 (0이면 끝까지)")
    p.add_argument("--lang", default="en", help="자막 언어 코드 (기본: en)")
    args = p.parse_args()

    vid = extract_video_id(args.url)
    print(f"[1/4] 영상 정보 확인 중: {vid}")
    meta = check_embed_and_meta(vid)
    if not meta["embeddable"]:
        print("경고: 이 영상은 업로더가 외부 임베드를 막아 놓았을 수 있습니다!", file=sys.stderr)

    print(f"[2/4] 영어 자막 추출 중 ({meta['title']})")
    raw = fetch_transcript(vid, args.lang)
    clip_end = args.end if args.end > 0 else (meta["length"] or (raw[-1]["start"] + raw[-1]["duration"]))

    print(f"[3/4] 문장 병합 및 리스닝 블록 분할 중 ({args.start}s ~ {clip_end}s)")
    sents = merge_into_sentences(raw, args.start, clip_end)
    if not sents:
        sys.exit("지정한 구간에서 자막을 찾지 못했습니다. --start / --end 값을 확인해 주세요.")

    lines = []
    for sent in sents:
        lines.append({
            "s": sent["s"],
            "e": sent["e"],
            "sp": "",
            "en": sent["en"],
            "pr": "",
            "ko": "",
            "tip": "",
            "blocks": split_into_blocks(sent["en"], sent["s"], sent["e"])
        })

    scene_data = {
        "id": args.id,
        "title": args.title,
        "movie": args.movie,
        "videoId": vid,
        "clipStart": round(lines[0]["s"], 2),
        "clipEnd": round(lines[-1]["e"], 2),
        "lines": lines
    }

    out_path = DATA_DIR / f"{args.id}.json"
    out_path.write_text(json.dumps(scene_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    dur_text = format_duration_ko(scene_data["clipEnd"] - scene_data["clipStart"], len(lines))
    update_lessons_and_sw(args.id, args.group, args.movie, args.title, args.desc, vid, dur_text, args.icon)
    print(f"[4/4] 완료! 저장 경로: {out_path} ({dur_text})")
    print("Tip: 생성된 JSON에 ko(한국어 해석), pr(한글 발음), tip(연음 해설)을 채우면 학습 효과가 훨씬 높아집니다.")


if __name__ == "__main__":
    main()
